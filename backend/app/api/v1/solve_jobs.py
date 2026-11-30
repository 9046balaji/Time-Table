"""Authenticated polling, replay, cancel, and bounded retry for durable solve jobs."""
import asyncio
import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.core.database import ensure_websocket_auth, get_db
from app.models.solve_job import SolveJob
from app.services.durable_solve_jobs import (
    ACTIVE_STATES, TERMINAL_STATES, create_job, dispatch_job, ensure_job_dispatched, events_after, get_job, job_payload,
    request_cancel, retry_job,
)

router = APIRouter()


def _institution_id(db: AsyncSession) -> int:
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution context is required")
    return institution_id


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
                "request_sha256": str(job.request_sha256),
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


@router.post("", status_code=202)
async def enqueue_solve_job(
    config: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
):
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(status_code=422, detail="Idempotency-Key header is required")
    try:
        from backend.solver.csat_solver import SolverConfig
        validated = SolverConfig.model_validate(config)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid solver configuration: {exc}") from exc
    return await enqueue_solve_config(validated, db, idempotency_key.strip())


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
async def cancel_solve_job(job_id: str, db: AsyncSession = Depends(get_db)):
    job = await request_cancel(db, _institution_id(db), job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Solve job not found")
    return job_payload(job)


@router.post("/{job_id}/retry", status_code=202)
async def retry_solve_job(job_id: str, db: AsyncSession = Depends(get_db)):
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
