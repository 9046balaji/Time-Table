"""Tenant-scoped durable solve lifecycle primitives (P06).

This module deliberately owns job status/event persistence separately from the
solver implementation. Redis/Celery delivery is only a wake-up mechanism; the
database row and monotonically sequenced events are the replayable authority.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.solve_job import SolveJob, SolveJobEvent

TERMINAL_STATES = {"draft", "published", "what_if_complete", "failed", "cancelled"}
ACTIVE_STATES = {"queued", "running", "candidate", "validating"}
ALLOWED_TRANSITIONS = {
    "queued": {"running", "cancelled", "failed"},
    "running": {"candidate", "validating", "draft", "published", "what_if_complete", "failed", "cancelled"},
    "candidate": {"validating", "failed", "cancelled"},
    "validating": {"draft", "published", "what_if_complete", "failed", "cancelled"},
    "failed": {"queued"},
    "draft": set(), "published": set(), "what_if_complete": set(), "cancelled": set(),
}
MAX_JOB_ATTEMPTS = 3
JOB_LEASE_SECONDS = 900
MAX_DISPATCH_ATTEMPTS = 5
# Longer than Celery/Kombu's bounded broker publication retries so a second
# API poll does not race a sender that is still resolving an outage.
DISPATCH_LEASE_SECONDS = 300
DISPATCH_CONFIRMATION_SECONDS = 900


def canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                        allow_nan=False, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(value: datetime) -> datetime:
    """Normalize SQLite's naive timezone round-trips and PostgreSQL aware values."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def assert_current_attempt(job: SolveJob, expected_attempt_count: Optional[int], *,
                           allowed_states: Optional[set[str]] = None) -> None:
    """Fail closed when a worker's captured attempt no longer owns the job."""
    if expected_attempt_count is None or job.attempt_count != expected_attempt_count:
        raise HTTPException(status_code=409, detail="Stale solve worker attempt")
    if allowed_states is not None and job.status not in allowed_states:
        raise HTTPException(status_code=409, detail="Solve worker attempt is no longer active")


def _json_value(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(k): _json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


async def tenant_source_fingerprint(db: AsyncSession, institution_id: int) -> str:
    """Hash relevant tenant master/config/policy rows without exposing them in the API.

    The snapshot is intentionally bounded. A large tenant must use a purpose-built
    versioned source snapshot instead of silently hashing an incomplete prefix.
    """
    from app.models.academic_policy import AcademicPolicyEvent, AcademicPolicyVersion
    from app.models.academic_year import AcademicYear
    from app.models.combined_cohort import CombinedCohort
    from app.models.constraint_definition import ConstraintDefinition
    from app.models.faculty import Faculty
    from app.models.institution import Institution
    from app.models.institution_config import (
        InstitutionConstraintConfig, InstitutionPeriodConfig, InstitutionalMandatorySession,
    )
    from app.models.room import Room
    from app.models.section import Section
    from app.models.section_subject import SectionSubject
    from app.models.subject import Subject
    from app.models.time_slot import TimeSlot

    models = (
        AcademicYear, Section, Subject, Faculty, Room, SectionSubject, CombinedCohort, TimeSlot,
        ConstraintDefinition,
        InstitutionConstraintConfig, InstitutionPeriodConfig, InstitutionalMandatorySession,
        AcademicPolicyVersion, AcademicPolicyEvent,
        Institution,
    )
    material: Dict[str, Any] = {}
    total = 0
    for model in models:
        if model is Institution:
            # Institution is the root tenant row, so its own PK carries the
            # identity. Its calendar defaults (timezone, weekdays, period
            # duration and day bounds) affect solver inputs and must be bound
            # to the queued solve just like TimeSlot rows.
            rows = (await db.execute(select(model).where(model.id == institution_id))).scalars().all()
        else:
            if not hasattr(model, "institution_id"):
                continue
            rows = (await db.execute(select(model).where(model.institution_id == institution_id))).scalars().all()
        total += len(rows)
        if total > 20000:
            raise HTTPException(status_code=413, detail="Tenant source snapshot exceeds the P06 hashing limit")
        columns = [attr.key for attr in model.__mapper__.column_attrs]
        material[model.__tablename__] = [
            {key: _json_value(getattr(row, key)) for key in columns}
            for row in sorted(rows, key=lambda item: str(getattr(item, "id", "")))
        ]
    return canonical_hash(material)


async def approved_policy_references(db: AsyncSession, institution_id: int) -> list[dict]:
    """Capture approved policy ledger heads as evidence references, not compilation proof."""
    from app.models.academic_policy import AcademicPolicyEvent, AcademicPolicyVersion

    versions = (await db.execute(select(AcademicPolicyVersion).where(
        AcademicPolicyVersion.institution_id == institution_id
    ).order_by(AcademicPolicyVersion.id))).scalars().all()
    events = (await db.execute(select(AcademicPolicyEvent).where(
        AcademicPolicyEvent.institution_id == institution_id
    ).order_by(AcademicPolicyEvent.policy_version_id, AcademicPolicyEvent.sequence))).scalars().all()
    latest = {}
    for event in events:
        latest[event.policy_version_id] = event.action
    return [
        {"policy_version_id": int(version.id), "academic_year_id": int(version.academic_year_id),
         "topic": version.topic, "content_hash": version.content_hash,
         "last_ledger_action": latest.get(version.id, "PROPOSED")}
        for version in versions if latest.get(version.id) == "APPROVED"
    ]


def _event(db: AsyncSession, job: SolveJob, event_type: str, payload: Optional[dict] = None) -> None:
    job.event_sequence += 1
    job.updated_at = _now()
    db.add(SolveJobEvent(
        institution_id=job.institution_id, job_id=job.id, sequence=job.event_sequence,
        event_type=event_type, status=job.status,
        payload=_json_value(payload or {}), created_at=_now(),
    ))


async def create_job(
    db: AsyncSession,
    *, institution_id: int,
    request_kind: str,
    request_snapshot: dict,
    idempotency_key: str,
    max_attempts: int = MAX_JOB_ATTEMPTS,
) -> Tuple[SolveJob, bool]:
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution context is required")
    if request_kind not in {"wizard", "solve_config", "what_if"}:
        raise HTTPException(status_code=422, detail="Unsupported solve request kind")
    if not idempotency_key or len(idempotency_key) > 128:
        raise HTTPException(status_code=422, detail="A valid Idempotency-Key is required")
    if not 1 <= max_attempts <= 5:
        raise HTTPException(status_code=422, detail="max_attempts must be between 1 and 5")

    request_hash = canonical_hash(request_snapshot)
    existing = await find_idempotent_job(
        db, institution_id=institution_id, request_kind=request_kind,
        request_snapshot=request_snapshot, idempotency_key=idempotency_key,
    )
    if existing is not None:
        return existing, False

    policy_refs = await approved_policy_references(db, institution_id)
    policy_hash = canonical_hash(policy_refs)
    source_hash = await tenant_source_fingerprint(db, institution_id)

    now = _now()
    job = SolveJob(
        id=str(uuid.uuid4()), institution_id=institution_id, request_kind=request_kind,
        idempotency_key=idempotency_key, status="queued", request_snapshot=_json_value(request_snapshot),
        input_sha256=request_hash, policy_snapshot=policy_refs, policy_sha256=policy_hash,
        source_sha256=source_hash, policy_snapshot_status="CAPTURED_NOT_COMPILED",
        event_sequence=0, attempt_count=0, max_attempts=max_attempts,
        dispatch_attempts=0, dispatch_next_at=now,
        cancel_requested=False, created_at=now, updated_at=now,
    )
    db.add(job)
    await db.flush()
    _event(db, job, "queued", {"request_kind": request_kind, "policy_snapshot_status": job.policy_snapshot_status})
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        # A concurrent request with the same key may have won the unique race.
        existing = (await db.execute(select(SolveJob).where(
            SolveJob.institution_id == institution_id,
            SolveJob.idempotency_key == idempotency_key,
        ))).scalar_one_or_none()
        if (existing is None or existing.request_kind != request_kind
                or existing.input_sha256 != request_hash):
            raise
        return existing, False
    return job, True


async def find_idempotent_job(
    db: AsyncSession,
    *,
    institution_id: int,
    request_kind: str,
    request_snapshot: dict,
    idempotency_key: str,
) -> Optional[SolveJob]:
    """Return a matching tenant-scoped replay, rejecting key/payload conflicts."""
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution context is required")
    if request_kind not in {"wizard", "solve_config", "what_if"}:
        raise HTTPException(status_code=422, detail="Unsupported solve request kind")
    if not idempotency_key or len(idempotency_key) > 128:
        raise HTTPException(status_code=422, detail="A valid Idempotency-Key is required")

    request_hash = canonical_hash(request_snapshot)
    existing = (await db.execute(select(SolveJob).where(
        SolveJob.institution_id == institution_id,
        SolveJob.idempotency_key == idempotency_key,
    ).with_for_update())).scalar_one_or_none()
    if existing is not None and (
        existing.request_kind != request_kind or existing.input_sha256 != request_hash
    ):
        raise HTTPException(
            status_code=409,
            detail="Idempotency-Key is already bound to a different request kind or payload",
        )
    return existing


async def dispatch_job(job: SolveJob) -> None:
    """Submit a deterministic task; the PostgreSQL job row is the source of truth.

    Celery's result backend is deliberately ignored. Solve completion and
    duplicate delivery are recorded in PostgreSQL, so backend availability
    must not gate durable job dispatch.
    """
    from backend.tasks.solve_job_tasks import execute_durable_solve_job
    from app.core.config import settings
    import asyncio
    from celery import Celery
    from kombu import Connection

    def publish() -> None:
        import inspect
        # The module-level Celery app may have been created before runtime
        # settings were loaded (and may carry a stale broker URL). Create an
        # isolated publisher from the authoritative broker setting for this
        # dispatch. The durable job row is the result authority, so no result
        # backend is configured or consulted.
        publisher = Celery(
            "durable_solve_job_dispatch",
            broker=settings.REDIS_URL,
            backend=None,
            set_as_current=False,
            fixups=[],
        )
        if getattr(publisher, "conf", None) is not None:
            publisher.conf.broker_transport_options = {
                "socket_timeout": 5.0,
                "socket_connect_timeout": 5.0,
            }
        conn_kwargs: Dict[str, Any] = {}
        try:
            if "transport_options" in inspect.signature(Connection).parameters:
                conn_kwargs["transport_options"] = {
                    "socket_timeout": 5.0,
                    "socket_connect_timeout": 5.0,
                }
        except (TypeError, ValueError):
            pass
        with Connection(settings.REDIS_URL, **conn_kwargs) as broker_connection:
            send_kwargs: Dict[str, Any] = {
                "kwargs": {"institution_id": int(job.institution_id), "job_id": str(job.id)},
                "task_id": str(job.id),
                "ignore_result": True,
                "retry": False,
                "connection": broker_connection,
            }
            try:
                from app.observability import export_distributed_trace_context

                trace_ctx = export_distributed_trace_context()
                if trace_ctx:
                    trace_ctx["institution_id"] = int(job.institution_id)
                    trace_ctx["durable_job_id"] = str(job.id)
                    send_kwargs["headers"] = {"trace_context": trace_ctx}
            except Exception:
                pass
            publisher.send_task(execute_durable_solve_job.name, **send_kwargs)

    await asyncio.wait_for(asyncio.to_thread(publish), timeout=15.0)


async def _claim_dispatch(db: AsyncSession, institution_id: int, job_id: str) -> tuple[SolveJob | None, int | None]:
    """Claim a tenant-qualified dispatch intent with a short crash-recovery lease."""
    job = await get_job(db, institution_id, job_id, for_update=True)
    if job is None or str(job.status) != "queued":
        return job, None
    now = _now()
    if job.dispatch_lease_expires_at is not None and _utc(job.dispatch_lease_expires_at) > now:
        return job, None
    if job.dispatch_next_at is not None and _utc(job.dispatch_next_at) > now:
        return job, None
    if int(job.dispatch_attempts) >= MAX_DISPATCH_ATTEMPTS:
        if job.dispatch_error != "DISPATCH_RETRIES_EXHAUSTED":
            job.dispatch_error = "DISPATCH_RETRIES_EXHAUSTED"
            job.dispatch_next_at = None
            job.dispatch_lease_expires_at = None
            _event(db, job, "dispatch_exhausted", {"attempt": int(job.dispatch_attempts)})
            await db.commit()
        return job, None
    job.dispatch_attempts += 1
    job.dispatch_sent_at = None
    job.dispatch_error = None
    job.dispatch_lease_expires_at = now + timedelta(seconds=DISPATCH_LEASE_SECONDS)
    job.updated_at = now
    _event(db, job, "dispatch_started", {"attempt": int(job.dispatch_attempts)})
    await db.commit()
    return job, int(job.dispatch_attempts)


async def _finish_dispatch(
    db: AsyncSession, institution_id: int, job_id: str, attempt: int, *, error: Exception | None = None,
) -> SolveJob | None:
    job = await get_job(db, institution_id, job_id, for_update=True)
    if job is None or int(job.dispatch_attempts) != attempt:
        return job
    now = _now()
    job.dispatch_lease_expires_at = None
    job.updated_at = now
    if error is None or str(job.status) != "queued":
        job.dispatch_sent_at = job.dispatch_sent_at or now
        job.dispatch_next_at = (
            now + timedelta(seconds=DISPATCH_CONFIRMATION_SECONDS)
            if str(job.status) == "queued" else None
        )
        job.dispatch_error = None
        job.celery_task_id = job.celery_task_id or job.id
        if str(job.status) == "queued":
            _event(db, job, "dispatch_submitted", {"attempt": attempt})
    else:
        # A previous accepted send can still be in the broker. Clearing the
        # timestamp makes the failed republish state explicit; duplicates are
        # safe because the worker claims the PostgreSQL job row atomically.
        job.dispatch_sent_at = None
        if attempt >= MAX_DISPATCH_ATTEMPTS:
            job.dispatch_error = "DISPATCH_RETRIES_EXHAUSTED"
            job.dispatch_next_at = None
            event_name = "dispatch_exhausted"
        else:
            job.dispatch_error = type(error).__name__[:60]
            delay = min(2 ** (attempt - 1), 60)
            job.dispatch_next_at = now + timedelta(seconds=delay)
            event_name = "dispatch_retry_scheduled"
        _event(db, job, event_name, {
            "attempt": attempt, "error_code": type(error).__name__[:60],
            "retry_at": job.dispatch_next_at.isoformat() if job.dispatch_next_at else None,
        })
    await db.commit()
    return job


async def ensure_job_dispatched(
    db: AsyncSession, institution_id: int, job_id: str, *, sender=None,
) -> tuple[SolveJob | None, str | None]:
    """Publish/recover one job intent under authenticated tenant scope.

    Enqueue, idempotent re-enqueue, polling, websocket reconnect and explicit
    retry all use this same bounded claim/send/finalize path. A process crash
    after broker send but before finalize may cause duplicate delivery; the
    worker's database claim and attempt fence make that delivery a no-op.
    """
    job, attempt = await _claim_dispatch(db, institution_id, job_id)
    if job is None or attempt is None:
        if job is None or job.status != "queued":
            return job, None
        if (job.dispatch_lease_expires_at is not None
                and _utc(job.dispatch_lease_expires_at) > _now()):
            return job, None
        if job.dispatch_error == "DISPATCH_RETRIES_EXHAUSTED":
            return job, "Automatic worker dispatch retries are exhausted; explicitly retry this job."
        if job.dispatch_error:
            return job, "Worker dispatch failed; a bounded retry is scheduled and will resume on the next poll or reconnect."
        return job, None
    try:
        await (sender or dispatch_job)(job)
    except Exception as exc:
        job = await _finish_dispatch(db, institution_id, job_id, attempt, error=exc)
        if job and job.dispatch_error == "DISPATCH_RETRIES_EXHAUSTED":
            return job, "Worker dispatch retries are exhausted; explicitly retry this job."
        return job, "The job is queued and worker dispatch will be retried on the next poll or reconnect."
    job = await _finish_dispatch(db, institution_id, job_id, attempt)
    return job, None


async def get_job(
    db: AsyncSession, institution_id: int, job_id: str, *, for_update: bool = False,
) -> Optional[SolveJob]:
    statement = select(SolveJob).where(
        SolveJob.id == job_id, SolveJob.institution_id == institution_id,
    )
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return (await db.execute(statement)).scalar_one_or_none()


async def append_job_event(
    db: AsyncSession, institution_id: int, job_id: str, event_type: str,
    payload: Optional[dict] = None, *, status: Optional[str] = None, commit: bool = True,
    expected_attempt_count: Optional[int] = None,
) -> Optional[SolveJob]:
    job = await get_job(db, institution_id, job_id, for_update=True)
    if job is None:
        return None
    if expected_attempt_count is not None:
        assert_current_attempt(job, expected_attempt_count)
    if str(job.status) in TERMINAL_STATES:
        return job
    if status is not None:
        if status not in {"running", "candidate", "validating"}:
            raise ValueError("Progress events may only use nonterminal solve states")
        if status != str(job.status) and status not in ALLOWED_TRANSITIONS.get(str(job.status), set()):
            raise HTTPException(status_code=409, detail=f"Invalid solve job transition: {job.status} to {status}")
        if job.cancel_requested and status in {"candidate", "validating"}:
            job.status = "cancelled"
            job.completed_at = _now()
            job.lease_expires_at = None
            _event(db, job, "cancelled", {"cancelled_before_commit": True})
        else:
            job.status = status
            job.lease_expires_at = _now() + timedelta(seconds=JOB_LEASE_SECONDS)
            _event(db, job, event_type, payload)
    else:
        _event(db, job, event_type, payload)
    if commit:
        await db.commit()
    else:
        await db.flush()
    return job


async def cancellation_requested(db: AsyncSession, institution_id: int, job_id: str) -> bool:
    job = await get_job(db, institution_id, job_id, for_update=True)
    return bool(job and job.cancel_requested)


async def events_after(db: AsyncSession, institution_id: int, job_id: str, cursor: int, limit: int = 200) -> list[SolveJobEvent]:
    if cursor < 0 or not 1 <= limit <= 500:
        raise HTTPException(status_code=422, detail="Invalid event cursor or page size")
    return list((await db.execute(select(SolveJobEvent).where(
        SolveJobEvent.institution_id == institution_id,
        SolveJobEvent.job_id == job_id,
        SolveJobEvent.sequence > cursor,
    ).order_by(SolveJobEvent.sequence).limit(limit))).scalars().all())


def job_payload(job: SolveJob) -> dict:
    now = _now()
    if str(job.status) in TERMINAL_STATES:
        dispatch_status = "SUBMITTED" if job.dispatch_sent_at is not None else "TERMINATED"
    elif job.dispatch_lease_expires_at is not None and _utc(job.dispatch_lease_expires_at) > now:
        dispatch_status = "PUBLISHING"
    elif job.dispatch_sent_at is not None and job.status == "queued":
        dispatch_status = "SUBMITTED_WAITING_FOR_WORKER"
    elif job.dispatch_sent_at is not None:
        dispatch_status = "SUBMITTED"
    elif job.dispatch_error == "DISPATCH_RETRIES_EXHAUSTED":
        dispatch_status = "RETRY_EXHAUSTED"
    elif job.dispatch_attempts:
        dispatch_status = "RETRY_SCHEDULED"
    else:
        dispatch_status = "PENDING"
    return {
        "run_id": job.id, "institution_id": job.institution_id, "request_kind": job.request_kind,
        "status": job.status, "input_sha256": job.input_sha256,
        "policy_sha256": job.policy_sha256, "source_sha256": job.source_sha256,
        "policy_snapshot_status": job.policy_snapshot_status,
        "event_sequence": job.event_sequence, "attempt_count": job.attempt_count,
        "max_attempts": job.max_attempts, "cancel_requested": job.cancel_requested,
        "dispatch_attempts": job.dispatch_attempts,
        "dispatch_next_at": job.dispatch_next_at.isoformat() if job.dispatch_next_at else None,
        "dispatch_lease_expires_at": job.dispatch_lease_expires_at.isoformat() if job.dispatch_lease_expires_at else None,
        "dispatch_sent_at": job.dispatch_sent_at.isoformat() if job.dispatch_sent_at else None,
        "dispatch_error": job.dispatch_error,
        "dispatch_status": dispatch_status,
        "solver_run_id": job.solver_run_id, "committed_version_id": job.committed_version_id,
        "outcome": job.outcome_json, "error_code": job.error_code,
        "error_message": job.error_message, "created_at": job.created_at.isoformat(),
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }


async def claim_job(db: AsyncSession, institution_id: int, job_id: str) -> Optional[SolveJob]:
    job = await get_job(db, institution_id, job_id, for_update=True)
    if job is None:
        return None
    if str(job.status) not in {"queued", "running"}:
        return None
    now = _now()
    if str(job.status) == "running" and job.lease_expires_at and _utc(job.lease_expires_at) > now:
        return None
    if int(job.attempt_count) >= int(job.max_attempts):
        job.status = "failed"
        job.error_code = "ATTEMPTS_EXHAUSTED"
        job.error_message = "Solve job exhausted its bounded execution attempts."
        job.completed_at = now
        job.lease_expires_at = None
        _event(db, job, "failed", {"code": job.error_code})
        await db.commit()
        return None
    job.status = "running"
    job.attempt_count = int(job.attempt_count) + 1
    job.started_at = job.started_at or now
    job.celery_task_id = job_id
    job.dispatch_sent_at = job.dispatch_sent_at or now
    job.lease_expires_at = now + timedelta(seconds=JOB_LEASE_SECONDS)
    job.dispatch_next_at = None
    job.dispatch_lease_expires_at = None
    job.error_code = None
    job.error_message = None
    _event(db, job, "running", {"attempt": job.attempt_count})
    await db.commit()
    return job


async def renew_job_lease(
    db: AsyncSession, institution_id: int, job_id: str, expected_attempt_count: int,
) -> bool:
    """Renew only the active lease owned by this exact worker attempt."""
    job = await get_job(db, institution_id, job_id, for_update=True)
    if (job is None or int(job.attempt_count) != expected_attempt_count
            or str(job.status) not in {"running", "candidate", "validating"}):
        return False
    job.lease_expires_at = _now() + timedelta(seconds=JOB_LEASE_SECONDS)
    job.updated_at = _now()
    await db.commit()
    return True


async def transition_job(
    db: AsyncSession, institution_id: int, job_id: str, status: str,
    *, event_type: Optional[str] = None, payload: Optional[dict] = None,
    outcome: Optional[dict] = None, solver_run_id: Optional[int] = None,
    committed_version_id: Optional[int] = None, error_code: Optional[str] = None,
    error_message: Optional[str] = None, commit: bool = True,
    expected_attempt_count: Optional[int] = None,
) -> Optional[SolveJob]:
    if status not in {"queued", "running", "candidate", "validating", "draft", "published", "what_if_complete", "failed", "cancelled"}:
        raise ValueError("Unsupported durable solve state")
    job = await get_job(db, institution_id, job_id, for_update=True)
    if job is None:
        return None
    if expected_attempt_count is not None:
        assert_current_attempt(job, expected_attempt_count)
    if str(job.status) in TERMINAL_STATES:
        return job
    if status != str(job.status) and status not in ALLOWED_TRANSITIONS.get(str(job.status), set()):
        raise HTTPException(status_code=409, detail=f"Invalid solve job transition: {job.status} to {status}")
    if job.cancel_requested and status in {"candidate", "validating", "draft", "published", "what_if_complete", "failed"}:
        status = "cancelled"
        event_type = "cancelled"
        outcome = committed_version_id = error_code = error_message = None
        payload = {"cancelled_before_commit": True}
    job.status = status
    job.lease_expires_at = None if status in TERMINAL_STATES else _now() + timedelta(seconds=JOB_LEASE_SECONDS)
    if status in TERMINAL_STATES:
        job.completed_at = job.completed_at or _now()
    if solver_run_id is not None:
        job.solver_run_id = solver_run_id
    if committed_version_id is not None:
        job.committed_version_id = committed_version_id
    if outcome is not None:
        job.outcome_json = _json_value(outcome)
    job.error_code = error_code
    job.error_message = error_message
    _event(db, job, event_type or status, payload)
    if commit:
        await db.commit()
    else:
        await db.flush()
    return job


async def request_cancel(db: AsyncSession, institution_id: int, job_id: str) -> Optional[SolveJob]:
    job = await get_job(db, institution_id, job_id, for_update=True)
    if job is None:
        return None
    if str(job.status) in TERMINAL_STATES:
        return job
    job.cancel_requested = True
    if str(job.status) == "queued":
        job.status = "cancelled"
        job.completed_at = _now()
        job.lease_expires_at = None
        _event(db, job, "cancelled", {"cancelled_before_start": True})
    else:
        _event(db, job, "cancel_requested", {"cancel_requested": True})
    await db.commit()
    return job


async def retry_job(db: AsyncSession, institution_id: int, job_id: str) -> Optional[SolveJob]:
    job = await get_job(db, institution_id, job_id, for_update=True)
    if job is None:
        return None
    now = _now()
    if (job.dispatch_lease_expires_at is not None
            and _utc(job.dispatch_lease_expires_at) > now):
        raise HTTPException(
            status_code=409,
            detail="Worker dispatch is still active; wait for it to finish before retrying",
        )
    stale_worker_attempt = str(job.status) in {"running", "candidate", "validating"} and (
        job.lease_expires_at is None or _utc(job.lease_expires_at) <= now
    )
    dispatch_failed = str(job.status) == "queued" and job.lease_expires_at is None and (
        job.dispatch_error == "DISPATCH_RETRIES_EXHAUSTED"
        or job.dispatch_error is not None
        or job.celery_task_id is None
        or (job.dispatch_sent_at is None and job.dispatch_next_at is not None)
    )
    if str(job.status) != "failed" and not stale_worker_attempt and not dispatch_failed:
        raise HTTPException(status_code=409, detail="Only failed, undispatched, or lease-expired jobs can be retried")
    if job.cancel_requested and str(job.status) != "failed":
        raise HTTPException(status_code=409, detail="Cannot retry a job with pending cancellation")
    if int(job.attempt_count) >= int(job.max_attempts):
        raise HTTPException(status_code=409, detail="Solve job retry limit has been reached")
    job.status = "queued"
    job.cancel_requested = False
    # A retry is a new active attempt. Do not expose the previous failed
    # attempt's terminal timestamp while this attempt is queued or running.
    job.completed_at = None
    job.lease_expires_at = None
    # The outcome belongs to the completed/failed attempt. Leaving it attached
    # to the newly queued attempt makes the API return a stale candidate while
    # this retry has not produced any result yet.
    job.outcome_json = None
    job.error_code = None
    job.error_message = None
    job.dispatch_attempts = 0
    job.dispatch_next_at = now
    job.dispatch_lease_expires_at = None
    job.dispatch_sent_at = None
    job.dispatch_error = None
    job.celery_task_id = None
    _event(db, job, "retry_queued", {"next_attempt": job.attempt_count + 1})
    await db.commit()
    return job


async def verify_source_fingerprint(db: AsyncSession, job: SolveJob) -> None:
    current = await tenant_source_fingerprint(db, job.institution_id)
    if current != job.source_sha256:
        raise HTTPException(status_code=409, detail="Tenant source changed after this job was queued; create a new solve request")
