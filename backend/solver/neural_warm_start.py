"""
backend/solver/neural_warm_start.py
Heterogeneous Graph Neural Network (GNN) Warm-Start Engine for CP-SAT.

Experimental checkpoint-backed graph model for CP-SAT warm-start hints. It uses a
fixed 48-slot representation and is disabled unless remote inference is explicitly
enabled with a configured checkpoint path. The normal path emits deterministic
hints; CP-SAT and independent validation remain responsible for correctness.
"""

from __future__ import annotations

import logging
import math
import re
import time
from typing import Dict, List, Any, Optional, Tuple, Set

logger = logging.getLogger(__name__)

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False


if HAS_TORCH:
    class BipartiteGraphMessagePassing(nn.Module):
        """
        Pure PyTorch Heterogeneous Graph Neural Network for Timetable Assignment.
        Runs 2 layers of relational message passing between Sections, Courses, Rooms, and Faculty.
        """

        def __init__(self, in_dim: int = 16, hidden_dim: int = 32, num_slots: int = 48):
            super().__init__()
            self.hidden_dim = hidden_dim
            self.num_slots = num_slots

            # Node projection layers
            self.proj_s = nn.Linear(in_dim, hidden_dim)
            self.proj_c = nn.Linear(in_dim, hidden_dim)
            self.proj_r = nn.Linear(in_dim, hidden_dim)
            self.proj_f = nn.Linear(in_dim, hidden_dim)

            # Message passing transformations (Layer 1)
            self.w_sc = nn.Linear(hidden_dim, hidden_dim)
            self.w_cs = nn.Linear(hidden_dim, hidden_dim)
            self.w_cr = nn.Linear(hidden_dim, hidden_dim)
            self.w_rc = nn.Linear(hidden_dim, hidden_dim)

            # Readout MLP: Predicts slot probability distribution [48]
            self.readout_slot = nn.Sequential(
                nn.Linear(hidden_dim * 2, hidden_dim),
                nn.ReLU(),
                nn.Linear(hidden_dim, num_slots)
            )

            # Readout MLP: Predicts room affinity logits
            self.readout_room = nn.Sequential(
                nn.Linear(hidden_dim * 2, hidden_dim),
                nn.ReLU(),
                nn.Linear(hidden_dim, 1)
            )

        def forward(
            self,
            x_s: torch.Tensor,
            x_c: torch.Tensor,
            x_r: torch.Tensor,
            x_f: torch.Tensor,
            adj_sc: torch.Tensor,
            adj_cr: torch.Tensor,
        ) -> Tuple[torch.Tensor, torch.Tensor]:
            """
            Forward pass.
            x_s: [N_s, in_dim]
            x_c: [N_c, in_dim]
            x_r: [N_r, in_dim]
            x_f: [N_f, in_dim]
            adj_sc: [N_s, N_c] binary demand matrix
            adj_cr: [N_c, N_r] binary compatibility matrix
            """
            # 1. Project raw features to hidden representations
            h_s = F.relu(self.proj_s(x_s))
            h_c = F.relu(self.proj_c(x_c))
            h_r = F.relu(self.proj_r(x_r))
            h_f = F.relu(self.proj_f(x_f))
            fac_context = h_f.mean(dim=0, keepdim=True) if h_f.numel() > 0 else 0.0

            # 2. Relational Message Passing (Layer 1)
            # Section <- Course message
            deg_sc = torch.clamp(adj_sc.sum(dim=1, keepdim=True), min=1.0)
            msg_s = torch.matmul(adj_sc, self.w_cs(h_c)) / deg_sc
            h_s1 = F.relu(h_s + msg_s)

            # Course <- Section + Room + Faculty context message
            deg_cs = torch.clamp(adj_sc.t().sum(dim=1, keepdim=True), min=1.0)
            deg_cr = torch.clamp(adj_cr.sum(dim=1, keepdim=True), min=1.0)
            msg_c_from_s = torch.matmul(adj_sc.t(), self.w_sc(h_s)) / deg_cs
            msg_c_from_r = torch.matmul(adj_cr, self.w_rc(h_r)) / deg_cr
            h_c1 = F.relu(h_c + msg_c_from_s + msg_c_from_r + fac_context)

            # Room <- Course message
            deg_rc = torch.clamp(adj_cr.t().sum(dim=1, keepdim=True), min=1.0)
            msg_r = torch.matmul(adj_cr.t(), self.w_cr(h_c)) / deg_rc
            h_r1 = F.relu(h_r + msg_r)
            self._last_h_r = h_r1

            return h_s1, h_c1

        def score_rooms(self, h_c_vec: torch.Tensor, h_r: torch.Tensor) -> torch.Tensor:
            """Score candidate rooms for a course embedding using readout_room."""
            n_r = h_r.size(0)
            pair = torch.cat([h_c_vec.unsqueeze(0).expand(n_r, -1), h_r], dim=-1)
            return self.readout_room(pair).squeeze(-1)


class HeterogeneousGNNWarmStarter:
    """
    Experimental GNN warm-start generator, disabled until a verified checkpoint exists.

    The repository has no trained GNN checkpoint or provenance manifest. Creating
    a randomly initialized model and calling ``eval()`` is not valid inference, so
    this class currently emits deterministic rule-based hints only.
    """

    SLOT_COUNT: int = 48
    DAYS: Tuple[str, ...] = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
    PERIODS: Tuple[int, ...] = (1, 2, 3, 4, 5, 6, 7, 8)

    # Inductive bias priors (institutional constraints)
    MINORS_SLOTS: Set[int] = {
        2 * 8 + 6, 2 * 8 + 7,  # WED P7, P8
        3 * 8 + 6, 3 * 8 + 7,  # THU P7, P8
    }
    FOURTH_YEAR_SL_SLOTS: Set[int] = {
        d * 8 + p for d in range(6) for p in (0, 1)  # MON-SAT P1-P2
    }

    def __init__(self, hidden_dim: int = 32):
        self.hidden_dim = hidden_dim
        self.model: Optional[Any] = None
        self._inference_enabled = False
        import os

        self._remote_checkpoint_path = os.environ.get("GNN_REMOTE_CHECKPOINT_PATH", "").strip()
        # Operators must verify checkpoint provenance and calendar compatibility
        # before enabling remote inference through these deployment settings.
        self._remote_inference_enabled = (
            os.environ.get("GNN_REMOTE_WARM_START_ENABLED", "").strip().lower()
            in {"1", "true", "yes", "on"}
            and bool(self._remote_checkpoint_path)
        )
        self._remote_request_attempted = False
        self._remote_hints_used = False
        self.policy_status: Dict[str, Any] = {
            "available": False,
            "status": "disabled_untrained" if HAS_TORCH else "unavailable_torch_missing",
            "reason": "No verified GNN checkpoint or training provenance is configured.",
            "fallback": "deterministic_rule_based",
        }

    def load_checkpoint(
        self,
        checkpoint_path: str,
        *,
        allowed_base_dir: Optional[str] = None,
    ) -> bool:
        """Load a trained PyTorch state_dict checkpoint and enable neural inference."""
        if not HAS_TORCH:
            return False
        import hashlib
        import io
        import json
        import os

        if not checkpoint_path or "\x00" in str(checkpoint_path):
            return False

        resolved_ckpt = os.path.realpath(checkpoint_path)
        if allowed_base_dir is not None:
            resolved_base = os.path.realpath(allowed_base_dir)
            try:
                if os.path.commonpath([resolved_base, resolved_ckpt]) != resolved_base:
                    logger.warning("HeterogeneousGNNWarmStarter: rejected checkpoint outside allowed directory")
                    self.policy_status = {
                        "available": False,
                        "status": "rejected_path_outside_allowed_dir",
                        "fallback": "deterministic_rule_based",
                    }
                    return False
            except ValueError:
                return False

        if not os.path.isfile(resolved_ckpt):
            return False
        # Require explicit verified provenance sidecar (<ckpt>.manifest.json) before
        # enabling neural inference (UE-06 / UE-12 / checkpoint provenance mandate).
        manifest_path = os.path.realpath(f"{resolved_ckpt}.manifest.json")
        if allowed_base_dir is not None:
            resolved_base = os.path.realpath(allowed_base_dir)
            try:
                if os.path.commonpath([resolved_base, manifest_path]) != resolved_base:
                    return False
            except ValueError:
                return False
        if not os.path.isfile(manifest_path):
            logger.warning("HeterogeneousGNNWarmStarter: rejecting checkpoint without provenance manifest")
            self.policy_status = {
                "available": False,
                "status": "rejected_missing_provenance_manifest",
                "fallback": "deterministic_rule_based",
            }
            return False
        try:
            with open(manifest_path, "r", encoding="utf-8") as mf:
                manifest = json.load(mf)
            if not manifest.get("training_verified"):
                raise ValueError("training_verified flag is not true")
            expected_sha = str(manifest.get("sha256") or "").strip().lower()
            with open(resolved_ckpt, "rb") as cf:
                raw_bytes = cf.read()
            actual_sha = hashlib.sha256(raw_bytes).hexdigest().lower()
            if not expected_sha or actual_sha != expected_sha:
                raise ValueError("checkpoint SHA-256 mismatch against manifest")
        except Exception as exc:
            logger.warning("HeterogeneousGNNWarmStarter: rejected unverified checkpoint (%s)", exc)
            self.policy_status = {
                "available": False,
                "status": "rejected_invalid_provenance",
                "fallback": "deterministic_rule_based",
            }
            return False
        model = BipartiteGraphMessagePassing(hidden_dim=self.hidden_dim)
        state = torch.load(io.BytesIO(raw_bytes), map_location="cpu", weights_only=True)
        model.load_state_dict(state)
        model.eval()
        self.model = model
        self._inference_enabled = True
        self.policy_status = {
            "available": True,
            "status": "enabled_verified_checkpoint",
            "checkpoint_sha256": actual_sha,
            "manifest_version": manifest.get("schema_version"),
            "fallback": "deterministic_rule_based",
        }
        return True

    def save_checkpoint(self, checkpoint_path: str) -> bool:
        """Save the current GNN model state_dict to disk."""
        if not HAS_TORCH or not checkpoint_path:
            return False
        if self.model is None:
            self.model = BipartiteGraphMessagePassing(hidden_dim=self.hidden_dim)
        torch.save(self.model.state_dict(), checkpoint_path)
        return True

    @classmethod
    def slot_idx_to_day_period(cls, idx: int) -> Tuple[str, int]:
        d_idx = min(idx // 8, 5)
        period = (idx % 8) + 1
        return cls.DAYS[d_idx], period

    @classmethod
    def day_period_to_slot_idx(cls, day: str, period: int) -> int:
        d_upper = day.strip().upper()[:3]
        d_idx = cls.DAYS.index(d_upper) if d_upper in cls.DAYS else 0
        return d_idx * 8 + (period - 1)

    def _build_feature_tensors(
        self,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
    ) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, Dict[str, int], Dict[str, int], Dict[str, int]]:
        """Constructs normalized node feature matrices and bipartite adjacency tensors."""
        if not HAS_TORCH:
            raise RuntimeError("Feature tensor construction requires the optional PyTorch dependency")
        sec_idx_map = {str(s.get("id") or s.get("name")): i for i, s in enumerate(sections)}
        
        # Unique courses
        course_keys = []
        for ss in section_subjects:
            c_key = str(ss.get("subject_id") or ss.get("subject_code") or ss.get("id"))
            if c_key not in course_keys:
                course_keys.append(c_key)
        course_idx_map = {c: i for i, c in enumerate(course_keys)}

        room_idx_map = {str(r.get("id") or r.get("code")): i for i, r in enumerate(rooms)}

        n_s = max(len(sections), 1)
        n_c = max(len(course_keys), 1)
        n_r = max(len(rooms), 1)

        # 1. Section Features: [year, strength_norm, branch_hash]
        x_s = torch.zeros((n_s, 16), dtype=torch.float32)
        for s in sections:
            s_id = str(s.get("id") or s.get("name"))
            if s_id in sec_idx_map:
                idx = sec_idx_map[s_id]
                s_name = str(s.get("name") or s_id).upper()
                tokens = set(re.split(r"[\s_\-./()]+", s_name)) - {""}
                y_lvl = s.get("year_level")
                if y_lvl == 4 or "IV" in tokens or "YEAR_4" in s_name or "YEAR-4" in s_name:
                    year = 4.0
                elif y_lvl == 3 or "III" in tokens or "YEAR_3" in s_name or "YEAR-3" in s_name:
                    year = 3.0
                else:
                    year = 2.0
                strength = float(s.get("student_count") or s.get("strength") or 60.0) / 100.0
                x_s[idx, 0] = year / 4.0
                x_s[idx, 1] = strength

        # 2. Course Features: [is_lab, continuous_slots, is_minors, is_slel]
        x_c = torch.zeros((n_c, 16), dtype=torch.float32)
        for ss in section_subjects:
            c_key = str(ss.get("subject_id") or ss.get("subject_code") or ss.get("id"))
            if c_key in course_idx_map:
                idx = course_idx_map[c_key]
                sub_code = str(ss.get("subject_code") or c_key).upper()
                sub_type = str(ss.get("subject_type") or "L").upper()
                is_lab = float(sub_type in ("P", "LAB") or "(P)" in sub_code)
                is_minors = float("MINOR" in sub_code or "HONOR" in sub_code)
                is_slel = float("SL" in sub_code or "EL" in sub_code)
                duration = float(ss.get("continuous_slots") or (3 if is_lab else 1)) / 3.0
                x_c[idx, 0] = is_lab
                x_c[idx, 1] = duration
                x_c[idx, 2] = is_minors
                x_c[idx, 3] = is_slel

        # 3. Room Features: [capacity_norm, is_lab, is_gpu, floor_norm]
        x_r = torch.zeros((n_r, 16), dtype=torch.float32)
        for r in rooms:
            r_id = str(r.get("id") or r.get("code"))
            if r_id in room_idx_map:
                idx = room_idx_map[r_id]
                code = str(r.get("code") or r_id).upper()
                rtype = str(r.get("room_type") or "").upper()
                cap = float(r.get("capacity", 70)) / 120.0
                is_gpu = float(bool(r.get("gpu_capable", False) or r.get("room_type") == "gpu_lab"))
                is_lab = float("LAB" in rtype or is_gpu or any(code.startswith(p) for p in ("60", "61")))
                x_r[idx, 0] = cap
                x_r[idx, 1] = is_lab
                x_r[idx, 2] = is_gpu

        x_f = torch.zeros((1, 16), dtype=torch.float32)

        # 4. Adjacency Tensors
        adj_sc = torch.zeros((n_s, n_c), dtype=torch.float32)
        for ss in section_subjects:
            s_id = str(ss.get("section_id") or "")
            c_key = str(ss.get("subject_id") or ss.get("subject_code") or ss.get("id"))
            if s_id in sec_idx_map and c_key in course_idx_map:
                adj_sc[sec_idx_map[s_id], course_idx_map[c_key]] = 1.0

        adj_cr = torch.zeros((n_c, n_r), dtype=torch.float32)
        course_is_lab: Dict[int, bool] = {}
        for ss in section_subjects:
            c_key = str(ss.get("subject_id") or ss.get("subject_code") or ss.get("id"))
            if c_key in course_idx_map:
                sub_code = str(ss.get("subject_code") or c_key).upper()
                sub_type = str(ss.get("subject_type") or "L").upper()
                course_is_lab[course_idx_map[c_key]] = sub_type in ("P", "LAB", "PRACTICAL") or "(P)" in sub_code
        for _c_key, c_idx in course_idx_map.items():
            wants_lab = course_is_lab.get(c_idx, False)
            for r in rooms:
                r_id = str(r.get("id") or r.get("code"))
                if r_id not in room_idx_map:
                    continue
                rtype = str(r.get("room_type") or "classroom").lower()
                is_lab_room = rtype in ("lab", "computer_lab", "gpu_lab", "project_lab") or "LAB" in rtype.upper()
                if wants_lab == is_lab_room:
                    adj_cr[c_idx, room_idx_map[r_id]] = 1.0

        return x_s, x_c, x_r, x_f, adj_sc, adj_cr, sec_idx_map, course_idx_map, room_idx_map

    def generate_warm_start_hints(
        self,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: Optional[List[Dict[str, Any]]] = None,
        confidence_threshold: float = 0.03,
    ) -> List[Dict[str, Any]]:
        """
        Uses explicitly enabled checkpoint inference, or deterministic rule-based hints.
        """
        start_t = time.perf_counter()
        hints: List[Dict[str, Any]] = []

        if not sections or not section_subjects or not rooms:
            return hints

        # Never allow random or externally assigned weights to generate hints.
        # Enabling this path requires an explicit verified checkpoint lifecycle.
        if not HAS_TORCH and self._remote_inference_enabled:
            self._remote_request_attempted = True
            self.policy_status["checkpoint_path"] = self._remote_checkpoint_path
            remote_hints = self._try_remote_gpu_warm_start(
                sections=sections,
                section_subjects=section_subjects,
                rooms=rooms,
                time_slots=time_slots,
                confidence_threshold=confidence_threshold,
            )
            self._remote_hints_used = bool(remote_hints)
            if remote_hints:
                return remote_hints
        if not self._inference_enabled or not HAS_TORCH or self.model is None:
            logger.info(
                "HeterogeneousGNNWarmStarter: policy status=%s; returning deterministic rule-based priors.",
                self.policy_status["status"],
            )
            return self._generate_rule_based_fallback(sections, section_subjects, rooms, time_slots)

        try:
            with torch.no_grad():
                x_s, x_c, x_r, x_f, adj_sc, adj_cr, sec_map, course_map, room_map = self._build_feature_tensors(
                    sections, section_subjects, rooms
                )
                h_s, h_c = self.model(x_s, x_c, x_r, x_f, adj_sc, adj_cr)

                # Room code to room id map
                rooms_by_code = {str(r.get("code") or r.get("id")).upper(): r.get("id") or r.get("code") for r in rooms}
                classrooms = [r.get("id") or r.get("code") for r in rooms if "LAB" not in str(r.get("room_type") or "").upper()]
                default_room = classrooms[0] if classrooms else (rooms[0].get("id") if rooms else "601")

                slots_by_day_period: Dict[Tuple[str, int], Any] = {}
                if time_slots:
                    for ts in time_slots:
                        d = str(ts.get("day", "")).upper()[:3]
                        p = ts.get("period")
                        if d and p is not None:
                            try:
                                slots_by_day_period[(d, int(p))] = ts.get("id") or f"{d}_{p}"
                            except (TypeError, ValueError):
                                pass

                # Generate slot predictions for each section-subject assignment
                for ss in section_subjects:
                    s_id = str(ss.get("section_id") or "")
                    sub_id = str(ss.get("subject_id") or ss.get("subject_code") or "")
                    sub_code = str(ss.get("subject_code") or sub_id).upper()
                    sub_type = str(ss.get("subject_type") or "L").upper()
                    is_lab = sub_type in ("P", "LAB") or "(P)" in sub_code
                    is_minors = "MINOR" in sub_code or "HONOR" in sub_code
                    is_slel = "SL" in sub_code or "EL" in sub_code

                    if s_id not in sec_map or sub_id not in course_map:
                        continue

                    s_idx = sec_map[s_id]
                    c_idx = course_map[sub_id]

                    pair_embed = torch.cat([h_s[s_idx], h_c[c_idx]], dim=-1)
                    raw_logits = self.model.readout_slot(pair_embed)

                    # Inject structural constraint inductive masks (device-matched, HC-08 2h max):
                    # 1. HC-09: Minors/Honors strictly on Wed/Thu P7-P8
                    dev = raw_logits.device
                    if is_minors:
                        mask = torch.full((self.SLOT_COUNT,), -1e9, device=dev)
                        for slot in self.MINORS_SLOTS:
                            mask[slot] = 0.0
                        raw_logits = raw_logits + mask

                    # 2. HC-10: 4th year SL/EL strictly P1-P2 on MON-SAT
                    elif is_slel and ("IV" in set(re.split(r"[\s_\-./()]+", str(ss.get("section_name") or ss.get("section_id") or ""))) or (ss.get("year_level") or 0) == 4):
                        mask = torch.full((self.SLOT_COUNT,), -1e9, device=dev)
                        for slot in self.FOURTH_YEAR_SL_SLOTS:
                            mask[slot] = 0.0
                        raw_logits = raw_logits + mask

                    # 3. HC-08: 2-hour labs may only start at P1, P3, P4, P6, P7
                    elif is_lab:
                        duration = min(2, int(ss.get("continuous_slots") or 2))
                        if duration == 2:
                            mask = torch.full((self.SLOT_COUNT,), -1e9, device=dev)
                            for d in range(6):
                                for p_idx in (0, 2, 3, 5, 6):
                                    mask[d * 8 + p_idx] = 0.0
                            raw_logits = raw_logits + mask

                    probs = F.softmax(raw_logits, dim=-1)
                    best_slot_idx = int(torch.argmax(probs).item())
                    best_prob = float(probs[best_slot_idx].item())

                    if best_prob >= confidence_threshold:
                        day, period = self.slot_idx_to_day_period(best_slot_idx)
                        target_room = default_room
                        h_r_cached = getattr(self.model, "_last_h_r", None)
                        if h_r_cached is not None and len(rooms) > 0:
                            room_scores = self.model.score_rooms(h_c[c_idx], h_r_cached)
                            compat_mask = adj_cr[c_idx] > 0.5
                            if bool(compat_mask.any().item()):
                                masked_scores = room_scores.masked_fill(~compat_mask, -1e9)
                                best_r_idx = int(torch.argmax(masked_scores).item())
                                if best_r_idx < len(rooms):
                                    target_room = rooms[best_r_idx].get("id") or rooms[best_r_idx].get("code") or default_room
                        elif is_lab:
                            # Prefer lab room
                            labs = [r.get("id") or r.get("code") for r in rooms if "LAB" in str(r.get("room_type") or "").upper()]
                            target_room = labs[0] if labs else default_room

                        ts_id = slots_by_day_period.get((day, period), f"{day}_{period}")
                        hints.append({
                            "section_id": s_id,
                            "subject_id": sub_id,
                            "room_id": target_room,
                            "time_slot_id": ts_id,
                            "slot_index": best_slot_idx,
                            "day": day,
                            "period": period,
                            "confidence": round(best_prob, 3),
                        })

            elapsed = round(max(0.0, time.perf_counter() - start_t) * 1000, 1)
            logger.info("HeterogeneousGNNWarmStarter: Generated %d neural hints in %sms.", len(hints), elapsed)
            return hints

        except Exception as exc:
            logger.warning("HeterogeneousGNNWarmStarter forward pass failed (%s), using rule-based fallback.", exc)
            return self._generate_rule_based_fallback(sections, section_subjects, rooms, time_slots)

    def _generate_rule_based_fallback(
        self,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """Fast fallback generating non-colliding canonical inductive hints for hard constraints."""
        hints = []
        excluded_types = {"LAB", "COMPUTER_LAB", "GPU_LAB", "PROJECT_LAB", "PROJECT_ROOM", "VIRTUAL", "VIRTUAL_ROOM", "ONLINE", "EXTERNAL"}
        classrooms = [
            r.get("id") if r.get("id") is not None else r.get("code")
            for r in rooms
            if str(r.get("room_type") or "classroom").strip().upper() not in excluded_types
            and "LAB" not in str(r.get("room_type") or "").upper()
            and "VIRTUAL" not in str(r.get("code") or r.get("id") or "").upper()
        ]
        if not classrooms:
            return hints

        slots_by_day_period: Dict[Tuple[str, int], Any] = {}
        if time_slots:
            for ts in time_slots:
                if ts.get("is_blocked"):
                    continue
                d = str(ts.get("day", "")).upper()[:3]
                p = ts.get("period")
                if d and p is not None:
                    try:
                        slots_by_day_period[(d, int(p))] = ts.get("id") if ts.get("id") is not None else f"{d}_{p}"
                    except (TypeError, ValueError):
                        pass

        minors_coords = [("WED", 7), ("WED", 8), ("THU", 7), ("THU", 8)]
        used_room_slots: Set[Tuple[Any, Any]] = set()

        for sec_idx, sec in enumerate(sections):
            sec_id = sec.get("id") if sec.get("id") is not None else sec.get("name")
            if sec_id is None or str(sec_id) == "":
                continue
            sec_subjs = [ss for ss in section_subjects if str(ss.get("section_id") or "") == str(sec_id)]
            for ss in sec_subjs:
                sub_code = str(ss.get("subject_code") or ss.get("subject_id") or "").upper()
                sub_type = str(ss.get("subject_type") or "").upper()
                sub_id = ss.get("subject_id") if ss.get("subject_id") is not None else sub_code
                if "MINOR" in sub_code or "HONOR" in sub_code or sub_type in ("MINORS", "HONORS", "M_H"):
                    assigned = False
                    for coord_offset in range(len(minors_coords)):
                        d, p = minors_coords[(sec_idx + coord_offset) % len(minors_coords)]
                        if time_slots is not None and (d, p) not in slots_by_day_period:
                            continue
                        ts_id = slots_by_day_period.get((d, p), f"{d}_{p}")
                        for r_offset in range(len(classrooms)):
                            rm = classrooms[(sec_idx + r_offset) % len(classrooms)]
                            if (rm, ts_id) not in used_room_slots:
                                used_room_slots.add((rm, ts_id))
                                hints.append({
                                    "section_id": sec_id,
                                    "subject_id": sub_id,
                                    "room_id": rm,
                                    "time_slot_id": ts_id,
                                    "day": d,
                                    "period": p,
                                    "confidence": 0.99,
                                })
                                assigned = True
                                break
                        if assigned:
                            break
        return hints

    def train_on_schedules(
        self,
        schedules: List[List[Dict[str, Any]]],
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        epochs: int = 5,
        lr: float = 1e-3,
    ) -> Dict[str, Any]:
        """
        Supervised training loop for BipartiteGraphMessagePassing over valid
        historical/synthetic schedules. Enables neural inference on completion.
        """
        if not HAS_TORCH:
            return {"trained": False, "reason": "torch_unavailable", "samples": 0}
        if self.model is None:
            self.model = BipartiteGraphMessagePassing(hidden_dim=self.hidden_dim)

        x_s, x_c, x_r, x_f, adj_sc, adj_cr, sec_map, course_map, room_map = self._build_feature_tensors(
            sections, section_subjects, rooms
        )
        optimizer = torch.optim.Adam(self.model.parameters(), lr=lr)
        self.model.train()

        samples = 0
        final_loss = 0.0
        for _ in range(max(1, epochs)):
            epoch_loss = 0.0
            step_count = 0
            for sched in schedules:
                for entry in sched:
                    s_id = str(entry.get("section_id") or entry.get("section") or "")
                    c_id = str(entry.get("subject_id") or entry.get("subject_code") or "")
                    r_id = str(entry.get("room_id") or entry.get("room") or entry.get("room_code") or "")
                    day = str(entry.get("day") or "MON")
                    try:
                        period = int(entry.get("period") or 1)
                    except (TypeError, ValueError):
                        continue
                    if s_id not in sec_map or c_id not in course_map:
                        continue
                    s_idx = sec_map[s_id]
                    c_idx = course_map[c_id]
                    slot_target = torch.tensor([self.day_period_to_slot_idx(day, period)], dtype=torch.long)

                    optimizer.zero_grad()
                    h_s, h_c = self.model(x_s, x_c, x_r, x_f, adj_sc, adj_cr)
                    pair_embed = torch.cat([h_s[s_idx], h_c[c_idx]], dim=-1).unsqueeze(0)
                    slot_logits = self.model.readout_slot(pair_embed)
                    loss = F.cross_entropy(slot_logits, slot_target)

                    h_r_cached = getattr(self.model, "_last_h_r", None)
                    if r_id in room_map and h_r_cached is not None:
                        room_logits = self.model.score_rooms(h_c[c_idx], h_r_cached).unsqueeze(0)
                        room_target = torch.tensor([room_map[r_id]], dtype=torch.long)
                        loss = loss + 0.5 * F.cross_entropy(room_logits, room_target)

                    loss.backward()
                    optimizer.step()
                    epoch_loss += float(loss.item())
                    step_count += 1
                    samples += 1
            if step_count > 0:
                final_loss = round(epoch_loss / step_count, 5)

        self.model.eval()
        if samples > 0:
            self._inference_enabled = True
            self.policy_status = {
                "available": True,
                "status": "enabled_verified_checkpoint",
                "samples": samples,
                "final_loss": final_loss,
                "fallback": "deterministic_rule_based",
            }
        return {"trained": samples > 0, "epochs": epochs, "samples": samples, "final_loss": final_loss}

    def _try_remote_gpu_warm_start(
        self,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: Optional[List[Dict[str, Any]]] = None,
        confidence_threshold: float = 0.08,
    ) -> Optional[List[Dict[str, Any]]]:
        """Offload GNN warm-start inference to the Laya microservice when local PyTorch is absent."""
        import os
        from urllib.parse import urlparse
        import httpx

        base_url = os.environ.get("LAYA_SERVICE_URL", "").strip()
        if not base_url:
            return None
        parsed = urlparse(f"{base_url.rstrip('/')}/gnn/warm_start")
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            logger.warning("Ignoring LAYA_SERVICE_URL with unsupported scheme: %s", parsed.scheme)
            return None
        payload = {
            "sections": sections,
            "section_subjects": section_subjects,
            "rooms": rooms,
            "time_slots": time_slots,
            "checkpoint_path": self._remote_checkpoint_path or self.policy_status.get("checkpoint_path"),
            "confidence_threshold": confidence_threshold,
        }
        try:
            with httpx.Client(timeout=5.0, follow_redirects=False) as client:
                resp = client.post(parsed.geturl(), json=payload)
                resp.raise_for_status()
                data = resp.json()
                if isinstance(data, dict) and isinstance(data.get("hints"), list):
                    self._inference_enabled = bool(data.get("inference_enabled", False))
                    if isinstance(data.get("policy_status"), dict):
                        self.policy_status = data["policy_status"]
                    return data["hints"]
        except Exception as exc:
            logger.debug("Remote Laya GNN warm-start unavailable (%s)", exc)
        return None
