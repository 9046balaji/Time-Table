"""Tenant-scoped, asynchronous, non-publishing timetable what-if runs."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Body, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.room import Room
from app.models.timetable import TimetableVersion
from app.models.what_if_scenario import WhatIfScenarioEvidence
from app.services.durable_solve_jobs import (
    canonical_hash,
    create_job,
    dispatch_job,
    ensure_job_dispatched,
    get_job,
    job_payload,
)

router = APIRouter()


class RoomDisruption(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["room_unavailable"]
    target_id: int = Field(gt=0)


class ScenarioSimulateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario_name: str = Field(min_length=1, max_length=100)
    baseline_version_id: int = Field(gt=0)
    disruption: RoomDisruption
    reason: str = Field(default="", max_length=240)


def _institution_id(db: AsyncSession) -> int:
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        from app.core.tenant_context import current_institution_id
        institution_id = current_institution_id()
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution context is required")
    return institution_id


@router.post("/simulate", status_code=202)
async def simulate_what_if_scenario(
    payload: ScenarioSimulateRequest = Body(...),
    db: AsyncSession = Depends(get_db),
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
):
    institution_id = _institution_id(db)
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(status_code=422, detail="Idempotency-Key header is required")

    version = (await db.execute(select(TimetableVersion).where(
        TimetableVersion.id == payload.baseline_version_id,
        TimetableVersion.institution_id == institution_id,
    ))).scalar_one_or_none()
    room = (await db.execute(select(Room).where(
        Room.id == payload.disruption.target_id,
        Room.institution_id == institution_id,
    ))).scalar_one_or_none()
    if version is None or room is None:
        raise HTTPException(status_code=404, detail="Baseline version or room was not found in this institution")

    from app.services.timetable_service import TimetableService
    baseline = await TimetableService.get_version_timetable(
        db, version_id=int(version.id), section_name="ALL", bypass_cache=True,
    )
    entries = baseline.get("entries") or []
    if not entries:
        raise HTTPException(status_code=422, detail="The selected baseline version has no timetable entries")
    room_code = str(room.code).strip()
    affected = [row for row in entries if int(row.get("room_id") or 0) == int(room.id)
                or str(row.get("room") or "").strip().casefold() == room_code.casefold()]
    if not affected:
        raise HTTPException(status_code=422, detail="The selected room has no entries in this baseline version")

    snapshot = {
        "scenario_name": payload.scenario_name.strip(),
        "baseline_version_id": int(version.id),
        "baseline_sha256": canonical_hash(entries),
        "disruption": {"kind": "room_unavailable", "target_id": int(room.id), "target_code": room_code},
        "reason": payload.reason.strip(),
    }
    job, created = await create_job(
        db, institution_id=institution_id, request_kind="what_if",
        request_snapshot=snapshot, idempotency_key=idempotency_key.strip(),
    )
    job, dispatch_warning = await ensure_job_dispatched(
        db, institution_id, str(job.id), sender=dispatch_job,
    )
    result = job_payload(job)
    result.update({
        "created": created,
        "scenario_name": snapshot["scenario_name"],
        "baseline_version_id": int(version.id),
        "publishable": False,
        "dispatch_warning": dispatch_warning,
    })
    return result


@router.get("/jobs/{job_id}")
async def read_scenario_job(job_id: str, db: AsyncSession = Depends(get_db)):
    institution_id = _institution_id(db)
    job = await get_job(db, institution_id, job_id)
    if job is None or job.request_kind != "what_if":
        raise HTTPException(status_code=404, detail="Scenario job not found")
    evidence = (await db.execute(select(WhatIfScenarioEvidence).where(
        WhatIfScenarioEvidence.institution_id == institution_id,
        WhatIfScenarioEvidence.job_id == job_id,
    ))).scalar_one_or_none()
    return {**job_payload(job), "evidence": evidence.result_json if evidence else None,
            "baseline_version_id": evidence.baseline_version_id if evidence else job.request_snapshot.get("baseline_version_id"),
            "publishable": False}
