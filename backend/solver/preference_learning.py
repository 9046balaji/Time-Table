"""
backend/solver/preference_learning.py
Neural Collaborative Filtering (NCF / NeuMF) for Dynamic Faculty Preferences.

Implements Stage 1 preference learning from historical interaction logs, swap requests,
and course feedback. Combines Generalized Matrix Factorization (GMF) and Multi-Layer
Perceptron (MLP) into a unified NeuMF architecture (He et al., WWW 2017).

Provides continuous affinity scores A(f, c, t) in [0.0, 1.0] to guide:
  1. AutomatedFacultyAllocator: Section-Subject-Faculty assignment (Stage 1)
  2. CPSATSolver Soft Objective: SC-03 Faculty Course Preference satisfaction (Stage 2)
"""

import math
from typing import List, Dict, Any, Optional, Tuple, Set
import re

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    import torch.optim as optim
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False


def normalize_token(text: Any) -> str:
    """Normalizes faculty names and course codes for consistent index lookup."""
    if not text:
        return ""
    clean = str(text).upper()
    for tag in ("(P)", "(T)", "(L)", "(LAB)", "-P", "-T", "-L", " LAB", " PRACTICAL", " TUTORIAL"):
        clean = clean.replace(tag, "")
    clean = re.sub(r"[^A-Z0-9]", "", clean)
    return clean.strip()


if TORCH_AVAILABLE:
    class NeuMFCore(nn.Module):
        """
        Neural Matrix Factorization (NeuMF) PyTorch model.
        Fuses Generalized Matrix Factorization (GMF) and Deep Multi-Layer Perceptron (MLP).
        """
        def __init__(
            self,
            num_faculty: int,
            num_courses: int,
            num_slots: int = 49,  # 48 discrete slots + 1 for slot-independent queries
            latent_dim_gmf: int = 8,
            latent_dim_mlp: int = 16,
            hidden_dims: Tuple[int, ...] = (32, 16),
        ):
            super().__init__()
            self.num_faculty = max(1, num_faculty)
            self.num_courses = max(1, num_courses)
            self.num_slots = max(1, num_slots)

            # GMF Embeddings
            self.user_embed_gmf = nn.Embedding(self.num_faculty, latent_dim_gmf)
            self.item_embed_gmf = nn.Embedding(self.num_courses, latent_dim_gmf)

            # MLP Embeddings
            self.user_embed_mlp = nn.Embedding(self.num_faculty, latent_dim_mlp)
            self.item_embed_mlp = nn.Embedding(self.num_courses, latent_dim_mlp)
            self.slot_embed_mlp = nn.Embedding(self.num_slots, 8)

            # MLP Layers
            mlp_in_dim = latent_dim_mlp * 2 + 8
            layers = []
            curr_dim = mlp_in_dim
            for h_dim in hidden_dims:
                layers.append(nn.Linear(curr_dim, h_dim))
                layers.append(nn.ReLU())
                layers.append(nn.Dropout(0.05))
                curr_dim = h_dim
            self.mlp = nn.Sequential(*layers)

            # NeuMF Fusion Output
            final_in_dim = latent_dim_gmf + hidden_dims[-1]
            self.prediction_layer = nn.Linear(final_in_dim, 1)

            self._init_weights()

        def _init_weights(self):
            nn.init.normal_(self.user_embed_gmf.weight, std=0.01)
            nn.init.normal_(self.item_embed_gmf.weight, std=0.01)
            nn.init.normal_(self.user_embed_mlp.weight, std=0.01)
            nn.init.normal_(self.item_embed_mlp.weight, std=0.01)
            nn.init.normal_(self.slot_embed_mlp.weight, std=0.01)
            for m in self.mlp:
                if isinstance(m, nn.Linear):
                    nn.init.xavier_uniform_(m.weight)
                    nn.init.zeros_(m.bias)
            nn.init.xavier_uniform_(self.prediction_layer.weight)
            nn.init.zeros_(self.prediction_layer.bias)

        def forward(
            self,
            faculty_idx: torch.Tensor,
            course_idx: torch.Tensor,
            slot_idx: torch.Tensor,
        ) -> torch.Tensor:
            # GMF Component
            p_gmf = self.user_embed_gmf(faculty_idx)
            q_gmf = self.item_embed_gmf(course_idx)
            phi_gmf = p_gmf * q_gmf

            # MLP Component
            p_mlp = self.user_embed_mlp(faculty_idx)
            q_mlp = self.item_embed_mlp(course_idx)
            s_mlp = self.slot_embed_mlp(slot_idx)
            phi_mlp = torch.cat([p_mlp, q_mlp, s_mlp], dim=-1)
            phi_mlp = self.mlp(phi_mlp)

            # Fusion
            fusion = torch.cat([phi_gmf, phi_mlp], dim=-1)
            logits = self.prediction_layer(fusion)
            return torch.sigmoid(logits).squeeze(-1)


class DynamicPreferenceEngine:
    """
    Production-ready Preference Learning and Recommendation Engine.
    Employs NeuMF when PyTorch is available, with cold-start heuristics and prior blending.
    """

    def __init__(
        self,
        latent_dim_gmf: int = 8,
        latent_dim_mlp: int = 16,
        confidence_blend: float = 0.5,
    ):
        self.latent_dim_gmf = latent_dim_gmf
        self.latent_dim_mlp = latent_dim_mlp
        self.confidence_blend = confidence_blend

        self.faculty_to_idx: Dict[str, int] = {}
        self.idx_to_faculty: Dict[int, str] = {}
        self.course_to_idx: Dict[str, int] = {}
        self.idx_to_course: Dict[int, str] = {}

        self.historical_counts: Dict[Tuple[str, str], int] = {}
        self.explicit_priors: Dict[Tuple[str, str], float] = {}

        self.model: Optional[Any] = None
        self.optimizer: Optional[Any] = None
        self.model_status = "untrained_model_pending" if TORCH_AVAILABLE else "unavailable_torch_missing"
        # Entity registration only creates randomly initialized weights. They
        # must never influence an allocation until an interaction-log training
        # pass has actually completed.
        self._has_trained_interactions = False

    def register_entities(
        self,
        faculty_names: List[str],
        course_codes: List[str],
    ) -> None:
        """Populates ID dictionaries for all faculty and courses in the department."""
        for fname in faculty_names:
            key = normalize_token(fname)
            if key and key not in self.faculty_to_idx:
                idx = len(self.faculty_to_idx)
                self.faculty_to_idx[key] = idx
                self.idx_to_faculty[idx] = key

        for ccode in course_codes:
            key = normalize_token(ccode)
            if key and key not in self.course_to_idx:
                idx = len(self.course_to_idx)
                self.course_to_idx[key] = idx
                self.idx_to_course[idx] = key

        if TORCH_AVAILABLE and self.faculty_to_idx and self.course_to_idx:
            self._init_neural_model()

    def _init_neural_model(self) -> None:
        """Initializes or expands the NeuMF PyTorch model."""
        model_class = globals().get("NeuMFCore")
        if not TORCH_AVAILABLE or not callable(model_class):
            # TORCH_AVAILABLE is normally fixed when this module is imported,
            # but optional-dependency probes and tests can change it later.
            # Do not let a stale/overridden capability flag turn into a
            # NameError; remain on the explicit-prior fallback and expose why.
            self.model = None
            self.optimizer = None
            self.model_status = "unavailable_neumf_model_class"
            return
        num_f = max(1, len(self.faculty_to_idx))
        num_c = max(1, len(self.course_to_idx))
        self.model = model_class(
            num_faculty=num_f,
            num_courses=num_c,
            num_slots=49,
            latent_dim_gmf=self.latent_dim_gmf,
            latent_dim_mlp=self.latent_dim_mlp,
        )
        self.model.eval()
        self.optimizer = optim.Adam(self.model.parameters(), lr=0.01)
        self._has_trained_interactions = False
        self.model_status = "untrained_random_initialization"

    def set_explicit_prior(
        self,
        faculty_name: str,
        course_code: str,
        score: float,
    ) -> None:
        """Sets a domain prior or questionnaire rating (0.0 to 1.0) for a (faculty, course) pair."""
        f_key = normalize_token(faculty_name)
        c_key = normalize_token(course_code)
        if f_key and c_key:
            self.explicit_priors[(f_key, c_key)] = max(0.0, min(1.0, float(score)))

    def train_on_interaction_logs(
        self,
        logs: List[Dict[str, Any]],
        epochs: int = 10,
        batch_size: int = 64,
    ) -> Dict[str, float]:
        """
        Trains NeuMF on historical interaction logs.
        Each log entry contains:
          - 'faculty': str
          - 'course': str
          - 'slot': Optional[int] (0..47)
          - 'rating': Optional[float] (0.0 to 1.0)
          - 'swap_requested': Optional[bool]
        """
        if not logs:
            return {"loss": 0.0, "samples": 0}

        # Reject malformed supervision before registering entities or touching
        # model state. In particular, NaN/inf targets can poison every model
        # parameter while still making ``n_batches > 0`` and marking the model
        # trained; downstream affinity clamping can then turn NaN into a
        # confident-looking score. Ratings are probabilities/affinities and
        # must be finite values in [0, 1].
        for index, entry in enumerate(logs):
            if not isinstance(entry, dict):
                raise ValueError(f"Interaction log at index {index} must be a mapping")
            if "rating" not in entry:
                continue
            raw_rating = entry["rating"]
            if isinstance(raw_rating, bool):
                raise ValueError(f"Interaction rating at index {index} must be a finite number in [0, 1]")
            try:
                rating_value = float(raw_rating)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(
                    f"Interaction rating at index {index} must be a finite number in [0, 1]"
                ) from exc
            if not math.isfinite(rating_value) or not 0.0 <= rating_value <= 1.0:
                raise ValueError(f"Interaction rating at index {index} must be a finite number in [0, 1]")

        # Update entity indices if new names appear
        f_names = [e["faculty"] for e in logs if "faculty" in e]
        c_codes = [e["course"] for e in logs if "course" in e]
        self.register_entities(f_names, c_codes)

        samples = []
        for e in logs:
            f_key = normalize_token(e.get("faculty"))
            c_key = normalize_token(e.get("course"))
            if f_key not in self.faculty_to_idx or c_key not in self.course_to_idx:
                continue

            f_idx = self.faculty_to_idx[f_key]
            c_idx = self.course_to_idx[c_key]
            slot_idx = int(e.get("slot", 48))
            if not (0 <= slot_idx <= 48):
                slot_idx = 48

            rating = float(e.get("rating", 1.0))
            if e.get("swap_requested", False):
                rating = max(0.0, rating - 0.7)  # Penalty for swap requests

            samples.append((f_idx, c_idx, slot_idx, rating))
            self.historical_counts[(f_key, c_key)] = self.historical_counts.get((f_key, c_key), 0) + 1

        if not samples:
            return {"loss": 0.0, "samples": 0}

        if not (TORCH_AVAILABLE and self.model is not None and self.optimizer is not None):
            # Fallback for CPU / no-torch: store directly into explicit priors
            for f_idx, c_idx, _, r in samples:
                fk = self.idx_to_faculty[f_idx]
                ck = self.idx_to_course[c_idx]
                self.explicit_priors[(fk, ck)] = r
            return {"loss": 0.0, "samples": len(samples)}

        if epochs <= 0 or batch_size <= 0:
            return {"loss": 0.0, "samples": 0}

        self.model.train()
        criterion = nn.MSELoss()

        total_loss = 0.0
        n_batches = 0

        for _ in range(epochs):
            for i in range(0, len(samples), batch_size):
                batch = samples[i:i + batch_size]
                f_t = torch.tensor([b[0] for b in batch], dtype=torch.long)
                c_t = torch.tensor([b[1] for b in batch], dtype=torch.long)
                s_t = torch.tensor([b[2] for b in batch], dtype=torch.long)
                y_t = torch.tensor([b[3] for b in batch], dtype=torch.float32)

                self.optimizer.zero_grad()
                preds = self.model(f_t, c_t, s_t)
                loss = criterion(preds, y_t)
                loss.backward()
                self.optimizer.step()

                total_loss += loss.item()
                n_batches += 1

        self.model.eval()
        avg_loss = total_loss / max(1, n_batches)
        self._has_trained_interactions = n_batches > 0
        if self._has_trained_interactions:
            self.model_status = "trained_interactions"
        return {"loss": round(avg_loss, 4), "samples": len(samples)}

    def get_affinity(
        self,
        faculty_name: str,
        course_code: str,
        slot_idx: Optional[int] = None,
    ) -> float:
        """
        Returns continuous affinity score A(f, c, t) in [0.0, 1.0].
        Combines NeuMF neural prediction with explicit qualification priors.
        """
        f_key = normalize_token(faculty_name)
        c_key = normalize_token(course_code)

        prior = self.explicit_priors.get((f_key, c_key), 0.5)

        # A newly registered NeuMF is random initialization, not a learned
        # preference signal. Keep deterministic domain/questionnaire priors in
        # control until interaction-log training has completed.
        if not (TORCH_AVAILABLE and self.model is not None and self._has_trained_interactions):
            return prior

        if f_key not in self.faculty_to_idx or c_key not in self.course_to_idx:
            return prior

        f_idx = self.faculty_to_idx[f_key]
        c_idx = self.course_to_idx[c_key]
        s_idx = slot_idx if (slot_idx is not None and 0 <= slot_idx <= 47) else 48

        with torch.no_grad():
            f_t = torch.tensor([f_idx], dtype=torch.long)
            c_t = torch.tensor([c_idx], dtype=torch.long)
            s_t = torch.tensor([s_idx], dtype=torch.long)
            neural_score = float(self.model(f_t, c_t, s_t).item())

        # Credibility weighting: more historical observations => higher weight on neural prediction
        obs_count = self.historical_counts.get((f_key, c_key), 0)
        alpha = min(0.85, 0.2 + 0.15 * obs_count)
        blended = (alpha * neural_score) + ((1.0 - alpha) * prior)
        return max(0.0, min(1.0, round(blended, 4)))

    def export_preference_map(
        self,
        faculty_names: List[str],
        course_codes: List[str],
    ) -> Dict[str, Dict[str, float]]:
        """
        Exports a complete affinity matrix mapping {faculty: {course: score}}.
        Directly consumable by AutomatedFacultyAllocator and CP-SAT solvers.
        """
        result: Dict[str, Dict[str, float]] = {}
        for fname in faculty_names:
            result[fname] = {}
            for ccode in course_codes:
                result[fname][ccode] = self.get_affinity(fname, ccode)
        return result
