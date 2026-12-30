"""Authenticated polling, replay, cancel, and bounded retry for durable solve jobs."""
import asyncio
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.core.auth import require_roles
from app.core.database import ensure_websocket_auth, get_db
from app.models.solve_job import SolveJob
from app.models.section import Section
from app.models.campus import SectionProfile
from app.schemas.solve import ScopedSolverRequest
from app.services.institution_service import InstitutionService
from app.services.durable_solve_jobs import (
    ACTIVE_STATES, TERMINAL_STATES, create_job, dispatch_job, ensure_job_dispatched, events_after, get_job, job_payload,
    find_idempotent_job, request_cancel, retry_job,
)

router = APIRouter()


def _institution_id(db: AsyncSession) -> int:
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution context is required")
    return institution_id


def _readiness_conflict(report) -> Optional[dict[str, Any]]:
    """Return a stable, targetable conflict body when the existing gate is closed."""
    gate_status = str(getattr(report, "gate_status", "") or "UNKNOWN").upper()
    if gate_status == "READY":
        return None
    blockers = list(getattr(report, "blockers", None) or [])
    return {
        "code": "INSTITUTION_READINESS_BLOCKED",
        "message": "Timetable generation is blocked until institution readiness is READY.",
        "gate_status": gate_status,
        "institution_id": getattr(report, "institution_id", None),
        "academic_year_id": getattr(report, "academic_year_id", None),
        "shift_code": getattr(report, "shift_code", None),
        "readiness_score": getattr(report, "readiness_score", None),
        "blockers": blockers,
        "warnings": list(getattr(report, "warnings", None) or []),
        "remediation_target": "/institutions/{institution_id}/readiness",
    }


async def _require_wizard_readiness(db: AsyncSession, institution_id: int, req) -> None:
    """Enforce the institution's current readiness gate for the selected wizard scope."""
    requested_names = [str(name).strip() for name in (getattr(req, "sections", None) or []) if str(name).strip()]
    requested_ids = list(getattr(req, "section_ids", None) or [])
    if requested_names and requested_ids:
        raise HTTPException(status_code=422, detail={
            "code": "READINESS_SCOPE_SELECTOR_CONFLICT",
            "message": "Provide section IDs or section names, not both.",
            "remediation_target": "/sections",
        })
    if not requested_names and not requested_ids:
        raise HTTPException(status_code=422, detail={
            "code": "READINESS_SCOPE_EMPTY",
            "message": "Select at least one active section before timetable generation.",
            "remediation_target": "/sections",
        })

    from sqlalchemy import select

    section_query = select(Section).where(
        Section.institution_id == institution_id,
        Section.is_active.is_(True),
    )
    if requested_ids:
        if any(type(section_id) is not int or section_id < 1 for section_id in requested_ids):
            raise HTTPException(status_code=422, detail={
                "code": "READINESS_SCOPE_SECTION_IDS_INVALID",
                "message": "Section IDs must be positive integers.",
                "remediation_target": "/sections",
            })
        sections = (await db.execute(section_query.where(Section.id.in_(requested_ids)))).scalars().all()
        found_ids = {int(section.id) for section in sections}
        missing_ids = sorted(set(requested_ids) - found_ids)
        if missing_ids:
            raise HTTPException(status_code=422, detail={
                "code": "READINESS_SCOPE_SECTION_IDS_INVALID",
                "message": "Readiness can only be checked for active sections in this institution.",
                "section_ids": missing_ids,
                "remediation_target": "/sections",
            })
        sections_by_id = {int(section.id): section for section in sections}
        selected_sections = [sections_by_id[section_id] for section_id in requested_ids]
    else:
        sections = (await db.execute(section_query.where(Section.name.in_(requested_names)))).scalars().all()
        sections_by_name: dict[str, list[Section]] = {}
        for section in sections:
            sections_by_name.setdefault(str(section.name), []).append(section)
        missing = sorted(set(requested_names) - set(sections_by_name))
        if missing:
            raise HTTPException(status_code=422, detail={
                "code": "READINESS_SCOPE_SECTIONS_INVALID",
                "message": "Readiness can only be checked for active sections in this institution.",
                "sections": missing,
                "remediation_target": "/sections",
            })

        ambiguous = sorted(name for name in set(requested_names) if len(sections_by_name[name]) != 1)
        if ambiguous:
            raise HTTPException(status_code=422, detail={
                "code": "READINESS_SCOPE_SECTIONS_AMBIGUOUS",
                "message": "Selected section names must resolve to exactly one active section in this institution.",
                "sections": ambiguous,
                "remediation_target": "/sections",
            })
        selected_sections = [sections_by_name[name][0] for name in requested_names]
    year_ids = {int(section.academic_year_id) for section in selected_sections if section.academic_year_id is not None}
    if len(year_ids) > 1:
        raise HTTPException(status_code=422, detail={
            "code": "READINESS_SCOPE_MULTIPLE_ACADEMIC_YEARS",
            "message": "Generate one academic year per timetable run.",
            "academic_year_ids": sorted(year_ids),
            "remediation_target": "/institutions/{institution_id}/academic-years",
        })

    from app.services.solver_scope import load_configured_shift_codes, resolve_section_shifts

    profile_rows = (await db.execute(
        select(SectionProfile).where(
            SectionProfile.institution_id == institution_id,
            SectionProfile.section_id.in_([int(section.id) for section in selected_sections]),
        )
    )).scalars().all()
    academic_year_id = next(iter(year_ids), None)
    resolved_shifts, invalid_profiles, unresolved_sections, duplicate_section_ids, normalized_configured = (
        resolve_section_shifts(selected_sections, profile_rows, ())
    )
    if duplicate_section_ids:
        raise HTTPException(status_code=409, detail={
            "code": "DUPLICATE_SECTION_SHIFT_PROFILE",
            "message": "A section has more than one shift profile.",
            "section_id": duplicate_section_ids[0],
            "remediation_target": "/configure",
        })
    if not invalid_profiles and unresolved_sections:
        configured_shift_codes = await load_configured_shift_codes(db, institution_id, academic_year_id)
        resolved_shifts, invalid_profiles, unresolved_sections, duplicate_section_ids, normalized_configured = (
            resolve_section_shifts(selected_sections, profile_rows, configured_shift_codes)
        )
    if invalid_profiles or unresolved_sections:
        detail_message = (
            "Every selected section must have an explicit shift profile before timetable generation can be queued."
            if invalid_profiles or len(normalized_configured) > 1
            else (
                "No active calendar shift is configured for the selected academic period. "
                "Configure a calendar shift and assign section shift profiles before timetable generation can be queued."
            )
        )
        raise HTTPException(status_code=409, detail={
            "code": "SECTION_SHIFT_REQUIRED",
            "message": detail_message,
            "invalid_profiles": invalid_profiles,
            "sections_requiring_shift_profiles": unresolved_sections,
            "configured_shift_codes": sorted(normalized_configured),
            "remediation_target": "/configure",
        })
    shift_codes = set(resolved_shifts.values())

    async def evaluate_shift(shift_code: str):
        try:
            return await InstitutionService.evaluate_readiness(
                db,
                institution_id,
                academic_year_id=academic_year_id,
                shift_code=shift_code,
            )
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=503, detail={
                "code": "INSTITUTION_READINESS_UNAVAILABLE",
                "message": "Readiness could not be verified for every selected shift, so timetable generation was not queued.",
                "shift_code": shift_code,
                "remediation_target": "/institutions/{institution_id}/readiness",
            }) from exc

    if len(shift_codes) > 1:
        # Evaluate every selected shift so the caller sees the real blockers
        # for each academic-year calendar. These individual reports do not
        # certify that shared rooms/faculty remain feasible when clock ranges
        # overlap across shifts. Keep mixed-shift job submission fail-closed
        # until the joint solver/readiness acceptance path proves that case.
        reports = []
        for shift_code in sorted(shift_codes):
            reports.append(await evaluate_shift(shift_code))
        readiness_by_shift = {
            str(report.shift_code or "REGULAR").strip().upper(): {
                "gate_status": str(report.gate_status or "UNKNOWN").upper(),
                "readiness_score": report.readiness_score,
                "usable_weekly_slots": report.usable_weekly_slots,
                "blockers": list(report.blockers or []),
                "warnings": list(report.warnings or []),
            }
            for report in reports
        }
        blockers = [
            f"[{shift}] {message}"
            for shift, detail in readiness_by_shift.items()
            for message in detail["blockers"]
        ]
        warnings = [
            f"[{shift}] {message}"
            for shift, detail in readiness_by_shift.items()
            for message in detail["warnings"]
        ]
        if any(detail["gate_status"] != "READY" for detail in readiness_by_shift.values()):
            raise HTTPException(status_code=409, detail={
                "code": "INSTITUTION_READINESS_BLOCKED",
                "message": "At least one selected shift is not ready for timetable generation.",
                "gate_status": "BLOCKED_UNSAT" if any(
                    detail["gate_status"] == "BLOCKED_UNSAT"
                    for detail in readiness_by_shift.values()
                ) else "NEEDS_CONFIGURATION",
                "institution_id": institution_id,
                "academic_year_id": academic_year_id,
                "shift_codes": sorted(shift_codes),
                "readiness_by_shift": readiness_by_shift,
                "blockers": blockers,
                "warnings": warnings,
                "remediation_target": "/institutions/{institution_id}/readiness",
            })

        # Readiness certifies that each selected calendar/configuration is
        # individually usable. Joint shared-resource feasibility is enforced
        # by the shift-aware solver and the independent final ConflictChecker;
        # it must not be inferred from (or block on) independent readiness
        # reports alone.
        return

    shift_code = next(iter(shift_codes))
    try:
        report = await evaluate_shift(shift_code)
    except HTTPException:
        raise

    conflict = _readiness_conflict(report)
    if conflict is not None:
        raise HTTPException(status_code=409, detail=conflict)


async def _require_default_readiness(db: AsyncSession, institution_id: int) -> None:
    """Gate legacy solver submissions against the institution's current default scope."""
    try:
        report = await InstitutionService.evaluate_readiness(db, institution_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail={
            "code": "INSTITUTION_READINESS_UNAVAILABLE",
            "message": "Readiness could not be verified, so timetable generation was not queued.",
            "remediation_target": "/institutions/{institution_id}/readiness",
        }) from exc
    conflict = _readiness_conflict(report)
    if conflict is not None:
        raise HTTPException(status_code=409, detail=conflict)


async def _require_solve_config_readiness(db: AsyncSession, institution_id: int, config) -> None:
    """Gate generic solve jobs against their explicitly selected year/shift."""
    async def validate_solver_scope() -> None:
        scope = getattr(config, "scope", "ALL")

        from sqlalchemy.orm import selectinload
        from app.models.section_subject import SectionSubject
        from app.services.solver_scope import (
            load_configured_shift_codes,
            resolve_section_shifts,
            select_sections_for_solver_scope,
        )

        stmt = select(Section).where(
            Section.institution_id == institution_id,
            Section.is_active.is_(True),
        )
        if academic_year_id is not None:
            stmt = stmt.where(Section.academic_year_id == int(academic_year_id))
        sections = list((await db.execute(stmt)).scalars().all())
        selected_shift = str(shift_code or "").strip().upper()
        if selected_shift and sections:
            profiles = list((await db.execute(
                select(SectionProfile).where(
                    SectionProfile.institution_id == institution_id,
                    SectionProfile.section_id.in_([int(section.id) for section in sections]),
                )
            )).scalars().all())
            resolved_shifts, invalid_profiles, unresolved_sections, duplicate_section_ids, _ = (
                resolve_section_shifts(sections, profiles, ())
            )
            if duplicate_section_ids:
                raise HTTPException(status_code=409, detail={
                    "code": "DUPLICATE_SECTION_SHIFT_PROFILE",
                    "message": "A section has more than one shift profile.",
                    "section_id": duplicate_section_ids[0],
                    "remediation_target": "/configure",
                })
            if not invalid_profiles and unresolved_sections:
                configured_shift_codes = await load_configured_shift_codes(
                    db, institution_id, int(academic_year_id) if academic_year_id is not None else None,
                )
                resolved_shifts, invalid_profiles, unresolved_sections, duplicate_section_ids, _ = (
                    resolve_section_shifts(sections, profiles, configured_shift_codes)
                )
            if invalid_profiles:
                raise HTTPException(status_code=409, detail={
                    "code": "SECTION_SHIFT_REQUIRED",
                    "message": "Every section profile must specify a non-empty shift code.",
                    "invalid_profiles": invalid_profiles,
                    "remediation_target": "/configure",
                })
            sections = [
                section for section in sections
                if resolved_shifts.get(int(section.id)) == selected_shift
            ]

        selected = select_sections_for_solver_scope(sections, scope)
        if not selected:
            raise HTTPException(status_code=422, detail={
                "code": "SOLVE_SCOPE_EMPTY",
                "message": "The selected generic-solver scope does not contain any active sections in the selected academic year and shift.",
                "remediation_target": "/sections",
            })

        section_ids = {int(section.id) for section in selected}
        assignments = list((await db.execute(
            select(SectionSubject).options(selectinload(SectionSubject.subject)).where(
                SectionSubject.institution_id == institution_id,
                SectionSubject.section_id.in_(section_ids),
            )
        )).scalars().all())
        from app.services.assignment_demand_validation import invalid_assignment_demand_components
        invalid_assignments = []
        for row in assignments:
            invalid_components = invalid_assignment_demand_components(row)
            if invalid_components:
                invalid_assignments.append({
                    "assignment_id": int(row.id),
                    "invalid_components": invalid_components,
                })
        if invalid_assignments:
            raise HTTPException(status_code=409, detail={
                "code": "SOLVE_SCOPE_INVALID_DEMAND",
                "message": "Persisted curriculum demand is invalid; correct it before starting a solve.",
                "assignments": invalid_assignments,
            })
        assigned_section_ids = {
            int(row.section_id) for row in assignments
            if (
                any(int(getattr(row, field, 0) or 0) > 0 for field in (
                    "lecture_slots_needed", "tutorial_slots_needed", "lab_slots_needed",
                ))
                or bool(re.search(
                    r"\b(?:IDP|INTERDISCIPLINARY|INTER-DEPARTMENTAL)\b",
                    str(getattr(getattr(row, "subject", None), "code", "")).upper(),
                ))
            )
        }
        missing_curriculum = sorted(
            str(getattr(section, "name", section.id))
            for section in selected if int(section.id) not in assigned_section_ids
        )
        if missing_curriculum:
            raise HTTPException(status_code=409, detail={
                "code": "SOLVE_SCOPE_CURRICULUM_MISSING",
                "message": "Every selected section must have persisted curriculum demand before timetable generation.",
                "sections": missing_curriculum,
                "remediation_target": "/sections/assignments",
            })

    academic_year_id = getattr(config, "academic_year_id", None)
    shift_code = getattr(config, "shift_code", None)
    if academic_year_id is None and shift_code is None:
        raise HTTPException(status_code=422, detail={
            "code": "SOLVE_SCOPE_REQUIRED",
            "message": "Select an academic year and shift before starting a timetable solve.",
            "remediation_target": "/schedule",
        })
    if academic_year_id is None or not str(shift_code or "").strip():
        raise HTTPException(status_code=422, detail={
            "code": "SOLVE_SCOPE_INCOMPLETE",
            "message": "Select both an academic year and a shift before starting a solve.",
            "remediation_target": "/schedule",
        })
    normalized_shift = str(shift_code).strip().upper()
    try:
        report = await InstitutionService.evaluate_readiness(
            db,
            institution_id,
            academic_year_id=int(academic_year_id),
            shift_code=normalized_shift,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail={
            "code": "INSTITUTION_READINESS_UNAVAILABLE",
            "message": "Readiness could not be verified for the selected academic year and shift, so timetable generation was not queued.",
            "academic_year_id": int(academic_year_id),
            "shift_code": normalized_shift,
            "remediation_target": "/institutions/{institution_id}/readiness",
        }) from exc
    conflict = _readiness_conflict(report)
    if conflict is not None:
        raise HTTPException(status_code=409, detail=conflict)
    await validate_solver_scope()


async def enqueue_wizard_job(
    req,
    db: AsyncSession,
    idempotency_key: str,
    *,
    trace_mode: Optional[str] = None,
    request_id: Optional[str] = None,
) -> dict:
    institution_id = _institution_id(db)
    payload = req.model_dump(mode="json")
    # Tenant identity is always from authenticated membership, never request data.
    payload["institution_id"] = institution_id
    existing = await find_idempotent_job(
        db, institution_id=institution_id, request_kind="wizard",
        request_snapshot=payload, idempotency_key=idempotency_key,
    )
    if existing is None:
        try:
            await _require_wizard_readiness(db, institution_id, req)
        except HTTPException:
            # Another identical request may have created the durable job while
            # readiness was being evaluated. Idempotent replay wins that race.
            existing = await find_idempotent_job(
                db, institution_id=institution_id, request_kind="wizard",
                request_snapshot=payload, idempotency_key=idempotency_key,
            )
            if existing is None:
                raise
    job, created = await create_job(
        db, institution_id=institution_id, request_kind="wizard",
        request_snapshot=payload, idempotency_key=idempotency_key,
    )

    trace_token = None
    trace_sess = None
    try:
        from app.observability import (
            TraceMode,
            current_trace_session,
            reset_trace_session,
            resolve_requested_trace_mode,
            sanitize_trace_data,
            set_trace_session,
            start_trace_session,
        )

        trace_sess = current_trace_session()
        if trace_sess is None:
            resolved_mode = resolve_requested_trace_mode(trace_mode)
            if resolved_mode != TraceMode.OFF:
                trace_sess = start_trace_session(
                    mode=resolved_mode,
                    institution_id=institution_id,
                    durable_job_id=str(job.id),
                    request_id=request_id,
                )
                trace_token = set_trace_session(trace_sess)
        if trace_sess is not None:
            trace_sess.update_header(institution_id=institution_id, durable_job_id=str(job.id))
            trace_sess.sanitized_request = sanitize_trace_data(payload)
            trace_sess.durable_job_events.append({
                "stage": "enqueue",
                "job_id": str(job.id),
                "created": created,
                "status": str(job.status),
                "source_sha256": str(job.source_sha256),
                "request_sha256": str(job.input_sha256),
            })
            trace_sess.mark_capability(
                "CAP-SYS-04",
                invoked=True,
                completed=True,
                output_produced=True,
                runtime_caller="app.api.v1.solve_jobs.enqueue_wizard_job",
                output_summary=f"job_id={job.id}, created={created}",
            )
            trace_sess.emit(
                "INPUT_LOADED",
                phase="api_request",
                component="solve_jobs.enqueue_wizard_job",
                function="enqueue_wizard_job",
                entity_ids={"institution_id": institution_id, "durable_job_id": str(job.id)},
                metadata={"created": created, "job_status": str(job.status)},
            )
    except Exception:
        trace_sess = None

    try:
        job, dispatch_error = await ensure_job_dispatched(
            db, institution_id, str(job.id), sender=dispatch_job,
        )
    finally:
        if trace_token is not None:
            from app.observability import reset_trace_session
            reset_trace_session(trace_token)

    result = job_payload(job)
    result["created"] = created
    result["dispatch_warning"] = dispatch_error
    if trace_sess is not None:
        result["trace_id"] = trace_sess.trace_id
        result["trace_artifact_dir"] = trace_sess.header.output_dir
        trace_sess.sanitized_response = trace_sess.sanitized_response or {
            "enqueue_status": result.get("status"),
            "job_id": result.get("job_id"),
            "dispatch_warning": dispatch_error,
        }
    return result


async def enqueue_solve_config(config, db: AsyncSession, idempotency_key: str) -> dict:
    institution_id = _institution_id(db)
    payload = config.model_dump(mode="json") if hasattr(config, "model_dump") else dict(config)
    job, created = await create_job(
        db, institution_id=institution_id, request_kind="solve_config",
        request_snapshot=payload, idempotency_key=idempotency_key,
    )
    job, warning = await ensure_job_dispatched(
        db, institution_id, str(job.id), sender=dispatch_job,
    )
    result = job_payload(job)
    result["created"] = created
    result["dispatch_warning"] = warning
    return result


async def enqueue_solve_config_with_readiness(
    config, db: AsyncSession, idempotency_key: str,
) -> dict:
    """Replay an existing request before consulting mutable readiness state."""
    institution_id = _institution_id(db)
    payload = config.model_dump(mode="json") if hasattr(config, "model_dump") else dict(config)
    existing = await find_idempotent_job(
        db, institution_id=institution_id, request_kind="solve_config",
        request_snapshot=payload, idempotency_key=idempotency_key,
    )
    if existing is None:
        try:
            await _require_solve_config_readiness(db, institution_id, config)
        except HTTPException:
            existing = await find_idempotent_job(
                db, institution_id=institution_id, request_kind="solve_config",
                request_snapshot=payload, idempotency_key=idempotency_key,
            )
            if existing is None:
                raise
    return await enqueue_solve_config(config, db, idempotency_key)


@router.post("", status_code=202)
async def enqueue_solve_job(
    config: ScopedSolverRequest,
    db: AsyncSession = Depends(get_db),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
):
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(status_code=422, detail="Idempotency-Key header is required")
    return await enqueue_solve_config_with_readiness(config, db, idempotency_key.strip())


def _recent_job_payload(job: SolveJob, now: datetime) -> dict[str, Any]:
    """Expose only operational status fields, never request or solver payloads."""
    if job.status in TERMINAL_STATES:
        dispatch_status = "SUBMITTED" if job.dispatch_sent_at else "TERMINATED"
    elif job.dispatch_lease_expires_at and job.dispatch_lease_expires_at.replace(
        tzinfo=job.dispatch_lease_expires_at.tzinfo or timezone.utc,
    ) > now:
        dispatch_status = "PUBLISHING"
    elif job.dispatch_sent_at and job.status == "queued":
        dispatch_status = "SUBMITTED_WAITING_FOR_WORKER"
    elif job.dispatch_sent_at:
        dispatch_status = "SUBMITTED"
    elif job.dispatch_error == "DISPATCH_RETRIES_EXHAUSTED":
        dispatch_status = "RETRY_EXHAUSTED"
    elif job.dispatch_attempts:
        dispatch_status = "RETRY_SCHEDULED"
    else:
        dispatch_status = "PENDING"
    return {
        "run_id": job.id,
        "request_kind": job.request_kind,
        "status": job.status,
        "dispatch_status": dispatch_status,
        "dispatch_error": job.dispatch_error,
        "event_sequence": job.event_sequence,
        "attempt_count": job.attempt_count,
        "max_attempts": job.max_attempts,
        "solver_run_id": job.solver_run_id,
        "committed_version_id": job.committed_version_id,
        "created_at": job.created_at.isoformat(),
        "updated_at": job.updated_at.isoformat(),
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }


@router.get("/recent")
async def list_recent_solve_jobs(
    limit: int = Query(8, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    """List active jobs first, then recent completed jobs in the authenticated tenant."""
    institution_id = _institution_id(db)
    active_statuses = tuple(sorted(ACTIVE_STATES))
    summary_fields = (
        SolveJob.id, SolveJob.request_kind, SolveJob.status, SolveJob.dispatch_sent_at,
        SolveJob.dispatch_lease_expires_at, SolveJob.dispatch_error, SolveJob.dispatch_attempts,
        SolveJob.event_sequence, SolveJob.attempt_count, SolveJob.max_attempts,
        SolveJob.solver_run_id, SolveJob.committed_version_id, SolveJob.created_at,
        SolveJob.updated_at, SolveJob.started_at, SolveJob.completed_at,
    )
    active_result = await db.execute(
        select(SolveJob).options(load_only(*summary_fields))
        .where(SolveJob.institution_id == institution_id, SolveJob.status.in_(active_statuses))
        .order_by(SolveJob.created_at.desc(), SolveJob.id.desc())
        .limit(limit + 1)
    )
    active = list(active_result.scalars().all())
    has_more = len(active) > limit
    items = active[:limit]
    if len(items) < limit:
        terminal_result = await db.execute(
            select(SolveJob).options(load_only(*summary_fields))
            .where(SolveJob.institution_id == institution_id, SolveJob.status.not_in(active_statuses))
            .order_by(SolveJob.created_at.desc(), SolveJob.id.desc())
            .limit(limit - len(items) + 1)
        )
        terminal = list(terminal_result.scalars().all())
        remaining = limit - len(items)
        has_more = has_more or len(terminal) > remaining
        items.extend(terminal[:remaining])
    now = datetime.now(timezone.utc)
    return {
        "items": [_recent_job_payload(job, now) for job in items],
        "returned": len(items),
        "has_more": has_more,
        "as_of": now.isoformat(),
    }


@router.get("/{job_id}")
async def read_solve_job(
    job_id: str,
    after_sequence: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    institution_id = _institution_id(db)
    job = await get_job(db, institution_id, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Solve job not found")
    job, dispatch_warning = await ensure_job_dispatched(
        db, institution_id, job_id, sender=dispatch_job,
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Solve job not found")
    events = await events_after(db, institution_id, job_id, after_sequence)
    return {
        **job_payload(job),
        "dispatch_warning": dispatch_warning,
        "events": [{"sequence": e.sequence, "type": e.event_type, "status": e.status,
                    "payload": e.payload, "created_at": e.created_at.isoformat()} for e in events],
        "next_sequence": events[-1].sequence if events else after_sequence,
    }


@router.post("/{job_id}/cancel")
async def cancel_solve_job(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    job = await request_cancel(db, _institution_id(db), job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Solve job not found")
    return job_payload(job)


@router.post("/{job_id}/retry", status_code=202)
async def retry_solve_job(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    institution_id = _institution_id(db)
    job = await retry_job(db, institution_id, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Solve job not found")
    job, warning = await ensure_job_dispatched(
        db, institution_id, str(job.id), sender=dispatch_job,
    )
    result = job_payload(job)
    result["dispatch_warning"] = warning
    return result


@router.websocket("/{job_id}/stream")
async def stream_solve_job(websocket: WebSocket, job_id: str, after_sequence: int = 0):
    user = getattr(websocket.state, "authenticated_user", None)
    if not isinstance(user, dict) or type(user.get("institution_id")) is not int:
        await websocket.close(code=4401, reason="Authentication required")
        return
    institution_id = user["institution_id"]
    from app.core.database import AsyncSessionLocal
    async with AsyncSessionLocal() as db:
        db.info["institution_id"] = institution_id
        if await get_job(db, institution_id, job_id) is None:
            await websocket.close(code=4404)
            return
    await websocket.accept(subprotocol="vfstr-auth")
    cursor = max(0, after_sequence)
    poll_tick = 0
    try:
        while True:
            if poll_tick % 10 == 0:
                await ensure_websocket_auth(websocket)
            poll_tick += 1

            serialized_events: list[str] = []
            terminal_payload: str | None = None
            async with AsyncSessionLocal() as db:
                db.info["institution_id"] = institution_id
                job = await get_job(db, institution_id, job_id)
                if job is None:
                    job_missing = True
                else:
                    job_missing = False
                    job, dispatch_warning = await ensure_job_dispatched(
                        db, institution_id, job_id, sender=dispatch_job,
                    )
                    if job is None:
                        job_missing = True
                    else:
                        events = await events_after(db, institution_id, job_id, cursor)
                        for event in events:
                            serialized_events.append(json.dumps({
                                "sequence": event.sequence, "type": event.event_type,
                                "status": event.status, "payload": event.payload,
                                "created_at": event.created_at.isoformat(),
                            }, default=str))
                            cursor = event.sequence
                        if job.status in {"draft", "published", "what_if_complete", "failed", "cancelled"} and not events:
                            terminal_payload = json.dumps({
                                "type": "terminal", "status": job.status,
                                "sequence": job.event_sequence,
                                "run_id": job.id,
                                "dispatch_warning": dispatch_warning,
                            })

            # Always send over WebSocket AFTER exiting AsyncSessionLocal() so
            # slow network I/O never holds a DB session or row lock open.
            if job_missing:
                await websocket.close(code=4404)
                return
            for msg in serialized_events:
                await websocket.send_text(msg)
            if terminal_payload is not None:
                await websocket.send_text(terminal_payload)
                return
            await asyncio.sleep(0.5)
    except WebSocketDisconnect:
        return
    except HTTPException:
        return
