"""Tenant-scoped legacy compatibility flag resolution.

Replaces module-import-time and process-wide ``os.getenv("ENABLE_LEGACY_VFSTR_*")``
checks so enabling legacy aliases for one institution cannot silently alter
unrelated tenants sharing the same backend or Celery worker process.

Resolution precedence:
1. Explicit boolean passed by caller (e.g., from tenant policy snapshot).
2. Active tenant policy context (``app.core.tenant_context`` / ``ConstraintContextService``),
   when available.
3. Process environment variable fallback *only* when no tenant policy specifies
   the flag explicitly (default ``False``).
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import os
import sys
from typing import Any, Iterator, Mapping, Optional


# Explicit policy scope for non-HTTP execution contexts (Celery, MCP, CLI, benchmarks) (NEW-55).
# Shared on `sys` so dual imports (`solver.legacy_compat` vs `backend.solver.legacy_compat`, OE-10/NEW-88a)
# always read and write the exact same ContextVar without silently dropping tenant policy flags.
_CTXVAR_ATTR = "_timetable_legacy_compat_policy_scope_var"
_SCOPED_LEGACY_POLICY: ContextVar[Optional[Mapping[str, Any]]] = getattr(sys, _CTXVAR_ATTR, None)  # type: ignore[assignment]
if _SCOPED_LEGACY_POLICY is None:
    _SCOPED_LEGACY_POLICY = ContextVar("legacy_compat_policy_scope", default=None)
    setattr(sys, _CTXVAR_ATTR, _SCOPED_LEGACY_POLICY)


@contextmanager
def legacy_policy_scope(policy: Optional[Mapping[str, Any]]) -> Iterator[None]:
    """Propagate an explicit immutable tenant policy snapshot into solver/helper calls."""
    token = _SCOPED_LEGACY_POLICY.set(policy)
    try:
        yield
    finally:
        _SCOPED_LEGACY_POLICY.reset(token)


def _parse_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return None


def _tenant_policy_flag(flag_key: str, policy: Optional[Mapping[str, Any]] = None) -> Optional[bool]:
    eff_policy = policy if isinstance(policy, Mapping) else _SCOPED_LEGACY_POLICY.get()
    if isinstance(eff_policy, Mapping):
        if flag_key in eff_policy:
            parsed = _parse_bool(eff_policy.get(flag_key))
            if parsed is not None:
                return parsed
        legacy = eff_policy.get("legacy_compatibility")
        if isinstance(legacy, Mapping) and flag_key in legacy:
            parsed = _parse_bool(legacy.get(flag_key))
            if parsed is not None:
                return parsed
        # An explicit policy snapshot was supplied without opting into legacy flags -> fail closed.
        return False
    try:
        from app.services.constraint_context_service import ConstraintContextService
        getter = getattr(ConstraintContextService, "get_legacy_compatibility_flag", None)
        if callable(getter):
            parsed = _parse_bool(getter(flag_key))
            if parsed is not None:
                return parsed
    except Exception:
        pass
    try:
        from app.core.tenant_context import current_institution_id
        if current_institution_id() is not None:
            # Fail closed inside multi-tenant requests: process-wide legacy flags
            # must NOT leak into tenants that did not explicitly opt in via policy.
            return False
    except Exception:
        pass
    return None


def is_legacy_room_aliases_enabled(
    *,
    explicit: Optional[bool] = None,
    policy: Optional[Mapping[str, Any]] = None,
) -> bool:
    if explicit is not None:
        return bool(explicit)
    tenant_val = _tenant_policy_flag("enable_legacy_vfstr_room_aliases", policy)
    if tenant_val is not None:
        return tenant_val
    return os.getenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "false").strip().lower() == "true"


def is_legacy_subject_aliases_enabled(
    *,
    explicit: Optional[bool] = None,
    policy: Optional[Mapping[str, Any]] = None,
) -> bool:
    if explicit is not None:
        return bool(explicit)
    tenant_val = _tenant_policy_flag("enable_legacy_vfstr_subject_aliases", policy)
    if tenant_val is not None:
        return tenant_val
    return os.getenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", "false").strip().lower() == "true"


def is_legacy_cohort_presets_enabled(
    *,
    explicit: Optional[bool] = None,
    policy: Optional[Mapping[str, Any]] = None,
) -> bool:
    if explicit is not None:
        return bool(explicit)
    tenant_val = _tenant_policy_flag("enable_legacy_vfstr_cohort_presets", policy)
    if tenant_val is not None:
        return tenant_val
    return os.getenv("ENABLE_LEGACY_VFSTR_COHORT_PRESETS", "false").strip().lower() == "true"
