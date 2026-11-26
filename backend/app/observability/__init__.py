"""Centralized structured end-to-end timetable generation trace package."""

from .generation_trace import (
    CANONICAL_EVENT_TYPES,
    GenerationTraceSession,
    TraceMode,
    attach_distributed_trace_context,
    canonical_digest,
    current_trace_session,
    emit_trace_event,
    export_distributed_trace_context,
    reset_trace_session,
    resolve_requested_trace_mode,
    sanitize_trace_data,
    set_trace_session,
    start_trace_session,
    trace_span,
)
from .capability_register import build_capability_execution_register
from .root_cause_engine import analyze_trace_root_causes
from .trace_writer import finalize_trace_bundle
from .wizard_trace_hooks import (
    record_calendar_and_rooms,
    record_preflight_and_solver_prep,
    record_quota_and_normalization,
    record_solver_and_demand_outcome,
    record_validation_agents_and_persistence,
    verify_database_readback_parity,
)

__all__ = [
    "CANONICAL_EVENT_TYPES",
    "GenerationTraceSession",
    "TraceMode",
    "analyze_trace_root_causes",
    "attach_distributed_trace_context",
    "build_capability_execution_register",
    "canonical_digest",
    "current_trace_session",
    "emit_trace_event",
    "export_distributed_trace_context",
    "finalize_trace_bundle",
    "record_calendar_and_rooms",
    "record_preflight_and_solver_prep",
    "record_quota_and_normalization",
    "record_solver_and_demand_outcome",
    "record_validation_agents_and_persistence",
    "reset_trace_session",
    "resolve_requested_trace_mode",
    "sanitize_trace_data",
    "set_trace_session",
    "start_trace_session",
    "trace_span",
    "verify_database_readback_parity",
]
