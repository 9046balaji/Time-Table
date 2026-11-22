"""Authenticated polling, replay, cancel, and bounded retry for durable solve jobs."""
import asyncio
import json
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_websocket_auth, get_db
from app.services.durable_solve_jobs import (
    create_job, dispatch_job, ensure_job_dispatched, events_after, get_job, job_payload,
    request_cancel, retry_job,
)

router = APIRouter()


def _institution_id(db: AsyncSession) -> int:
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution context is required")
    return institution_id


async def enqueue_wizard_job(req, db: AsyncSession, idempotency_key: str) -> dict:
    institution_id = _institution_id(db)
    payload = req.model_dump(mode="json")
    # Tenant identity is always from authenticated membership, never request data.
    payload["institution_id"] = institution_id
    job, created = await create_job(
        db, institution_id=institution_id, request_kind="wizard",
        request_snapshot=payload, idempotency_key=idempotency_key,
    )
    job, dispatch_error = await ensure_job_dispatched(
        db, institution_id, str(job.id), sender=dispatch_job,
    )
    result = job_payload(job)
    result["created"] = created
    result["dispatch_warning"] = dispatch_error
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
    if not idempotency_key:
        raise HTTPException(status_code=422, detail="Idempotency-Key header is required")
    return await enqueue_solve_config(config, db, idempotency_key)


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
    try:
        while True:
            await ensure_websocket_auth(websocket)
            async with AsyncSessionLocal() as db:
                db.info["institution_id"] = institution_id
                job = await get_job(db, institution_id, job_id)
                if job is None:
                    await websocket.close(code=4404)
                    return
                job, dispatch_warning = await ensure_job_dispatched(
                    db, institution_id, job_id, sender=dispatch_job,
                )
                if job is None:
                    await websocket.close(code=4404)
                    return
                current_job = job
                events = await events_after(db, institution_id, job_id, cursor)
                for event in events:
                    await websocket.send_text(json.dumps({
                        "sequence": event.sequence, "type": event.event_type,
                        "status": event.status, "payload": event.payload,
                        "created_at": event.created_at.isoformat(),
                    }, default=str))
                    cursor = event.sequence
                if current_job is not None and current_job.status in {"draft", "published", "failed", "cancelled"} and not events:
                    await websocket.send_text(json.dumps({"type": "terminal", "status": current_job.status,
                                                         "sequence": current_job.event_sequence,
                                                         "run_id": current_job.id,
                                                         "dispatch_warning": dispatch_warning}))
                    return
            await asyncio.sleep(0.5)
    except WebSocketDisconnect:
        return
    except HTTPException:
        return
