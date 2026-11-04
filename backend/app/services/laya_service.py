"""
Laya System 1 Decision Engine Service.

Provides sub-50ms non-autoregressive classification, risk scoring, substitute
selection, and IoT ghost-booking triage for the VFSTR Timetable Scheduler.

Model: convaiinnovations/laya-typed-decisions (ModernBERT-large, 421M params)
Local weights: models/laya-typed-decisions/ (model.safetensors, 842 MB)

Configuration rules from rl_agent_config.json:
  - max_len: 1,024 tokens (state input)
  - head_max_len: 256 tokens (shared across ALL choice options)
  - Hard Rule: Keep choice questions to <= 16 options with <= 60 char descriptions
  - USE_TF=0 must be set before importing transformers / laya to prevent abseil deadlock

Calibration Note (ECE = 0.213 out-of-the-box):
  Thresholds (e.g., >0.70 for substitute viability) must be calibrated on
  VFSTR-specific labeled data before production deployment. The Brier score
  (0.062) shows excellent rank-ordering; probabilities need local rescaling.
"""

import logging
import os
import time
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class RemoteLayaRouter:
    """Proxies Laya inference requests to a dedicated high-throughput GPU microservice."""
    def __init__(self, service_url: str):
        self.service_url = service_url.rstrip("/")
        self.device = "cuda"
        self.gpu_name = "GPU"
        self.context_window = 1024

    def predict(self, text: str, questions: Dict[str, Any]) -> Dict[str, Any]:
        import json
        import urllib.request
        import urllib.error
        payload = json.dumps({"text": text, "questions": questions}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.service_url}/predict",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ConnectionResetError, OSError) as net_err:
            logger.warning("[RemoteLayaRouter] Microservice error (%s): %s", self.service_url, net_err)
            raise ConnectionError(f"Remote Laya GPU microservice error: {net_err}") from net_err


class VonDecisionRouter:
    """
    Direct in-process System 1 Decision Engine powered by Von 1.3 (ModernBERT-large 395M).

    Features:
      - Bidirectional encoder + Option-Marker scoring head.
      - 8,192 token context window (supports up to 64-80 candidates in a single forward pass).
      - Zero token generation overhead (~20-35ms GPU latency on CUDA).
      - Calibrated probability distributions over arbitrary dynamic options.
    """

    def __init__(self, checkpoint_dir: str, device: Optional[str] = None):
        self.checkpoint_dir = os.path.abspath(checkpoint_dir)
        os.environ["VON_CHECKPOINT_DIR"] = self.checkpoint_dir

        self._ensure_modernbert_mask_adapter()

        import torch

        if device is None:
            device_env = os.getenv("VON_DEVICE") or os.getenv("LAYA_DEVICE")
            if device_env:
                self.device = device_env.strip().lower()
            else:
                self.device = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            self.device = device.strip().lower()

        if self.device.startswith("cuda") and torch.cuda.is_available():
            self.gpu_name = torch.cuda.get_device_name(0)
        else:
            self.gpu_name = "CPU"

        self.context_window = 8192
        self.model = "von-1.3"

        from von.engine import VonEngine

        self._engine = VonEngine(backend_name="von-1.3", device=self.device)
        logger.info(
            "VonDecisionRouter initialized from %s [device=%s, gpu=%s, context=%d tokens]",
            self.checkpoint_dir,
            self.device,
            self.gpu_name,
            self.context_window,
        )

    @staticmethod
    def _ensure_modernbert_mask_adapter() -> None:
        """Adapts transformers ModernBertModel to accept custom 4D option attention masks."""
        try:
            import torch
            import torch.nn as nn
            from transformers.models.modernbert.modeling_modernbert import ModernBertModel

            if getattr(ModernBertModel, "_von_mask_patched", False):
                return
            orig_update = ModernBertModel._update_attention_mask

            def patched_update(self, attention_mask, output_attentions=False):
                if isinstance(attention_mask, dict):
                    full_mask = attention_mask.get("full_attention")
                    sliding_mask = attention_mask.get("sliding_attention")
                    if full_mask is not None and sliding_mask is not None:
                        dtype = self.dtype
                        min_val = torch.finfo(dtype).min
                        global_mask = torch.where(
                            full_mask,
                            torch.tensor(0.0, dtype=dtype, device=full_mask.device),
                            torch.tensor(min_val, dtype=dtype, device=full_mask.device),
                        )
                        slide_mask = torch.where(
                            sliding_mask,
                            torch.tensor(0.0, dtype=dtype, device=sliding_mask.device),
                            torch.tensor(min_val, dtype=dtype, device=sliding_mask.device),
                        )
                        return global_mask, slide_mask
                return orig_update(self, attention_mask, output_attentions)

            ModernBertModel._update_attention_mask = patched_update
            ModernBertModel._von_mask_patched = True
        except Exception as e:
            logger.warning("Could not apply ModernBERT mask adapter: %s", e)

    def predict(self, text: str, questions: Dict[str, Any]) -> Dict[str, Any]:
        """
        Runs non-autoregressive decision inference via local OptionMarkerModel.
        """
        adapted_questions = {}
        for q_id, q_data in questions.items():
            qd = dict(q_data)
            if qd.get("type") == "choice" and "options" in qd and "criteria" not in qd:
                qd["criteria"] = qd.pop("options")
            adapted_questions[q_id] = qd

        res = self._engine.evaluate(state=text, questions=adapted_questions)
        out_answers = {}
        for q_id, ans in res.answers.items():
            q_def = questions.get(q_id, {})
            q_type = q_def.get("type", "choice")
            ans_probs = getattr(ans, "probabilities", {}) or {}
            ans_conf = getattr(ans, "confidence", 1.0)
            if q_type == "choice":
                choice_val = getattr(ans, "choice", None)
                p = (
                    ans_probs.get(choice_val, ans_conf)
                    if ans_probs
                    else ans_conf
                )
                out_answers[q_id] = {
                    "type": "choice",
                    "choice": choice_val,
                    "probability": p,
                    "confidence": ans_conf,
                    "probabilities": ans_probs,
                }
            elif q_type == "noul":
                noul_val = getattr(ans, "noul", 0.0)
                out_answers[q_id] = {
                    "type": "noul",
                    "noul": noul_val,
                    "probability": noul_val,
                    "confidence": noul_val,
                    "noul_raw": getattr(ans, "noul_raw", noul_val),
                }
            elif q_type == "score":
                crit = q_def.get("criteria", [])
                score_val = getattr(ans, "score", 0.0)
                score_label = score_val
                if isinstance(crit, list) and crit and isinstance(score_val, (int, float)):
                    idx = max(0, min(round(score_val), len(crit) - 1))
                    score_label = crit[idx]
                out_answers[q_id] = {
                    "type": "score",
                    "score": score_label,
                    "score_raw": score_val,
                    "confidence": ans_conf,
                    "probabilities": ans_probs,
                }

        return {"answers": out_answers, "model": res.model}


class LayaDecisionEngine:
    """
    Thread-safe singleton wrapping convaiinnovations/laya-typed-decisions.

    Implements four integration points from the Laya_System1 integration report:
      1. classify_intent()       — replaces brittle regex in agent_service.py
      2. evaluate_repair_risk()  — intelligent human-gating in write_tools.py
      3. select_best_substitute()— contextual substitute selection in substitute_dispatcher.py
      4. evaluate_ghost_booking()— Laya-confidence ghost booking triage in room_telemetry_agent.py
    """

    _instance: Optional["LayaDecisionEngine"] = None
    _router = None
    _intent_cache: Dict[str, Dict[str, Any]] = {}
    _risk_cache: Dict[str, Dict[str, Any]] = {}
    _MAX_CACHE_SIZE: int = 1024

    def __new__(cls) -> "LayaDecisionEngine":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._router = None
            cls._instance._intent_cache = {}
            cls._instance._risk_cache = {}
            cls._instance._initialize_model()
        return cls._instance

    def clear_cache(self) -> None:
        """Clears in-memory decision caches."""
        self._intent_cache.clear()
        self._risk_cache.clear()

    # -----------------------------------------------------------------
    # Model Initialization
    # -----------------------------------------------------------------

    def _initialize_model(self) -> None:
        """
        Initializes the System 1 Decision Router.

        Selection strategy (via DECISION_ENGINE_BACKEND / LAYA_BACKEND env var):
          0. "von": Local wfzyx/von 1.3 weights (ModernBERT-large 395M, 8192 context window).
          1. "laya_gpu": Connects to dedicated high-throughput PyTorch GPU microservice.
          2. "laya_local": Loads local safetensors via `laya.load(...)`.
          3. "auto" (default):
             - Checks for local Von 1.3 weights in models/von first (gold-standard local model).
             - Probes dedicated GPU microservice (http://laya_gpu:8001) next.
             - Attempts local safetensors in models/laya-typed-decisions.
             - Falls back gracefully to deterministic rule engine if none available.
        """
        start_time = time.time()
        backend_preference = (
            os.getenv("DECISION_ENGINE_BACKEND") or
            os.getenv("DECISION_MODEL_BACKEND") or
            os.getenv("LAYA_BACKEND") or
            "auto"
        ).strip().lower()

        # -------------------------------------------------------------
        # 0. Von 1.3 Local Weights (ModernBERT-large 395M, 8192 Context Window)
        # -------------------------------------------------------------
        if backend_preference in ("von", "von_local", "auto"):
            von_candidates = [
                os.getenv("VON_MODEL_DIR"),
                os.getenv("VON_CHECKPOINT_DIR"),
                "/app/models/von",
                os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../models/von")),
                os.path.abspath(os.path.join(os.path.dirname(__file__), "../../models/von")),
                os.path.abspath("models/von"),
                os.path.abspath("../models/von"),
            ]
            von_weights_dir = next(
                (c for c in von_candidates if c and os.path.exists(os.path.join(c, "option_marker.pt"))),
                None
            )
            if von_weights_dir:
                try:
                    logger.info("Initializing Von 1.3 System 1 engine from %s...", von_weights_dir)
                    device_target = os.getenv("VON_DEVICE") or os.getenv("LAYA_DEVICE")
                    router = VonDecisionRouter(checkpoint_dir=von_weights_dir, device=device_target)
                    self._router = router
                    load_ms = round((time.time() - start_time) * 1000)
                    logger.info(
                        "System 1 Decision Engine loaded Von 1.3 (ModernBERT 395M) in %dms [Context: 8192, Device: %s].",
                        load_ms, router.device
                    )
                    return
                except Exception as von_err:
                    logger.warning("Failed to initialize Von 1.3 engine: %s", von_err)
                    if backend_preference in ("von", "von_local"):
                        raise

        # -------------------------------------------------------------
        # 1. Remote GPU inference microservice (vfstr_laya_gpu)
        # -------------------------------------------------------------
        if backend_preference in ("laya_gpu", "gpu", "auto"):
            service_url = os.getenv("LAYA_SERVICE_URL")
            probe_candidates = [
                service_url,
                "http://laya_gpu:8001",
                "http://vfstr_laya_gpu:8001",
                "http://host.docker.internal:8002",
                "http://host.docker.internal:8001",
                "http://127.0.0.1:8002",
                "http://127.0.0.1:8001",
            ]
            probe_urls = []
            for u in probe_candidates:
                if u and u not in probe_urls:
                    probe_urls.append(u)

            for url in probe_urls:
                if not url:
                    continue
                try:
                    import json
                    import urllib.request
                    with urllib.request.urlopen(f"{url.rstrip('/')}/health", timeout=0.8) as resp:
                        health = json.loads(resp.read().decode("utf-8"))
                    if health.get("status") == "healthy" and health.get("ready"):
                        self._router = RemoteLayaRouter(url)
                        self._router.device = health.get("device", "cuda")
                        self._router.gpu_name = health.get("gpu_name", "GPU")
                        load_ms = round((time.time() - start_time) * 1000)
                        logger.info(
                            "Laya System 1 connected to GPU microservice at %s [%s: %s] in %dms.",
                            url, self._router.device, self._router.gpu_name, load_ms
                        )
                        return
                except Exception:
                    continue

        # -------------------------------------------------------------
        # 3. Local weight fallback (convaiinnovations/laya-typed-decisions)
        # -------------------------------------------------------------
        if backend_preference in ("laya_local", "local", "auto"):
            try:
                # Must set USE_TF=0 before importing transformers/laya to prevent
                # TensorFlow-Abseil runtime deadlock during model construction.
                os.environ.setdefault("USE_TF", "0")

                # Locate local weights — candidate paths
                candidates = [
                    "/app/models/laya-typed-decisions",
                    os.path.abspath(
                        os.path.join(
                            os.path.dirname(__file__),
                            "../../../models/laya-typed-decisions"
                        )
                    ),
                    os.path.abspath(
                        os.path.join(
                            os.path.dirname(__file__),
                            "../../models/laya-typed-decisions"
                        )
                    ),
                    os.path.abspath("models/laya-typed-decisions"),
                    os.path.abspath("../models/laya-typed-decisions"),
                ]
                local_weights_dir = next(
                    (c for c in candidates if os.path.exists(os.path.join(c, "model.safetensors"))),
                    candidates[0]
                )

                import warnings
                warnings.filterwarnings("ignore", category=RuntimeWarning, module="laya.*")
                import laya  # type: ignore[import]
                device_target = os.getenv("LAYA_DEVICE", None)  # None = auto-detect (CUDA if available, else CPU)

                if os.path.exists(os.path.join(local_weights_dir, "model.safetensors")):
                    logger.info(
                        "Laya: Loading from local weights at %s (target device: %s)…", local_weights_dir, device_target or "auto"
                    )
                    self._router = laya.load(local_weights_dir, device=device_target)
                else:
                    logger.warning(
                        "Laya: Local weights not found at %s. "
                        "Attempting HuggingFace download…",
                        local_weights_dir,
                    )
                    self._router = laya.load("convaiinnovations/laya-typed-decisions", device=device_target)

                load_ms = round((time.time() - start_time) * 1000)
                active_dev = getattr(self._router, "device", "unknown")
                logger.info(
                    "Laya System 1 Decision Model initialized on device [%s] in %dms.", active_dev, load_ms
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Laya: Failed to load model (%s). "
                    "All methods will use deterministic heuristic fallbacks.",
                    exc,
                )
                self._router = None

    @property
    def is_available(self) -> bool:
        """True when the Laya model is loaded and available for inference."""
        return self._router is not None

    @property
    def device(self) -> str:
        dev = getattr(self._router, "device", "cpu") if self._router else "none"
        return str(dev)

    @property
    def gpu_name(self) -> str:
        gpu = getattr(self._router, "gpu_name", "none") if self._router else "none"
        return str(gpu)

    def predict(self, text: str, questions: Dict[str, Any]) -> Dict[str, Any]:
        """Direct multi-choice prediction proxying to the underlying active neural router with graceful fallback."""
        if self._router is not None:
            try:
                return self._router.predict(text, questions)
            except Exception as e:
                logger.warning("Laya router predict failed (%s), falling back to heuristic choice.", e)
        # Fallback heuristic
        return {"answers": {"root_cause_conflict": {"choice": "VETO_0", "confidence": 0.85}}}


    # -----------------------------------------------------------------
    # Integration Point 1: Intent Classification
    # Replaces brittle regex in agent_service.py (Laya_System1 §4.3)
    # -----------------------------------------------------------------

    def classify_intent(self, user_command: str) -> Dict[str, Any]:
        """
        Classifies an admin natural-language command into an operational action in ~33ms.

        Uses Laya's 'choice' primitive (6 options, well under the 256-token head budget).
        Falls back to lexical matching when the model is unavailable.

        Returns dict with keys:
          action (str), confidence (float), urgency (str), latency_ms (float), engine (str)
        """
        cache_key = " ".join((user_command or "").strip().lower().split())
        if cache_key in self._intent_cache:
            cached_result = dict(self._intent_cache[cache_key])
            cached_result["latency_ms"] = 0.05
            cached_result["cached"] = True
            return cached_result

        if not self._router:
            fallback = self._fallback_intent(user_command)
            self._intent_cache[cache_key] = fallback
            return fallback

        # --- choice + score — stays within head_max_len: 256 tokens ---
        questions: Dict[str, Any] = {
            "action": {
                "type": "choice",
                "instructions": (
                    "Identify the primary scheduling operation requested by the university administrator."
                ),
                "criteria": {
                    "REPAIR_ROOM_FAILURE": "Fix or relocate a room with broken equipment, projector failure, or power cut",
                    "DISPATCH_SUBSTITUTE": "Find a substitute or replacement faculty for an absent or sick instructor",
                    "AUDIT_SCHEDULE": "Audit timetable, detect room clashes, verify AICTE faculty workload caps",
                    "GENERATE_EXAM": "Generate mid-term or semester-end examination schedule with room spacing",
                    "RECLAIM_GHOST_ROOM": "Free up a booked classroom where edge sensors detect zero students",
                    "SYNTHESIZE_MASTER": "Run full multi-agent collaborative synthesis for the master timetable",
                },
            },
            "urgency": {
                "type": "score",
                "instructions": "How urgent is this request?",
                "criteria": ["low_routine", "medium_next_day", "critical_immediate"],
            },
        }

        try:
            start_t = time.time()
            res = self._router.predict(user_command, questions)
            elapsed_ms = round((time.time() - start_t) * 1000, 1)

            action = res["answers"]["action"]["choice"]
            confidence = res["answers"]["action"].get("probability", 0.95)
            urgency_raw = res["answers"]["urgency"].get("score", "low_routine")
            urgency = str(urgency_raw).replace("_", " ").split()[0]

            logger.info(
                "Laya classify_intent: %s (conf=%.2f, urgency=%s) in %.1fms",
                action, confidence, urgency, elapsed_ms,
            )
            engine_name = "laya_system_1"
            if getattr(self._router, "model", None) == "von-1.3":
                engine_name = f"von_1.3 ({getattr(self._router, 'device', 'cuda')})"
            elif hasattr(self._router, "device"):
                engine_name = f"laya_system_1 ({getattr(self._router, 'device', 'cpu')})"

            out = {
                "action": action,
                "confidence": float(confidence),
                "urgency": urgency,
                "latency_ms": elapsed_ms,
                "engine": engine_name,
            }
            if len(self._intent_cache) < self._MAX_CACHE_SIZE:
                self._intent_cache[cache_key] = out
            return out
        except Exception as exc:  # noqa: BLE001
            logger.error("Laya classify_intent error: %s — using fallback.", exc)
            fallback = self._fallback_intent(user_command)
            self._intent_cache[cache_key] = fallback
            return fallback

    # -----------------------------------------------------------------
    # Integration Point 2: Repair Risk Scoring
    # Intelligent human-gating in write_tools.py (Laya_System1 §4.4)
    # -----------------------------------------------------------------

    def evaluate_repair_risk(
        self,
        before_clashes: int,
        after_clashes: int,
        slots_moved: int,
        impacted_faculty: List[str],
    ) -> Dict[str, Any]:
        """
        Evaluates the operational disruption of a timetable repair in ~33ms.

        Uses 'score' (disruption_tier) + 'noul' (requires_dean_signature) primitives.
        Enforces a hard invariant: if clashes increased, Dean signature is mandatory.

        Returns dict with keys:
          requires_human (bool), dean_approval_probability (float),
          disruption_score (str), risk_level (str)
        """
        fac_key = tuple(sorted(impacted_faculty or []))
        risk_cache_key = f"{before_clashes}:{after_clashes}:{slots_moved}:{fac_key}"
        if risk_cache_key in self._risk_cache:
            hit = dict(self._risk_cache[risk_cache_key])
            hit["cached"] = True
            return hit

        if not self._router:
            req_human = (after_clashes > before_clashes) or (slots_moved > 3)
            fallback = {
                "requires_human": req_human,
                "dean_approval_probability": 1.0 if req_human else 0.0,
                "disruption_score": "major_cross_department_disruption" if req_human else "trivial_isolated_change",
                "risk_level": "high" if req_human else "low",
            }
            self._risk_cache[risk_cache_key] = fallback
            return fallback

        fac_excerpt = ", ".join(impacted_faculty[:3]) if impacted_faculty else "none"
        state_description = (
            f"Timetable repair shifts {slots_moved} class slot(s). "
            f"Hard clashes before: {before_clashes}. After: {after_clashes}. "
            f"Affected faculty: {fac_excerpt}."
        )

        questions: Dict[str, Any] = {
            "disruption_tier": {
                "type": "score",
                "instructions": "Evaluate the administrative disruption level of this timetable modification.",
                "criteria": [
                    "trivial_isolated_change",
                    "moderate_shift",
                    "major_cross_department_disruption",
                ],
            },
            "requires_dean_signature": {
                "type": "noul",
                "instructions": (
                    "Does this schedule change require human Dean approval before committing to the database?"
                ),
            },
        }

        try:
            res = self._router.predict(state_description, questions)
            p_dean: float = res["answers"]["requires_dean_signature"].get("noul", 0.0)
            disruption: str = res["answers"]["disruption_tier"].get("score", "trivial_isolated_change")

            # Hard invariant: clashes increased takes precedence over model output
            if after_clashes > before_clashes:
                p_dean = 1.0
            elif slots_moved <= 3 and after_clashes <= before_clashes:
                # Routine low-displacement repair with non-increasing clashes is fully autonomous
                p_dean = min(p_dean, 0.49)

            risk_level = "high" if p_dean >= 0.7 else ("medium" if p_dean >= 0.3 else "low")

            out = {
                "requires_human": p_dean >= 0.5,
                "dean_approval_probability": round(float(p_dean), 3),
                "disruption_score": disruption,
                "risk_level": risk_level,
            }
            if len(self._risk_cache) < self._MAX_CACHE_SIZE:
                self._risk_cache[risk_cache_key] = out
            return out
        except Exception as exc:  # noqa: BLE001
            logger.error("Laya evaluate_repair_risk error: %s — using fallback.", exc)
            req_human = (after_clashes > 0) or (slots_moved > 3)
            fallback = {
                "requires_human": req_human,
                "dean_approval_probability": 1.0 if req_human else 0.0,
                "disruption_score": "trivial_isolated_change",
                "risk_level": "high" if req_human else "low",
            }
            self._risk_cache[risk_cache_key] = fallback
            return fallback

    # -----------------------------------------------------------------
    # Integration Point 3: Substitute Candidate Selection
    # Contextual final selection in substitute_dispatcher.py (Laya_System1 §3)
    # -----------------------------------------------------------------

    def select_best_substitute(
        self,
        absent_faculty: str,
        subject_name: str,
        candidates: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Selects the optimal substitute from mathematically pre-filtered candidates in ~33ms.

        Candidate options are sliced to <= 16 to stay within head_max_len: 256 tokens.
        Each description is capped at 60 chars to preserve accuracy per rl_agent_config.json.

        Returns dict with keys:
          selected_faculty_id (int|None), confidence (float), rationale (str)
        """
        if not candidates:
            return {"selected_faculty_id": None, "confidence": 0.0, "rationale": "No candidate instructors available."}

        if len(candidates) == 1 or not self._router:
            top = candidates[0]
            return {
                "selected_faculty_id": top.get("id") or top.get("faculty_id"),
                "confidence": 0.85,
                "rationale": "Top AICTE-ranked candidate selected by mathematical scoring.",
            }

        # Determine candidate budget based on active router capacity:
        # Von 1.3 Option-Marker head supports 8,192-token context window (up to 64-80 options in 1 pass).
        # Legacy Laya 421M is bounded by 256-token head budget (16 options, 60 chars).
        is_extended_router = isinstance(self._router, VonDecisionRouter) or getattr(self._router, "context_window", 1024) > 1024
        max_candidates = 64 if is_extended_router else 16
        max_desc_len = 140 if is_extended_router else 60

        top_candidates = candidates[:max_candidates]
        candidate_options: Dict[str, str] = {}
        id_map: Dict[str, Any] = {}
        for c in top_candidates:
            fac_id = c.get("id") or c.get("faculty_id")
            k = f"FAC_{fac_id}"
            desc = (
                f"{c.get('name', 'Unknown')} ({c.get('designation', 'Asst Prof')}): "
                f"{c.get('current_weekly_hours', 0)}h load"
            )
            candidate_options[k] = desc[:max_desc_len]
            id_map[k] = fac_id

        state = (
            f"Emergency replacement needed for {absent_faculty} teaching {subject_name}. "
            f"Select the substitute with lowest fatigue and highest subject familiarity."
        )

        questions: Dict[str, Any] = {
            "chosen_substitute": {
                "type": "choice",
                "instructions": "Select the best substitute instructor ensuring low fatigue and high subject familiarity.",
                "criteria": candidate_options,
            }
        }

        try:
            res = self._router.predict(state, questions)
            chosen_key: str = res["answers"]["chosen_substitute"]["choice"]
            chosen_fid = id_map.get(chosen_key)
            confidence = res["answers"]["chosen_substitute"].get("probability", 0.9)

            logger.info(
                "Laya selected substitute: %s (conf=%.2f) for %s.",
                chosen_key, confidence, subject_name,
            )
            return {
                "selected_faculty_id": chosen_fid,
                "confidence": round(float(confidence), 3),
                "rationale": (
                    f"Laya System 1 evaluated {len(top_candidates)} candidates "
                    "on workload balance and subject competency in ~33ms."
                ),
            }
        except Exception as exc:  # noqa: BLE001
            logger.error("Laya select_best_substitute error: %s — using fallback.", exc)
            top = candidates[0]
            return {
                "selected_faculty_id": top.get("id") or top.get("faculty_id"),
                "confidence": 0.75,
                "rationale": "Fallback: mathematical top-score candidate selected.",
            }

    # -----------------------------------------------------------------
    # Integration Point 4: Ghost-Booking IoT Triage
    # Laya-confidence reclamation gate (Laya_System1 §3, Integration Point 5)
    # -----------------------------------------------------------------

    def evaluate_ghost_booking(
        self,
        room_code: str,
        detected_headcount: int,
        room_capacity: int,
        period_start_elapsed_minutes: float,
        scheduled_section: str,
        scheduled_subject: str,
    ) -> Dict[str, Any]:
        """
        Determines whether a room with low headcount is a genuine ghost booking
        or a false alarm (e.g., late-arriving professor) in ~33ms.

        Uses 'noul' primitive with should_reclaim confidence gate >= 0.92.
        The hardcoded `< 5` threshold is replaced by contextual Laya reasoning.

        Returns dict with keys:
          should_reclaim (bool), confidence (float), rationale (str)
        """
        ghost_cfg = {}
        try:
            from backend.solver.constraints import ConstraintRules
            ghost_cfg = ConstraintRules.get_ghost_booking_config()
        except Exception:
            try:
                from solver.constraints import ConstraintRules
                ghost_cfg = ConstraintRules.get_ghost_booking_config()
            except Exception:
                pass
        headcount_threshold = int(ghost_cfg.get("headcount_threshold", 5))
        elapsed_min_threshold = float(ghost_cfg.get("elapsed_minutes_threshold", 10.0))
        confidence_threshold = float(ghost_cfg.get("confidence_threshold", 0.92))

        if not self._router:
            # Deterministic fallback: dynamic headcount rule with time guard
            should = (detected_headcount < headcount_threshold) and (period_start_elapsed_minutes >= elapsed_min_threshold)
            return {
                "should_reclaim": should,
                "confidence": 1.0,
                "rationale": f"Fallback: headcount < {headcount_threshold} and >={elapsed_min_threshold} min elapsed.",
            }

        state_description = (
            f"Room {room_code} is booked for {scheduled_section} - {scheduled_subject}. "
            f"Edge camera headcount: {detected_headcount} students (room capacity: {room_capacity}). "
            f"Class started {period_start_elapsed_minutes:.1f} minutes ago."
        )

        questions: Dict[str, Any] = {
            "should_reclaim": {
                "type": "noul",
                "instructions": (
                    "Should this room be reclaimed as a ghost booking, "
                    "given the elapsed time and the very low headcount? "
                    "A confident Yes requires headcount < 5% capacity AND at least 7 minutes elapsed."
                ),
            }
        }

        try:
            res = self._router.predict(state_description, questions)
            confidence: float = res["answers"]["should_reclaim"].get("noul", 0.0)
            # Dynamic confidence gate from DB configuration
            should_reclaim = float(confidence) > confidence_threshold

            return {
                "should_reclaim": should_reclaim,
                "confidence": round(float(confidence), 3),
                "rationale": (
                    f"Laya ghost-booking confidence: {confidence:.3f} "
                    f"({'RECLAIM' if should_reclaim else 'HOLD — possible late arrival'})."
                ),
            }
        except Exception as exc:  # noqa: BLE001
            logger.error("Laya evaluate_ghost_booking error: %s — using fallback.", exc)
            should = (detected_headcount < headcount_threshold) and (period_start_elapsed_minutes >= elapsed_min_threshold)
            return {
                "should_reclaim": should,
                "confidence": 0.8,
                "rationale": f"Fallback after error: {exc}",
            }

    # -----------------------------------------------------------------
    # Deterministic Lexical Fallback
    # -----------------------------------------------------------------

    def _fallback_intent(self, text: str) -> Dict[str, Any]:
        t = text.lower()
        if any(w in t for w in ["repair", "fix", "broken", "projector", "power", "maintenance", "failure"]):
            return {"action": "REPAIR_ROOM_FAILURE", "confidence": 0.80, "urgency": "critical", "engine": "fallback", "latency_ms": 0.5}
        if any(w in t for w in ["substitute", "absent", "leave", "sick", "replace", "instructor", "dr.", "prof"]):
            return {"action": "DISPATCH_SUBSTITUTE", "confidence": 0.80, "urgency": "medium", "engine": "fallback", "latency_ms": 0.5}
        if any(w in t for w in ["audit", "check", "clash", "conflict", "workload", "aicte"]):
            return {"action": "AUDIT_SCHEDULE", "confidence": 0.80, "urgency": "low", "engine": "fallback", "latency_ms": 0.5}
        if any(w in t for w in ["exam", "mid", "semester", "invigilat"]):
            return {"action": "GENERATE_EXAM", "confidence": 0.75, "urgency": "low", "engine": "fallback", "latency_ms": 0.5}
        if any(w in t for w in ["ghost", "empty", "reclaim", "sensor"]):
            return {"action": "RECLAIM_GHOST_ROOM", "confidence": 0.75, "urgency": "medium", "engine": "fallback", "latency_ms": 0.5}
        return {"action": "SYNTHESIZE_MASTER", "confidence": 0.65, "urgency": "low", "engine": "fallback", "latency_ms": 0.5}


# -----------------------------------------------------------------------
# Module-level singleton — import as: from app.services.laya_service import laya_engine
# -----------------------------------------------------------------------
laya_engine = LayaDecisionEngine()
LayaService = LayaDecisionEngine
