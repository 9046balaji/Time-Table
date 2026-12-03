import json
import time
import asyncio
import re
import logging
import os
import math
import threading
from copy import deepcopy
from pathlib import Path
from fastapi import APIRouter, HTTPException, status, Query, Header, Depends
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from collections import defaultdict
from typing import Dict, Any, List, Optional, Tuple, Set

logger = logging.getLogger(__name__)


def _compile_faculty_subject_preferences(records: List[Tuple[int, str, Any]]) -> Dict[str, List[str]]:
    """Index stored ranked preferences by stable faculty ID and unique name.

    Names are only included when unique within the institution. The solver
    can then use its existing ID fallback without applying one person's
    preferences to another faculty member with a duplicate display name.
    """
    cleaned: List[Tuple[int, str, List[str]]] = []
    name_counts: Dict[str, int] = defaultdict(int)
    for faculty_id, raw_name, raw_preferences in records:
        name = str(raw_name or "").strip()
        if not name:
            continue
        identity = name.casefold()
        name_counts[identity] += 1
        if raw_preferences is None:
            continue
        if not isinstance(raw_preferences, list) or len(raw_preferences) > 5:
            logger.warning("Ignoring invalid persisted subject preferences for faculty_id=%s", faculty_id)
            continue
        preferences = [str(code).strip().upper() for code in raw_preferences]
        if any(not code for code in preferences) or len(set(preferences)) != len(preferences):
            logger.warning("Ignoring invalid persisted subject preferences for faculty_id=%s", faculty_id)
            continue
        cleaned.append((int(faculty_id), name, preferences))

    result: Dict[str, List[str]] = {}
    for faculty_id, name, preferences in cleaned:
        result[str(faculty_id)] = preferences
        if name_counts.get(name.casefold()) == 1:
            result[name] = preferences
    return result


def _canonical_faculty_availability(policy: Any) -> Any:
    """Normalize stored availability through the faculty schema authority."""
    from app.schemas.faculty import FacultyUpdate as FacultyAvailabilityUpdate

    try:
        return FacultyAvailabilityUpdate.validate_availability(policy if isinstance(policy, dict) else {}) or {}
    except Exception as exc:
        raise ValueError("Persisted faculty availability is invalid and cannot be safely compared") from exc


def _compile_faculty_availability(records: List[Tuple[int, str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Index availability by solver-visible name, rejecting ambiguous policies.

    The wizard solver currently identifies assigned faculty by display name.
    Multiple database rows that normalize to the same solver key therefore
    cannot safely carry different availability policies: silently keeping the
    last row would apply one person's restrictions to another.
    """
    result: Dict[str, Dict[str, Any]] = {}
    policy_by_solver_key: Dict[str, Any] = {}
    display_name_by_solver_key: Dict[str, str] = {}
    for _faculty_id, raw_name, raw_policy in records:
        name = str(raw_name or "").strip()
        if not name:
            continue
        solver_key = re.sub(r"[^A-Z0-9]", "", name.upper())
        if not solver_key:
            continue
        policy = raw_policy if isinstance(raw_policy, dict) else {}
        signature = _canonical_faculty_availability(policy)
        previous = policy_by_solver_key.get(solver_key)
        if previous is not None and previous != signature:
            previous_name = display_name_by_solver_key[solver_key]
            raise ValueError(
                "Faculty availability is ambiguous for solver-equivalent names "
                f"{previous_name!r} and {name!r}; give each faculty member a distinct name "
                "or align their availability policies."
            )
        policy_by_solver_key[solver_key] = signature
        display_name_by_solver_key.setdefault(solver_key, name)
        if policy:
            result[name] = policy
    return result
_MAX_SOLVER_PROGRESS_SAMPLES = 24
_SOLVER_PROGRESS_SAMPLE_INTERVAL_SECONDS = 2.0


def _finite_metric(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _index_version_slot_ids_by_shift(scoped_maps: Dict[str, Dict[Tuple[str, int], Any]]) -> Dict[Tuple[str, str, int], Any]:
    """Index persisted slot IDs without collapsing matching coordinates in other shifts."""
    indexed: Dict[Tuple[str, str, int], Any] = {}
    seen_shifts: Set[str] = set()
    for raw_shift, coordinate_map in scoped_maps.items():
        shift = str(raw_shift or "").strip().upper()
        if not shift or len(shift) > 20 or shift in seen_shifts:
            raise ValueError(f"Invalid or duplicate persisted calendar shift {raw_shift!r}")
        if not isinstance(coordinate_map, dict):
            raise ValueError(f"Persisted calendar slot map for {shift} must be a mapping")
        seen_shifts.add(shift)
        for raw_coord, slot_id in coordinate_map.items():
            if not isinstance(raw_coord, tuple) or len(raw_coord) != 2:
                raise ValueError(f"Invalid persisted calendar coordinate {raw_coord!r} for {shift}")
            day = str(raw_coord[0] or "").strip().upper()[:3]
            period = raw_coord[1]
            if not day or isinstance(period, bool) or not isinstance(period, int) or period < 1:
                raise ValueError(f"Invalid persisted calendar coordinate {raw_coord!r} for {shift}")
            key = (shift, day, period)
            if key in indexed:
                raise ValueError(f"Duplicate persisted version calendar slot key {key}")
            indexed[key] = slot_id
    return indexed


def _working_days_by_shift_from_calendar_rows(
    rows: List[Any], shift_codes: Set[str], fallback_days: List[str]
) -> Dict[str, List[str]]:
    """Keep each shift's configured weekdays separate when building solver domains."""
    result: Dict[str, List[str]] = {}
    for shift in sorted({str(code or "").strip().upper() for code in shift_codes}):
        scoped_days = list(dict.fromkeys(
            str(row.day or "").strip().upper()[:3]
            for row in rows
            if str(getattr(row, "shift_id", None) or "REGULAR").strip().upper() == shift
        ))
        result[shift] = scoped_days or list(fallback_days)
    return result


class _BoundedSolverProgressCollector:
    """Thread-safe, throttled collector for real CP-SAT incumbent/bound samples."""

    def __init__(
        self,
        *,
        started_at: float,
        clock=time.monotonic,
        max_samples: int = _MAX_SOLVER_PROGRESS_SAMPLES,
        min_interval_seconds: float = _SOLVER_PROGRESS_SAMPLE_INTERVAL_SECONDS,
    ) -> None:
        self._started_at = started_at
        self._clock = clock
        self._max_samples = max_samples
        self._min_interval_seconds = min_interval_seconds
        self._last_elapsed = -min_interval_seconds
        self._samples: list[dict[str, float | int | str]] = []
        self._lock = threading.Lock()

    def record(self, update: dict) -> None:
        if not isinstance(update, dict):
            return
        objective = _finite_metric(update.get("objective_value"))
        bound = _finite_metric(update.get("best_objective_bound"))
        gap = _finite_metric(update.get("relative_gap"))
        if objective is None and bound is None:
            return
        elapsed = round(max(0.0, self._clock() - self._started_at), 2)
        with self._lock:
            if len(self._samples) >= self._max_samples:
                return
            if elapsed - self._last_elapsed < self._min_interval_seconds:
                return
            sample: dict[str, float | int | str] = {
                "metrics_source": "CP_SAT_SOLUTION_CALLBACK",
                "elapsed_seconds": elapsed,
                "sample_index": len(self._samples) + 1,
            }
            if objective is not None:
                sample["objective_value"] = objective
            if bound is not None:
                sample["best_objective_bound"] = bound
            if gap is not None:
                sample["relative_gap"] = gap
            self._samples.append(sample)
            self._last_elapsed = elapsed

    def snapshot(self) -> list[dict[str, float | int | str]]:
        with self._lock:
            return [dict(sample) for sample in self._samples]
try:
    from app.schemas.wizard import TimetableGenerationRequest, WizardGenerationResponse, WorkingVersionSummary
except ImportError:
    from backend.app.schemas.wizard import TimetableGenerationRequest, WizardGenerationResponse, WorkingVersionSummary
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.diagnostics import canonical_snapshot_sha256
try:
    from app.services.wizard_diagnostic_payload import (
        bounded_agent_findings, bounded_constraint_matrix, bounded_solver_diagnostic_fields,
    )
except ImportError:
    from backend.app.services.wizard_diagnostic_payload import (
        bounded_agent_findings, bounded_constraint_matrix, bounded_solver_diagnostic_fields,
    )
try:
    from backend.solver.constraints import ConstraintRules
except ImportError:
    from solver.constraints import ConstraintRules
from app.core.database import async_session_factory, get_db
from app.core.tenant_context import current_institution_id
from app.models.section import Section
from app.models.room import Room
from app.models.faculty import Faculty
from app.models.subject import Subject
from app.models.section_subject import SectionSubject
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.time_slot import TimeSlot
from app.models.institution import Institution
from app.models.solver_run import SolverRun
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from sqlalchemy import select, delete, update, func, text, null
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.services.advisory_lock_manager import AdvisoryLockManager
from app.core.datetime_utils import format_indian_12h, now_ist
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from backend.app.services.multi_agent_scheduler import AgentVote

router = APIRouter()


def _assert_incremental_calendar_matches_version(
    target_version: TimetableVersion,
    *,
    institution_id: int,
    academic_year_id: int,
    calendar_status: str,
    calendar_inputs_by_shift: Dict[str, Any],
) -> None:
    """Allow incremental writes only when each selected calendar matches the immutable version.

    Mixed-shift updates are safe when generated slots are resolved against the
    same calendars already bound to the version. This rejects calendar drift
    and adding an unbound shift; those operations need a separate version
    migration contract.
    """
    from app.services.wizard_generation_provenance import (
        build_multi_shift_period_config_snapshot,
        build_period_config_snapshot,
        verify_period_config_snapshot,
    )

    if int(target_version.academic_year_id) != int(academic_year_id):
        raise HTTPException(
            status_code=409,
            detail="Incremental generation must use the academic year bound to its target version.",
        )
    snapshot = target_version.period_config_snapshot
    if not isinstance(snapshot, dict) or not verify_period_config_snapshot(snapshot):
        if len(calendar_inputs_by_shift) > 1:
            raise HTTPException(
                status_code=409,
                detail="Mixed-shift incremental generation requires an intact version calendar snapshot.",
            )
        # Preserve the legacy single-shift path; it cannot prove or merge a
        # second shift because no immutable calendar contract exists.
        return

    if snapshot.get("schema_version") == 2:
        existing_calendars = snapshot.get("shift_calendars")
        if not isinstance(existing_calendars, dict):
            raise HTTPException(status_code=409, detail="Target version has no usable shift calendar map.")
        if int(snapshot.get("institution_id") or 0) != int(institution_id) or int(
            snapshot.get("academic_year_id") or 0
        ) != int(academic_year_id):
            raise HTTPException(status_code=409, detail="Target version calendar belongs to a different institution or academic year.")
        missing = sorted(set(calendar_inputs_by_shift) - set(existing_calendars))
        if missing:
            raise HTTPException(
                status_code=409,
                detail=f"Incremental generation cannot add shifts absent from the target version snapshot: {missing}.",
            )
        candidate = build_multi_shift_period_config_snapshot(
            institution_id=int(institution_id),
            academic_year_id=int(academic_year_id),
            calendar_status=str(calendar_status),
            shift_calendars={
                shift: {
                    "teaching_slots": calendar.teaching_slots,
                    "blocked_intervals": calendar.blocked_intervals,
                }
                for shift, calendar in calendar_inputs_by_shift.items()
            },
        )
        changed = sorted(
            shift for shift in calendar_inputs_by_shift
            if candidate["shift_calendars"][shift] != existing_calendars[shift]
        )
        if changed:
            raise HTTPException(
                status_code=409,
                detail=f"Incremental generation calendar differs from the immutable target version for shifts: {changed}.",
            )
        return

    if len(calendar_inputs_by_shift) != 1:
        raise HTTPException(
            status_code=409,
            detail="Mixed-shift incremental generation requires a v2 target version calendar snapshot.",
        )
    shift, calendar = next(iter(calendar_inputs_by_shift.items()))
    candidate = build_period_config_snapshot(
        institution_id=int(institution_id),
        academic_year_id=int(academic_year_id),
        shift_code=str(shift),
        calendar_status=str(calendar_status),
        teaching_slots=calendar.teaching_slots,
        blocked_intervals=calendar.blocked_intervals,
    )
    if candidate != snapshot:
        raise HTTPException(
            status_code=409,
            detail="Incremental generation calendar differs from the immutable target version.",
        )


def _assert_incremental_target_is_draft(target_version: Optional[TimetableVersion]) -> None:
    """Reject a target that disappeared or was published during solver execution."""
    if target_version is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "INCREMENTAL_TARGET_MISSING",
                "message": "Incremental target version disappeared before commit; retry the solve.",
            },
        )
    if target_version.is_current:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "INCREMENTAL_TARGET_PUBLISHED",
                "message": (
                    "Incremental target was published while the solve was running. "
                    "Retry against a draft so the published version can be branched."
                ),
            },
        )


def _validate_selected_sections(requested: list[str], sections: list, provisional: bool) -> None:
    """Reject duplicate, absent/inactive roster identities and missing staffed enrollment."""
    if len(requested) != len(set(map(str, requested))):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": "Selected sections list contains duplicate entries."},
        )
    unavailable = sorted(set(map(str, requested)) - {str(section.name) for section in sections})
    if unavailable:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": "Selected sections must exist and be active in this institution.",
                    "unavailable_sections": unavailable},
        )
    if not provisional:
        missing_strength = sorted(str(section.name) for section in sections
                                  if section.strength is None or section.strength <= 0)
        if missing_strength:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"message": "Selected sections require a positive student strength for staffed generation.",
                        "sections": missing_strength},
            )


def _entry_faculty_role(index: int) -> str:
    """Return the canonical role for the ordered lead/co-instructor IDs."""
    return "LEAD" if index == 0 else "CO_INSTRUCTOR"


def _persisted_candidate_faculty_names(entry: dict, co_faculty: list[str], provisional: bool) -> list[str]:
    """Keep source staff diagnostic-only in provisional class-coverage drafts."""
    if provisional:
        return []
    named = entry.get("facultyNames")
    if isinstance(named, list) and named:
        return [str(item).strip() for item in named if item and str(item).strip()]
    value = entry.get("faculty")
    names = [str(item).strip() for item in value if item and str(item).strip()] if isinstance(value, list) else [part.strip() for part in str(value or "").split(",") if part.strip()]
    for item in co_faculty:
        cleaned = item.strip()
        if cleaned and cleaned not in names:
            names.append(cleaned)
    return names


def _available_tenant_rooms_statement(institution_id: int):
    """Build an explicitly tenant-scoped query for usable solver venues."""
    return (
        select(Room)
        .where(Room.institution_id == institution_id, Room.is_available.is_(True))
        .order_by(Room.code)
    )


def _validate_weekly_quota_matches_source_demand(
    section_name: str,
    source_demand: int,
    approved_quota: Any,
    working_demand: Optional[int] = None,
) -> None:
    """Fail closed when policy quota would change canonical curriculum demand."""
    if type(approved_quota) is not int or approved_quota < 0:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "APPROVED_WEEKLY_QUOTA_INVALID",
                "section": section_name,
                "reason": "Approved weekly quota must be a non-negative integer.",
            },
        )
    if type(source_demand) is not int or source_demand < 0:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "CANONICAL_SOURCE_DEMAND_INVALID",
                "section": section_name,
                "reason": "Canonical source curriculum demand is unavailable or invalid.",
            },
        )
    if approved_quota != source_demand or (
        working_demand is not None and working_demand != source_demand
    ):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "APPROVED_WEEKLY_QUOTA_SOURCE_DEMAND_MISMATCH",
                "section": section_name,
                "canonical_source_demand": source_demand,
                "current_solver_demand": working_demand,
                "approved_weekly_quota": approved_quota,
                "reason": (
                    "The approved weekly quota does not match canonical curriculum demand; "
                    "generation cannot add or remove curriculum periods."
                ),
            },
        )


def _bind_solver_diagnostic_provenance(
    result: Dict[str, Any],
    *,
    request: Any,
    institution_id: int,
    tenant_context_id: Optional[int],
    approved_policy_snapshot: Any,
    policy_compile_error: Optional[str],
    calendar_status: str,
    time_slots: List[Dict[str, Any]],
    blocked_calendar_intervals: List[Dict[str, Any]],
    solver_source_snapshot: Dict[str, Any],
    job_id: Optional[str] = None,
) -> None:
    """Bind verified request context to solver telemetry without changing acceptance."""
    diagnostics = result.get("solver_diagnostics")
    if not isinstance(diagnostics, dict):
        return
    existing_reproducibility = diagnostics.get("reproducibility")
    solver_input_hash = (
        existing_reproducibility.get("input_snapshot_sha256")
        if isinstance(existing_reproducibility, dict)
        else None
    )

    try:
        request_payload = request.model_dump(mode="json", exclude_none=False)
        request_hash = canonical_snapshot_sha256(request_payload)
        request_status = "hashed_validated_request"
    except Exception:
        request_hash = None
        request_status = "unavailable_request_serialization_failed"

    policy_hash = None
    policy_academic_year_id = None
    policy_source = None
    if approved_policy_snapshot is not None and not policy_compile_error:
        policy_hash = getattr(approved_policy_snapshot, "policy_sha256", None)
        policy_academic_year_id = getattr(approved_policy_snapshot, "academic_year_id", None)
        policy_source = getattr(approved_policy_snapshot, "provenance", None)
    policy_status = (
        "verified_approved_snapshot"
        if policy_hash and policy_source == "database_verified_p02_events"
        else "unavailable"
    )
    if policy_status != "verified_approved_snapshot":
        policy_hash = None
        policy_academic_year_id = None
        policy_source = None

    try:
        calendar_hash = canonical_snapshot_sha256({
            "teaching_slots": time_slots,
            "blocked_intervals": blocked_calendar_intervals,
        })
    except Exception:
        calendar_hash = None
    if not calendar_hash or calendar_status.startswith("unavailable") or "provenance_incomplete" in calendar_status:
        calendar_status = "unavailable_calendar_snapshot_hash_failed"
        calendar_hash = None

    try:
        if not solver_source_snapshot:
            raise ValueError("solver source snapshot unavailable")
        source_hash = canonical_snapshot_sha256(solver_source_snapshot)
        source_status = "hashed_derived_solver_inputs"
    except Exception:
        source_hash = None
        source_status = "unavailable_solver_input_hash_failed"

    tenant_status = (
        "tenant_context_matches_resolved_institution"
        if type(tenant_context_id) is int and tenant_context_id == institution_id
        else "sqlite_development_fixture_fallback"
        if tenant_context_id is None
        else "unavailable_tenant_context_mismatch"
    )
    source_revision = (
        os.environ.get("TIMETABLE_SOLVER_SOURCE_REVISION")
        or os.environ.get("GIT_COMMIT")
        or None
    )
    provenance: Dict[str, Any] = {
        "schema_version": 1,
        "tenant": {
            "institution_id": institution_id,
            "status": tenant_status,
        },
        "request": {
            "status": request_status,
            "validated_request_sha256": request_hash,
            "hash_scope": "Validated generation request body; raw request fields are not copied into this provenance object.",
        },
        "policy": {
            "status": policy_status,
            "policy_sha256": policy_hash,
            "academic_year_id": int(policy_academic_year_id) if policy_academic_year_id is not None else None,
            "source": policy_source,
            "institutional_authority_status": "not_established_by_hash_provenance",
        },
        "calendar": {
            "status": calendar_status,
            "calendar_sha256": calendar_hash,
            "teaching_slot_count": len(time_slots),
            "blocked_interval_count": len(blocked_calendar_intervals),
        },
        "source": {
            "status": source_status,
            "solver_input_sha256": solver_input_hash,
            "solver_input_hash_status": "available_from_solver" if solver_input_hash else "unavailable",
            "derived_solver_input_sha256": source_hash,
            "derived_solver_input_hash_status": "available" if source_hash else "unavailable",
            "snapshot_id": None,
            "snapshot_id_status": "unavailable_no_immutable_master_data_snapshot_id",
            "repository_revision": source_revision,
            "repository_revision_status": "available_from_build_environment" if source_revision else "unavailable_not_resolved_by_generation_request",
        },
    }
    provenance_hash = canonical_snapshot_sha256(provenance)
    provenance["provenance_sha256"] = provenance_hash

    # Preserve the solver's exact telemetry and add a digest link to the
    # verified API/request provenance. This metadata never changes gate inputs.
    diagnostics["api_provenance"] = provenance
    try:
        from app.services.wizard_generation_provenance import build_master_data_snapshot

        diagnostics["master_data_snapshot_v1"] = build_master_data_snapshot(
            solver_source_snapshot,
            job_id=job_id,
            solver_certificate_sha256=solver_input_hash,
            source_revision=source_revision,
        )
    except Exception:
        # Provenance is observational. A hash-manifest failure must be visible,
        # but must not change independent timetable acceptance.
        diagnostics["master_data_snapshot_v1"] = build_master_data_snapshot(
            {}, job_id=job_id, solver_certificate_sha256=solver_input_hash,
            source_revision=source_revision,
        ) if "build_master_data_snapshot" in locals() else None
    reproducibility = diagnostics.get("reproducibility")
    if not isinstance(reproducibility, dict):
        reproducibility = {}
        diagnostics["reproducibility"] = reproducibility
    reproducibility["api_provenance_sha256"] = provenance_hash


def resolve_wizard_institution_id(
    requested_institution_id: Optional[int],
    tenant_context_id: Optional[int],
    database_dialect: str,
) -> int:
    """Resolve solver tenant scope before any input query or solver work.

    Authenticated tenant context is authoritative. Tenantless institution-1
    fallback is retained only for the isolated SQLite development/test path.
    """
    if tenant_context_id is not None:
        if type(tenant_context_id) is not int or tenant_context_id < 1:
            raise HTTPException(status_code=403, detail="Authenticated institution scope is invalid")
        if requested_institution_id is not None and requested_institution_id != tenant_context_id:
            raise HTTPException(
                status_code=403,
                detail="Requested institution does not match the authenticated institution",
            )
        return tenant_context_id

    if database_dialect == "sqlite":
        if requested_institution_id not in (None, 1):
            raise HTTPException(
                status_code=403,
                detail="Tenantless development requests may use only the institution-1 fixture",
            )
        return 1

    raise HTTPException(status_code=403, detail="Authenticated institution context is required")


@router.post("/generate-from-wizard", status_code=status.HTTP_202_ACCEPTED)
@router.post("/wizard", status_code=status.HTTP_202_ACCEPTED)
async def generate_from_wizard(
    req: TimetableGenerationRequest,
    db: AsyncSession = Depends(get_db),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    x_trace_mode: Optional[str] = Header(None, alias="X-Timetable-Trace-Mode"),
    x_request_id: Optional[str] = Header(None, alias="X-Request-Id"),
):
    """Persist a tenant-scoped wizard job and return immediately after dispatch."""
    explicit_trace_mode = x_trace_mode if isinstance(x_trace_mode, str) else None
    explicit_request_id = x_request_id if isinstance(x_request_id, str) else None

    async def _run_direct_traced() -> Any:
        from app.observability import (
            TraceMode,
            current_trace_session,
            finalize_trace_bundle,
            reset_trace_session,
            resolve_requested_trace_mode,
            sanitize_trace_data,
            set_trace_session,
            start_trace_session,
        )

        trace_sess = current_trace_session()
        owns = False
        token = None
        if trace_sess is None:
            mode = resolve_requested_trace_mode(explicit_trace_mode)
            if mode != TraceMode.OFF:
                trace_sess = start_trace_session(mode=mode, request_id=explicit_request_id)
                token = set_trace_session(trace_sess)
                owns = True
        if trace_sess is not None:
            try:
                trace_sess.sanitized_request = sanitize_trace_data(req.model_dump(mode="json"))
            except Exception:
                pass
        try:
            res = await execute_wizard_generation(req)
            if trace_sess is not None:
                try:
                    resp_dump = res.model_dump(mode="json") if hasattr(res, "model_dump") else res
                    trace_sess.sanitized_response = sanitize_trace_data(resp_dump)
                except Exception:
                    pass
            return res
        except Exception as exc:
            if trace_sess is not None:
                detail = getattr(exc, "detail", str(exc))
                trace_sess.sanitized_response = sanitize_trace_data({
                    "status": "REJECTED",
                    "error_type": type(exc).__name__,
                    "detail": detail,
                })
                if not trace_sess.validation_outcome:
                    trace_sess.validation_outcome = {
                        "final_status": "REJECTED",
                        "validation_status": "BLOCKED",
                        "error_type": type(exc).__name__,
                        "detail": detail,
                    }
                trace_sess.emit(
                    "INPUT_REJECTED" if isinstance(exc, HTTPException) else "RUN_FAILED",
                    phase="api_request",
                    component="wizard_solve.generate_from_wizard",
                    status="REJECTED" if isinstance(exc, HTTPException) else "FAILED",
                    error_category=type(exc).__name__,
                    exception_type=type(exc).__name__,
                    decision_reason=str(detail)[:400],
                )
            raise
        finally:
            if owns and trace_sess is not None:
                finalize_trace_bundle(trace_sess)
                if token is not None:
                    reset_trace_session(token)

    # Preserve direct helper calls and old SQLite-only tests/developer fixtures.
    # The deployed PostgreSQL API never uses this compatibility path.
    if not isinstance(db, AsyncSession):
        return await _run_direct_traced()
    bind = getattr(db, "bind", None)
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect_name == "sqlite" and not idempotency_key:
        result = await _run_direct_traced()
        try:
            payload = result.model_dump(mode="json") if hasattr(result, "model_dump") else result
        except Exception:
            def _clean(val: Any) -> Any:
                if hasattr(val, "name") and ("CpSolverStatus" in type(val).__name__ or hasattr(val, "value")):
                    return getattr(val, "name", str(val))
                if isinstance(val, dict):
                    return {k: _clean(v) for k, v in val.items()}
                if isinstance(val, (list, tuple, set)):
                    return [_clean(v) for v in val]
                return val

            raw = result.model_dump(mode="python") if hasattr(result, "model_dump") else getattr(result, "__dict__", result)
            from fastapi.encoders import jsonable_encoder
            payload = jsonable_encoder(_clean(raw))
        return JSONResponse(status_code=status.HTTP_200_OK, content=payload)
    if not idempotency_key:
        raise HTTPException(status_code=422, detail="Idempotency-Key header is required for wizard generation")
    from app.api.v1.solve_jobs import enqueue_wizard_job
    return await enqueue_wizard_job(
        req,
        db,
        idempotency_key,
        trace_mode=explicit_trace_mode,
        request_id=explicit_request_id,
    )


async def _determine_next_version_label(db_session, institution_id: Optional[int] = None) -> str:
    """
    Computes a clean, sequential version label (e.g. V8, V9, V10)
    by inspecting existing version labels in PostgreSQL for the active tenant.
    """
    import re
    stmt = select(TimetableVersion.version_label)
    inst_id = institution_id or (getattr(db_session, "info", {}) or {}).get("institution_id") or current_institution_id()
    if type(inst_id) is int and inst_id > 0:
        stmt = stmt.where(TimetableVersion.institution_id == inst_id)
    res = await db_session.execute(stmt)
    labels = res.scalars().all()
    max_v = 7  # Baseline official Excel is V7
    for lbl in labels:
        if not lbl:
            continue
        m = re.search(r'^V(\d+)$', str(lbl).strip(), re.IGNORECASE)
        if m:
            val = int(m.group(1))
            if val > max_v:
                max_v = val
    return f"V{max_v + 1}"


async def _safe_set_tenant_session(db_session: AsyncSession, inst_id: int) -> None:
    """Safely apply transaction-scoped tenant context to session, respecting PostgreSQL vs SQLite dialects."""
    if type(inst_id) is not int or inst_id < 1:
        raise ValueError("Tenant-scoped database work requires a valid institution ID")
    db_session.info["institution_id"] = inst_id
    bind = getattr(db_session, "bind", None)
    if bind is None and hasattr(db_session, "get_bind"):
        try:
            bind = db_session.get_bind()
        except Exception:
            bind = None
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect_name == "postgresql":
        # Fail closed: swallowing a failed transaction-local RLS setup can let
        # the caller continue with a session whose tenant scope is unknown.
        await db_session.execute(
            text("SELECT set_config('app.current_institution_id', :tenant_id, true)"),
            {"tenant_id": str(inst_id)},
        )


def _durable_wizard_outcome(
    *, result: dict, matrix: Any, room_pending: bool, publication_status: str,
    version_id: int, candidate_entries_count: int, persisted_entry_count: int,
    academic_policy_status: str | None = None, staffing_status: str | None = None,
    staffing_findings: list[dict[str, Any]] | None = None,
    provisional_class_coverage: bool = False,
) -> dict:
    """Build the authoritative terminal job outcome stored in the commit transaction.

    The durable worker observes this row already terminal after the wizard
    transaction commits, so it intentionally does not replace this payload with
    the later API response. Keep the persisted shape aligned with that response
    and retain canonical demand evidence needed by job pollers.
    """
    from app.services.class_coverage_draft import ROOM_PENDING_PROFILE

    complete = bool(result.get("is_complete", False))
    outcome = {
        "solver_status": result.get("solver_status", result.get("status")),
        "validation_status": (
            "CLASS_COVERAGE_ONLY" if provisional_class_coverage
            else "ROOM_PENDING" if room_pending else "VALIDATED"
        ),
        "persistence_status": "COMMITTED",
        "publication_status": publication_status,
        "version_id": version_id,
        "candidate_entries_count": candidate_entries_count,
        "entries_count": persisted_entry_count,
        "persisted_entry_count": persisted_entry_count,
        "constraint_matrix": jsonable_encoder(matrix),
        "is_complete": complete,
        "completion_rate": result.get("completion_rate"),
        "unscheduled_demand": result.get("unscheduled_demand"),
        "candidate_assignment_periods": result.get("candidate_assignment_periods"),
        "valid_demand_covered_periods": result.get("valid_demand_covered_periods"),
        "excess_assignment_periods": result.get("excess_assignment_periods"),
        "unmapped_assignment_periods": result.get("unmapped_assignment_periods"),
        "duplicate_assignment_periods": result.get("duplicate_assignment_periods"),
        "demand_report": jsonable_encoder(result.get("demand_report")),
        "demand_stage_trace": jsonable_encoder(result.get("demand_stage_trace")),
        "academic_policy_status": academic_policy_status,
        "staffing_status": staffing_status,
        "staffing_findings": jsonable_encoder(staffing_findings or []),
        "hard_violations": result.get("hard_violations", 0),
        "hard_constraint_violations": result.get("hard_constraint_violations"),
        "conflict_checker_hard_violations": result.get("conflict_checker_hard_violations"),
        "soft_violations": result.get("soft_violations", 0),
        "runtime_seconds": result.get("runtime_seconds", 0.0),
        "message": result.get("message") or "Draft saved",
        "newly_scheduled_sections": result.get("newly_scheduled_sections") or [
            s.get("section_name")
            for s in (result.get("demand_report") or {}).get("section_details", [])
            if s.get("section_name")
        ],
    }
    if room_pending:
        outcome.update({
            "status": ROOM_PENDING_PROFILE,
            "acceptance_profile": ROOM_PENDING_PROFILE,
            "room_assignment_status": "PENDING",
            "class_coverage_status": "COMPLETE" if complete else "INCOMPLETE",
        })
    if provisional_class_coverage:
        outcome.update({
            "status": "PROVISIONAL_CLASS_COVERAGE_ONLY",
            "acceptance_profile": "PROVISIONAL_CLASS_COVERAGE_ONLY",
            "room_assignment_status": "OUT_OF_SCOPE",
            "class_coverage_status": (
                "COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND" if complete else "INCOMPLETE"
            ),
            "publishable": False,
        })
    if not room_pending and not provisional_class_coverage:
        outcome["status"] = result.get("status")
        outcome["room_assignment_status"] = "ASSIGNED"
    return outcome


async def _determine_version_publication_status(
    db_session: AsyncSession,
    scheduled_section_count: int,
    publish_if_complete: bool = False,
    is_validated: bool = True,
    unscheduled_periods: int = 0,
    institution_id: Optional[int] = None,
    is_provisional: bool = False,
) -> Tuple[bool, bool]:
    """
    Determines whether a generated timetable version qualifies to be published as 'is_current = True'.
    
    Invariants:
    1. A solve that is NOT fully validated (has hard clashes or agent vetoes) must NEVER be marked current (is_current = False)
       and must NEVER demote existing timetables.
    2. A solve with missing/unscheduled curriculum contact periods (unscheduled_periods > 0) is INCOMPLETE
       and must NEVER be marked current (is_current = False).
    3. A provisional / room-pending solve (is_provisional=True) must NEVER be marked current.
    4. A partial solve (< total active sections) must NEVER be marked current (is_current = False)
       and must NEVER demote existing timetables.
    5. A complete solve (scheduled_section_count >= total active sections) can only become current
       if publish_if_complete is explicitly True AND is_validated is True AND unscheduled_periods == 0 AND not is_provisional.
    
    Returns:
        (is_current: bool, should_demote_existing: bool)
    """
    if is_provisional or not is_validated or unscheduled_periods > 0:
        return False, False

    inst_id = institution_id or (getattr(db_session, "info", {}) or {}).get("institution_id") or current_institution_id()
    sec_stmt = select(func.count(Section.id)).where(Section.is_active == True)
    if type(inst_id) is int and inst_id > 0:
        sec_stmt = sec_stmt.where(Section.institution_id == inst_id)
    total_active_secs_q = await db_session.execute(sec_stmt)
    total_active = total_active_secs_q.scalar() or 0

    if scheduled_section_count < total_active or total_active == 0:
        return False, False

    if publish_if_complete:
        return True, True

    return False, False


@router.get("/working-version-summary", response_model=WorkingVersionSummary)
async def get_working_version_summary(
    version_id: Optional[int] = Query(None, description="Specific timetable version ID to inspect")
):
    """
    Returns summary of the specified or current working timetable version, showing which sections
    are already scheduled, which are pending, and conflict tracking metadata.
    """
    from app.core import database as database_module
    active_inst_id = resolve_wizard_institution_id(
        None,
        current_institution_id(),
        getattr(getattr(database_module.engine, "dialect", None), "name", ""),
    )
    async with async_session_factory() as db_session:
        await _safe_set_tenant_session(db_session, active_inst_id)
        sec_q = await db_session.execute(
            select(Section.name)
            .where(Section.institution_id == active_inst_id, Section.is_active == True)
            .order_by(Section.name)
        )
        all_sections = [sn.strip() for sn in sec_q.scalars().all() if sn]

        working_ver = None
        if version_id is not None:
            ver_q = await db_session.execute(
                select(TimetableVersion).where(
                    TimetableVersion.id == version_id,
                    TimetableVersion.institution_id == active_inst_id,
                )
            )
            working_ver = ver_q.scalars().first()

        if not working_ver:
            ver_q = await db_session.execute(
                select(TimetableVersion)
                .where(TimetableVersion.institution_id == active_inst_id)
                .order_by(TimetableVersion.is_current.desc(), TimetableVersion.id.desc())
                .limit(10)
            )
            versions = ver_q.scalars().all()
            for v in versions:
                ec_q = await db_session.execute(
                    select(func.count(TimetableEntry.id)).where(
                        TimetableEntry.timetable_version_id == v.id,
                        TimetableEntry.institution_id == active_inst_id,
                    )
                )
                if (ec_q.scalar() or 0) > 0:
                    working_ver = v
                    break

            if not working_ver and versions:
                working_ver = versions[0]

        if not working_ver:
            return WorkingVersionSummary(
                version_id=None,
                version_label="None",
                total_sections=0,
                scheduled_sections=[],
                available_sections=all_sections,
                pending_sections=all_sections,
                total_entries=0,
                is_current=False,
                notes="No working timetable versions found in database."
            )

        sec_counts_q = await db_session.execute(
            select(
                Section.name,
                func.count(TimetableEntry.id),
                func.min(TimetableEntry.created_at),
                func.max(TimetableEntry.created_at)
            )
            .join(Section, TimetableEntry.section_id == Section.id)
            .where(
                TimetableEntry.timetable_version_id == working_ver.id,
                TimetableEntry.institution_id == active_inst_id,
                Section.institution_id == active_inst_id,
            )
            .group_by(Section.name)
            .order_by(Section.name)
        )
        scheduled_list = []
        scheduled_names = set()
        section_timestamps: Dict[str, str] = {}
        total_entries = 0
        for s_name, s_count, s_min_dt, s_max_dt in sec_counts_q.all():
            clean_name = str(s_name).strip()
            c_ist = format_indian_12h(s_min_dt) or format_indian_12h(working_ver.created_at)
            u_ist = format_indian_12h(s_max_dt) or c_ist
            scheduled_list.append({
                "name": clean_name,
                "slots": s_count,
                "slots_count": s_count,
                "created_at_ist": c_ist,
                "updated_at_ist": u_ist,
            })
            if c_ist:
                section_timestamps[clean_name] = c_ist
            scheduled_names.add(clean_name)
            total_entries += s_count

        pending_list = [s for s in all_sections if s not in scheduled_names]

        return WorkingVersionSummary(
            version_id=working_ver.id,
            version_label=working_ver.version_label,
            total_sections=len(scheduled_list),
            scheduled_sections=scheduled_list,
            available_sections=all_sections,
            pending_sections=pending_list,
            total_entries=total_entries,
            is_current=working_ver.is_current,
            notes=working_ver.notes,
            created_at_ist=format_indian_12h(working_ver.created_at),
            updated_at_ist=format_indian_12h(working_ver.updated_at),
            section_timestamps=section_timestamps
        )


async def execute_wizard_generation(req: TimetableGenerationRequest):
    """
    Ingests wizard parameters, queries live PostgreSQL tables for real course hours and faculty assignments,
    and runs the CP-SAT solver to generate a 100% clash-free timetable matrix.
    """
    from app.core import database as database_module
    from app.services.class_coverage_draft import (
        ROOM_PENDING_PROFILE,
        build_room_pending_solver_inputs,
        mark_room_rules_deferred,
        without_synthetic_rooms,
    )
    room_pending_mode = bool(getattr(req, "defer_room_assignment", False))
    provisional_class_coverage_mode = bool(getattr(req, "provisional_class_coverage", False))
    provisional_use_known_faculty = bool(getattr(req, "provisional_use_known_faculty", False))
    provisional_persist_known_faculty = bool(getattr(req, "provisional_persist_known_faculty", False))
    active_inst_id = resolve_wizard_institution_id(
        getattr(req, "institution_id", None),
        current_institution_id(),
        getattr(getattr(database_module.engine, "dialect", None), "name", ""),
    )
    start_time = time.perf_counter()
    from app.services.solve_job_context import current_solve_job_attempt, current_solve_job_id
    durable_job_id = current_solve_job_id()
    durable_job_attempt = current_solve_job_attempt()
    async def _p06_event(event_type: str, phase_status: str, payload: Optional[dict] = None) -> None:
        if not durable_job_id:
            return
        if durable_job_attempt is None:
            raise HTTPException(status_code=409, detail="Durable solve worker attempt token is missing")
        from app.services.durable_solve_jobs import append_job_event
        p06_inst_id = current_institution_id() or active_inst_id
        async with async_session_factory() as p06_db:
            await _safe_set_tenant_session(p06_db, int(p06_inst_id))
            await append_job_event(
                p06_db, int(p06_inst_id), durable_job_id,
                event_type, payload or {}, status=phase_status,
                expected_attempt_count=durable_job_attempt,
            )

    solver_progress_collector = _BoundedSolverProgressCollector(started_at=time.monotonic())

    def capture_solver_progress(update: dict) -> None:
        if durable_job_id:
            solver_progress_collector.record(update)

    async def persist_solver_progress_samples() -> None:
        if not durable_job_id or durable_job_attempt is None:
            return
        samples = solver_progress_collector.snapshot()
        if not samples:
            return
        from app.services.durable_solve_jobs import append_job_event
        p06_inst_id = int(current_institution_id() or active_inst_id)
        async with async_session_factory() as p06_db:
            await _safe_set_tenant_session(p06_db, p06_inst_id)
            try:
                for sample in samples:
                    await append_job_event(
                        p06_db,
                        p06_inst_id,
                        durable_job_id,
                        "solver_progress",
                        sample,
                        expected_attempt_count=durable_job_attempt,
                        commit=False,
                    )
                await p06_db.commit()
            except Exception:
                await p06_db.rollback()
                raise

    await _p06_event("wizard_inputs_loading", "running", {"phase": "input_loading"})
    logger.info(
        "[Wizard Solve] Received timetable generation request: sections=%s, mode=%s, is_incremental=%s, target_version_id=%s, requested_timeout=%s",
        req.sections,
        getattr(req, "generation_mode", "incremental"),
        getattr(req, "is_incremental", True),
        req.target_version_id,
        getattr(req, "solver_timeout_seconds", None),
    )

    if not req.sections:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one target section must be selected."
        )
    if room_pending_mode and (
        str(getattr(req, "generation_mode", "incremental")).strip().lower() != "fresh"
        or getattr(req, "target_version_id", None) is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Room-pending class coverage must be generated as a fresh version; "
                "it cannot replace, extend, or target an existing timetable version."
            ),
        )
    if provisional_class_coverage_mode and not room_pending_mode:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Provisional class coverage requires fresh roomless generation. "
                "It cannot replace, extend, or publish an operational timetable."
            ),
        )
    if provisional_use_known_faculty and not provisional_class_coverage_mode:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Known-faculty provisional solving requires provisional roomless class-coverage mode.",
        )
    if provisional_persist_known_faculty and not provisional_use_known_faculty:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Persisting source faculty in a provisional draft requires known-faculty conflict constraints.",
        )
    if provisional_class_coverage_mode and getattr(req, "assignments", None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Provisional class coverage uses the selected live section-subject demand snapshot; "
                "request assignments cannot override that source."
            ),
        )

    # 1. Fetch live Section metadata & Section-Subject allocations from PostgreSQL
    sections_list = []
    section_db_map: Dict[str, Section] = {}
    approved_policy_snapshot = None
    policy_compile_error: Optional[str] = None
    sec_subject_fac_map: Dict[tuple, str] = {}
    sec_subject_hours_map: Dict[tuple, int] = {}
    fallback_fac_pool: List[str] = []
    all_candidate_slots: List[Dict[str, Any]] = []

    async with async_session_factory() as db_session:
        await _safe_set_tenant_session(db_session, active_inst_id)
        # Read the source ledger before the first solver master-data read. The
        # same tenant context and READ COMMITTED transaction then loads all
        # source inputs; a post-load read below detects intervening commits.
        from app.services.institution_source_revision_service import get_institution_source_revision
        input_revision_before = await get_institution_source_revision(db_session, int(active_inst_id))
        # Fetch target sections
        sec_q = await db_session.execute(select(Section).where(
            Section.institution_id == active_inst_id, Section.is_active.is_(True),
            Section.name.in_(req.sections)
        ))
        db_secs = sec_q.scalars().all()
        _validate_selected_sections(req.sections, db_secs, provisional_class_coverage_mode)
        for s in db_secs:
            section_db_map[str(s.name)] = s
            sections_list.append({
                "id": s.name,
                "section_record_id": int(s.id),
                "name": s.name,
                "year_level": s.year_level,
                "academic_year_id": int(s.academic_year_id) if s.academic_year_id is not None else None,
                "student_count": s.strength,
                "strength": s.strength,
                "anchor_room_id": s.anchor_room_id,
                "anchor_room_code": s.anchor_room_code,
            })

        sec_ids = [int(s.id) for s in db_secs]
        try:
            from datetime import date
            from app.services.academic_policy_compiler import (
                compile_approved_policy_snapshot,
                resolve_policy_scope_dimensions,
            )
            academic_year_ids = {int(getattr(s, "academic_year_id")) for s in db_secs if getattr(s, "academic_year_id", None) is not None}
            if len(academic_year_ids) != 1 or len(sec_ids) != len(req.sections):
                raise ValueError("Selected sections do not resolve to one tenant academic year")
            assignment_scope_rows = [
                item.model_dump(mode="python") if hasattr(item, "model_dump") else dict(item)
                for item in (req.assignments or [])
            ]
            program_codes, components = await resolve_policy_scope_dimensions(
                db_session, db_secs, assignment_scope_rows,
            )
            approved_policy_snapshot = await compile_approved_policy_snapshot(
                db_session,
                institution_id=active_inst_id,
                academic_year_id=next(iter(academic_year_ids)),
                as_of=date.today(),
                section_ids=set(sec_ids),
                year_levels={int(s.year_level) for s in db_secs if s.year_level is not None},
                program_codes=program_codes,
                components=components,
            )
        except Exception as exc:
            policy_compile_error = str(exc)
            logger.warning("[Wizard Solve] Approved policy compilation failed closed: %s", exc)

        if (approved_policy_snapshot is None or policy_compile_error) and not provisional_class_coverage_mode:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "code": "APPROVED_POLICY_SNAPSHOT_UNAVAILABLE",
                    "message": "Solve was not started because the exact-scope approved policy snapshot could not be compiled.",
                    "reason": policy_compile_error or "No approved policy snapshot was returned.",
                },
            )
        if provisional_class_coverage_mode:
            # This mode proves class-period coverage against live source rows
            # only. An absent/invalid signed policy must remain visible as
            # unverified metadata; it must not be replaced by a fabricated
            # ApprovedAcademicPolicySnapshot.
            approved_policy_snapshot = None

        # Fetch total active tenant sections for partial-scope policy verification
        total_active_tenant_sections = int(
            (await db_session.execute(
                select(func.count(Section.id)).where(
                    Section.institution_id == active_inst_id,
                    Section.is_active.is_(True),
                )
            )).scalar() or len(db_secs)
        )

        # Fetch active faculty names and caps for tenant pool
        fac_q = await db_session.execute(
            select(
                Faculty.id, Faculty.name, Faculty.max_hours_per_week, Faculty.designation,
                Faculty.cadre, Faculty.max_daily_classes, Faculty.relief_hours, Faculty.availability,
                Faculty.subject_preferences,
            )
            .where(Faculty.institution_id == active_inst_id, Faculty.name.isnot(None))
            .order_by(Faculty.name)
        )
        fac_caps: Dict[str, int] = {}
        fac_daily_caps: Dict[str, int] = {}
        fac_cadres: Dict[str, str] = {}
        fac_id_to_name: Dict[int, str] = {}
        fac_relief_by_id: Dict[int, int] = {}
        faculty_rows = fac_q.all()
        try:
            fac_availability_by_name = _compile_faculty_availability([
                (int(fid), str(fn or ""), availability)
                for fid, fn, _max_h, _desig, _cadre, _max_daily, _relief_hours, availability, _preferences
                in faculty_rows
            ])
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        fac_subject_preferences = _compile_faculty_subject_preferences([
            (int(fid), str(fn or ""), preferences)
            for fid, fn, _max_h, _desig, _cadre, _max_daily, _relief_hours, _availability, preferences
            in faculty_rows
        ])
        for fid, fn, max_h, desig, cadre, max_daily, relief_hours, availability, _preferences in faculty_rows:
            fn_clean = str(fn).strip()
            if fn_clean and ":" not in fn_clean and not fn_clean[0].isdigit() and fn_clean not in ["***", "-", "NONE"]:
                fac_id_to_name[fid] = fn_clean
                fac_relief_by_id[int(fid)] = max(int(relief_hours or 0), 0)
                clean_u = fn_clean.upper()
                if any(clean_u.startswith(p) for p in ("I ", "II ", "III ", "IV ")) or any(k in clean_u for k in ("AIML-", "CS-", "DS-", "CSBS", "IOT")):
                    continue
                fallback_fac_pool.append(fn_clean)
                # Respect the calibrated max_hours_per_week directly from PostgreSQL
                base_cap = max_h if (max_h and 4 <= max_h <= 30) else 18
                eff_cap = max(1, base_cap - max(int(relief_hours or 0), 0))
                fac_caps[fn_clean] = eff_cap
                fac_caps[clean_u] = eff_cap
                fac_daily_caps[fn_clean] = int(max_daily or 5)
                fac_daily_caps[clean_u] = int(max_daily or 5)
                fac_daily_caps[re.sub(r"[^A-Z0-9]", "", clean_u)] = int(max_daily or 5)
                fac_cadres[fn_clean] = str(cadre or desig or "")
                fac_cadres[clean_u] = str(cadre or desig or "")

        faculty_ids_by_normalized_name: Dict[str, set[int]] = defaultdict(set)
        for faculty_id, faculty_name in fac_id_to_name.items():
            identity = re.sub(r"[^A-Z0-9]", "", faculty_name.upper())
            if identity:
                faculty_ids_by_normalized_name[identity].add(faculty_id)

        def resolve_faculty_id(faculty_name: Optional[str]) -> Optional[int]:
            identity = re.sub(r"[^A-Z0-9]", "", (faculty_name or "").upper())
            matches = faculty_ids_by_normalized_name.get(identity, set())
            return next(iter(matches)) if len(matches) == 1 else None

        def is_pseudo_or_section_faculty(f: Optional[str]) -> bool:
            if not f:
                return True
            u = f.strip().upper()
            if u in ("VIRTUAL", "NONE", "NULL", "TBD", "NA", "NOTASSIGNED", "-", "***", "FACULTY", "MENTOR"):
                return True
            if u.startswith(("FACULTY (", "MENTOR (", "TRAINER (")):
                return True
            # Section codes mistakenly placed into faculty fields
            if any(u.startswith(p) for p in ("I ", "II ", "III ", "IV ", "I-", "II-", "III-", "IV-")):
                return True
            if any(k in u for k in ("AIML", "CSBS", "IOT", "DS-", "CS-", "BS(DS)", "MSC(DS)", "MTECH(DS)")):
                return True
            return False

        def is_self_directed_subject(sub_code: str, stype: str = "") -> bool:
            return CPSATSolver.is_self_directed_subject(stype, sub_code)

        def is_pure_sl(sub_code: str, stype: str = "") -> bool:
            sc_u = sub_code.strip().upper()
            st_u = stype.strip().upper()
            if sc_u in ("22MH301", "22LB001", "22CN001", "22OE301", "MINORS", "HONORS", "MINORS/HONORS", "LIBRARY", "COUNSELLING", "LIB", "COUNSELL", "CRT-FSD", "CRT", "OE"):
                return False
            if st_u in ("MINORS", "HONORS", "LIBRARY", "COUNSELLING", "LIB", "CRT", "OE"):
                return False
            if any(k in sc_u for k in ("CRT", "OE")):
                return False
            return (
                sc_u.startswith("22SL")
                or sc_u in ("SL", "SL/EL", "SL_EL", "SELF LEARNING", "SELF-LEARNING")
                or st_u in ("SL", "SL_EL", "SL/EL")
                or any(k in sc_u for k in ("SL/EL", "SL_EL", "SELF LEARNING"))
            )

        def get_faculty_cap(f_name: Optional[str]) -> int:
            if not f_name:
                return 14
            f_clean = f_name.strip()
            if f_clean in fac_caps:
                return fac_caps[f_clean]
            if f_clean.upper() in fac_caps:
                return fac_caps[f_clean.upper()]
            return 14

        # Build known subject -> faculty mapping from existing SectionSubject assignments across all roles
        known_sub_fac_map: Dict[str, List[str]] = {}
        for role_col in (SectionSubject.lecture_faculty_id, SectionSubject.lab_lead_faculty_id, SectionSubject.tutorial_faculty_id):
            sub_fac_q = await db_session.execute(
                select(Subject.code, Faculty.name)
                .join(SectionSubject, SectionSubject.subject_id == Subject.id)
                .join(Faculty, role_col == Faculty.id)
                .where(
                    role_col.isnot(None),
                    Subject.institution_id == active_inst_id,
                    SectionSubject.institution_id == active_inst_id,
                    Faculty.institution_id == active_inst_id,
                )
            )
            for s_code, f_name in sub_fac_q.all():
                if s_code and f_name:
                    clean_sc = str(s_code).strip().upper()
                    clean_fn = str(f_name).strip()
                    if clean_fn in fallback_fac_pool:
                        if clean_fn not in known_sub_fac_map.setdefault(clean_sc, []):
                            known_sub_fac_map[clean_sc].append(clean_fn)
        def resolve_real_faculty(sec_n: str, subj_c: str, role_sfx: str = "") -> str:
            if CPSATSolver.is_self_directed_subject(role_sfx, subj_c):
                return ""
            if provisional_class_coverage_mode:
                # Instructor eligibility/workload is an independent readiness
                # dimension. Do not prevent class-period placement or invent a
                # teacher when this explicitly provisional mode is requested.
                return ""
            clean_c = subj_c.split("(")[0].strip().upper()
            cands = sorted({
                name for name in known_sub_fac_map.get(clean_c, [])
                if not is_pseudo_or_section_faculty(name)
            })
            candidate_note = (
                " Same-subject faculty matches are unapproved candidates only: "
                + ", ".join(cands) + "."
                if cands else ""
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"No recorded subject-qualified faculty for {sec_n} / {subj_c} ({role_sfx}). "
                    f"Add an explicit current component assignment before staffed generation.{candidate_note}"
                ),
            )

        # Keep recorded component teachers separate: the approved lecture,
        # tutorial and practical assignments may belong to different people.
        section_subject_lead: Dict[Tuple[str, str, str], str] = {}
        allocated_faculty_hours: Dict[str, int] = defaultdict(int)

        def get_balanced_faculty(base_fac: Optional[str], sec_n: str, subj_c: str, role_sfx: str, slots: int) -> str:
            clean_c = subj_c.split("(")[0].strip().upper()
            sec_clean = sec_n.strip().upper()
            cache_key = (sec_clean, clean_c, role_sfx.strip().upper())

            # Discard corrupted section names mistakenly stored as faculty
            if is_pseudo_or_section_faculty(base_fac):
                base_fac = None

            # 1. If this section and subject already has a locked lead faculty, ALWAYS return them
            if cache_key in section_subject_lead:
                lead = section_subject_lead[cache_key]
                allocated_faculty_hours[lead] += slots
                return lead

            # 2. If explicit base faculty is provided in DB/request, ALWAYS use them as the lead
            # NEVER replace or eject a designated teacher with an 'available' candidate!
            if base_fac and base_fac.strip():
                fac_name = base_fac.strip()
                section_subject_lead[cache_key] = fac_name
                allocated_faculty_hours[fac_name] += slots
                return fac_name

            # Never turn a same-subject mapping from another section/component
            # into an assignment. Such records are diagnostic candidates only;
            # staffing needs an explicit mapping for this exact component.
            fac = resolve_real_faculty(sec_n, subj_c, role_sfx)
            section_subject_lead[cache_key] = fac
            allocated_faculty_hours[fac] += slots
            return fac

        # Fetch section_subjects with joined subjects and faculty
        sec_db_subjects: Dict[str, List[Dict[str, Any]]] = {}
        database_source_components: List[Dict[str, Any]] = []
        gpu_required_subject_codes: set[str] = set()
        is_self_d: bool = False
        self_d_type: str = "L"
        is_idp: bool = False
        is_oe: bool = False
        if sec_ids:
            ss_q = await db_session.execute(
                select(SectionSubject, Subject)
                .options(
                    selectinload(SectionSubject.lecture_faculty),
                    selectinload(SectionSubject.tutorial_faculty),
                    selectinload(SectionSubject.lab_lead_faculty)
                )
                .join(Subject, SectionSubject.subject_id == Subject.id)
                .where(
                    SectionSubject.institution_id == active_inst_id,
                    Subject.institution_id == active_inst_id,
                    SectionSubject.section_id.in_(sec_ids),
                )
            )
            from app.services.assignment_demand_validation import invalid_assignment_demand_components
            for ss_row, sub_row in ss_q.all():
                invalid_demand = invalid_assignment_demand_components(ss_row)
                if invalid_demand:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "message": "Persisted curriculum demand is invalid; correct it before timetable generation.",
                            "assignment_id": int(ss_row.id),
                            "invalid_components": invalid_demand,
                        },
                    )
                is_self_d = False
                self_d_type = "L"
                is_idp = False
                is_oe = False
                if bool(getattr(sub_row, "gpu_required", False)):
                    gpu_required_subject_codes.add(str(sub_row.code).strip().upper())
                sec_obj = next((s for s in db_secs if s.id == ss_row.section_id), None)
                if not sec_obj:
                    continue
                s_name = sec_obj.name
                sub_code = sub_row.code.strip().upper()
                stype = getattr(sub_row, "slot_type", "L") or "L"
                sub_full_name = getattr(sub_row, "full_name", None) or getattr(sub_row, "name", None) or sub_code

                # Capture the actual selected database L/T/P source before
                # policy filters (for example senior Library exclusion) or
                # IDP/session shaping alter the wizard's working component.
                for activity, raw_periods in (
                    ("L", ss_row.lecture_slots_needed),
                    ("T", ss_row.tutorial_slots_needed),
                    ("P", ss_row.lab_slots_needed),
                ):
                    if raw_periods and int(raw_periods) > 0:
                        database_source_components.append({
                            "section_id": int(sec_obj.id),
                            "section_record_id": int(sec_obj.id),
                            "section_name": s_name,
                            "section_subject_record_id": int(ss_row.id),
                            "subject_record_id": int(sub_row.id),
                            "subject_code": sub_code,
                            "activity_type": activity,
                            "subject_type": stype,
                            "slots_needed": int(raw_periods),
                            "total_slots_needed": int(raw_periods),
                        })

                # HC-14: Exactly 2nd year receives 1 library slot, PG/Yr-1 retain curriculum library; 3rd & 4th years receive 0
                if (not provisional_class_coverage_mode and sec_obj and sec_obj.year_level in (3, 4)
                        and CPSATSolver.is_library_subject(sub_code, stype, sub_full_name)):
                    continue

                is_idp = CPSATSolver.is_idp_subject(sub_code, stype, sub_full_name)
                is_oe = CPSATSolver.is_oe_subject(sub_code, stype, sub_full_name)
                is_self_d = CPSATSolver.is_self_directed_subject(stype, sub_code)
                # Keep the canonical activity label independent of whether an
                # activity is exempt from teacher/resource handling. The typed
                # label is part of policy and credits-manifest identity.
                if is_idp:
                    solver_subject_type = "IDP"
                elif CPSATSolver.is_library_subject(sub_code, stype, sub_full_name):
                    solver_subject_type = "LIBRARY"
                elif CPSATSolver.is_sl_subject(sub_code, stype, sub_full_name):
                    solver_subject_type = "SL_EL"
                elif CPSATSolver.is_counselling_subject(sub_code, stype, sub_full_name):
                    solver_subject_type = "COUNSELLING"
                elif CPSATSolver.is_minors_subject(sub_code, stype, sub_full_name):
                    solver_subject_type = "MINORS"
                elif CPSATSolver.is_oe_subject(sub_code, stype, sub_full_name):
                    solver_subject_type = "OE"
                elif stype in ("IIC", "CRT", "NPTEL", "MOOC", "COUNSELLING", "MINORS", "HONORS", "M_H"):
                    solver_subject_type = stype
                else:
                    solver_subject_type = "L"

                # Check lecture
                if (ss_row.lecture_slots_needed or 0) > 0:
                    l_needed = (
                        ss_row.lecture_slots_needed
                        if provisional_class_coverage_mode
                        else max(2, ss_row.lecture_slots_needed) if is_idp else ss_row.lecture_slots_needed
                    )
                    raw_l_fac = ss_row.lecture_faculty.name if ss_row.lecture_faculty else None
                    l_fac = (raw_l_fac if not is_pseudo_or_section_faculty(raw_l_fac) else "") if is_self_d else get_balanced_faculty(raw_l_fac, s_name, sub_code, "L", l_needed)
                    sec_db_subjects.setdefault(s_name, []).append({
                        # Keep stable source row IDs through solving. The
                        # activity tag distinguishes L/T/P on the assignment.
                        "section_id": int(sec_obj.id),
                        "section_record_id": int(sec_obj.id),
                        "section_name": s_name,
                        "section": s_name,
                        "section_subject_record_id": int(ss_row.id),
                        "subject_record_id": int(sub_row.id),
                        "activity_type": "L",
                        "subject_code": sub_code,
                        "gpu_required": bool(getattr(sub_row, "gpu_required", False)),
                        "subject_name": sub_full_name,
                        "subject_type": solver_subject_type,
                        "slots_needed": l_needed,
                        "total_slots_needed": l_needed,
                        "faculty_name": l_fac,
                        "faculty_id": (
                            None if not l_fac
                            else (getattr(ss_row, "lecture_faculty_id", None) or resolve_faculty_id(l_fac))
                        ),
                        "continuous_slots": 2 if is_idp else 1,
                        "co_faculty": []
                    })
                # Check tutorial
                if (ss_row.tutorial_slots_needed or 0) > 0:
                    t_needed = ss_row.tutorial_slots_needed
                    raw_t_fac = ss_row.tutorial_faculty.name if ss_row.tutorial_faculty else None
                    t_fac = (raw_t_fac if not is_pseudo_or_section_faculty(raw_t_fac) else "") if is_self_d else get_balanced_faculty(raw_t_fac, s_name, sub_code, "T", t_needed)
                    sec_db_subjects.setdefault(s_name, []).append({
                        "section_id": int(sec_obj.id),
                        "section_record_id": int(sec_obj.id),
                        "section_name": s_name,
                        "section": s_name,
                        "section_subject_record_id": int(ss_row.id),
                        "subject_record_id": int(sub_row.id),
                        "activity_type": "T",
                        "subject_code": f"{sub_code}(T)",
                        "gpu_required": bool(getattr(sub_row, "gpu_required", False)),
                        "subject_name": f"{sub_full_name} (Tutorial)",
                        "subject_type": "T",
                        "slots_needed": t_needed,
                        "total_slots_needed": t_needed,
                        "faculty_name": t_fac,
                        "faculty_id": (
                            None if not t_fac
                            else (getattr(ss_row, "tutorial_faculty_id", None) or resolve_faculty_id(t_fac))
                        ),
                        "continuous_slots": 1,
                        "co_faculty": []
                    })
                # Check lab (Rule G2: IDP is strictly 1 session of 2 continuous periods; do not duplicate)
                p_needed = int(ss_row.lab_slots_needed or 0)
                if p_needed > 0 and (not is_idp or provisional_class_coverage_mode):
                    raw_p_fac = ss_row.lab_lead_faculty.name if ss_row.lab_lead_faculty else None
                    p_fac = (raw_p_fac if not is_pseudo_or_section_faculty(raw_p_fac) else "") if is_self_d else get_balanced_faculty(raw_p_fac, s_name, sub_code, "P", p_needed)
                    co_facs = []
                    if ss_row.lab_co_faculty_ids and isinstance(ss_row.lab_co_faculty_ids, list):
                        for cid in ss_row.lab_co_faculty_ids:
                            cname = fac_id_to_name.get(cid)
                            if cname and not is_pseudo_or_section_faculty(cname) and cname != p_fac:
                                co_facs.append(cname)
                    raw_override = ss_row.lab_consecutive_override
                    lab_cont = min(2, int(raw_override)) if raw_override else min(2, p_needed)
                    sec_db_subjects.setdefault(s_name, []).append({
                        "section_id": int(sec_obj.id),
                        "section_record_id": int(sec_obj.id),
                        "section_name": s_name,
                        "section": s_name,
                        "section_subject_record_id": int(ss_row.id),
                        "subject_record_id": int(sub_row.id),
                        "activity_type": "P",
                        "subject_code": f"{sub_code}(P)",
                        "gpu_required": bool(getattr(sub_row, "gpu_required", False)),
                        "subject_name": f"{sub_full_name} (Lab)",
                        "subject_type": "P",
                        "slots_needed": p_needed,
                        "total_slots_needed": p_needed,
                        "faculty_name": p_fac,
                        "faculty_id": (
                            None if not p_fac
                            else (getattr(ss_row, "lab_lead_faculty_id", None) or resolve_faculty_id(p_fac))
                        ),
                        "continuous_slots": lab_cont,
                        "co_faculty": co_facs
                    })
                elif (ss_row.lab_slots_needed or 0) > 0 and is_idp and (ss_row.lecture_slots_needed or 0) == 0:
                    # IDP recorded as lab-only (e.g., III IOT) - add exactly one 2-hour IDP block
                    p_needed = int(ss_row.lab_slots_needed or 2)
                    raw_p_fac = ss_row.lab_lead_faculty.name if ss_row.lab_lead_faculty else None
                    p_fac = (raw_p_fac if not is_pseudo_or_section_faculty(raw_p_fac) else "") if is_self_d else get_balanced_faculty(raw_p_fac, s_name, sub_code, "P", 2)
                    co_facs = []
                    if ss_row.lab_co_faculty_ids and isinstance(ss_row.lab_co_faculty_ids, list):
                        for cid in ss_row.lab_co_faculty_ids:
                            cname = fac_id_to_name.get(cid)
                            if cname and not is_pseudo_or_section_faculty(cname) and cname != p_fac:
                                co_facs.append(cname)
                    sec_db_subjects.setdefault(s_name, []).append({
                        "section_id": int(sec_obj.id),
                        "section_record_id": int(sec_obj.id),
                        "section_name": s_name,
                        "section": s_name,
                        "section_subject_record_id": int(ss_row.id),
                        "subject_record_id": int(sub_row.id),
                        "activity_type": "P",
                        "subject_code": sub_code,
                        "gpu_required": bool(getattr(sub_row, "gpu_required", False)),
                        "subject_name": f"{sub_full_name} (Project)",
                        "subject_type": "IDP",
                        "slots_needed": p_needed if provisional_class_coverage_mode else 2,
                        "total_slots_needed": p_needed if provisional_class_coverage_mode else 2,
                        "faculty_name": p_fac,
                        "faculty_id": (
                            None if not p_fac
                            else (getattr(ss_row, "lab_lead_faculty_id", None) or resolve_faculty_id(p_fac))
                        ),
                        "continuous_slots": min(2, p_needed) if provisional_class_coverage_mode else 2,
                        "co_faculty": co_facs
                    })

    # If any selected section wasn't in DB, provide default fallback

    # 2. Map course assignments and faculty per section
    section_subjects = []
    faculty_map: Dict[str, List[str]] = {}
    canonical_source_demand_by_section: Dict[str, int] = {}
    for name, items in sec_db_subjects.items():
        base_demand = sum(int(item.get("slots_needed") or 0) for item in items)
        sec_obj = section_db_map.get(name)
        is_fourth_sec = bool((sec_obj and sec_obj.year_level == 4) or any(name.strip().upper().startswith(p) for p in ("IV ", "IV-", "IV_")) or " IV" in name.strip().upper())
        if not provisional_class_coverage_mode and is_fourth_sec:
            has_sl = any(is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", ""))) for it in items)
            if not has_sl:
                base_demand += 12
            else:
                sl_curr = sum(int(it.get("slots_needed") or 0) for it in items if is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", ""))))
                base_demand += (12 - sl_curr)
        canonical_source_demand_by_section[name] = base_demand

    has_tagged_assignments = any(
        (getattr(a, "section_name", None) or getattr(a, "section", None) or getattr(a, "section_id", None))
        for a in (req.assignments or [])
    )

    for sec_idx, sec in enumerate(req.sections, start=1):
        sec_match = next((s for s in db_secs if s.name == sec or s.id == sec), None)
        is_senior = bool(sec_match and sec_match.year_level in (3, 4))

        # Check for assignments designated specifically for this section
        matched_assigns = []
        if req.assignments:
            sec_id_str = str(sec_match.id) if sec_match else None
            matched_assigns = [
                a for a in req.assignments
                if (getattr(a, "section_name", None) or getattr(a, "section", None) or getattr(a, "section_id", None)) in (
                    {sec} | ({sec_id_str, getattr(sec_match, "id", None)} if sec_match else set())
                )
            ]

        if matched_assigns:
            # 1. Use the specifically matched course assignments for this section
            # A. Deduplicate typo / redundant courses (e.g. MFSC when MFCS exists, duplicate LIB/LIBRARY)
            has_mfcs = any("MFCS" in str(getattr(it, "subject_code", "")).upper() for it in matched_assigns)
            clean_assigns = []
            for it in matched_assigns:
                sc_up = str(getattr(it, "subject_code", "")).strip().upper()
                st_up = str(getattr(it, "subject_type", "") or "").strip().upper()
                sname_up = str(getattr(it, "subject_name", None) or getattr(it, "name", None) or "").upper()
                if is_senior and CPSATSolver.is_library_subject(sc_up, st_up, sname_up):
                    continue
                if not provisional_class_coverage_mode and has_mfcs and "MFSC" in sc_up:
                    continue
                if "LIBRARY" in sc_up and any("LIB" == str(getattr(o, "subject_code", "")).strip().upper() for o in clean_assigns):
                    continue
                clean_assigns.append(it)

            canonical_assignment_demand = 0
            for assign in clean_assigns:
                subject_code = str(getattr(assign, "subject_code", "")).upper()
                assign_stype = str(getattr(assign, "subject_type", "") or "")
                assign_sname = str(getattr(assign, "subject_name", None) or getattr(assign, "name", None) or "")
                is_idp_source = CPSATSolver.is_idp_subject(subject_code, assign_stype, assign_sname)
                is_cc_source = any(key in subject_code for key in ("CC", "COMPETITIVE CODING"))
                default_source_hours = (
                    4 if is_cc_source
                    else 2 if assign_stype == "P"
                    else 3
                )
                source_hours = 2 if is_idp_source else getattr(
                    assign, "weekly_hours", default_source_hours
                )
                if source_hours is None:
                    raise HTTPException(
                        status_code=422,
                        detail={
                            "code": "CANONICAL_SOURCE_DEMAND_INVALID",
                            "section": sec,
                            "reason": "A selected curriculum assignment has no weekly demand value.",
                        },
                    )
                canonical_assignment_demand += int(source_hours)
            is_fourth_sec = bool((sec_match and sec_match.year_level == 4) or any(sec.strip().upper().startswith(p) for p in ("IV ", "IV-", "IV_")) or " IV" in sec.strip().upper())
            if not provisional_class_coverage_mode and is_fourth_sec:
                has_sl = any(is_pure_sl(str(getattr(it, "subject_code", "")), str(getattr(it, "subject_type", ""))) for it in clean_assigns)
                if not has_sl:
                    canonical_assignment_demand += 12
                else:
                    sl_curr = sum(int(getattr(it, "weekly_hours", 2) or 0) for it in clean_assigns if is_pure_sl(str(getattr(it, "subject_code", "")), str(getattr(it, "subject_type", ""))))
                    canonical_assignment_demand += (12 - sl_curr)
            canonical_source_demand_by_section[sec] = canonical_assignment_demand

            assign_needed_map = {}
            for idx_a, assign in enumerate(clean_assigns):
                is_idp = CPSATSolver.is_idp_subject(assign.subject_code, getattr(assign, "subject_type", ""), getattr(assign, "subject_name", ""))
                is_cc = any(k in assign.subject_code.upper() for k in ("CC", "COMPETITIVE CODING"))
                default_hours = 4 if is_cc else (2 if assign.subject_type == "P" else 3)
                needed_slots = 2 if is_idp else getattr(assign, "weekly_hours", default_hours)
                assign_needed_map[idx_a] = needed_slots

            for idx, assign in enumerate(clean_assigns, start=101):
                sub_id = f"{sec}_{assign.subject_code}_{sec_idx:02d}_{idx}"
                co_facs = [co.strip() for co in getattr(assign, "co_faculty", []) if co.strip() and not is_pseudo_or_section_faculty(co)]
                is_idp = CPSATSolver.is_idp_subject(assign.subject_code, getattr(assign, "subject_type", ""), getattr(assign, "subject_name", ""))
                needed_slots = assign_needed_map.get(idx - 101, 2 if is_idp else getattr(assign, "weekly_hours", 2 if assign.subject_type == "P" else 3))
                c_slots = 2 if is_idp else min(2, getattr(assign, "continuous_slots", 2 if assign.subject_type == "P" else 1))
                raw_fac = (assign.faculty_name or "").strip()
                fac_name = (
                    ("" if is_pseudo_or_section_faculty(raw_fac) else raw_fac)
                    if CPSATSolver.is_self_directed_subject(getattr(assign, "subject_type", ""), assign.subject_code)
                    else (
                        raw_fac if raw_fac and not is_pseudo_or_section_faculty(raw_fac)
                        else resolve_real_faculty(sec, assign.subject_code, assign.subject_type)
                    )
                )
                sec_rec_id = int(sec_match.id) if sec_match else None

                section_subjects.append({
                    "section_id": sec,
                    "section_record_id": sec_rec_id,
                    "section_name": sec,
                    "section": sec,
                    "subject_id": sub_id,
                    "subject_code": assign.subject_code,
                    "gpu_required": assign.subject_code.strip().upper() in gpu_required_subject_codes,
                    "subject_name": getattr(assign, "subject_name", None) or getattr(assign, "name", None) or assign.subject_code,
                    "subject_type": "IDP" if is_idp else assign.subject_type,
                    "slots_needed": needed_slots,
                    "total_slots_needed": needed_slots,
                    "faculty_name": fac_name,
                    "faculty_id": resolve_faculty_id(fac_name) if fac_name else None,
                    "co_faculty": co_facs,
                    "continuous_slots": c_slots
                })
                if fac_name:
                    faculty_map.setdefault(fac_name, []).append(assign.subject_code)
                for co in co_facs:
                    if co not in faculty_map:
                        faculty_map[co] = []
                    if assign.subject_code not in faculty_map[co]:
                        faculty_map[co].append(assign.subject_code)

        elif sec in sec_db_subjects and len(sec_db_subjects[sec]) > 0:
            # 2. Use live verified database curriculum for this section
            raw_c_items = sec_db_subjects[sec]

            # A. Deduplicate typo / redundant courses (e.g. MFSC when MFCS exists, duplicate LIB/LIBRARY)
            has_mfcs = any("MFCS" in str(it.get("subject_code", "")).upper() for it in raw_c_items)
            clean_c_items = []
            for it in raw_c_items:
                sc_up = str(it.get("subject_code", "")).strip().upper()
                if has_mfcs and "MFSC" in sc_up:
                    continue  # Skip MFSC typo if MFCS already present
                if (not provisional_class_coverage_mode and "LIBRARY" in sc_up
                        and any("LIB" == str(o.get("subject_code", "")).strip().upper() for o in clean_c_items)):
                    continue
                clean_c_items.append(dict(it))

            y_lvl = getattr(sec_match, "year_level", 2) or 2
            is_fourth_sec = (y_lvl == 4) or any(sec.upper().startswith(p) for p in ("IV ", "IV-", "IV_")) or " IV" in sec.upper()

            if is_fourth_sec and not provisional_class_coverage_mode:
                # 4th Year SL_EL follows its explicit institutional exception:
                # exactly 12 individual morning periods (P1 and P2 MON-SAT).
                # Preserve every other positive source L/T/P component, including
                # 22AM201; course-code heuristics must not erase curriculum demand.
                # 3. Core academic subjects allow up to 25-27 slots/week (excluding 4h Minors/Honors and 12h SL_EL).
                sl_c = next((it for it in clean_c_items if is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", "")))), None)
                if sl_c:
                    sl_c["slots_needed"] = 12
                    sl_c["continuous_slots"] = 1
                    sl_c["subject_code"] = "SL_EL"
                    sl_c["subject_type"] = "SL_EL"
                else:
                    clean_c_items.append({
                        "subject_code": "SL_EL",
                        "subject_type": "SL_EL",
                        "slots_needed": 12,
                        "continuous_slots": 1,
                        "faculty_name": f"MENTOR ({sec})",
                        "co_faculty": []
                    })
                core_c = [
                    it for it in clean_c_items
                    if not is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", "")))
                    and not CPSATSolver.is_minors_subject(it.get("subject_code", ""), it.get("subject_type", ""), it.get("subject_name", ""))
                ]
            # Do not trim source components to fit a section quota. The exact
            # approved quota/source-demand equality is checked after mapping
            # rows into the solver ledger below.

            for idx, c_item in enumerate(clean_c_items, start=101):
                if (not provisional_class_coverage_mode and is_senior
                        and CPSATSolver.is_library_subject(c_item["subject_code"], c_item.get("subject_type", ""), c_item.get("subject_name", ""))):
                    continue
                sub_id = f"{sec}_{c_item['subject_code']}_{sec_idx:02d}_{idx}"
                fac_name = c_item["faculty_name"]
                is_idp = CPSATSolver.is_idp_subject(c_item["subject_code"], c_item.get("subject_type", ""), c_item.get("subject_name", ""))
                is_sl = is_pure_sl(c_item["subject_code"], c_item.get("subject_type", ""))
                c_slots = (
                    c_item["continuous_slots"]
                    if provisional_class_coverage_mode
                    else 2 if (is_idp or (is_fourth_sec and is_sl))
                    else c_item["continuous_slots"]
                )
                needed_slots = (
                    c_item["slots_needed"]
                    if provisional_class_coverage_mode
                    else max(2, c_item["slots_needed"]) if is_idp
                    else c_item["slots_needed"]
                )
                sec_rec_id = int(sec_match.id) if sec_match else c_item.get("section_record_id")
                co_list = c_item.get("co_faculty", [])
                section_subjects.append({
                    "section_id": sec,
                    "section_record_id": sec_rec_id,
                    "section_name": sec,
                    "section": sec,
                    "subject_id": sub_id,
                    "section_subject_record_id": c_item.get("section_subject_record_id"),
                    "subject_record_id": c_item.get("subject_record_id"),
                    "activity_type": c_item.get("activity_type"),
                    "subject_code": c_item["subject_code"],
                    "gpu_required": bool(c_item.get("gpu_required", False)),
                    "subject_name": c_item.get("subject_name") or c_item.get("name") or c_item["subject_code"],
                    "subject_type": "IDP" if is_idp else c_item["subject_type"],
                    "total_slots_needed": needed_slots,
                    "slots_needed": needed_slots,
                    "faculty_name": fac_name,
                    "faculty_id": c_item.get("faculty_id") or (resolve_faculty_id(fac_name) if fac_name else None),
                    "co_faculty": co_list,
                    "continuous_slots": c_slots
                })
                if fac_name:
                    faculty_map.setdefault(fac_name, []).append(c_item["subject_code"])
                for co in co_list:
                    if co and c_item["subject_code"] not in faculty_map.setdefault(co, []):
                        faculty_map[co].append(c_item["subject_code"])

        elif req.assignments and not has_tagged_assignments:
            # 3. Untagged assignments in request: broadcast/apply to selected sections
            for idx, assign in enumerate(req.assignments, start=101):
                if is_senior and CPSATSolver.is_library_subject(assign.subject_code, getattr(assign, "subject_type", ""), getattr(assign, "subject_name", "")):
                    continue
                sub_id = f"{sec}_{assign.subject_code}_{sec_idx:02d}_{idx}"
                co_facs = [co.strip() for co in getattr(assign, "co_faculty", []) if co.strip() and not is_pseudo_or_section_faculty(co)]
                is_idp = CPSATSolver.is_idp_subject(assign.subject_code, getattr(assign, "subject_type", ""), getattr(assign, "subject_name", ""))
                is_cc = any(k in assign.subject_code.upper() for k in ("CC", "COMPETITIVE CODING"))
                default_hours = 4 if is_cc else (2 if assign.subject_type == "P" else 3)
                needed_slots = 2 if is_idp else getattr(assign, "weekly_hours", default_hours)
                c_slots = 2 if (is_idp or is_cc) else min(2, getattr(assign, "continuous_slots", 2 if assign.subject_type == "P" else 1))
                raw_fac = (assign.faculty_name or "").strip()
                fac_name = (
                    ("" if is_pseudo_or_section_faculty(raw_fac) else raw_fac)
                    if CPSATSolver.is_self_directed_subject(getattr(assign, "subject_type", ""), assign.subject_code)
                    else (
                        raw_fac if raw_fac and not is_pseudo_or_section_faculty(raw_fac)
                        else resolve_real_faculty(sec, assign.subject_code, assign.subject_type)
                    )
                )

                section_subjects.append({
                    "section_id": sec,
                    "subject_id": sub_id,
                    "subject_code": assign.subject_code,
                    "gpu_required": assign.subject_code.strip().upper() in gpu_required_subject_codes,
                    "subject_name": getattr(assign, "subject_name", None) or getattr(assign, "name", None) or assign.subject_code,
                    "subject_type": "IDP" if is_idp else assign.subject_type,
                    "total_slots_needed": needed_slots,
                    "faculty_name": fac_name,
                    "faculty_id": resolve_faculty_id(fac_name),
                    "co_faculty": co_facs,
                    "continuous_slots": c_slots
                })
                if fac_name:
                    faculty_map.setdefault(fac_name, []).append(assign.subject_code)
                for co in co_facs:
                    if co not in faculty_map:
                        faculty_map[co] = []
                    if assign.subject_code not in faculty_map[co]:
                        faculty_map[co].append(assign.subject_code)

    # Rule G2: Ensure IDP is strictly scheduled as 2 continuous periods only
    # in operational mode. Provisional coverage preserves exact live source
    # component periods without policy-driven rounding or additions.
    if not provisional_class_coverage_mode:
        for ss_item in section_subjects:
            sc_u = str(ss_item.get("subject_code", "")).strip().upper()
            st_u = str(ss_item.get("subject_type", "")).strip().upper()
            if CPSATSolver.is_idp_subject(sc_u, st_u, str(ss_item.get("subject_name", ""))):
                ss_item["continuous_slots"] = 2
                cur_slots = int(ss_item.get("total_slots_needed") or 2)
                if cur_slots < 2:
                    cur_slots = 2
                elif cur_slots % 2 != 0:
                    cur_slots = (cur_slots // 2 + 1) * 2
                ss_item["total_slots_needed"] = cur_slots
                ss_item["slots_needed"] = cur_slots

    # HC-12: Universal Section Quota Normalization (Yr 2: 36-43 slots/wk, Yr 3: 45 slots/wk, Yr 4: 43 slots/wk)
    for sec_name in req.sections:
        sec_str = sec_name.strip().upper()
        sec_items = [
            it for it in section_subjects
            if str(it.get("section_id", "")).strip().upper() == sec_str
            or str(it.get("section_name", "")).strip().upper() == sec_str
        ]
        sec_total = sum(int(it.get("total_slots_needed") or 0) for it in sec_items)
        quota_record = approved_policy_snapshot.get("WEEKLY_QUOTAS") if approved_policy_snapshot else None
        approved_quota = None
        section_row = section_db_map.get(sec_name)
        if quota_record is not None:
            quota_values = quota_record.get("parameters", {}).get("periods_by_section", {})
            approved_quota = quota_values.get(str(section_row.id)) if section_row is not None else None
        is_fourth = bool(
            (section_row is not None and getattr(section_row, "year_level", None) == 4)
            or any(sec_str.startswith(p) for p in ("IV ", "IV-", "IV_"))
            or " IV" in sec_str
        )

        if is_fourth and not provisional_class_coverage_mode:
            is_cs_ds = any(k in sec_str for k in ("IV DS", "IV CS")) and "CSBS" not in sec_str
            target_quota = approved_quota if approved_quota is not None else sec_total
            # In 4th Year, SL_EL is 12 individual slots at P1-P2 MON-SAT (HC-10)
            sl_item = next(
                (it for it in sec_items if is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", "")))),
                None
            )
            if sl_item:
                sl_item["total_slots_needed"] = 12
                sl_item["slots_needed"] = 12
                sl_item["continuous_slots"] = 1
                sl_item["is_self_directed"] = True
            else:
                mentor_name = f"MENTOR ({sec_name})"
                new_sl = {
                    "id": f"{sec_name}_SL_PAD",
                    "section_id": sec_name,
                    "section_name": sec_name,
                    "subject_id": f"{sec_name}_SL_EL",
                    "subject_code": "SL_EL",
                    "gpu_required": False,
                    "subject_name": "Self Learning / Experiential Learning",
                    "subject_type": "SL_EL",
                    "faculty_name": mentor_name,
                    "co_faculty": [],
                    "total_slots_needed": 12,
                    "continuous_slots": 1,
                    "is_self_directed": True
                }
                section_subjects.append(new_sl)
                sec_items.append(new_sl)
                if mentor_name not in faculty_map:
                    faculty_map[mentor_name] = ["SL_EL"]

            # Check core non-SL, non-Minors subjects: up to 25-27 slots
            core_items = [
                it for it in sec_items
                if not is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", "")))
                and not CPSATSolver.is_minors_subject(it.get("subject_code", ""), it.get("subject_type", ""), it.get("subject_name", ""))
            ]
        else:
            is_masters = any(k in sec_str for k in ("MSC", "MTECH", "M.SC", "M.TECH"))
            if is_masters:
                target_quota = sec_total  # Respect postgraduate curriculum hours without artificial padding
            elif approved_quota is not None:
                target_quota = approved_quota
            else:
                # Never synthesize curriculum demand from a section-name
                # heuristic. Without a verified P02 quota, preserve only the
                # canonical SectionSubject demand; the independent matrix will
                # remain NOT_EVALUATED and reject the candidate.
                target_quota = sec_total

            if not provisional_class_coverage_mode and (not req.assignments or sec_total >= 25) and sec_total < target_quota:
                diff = target_quota - sec_total
                sl_item = next(
                    (it for it in sec_items if is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", "")))),
                    None
                )
                if sl_item:
                    updated_sl = int(sl_item.get("total_slots_needed") or 0) + diff
                    sl_item["total_slots_needed"] = updated_sl
                    sl_item["slots_needed"] = updated_sl
                else:
                    mentor_name = f"MENTOR ({sec_name})"
                    new_sl = {
                        "id": f"{sec_name}_SL_PAD",
                        "section_id": sec_name,
                        "section_name": sec_name,
                        "subject_id": f"{sec_name}_SL_PAD",
                        "subject_code": "SL",
                        "gpu_required": False,
                        "subject_name": "Self Learning",
                        "subject_type": "SL",
                        "faculty_name": mentor_name,
                        "co_faculty": [],
                        "total_slots_needed": diff,
                        "continuous_slots": 1,
                        "is_self_directed": True
                    }
                    section_subjects.append(new_sl)
                    sec_items.append(new_sl)
                    if mentor_name not in faculty_map:
                        faculty_map[mentor_name] = ["SL"]

        # Validate that the normalized working demand exactly matches canonical demand and approved quota
        normalized_working_demand = sum(int(it.get("total_slots_needed") or 0) for it in sec_items)
        if quota_record is not None:
            _validate_weekly_quota_matches_source_demand(
                section_name=sec_name,
                source_demand=canonical_source_demand_by_section.get(sec_name),
                approved_quota=approved_quota,
                working_demand=normalized_working_demand,
            )

    if not section_subjects:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No course assignments found in database or request for the selected sections."
        )

    staffing_findings: List[Dict[str, Any]] = []
    if provisional_class_coverage_mode:
        # The solve objective is class-period coverage. Preserve staffing
        # evidence in diagnostics, but do not let faculty caps, component
        # mappings, or availability remove a required class from the grid.
        for subject_row in section_subjects:
            source_faculty = subject_row.get("faculty_name") or subject_row.get("faculty")
            subject_code = str(subject_row.get("subject_code") or "")
            subject_type = str(subject_row.get("subject_type") or "")
            section_name = str(subject_row.get("section_id") or subject_row.get("section_name") or "")
            if CPSATSolver.is_self_directed_subject(subject_type, subject_code):
                staffing_status = "NOT_APPLICABLE"
                reason = "SELF_DIRECTED_OR_VIRTUAL_ACTIVITY"
            elif source_faculty and str(source_faculty).strip():
                staffing_status = (
                    "KNOWN_SOURCE_FACULTY_PERSISTED"
                    if provisional_persist_known_faculty
                    else "KNOWN_LEAD_FACULTY_CONSTRAINED"
                    if provisional_use_known_faculty
                    else "NOT_EVALUATED"
                )
                reason = (
                    "SOURCE_COMPONENT_LEAD_AND_MAPPED_PRACTICAL_SUPPORT_PERSISTED; WORKLOAD_AND_AVAILABILITY_UNVERIFIED"
                    if provisional_persist_known_faculty
                    else "EXACT_COMPONENT_LEAD_USED_AS_HARD_NONOVERLAP_RESOURCE"
                    if provisional_use_known_faculty
                    else "FACULTY_CONSTRAINTS_EXCLUDED_FROM_CLASS_COVERAGE_SOLVE"
                )
            else:
                staffing_status = "MISSING_EXACT_COMPONENT_MAPPING"
                reason = "NO_EXACT_SECTION_COMPONENT_FACULTY_MAPPING"
                # Similar-course rows are not component approvals, and this
                # diagnostic must not expose names from other tenant scopes.
            if staffing_status != "NOT_APPLICABLE":
                staffing_findings.append({
                    "section": section_name,
                    "subject_code": subject_code,
                    "component": subject_type,
                    "status": staffing_status,
                    "reason": reason,
                    "candidate_instructor_lookup": "NOT_PERFORMED_IN_CLASS_ONLY_MODE",
                })
            # Avoid modeling faculty resource limits as class demand limits.
            subject_row["staffing_source_faculty_name"] = source_faculty
            if not provisional_use_known_faculty:
                subject_row["faculty_name"] = ""
                subject_row["faculty_id"] = None
            if not provisional_persist_known_faculty:
                subject_row["co_faculty"] = []
        # Never infer an instructor from another section or same-subject map.
        # Known-faculty mode uses only exact leads retained on each row above.
        faculty_map.clear()

    # 3. Dynamic Room Pool from PostgreSQL
    custom_rooms = getattr(req, "rooms", None)
    if provisional_class_coverage_mode:
        # The class-only solve uses isolated synthetic domains later; avoid
        # querying or scoring physical room inventory for this request.
        rooms_list = []
    elif custom_rooms:
        rooms_list = custom_rooms
    else:
        rooms_list = []
        async with async_session_factory() as db_session:
            await _safe_set_tenant_session(db_session, active_inst_id)
            r_q = await db_session.execute(
                _available_tenant_rooms_statement(active_inst_id)
            )
            db_rooms = r_q.scalars().all()
            if db_rooms:
                seen_codes: set[str] = set()
                rooms_list = []
                for r in db_rooms:
                    raw_c = str(r.code).strip()
                    if raw_c in ("--", "/AL/IL", "VIRTUAL_LIBRARY"):
                        continue
                    norm_c = raw_c.upper()
                    if not norm_c or norm_c in seen_codes:
                        continue
                    seen_codes.add(norm_c)
                    canon_c = ConstraintRules.canonical_room_code(raw_c) or norm_c
                    rooms_list.append({
                        "id": canon_c,
                        "code": canon_c,
                        "capacity": r.capacity if r.capacity is not None else 66,
                        "room_type": r.room_type or "classroom",
                        "block": getattr(r, "block", "Aryabhatta Bhavan / U-Block"),
                        "gpu_capable": bool(getattr(r, "gpu_capable", False))
                    })

        if not rooms_list:
            dialect_check = getattr(getattr(database_module.engine, "dialect", None), "name", "")
            if dialect_check == "sqlite":
                from app.services.room_service import RoomService
                seed_r = RoomService._get_seed_rooms()
                rooms_list = [
                    {
                        "id": str(r["code"]),
                        "code": str(r["code"]),
                        "capacity": r.get("capacity", 66),
                        "room_type": r.get("room_type", "classroom"),
                        "block": r.get("block", "U-Block"),
                        "gpu_capable": bool(r.get("gpu_capable", False)),
                    }
                    for r in seed_r
                ]
            else:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="No available rooms found for this institution.",
                )

    # 4. Build the solver domain from this institution's persisted calendar.
    # The previous fixed MON..SAT × P1..P8 list silently substituted ACSE's
    # grid for any other tenant. Keep the legacy grid only for SQLite's
    # development fixtures; PostgreSQL generation must have a complete,
    # tenant-owned Institution + TimeSlot calendar.
    time_slots = []
    blocked_calendar_intervals = []
    calendar_source_status = "unavailable"
    use_dynamic_calendar_mode = False
    dynamic_operating_days = None
    dynamic_max_period = 8
    version_calendar_rows_for_validation: List[Dict[str, Any]] = []
    version_calendar_slot_ids: Dict[Tuple[str, str, int], int] = {}
    version_section_shift_codes: Dict[str, str] = {}
    async with async_session_factory() as calendar_session:
        await _safe_set_tenant_session(calendar_session, active_inst_id)
        calendar_result = await calendar_session.execute(
            select(Institution).where(Institution.id == active_inst_id, Institution.is_active.is_(True))
        )
        institution_calendar = calendar_result.scalar_one_or_none()
        slot_result = await calendar_session.execute(
            select(TimeSlot)
            .where(TimeSlot.institution_id == active_inst_id)
            .order_by(TimeSlot.day, TimeSlot.period, TimeSlot.id)
        )
        persisted_slots = slot_result.scalars().all()
        from app.models.institution_config import InstitutionPeriodConfig
        from app.models.campus import SectionProfile
        selected_academic_year_ids = {
            int(section.academic_year_id)
            for section in section_db_map.values()
            if getattr(section, "academic_year_id", None) is not None
        }
        if len(selected_academic_year_ids) != 1:
            raise HTTPException(status_code=422, detail="Selected sections must belong to one academic period to load its timetable calendar.")
        selected_calendar_year_id = next(iter(selected_academic_year_ids))
        selected_profile_rows = (await calendar_session.execute(
            select(SectionProfile.section_id, SectionProfile.shift_code).where(
                SectionProfile.institution_id == active_inst_id,
                SectionProfile.section_id.in_(sec_ids),
            )
        )).all() if sec_ids else []
        section_shift_codes = {int(row.section_id): str(row.shift_code or "REGULAR").strip().upper() for row in selected_profile_rows}
        selected_shift_codes = {section_shift_codes.get(int(section.id), "REGULAR") for section in section_db_map.values()}
        selected_shift_codes = selected_shift_codes or {"REGULAR"}
        selected_calendar_shift = next(iter(selected_shift_codes)) if len(selected_shift_codes) == 1 else None
        section_shift_codes_by_name = {
            str(section.name): section_shift_codes.get(int(section.id), "REGULAR")
            for section in section_db_map.values()
        }
        for section_item in sections_list:
            section_item["shift_code"] = section_shift_codes_by_name.get(str(section_item.get("name")), "REGULAR")
        # Keep each calendar scoped to its year and shift. The per-shift map is
        # also the basis for version snapshots and TimeSlot persistence below;
        # flattening by (day, period) would alias shifts with different clocks.
        persisted_slots_by_shift = {}
        for shift in sorted(selected_shift_codes):
            exact_persisted_slots = [
                slot for slot in persisted_slots
                if slot.academic_year_id == selected_calendar_year_id
                and str(slot.shift_code or "").strip().upper() == shift
            ]
            persisted_slots_by_shift[shift] = exact_persisted_slots or (
                [slot for slot in persisted_slots
                 if slot.academic_year_id is None
                 and str(slot.shift_code or "REGULAR").strip().upper() == "REGULAR"]
                if shift == "REGULAR" else []
            )
        persisted_slots = [slot for rows in persisted_slots_by_shift.values() for slot in rows]
        pc_rows = (
            await calendar_session.execute(
                select(InstitutionPeriodConfig)
                .where(
                    InstitutionPeriodConfig.institution_id == active_inst_id,
                    InstitutionPeriodConfig.shift_id.in_(sorted(selected_shift_codes)),
                    (InstitutionPeriodConfig.academic_year_id == selected_calendar_year_id)
                    | InstitutionPeriodConfig.academic_year_id.is_(None),
                )
                .order_by(InstitutionPeriodConfig.day, InstitutionPeriodConfig.period, InstitutionPeriodConfig.id)
            )
        ).scalars().all()
        configured_year_shifts = {
            str(row.shift_id or "REGULAR").strip().upper() for row in pc_rows
            if row.academic_year_id == selected_calendar_year_id
        }
        pc_rows = [
            row for row in pc_rows
            if row.academic_year_id == selected_calendar_year_id
            or str(row.shift_id or "REGULAR").strip().upper() not in configured_year_shifts
        ]
        calendar_inputs_by_shift = {}
        dialect_name = getattr(getattr(calendar_session.get_bind(), "dialect", None), "name", "")
        if institution_calendar is not None:
            calendar_source_status = "persisted_tenant_institution_and_time_slot_rows"
            from app.services.solver_calendar_inputs import (
                ALL_WEEKDAYS,
                InvalidSolverCalendar,
                SOLVER_DAY_ORDER,
                build_dynamic_multi_shift_timegrid_inputs,
                build_solver_calendar_inputs,
                normalize_working_days,
            )
            try:
                raw_working_days = getattr(institution_calendar, "working_days", None)
                inst_daily_periods = getattr(institution_calendar, "daily_periods", None)
                if isinstance(raw_working_days, str):
                    try:
                        raw_working_days = json.loads(raw_working_days)
                    except (TypeError, ValueError):
                        raw_working_days = None
                calendar_rows_by_shift = {
                    shift: (
                        [row for row in pc_rows
                         if str(row.shift_id or "REGULAR").strip().upper() == shift]
                        or list(persisted_slots_by_shift.get(shift, []))
                    )
                    for shift in selected_shift_codes
                }
                dynamic_calendar_rows = [
                    row for shift in sorted(calendar_rows_by_shift)
                    for row in calendar_rows_by_shift[shift]
                ]
                fallback_days = (
                    [str(day).strip().upper()[:3] for day in raw_working_days]
                    if isinstance(raw_working_days, list) and raw_working_days
                    else list(SOLVER_DAY_ORDER)
                )
                working_days_by_shift = _working_days_by_shift_from_calendar_rows(
                    dynamic_calendar_rows, selected_shift_codes, fallback_days
                )
                dynamic_operating_days = list(dict.fromkeys(
                    day for shift in sorted(working_days_by_shift)
                    for day in working_days_by_shift[shift]
                ))
                days_valid = all(
                    day in ALL_WEEKDAYS
                    for days in working_days_by_shift.values()
                    for day in days
                )
                needs_dynamic = days_valid and (
                    bool(pc_rows)
                    or len(selected_shift_codes) > 1
                    or any("SUN" in days for days in working_days_by_shift.values())
                    or any(len(days) != 6 for days in working_days_by_shift.values())
                    or (inst_daily_periods is not None and int(inst_daily_periods) != 8)
                )
                if needs_dynamic:
                    use_dynamic_calendar_mode = True
                    calendar_inputs = build_dynamic_multi_shift_timegrid_inputs(
                        institution_calendar,
                        dynamic_calendar_rows,
                        shift_codes=sorted(selected_shift_codes),
                        working_days_by_shift=working_days_by_shift,
                    )
                    from app.services.solver_calendar_inputs import SolverCalendarInputs
                    calendar_inputs_by_shift = {
                        shift: SolverCalendarInputs(
                            teaching_slots=[
                                row for row in calendar_inputs.teaching_slots
                                if str(row.get("shift_id") or "REGULAR").strip().upper() == shift
                            ],
                            blocked_intervals=[
                                row for row in calendar_inputs.blocked_intervals
                                if str(row.get("shift_id") or "REGULAR").strip().upper() == shift
                            ],
                        )
                        for shift in selected_shift_codes
                    }
                    if any(not value.teaching_slots for value in calendar_inputs_by_shift.values()):
                        missing_shifts = sorted(
                            shift for shift, value in calendar_inputs_by_shift.items()
                            if not value.teaching_slots
                        )
                        raise InvalidSolverCalendar(f"Selected shifts have no teaching slots: {missing_shifts}")
                    dynamic_max_period = max(
                        [int(s.get("period") or 0) for s in calendar_inputs.teaching_slots]
                        or [int(inst_daily_periods or 8)]
                    )
                else:
                    calendar_inputs = build_solver_calendar_inputs(institution_calendar, persisted_slots)
                    single_shift = next(iter(selected_shift_codes))
                    calendar_inputs_by_shift = {single_shift: calendar_inputs}
                # NULL-period break/lunch rows are preserved and validated in
                # the calendar contract, but cannot enter the legacy solver's
                # period-indexed domain (it would coerce NULL to P1).
                time_slots = calendar_inputs.teaching_slots
                blocked_calendar_intervals = calendar_inputs.blocked_intervals
                bell_record = approved_policy_snapshot.get("BELL_TIMES") if approved_policy_snapshot else None
                if bell_record is not None:
                    bell_policy = bell_record.get("parameters", {})
                    shift_policies = bell_policy.get("shift_calendars")
                    if shift_policies is not None:
                        missing_policy_shifts = sorted(set(selected_shift_codes) - set(shift_policies))
                        if missing_policy_shifts:
                            raise HTTPException(
                                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"Approved BELL_TIMES policy has no calendar for shifts: {missing_policy_shifts}",
                            )
                        for shift in sorted(selected_shift_codes):
                            shift_policy = shift_policies[shift]
                            shift_inputs = calendar_inputs_by_shift[shift]
                            shift_grid = {
                                (str(item["day"]).strip().upper()[:3], int(item["period"]))
                                for item in [*shift_inputs.teaching_slots, *shift_inputs.blocked_intervals]
                                if item.get("period") is not None
                            }
                            approved_grid = {
                                (str(item["day"]).strip().upper()[:3], int(item["period"]))
                                for item in shift_policy.get("periods", [])
                            }
                            approved_days = {
                                str(day).strip().upper()[:3]
                                for day in shift_policy.get("working_days", [])
                            }
                            actual_days = set(working_days_by_shift[shift])
                            actual_max_period = max((period for _day, period in shift_grid), default=0)
                            if (approved_grid != shift_grid or approved_days != actual_days
                                    or actual_max_period != int(shift_policy.get("daily_periods", -1))):
                                raise HTTPException(
                                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    detail=f"Persisted tenant calendar for shift {shift} does not match its approved BELL_TIMES policy.",
                                )
                    else:
                        if len(selected_shift_codes) > 1:
                            raise HTTPException(
                                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=(
                                    "Mixed-shift generation requires BELL_TIMES.shift_calendars; "
                                    "the legacy policy contains only one shared calendar."
                                ),
                            )
                        approved_grid = {
                            (str(item["day"]).strip().upper()[:3], int(item["period"]))
                            for item in bell_policy.get("periods", [])
                        }
                        persisted_grid = {
                            (str(item["day"]).strip().upper()[:3], int(item["period"]))
                            for item in time_slots
                        }
                        persisted_days = (
                            set(dynamic_operating_days)
                            if dynamic_operating_days is not None
                            else (set(normalize_working_days(raw_working_days)) if raw_working_days is not None else set())
                        )
                        approved_days = {str(day).strip().upper()[:3] for day in bell_policy.get("working_days", [])}
                        if (approved_grid != persisted_grid or approved_days != persisted_days
                                or (inst_daily_periods is not None and int(inst_daily_periods) != int(bell_policy.get("daily_periods", -1)))):
                            raise HTTPException(
                                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail="Persisted tenant calendar does not match its approved BELL_TIMES policy.",
                            )
            except InvalidSolverCalendar as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Institution calendar cannot be represented by the solver: {exc}",
                ) from exc
        elif dialect_name == "sqlite":
            calendar_source_status = "sqlite_development_fixture_fallback"
            blocked_calendar_intervals = []
            time_slots = [
                {"id": f"{day}_{period}", "day": day, "period": period, "is_blocked": False}
                for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
                for period in range(1, 9)
            ]
            from app.services.solver_calendar_inputs import SolverCalendarInputs
            calendar_inputs_by_shift = {
                "REGULAR": SolverCalendarInputs(teaching_slots=time_slots, blocked_intervals=[])
            }
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Authenticated institution calendar is missing; solver input was not constructed.",
            )
    try:
        from app.observability import record_calendar_and_rooms

        record_calendar_and_rooms(
            institution_id=active_inst_id,
            rooms_list=rooms_list,
            time_slots=time_slots,
            blocked_calendar_intervals=blocked_calendar_intervals,
            calendar_source_status=calendar_source_status,
            provisional_class_coverage_mode=provisional_class_coverage_mode,
        )
    except Exception:
        pass

    logger.info(
        "[Wizard Solve] Built tenant calendar domain: %d numbered teaching periods, %d blocked non-teaching intervals",
        len(time_slots), len(blocked_calendar_intervals),
    )

    # Carry only approved, typed P02 room/span restrictions into CP-SAT. These
    # values can prune domains or tighten the immutable lab cap; they cannot
    # relax the room-type or two-period hard safety rules.
    from app.services.academic_policy_solver_bridge import (
        annotate_solver_subjects,
        apply_sat_p8_policy_to_calendar,
        build_policy_execution_inputs_snapshot,
        policy_topic_execution_coverage,
    )
    # Subject rows are keyed by the user-facing section name throughout
    # wizard construction. Carry the authenticated, tenant-scoped Section ID
    # as a separate identity for policy bindings such as TAS; never resolve a
    # name against an unscoped/global section table in the bridge.
    for subject_row in section_subjects:
        raw_section = subject_row.get("section_id")
        if isinstance(raw_section, int):
            continue
        selected_section = section_db_map.get(str(raw_section))
        if selected_section is not None:
            subject_row["section_record_id"] = int(selected_section.id)
    section_ids_by_name = {name: int(row.id) for name, row in section_db_map.items()}
    annotate_solver_subjects(
        section_subjects,
        approved_policy_snapshot,
        section_ids_by_name=section_ids_by_name,
    )
    if policy_compile_error and not provisional_class_coverage_mode:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "APPROVED_POLICY_INPUT_INVALID",
                "message": "Solve was not started because an approved policy could not be mapped to solver inputs.",
                "reason": policy_compile_error,
            },
        )
    eligible_faculty_by_id: Dict[int, Dict[str, str]] = {}
    solver_faculty_names = set(faculty_map)
    for subject_row in section_subjects:
        explicit_fid = subject_row.get("faculty_id")
        if type(explicit_fid) is int and explicit_fid > 0 and explicit_fid in fac_id_to_name:
            canonical_name = fac_id_to_name[explicit_fid]
            cadre = fac_cadres.get(canonical_name) or fac_cadres.get(canonical_name.upper()) or ""
            eligible_faculty_by_id[explicit_fid] = {
                "faculty_id": explicit_fid,
                "faculty_name": canonical_name,
                "cadre": cadre.strip(),
                "relief_periods": fac_relief_by_id.get(explicit_fid),
            }
        for key in ("faculty_name", "faculty"):
            if subject_row.get(key):
                solver_faculty_names.add(str(subject_row[key]))
        co_fac_val = subject_row.get("co_faculty")
        if isinstance(co_fac_val, (list, tuple, set)):
            solver_faculty_names.update(
                str(name) for name in co_fac_val if str(name).strip()
            )
    for faculty_name in solver_faculty_names:
        faculty_id = resolve_faculty_id(faculty_name)
        if faculty_id is None or faculty_id in eligible_faculty_by_id:
            continue
        canonical_name = fac_id_to_name.get(faculty_id, faculty_name)
        cadre = fac_cadres.get(canonical_name) or fac_cadres.get(canonical_name.upper()) or ""
        eligible_faculty_by_id[faculty_id] = {
            "faculty_id": faculty_id,
            "faculty_name": canonical_name,
            "cadre": cadre.strip(),
            "relief_periods": fac_relief_by_id.get(faculty_id),
        }

    if provisional_class_coverage_mode:
        # Do not synthesize or infer policy decisions for this route. These
        # topics remain unresolved evidence and are excluded from the class
        # period numerator; the source L/T/P demand ledger is still exact.
        topic_coverage = {
            "status": "UNVERIFIED_PROVISIONAL_CLASS_COVERAGE",
            "topics": [
                {"topic": topic, "solver_status": "NOT_EVALUATED", "independent_status": "NOT_EVALUATED",
                 "reason": "Provisional class coverage does not apply unapproved policy semantics."}
                for topic in (
                    "COUNSELLING", "YEAR3_SL", "YEAR4_SL", "CREDITS", "LIBRARY", "SAT_P8",
                    "LAB_SPAN", "WEEKLY_QUOTAS", "MINORS", "GPU_ROOMS", "TAS", "RELIEF", "BELL_TIMES",
                )
            ],
            "blockers": [],
            "combined_groups": [],
            "faculty_weekly_caps_by_id": {},
            "credits_source_manifest": [],
            "relief_source_manifest": [],
        }
    else:
        topic_coverage = policy_topic_execution_coverage(
            approved_policy_snapshot,
            section_ids=set(sec_ids),
            section_names={str(getattr(row, "name", "")) for row in db_secs if getattr(row, "id", None) in sec_ids},
            section_ids_by_name=section_ids_by_name,
            section_years_by_id={int(getattr(row, "id")): int(getattr(row, "year_level")) for row in section_db_map.values()
                                 if getattr(row, "year_level", None) is not None},
            section_subjects=section_subjects,
            rooms=rooms_list,
            section_enrollments_by_id={
                int(getattr(row, "id")): int(getattr(row, "strength"))
                for row in section_db_map.values()
                if getattr(row, "strength", None) is not None
            },
            eligible_faculty_by_id=eligible_faculty_by_id,
            total_active_sections=total_active_tenant_sections,
            calendar_coordinates={
                (str(slot.get("day", "")).strip().upper()[:3], int(slot.get("period")))
                for slot in time_slots if slot.get("period") is not None
            },
        )
    if topic_coverage["blockers"]:
        logger.warning(
            "[Wizard Solve] Blocking CP-SAT because approved topic semantics are not executable: %s",
            topic_coverage["blockers"],
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "APPROVED_POLICY_EXECUTION_COVERAGE_INCOMPLETE",
                "message": "Solve was not started because one or more applicable approved policy topics are not connected to both CP-SAT and independent acceptance.",
                "blockers": topic_coverage["blockers"],
                "topic_execution": topic_coverage["topics"],
            },
        )
    caps_by_id = topic_coverage.get("faculty_weekly_caps_by_id")
    if isinstance(caps_by_id, dict):
        for faculty_id, weekly_cap in dict(caps_by_id).items():
            faculty_name = fac_id_to_name.get(int(faculty_id))
            if faculty_name:
                normalized_name = re.sub(r"[^A-Z0-9]", "", faculty_name.upper())
                fac_caps[faculty_name] = int(weekly_cap)
                fac_caps[faculty_name.upper()] = int(weekly_cap)
                fac_caps[normalized_name] = int(weekly_cap)
    room_pending_synthetic_codes: set[str] = set()
    if room_pending_mode:
        (
            sections_list,
            section_subjects,
            rooms_list,
            topic_coverage["combined_groups"],
            room_pending_synthetic_codes,
        ) = build_room_pending_solver_inputs(
            sections=sections_list,
            section_subjects=section_subjects,
            combined_groups=topic_coverage["combined_groups"],
        )
        # Synthetic venue IDs are solver-only values. They are discarded before
        # pre-commit validation, persistence, and response serialization.
        req.publish_if_complete = False
    apply_sat_p8_policy_to_calendar(time_slots, approved_policy_snapshot)

    total_needed_slots = sum(s.get("total_slots_needed", 0) for s in section_subjects)
    logger.info(
        "[Wizard Solve] Prepared inputs: %d section(s) %s, %d subject courses (%d total slots needed), %d rooms, %d time slots",
        len(sections_list),
        [s.get("name") or s.get("id") for s in sections_list],
        len(section_subjects),
        total_needed_slots,
        len(rooms_list),
        len(time_slots),
    )

    # Resolve the current rules before preflight and solver dispatch using an explicit tenant session.
    from app.services.constraint_context_service import ConstraintContextService
    async with async_session_factory() as ctx_db:
        await _safe_set_tenant_session(ctx_db, active_inst_id)
        await ConstraintContextService.refresh_if_needed(ctx_db, force=True)

    # 5. Run Pre-Flight Capacity & Workload Diagnostics
    from app.services.preflight_analyzer import PreflightAnalyzer
    preflight = PreflightAnalyzer.analyze_request(sections_list, section_subjects, rooms_list, time_slots)
    if preflight.get("warnings"):
        logger.warning("[Wizard Solve Preflight] %s", "; ".join(preflight["warnings"][:3]))

    # 6. Execute Parallel Solver Engine (Guided by Laya System 1 Neural Hints)
    warm_start_hints = []
    warm_start_hints_source = "none"
    try:
        from app.services.laya_cpsat_integrator import LayaCPSATIntegrator
        warm_start_hints = LayaCPSATIntegrator.generate_warm_start_hints(
            sections=sections_list,
            section_subjects=section_subjects,
            rooms=rooms_list,
            time_slots=time_slots,
        )
        warm_start_hints_source = getattr(LayaCPSATIntegrator, "last_hint_source", "none") if warm_start_hints else "none"
    except Exception:
        pass

    # 5.5 Incremental Section Clash-Tracking & Existing Slot Pruning
    blocked_room_slots = set()
    blocked_faculty_slots = set()
    locked_sections = set()
    target_version_obj = None
    incremental_baseline_context: Dict[str, Any] = {
        "status": "NOT_APPLICABLE",
        "target_version_id": None,
        "sha256": None,
    }

    try:
        from app.observability import record_quota_and_normalization

        record_quota_and_normalization(
            institution_id=active_inst_id,
            sections_list=sections_list,
            sec_db_subjects=sec_db_subjects,
            database_source_components=database_source_components,
            canonical_source_demand_by_section=canonical_source_demand_by_section,
            section_subjects=section_subjects,
            faculty_map=faculty_map,
            staffing_findings=staffing_findings,
        )
    except Exception:
        pass

    gen_mode = getattr(req, "generation_mode", "incremental")
    is_incremental = getattr(req, "is_incremental", True) if gen_mode != "fresh" else False
    if gen_mode == "fresh":
        req.target_version_id = None

    if is_incremental:
        async with async_session_factory() as db_session:
            await _safe_set_tenant_session(db_session, active_inst_id)
            if req.target_version_id:
                v_q = await db_session.execute(
                    select(TimetableVersion).where(
                        TimetableVersion.id == req.target_version_id,
                        TimetableVersion.institution_id == active_inst_id,
                    )
                )
                target_version_obj = v_q.scalars().first()
            else:
                v_q = await db_session.execute(
                    select(TimetableVersion)
                    .where(TimetableVersion.institution_id == active_inst_id)
                    .order_by(TimetableVersion.is_current.desc(), TimetableVersion.id.desc())
                    .limit(10)
                )
                recent_vers = v_q.scalars().all()
                for rv in recent_vers:
                    ec_res = await db_session.execute(
                        select(func.count(TimetableEntry.id)).where(
                            TimetableEntry.timetable_version_id == rv.id,
                            TimetableEntry.institution_id == active_inst_id,
                        )
                    )
                    if (ec_res.scalar() or 0) > 0:
                        target_version_obj = rv
                        break

            if target_version_obj:
                _assert_incremental_calendar_matches_version(
                    target_version_obj,
                    institution_id=int(active_inst_id),
                    academic_year_id=int(selected_calendar_year_id),
                    calendar_status=str(calendar_source_status),
                    calendar_inputs_by_shift=calendar_inputs_by_shift,
                )
                target_period_snapshot = target_version_obj.period_config_snapshot
                if (
                    isinstance(target_period_snapshot, dict)
                    and target_period_snapshot.get("schema_version") == 2
                ):
                    from app.services.version_calendar_slots import resolve_version_calendar_time_slots

                    target_shift_calendars = target_period_snapshot.get("shift_calendars", {})
                    for shift, calendar in sorted(target_shift_calendars.items()):
                        resolved_slots = await resolve_version_calendar_time_slots(
                            db_session,
                            institution_id=int(active_inst_id),
                            version_id=int(target_version_obj.id),
                            shift_code=str(shift),
                        )
                        version_calendar_rows_for_validation.extend({
                            "id": int(slot.id),
                            "shift_id": str(shift),
                            "day": str(slot.day),
                            "period": int(slot.period) if slot.period is not None else None,
                            "start_time": slot.start_time,
                            "end_time": slot.end_time,
                            "is_blocked": False,
                        } for slot in resolved_slots)
                        version_calendar_slot_ids.update({
                            (
                                str(shift).strip().upper(),
                                str(slot.day or "").strip().upper()[:3],
                                int(slot.period),
                            ): int(slot.id)
                            for slot in resolved_slots
                            if slot.period is not None
                        })
                        version_calendar_rows_for_validation.extend(
                            {key: value for key, value in row.items() if key != "id"}
                            for row in calendar.get("blocked_intervals", [])
                            if isinstance(row, dict)
                        )

            if target_version_obj:
                existing_entries_q = await db_session.execute(
                    select(TimetableEntry)
                    .options(
                        selectinload(TimetableEntry.section),
                        selectinload(TimetableEntry.room),
                        selectinload(TimetableEntry.time_slot),
                        selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty)
                    )
                    .where(
                        TimetableEntry.timetable_version_id == target_version_obj.id,
                        TimetableEntry.institution_id == active_inst_id,
                    )
                )
                existing_entries = existing_entries_q.scalars().all()
                version_section_shift_codes = {
                    str(ent.section.name): str(ent.time_slot.shift_code or "REGULAR").strip().upper()
                    for ent in existing_entries
                    if ent.section is not None and ent.time_slot is not None
                }

                # Bind the exact incremental baseline read by this solve,
                # including the target version contract and resolved room,
                # period, and faculty links. Raw rows stay in this transient
                # source payload; only its digest is retained in the manifest.
                baseline_entries = []
                for ent in existing_entries:
                    faculty_links = sorted((
                        {
                            "faculty_id": int(fa.faculty_id) if fa.faculty_id is not None else None,
                            "role_type": str(fa.role_type or "LEAD"),
                            "faculty_name": str(fa.faculty.name) if fa.faculty and fa.faculty.name else None,
                        }
                        for fa in (ent.faculty_assignments or [])
                    ), key=lambda item: (item["faculty_id"] or 0, item["role_type"], item["faculty_name"] or ""))
                    slot = ent.time_slot
                    room = ent.room
                    section = ent.section
                    baseline_entries.append({
                        "entry_id": int(ent.id),
                        "section_id": int(ent.section_id) if ent.section_id is not None else None,
                        "section_name": str(section.name) if section and section.name else None,
                        "subject_id": int(ent.subject_id) if ent.subject_id is not None else None,
                        "room_id": int(ent.room_id) if ent.room_id is not None else None,
                        "room_code": str(room.code) if room and room.code else ent.raw_room_text,
                        "time_slot_id": int(ent.time_slot_id) if ent.time_slot_id is not None else None,
                        "day": str(slot.day) if slot and slot.day else None,
                        "period": int(slot.period) if slot and slot.period is not None else None,
                        "entry_type": str(ent.entry_type or "L"),
                        "is_global_sync": bool(ent.is_global_sync),
                        "span_periods": int(ent.span_periods or 1),
                        "version_token": int(ent.version_token or 1),
                        "raw_subject_text": ent.raw_subject_text,
                        "raw_room_text": ent.raw_room_text,
                        "faculty_ids": sorted(int(value) for value in (ent.faculty_ids or []) if str(value).isdigit())
                            if isinstance(ent.faculty_ids, list) else [],
                        "faculty_links": faculty_links,
                    })
                baseline_entries.sort(key=lambda item: (item["entry_id"], item["section_id"] or 0))
                baseline_material = {
                    "target_version": {
                        "id": int(target_version_obj.id),
                        "institution_id": int(target_version_obj.institution_id),
                        "academic_year_id": int(target_version_obj.academic_year_id),
                        "version_label": str(target_version_obj.version_label),
                        "is_current": bool(target_version_obj.is_current),
                        "session_contract_snapshot": target_version_obj.session_contract_snapshot,
                    },
                    "entries": baseline_entries,
                }
                incremental_baseline_context = {
                    "status": "HASHED",
                    "target_version_id": int(target_version_obj.id),
                    "sha256": canonical_snapshot_sha256(baseline_material),
                }

                combined_directives: list[dict] = list(topic_coverage.get("combined_groups") or [])
                req_section_ids = {int(s.id) for s in db_secs}
                _VIRTUAL_ROOMS = {"--", "/AL/IL", "VIRTUAL_LIBRARY", "VIRTUAL", "VIRTUAL_ROOM", "ONLINE", "LIBRARY", "SL/EL", "NONE"}

                for ent in existing_entries:
                    sec_name = ent.section.name if ent.section else ""
                    if sec_name in req.sections:
                        continue

                    if sec_name:
                        locked_sections.add(sec_name)

                    if ent.time_slot:
                        day_str = str(ent.time_slot.day).strip().upper()
                        start_p = int(ent.time_slot.period or 0)
                        span_p = max(1, int(getattr(ent, "span_periods", 1) or 1))

                        # Check if this entry is a combined cohort session shared with any section in req.sections
                        is_partner_combined = False
                        ent_sub_code = (ent.raw_subject_text or "").split("(")[0].strip().upper()
                        for cd in combined_directives:
                            cd_sec_ids = set(cd.get("section_ids") or [])
                            cd_secs = [cd.get("primary_section", "")] + list(cd.get("secondary_sections", []))
                            cd_sub = str(cd.get("subject_code", "")).strip().upper()
                            in_directive = (ent.section_id in cd_sec_ids) or (sec_name in cd_secs)
                            target_in_directive = bool(cd_sec_ids & req_section_ids) or any(rs in cd_secs for rs in req.sections)
                            if in_directive and target_in_directive and (cd_sub == ent_sub_code or not cd_sub):
                                is_partner_combined = True
                                break

                        # Do not unblock partner rooms/faculty if we have no locked-slot constraint for them;
                        # only skip blocking when an exact policy combined_group matches the shared session.
                        if not is_partner_combined:
                            r_code = ent.room.code if ent.room else ent.raw_room_text
                            r_clean = str(r_code or "").strip().upper()
                            if r_clean and r_clean not in _VIRTUAL_ROOMS:
                                for p_offset in range(span_p):
                                    blocked_room_slots.add((r_clean, f"{day_str}_{start_p + p_offset}"))

                            fac_names_to_block: set[str] = set()
                            if ent.faculty_assignments:
                                for fa in ent.faculty_assignments:
                                    if fa.faculty and fa.faculty.name:
                                        fac_names_to_block.add(str(fa.faculty.name).strip().upper())
                            elif isinstance(getattr(ent, "faculty_ids", None), list):
                                for fid in ent.faculty_ids:
                                    try:
                                        fname = fac_id_to_name.get(int(fid))
                                        if fname:
                                            fac_names_to_block.add(fname.strip().upper())
                                    except (TypeError, ValueError):
                                        pass
                            for fname_u in fac_names_to_block:
                                for p_offset in range(span_p):
                                    blocked_faculty_slots.add((fname_u, f"{day_str}_{start_p + p_offset}"))

    if is_incremental and target_version_obj and target_version_obj.session_contract_snapshot is not None:
        from app.services.session_compatibility_bridge import require_legacy_clone_supported
        try:
            require_legacy_clone_supported(target_version_obj.session_contract_snapshot)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    if is_incremental:
        logger.info(
            "[Wizard Solve] Incremental clash barriers: target_version=%s, locked_sections=%s, blocked_rooms=%d, blocked_faculty=%d",
            target_version_obj.id if target_version_obj else "None",
            list(locked_sections),
            len(blocked_room_slots),
            len(blocked_faculty_slots),
        )

    req_timeout = getattr(req, "solver_timeout_seconds", None)
    if req_timeout and req_timeout > 0:
        calc_timeout = int(req_timeout)
    else:
        # Default: 10s per section + 60s baseline, capped at 420s (7 minutes)
        # to ensure generation completes well before the 900s (15 min) proxy timeout
        calc_timeout = max(90, min(420, len(req.sections) * 10 + 60))
    use_hierarchical = len(sections_list) > 1
    minors_policy = approved_policy_snapshot.get("MINORS") if approved_policy_snapshot else None
    minors_parameters = minors_policy.get("parameters", {}) if minors_policy else {}
    minors_honors_scope_mode = str(minors_parameters.get("scope_mode") or "section_enrollment")
    solver_cfg = SolverConfig(
        algorithm="CP-SAT",
        timeout_seconds=calc_timeout,
        use_hierarchical=use_hierarchical,
        class_coverage_only=room_pending_mode,
        inject_institutional_slots=False if provisional_class_coverage_mode else None,
        minors_honors_scope_mode=minors_honors_scope_mode,
        provisional_class_coverage=provisional_class_coverage_mode,
        allow_dynamic_calendar=use_dynamic_calendar_mode,
        external_input_context_sha256=incremental_baseline_context.get("sha256"),
    )
    # FIX (stop-start): Propagate total section count so per-stage configs can tune
    # num_search_workers (caps 16 → 4 for large runs) and disable log_search_progress
    solver_cfg.total_sections = len(sections_list)
    objective_priority = getattr(req, "objective_priority", None) or ""
    try:
        from app.services.laya_cpsat_integrator import LayaCPSATIntegrator as _LayaIntegrator
        from app.services.laya_service import laya_engine as _laya_engine
        computed_weights = _LayaIntegrator.compute_objective_weights(
            objective_priority,
            laya_router=getattr(_laya_engine, "_router", None),
        )
        if isinstance(computed_weights, dict):
            solver_cfg.objective_weights = {str(wk): int(wv) for wk, wv in computed_weights.items()}
    except Exception as exc:
        logger.debug("[Wizard Solve] Objective weight tuning skipped (%s)", exc)
    solver = CPSATSolver(solver_cfg)

    # Automated AICTE compliant daily teaching cap with dynamic slack resilience
    max_cap = getattr(req, "max_classes_per_teacher_per_day", None) or getattr(req, "max_daily_teaching_hours", None) or ConstraintRules.get_faculty_daily_cap()

    logger.info(
        "[Wizard Solve] Dispatching to CP-SAT solver: %d sections, %d courses, timeout=%ds, hierarchical=%s, max_daily_cap=%s",
        len(sections_list),
        len(section_subjects),
        calc_timeout,
        use_hierarchical,
        max_cap,
    )

    # Report solver execution only after every source, policy, demand, calendar,
    # and resource preflight has passed and immediately before entering CP-SAT.
    # CP-SAT normalizes its mutable input dictionaries in place. Preserve the
    # provisional source demand before solve so the API acceptance denominator
    # cannot silently inherit a solver-side adjustment.
    # Preserve explicit demand boundary snapshots before CP-SAT mutates the
    # dictionaries in place. These are observational evidence only; they do
    # not feed solver or acceptance calculations.
    wizard_solver_input_snapshot = deepcopy(section_subjects)
    provisional_source_demand = wizard_solver_input_snapshot if provisional_class_coverage_mode else None
    async with async_session_factory() as revision_session:
        await _safe_set_tenant_session(revision_session, active_inst_id)
        input_revision_after = await get_institution_source_revision(revision_session, int(active_inst_id))
    if input_revision_after != input_revision_before:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "SOLVER_SOURCE_CHANGED_DURING_INPUT_LOAD",
                "message": "Solver input data changed while the timetable request was loading. Retry generation to use one consistent configuration.",
                "revision_before": input_revision_before,
                "revision_after": input_revision_after,
            },
        )
    policy_sha256 = getattr(approved_policy_snapshot, "policy_sha256", None)
    try:
        # Capture exactly the wizard-owned input material before CP-SAT can
        # normalize its dictionaries in place. Internal profile/rule inputs
        # loaded by the solver are separately covered by its own certificate.
        solver_source_snapshot = deepcopy({
            "institution_id": active_inst_id,
            "institution_input_revision": input_revision_before,
            "incremental_baseline_status": incremental_baseline_context["status"],
            "incremental_target_version_id": incremental_baseline_context["target_version_id"],
            "incremental_baseline_sha256": incremental_baseline_context["sha256"],
            "section_record_ids": sorted(int(row.id) for row in section_db_map.values()),
            "academic_year_ids": sorted({int(row.academic_year_id) for row in section_db_map.values()
                                          if row.academic_year_id is not None}),
            "section_inputs": sections_list,
            "course_inputs": wizard_solver_input_snapshot,
            "room_inputs": rooms_list,
            "calendar_inputs_sha256": canonical_snapshot_sha256({
                "teaching_slots": time_slots,
                "blocked_intervals": blocked_calendar_intervals,
            }),
            "faculty_subject_map": faculty_map,
            "faculty_weekly_caps": fac_caps,
            "faculty_daily_caps": fac_daily_caps,
            "faculty_availability": fac_availability_by_name,
            "faculty_subject_preferences": fac_subject_preferences,
            "faculty_cadres": fac_cadres,
            "blocked_room_slots": blocked_room_slots,
            "blocked_faculty_slots": blocked_faculty_slots,
            "blocked_calendar_intervals": blocked_calendar_intervals,
            "combined_groups": topic_coverage["combined_groups"],
            "max_classes_per_teacher_per_day": max_cap,
            "warm_start_hints": warm_start_hints,
            "locked_sections": sorted(locked_sections),
            "approved_policy_sha256": policy_sha256,
            "solver_config": solver_cfg.model_dump(),
        })
    except Exception:
        solver_source_snapshot = {}
        calendar_source_status = f"{calendar_source_status}; solver_input_provenance_incomplete"
    await _p06_event("solver_started", "running", {"phase": "solving", "metrics_status": "NOT_MEASURED"})
    # Use solve-relative elapsed time; input loading and policy preflight are
    # not part of the CP-SAT convergence timeline.
    solver_progress_collector = _BoundedSolverProgressCollector(started_at=time.monotonic())
    if use_hierarchical:
        result = await asyncio.to_thread(
            CPSATSolver.solve_hierarchically,
            sections=sections_list,
            section_subjects=section_subjects,
            rooms=rooms_list,
            time_slots=time_slots,
            faculty_subject_map=faculty_map,
            faculty_cadres=fac_cadres,
            faculty_weekly_caps=fac_caps,
            faculty_daily_caps=fac_daily_caps,
            faculty_availability=fac_availability_by_name,
            faculty_subject_preferences=fac_subject_preferences,
            combined_groups=topic_coverage["combined_groups"],
            max_classes_per_teacher_per_day=max_cap,
            warm_start_hints=warm_start_hints,
            blocked_room_slots=blocked_room_slots,
            blocked_faculty_slots=blocked_faculty_slots,
            blocked_calendar_intervals=blocked_calendar_intervals,
            minors_honors_policy=minors_policy,
            config=solver_cfg,
            progress_callback=capture_solver_progress,
        )
    else:
        result = await asyncio.to_thread(
            solver.solve,
            sections=sections_list,
            section_subjects=section_subjects,
            rooms=rooms_list,
            time_slots=time_slots,
            faculty_subject_map=faculty_map,
            faculty_cadres=fac_cadres,
            faculty_weekly_caps=fac_caps,
            faculty_daily_caps=fac_daily_caps,
            faculty_availability=fac_availability_by_name,
            faculty_subject_preferences=fac_subject_preferences,
            combined_groups=topic_coverage["combined_groups"],
            max_classes_per_teacher_per_day=max_cap,
            warm_start_hints=warm_start_hints,
            blocked_room_slots=blocked_room_slots,
            blocked_faculty_slots=blocked_faculty_slots,
            blocked_calendar_intervals=blocked_calendar_intervals,
            minors_honors_policy=minors_policy,
            progress_callback=capture_solver_progress,
        )

    try:
        await persist_solver_progress_samples()
    except Exception as telemetry_exc:
        # Solver telemetry is observational; it must never invalidate an
        # otherwise valid candidate or publication path.
        logger.warning("Could not persist bounded solver progress samples (%s)", type(telemetry_exc).__name__)

    # The full wizard source snapshot was deep-copied before CP-SAT execution,
    # so diagnostics and persisted versions bind original values, not solver mutations.
    _bind_solver_diagnostic_provenance(
        result,
        request=req,
        institution_id=active_inst_id,
        tenant_context_id=current_institution_id(),
        approved_policy_snapshot=approved_policy_snapshot,
        policy_compile_error=policy_compile_error,
        calendar_status=calendar_source_status,
        time_slots=time_slots,
        blocked_calendar_intervals=blocked_calendar_intervals,
        solver_source_snapshot=solver_source_snapshot,
        job_id=durable_job_id,
    )

    raw_status = result.get("status")
    raw_solver_status = str(getattr(raw_status, "name", raw_status)) if raw_status is not None else None
    if raw_status is not None and hasattr(raw_status, "name"):
        result["status"] = raw_status.name
    if room_pending_mode:
        result["acceptance_profile"] = ROOM_PENDING_PROFILE
        result["room_assignment_status"] = "PENDING"
        result["entries"] = without_synthetic_rooms(
            result.get("entries") or [],
            room_assignment_status="OUT_OF_SCOPE" if provisional_class_coverage_mode else "PENDING",
        )
    await _p06_event("candidate_available", "candidate", {
        "phase": "candidate", "solver_status": raw_solver_status,
        "candidate_entries_count": len(result.get("entries", [])),
        "runtime_seconds": result.get("runtime_seconds"), "metrics_status": "MEASURED",
    })
    await _p06_event("validation_started", "validating", {
        "phase": "independent_validation", "metrics_status": "NOT_MEASURED",
    })
    # Reconcile at the API boundary for both flat and hierarchical routes.
    # This is the publication acceptance source, independent of solver status.
    canonical_demand = None
    try:
        from backend.solver.demand_ledger import CurriculumDemandLedger
        from backend.solver.acceptance_metrics import apply_canonical_demand_metrics
        canonical_ledger = CurriculumDemandLedger.build_from_section_subjects(
            sections=sections_list,
            section_subjects=wizard_solver_input_snapshot,
            institution_id=active_inst_id,
            # Provisional class coverage is measured against source L/T/P
            # periods only. Do not add non-curriculum institutional rows to
            # its denominator.
            inject_institutional_slots=(
                (len(sections_list) >= 30) and not provisional_class_coverage_mode
            ),
            apply_academic_normalizations=not provisional_class_coverage_mode,
        )
        canonical_demand = canonical_ledger.reconcile_solution(result.get("entries", []))
        apply_canonical_demand_metrics(result, canonical_demand)
        from backend.solver.demand_stage_trace import build_demand_stage_trace
        result["demand_stage_trace"] = build_demand_stage_trace(
            source_components=database_source_components,
            wizard_components=wizard_solver_input_snapshot,
            solver_demand_report=result.get("demand_report"),
            acceptance_demand_report=canonical_demand.to_dict(),
            profile=(
                "PROVISIONAL_CLASS_COVERAGE_ONLY" if provisional_class_coverage_mode
                else "OPERATIONAL_GENERATION"
            ),
        )
        result["unscheduled_demand"] = canonical_demand.total_unscheduled_periods
        result["completion_rate"] = canonical_demand.overall_completion_rate
        result["is_complete"] = canonical_demand.is_complete
        result["candidate_assignment_periods"] = canonical_demand.total_candidate_assignment_periods
        result["valid_demand_covered_periods"] = canonical_demand.total_valid_covered_periods
        result["excess_assignment_periods"] = canonical_demand.total_excess_periods
        result["unmapped_assignment_periods"] = canonical_demand.total_unmapped_periods
        result["duplicate_assignment_periods"] = canonical_demand.total_duplicate_periods
        result["exempt_assignment_periods"] = canonical_demand.total_exempt_periods
        if not canonical_demand.is_complete and result.get("status") in ("OPTIMAL", "FEASIBLE"):
            result["status"] = "PARTIAL"
    except Exception:
        logger.exception("[Wizard Solve] Canonical demand gate failed; rejecting candidate")
        result["is_complete"] = False
        result["demand_gate_error"] = "Canonical demand reconciliation failed"
        result["hard_violations"] = int(result.get("hard_violations", 0)) + 1
        if result.get("status") in ("OPTIMAL", "FEASIBLE"):
            result["status"] = "PARTIAL"

    elapsed = round(max(0.0, time.perf_counter() - start_time), 2)
    try:
        from app.observability import record_preflight_and_solver_prep, record_solver_and_demand_outcome

        record_preflight_and_solver_prep(
            topic_coverage=topic_coverage,
            preflight=preflight,
            warm_start_hints=warm_start_hints,
            warm_start_hints_source=warm_start_hints_source,
            wizard_solver_input_snapshot=wizard_solver_input_snapshot,
            objective_weights=result.get("objective_weights"),
            cfg_dict={
                "algorithm": getattr(req, "algorithm", "CP-SAT"),
                "timeout_seconds": calc_timeout,
                "is_incremental": is_incremental,
                "provisional_class_coverage_mode": provisional_class_coverage_mode,
                "room_pending_mode": room_pending_mode,
            },
            sections_list=sections_list,
            rooms_list=rooms_list,
            time_slots=time_slots,
        )
        record_solver_and_demand_outcome(
            result=result,
            canonical_demand=locals().get("canonical_demand"),
            elapsed_seconds=elapsed,
        )
    except Exception:
        pass
    is_ok = result["status"] in ("OPTIMAL", "FEASIBLE")
    entries_list = result.get("entries", [])
    has_entries = len(entries_list) > 0
    can_persist = has_entries and (is_ok or result.get("status") == "PARTIAL")
    logger.info(
        "[Wizard Solve] Solver execution finished in %.2fs: status=%s, entries=%d, hard_violations=%d, demand_unscheduled=%d, demand_integrity=%d, solver_reported_issues=%d, failed_stages=%d, soft_violations=%d (can_persist=%s)",
        elapsed,
        result.get("status"),
        len(entries_list),
        result.get("hard_violations", 0),
        result.get("demand_unscheduled_periods", result.get("unscheduled_demand", 0)),
        result.get("demand_integrity_violations", 0),
        result.get("solver_reported_issue_count", result.get("hard_violations", 0)),
        result.get("failed_solver_stages", result.get("failed_stages", 0)),
        result.get("soft_violations", 0),
        can_persist,
    )

    db_version_id = None
    all_agent_votes: List["AgentVote"] = []
    exec_synthesis = None
    unanimous = False
    passed_agents = 0
    is_validated = False
    is_current_val = False
    persistence_status = "NOT_ATTEMPTED"
    persistence_error = None
    response_warnings: List[str] = []
    persisted_entry_count = 0
    candidate_matrix: Dict[str, Any] = {}
    all_candidate_slots: List[Dict[str, Any]] = []

    if can_persist:
        try:
            from datetime import date
            from backend.solver.conflict_checker import ConflictChecker
            from backend.solver.combined_cohorts import is_authorized_combined_cohort
            from app.services.multi_agent_scheduler import (
                SectionCurriculumAgent, FacultyWorkloadAgent, VenueBlockAgent,
                TemporalFlowAgent, StudentWelfareAgent, LabTechInfraAgent, ValidatorAgent,
                AgentVote
            )
            from app.services.executive_synthesis_service import ExecutiveTimetableSynthesizer

            # -------------------------------------------------------------
            # PHASE 1: PRE-COMMIT CANDIDATE ASSEMBLY (IN-MEMORY)
            # -------------------------------------------------------------
            # Validate against recorded tenant room capacities, never a solver
            # suggestion or a request override of the physical capacity.
            async with async_session_factory() as validation_session:
                await _safe_set_tenant_session(validation_session, active_inst_id)
                capacity_rows = (await validation_session.execute(
                    select(Room).where(Room.institution_id == active_inst_id)
                )).scalars().all()
            validation_capacities: Dict[str, Optional[int]] = {}
            capacity_room_ids: Dict[str, int] = {}
            for capacity_room in capacity_rows:
                r_id = int(getattr(capacity_room, "id"))
                r_cap = getattr(capacity_room, "capacity", None)
                parsed_cap = int(r_cap) if r_cap is not None else None
                for alias in [capacity_room.code] + list(capacity_room.aliases or []):
                    room_key = ConstraintRules.canonical_room_code(alias)
                    if room_key in capacity_room_ids and capacity_room_ids[room_key] != r_id:
                        validation_capacities[room_key] = None
                    else:
                        capacity_room_ids[room_key] = r_id
                        validation_capacities[room_key] = parsed_cap
            new_candidate_slots: List[Dict[str, Any]] = []
            for e in entries_list:
                s_name = e.get("section") or e.get("section_id") or ""
                day = e.get("day") or "MON"
                period = e.get("period") or 1
                candidate_shift = section_shift_codes_by_name.get(str(s_name), "REGULAR")
                try:
                    canonical_version_slot_id = version_calendar_slot_ids.get((
                        str(candidate_shift).strip().upper(),
                        str(day).strip().upper()[:3],
                        int(period),
                    ))
                except (TypeError, ValueError):
                    canonical_version_slot_id = None
                sub_code = e.get("subject_code") or e.get("subjectCode") or e.get("subject") or ""
                room_code = "" if room_pending_mode else (e.get("room") or "")
                fac_names_val = e.get("facultyNames")
                if provisional_class_coverage_mode and not provisional_persist_known_faculty:
                    # Component faculty links are diagnostic only in this
                    # profile; do not expose them as assignments in candidate
                    # validation or the persisted draft.
                    fac_names = []
                elif isinstance(fac_names_val, list) and fac_names_val:
                    fac_names = [str(f).strip() for f in fac_names_val if f and str(f).strip()]
                else:
                    fac_val = e.get("faculty")
                    fac_names = fac_val if isinstance(fac_val, list) else [f.strip() for f in str(fac_val or "").split(",") if f.strip()]
                fac_name_str = ", ".join(fac_names)

                new_candidate_slots.append({
                    "section": s_name,
                    "section_id": section_db_map[s_name].id if s_name in section_db_map else None,
                    "section_record_id": section_db_map[s_name].id if s_name in section_db_map else None,
                    "shift_code": candidate_shift,
                    "time_slot_id": canonical_version_slot_id or e.get("time_slot_id") or e.get("slot_id"),
                    "subject_id": e.get("subject_id"),
                    "day": day,
                    "period": period,
                    "room": room_code,
                    "subject": sub_code,
                    "faculty": fac_name_str,
                    "lead_faculty": fac_names[0] if fac_names else "",
                    "faculty_id": e.get("faculty_id"),
                    "subject_type": e.get("entry_type") or e.get("subjectType") or e.get("type") or "L",
                    "span_periods": e.get("span_periods") or e.get("spanPeriods") or 1,
                    "room_capacity": validation_capacities.get(ConstraintRules.canonical_room_code(room_code)),
                    "student_count": section_db_map[s_name].strength if s_name in section_db_map else None,
                    "section_strength": section_db_map[s_name].strength if s_name in section_db_map else None,
                })

            locked_candidate_slots: List[Dict[str, Any]] = []
            if is_incremental and target_version_obj:
                target_sec_ids = [section_db_map[sn].id for sn in req.sections if sn in section_db_map]
                async with async_session_factory() as read_session:
                    old_ents_q = await read_session.execute(
                        select(TimetableEntry)
                        .options(
                            selectinload(TimetableEntry.section),
                            selectinload(TimetableEntry.room),
                            selectinload(TimetableEntry.time_slot),
                            selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty)
                        )
                        .where(
                            TimetableEntry.timetable_version_id == target_version_obj.id,
                            TimetableEntry.section_id.notin_(target_sec_ids) if target_sec_ids else True
                        )
                    )
                    for oe in old_ents_q.scalars().all():
                        oe_fac = ", ".join([fa.faculty.name for fa in oe.faculty_assignments if fa.faculty and fa.faculty.name])
                        locked_candidate_slots.append({
                            "section": oe.section.name if oe.section else "",
                            "section_id": oe.section_id,
                            "shift_code": str(oe.time_slot.shift_code or "REGULAR").strip().upper()
                                if oe.time_slot else "REGULAR",
                            "time_slot_id": int(oe.time_slot_id) if oe.time_slot_id is not None else None,
                            "day": oe.time_slot.day if oe.time_slot else "MON",
                            "period": oe.time_slot.period if oe.time_slot else 1,
                            "room": oe.room.code if oe.room else oe.raw_room_text or "",
                            "subject": oe.raw_subject_text or "",
                            "faculty": oe_fac,
                            "subject_type": oe.entry_type or "L",
                            "span_periods": oe.span_periods or 1,
                            "room_capacity": oe.room.capacity if oe.room else None,
                            "student_count": oe.section.strength if oe.section else None,
                            "section_strength": oe.section.strength if oe.section else None,
                        })

            all_candidate_slots = locked_candidate_slots + new_candidate_slots

            diagnostic_path = os.environ.get("TIMETABLE_REJECTED_CANDIDATE_DIAGNOSTIC")
            if diagnostic_path:
                try:
                    initial_diagnostic = {
                        "capture_version": 1,
                        "capture_point": "solver_return_before_agent_veto",
                        "institution_id": active_inst_id,
                        "solver_status": result.get("status"),
                        "demand_report": result.get("demand_report"),
                        "candidate_metrics": {key: result.get(key) for key in (
                            "entries_count", "candidate_assignment_periods", "valid_demand_covered_periods",
                            "unscheduled_demand", "completion_rate", "excess_assignment_periods",
                            "unmapped_assignment_periods", "duplicate_assignment_periods", "hard_violations",
                            "hard_constraint_violations", "conflict_checker_hard_violations",
                            "solver_reported_issue_count", "solver_non_demand_findings",
                            "failed_solver_stages", "hard_veto_agent_findings",
                            "demand_integrity_violations", "demand_unscheduled_periods",
                        )},
                        **bounded_solver_diagnostic_fields(
                            all_candidate_slots, result.get("manifest", []),
                            result.get("solver_diagnostics", {}).get("reproducibility", {})
                            if isinstance(result.get("solver_diagnostics"), dict) else {},
                        ),
                        "blocking_constraints_count": len(result.get("blocking_constraints", []) or []),
                        "agent_findings": None,
                        "checker": None,
                        "rejection": None,
                    }
                    initial_path = Path(diagnostic_path)
                    initial_path.parent.mkdir(parents=True, exist_ok=True)
                    initial_path.write_text(json.dumps(initial_diagnostic, indent=2, default=str), encoding="utf-8")
                except Exception:
                    logger.exception("[Wizard Solve] Optional pre-veto candidate capture failed")

            # -------------------------------------------------------------
            # PHASE 2: PRE-COMMIT AUTHORITATIVE VALIDATION & MULTI-AGENT GATE
            # -------------------------------------------------------------
            validation_days = dynamic_operating_days
            validation_max_period = dynamic_max_period
            if version_calendar_rows_for_validation:
                validation_days = list(dict.fromkeys(
                    str(row.get("day") or "").strip().upper()[:3]
                    for row in version_calendar_rows_for_validation
                    if row.get("period") is not None and int(row.get("period") or 0) > 0
                ))
                validation_max_period = max((
                    int(row.get("period") or 0)
                    for row in version_calendar_rows_for_validation
                    if row.get("period") is not None and int(row.get("period") or 0) > 0
                ), default=dynamic_max_period)
            checker = ConflictChecker(
                operating_days=validation_days,
                max_period=validation_max_period,
                time_slots=(
                    version_calendar_rows_for_validation
                    or ((time_slots + blocked_calendar_intervals) if use_dynamic_calendar_mode else None)
                ),
                allow_dynamic_calendar=use_dynamic_calendar_mode,
            )
            combined_checker_context = {
                "verified_solver_combined_groups": result.get("verified_solver_combined_groups", []),
                "rooms_deferred": room_pending_mode,
                "section_shift_codes_by_name": {**version_section_shift_codes, **section_shift_codes_by_name},
            }
            c_report = checker.detect(all_candidate_slots, context=combined_checker_context)
            from backend.solver.acceptance_metrics import apply_independent_hard_constraint_count
            non_room_hard_violations = c_report.total_hard_violations
            if room_pending_mode:
                non_room_hard_violations = max(
                    0,
                    c_report.total_hard_violations
                    - c_report.physical_room_clashes
                    - c_report.capacity_clashes
                    - c_report.room_type_clashes,
                )
            apply_independent_hard_constraint_count(
                result,
                c_report.student_clashes if provisional_class_coverage_mode else non_room_hard_violations,
            )
            section_by_name = {str(row.name): row for row in section_db_map.values()}
            for candidate in new_candidate_slots:
                section_row = section_by_name.get(str(candidate.get("section") or candidate.get("section_name") or ""))
                if section_row is not None:
                    candidate["section_id"] = int(section_row.id)
                    candidate["institution_id"] = active_inst_id
                    candidate["academic_year_id"] = int(section_row.academic_year_id)
            section_name_by_alias = {}
            for section_item in sections_list:
                display_name = str(section_item.get("name") or section_item.get("id") or "")
                if not display_name:
                    continue
                for alias in (section_item.get("id"), section_item.get("name"), section_item.get("code")):
                    if alias is not None:
                        section_name_by_alias[ConstraintRules.normalize_string(alias)] = display_name
            minors_honors_participants = set()
            for demand_row in section_subjects:
                if CPSATSolver.is_minors_subject(
                    demand_row.get("subject_code"),
                    demand_row.get("subject_type"),
                    demand_row.get("name") or demand_row.get("subject_name"),
                ):
                    section_ref = demand_row.get("section_id") or demand_row.get("sectionId") or demand_row.get("section")
                    normalized_ref = ConstraintRules.normalize_string(section_ref)
                    minors_honors_participants.add(section_name_by_alias.get(normalized_ref, str(section_ref or "")))
            candidate_matrix = checker.generate_constraint_satisfaction_matrix(
                new_candidate_slots,
                demand_ledger=canonical_demand,
                context={
                    "approved_policy_snapshot": approved_policy_snapshot,
                    **combined_checker_context,
                    "minors_honors_scope_mode": minors_honors_scope_mode,
                    "minors_honors_participating_sections": sorted(minors_honors_participants),
                    "section_years_by_id": {
                        int(row.id): int(row.year_level)
                        for row in section_db_map.values()
                        if row.year_level is not None
                    },
                    "credits_source_manifest": topic_coverage.get("credits_source_manifest"),
                    "relief_source_manifest": topic_coverage.get("relief_source_manifest"),
                },
            )
            candidate_matrix["policy_topic_execution"] = topic_coverage
            if policy_compile_error:
                candidate_matrix["policy_compilation_error"] = policy_compile_error
            provisional_coverage_acceptance = None
            if provisional_class_coverage_mode:
                from app.services.provisional_class_coverage_acceptance import (
                    ClassCoverageAcceptanceError,
                    accept_provisional_class_coverage,
                )
                try:
                    provisional_coverage_acceptance = accept_provisional_class_coverage(
                        demand_report=result.get("demand_report"),
                        entries=all_candidate_slots,
                        constraint_matrix=candidate_matrix,
                        expected_sections={str(section.get("name") or section.get("id") or "") for section in sections_list},
                    )
                    candidate_matrix = provisional_coverage_acceptance["constraint_matrix"]
                    candidate_matrix["class_coverage_acceptance"] = {
                        key: value for key, value in provisional_coverage_acceptance.items()
                        if key != "constraint_matrix"
                    }
                except ClassCoverageAcceptanceError as exc:
                    candidate_matrix["class_coverage_acceptance"] = {
                        "acceptance_profile": "PROVISIONAL_CLASS_COVERAGE_ONLY",
                        "accepted": False,
                        "status": "REJECTED",
                        "reason": str(exc),
                        "publishable": False,
                        "academic_policy_status": "UNVERIFIED",
                        "staffing_status": "UNVERIFIED",
                        "room_assignment_status": "OUT_OF_SCOPE",
                    }
            elif room_pending_mode:
                candidate_matrix = mark_room_rules_deferred(candidate_matrix)
            logger.info(
                "[Wizard Solve Pre-Commit Gate] checker_hard_violations=%d, demand_unscheduled=%d, demand_integrity=%d, solver_execution_findings=%d, matrix_valid=%s (Room Clashes=%d, Faculty Clashes=%d)",
                result.get("conflict_checker_hard_violations", c_report.total_hard_violations),
                result.get("demand_unscheduled_periods", 0),
                result.get("demand_integrity_violations", 0),
                result.get("solver_non_demand_findings", 0) + result.get("failed_solver_stages", 0),
                candidate_matrix.get("is_valid", False),
                c_report.physical_room_clashes, c_report.faculty_clashes
            )

            def _safe_agent_cast_vote(
                agent_cls, name: str, slots: List[Dict[str, Any]], **agent_context,
            ) -> AgentVote:
                try:
                    v_res = agent_cls.cast_vote(slots, **agent_context)
                    if v_res.vote != "APPROVE":
                        logger.warning("[Wizard Solve] Agent %s REJECTED: %s | metrics: %s", name, v_res.rationale, v_res.metrics)
                    return v_res
                except Exception as exc:
                    logger.exception("[Wizard Solve] Agent %s crashed during validation: %s", name, exc)
                    has_veto = getattr(agent_cls, "AGENT_NAME", name) in (
                        "ValidatorAgent", "SectionCurriculumAgent", "FacultyWorkloadAgent", "VenueBlockAgent"
                    )
                    return AgentVote(
                        agent_name=name,
                        vote="REJECT" if has_veto else "ABSTAIN",
                        has_veto_power=has_veto,
                        violations_detected=1 if has_veto else 0,
                        rationale=f"FAIL-CLOSED SECURITY: Agent {name} threw exception ({exc}). Validation rejected.",
                        metrics={"status": "EXCEPTION", "error": str(exc)}
                    )

            if provisional_class_coverage_mode:
                # This request explicitly asks for class-period coverage only.
                # Domain agents that assess policy, faculty readiness, or room
                # placement abstain; the canonical demand reconciliation and
                # independent section-time collision check are the acceptance
                # gates for this nonpublishable draft.
                _vote_results = [
                    AgentVote(
                        agent_name=agent_name,
                        vote="ABSTAIN",
                        has_veto_power=False,
                        violations_detected=0,
                        rationale="Outside provisional class-period coverage acceptance scope.",
                        metrics={"status": "NOT_EVALUATED"},
                    )
                    for agent_name in (
                        "SectionCurriculumAgent", "FacultyWorkloadAgent", "VenueBlockAgent",
                        "TemporalFlowAgent", "StudentWelfareAgent", "LabTechInfraAgent", "ValidatorAgent",
                    )
                ]
            elif room_pending_mode:
                _vote_results = list(await asyncio.gather(
                    asyncio.to_thread(
                        _safe_agent_cast_vote, SectionCurriculumAgent, "SectionCurriculumAgent", all_candidate_slots,
                        minors_honors_scope_mode=minors_honors_scope_mode,
                        minors_honors_participating_sections=sorted(minors_honors_participants),
                    ),
                    asyncio.to_thread(
                        _safe_agent_cast_vote,
                        FacultyWorkloadAgent,
                        "FacultyWorkloadAgent",
                        all_candidate_slots,
                        faculty_rank_map=fac_cadres,
                        faculty_admin_relief_map={fac_id_to_name[fid]: r for fid, r in fac_relief_by_id.items() if fid in fac_id_to_name},
                        approved_hard_daily_caps=fac_daily_caps or None,
                    ),
                    asyncio.to_thread(_safe_agent_cast_vote, TemporalFlowAgent, "TemporalFlowAgent", all_candidate_slots),
                    asyncio.to_thread(_safe_agent_cast_vote, StudentWelfareAgent, "StudentWelfareAgent", all_candidate_slots),
                ))
                _vote_results.extend(
                    AgentVote(
                        agent_name=agent_name,
                        vote="ABSTAIN",
                        has_veto_power=False,
                        violations_detected=0,
                        rationale="Physical room assignment is pending; this agent's room-specific checks were deferred.",
                        metrics={"status": "DEFERRED", "deferred_rules": ["HC-01", "HC-05", "HC-06", "P02-GPU-ROOMS"]},
                    )
                    for agent_name in ("VenueBlockAgent", "LabTechInfraAgent", "ValidatorAgent")
                )
            else:
                _vote_results = await asyncio.gather(
                    asyncio.to_thread(
                        _safe_agent_cast_vote, SectionCurriculumAgent, "SectionCurriculumAgent", all_candidate_slots,
                        minors_honors_scope_mode=minors_honors_scope_mode,
                        minors_honors_participating_sections=sorted(minors_honors_participants),
                    ),
                    asyncio.to_thread(
                        _safe_agent_cast_vote,
                        FacultyWorkloadAgent,
                        "FacultyWorkloadAgent",
                        all_candidate_slots,
                        faculty_rank_map=fac_cadres,
                        faculty_admin_relief_map={fac_id_to_name[fid]: r for fid, r in fac_relief_by_id.items() if fid in fac_id_to_name},
                        approved_hard_daily_caps=fac_daily_caps or None,
                    ),
                    asyncio.to_thread(_safe_agent_cast_vote, VenueBlockAgent, "VenueBlockAgent", all_candidate_slots),
                    asyncio.to_thread(_safe_agent_cast_vote, TemporalFlowAgent, "TemporalFlowAgent", all_candidate_slots),
                    asyncio.to_thread(_safe_agent_cast_vote, StudentWelfareAgent, "StudentWelfareAgent", all_candidate_slots),
                    asyncio.to_thread(_safe_agent_cast_vote, LabTechInfraAgent, "LabTechInfraAgent", all_candidate_slots),
                    asyncio.to_thread(
                        _safe_agent_cast_vote,
                        ValidatorAgent,
                        "ValidatorAgent",
                        all_candidate_slots,
                        time_slots=(
                            version_calendar_rows_for_validation
                            or (time_slots + blocked_calendar_intervals)
                        ),
                    ),
                )
            all_agent_votes = list(_vote_results)
            passed_agents = sum(1 for v in all_agent_votes if v.vote == "APPROVE")
            unanimous = all(v.vote == "APPROVE" for v in all_agent_votes)

            has_hard_violations = (
                c_report.student_clashes > 0
                if provisional_class_coverage_mode
                else (non_room_hard_violations > 0)
            )
            has_hard_veto = any(v.vote == "REJECT" and v.has_veto_power for v in all_agent_votes)
            has_agent_exception = any(v.metrics.get("status") == "EXCEPTION" and v.has_veto_power for v in all_agent_votes)
            result["hard_veto_agent_findings"] = sum(
                v.violations_detected for v in all_agent_votes if v.vote == "REJECT" and v.has_veto_power
            )

            # Genuine hard-constraint vetoes CANNOT be overridden by majority approval.
            demand_gate_failed = not bool(result.get("is_complete", False))
            matrix_gate_failed = (
                False if provisional_class_coverage_mode
                else not bool(candidate_matrix.get("is_valid", False))
            )
            non_passing_hard_rules = {
                code: r.get("status")
                for code, r in candidate_matrix.get("rules", {}).items()
                if r.get("category") == "HARD" and r.get("status") not in ("PASS", "NOT_APPLICABLE")
            }
            logger.warning(
                "[Wizard Solve Pre-Commit Check] demand_gate_failed=%s (is_complete=%s, completion_rate=%s, unscheduled=%s), matrix_gate_failed=%s (is_valid=%s, non_passing_hard_rules=%s)",
                demand_gate_failed, result.get("is_complete"), result.get("completion_rate"), result.get("unscheduled_demand"),
                matrix_gate_failed, candidate_matrix.get("is_valid"), non_passing_hard_rules,
            )
            provisional_coverage_gate_passed = bool(
                provisional_class_coverage_mode
                and provisional_coverage_acceptance
                and provisional_coverage_acceptance.get("accepted") is True
                and c_report.student_clashes == 0
                and not demand_gate_failed
            )
            room_pending_gate_passed = (
                provisional_coverage_gate_passed
                or (
                    room_pending_mode
                    and not provisional_class_coverage_mode
                    and not has_hard_violations
                    and not has_hard_veto
                    and not has_agent_exception
                    and not demand_gate_failed
                    and not matrix_gate_failed
                )
            )
            is_validated = (
                not room_pending_mode
                and not has_hard_violations
                and not has_hard_veto
                and not has_agent_exception
                and not demand_gate_failed
                and not matrix_gate_failed
            )

            if not is_validated and not room_pending_gate_passed:
                diagnostic_path = os.environ.get("TIMETABLE_REJECTED_CANDIDATE_DIAGNOSTIC")
                if diagnostic_path:
                    try:
                        diagnostic = {
                            "capture_version": 1,
                            "capture_point": "wizard_precommit_rejection_before_persistence",
                            "institution_id": active_inst_id,
                            "solver_status": result.get("status"),
                            "demand_report": result.get("demand_report"),
                            "candidate_metrics": {key: result.get(key) for key in (
                                "entries_count", "candidate_assignment_periods", "valid_demand_covered_periods",
                                "unscheduled_demand", "completion_rate", "excess_assignment_periods",
                                "unmapped_assignment_periods", "duplicate_assignment_periods", "hard_violations",
                                "hard_constraint_violations", "conflict_checker_hard_violations",
                                "solver_reported_issue_count", "solver_non_demand_findings",
                                "failed_solver_stages", "hard_veto_agent_findings",
                                "demand_integrity_violations", "demand_unscheduled_periods",
                            )},
                            **bounded_solver_diagnostic_fields(
                                all_candidate_slots, result.get("manifest", []),
                                result.get("solver_diagnostics", {}).get("reproducibility", {})
                                if isinstance(result.get("solver_diagnostics"), dict) else {},
                            ),
                            "blocking_constraints_count": len(result.get("blocking_constraints", []) or []),
                            "checker": {
                                "hard_violations": c_report.total_hard_violations,
                                "room_clashes": c_report.physical_room_clashes,
                                "faculty_clashes": c_report.faculty_clashes,
                                "section_clashes": c_report.student_clashes,
                                "details_count": len(c_report.details),
                                "details": [
                                    {"constraint": item.clash_type, "message": item.message, "day": item.day,
                                     "period": item.period, "section_a": item.section_a, "section_b": item.section_b}
                                    for item in c_report.details[:50]
                                ],
                            },
                            "constraint_matrix": bounded_constraint_matrix(candidate_matrix),
                            "agent_findings": bounded_agent_findings(all_agent_votes),
                            "rejection": {"demand_gate_failed": demand_gate_failed,
                                          "hard_veto": has_hard_veto, "agent_exception": has_agent_exception},
                        }
                        path = Path(diagnostic_path)
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(json.dumps(diagnostic, indent=2, default=str), encoding="utf-8")
                    except Exception:
                        logger.exception("[Wizard Solve] Optional rejected-candidate diagnostic capture failed")
                rejection_details = [
                    f"{v.agent_name}: vote={v.vote}, veto={v.has_veto_power}, rationale={v.rationale}"
                    for v in all_agent_votes if v.vote == "REJECT" or v.metrics.get("status") == "EXCEPTION"
                ]
                logger.error(
                    "[Wizard Solve Pre-Commit Gate REJECTED] Candidate failed validation! Violations=%d, HardVeto=%s, Exception=%s. Details: %s. Rolling back all persistence.",
                    c_report.total_hard_violations, has_hard_veto, has_agent_exception, "; ".join(rejection_details)
                )
                async with async_session_factory() as fail_session:
                    if durable_job_id:
                        from app.models.solve_job import SolveJob
                        job = (await fail_session.execute(
                            select(SolveJob).where(
                                SolveJob.id == durable_job_id,
                                SolveJob.institution_id == active_inst_id,
                            ).with_for_update()
                        )).scalar_one_or_none()
                    else:
                        job = None
                    fail_run = SolverRun(
                        scope_json={"scope": req.year_level or "WIZARD_SECTIONS"},
                        algorithm="CP-SAT",
                        status="failed",
                        solve_job_id=durable_job_id,
                        hard_violations=c_report.total_hard_violations,
                        soft_violations=result.get("soft_violations", 0),
                        runtime_seconds=elapsed,
                        config={
                            "sections": req.sections,
                            "rejection_reason": "Pre-commit validation failed (hard violations or agent veto)",
                            "hard_violations": c_report.total_hard_violations,
                            "hard_veto": has_hard_veto,
                        }
                    )
                    fail_session.add(fail_run)
                    if job is not None:
                        await fail_session.flush()
                        from app.models.solve_job import SolveJobEvent
                        job.solver_run_id = fail_run.id
                        job.status = "failed"
                        job.error_code = "CANDIDATE_REJECTED"
                        job.error_message = "Candidate failed the independent timetable acceptance gate."
                        job.completed_at = now_ist()
                        job.lease_expires_at = None
                        job.event_sequence += 1
                        fail_session.add(SolveJobEvent(
                            institution_id=int(active_inst_id), job_id=durable_job_id,
                            sequence=job.event_sequence, event_type="failed", status="failed",
                            payload={"validation_status": "REJECTED", "solver_run_id": fail_run.id},
                            created_at=now_ist(),
                        ))
                    await fail_session.commit()

                try:
                    from app.observability import record_validation_agents_and_persistence

                    record_validation_agents_and_persistence(
                        result=result,
                        candidate_matrix=candidate_matrix,
                        all_agent_votes=all_agent_votes,
                        all_candidate_slots=all_candidate_slots,
                        is_validated=is_validated,
                        unanimous=unanimous,
                        persistence_status="ROLLED_BACK",
                        persistence_error="; ".join(rejection_details) or "Pre-commit validation failed",
                        db_version_id=None,
                        persisted_entry_count=0,
                        is_current_val=False,
                        provisional_class_coverage_mode=provisional_class_coverage_mode,
                        room_pending_mode=room_pending_mode,
                    )
                except Exception:
                    pass

                return WizardGenerationResponse(
                    status="FAILED",
                    solver_status=raw_solver_status,
                    validation_status="CLASS_COVERAGE_REJECTED" if provisional_class_coverage_mode else "REJECTED",
                    publication_status="FAILED",
                    room_assignment_status="OUT_OF_SCOPE" if provisional_class_coverage_mode else "PENDING" if room_pending_mode else "ASSIGNED",
                    class_coverage_status=(
                        "COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND" if result.get("is_complete") else "INCOMPLETE"
                    ) if provisional_class_coverage_mode else (
                        "COMPLETE" if result.get("is_complete") else "INCOMPLETE"
                    ) if room_pending_mode else None,
                    academic_policy_status="UNVERIFIED" if provisional_class_coverage_mode else None,
                    staffing_status="UNVERIFIED" if provisional_class_coverage_mode else None,
                    staffing_findings=staffing_findings if provisional_class_coverage_mode else [],
                    runtime_seconds=elapsed,
                    entries_count=0,
                    candidate_entries_count=len(all_candidate_slots),
                    hard_violations=result.get("hard_violations", c_report.total_hard_violations),
                    hard_constraint_violations=result.get("hard_constraint_violations"),
                    conflict_checker_hard_violations=result.get("conflict_checker_hard_violations"),
                    solver_reported_issue_count=result.get("solver_reported_issue_count"),
                    solver_non_demand_findings=result.get("solver_non_demand_findings"),
                    failed_solver_stages=result.get("failed_solver_stages", result.get("failed_stages")),
                    hard_veto_agent_findings=result.get("hard_veto_agent_findings"),
                    demand_integrity_violations=result.get("demand_integrity_violations"),
                    soft_violations=result.get("soft_violations", 0),
                    unscheduled_demand=result.get("unscheduled_demand", 0),
                    completion_rate=result.get("completion_rate", 0.0),
                    is_complete=False,
                    demand_report=result.get("demand_report"),
                    message=(f"Validation rejected: conflict_checker_hard_violations={c_report.total_hard_violations}, "
                             f"unscheduled_demand={result.get('demand_unscheduled_periods', 0)}, "
                             f"demand_integrity_violations={result.get('demand_integrity_violations', 0)}, "
                             f"constraint_matrix_valid={not matrix_gate_failed}, "
                             f"hard_veto_agent_findings={result.get('hard_veto_agent_findings', 0)}."),
                    version_id=None,
                    version_label=None,
                    generation_mode="incremental" if is_incremental else "fresh",
                    locked_sections_count=len(locked_sections),
                    locked_sections=sorted(list(locked_sections)),
                    locked_sections_info=[],
                    newly_scheduled_sections=[],
                    total_version_sections=len(locked_sections) + len(req.sections),
                    warm_start_hints_count=len(warm_start_hints) if warm_start_hints else 0,
                    warm_start_hints_source="not_reported_by_integrator",
                    laya_hints_count=len(warm_start_hints) if warm_start_hints else 0,
                    candidate_assignment_periods=result.get("candidate_assignment_periods"),
                    valid_demand_covered_periods=result.get("valid_demand_covered_periods"),
                    excess_assignment_periods=result.get("excess_assignment_periods"),
                    unmapped_assignment_periods=result.get("unmapped_assignment_periods"),
                    duplicate_assignment_periods=result.get("duplicate_assignment_periods"),
                    persisted_entry_count=0,
                    constraint_matrix=candidate_matrix,
                    solver_diagnostics=result.get("solver_diagnostics"),
                    created_at_ist=format_indian_12h(now_ist()),
                    version_created_at_ist=format_indian_12h(now_ist()),
                    version_updated_at_ist=format_indian_12h(now_ist()),
                    section_timestamps={},
                    agent_audit={
                        "critiques_count": sum(v.violations_detected for v in all_agent_votes),
                        "hard_vetoes": sum(1 for v in all_agent_votes if v.vote == "REJECT" and v.has_veto_power),
                        "finding_count": sum(v.violations_detected for v in all_agent_votes),
                        "rejecting_agents_count": sum(1 for v in all_agent_votes if v.vote == "REJECT"),
                        "vetoing_agents_count": sum(1 for v in all_agent_votes if v.vote == "REJECT" and v.has_veto_power),
                        "status": "REJECTED",
                        "agents_passed": passed_agents,
                        "total_agents": 7,
                        "consensus": "REJECTED",
                        "votes": [
                            {
                                "agent": v.agent_name,
                                "vote": v.vote,
                                "violations": v.violations_detected,
                                "rationale": v.rationale
                            }
                            for v in all_agent_votes
                        ]
                    },
                    excel_file_name=None,
                    executive_synthesis=None,
                    entries=[],
                    warnings=[
                        "Timetable candidate rejected before commit: "
                        f"{result.get('hard_violations', c_report.total_hard_violations)} hard/demand violation(s), "
                        f"{result.get('failed_solver_stages', 0)} incomplete solver stages."
                    ]
                )

            # -------------------------------------------------------------
            # PHASE 3: ATOMIC DATABASE PERSISTENCE (ONLY AFTER 100% VALIDATION)
            # -------------------------------------------------------------
            if durable_job_id:
                from app.models.solve_job import SolveJob
                async with async_session_factory() as check_cancel_session:
                    await _safe_set_tenant_session(check_cancel_session, active_inst_id)
                    p06_job = (await check_cancel_session.execute(select(SolveJob).where(
                        SolveJob.id == durable_job_id,
                        SolveJob.institution_id == active_inst_id,
                    ))).scalar_one_or_none()
                    if p06_job is None:
                        raise HTTPException(status_code=409, detail="Durable solve job disappeared before commit")
                    from app.services.durable_solve_jobs import assert_current_attempt
                    assert_current_attempt(p06_job, durable_job_attempt,
                                           allowed_states={"running", "candidate", "validating"})
                    if p06_job.cancel_requested:
                        raise HTTPException(status_code=409, detail="Durable solve job was cancelled before commit")
            persistence_status = "FAILED"  # COMMITTED only after commit returns successfully.
            async with async_session_factory() as db_session:
                await _safe_set_tenant_session(db_session, active_inst_id)
                is_target_published = bool(target_version_obj and target_version_obj.is_current)
                branch_new = True if is_target_published else getattr(req, "branch_new_version", False)
                total_secs_count = len(locked_sections) + len(req.sections)

                # Acquire PostgreSQL Advisory Locks to guarantee deadlock immunity and serialize concurrent generation
                lock_ctx = (
                    AdvisoryLockManager.acquire_version_lock(db_session, target_version_obj.id)
                    if (is_incremental and target_version_obj and not branch_new)
                    else AdvisoryLockManager.acquire_timetable_generation_lock(
                        db_session,
                        academic_year_id=selected_calendar_year_id,
                    )
                )
                async with lock_ctx:
                    async with AdvisoryLockManager.acquire_multi_section_lock(db_session, req.sections):
                        from app.services.timetable_output_integrity import lock_timetable_output_version
                        if is_incremental and target_version_obj and not branch_new:
                            # Fence deletes/updates for an existing draft before
                            # touching any rows. Published versions are branched
                            # above and are never edited in place.
                            await lock_timetable_output_version(
                                db_session,
                                institution_id=int(active_inst_id),
                                version_id=int(target_version_obj.id),
                            )
                            # The target object was loaded before persistence
                            # began. Publication may have promoted it while
                            # the solver was running, so re-read under the same
                            # output lock before deciding it is safe to edit.
                            locked_target = (await db_session.execute(
                                select(TimetableVersion).where(
                                    TimetableVersion.id == int(target_version_obj.id),
                                    TimetableVersion.institution_id == int(active_inst_id),
                                ).with_for_update()
                            )).scalar_one_or_none()
                            _assert_incremental_target_is_draft(locked_target)
                        run_rec = SolverRun(
                            scope_json={"scope": req.year_level or "WIZARD_SECTIONS"},
                            algorithm="CP-SAT",
                            status="completed" if is_ok else "partial",
                            solve_job_id=durable_job_id,
                            hard_violations=result.get("hard_violations", 0),
                            soft_violations=result.get("soft_violations", 0),
                            runtime_seconds=elapsed,
                            config={
                                "sections": req.sections,
                                "is_incremental": is_incremental,
                                "locked_sections": list(locked_sections),
                                "max_daily_hours": req.max_daily_teaching_hours,
                                **({"acceptance_profile": (
                                    "PROVISIONAL_CLASS_COVERAGE_ONLY"
                                    if provisional_class_coverage_mode else ROOM_PENDING_PROFILE
                                )} if room_pending_mode else {}),
                                **({
                                    "provisional_class_coverage": True,
                                    "academic_policy_status": "UNVERIFIED",
                                    "staffing_status": "UNVERIFIED",
                                    "provisional_use_known_faculty": provisional_use_known_faculty,
                                    "provisional_persist_known_faculty": provisional_persist_known_faculty,
                                } if provisional_class_coverage_mode else {}),
                            }
                        )
                        db_session.add(run_rec)
                        await db_session.flush()

                        sched_sec_names = {e.get("section") or e.get("section_id") for e in entries_list if e.get("section") or e.get("section_id")}
                        sec_note = f"{total_secs_count} sections scheduled (latest: {', '.join(req.sections)})" if is_ok else f"Partial: {len(sched_sec_names)}/{len(req.sections)} sections scheduled ({len(entries_list)} slots)"

                        # Determine publication status based on section completeness, demand fulfillment & explicit flag
                        is_current_val, should_demote = await _determine_version_publication_status(
                            db_session=db_session,
                            scheduled_section_count=total_secs_count,
                            publish_if_complete=(False if room_pending_mode else getattr(req, "publish_if_complete", False)),
                            is_validated=is_validated,
                            unscheduled_periods=result.get("unscheduled_demand", 0),
                            is_provisional=room_pending_mode,
                        )
                        if room_pending_mode:
                            is_current_val = False

                        if is_incremental and target_version_obj and not branch_new:
                            db_version_id = target_version_obj.id
                            target_sec_ids = [section_db_map[sn].id for sn in req.sections if sn in section_db_map]
                            if target_sec_ids:
                                await db_session.execute(
                                    delete(TimetableEntry).where(
                                        TimetableEntry.timetable_version_id == db_version_id,
                                        TimetableEntry.section_id.in_(target_sec_ids)
                                    )
                                )
                            t_ver = await db_session.get(TimetableVersion, db_version_id)
                            if t_ver:
                                t_ver.notes = f"AI Generated: {sec_note}" if is_current_val else f"Draft Scoped Solve: {sec_note}"
                                t_ver.solver_run_id = run_rec.id
                                # Stay a draft while entry and faculty-link
                                # triggers run; promotion happens after output
                                # snapshot binding under the same output lock.
                                t_ver.is_current = False
                                if approved_policy_snapshot is not None:
                                    from app.services.wizard_generation_provenance import (
                                        MASTER_DATA_SNAPSHOT_KEY,
                                        add_incremental_policy_update,
                                        append_master_data_snapshot_history,
                                        build_master_data_snapshot,
                                    )
                                    t_ver.constraint_config_snapshot = add_incremental_policy_update(
                                        t_ver.constraint_config_snapshot,
                                        solver_run_id=int(run_rec.id),
                                        policy_sha256=approved_policy_snapshot.policy_sha256,
                                        policy_provenance=approved_policy_snapshot.provenance,
                                        academic_year_id=int(approved_policy_snapshot.academic_year_id),
                                    )
                                solver_diagnostics = result.get("solver_diagnostics")
                                reproducibility = (
                                    solver_diagnostics.get("reproducibility", {})
                                    if isinstance(solver_diagnostics, dict) else {}
                                )
                                master_data_snapshot = build_master_data_snapshot(
                                    solver_source_snapshot,
                                    job_id=durable_job_id,
                                    version_id=int(t_ver.id),
                                    solver_certificate_sha256=(
                                        reproducibility.get("input_snapshot_sha256")
                                        if isinstance(reproducibility, dict) else None
                                    ),
                                    source_revision=(
                                        os.environ.get("TIMETABLE_SOLVER_SOURCE_REVISION")
                                        or os.environ.get("GIT_COMMIT")
                                        or None
                                    ),
                                )
                                t_ver.constraint_config_snapshot = append_master_data_snapshot_history(
                                    t_ver.constraint_config_snapshot,
                                    master_data_snapshot,
                                )
                                if isinstance(solver_diagnostics, dict):
                                    solver_diagnostics[MASTER_DATA_SNAPSHOT_KEY] = master_data_snapshot
                        else:
                            next_v_label = await _determine_next_version_label(db_session)
                            from app.services.wizard_generation_provenance import (
                                build_multi_shift_period_config_snapshot,
                                build_period_config_snapshot,
                            )
                            if (
                                is_incremental
                                and target_version_obj
                                and isinstance(target_version_obj.period_config_snapshot, dict)
                                and target_version_obj.period_config_snapshot.get("schema_version") == 2
                            ):
                                # A branch clones untouched entries with their original
                                # shift slot IDs. Keep the full immutable calendar map,
                                # including shifts not selected by this incremental pass.
                                period_config_snapshot = deepcopy(target_version_obj.period_config_snapshot)
                            elif len(calendar_inputs_by_shift) > 1:
                                period_config_snapshot = build_multi_shift_period_config_snapshot(
                                    institution_id=int(active_inst_id),
                                    academic_year_id=int(selected_calendar_year_id),
                                    calendar_status=str(calendar_source_status),
                                    shift_calendars={
                                        shift: {
                                            "teaching_slots": calendar.teaching_slots,
                                            "blocked_intervals": calendar.blocked_intervals,
                                        }
                                        for shift, calendar in calendar_inputs_by_shift.items()
                                    },
                                )
                            else:
                                period_config_snapshot = build_period_config_snapshot(
                                    institution_id=int(active_inst_id),
                                    academic_year_id=int(selected_calendar_year_id),
                                    shift_code=str(selected_calendar_shift or "REGULAR"),
                                    calendar_status=str(calendar_source_status),
                                    teaching_slots=time_slots,
                                    blocked_intervals=blocked_calendar_intervals,
                                )
                            new_version_constraint_snapshot = (
                                {
                                    "approved_policy_sha256": approved_policy_snapshot.policy_sha256,
                                    "approved_policy_provenance": approved_policy_snapshot.provenance,
                                    "institution_id": active_inst_id,
                                    "academic_year_id": approved_policy_snapshot.academic_year_id,
                                    "policy_execution_inputs_v1": build_policy_execution_inputs_snapshot(
                                        approved_policy_sha256=approved_policy_snapshot.policy_sha256,
                                        relief_source_manifest=topic_coverage.get("relief_source_manifest") or [],
                                    ),
                                }
                                if approved_policy_snapshot is not None else {}
                            )
                            new_ver = TimetableVersion(
                                institution_id=active_inst_id,
                                # JSON columns serialize Python None as JSON null, which
                                # is still SQL NOT NULL and prematurely activates the
                                # immutable-snapshot trigger. Use SQL NULL until all
                                # persisted evidence is ready for one final binding.
                                period_config_snapshot=null(),
                                constraint_config_snapshot=null(),
                                academic_year_id=(
                                    approved_policy_snapshot.academic_year_id
                                    if approved_policy_snapshot is not None
                                    else int(next((row.academic_year_id for row in section_db_map.values()
                                                  if row.academic_year_id is not None), 1))
                                ),
                                version_label=next_v_label,
                                source="WIZARD",
                                valid_from=date.today(),
                                is_current=False,
                                solver_run_id=run_rec.id,
                                notes=(
                                    f"{ROOM_PENDING_PROFILE}: {sec_note}"
                                    if room_pending_mode
                                    else (f"AI Generated: {sec_note}" if is_current_val else f"Draft Scoped Solve: {sec_note}")
                                )
                            )
                            if room_pending_mode:
                                new_version_constraint_snapshot["acceptance_profile"] = ROOM_PENDING_PROFILE
                            if provisional_class_coverage_mode:
                                new_version_constraint_snapshot.update({
                                    "acceptance_profile": "PROVISIONAL_CLASS_COVERAGE_ONLY",
                                    "provisional_class_coverage": True,
                                    "class_coverage_acceptance_profile": "PROVISIONAL_CLASS_COVERAGE_ONLY",
                                    "academic_policy_status": "UNVERIFIED",
                                    "staffing_status": "UNVERIFIED",
                                    "publishable": False,
                                    "provisional_use_known_faculty": provisional_use_known_faculty,
                                    "provisional_persist_known_faculty": provisional_persist_known_faculty,
                                })
                            from app.services.wizard_generation_provenance import add_wizard_generation_provenance
                            new_version_constraint_snapshot = add_wizard_generation_provenance(
                                new_version_constraint_snapshot,
                                result.get("solver_diagnostics"),
                            )
                            db_session.add(new_ver)
                            await db_session.flush()
                            db_version_id = new_ver.id
                            # The version is now addressable. Hold the output
                            # lock before cloning or inserting any generated rows.
                            await lock_timetable_output_version(
                                db_session,
                                institution_id=int(active_inst_id),
                                version_id=int(db_version_id),
                            )
                            from app.services.wizard_generation_provenance import (
                                MASTER_DATA_SNAPSHOT_KEY,
                                append_master_data_snapshot_history,
                                build_master_data_snapshot,
                            )
                            solver_diagnostics = result.get("solver_diagnostics")
                            reproducibility = (
                                solver_diagnostics.get("reproducibility", {})
                                if isinstance(solver_diagnostics, dict) else {}
                            )
                            master_data_snapshot = build_master_data_snapshot(
                                solver_source_snapshot,
                                job_id=durable_job_id,
                                version_id=int(new_ver.id),
                                solver_certificate_sha256=(
                                    reproducibility.get("input_snapshot_sha256")
                                    if isinstance(reproducibility, dict) else None
                                ),
                                source_revision=(
                                    os.environ.get("TIMETABLE_SOLVER_SOURCE_REVISION")
                                    or os.environ.get("GIT_COMMIT")
                                    or None
                                ),
                            )
                            constraint_snapshot = dict(new_version_constraint_snapshot or {})
                            constraint_snapshot[MASTER_DATA_SNAPSHOT_KEY] = master_data_snapshot
                            new_version_constraint_snapshot = append_master_data_snapshot_history(
                                constraint_snapshot,
                                master_data_snapshot,
                            )
                            if isinstance(solver_diagnostics, dict):
                                solver_diagnostics[MASTER_DATA_SNAPSHOT_KEY] = master_data_snapshot

                            if is_incremental and target_version_obj:
                                copy_q = await db_session.execute(
                                    select(TimetableEntry)
                                    .options(selectinload(TimetableEntry.faculty_assignments))
                                    .where(
                                        TimetableEntry.timetable_version_id == target_version_obj.id,
                                        TimetableEntry.section_id.notin_(
                                            [section_db_map[sn].id for sn in req.sections if sn in section_db_map]
                                        )
                                    )
                                )
                                cloned_fac_links = []
                                for old_ent in copy_q.scalars().all():
                                    cloned_entry = TimetableEntry(
                                        timetable_version_id=db_version_id,
                                        section_id=old_ent.section_id,
                                        subject_id=old_ent.subject_id,
                                        room_id=old_ent.room_id,
                                        time_slot_id=old_ent.time_slot_id,
                                        entry_type=old_ent.entry_type,
                                        span_periods=old_ent.span_periods,
                                        raw_subject_text=old_ent.raw_subject_text,
                                        raw_room_text=old_ent.raw_room_text,
                                        faculty_ids=old_ent.faculty_ids
                                    )
                                    db_session.add(cloned_entry)
                                    await db_session.flush()

                                    for old_fa in (old_ent.faculty_assignments or []):
                                        cloned_fac_links.append(
                                            TimetableEntryFaculty(
                                                timetable_entry_id=cloned_entry.id,
                                                faculty_id=old_fa.faculty_id,
                                                role_type=old_fa.role_type or "LEAD"
                                            )
                                        )
                                if cloned_fac_links:
                                    db_session.add_all(cloned_fac_links)
                                    await db_session.flush()

                        sec_res = await db_session.execute(
                            select(Section).where(Section.institution_id == active_inst_id)
                        )
                        sec_map = {str(s.name): s.id for s in sec_res.scalars().all()}

                        # Persist candidate coordinates against the exact
                        # academic-year/shift calendar. Legacy TimeSlot rows
                        # are intentionally not reused by day/period alone:
                        # two shifts can share coordinates but have different
                        # clock intervals.
                        from app.services.version_calendar_slots import ensure_version_calendar_time_slots

                        scoped_ts_maps = {}
                        for shift, calendar in calendar_inputs_by_shift.items():
                            scoped_ts_maps[shift] = await ensure_version_calendar_time_slots(
                                db_session,
                                institution_id=int(active_inst_id),
                                academic_year_id=int(selected_calendar_year_id),
                                shift_code=str(shift),
                                teaching_slots=calendar.teaching_slots,
                            )
                        ts_map = _index_version_slot_ids_by_shift(scoped_ts_maps)

                        sub_res = await db_session.execute(
                            select(Subject).where(Subject.institution_id == active_inst_id)
                        )
                        sub_map: Dict[str, Any] = {}
                        for s in sub_res.scalars().all():
                            if s.code:
                                sid = int(s.id)
                                c_raw = str(s.code).strip()
                                c_up = c_raw.upper()
                                sub_map[c_raw] = sid
                                sub_map[c_up] = sid
                                sub_map["".join(ch for ch in c_up if ch.isalnum())] = sid
                                if s.name:
                                    s_n = str(s.name).strip()
                                    sub_map[s_n] = sid
                                    sub_map[s_n.upper()] = sid
                                    sub_map["".join(ch for ch in s_n.upper() if ch.isalnum())] = sid
                                if getattr(s, "full_name", None):
                                    s_fn = str(s.full_name).strip()
                                    sub_map[s_fn] = sid
                                    sub_map[s_fn.upper()] = sid
                                    sub_map["".join(ch for ch in s_fn.upper() if ch.isalnum())] = sid
                                if "22SL" in c_up or "SELF LEARNING" in str(s.name or "").upper():
                                    sub_map["SL"] = sid
                                    sub_map["SL_EL"] = sid
                                    sub_map["SL/EL"] = sid
                                    sub_map["SELF LEARNING"] = sid
                                if "22LB" in c_up or "LIBRARY" in str(s.name or "").upper():
                                    sub_map["LIB"] = sid
                                    sub_map["LIBRARY"] = sid
                                if "22CN" in c_up or "COUNSELLING" in str(s.name or "").upper():
                                    sub_map["COUNSELLING"] = sid
                                    sub_map["MENTORING"] = sid
                                if "22MH" in c_up or "MINOR" in str(s.name or "").upper() or "HONOR" in str(s.name or "").upper():
                                    sub_map["MINORS"] = sid
                                    sub_map["HONORS"] = sid
                                    sub_map["MINORHONOR"] = sid
                                    sub_map["MINORS/HONORS"] = sid

                        room_res = await db_session.execute(
                            select(Room).where(Room.institution_id == active_inst_id)
                        )
                        room_map: Dict[str, int] = {}
                        for r in room_res.scalars().all():
                            if not r.code:
                                continue
                            r_id = int(r.id)
                            c_str = str(r.code).strip()
                            c_upper = c_str.upper()
                            c_clean = "".join(ch for ch in c_upper if ch.isalnum())
                            room_map[c_str] = r_id
                            room_map[c_upper] = r_id
                            room_map[c_clean] = r_id
                            
                            # Prefix normalization (619 <-> NB619)
                            if not c_upper.startswith("NB") and not c_upper.startswith("AFTF") and not c_upper.startswith("LIB"):
                                room_map[f"NB{c_str}"] = r_id
                                room_map[f"NB{c_upper}"] = r_id
                                room_map[f"NB-{c_str}"] = r_id
                                room_map[f"NB-{c_upper}"] = r_id
                            elif c_upper.startswith("NB"):
                                without_nb = c_upper[2:].lstrip("-").strip()
                                room_map[without_nb] = r_id
                                room_map["".join(ch for ch in without_nb if ch.isalnum())] = r_id
                                
                            # Alias mapping
                            if r.aliases:
                                alias_list = r.aliases
                                if isinstance(alias_list, str):
                                    try:
                                        alias_list = json.loads(alias_list)
                                    except Exception:
                                        alias_list = [alias_list]
                                if isinstance(alias_list, list):
                                    for a in alias_list:
                                        if a:
                                            a_str = str(a).strip()
                                            room_map[a_str] = r_id
                                            room_map[a_str.upper()] = r_id
                                            room_map["".join(ch for ch in a_str.upper() if ch.isalnum())] = r_id

                        for k in ("VIRTUAL", "VIRTUAL_LIBRARY", "VIRTUAL_ROOM"):
                            if k in room_map:
                                room_map["VIRTUAL"] = room_map[k]
                                room_map["VIRTUAL_LIBRARY"] = room_map[k]

                        fac_res = await db_session.execute(
                            select(Faculty).where(Faculty.institution_id == active_inst_id)
                        )
                        fac_map: Dict[str, Any] = {}
                        fac_map_clean: Dict[str, Any] = {}
                        for f in fac_res.scalars().all():
                            if f.name:
                                fac_map[f.name.upper().strip()] = f.id
                                clean_fn = "".join(c for c in f.name.upper() if c.isalnum())
                                fac_map_clean[clean_fn] = f.id

                        co_fac_map: Dict[Tuple[str, str], List[str]] = {}
                        for sn, s_list in sec_db_subjects.items():
                            for itm in s_list:
                                sc_item = itm.get("subject_code")
                                cf_list = itm.get("co_faculty") or []
                                if sc_item and cf_list:
                                    sc_code_str = str(sc_item).strip()
                                    co_fac_map[(sn.strip(), sc_code_str)] = cf_list
                                    co_fac_map[(sn.strip().upper(), sc_code_str.upper())] = cf_list

                        entry_fac_pairs = []

                        for e in result.get("entries", []):
                            s_name = e.get("section")
                            sec_id = sec_map.get(s_name)
                            day = e.get("day")
                            period = e.get("period")
                            entry_shift = section_shift_codes_by_name.get(str(s_name), "REGULAR")
                            ts_id = (
                                ts_map.get((entry_shift, str(day or "").strip().upper()[:3], int(period)))
                                if period is not None else None
                            )

                            if not sec_id or not ts_id:
                                raise ValueError("Database mapping missing for candidate section or time slot; rollback required")

                            if sec_id and ts_id:
                                sub_code = e.get("subject_code") or e.get("subjectCode") or e.get("subject")
                                sub_name = e.get("subject_name") or e.get("subjectName") or e.get("subject") or sub_code
                                room_code = None if room_pending_mode else e.get("room")
                                cf_candidates = co_fac_map.get((str(s_name).strip(), str(sub_code).strip())) or co_fac_map.get((str(s_name).strip().upper(), str(sub_code).strip().upper())) or []
                                fac_names = _persisted_candidate_faculty_names(
                                    e,
                                    [] if provisional_class_coverage_mode and not provisional_persist_known_faculty else cf_candidates,
                                    provisional_class_coverage_mode and not provisional_persist_known_faculty,
                                )

                                matched_ids = []
                                for fn in fac_names:
                                    norm_fn = "".join(c for c in fn.upper() if c.isalnum())
                                    if fn.upper() in fac_map:
                                        candidate_id = fac_map[fn.upper()]
                                        if candidate_id not in matched_ids:
                                            matched_ids.append(candidate_id)
                                    elif norm_fn in fac_map_clean:
                                        candidate_id = fac_map_clean[norm_fn]
                                        if candidate_id not in matched_ids:
                                            matched_ids.append(candidate_id)

                                sub_clean = (sub_code or "").split("(")[0].strip().upper()
                                sub_clean_alnum = "".join(ch for ch in sub_clean if ch.isalnum())
                                sub_name_clean = (sub_name or "").split("(")[0].strip().upper()
                                sub_name_alnum = "".join(ch for ch in sub_name_clean if ch.isalnum())
                                matched_sub_id = (
                                    sub_map.get(sub_code)
                                    or sub_map.get(str(sub_code).strip().upper())
                                    or sub_map.get(sub_clean)
                                    or sub_map.get(sub_clean_alnum)
                                    or sub_map.get(sub_name)
                                    or sub_map.get(str(sub_name).strip().upper())
                                    or sub_map.get(sub_name_clean)
                                    or sub_map.get(sub_name_alnum)
                                )

                                clean_rc = "".join(ch for ch in str(room_code or "").upper() if ch.isalnum())
                                matched_room_id = None if room_pending_mode else (
                                    room_map.get(room_code)
                                    or room_map.get(str(room_code or "").strip())
                                    or room_map.get(str(room_code or "").strip().upper())
                                    or room_map.get(clean_rc)
                                )

                                is_entry_sync = bool(e.get("is_global_sync") or e.get("is_joint") or e.get("isGlobalSync"))
                                entry_row = TimetableEntry(
                                    timetable_version_id=db_version_id,
                                    section_id=sec_id,
                                    subject_id=matched_sub_id,
                                    room_id=matched_room_id,
                                    time_slot_id=ts_id,
                                    entry_type=e.get("entry_type") or e.get("subjectType") or e.get("type") or "L",
                                    span_periods=e.get("span_periods") or e.get("spanPeriods") or 1,
                                    raw_subject_text=sub_code,
                                    raw_room_text=room_code,
                                    faculty_ids=matched_ids if matched_ids else None,
                                    is_global_sync=is_entry_sync
                                )
                                entry_fac_pairs.append((entry_row, matched_ids, s_name, sub_code, room_code, e))

                        # Strict Authorized Combined Cohort Check:
                        # Set is_global_sync = True ONLY when is_authorized_combined_cohort confirms it.
                        if entry_fac_pairs:
                            rs_slots: Dict[Any, List[Any]] = defaultdict(list)
                            for item in entry_fac_pairs:
                                er = item[0]
                                r_val = getattr(er, "room_id", None)
                                ts_val = getattr(er, "time_slot_id", None)
                                if r_val is not None and ts_val is not None:
                                    slot_key = (int(r_val), int(ts_val))
                                    rs_slots[slot_key].append(item)

                            for (r_id, ts_id), items in rs_slots.items():
                                if len(items) > 1:
                                    for i in range(len(items)):
                                        for j in range(i + 1, len(items)):
                                            item_a, item_b = items[i], items[j]
                                            er_a, er_b = item_a[0], item_b[0]
                                            sec_a, sec_b = item_a[2], item_b[2]
                                            sub_a, sub_b = item_a[3], item_b[3]
                                            rm = item_a[4]
                                            if is_authorized_combined_cohort(sec_a, sec_b, sub_a, sub_b, room=rm):
                                                er_a.is_global_sync = True
                                                er_b.is_global_sync = True

                            entry_fac_pairs.sort(
                                key=lambda pair: (
                                    int(getattr(pair[0], "section_id", 0) or 0),
                                    int(getattr(pair[0], "time_slot_id", 0) or 0)
                                )
                            )
                            entries_to_add = [pair[0] for pair in entry_fac_pairs]

                            # Explicit Database Parity & Equivalence Gate (P1-10):
                            # Confirm persisted rows match in-memory candidate count and canonical attributes 1:1.
                            candidate_entries_list = result.get("entries", [])
                            if len(entries_to_add) != len(candidate_entries_list):
                                raise ValueError(
                                    f"Database parity mismatch: Candidate entries ({len(candidate_entries_list)}) "
                                    f"!= Persisted rows ({len(entries_to_add)}). Rollback enforced."
                                )

                            ctx_inst_id = current_institution_id()
                            req_inst_id = getattr(req, "institution_id", None)
                            bind = getattr(db_session, "bind", None)
                            dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
                            if ctx_inst_id is not None:
                                if req_inst_id is not None and ctx_inst_id != int(req_inst_id):
                                    raise ValueError(
                                        f"Tenant security violation: Request institution_id ({req_inst_id}) does not match authenticated context ({ctx_inst_id})."
                                    )
                                expected_inst_id = ctx_inst_id
                            else:
                                if dialect_name == "postgresql":
                                    raise ValueError("Tenant security violation: Unauthenticated requests cannot supply or override institution_id on PostgreSQL.")
                                expected_inst_id = req_inst_id or 1

                            for er, matched_ids, sec_name, sub_code, room_code, cand_e in entry_fac_pairs:
                                sec_val = getattr(er, "section_id", None)
                                sub_val = getattr(er, "subject_id", None)
                                ts_val = getattr(er, "time_slot_id", None)
                                if sec_val is None or sub_val is None or ts_val is None:
                                    raise ValueError(
                                        f"Database parity invalid row: Missing mandatory key (section_id={sec_val}, subject_id={sub_val}, time_slot_id={ts_val}) for {sec_name} - {sub_code}. Rollback enforced."
                                    )
                                # Fieldwise Parity checks:
                                expected_type = cand_e.get("entry_type") or cand_e.get("subjectType") or cand_e.get("type") or "L"
                                if getattr(er, "entry_type", None) != expected_type:
                                    raise ValueError(
                                        f"Database parity entry_type mismatch: expected {expected_type}, got {getattr(er, 'entry_type', None)} for {sec_name} - {sub_code}."
                                    )
                                expected_span = cand_e.get("span_periods") or cand_e.get("spanPeriods") or 1
                                if getattr(er, "span_periods", None) != expected_span:
                                    raise ValueError(
                                        f"Database parity span_periods mismatch: expected {expected_span}, got {getattr(er, 'span_periods', None)} for {sec_name} - {sub_code}."
                                    )
                                er_fids = getattr(er, "faculty_ids", None)
                                exp_fids = matched_ids if matched_ids else None
                                if er_fids != exp_fids:
                                    raise ValueError(
                                        f"Database parity faculty_ids mismatch for {sec_name} - {sub_code}."
                                    )
                                er_inst = getattr(er, "institution_id", None)
                                if er_inst is not None and er_inst != expected_inst_id:
                                    raise ValueError(
                                        f"Database parity tenant mismatch: Expected institution_id {expected_inst_id}, got {er_inst}. Rollback enforced."
                                    )

                            db_session.add_all(entries_to_add)
                            await db_session.flush()

                            if provisional_class_coverage_mode:
                                # This is a roomless class-placement sidecar, not a
                                # canonical TeachingSession snapshot. It uses the
                                # existing version JSON column and binds source
                                # section-subject IDs to flushed row IDs.
                                from app.services.roomless_class_placement_contract import (
                                    build_roomless_class_placement_snapshot,
                                )
                                placement_snapshot = build_roomless_class_placement_snapshot(
                                    [(entry_row, candidate) for entry_row, _, _, _, _, candidate in entry_fac_pairs],
                                    allow_faculty_assignments=provisional_persist_known_faculty,
                                )
                                version_row = (await db_session.execute(
                                    select(TimetableVersion).where(
                                        TimetableVersion.id == db_version_id,
                                        TimetableVersion.institution_id == active_inst_id,
                                    ).with_for_update()
                                )).scalar_one_or_none()
                                if version_row is None:
                                    raise ValueError("roomless placement version disappeared before snapshot binding")
                                config_snapshot = dict(new_version_constraint_snapshot or {})
                                if config_snapshot.get("provisional_class_coverage") is not True:
                                    raise ValueError("roomless placement snapshot requires provisional class-coverage version")
                                config_snapshot["roomless_class_placement_snapshot_v1"] = placement_snapshot
                                new_version_constraint_snapshot = config_snapshot

                            fac_link_rows = []
                            for entry_row, matched_ids, _, _, _, _ in entry_fac_pairs:
                                for idx_fid, fid in enumerate(matched_ids):
                                    fac_link_rows.append(
                                        TimetableEntryFaculty(
                                            timetable_entry_id=entry_row.id,
                                            faculty_id=fid,
                                            role_type=_entry_faculty_role(idx_fid)
                                        )
                                    )
                            if fac_link_rows:
                                db_session.add_all(fac_link_rows)
                                await db_session.flush()

                        # Bind the exact persisted artifact, separately from
                        # solver-source inputs and the incremental pre-solve
                        # baseline. Entry/link triggers share this version lock
                        # with publication to prevent hash/check races.
                        from app.services.timetable_output_integrity import (
                            TIMETABLE_OUTPUT_SNAPSHOT_KEY,
                            build_timetable_output_snapshot,
                        )
                        persisted_version = (await db_session.execute(
                            select(TimetableVersion).where(
                                TimetableVersion.id == db_version_id,
                                TimetableVersion.institution_id == active_inst_id,
                            )
                        )).scalar_one_or_none()
                        if persisted_version is None:
                            raise ValueError("generated timetable version disappeared before output snapshot binding")
                        output_snapshot = await build_timetable_output_snapshot(
                            db_session,
                            institution_id=int(active_inst_id),
                            version_id=int(db_version_id),
                        )
                        version_config_snapshot = dict(persisted_version.constraint_config_snapshot or {})
                        version_config_snapshot[TIMETABLE_OUTPUT_SNAPSHOT_KEY] = output_snapshot
                        if not (is_incremental and target_version_obj and not branch_new):
                            version_config_snapshot.update(new_version_constraint_snapshot or {})
                            stored_guard_state = (await db_session.execute(
                                text("""
                                    SELECT is_current,
                                           period_config_snapshot IS NOT NULL AS has_period_snapshot,
                                           constraint_config_snapshot IS NOT NULL AS has_constraint_snapshot
                                    FROM timetable_versions
                                    WHERE id = :version_id AND institution_id = :institution_id
                                """),
                                {"version_id": int(persisted_version.id), "institution_id": int(active_inst_id)},
                            )).mappings().one()
                            if (stored_guard_state["is_current"]
                                    or stored_guard_state["has_period_snapshot"]
                                    or stored_guard_state["has_constraint_snapshot"]):
                                raise ValueError(
                                    "New timetable draft already has immutable snapshot state before final binding "
                                    f"(version_id={persisted_version.id}, guard_state={dict(stored_guard_state)})."
                                )
                            persisted_version.period_config_snapshot = period_config_snapshot
                        persisted_version.constraint_config_snapshot = version_config_snapshot
                        await db_session.flush()

                        if should_demote and is_current_val:
                            await db_session.execute(
                                update(TimetableVersion)
                                .where(
                                    TimetableVersion.institution_id == active_inst_id,
                                    TimetableVersion.academic_year_id == selected_calendar_year_id,
                                    TimetableVersion.id != db_version_id,
                                )
                                .values(is_current=False)
                            )
                            persisted_version.is_current = True
                            await db_session.flush()

                        if durable_job_id:
                            from datetime import datetime, timezone
                            from app.models.solve_job import SolveJob, SolveJobEvent
                            p06_job = (await db_session.execute(select(SolveJob).where(
                                SolveJob.id == durable_job_id,
                                SolveJob.institution_id == active_inst_id,
                            ).with_for_update())).scalar_one_or_none()
                            if p06_job is None:
                                raise HTTPException(status_code=409, detail="Durable solve job disappeared before commit")
                            from app.services.durable_solve_jobs import assert_current_attempt
                            assert_current_attempt(p06_job, durable_job_attempt,
                                                   allowed_states={"running", "candidate", "validating"})
                            if p06_job.cancel_requested:
                                raise HTTPException(status_code=409, detail="Durable solve job was cancelled before commit")
                            terminal_status = "published" if is_current_val else "draft"
                            p06_job.status = terminal_status
                            p06_job.solver_run_id = run_rec.id
                            p06_job.committed_version_id = db_version_id
                            # Keep the full acceptance response contract in the
                            # same transaction as the version and terminal job
                            # state. The worker sees this terminal row after
                            # return and must not replace it with a lossy summary.
                            p06_job.outcome_json = _durable_wizard_outcome(
                                result=result,
                                matrix=candidate_matrix,
                                room_pending=room_pending_mode,
                                publication_status="PUBLISHED" if is_current_val else "DRAFT",
                                version_id=int(db_version_id),
                                candidate_entries_count=len(all_candidate_slots),
                                persisted_entry_count=len(entries_list),
                                academic_policy_status=("UNVERIFIED" if provisional_class_coverage_mode else "APPROVED"),
                                staffing_status=("UNVERIFIED" if provisional_class_coverage_mode else "ASSESSED"),
                                staffing_findings=staffing_findings,
                                provisional_class_coverage=provisional_class_coverage_mode,
                            )
                            p06_job.completed_at = datetime.now(timezone.utc)
                            p06_job.lease_expires_at = None
                            p06_job.event_sequence += 1
                            p06_job.updated_at = datetime.now(timezone.utc)
                            db_session.add(SolveJobEvent(
                                institution_id=int(active_inst_id), job_id=durable_job_id,
                                sequence=p06_job.event_sequence, event_type=terminal_status,
                                status=terminal_status,
                                payload={"version_id": db_version_id, "solver_run_id": run_rec.id,
                                         "publication_status": p06_job.outcome_json["publication_status"]},
                                created_at=datetime.now(timezone.utc),
                            ))
                        await db_session.commit()
                        persistence_status = "COMMITTED"
                        persisted_entry_count = len(entries_list)

                        exec_synthesis = ExecutiveTimetableSynthesizer.synthesize_report(
                            version_id=db_version_id,
                            sections=req.sections,
                            slots=all_candidate_slots,
                            agent_votes=all_agent_votes,
                            conflict_report=c_report,
                            runtime_seconds=elapsed,
                            laya_hints_count=len(warm_start_hints) if warm_start_hints else 0
                        )

                        if exec_synthesis and run_rec:
                            run_rec.scope_json = {
                                "scope": req.year_level or "WIZARD_SECTIONS",
                                "executive_synthesis": exec_synthesis
                            }
                            await db_session.commit()

                # Invalidate Redis cache for this version
                try:
                    from app.core.redis_cache import RedisCacheManager
                    await RedisCacheManager.invalidate_version_cache(
                        db_version_id, institution_id=int(active_inst_id)
                    )
                except Exception as ex_rc:
                    logger.warning("[Wizard Solve] Redis Cache Invalidation Notice: %s", ex_rc)

        except Exception as ex:
            from app.services.advisory_lock_manager import RetryableVersionLockTimeout
            if isinstance(ex, RetryableVersionLockTimeout):
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "VERSION_LOCK_TIMEOUT",
                        "message": "The timetable version is being changed by another request. Retry shortly.",
                    },
                ) from ex
            if (
                isinstance(ex, HTTPException)
                and isinstance(ex.detail, dict)
                and ex.detail.get("code") in {
                    "INCREMENTAL_TARGET_MISSING",
                    "INCREMENTAL_TARGET_PUBLISHED",
                    "VERSION_LOCK_TIMEOUT",
                }
            ):
                # Preserve the retryable conflict response instead of turning
                # it into a generic persistence warning in the success body.
                raise
            logger.error("[Wizard Solve] DB Save Warning: %s", ex, exc_info=True)
            if persistence_status == "COMMITTED":
                # Summary/cache enrichment is optional and happens after the
                # timetable transaction. Do not claim that committed data rolled back.
                response_warnings.append("Timetable committed; optional post-commit processing failed.")
            else:
                db_version_id = None
                is_current_val = False
                persisted_entry_count = 0
                persistence_error = (
                    "Timetable storage failed; no saved version is confirmed."
                    if persistence_status == "FAILED" else
                    "Candidate validation could not complete; no candidate changes were committed."
                )
                response_warnings.append(persistence_error)

    try:
        from app.observability import record_validation_agents_and_persistence, verify_database_readback_parity

        record_validation_agents_and_persistence(
            result=result,
            candidate_matrix=candidate_matrix,
            all_agent_votes=all_agent_votes,
            all_candidate_slots=all_candidate_slots,
            is_validated=is_validated,
            unanimous=unanimous,
            persistence_status=persistence_status,
            persistence_error=persistence_error,
            db_version_id=db_version_id,
            persisted_entry_count=persisted_entry_count,
            is_current_val=is_current_val,
            provisional_class_coverage_mode=provisional_class_coverage_mode,
            room_pending_mode=room_pending_mode,
        )
    except Exception:
        pass

    version_sec_timestamps: Dict[str, str] = {}
    locked_sections_info: List[Dict[str, Any]] = []
    ver_created_at_val = None
    ver_updated_at_val = None
    ver_label_val = None

    if db_version_id:
        try:
            async with async_session_factory() as db_session:
                await _safe_set_tenant_session(db_session, active_inst_id)
                sec_ts_q = await db_session.execute(
                    select(
                        Section.name,
                        func.count(TimetableEntry.id),
                        func.min(TimetableEntry.created_at)
                    )
                    .join(Section, TimetableEntry.section_id == Section.id)
                    .where(TimetableEntry.timetable_version_id == db_version_id)
                    .group_by(Section.name)
                    .order_by(Section.name)
                )
                for sn, cnt, s_min in sec_ts_q.all():
                    clean_sn = str(sn).strip()
                    t_ist = format_indian_12h(s_min)
                    if t_ist:
                        version_sec_timestamps[clean_sn] = t_ist
                    if clean_sn in locked_sections:
                        locked_sections_info.append({
                            "name": clean_sn,
                            "slots": cnt,
                            "slots_count": cnt,
                            "created_at_ist": t_ist,
                            "status": "LOCKED"
                        })

                t_ver_obj = await db_session.get(TimetableVersion, db_version_id)
                if t_ver_obj:
                    ver_created_at_val = t_ver_obj.created_at
                    ver_updated_at_val = t_ver_obj.updated_at
                    ver_label_val = t_ver_obj.version_label
                try:
                    from app.observability import verify_database_readback_parity

                    await verify_database_readback_parity(
                        db_session=db_session,
                        institution_id=active_inst_id,
                        db_version_id=db_version_id,
                        all_candidate_slots=all_candidate_slots,
                        locked_sections=locked_sections,
                        room_pending_mode=room_pending_mode,
                    )
                except Exception:
                    pass
        except Exception as ex_ts:
            logger.warning("[Wizard Solve] Section Timestamps Read Warning: %s", ex_ts)

    total_version_secs = len(locked_sections) + len(req.sections)
    if provisional_class_coverage_mode and persistence_status == "COMMITTED":
        msg = (
            "All required live-source class periods were saved as a provisional draft. "
            "Room placement is outside this acceptance; academic policy and staffing remain unverified."
        )
        response_warnings.extend([
            "Class coverage is measured against the selected live section-subject L/T/P source rows only.",
            "Policy-derived additions and combined-cohort instructions were not applied or approved.",
            (
            "Exact source leads and mapped practical support are persisted and constrained; missing staff, "
            "formal availability, workload caps, and academic approval remain unverified."
                if provisional_persist_known_faculty
                else "Only exact source lead-faculty mappings were hard constrained; missing mappings, availability, "
                "co-faculty roles, and workload remain unverified."
                if provisional_use_known_faculty
                else "Faculty assignment, availability, and workload were excluded; review staffing_findings separately."
            ),
            "This provisional draft cannot be published until approved policy, staffing, and full validation are completed.",
        ])
    elif room_pending_mode and persistence_status == "COMMITTED":
        msg = (
            "All required class periods were saved as a room-pending draft. "
            "Physical room validation is deferred; this version cannot be published until rooms are assigned."
        )
        response_warnings.append(
            "HC-01, HC-05, HC-06, and P02-GPU-ROOMS were deferred and are not passed; assign physical rooms and run full validation before publication."
        )
    elif persistence_error:
        msg = persistence_error
    elif persistence_status == "COMMITTED" and is_ok:
        msg = f"Validated timetable saved as {'published' if is_current_val else 'draft'} ({len(req.sections)} section(s) scheduled, {len(locked_sections)} existing section(s) protected)."
    elif not has_entries and is_ok:
        msg = "Solver returned no timetable entries; no version was saved or published."
    elif result.get("status") == "PARTIAL":
        scheduled_secs_count = len({e.get("section") or e.get("section_id") for e in result.get("entries", []) if e.get("section") or e.get("section_id")})
        msg = f"⚠ Partial Timetable Generated: {scheduled_secs_count}/{len(req.sections)} sections scheduled ({len(result.get('entries', []))} slots). Some sections encountered constraint bottlenecks."
    elif result.get("status") == "UNKNOWN":
        msg = f"Solver returned UNKNOWN within the {calc_timeout}s limit; no timetable was saved. This does not prove infeasibility."
    elif result.get("status") == "INFEASIBLE":
        msg = "Solver proved the modeled instance infeasible; no timetable was saved."
    else:
        msg = f"Solver returned {result.get('status', 'UNKNOWN')}; no timetable was saved."

    excel_filename = (
        f"VFSTR_ACSE_TIMETABLE_AI_V{db_version_id}_{int(time.time())}.xlsx"
        if db_version_id and not room_pending_mode else None
    )

    actual_entries_count = len(result.get("entries", [])) if result.get("entries") is not None else result.get("entries_count", 0)

    # P04 remains intentionally unavailable on this legacy persistence path.
    # Surface the exact contract gaps so a saved legacy timetable is never
    # mistaken for a digest-verified canonical recurring schedule.
    from app.services.wizard_session_contract_diagnostic import wizard_session_contract_diagnostic
    session_contract_diagnostic = wizard_session_contract_diagnostic()

    logger.info(
        "[Wizard Solve] Request completed: status=%s, runtime=%.2fs, entries=%d, version_id=%s, locked_sections=%d, msg=%s",
        result.get("status"), elapsed, actual_entries_count, db_version_id, len(locked_sections), msg
    )

    response_entries = result.get("entries", [])
    if provisional_class_coverage_mode and not provisional_persist_known_faculty:
        # Exact known leads may constrain CP-SAT and the conflict checker, but
        # a roomless class-coverage draft is not an assignment record. Do not
        # expose solver-only staff labels as if staffing had been persisted.
        response_entries = [dict(entry) for entry in response_entries]
        for entry in response_entries:
            for key in (
                "faculty", "faculty_name", "facultyName", "facultyNames",
                "faculty_ids", "facultyIds", "co_faculty",
            ):
                entry.pop(key, None)

    return WizardGenerationResponse(
        status=(
            "FAILED" if persistence_error or (is_ok and not has_entries)
            else "PROVISIONAL_CLASS_COVERAGE_ONLY" if provisional_class_coverage_mode and persistence_status == "COMMITTED"
            else ROOM_PENDING_PROFILE if room_pending_mode and persistence_status == "COMMITTED"
            else result["status"]
        ),
        solver_status=raw_solver_status,
        validation_status=(
            "CLASS_COVERAGE_ONLY" if provisional_class_coverage_mode and persistence_status == "COMMITTED"
            else "ROOM_PENDING" if room_pending_mode and persistence_status == "COMMITTED"
            else "VALIDATED" if is_validated
            else "FAILED" if persistence_error else "NOT_EVALUATED"
        ),
        publication_status=("PUBLISHED" if is_current_val else "DRAFT") if persistence_status == "COMMITTED" else ("FAILED" if persistence_error else "NOT_APPLICABLE"),
        room_assignment_status="OUT_OF_SCOPE" if provisional_class_coverage_mode else "PENDING" if room_pending_mode else "ASSIGNED",
        class_coverage_status=(
            "COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND" if result.get("is_complete") else "INCOMPLETE"
        ) if provisional_class_coverage_mode else (
            "COMPLETE" if result.get("is_complete") else "INCOMPLETE"
        ) if room_pending_mode else None,
        academic_policy_status=("UNVERIFIED" if provisional_class_coverage_mode else "APPROVED") if room_pending_mode else None,
        staffing_status=("UNVERIFIED" if provisional_class_coverage_mode else "ASSESSED") if room_pending_mode else None,
        staffing_findings=staffing_findings if provisional_class_coverage_mode else [],
        persistence_status=persistence_status,
        persistence_error=persistence_error,
        **session_contract_diagnostic,
        warnings=response_warnings,
        runtime_seconds=elapsed,
        entries_count=persisted_entry_count,
        candidate_entries_count=len(all_candidate_slots) if all_candidate_slots else len(entries_list),
        hard_violations=result.get("hard_violations", 0),
        hard_conflict_free=bool(is_validated and int(result.get("conflict_checker_hard_violations") or 0) == 0 and int(result.get("hard_veto_agent_findings") or 0) == 0),
        demand_complete=bool(result.get("is_complete", is_ok and result.get("unscheduled_demand", 0) == 0)),
        hard_constraint_violations=result.get("hard_constraint_violations"),
        conflict_checker_hard_violations=result.get("conflict_checker_hard_violations"),
        solver_reported_issue_count=result.get("solver_reported_issue_count"),
        solver_non_demand_findings=result.get("solver_non_demand_findings"),
        failed_solver_stages=result.get("failed_solver_stages", result.get("failed_stages")),
        hard_veto_agent_findings=result.get("hard_veto_agent_findings"),
        demand_integrity_violations=result.get("demand_integrity_violations"),
        soft_violations=result.get("soft_violations", 0),
        unscheduled_demand=result.get("unscheduled_demand", 0),
        completion_rate=result.get("completion_rate", 100.0),
        is_complete=bool(result.get("is_complete", is_ok and result.get("unscheduled_demand", 0) == 0)),
        demand_report=result.get("demand_report"),
        demand_stage_trace=result.get("demand_stage_trace"),
        message=msg,
        version_id=db_version_id,
        version_label=ver_label_val or (f"V{db_version_id}" if db_version_id else None),
        generation_mode="incremental" if is_incremental else "fresh",
        locked_sections_count=len(locked_sections),
        locked_sections=sorted(list(locked_sections)),
        locked_sections_info=locked_sections_info,
        newly_scheduled_sections=req.sections if persistence_status == "COMMITTED" else [],
        total_version_sections=total_version_secs if persistence_status == "COMMITTED" else 0,
        warm_start_hints_count=len(warm_start_hints) if warm_start_hints else 0,
        warm_start_hints_source=warm_start_hints_source,
        laya_hints_count=len(warm_start_hints) if warm_start_hints else 0,
        candidate_assignment_periods=result.get("candidate_assignment_periods"),
        valid_demand_covered_periods=result.get("valid_demand_covered_periods"),
        excess_assignment_periods=result.get("excess_assignment_periods"),
        unmapped_assignment_periods=result.get("unmapped_assignment_periods"),
        duplicate_assignment_periods=result.get("duplicate_assignment_periods"),
        persisted_entry_count=persisted_entry_count,
        constraint_matrix=candidate_matrix,
        solver_diagnostics=result.get("solver_diagnostics"),
        created_at_ist=format_indian_12h(now_ist()),
        version_created_at_ist=format_indian_12h(ver_created_at_val) if db_version_id else None,
        version_updated_at_ist=format_indian_12h(ver_updated_at_val) if db_version_id else None,
        section_timestamps=version_sec_timestamps,
        agent_audit={
            "critiques_count": sum(v.violations_detected for v in all_agent_votes) if all_agent_votes else 0,
            "hard_vetoes": sum(1 for v in all_agent_votes if v.vote == "REJECT" and v.has_veto_power),
            "finding_count": sum(v.violations_detected for v in all_agent_votes) if all_agent_votes else result.get("hard_violations", 0),
            "rejecting_agents_count": sum(1 for v in all_agent_votes if v.vote == "REJECT"),
            "vetoing_agents_count": sum(1 for v in all_agent_votes if v.vote == "REJECT" and v.has_veto_power),
            "status": (ROOM_PENDING_PROFILE if room_pending_mode and persistence_status == "COMMITTED" else
                       "NOT_EVALUATED" if not all_agent_votes else
                       "APPROVED" if (is_validated and unanimous) else
                       "CONDITIONAL_APPROVE" if is_validated else "REJECTED"),
            "agents_passed": passed_agents,
            "total_agents": 7,
            "consensus": (
                ROOM_PENDING_PROFILE if room_pending_mode and persistence_status == "COMMITTED"
                else "NOT_EVALUATED" if not all_agent_votes
                else "UNANIMOUS" if unanimous
                else ("MAJORITY" if passed_agents >= 5 else "SPLIT")
            ),
            "votes": [
                {
                    "agent": v.agent_name,
                    "vote": v.vote,
                    "violations": v.violations_detected,
                    "rationale": v.rationale
                }
                for v in all_agent_votes
            ] if all_agent_votes else []
        },
        excel_file_name=excel_filename,
        executive_synthesis=exec_synthesis,
        entries=(
            without_synthetic_rooms(
                response_entries,
                room_assignment_status="OUT_OF_SCOPE" if provisional_class_coverage_mode else "PENDING",
            )
            if room_pending_mode else response_entries
        )
    )
