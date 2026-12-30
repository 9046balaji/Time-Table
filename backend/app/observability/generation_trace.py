"""Centralized correlation, buffering, and sanitization for generation traces."""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import os
import re
import subprocess
import threading
import time
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

try:
    import resource  # type: ignore
except ImportError:  # Windows
    resource = None


class TraceMode(str, Enum):
    OFF = "off"
    STANDARD = "standard"
    DEEP = "deep"


CANONICAL_EVENT_TYPES = (
    "COMPONENT_STARTED",
    "INPUT_LOADED",
    "INPUT_VALIDATED",
    "INPUT_REJECTED",
    "DATA_TRANSFORMED",
    "RULE_SELECTED",
    "RULE_NOT_APPLICABLE",
    "CONSTRAINT_COMPILED",
    "CANDIDATE_EXCLUDED",
    "ALGORITHM_INVOKED",
    "ALGORITHM_COMPLETED",
    "ALGORITHM_SKIPPED",
    "FALLBACK_ACTIVATED",
    "MODEL_HINT_GENERATED",
    "MODEL_HINT_MAPPED",
    "MODEL_HINT_APPLIED",
    "AGENT_STARTED",
    "AGENT_FINDING_RECORDED",
    "AGENT_COMPLETED",
    "STAGE_STARTED",
    "STAGE_COMPLETED",
    "CANDIDATE_GENERATED",
    "CANDIDATE_REJECTED",
    "VALIDATION_COMPLETED",
    "TRANSACTION_STARTED",
    "PERSISTENCE_COMPLETED",
    "TRANSACTION_COMMITTED",
    "TRANSACTION_ROLLED_BACK",
    "DATABASE_PARITY_VERIFIED",
    "RUN_COMPLETED",
    "RUN_FAILED",
)

_SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|secret|token|jwt|authorization|auth_header|api_key|apikey|credential|private_key|dsn)",
    re.IGNORECASE,
)
_URL_CRED_RE = re.compile(r"([a-zA-Z0-9+_-]+://[^:\s/@]+:)([^@\s/]+)(@)")


def sanitize_trace_data(value: Any, *, max_depth: int = 8) -> Any:
    """Recursively scrub credentials, tokens, and DSN passwords from trace objects."""
    if max_depth <= 0:
        return "<truncated_depth>"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return _URL_CRED_RE.sub(r"\1***\3", value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        cleaned: Dict[str, Any] = {}
        for k, v in value.items():
            k_str = str(k)
            if _SENSITIVE_KEY_RE.search(k_str):
                cleaned[k_str] = "<redacted>"
            else:
                cleaned[k_str] = sanitize_trace_data(v, max_depth=max_depth - 1)
        return cleaned
    if isinstance(value, (list, tuple, set)):
        return [sanitize_trace_data(item, max_depth=max_depth - 1) for item in value]
    if hasattr(value, "model_dump") and callable(getattr(value, "model_dump")):
        try:
            return sanitize_trace_data(value.model_dump(mode="json"), max_depth=max_depth - 1)
        except Exception:
            pass
    if hasattr(value, "__dict__"):
        try:
            return sanitize_trace_data(vars(value), max_depth=max_depth - 1)
        except Exception:
            pass
    return _URL_CRED_RE.sub(r"\1***\3", str(value))


def canonical_digest(payload: Any) -> str:
    """Deterministic SHA-256 digest of sanitized JSON-serializable payloads."""
    sanitized = sanitize_trace_data(payload)
    encoded = json.dumps(sanitized, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def resolve_git_revision() -> Optional[str]:
    env_rev = os.environ.get("TIMETABLE_SOLVER_SOURCE_REVISION") or os.environ.get("GIT_COMMIT")
    if env_rev:
        return env_rev.strip()
    try:
        repo_root = Path(__file__).resolve().parents[2]
        out = subprocess.check_output(
            ["git", "rev-parse", "--short=12", "HEAD"],
            cwd=str(repo_root),
            stderr=subprocess.DEVNULL,
            timeout=1.5,
        )
        return out.decode("utf-8", errors="ignore").strip() or None
    except Exception:
        return None


def _current_rss_mb() -> Optional[float]:
    getrusage = getattr(resource, "getrusage", None)
    rusage_self = getattr(resource, "RUSAGE_SELF", None)
    if getrusage is not None and rusage_self is not None:
        try:
            ru = getrusage(rusage_self).ru_maxrss
            # Linux ru_maxrss is KiB; macOS is bytes
            return round(float(ru) / 1024.0, 2) if ru > 10_000 else round(float(ru), 2)
        except Exception:
            pass
    try:
        import psutil  # type: ignore

        return round(psutil.Process().memory_info().rss / (1024.0 * 1024.0), 2)
    except Exception:
        return None


def resolve_requested_trace_mode(explicit_mode: Optional[str] = None) -> TraceMode:
    raw = explicit_mode or os.environ.get("TIMETABLE_GENERATION_TRACE_MODE") or "off"
    norm = str(raw).strip().lower()
    if norm in ("deep", "full", "diagnostic"):
        return TraceMode.DEEP
    if norm in ("standard", "std", "on", "true", "1", "yes"):
        return TraceMode.STANDARD
    return TraceMode.OFF


def default_trace_root_dir() -> Path:
    custom = os.environ.get("TIMETABLE_GENERATION_TRACE_DIR")
    if custom:
        return Path(custom)
    return Path(__file__).resolve().parents[2] / "verification_artifacts" / "generation_traces"


@dataclass
class TraceHeader:
    trace_id: str
    mode: TraceMode = TraceMode.STANDARD
    institution_id: Optional[int] = None
    academic_year_id: Optional[int] = None
    generation_run_id: Optional[str] = None
    durable_job_id: Optional[str] = None
    worker_attempt_id: Optional[int] = None
    request_id: Optional[str] = None
    source_timetable_version_id: Optional[int] = None
    result_timetable_version_id: Optional[int] = None
    policy_snapshot_digest: Optional[str] = None
    master_data_snapshot_digest: Optional[str] = None
    calendar_snapshot_digest: Optional[str] = None
    source_revision: Optional[str] = None
    solver_input_digest: Optional[str] = None
    runtime_config_digest: Optional[str] = None
    output_dir: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "mode": self.mode.value,
            "institution_id": self.institution_id,
            "academic_year_id": self.academic_year_id,
            "generation_run_id": self.generation_run_id,
            "durable_job_id": self.durable_job_id,
            "worker_attempt_id": self.worker_attempt_id,
            "request_id": self.request_id,
            "source_timetable_version_id": self.source_timetable_version_id,
            "result_timetable_version_id": self.result_timetable_version_id,
            "policy_snapshot_digest": self.policy_snapshot_digest,
            "master_data_snapshot_digest": self.master_data_snapshot_digest,
            "calendar_snapshot_digest": self.calendar_snapshot_digest,
            "source_revision": self.source_revision,
            "solver_input_digest": self.solver_input_digest,
            "runtime_config_digest": self.runtime_config_digest,
            "output_dir": self.output_dir,
        }


@dataclass
class GenerationTraceSession:
    """Thread-safe, bounded observability collector for a single generation run."""

    header: TraceHeader
    start_monotonic: float = field(default_factory=time.monotonic)
    started_at_utc: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _seq: int = 0
    _span_stack: List[str] = field(default_factory=list, repr=False)
    _span_t0: Dict[str, float] = field(default_factory=dict, repr=False)

    # Master correlated stream + phase artifact collectors
    events: List[Dict[str, Any]] = field(default_factory=list)
    db_queries: List[Dict[str, Any]] = field(default_factory=list)
    source_workbooks: List[Dict[str, Any]] = field(default_factory=list)
    source_snapshot: Dict[str, Any] = field(default_factory=dict)
    curriculum_source_rows: List[Dict[str, Any]] = field(default_factory=list)
    faculty_source_rows: List[Dict[str, Any]] = field(default_factory=list)
    room_source_rows: List[Dict[str, Any]] = field(default_factory=list)
    cohort_source_rows: List[Dict[str, Any]] = field(default_factory=list)
    calendar_source: Dict[str, Any] = field(default_factory=dict)

    raw_to_normalized_ledger: List[Dict[str, Any]] = field(default_factory=list)
    data_transformation_events: List[Dict[str, Any]] = field(default_factory=list)
    normalized_curriculum: List[Dict[str, Any]] = field(default_factory=list)
    unresolved_data_findings: List[Dict[str, Any]] = field(default_factory=list)
    solver_input_snapshot: Dict[str, Any] = field(default_factory=dict)

    policy_snapshot: Dict[str, Any] = field(default_factory=dict)
    policy_execution_trace: List[Dict[str, Any]] = field(default_factory=list)
    section_rule_applicability: List[Dict[str, Any]] = field(default_factory=list)
    hard_constraint_compilation: List[Dict[str, Any]] = field(default_factory=list)
    soft_objective_compilation: List[Dict[str, Any]] = field(default_factory=list)
    unsupported_rules: List[Dict[str, Any]] = field(default_factory=list)

    algorithm_execution_trace: List[Dict[str, Any]] = field(default_factory=list)
    graph_execution_trace: List[Dict[str, Any]] = field(default_factory=list)
    graph_artifacts: Dict[str, Any] = field(default_factory=dict)
    warm_start_hints: List[Dict[str, Any]] = field(default_factory=list)
    ai_inference_trace: List[Dict[str, Any]] = field(default_factory=list)
    rl_operator_trace: List[Dict[str, Any]] = field(default_factory=list)
    alternative_solver_trace: List[Dict[str, Any]] = field(default_factory=list)

    agent_execution_trace: List[Dict[str, Any]] = field(default_factory=list)
    tool_invocations: List[Dict[str, Any]] = field(default_factory=list)
    agent_findings: List[Dict[str, Any]] = field(default_factory=list)
    arbitration_results: Dict[str, Any] = field(default_factory=dict)
    approval_and_veto_trace: Dict[str, Any] = field(default_factory=dict)

    solver_configuration: Dict[str, Any] = field(default_factory=dict)
    solver_model_summary: Dict[str, Any] = field(default_factory=dict)
    solver_native_logs: List[str] = field(default_factory=list)
    stage_execution_trace: List[Dict[str, Any]] = field(default_factory=list)
    domain_eliminations: List[Dict[str, Any]] = field(default_factory=list)
    resource_reservations: List[Dict[str, Any]] = field(default_factory=list)
    solver_statistics: Dict[str, Any] = field(default_factory=dict)

    raw_candidate: List[Dict[str, Any]] = field(default_factory=list)
    candidate_revisions: List[Dict[str, Any]] = field(default_factory=list)
    canonical_sessions: List[Dict[str, Any]] = field(default_factory=list)
    section_demand_reconciliation: List[Dict[str, Any]] = field(default_factory=list)
    missing_demand: List[Dict[str, Any]] = field(default_factory=list)
    excess_unmapped_duplicates: List[Dict[str, Any]] = field(default_factory=list)

    independent_constraint_matrix: Dict[str, Any] = field(default_factory=dict)
    hard_rule_evidence: List[Dict[str, Any]] = field(default_factory=list)
    soft_objective_evidence: List[Dict[str, Any]] = field(default_factory=list)
    conflict_findings: Dict[str, Any] = field(default_factory=dict)
    validation_outcome: Dict[str, Any] = field(default_factory=dict)

    transaction_trace: List[Dict[str, Any]] = field(default_factory=list)
    candidate_to_database_mapping: List[Dict[str, Any]] = field(default_factory=list)
    persisted_version_snapshot: Dict[str, Any] = field(default_factory=dict)
    database_readback_parity: Dict[str, Any] = field(default_factory=dict)
    rollback_or_commit_evidence: Dict[str, Any] = field(default_factory=dict)

    sanitized_request: Dict[str, Any] = field(default_factory=dict)
    sanitized_response: Dict[str, Any] = field(default_factory=dict)
    durable_job_events: List[Dict[str, Any]] = field(default_factory=list)
    frontend_outcome: Dict[str, Any] = field(default_factory=dict)

    observability_failures: List[Dict[str, Any]] = field(default_factory=list)
    runtime_environment: Dict[str, Any] = field(default_factory=dict)
    capability_signals: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    finalized: bool = False
    bundle_dir: Optional[str] = None

    @property
    def trace_id(self) -> str:
        return self.header.trace_id

    @property
    def is_deep(self) -> bool:
        return self.header.mode == TraceMode.DEEP

    def next_seq(self) -> int:
        with self._lock:
            self._seq += 1
            return self._seq

    def record_observability_failure(self, location: str, exc: BaseException) -> None:
        with self._lock:
            self.observability_failures.append({
                "ts_utc": datetime.now(timezone.utc).isoformat(),
                "location": location,
                "exception_type": type(exc).__name__,
                "message": str(exc),
            })

    def update_header(self, **kwargs: Any) -> None:
        with self._lock:
            for key, val in kwargs.items():
                if hasattr(self.header, key) and val is not None:
                    setattr(self.header, key, val)

    def mark_capability(
        self,
        cap_id: str,
        *,
        invoked: Optional[bool] = None,
        completed: Optional[bool] = None,
        output_produced: Optional[bool] = None,
        output_consumed: Optional[bool] = None,
        applied_to_model: Optional[bool] = None,
        affected_final_candidate: Optional[bool] = None,
        skipped: Optional[bool] = None,
        disabled: Optional[bool] = None,
        fallback_used: Optional[bool] = None,
        failed: Optional[bool] = None,
        runtime_caller: Optional[str] = None,
        input_summary: Optional[str] = None,
        output_summary: Optional[str] = None,
        reason: Optional[str] = None,
        evidence_ref: Optional[str] = None,
    ) -> None:
        with self._lock:
            rec = self.capability_signals.setdefault(cap_id, {"capability_id": cap_id})
            updates = {
                "invoked": invoked,
                "completed": completed,
                "output_produced": output_produced,
                "output_consumed": output_consumed,
                "applied_to_model": applied_to_model,
                "affected_final_candidate": affected_final_candidate,
                "skipped": skipped,
                "disabled": disabled,
                "fallback_used": fallback_used,
                "failed": failed,
                "runtime_caller": runtime_caller,
                "input_summary": input_summary,
                "output_summary": output_summary,
                "reason": reason,
                "evidence_ref": evidence_ref,
            }
            for k, v in updates.items():
                if v is not None:
                    rec[k] = v

    def start_span(self, component: str, *, phase: Optional[str] = None) -> str:
        span_id = f"sp_{uuid.uuid4().hex[:10]}"
        with self._lock:
            self._span_stack.append(span_id)
            self._span_t0[span_id] = time.monotonic()
        self.emit(
            "COMPONENT_STARTED",
            phase=phase or component,
            component=component,
            status="STARTED",
            span_id=span_id,
        )
        return span_id

    def end_span(
        self,
        span_id: str,
        *,
        component: str,
        phase: Optional[str] = None,
        status: str = "COMPLETED",
        error: Optional[BaseException] = None,
    ) -> float:
        with self._lock:
            t0 = self._span_t0.pop(span_id, self.start_monotonic)
            if span_id in self._span_stack:
                self._span_stack.remove(span_id)
        dur_ms = round(max(0.0, (time.monotonic() - t0) * 1000.0), 3)
        if error is not None:
            self.emit(
                "RUN_FAILED" if status == "RUN_FAILED" else "ALGORITHM_SKIPPED",
                phase=phase or component,
                component=component,
                status="FAILED",
                duration_ms=dur_ms,
                error_category=type(error).__name__,
                exception_type=type(error).__name__,
                stack_trace=traceback.format_exc(limit=8),
                decision_reason=str(error),
                span_id=span_id,
            )
        return dur_ms

    def emit(
        self,
        event_type: str,
        *,
        phase: str,
        component: str,
        algorithm_or_tool: Optional[str] = None,
        source_module: Optional[str] = None,
        function: Optional[str] = None,
        input_ref: Optional[str] = None,
        output_ref: Optional[str] = None,
        entity_ids: Optional[Dict[str, Any]] = None,
        status: str = "OK",
        decision_reason: Optional[str] = None,
        applied_rules: Optional[List[str]] = None,
        duration_ms: Optional[float] = None,
        error_category: Optional[str] = None,
        exception_type: Optional[str] = None,
        stack_trace: Optional[str] = None,
        retry_info: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        span_id: Optional[str] = None,
    ) -> str:
        with self._lock:
            self._seq += 1
            seq = self._seq
            parent_span_id = self._span_stack[-1] if self._span_stack else None
            active_span = span_id or parent_span_id
            evt_id = f"evt_{seq:05d}"
            ev = {
                "event_id": evt_id,
                "seq": seq,
                "ts_utc": datetime.now(timezone.utc).isoformat(),
                "elapsed_ms": round(max(0.0, (time.monotonic() - self.start_monotonic) * 1000.0), 3),
                "trace_id": self.header.trace_id,
                "span_id": active_span,
                "parent_span_id": parent_span_id,
                "phase": phase,
                "component": component,
                "algorithm_or_tool": algorithm_or_tool,
                "source_module": source_module,
                "function": function,
                "event_type": event_type,
                "input_ref": input_ref,
                "output_ref": output_ref,
                "entity_ids": sanitize_trace_data(entity_ids) if entity_ids is not None else None,
                "status": status,
                "decision_reason": decision_reason,
                "applied_rules": list(applied_rules) if applied_rules else None,
                "duration_ms": duration_ms,
                "memory_mb": _current_rss_mb() if self.is_deep else None,
                "error_category": error_category,
                "exception_type": exception_type,
                "stack_trace": stack_trace,
                "retry_info": sanitize_trace_data(retry_info) if retry_info is not None else None,
                "worker_attempt_id": self.header.worker_attempt_id,
                "metadata": sanitize_trace_data(metadata) if metadata is not None else None,
            }
            # Bound ultra-large standard event lists if huge deep eliminations accidentally pass in
            if len(self.events) < (50_000 if self.is_deep else 10_000):
                self.events.append(ev)
        return evt_id

    def export_context(self) -> Dict[str, Any]:
        return {
            "trace_id": self.header.trace_id,
            "mode": self.header.mode.value,
            "institution_id": self.header.institution_id,
            "academic_year_id": self.header.academic_year_id,
            "generation_run_id": self.header.generation_run_id,
            "durable_job_id": self.header.durable_job_id,
            "worker_attempt_id": self.header.worker_attempt_id,
            "request_id": self.header.request_id,
            "output_dir": self.header.output_dir,
            "source_revision": self.header.source_revision,
        }


_TRACE_SESSION_VAR: contextvars.ContextVar[Optional[GenerationTraceSession]] = contextvars.ContextVar(
    "generation_trace_session",
    default=None,
)
_DISTRIBUTED_CONTEXT_REGISTRY: Dict[str, GenerationTraceSession] = {}
_REGISTRY_LOCK = threading.Lock()


def current_trace_session() -> Optional[GenerationTraceSession]:
    return _TRACE_SESSION_VAR.get()


def set_trace_session(session: Optional[GenerationTraceSession]) -> contextvars.Token:
    return _TRACE_SESSION_VAR.set(session)


def reset_trace_session(token: contextvars.Token) -> None:
    _TRACE_SESSION_VAR.reset(token)


def start_trace_session(
    *,
    mode: Optional[str | TraceMode] = None,
    trace_id: Optional[str] = None,
    institution_id: Optional[int] = None,
    academic_year_id: Optional[int] = None,
    durable_job_id: Optional[str] = None,
    worker_attempt_id: Optional[int] = None,
    request_id: Optional[str] = None,
    output_dir: Optional[Path | str] = None,
) -> GenerationTraceSession:
    resolved_mode = mode if isinstance(mode, TraceMode) else resolve_requested_trace_mode(mode)
    if resolved_mode == TraceMode.OFF:
        resolved_mode = TraceMode.STANDARD
    tid = trace_id or f"trc_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
    root_dir = Path(output_dir) if output_dir else (default_trace_root_dir() / tid)
    header = TraceHeader(
        trace_id=tid,
        mode=resolved_mode,
        institution_id=institution_id,
        academic_year_id=academic_year_id,
        generation_run_id=durable_job_id or tid,
        durable_job_id=durable_job_id,
        worker_attempt_id=worker_attempt_id,
        request_id=request_id or uuid.uuid4().hex[:12],
        source_revision=resolve_git_revision(),
        output_dir=str(root_dir),
    )
    sess = GenerationTraceSession(header=header)
    with _REGISTRY_LOCK:
        _DISTRIBUTED_CONTEXT_REGISTRY[tid] = sess
    return sess


def export_distributed_trace_context() -> Optional[Dict[str, Any]]:
    sess = current_trace_session()
    if sess is None:
        return None
    return sess.export_context()


def attach_distributed_trace_context(ctx: Optional[Dict[str, Any]]) -> Optional[GenerationTraceSession]:
    if not isinstance(ctx, dict) or not ctx.get("trace_id"):
        return None
    tid = str(ctx["trace_id"])
    with _REGISTRY_LOCK:
        existing = _DISTRIBUTED_CONTEXT_REGISTRY.get(tid)
    if existing is not None:
        existing.update_header(
            institution_id=ctx.get("institution_id"),
            academic_year_id=ctx.get("academic_year_id"),
            durable_job_id=ctx.get("durable_job_id"),
            worker_attempt_id=ctx.get("worker_attempt_id"),
            request_id=ctx.get("request_id"),
        )
        return existing
    return start_trace_session(
        mode=ctx.get("mode") or "standard",
        trace_id=tid,
        institution_id=ctx.get("institution_id"),
        academic_year_id=ctx.get("academic_year_id"),
        durable_job_id=ctx.get("durable_job_id"),
        worker_attempt_id=ctx.get("worker_attempt_id"),
        request_id=ctx.get("request_id"),
        output_dir=ctx.get("output_dir"),
    )


def emit_trace_event(event_type: str, **kwargs: Any) -> Optional[str]:
    sess = current_trace_session()
    if sess is None:
        return None
    return sess.emit(event_type, **kwargs)


@contextlib.contextmanager
def trace_span(component: str, *, phase: Optional[str] = None) -> Iterator[Optional[str]]:
    sess = current_trace_session()
    if sess is None:
        yield None
        return
    span_id = sess.start_span(component, phase=phase)
    try:
        yield span_id
    except BaseException as exc:
        sess.end_span(span_id, component=component, phase=phase, status="FAILED", error=exc)
        raise
    else:
        sess.end_span(span_id, component=component, phase=phase, status="COMPLETED")
