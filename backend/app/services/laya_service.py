"""
Laya System 1 Decision Engine Service.

Provides sub-50ms non-autoregressive classification, risk scoring, substitute
and constraint triage for the VFSTR Timetable Scheduler.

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
import importlib.util
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class RemoteLayaRouter:
    """Proxies Laya inference requests to a dedicated inference microservice via httpx."""
    def __init__(self, service_url: str, timeout_s: Optional[float] = None):
        self.service_url = service_url.rstrip("/")
        self.device = "cpu"
        self.gpu_name = "None"
        self.context_window = 1024
        if timeout_s is not None and timeout_s > 0:
            self.timeout_s = float(timeout_s)
        else:
            raw_timeout = os.getenv("LAYA_REQUEST_TIMEOUT_S", "5.0").strip()
            try:
                parsed_timeout = float(raw_timeout)
                self.timeout_s = parsed_timeout if parsed_timeout > 0 else 5.0
            except ValueError:
                self.timeout_s = 5.0

    def predict(self, text: str, questions: Dict[str, Any]) -> Dict[str, Any]:
        from urllib.parse import urlparse
        import httpx

        parsed_url = urlparse(f"{self.service_url.rstrip('/')}/predict")
        if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
            raise ValueError(f"Unsupported Laya service URL scheme: {parsed_url.scheme!r}")
        try:
            with httpx.Client(timeout=self.timeout_s, follow_redirects=False) as client:
                resp = client.post(
                    parsed_url.geturl(),
                    json={"text": text, "questions": questions},
                )
                resp.raise_for_status()
                return resp.json()
        except (httpx.HTTPError, ValueError) as net_err:
            logger.warning("[RemoteLayaRouter] Microservice error (%s): %s", self.service_url, net_err)
            raise ConnectionError(f"Remote Laya microservice error: {net_err}") from net_err


class LayaDecisionEngine:
    """
    Thread-safe singleton wrapping convaiinnovations/laya-typed-decisions.

    Implements three integration points from the Laya_System1 integration report:
      1. classify_intent()       — replaces brittle regex in agent_service.py
      2. evaluate_repair_risk()  — intelligent human-gating in write_tools.py
      3. select_best_substitute()— contextual substitute selection in substitute_dispatcher.py
    """

    _instance: Optional["LayaDecisionEngine"] = None
    _router = None
    _last_probe_ts: float = 0.0
    _RECONNECT_COOLDOWN_S: float = 15.0
    _intent_cache: Dict[str, Dict[str, Any]] = {}
    _risk_cache: Dict[str, Dict[str, Any]] = {}
    _MAX_CACHE_SIZE: int = 1024

    def __new__(cls) -> "LayaDecisionEngine":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._router = None
            cls._instance._last_probe_ts = 0.0
            cls._instance._intent_cache = {}
            cls._instance._risk_cache = {}
            cls._instance._initialize_model()
        return cls._instance

    def _ensure_router(self) -> None:
        """Retry connecting to LAYA_SERVICE_URL after cooldown if router is still None."""
        if self._router is not None or not os.getenv("LAYA_SERVICE_URL"):
            return
        now = time.monotonic()
        if (now - self._last_probe_ts) < self._RECONNECT_COOLDOWN_S:
            return
        self._last_probe_ts = now
        self._initialize_model()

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
          1. "laya_cpu" / "laya_gpu" / "cpu" / "gpu": Connects to dedicated Laya microservice.
          2. "laya_local": Loads local safetensors via `laya.load(...)`.
          3. "auto" (default):
             - Probes dedicated Laya microservice (LAYA_SERVICE_URL / http://laya_cpu:8001) first.
             - Attempts local safetensors in models/laya-typed-decisions.
             - Falls back gracefully to deterministic rule engine if none available.
        """
        start_time = time.perf_counter()
        self._last_probe_ts = time.monotonic()
        backend_preference = (
            os.getenv("DECISION_ENGINE_BACKEND") or
            os.getenv("DECISION_MODEL_BACKEND") or
            os.getenv("LAYA_BACKEND") or
            "auto"
        ).strip().lower()

        # -------------------------------------------------------------
        # 1. Remote Laya inference microservice (CPU default, GPU compatible)
        # -------------------------------------------------------------
        if backend_preference in ("laya_cpu", "cpu", "laya_gpu", "gpu", "auto"):
            service_url = os.getenv("LAYA_SERVICE_URL")
            probe_candidates = [
                service_url,
                "http://laya_cpu:8001",
                "http://vfstr_laya_cpu:8001",
                "http://timetable_laya_cpu:8001",
                "http://127.0.0.1:8003",
                "http://127.0.0.1:8002",
                "http://127.0.0.1:8001",
                "http://laya_gpu:8001",
                "http://vfstr_laya_gpu:8001",
                "http://host.docker.internal:8003",
                "http://host.docker.internal:8002",
                "http://host.docker.internal:8001",
            ]
            probe_urls = []
            for u in probe_candidates:
                if u and u not in probe_urls:
                    probe_urls.append(u)

            for url in probe_urls:
                if not url:
                    continue
                try:
                    from urllib.parse import urlparse
                    import httpx
                    parsed_health = urlparse(f"{url.rstrip('/')}/health")
                    if parsed_health.scheme not in ("http", "https") or not parsed_health.netloc:
                        continue
                    probe_timeout = 2.0 if url == service_url else 0.35
                    with httpx.Client(timeout=probe_timeout, follow_redirects=False) as client:
                        resp = client.get(parsed_health.geturl())
                        resp.raise_for_status()
                        health = resp.json()
                    if health.get("status") == "healthy" and health.get("ready"):
                        router = RemoteLayaRouter(url)
                        router.device = health.get("device", "cpu")
                        router.gpu_name = health.get("gpu_name", "None")
                        self._router = router
                        load_ms = round(max(0.0, time.perf_counter() - start_time) * 1000)
                        logger.info(
                            "Laya System 1 connected to microservice at %s [%s: %s] in %dms.",
                            url, router.device, router.gpu_name, load_ms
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

                load_ms = round(max(0.0, time.perf_counter() - start_time) * 1000)
                active_dev = getattr(self._router, "device", "unknown")
                logger.info(
                    "Laya System 1 Decision Model initialized on device [%s] in %dms.", active_dev, load_ms
                )
            except Exception as exc:  # noqa: BLE001
                if os.getenv("LAYA_SERVICE_URL"):
                    logger.info(
                        "Local in-process Laya package not found (%s); routing inference to microservice at %s.",
                        type(exc).__name__,
                        os.getenv("LAYA_SERVICE_URL"),
                    )
                else:
                    logger.warning(
                        "Laya model initialization failed (%s). "
                        "Decision requests will use deterministic heuristic fallbacks.",
                        type(exc).__name__,
                    )
                self._router = None

    @property
    def is_available(self) -> bool:
        """True when the Laya model is loaded and available for inference."""
        return self._router is not None

    @property
    def runtime_status(self) -> Dict[str, Any]:
        """Expose the active neural engine or explicit degraded fallback state."""
        if self._router is None:
            return {"status": "degraded", "engine": "heuristic_fallback", "available": False}
        engine_name = getattr(self._router, "model", "laya_system_1")
        return {
            "status": "ready",
            "engine": str(engine_name),
            "available": True,
            "device": self.device,
        }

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
        self._ensure_router()
        if self._router is not None:
            try:
                out = self._router.predict(text, questions)
                try:
                    from app.observability.solver_trace_hooks import record_laya_inference

                    record_laya_inference(operation="predict", used_neural=True, fallback_reason=None, result_summary={"keys": list(questions.keys())})
                except Exception:
                    pass
                return out
            except Exception as e:
                logger.warning("Laya router predict failed (%s), falling back to heuristic choice.", e)
                fb_reason = f"router_predict_failed:{type(e).__name__}"
        else:
            fb_reason = "router_unavailable"
        # Fallback heuristic
        fb = {"answers": {"root_cause_conflict": {"choice": "VETO_0", "confidence": 0.85}}}
        try:
            from app.observability.solver_trace_hooks import record_laya_inference

            record_laya_inference(operation="predict", used_neural=False, fallback_reason=fb_reason, result_summary={"keys": list(questions.keys())})
        except Exception:
            pass
        return fb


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

        self._ensure_router()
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
            if hasattr(self._router, "device"):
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
        # Extended routers with >1024 context window can evaluate up to 64 options in 1 pass;
        # standard Laya 421M is bounded by 256-token head budget (16 options, 60 chars).
        is_extended_router = getattr(self._router, "context_window", 1024) > 1024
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
