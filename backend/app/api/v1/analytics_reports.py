from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import require_roles
from app.core.database import get_db
from app.models.analytics_audit_run import AnalyticsAuditRun
from app.models.analytics_report_schedule import AnalyticsReportSchedule, AnalyticsReportDelivery
from app.models.timetable import TimetableVersion
from app.models.user import User
from app.schemas.analytics_reports import ScheduleCreate, SchedulePatch
from app.services.analytics_report_schedule import next_occurrence, recipient_ids_are_eligible, schedule_validation_error

router = APIRouter()
EDITOR_ROLES = ["ADMIN", "INSTITUTION_ADMIN", "DEPT_COORDINATOR", "TIMETABLE_COMMITTEE"]


def _tenant(actor: dict, db: AsyncSession) -> int:
    tenant = actor.get("institution_id") or db.info.get("institution_id")
    if type(tenant) is not int or tenant < 1:
        raise HTTPException(403, "Institution scope is required")
    return tenant


def _public(s: AnalyticsReportSchedule) -> dict:
    return {"id": s.id, "version_id": s.version_id, "follow_current_version": s.follow_current_version,
            "frequency": s.frequency, "day_of_week": s.day_of_week, "day_of_month": s.day_of_month,
            "local_time": s.local_time.isoformat(), "timezone": s.timezone,
            "recipient_user_ids": s.recipient_user_ids, "channel": s.channel, "status": s.status,
            "next_run_at": s.next_run_at.isoformat() if s.next_run_at else None,
            "last_period_key": s.last_period_key, "last_delivery_status": s.last_delivery_status,
            "last_failure_code": s.last_failure_code, "schedule_revision": s.schedule_revision}

@router.get("/recipients")
async def list_recipients(actor=Depends(require_roles(EDITOR_ROLES)), db: AsyncSession = Depends(get_db)):
    tenant = _tenant(actor, db)
    rows = (await db.execute(select(User).where(User.institution_id == tenant, User.is_active.is_(True)).order_by(User.email))).scalars().all()
    return [{"id": row.id, "email": row.email, "role": row.role} for row in rows if row.email]

@router.get("/schedules")
async def list_schedules(actor=Depends(require_roles(EDITOR_ROLES)), db: AsyncSession = Depends(get_db)):
    tenant = _tenant(actor, db)
    schedules = (await db.execute(select(AnalyticsReportSchedule).where(AnalyticsReportSchedule.institution_id == tenant, AnalyticsReportSchedule.status != "DELETED").order_by(AnalyticsReportSchedule.created_at.desc()))).scalars().all()
    result = []
    for item in schedules:
        data = _public(item)
        data["deliveries"] = (await db.execute(select(AnalyticsReportDelivery).where(AnalyticsReportDelivery.institution_id == tenant, AnalyticsReportDelivery.schedule_id == item.id).order_by(AnalyticsReportDelivery.created_at.desc()).limit(20))).scalars().all()
        data["deliveries"] = [{"id": d.id, "period_key": d.period_key, "status": d.status, "recipient_count": d.recipient_count,
                              "delivered_count": d.delivered_count, "failed_count": d.failed_count, "failure_code": d.failure_code,
                              "payload_sha256": d.payload_sha256, "completed_at": d.completed_at.isoformat() if d.completed_at else None}
                             for d in data["deliveries"]]
        result.append(data)
    return result

@router.post("/schedules", status_code=201)
async def create_schedule(payload: ScheduleCreate, actor=Depends(require_roles(EDITOR_ROLES)), db: AsyncSession = Depends(get_db)):
    tenant = _tenant(actor, db)
    validation_error = schedule_validation_error(
        payload.frequency, payload.day_of_week, payload.day_of_month,
        payload.follow_current_version, payload.version_id,
        payload.recipient_user_ids, payload.consent_confirmed,
    )
    if validation_error:
        raise HTTPException(422, validation_error)
    if payload.version_id is not None:
        version = await db.scalar(select(TimetableVersion.id).where(TimetableVersion.id == payload.version_id, TimetableVersion.institution_id == tenant))
        if version is None: raise HTTPException(404, "Timetable version not found")
    users = (await db.execute(select(User).where(User.institution_id == tenant, User.is_active.is_(True), User.id.in_(payload.recipient_user_ids)))).scalars().all()
    if not recipient_ids_are_eligible(payload.recipient_user_ids, [u.id for u in users]) or any(not u.email for u in users):
        raise HTTPException(422, "Every recipient must be an active user with an email in this institution")
    actor_email = str(actor.get("sub") or actor.get("email") or "").strip().lower()
    actor_user_id = await db.scalar(select(User.id).where(
        User.institution_id == tenant, User.is_active.is_(True), User.email.ilike(actor_email)
    )) if actor_email else None
    if actor_user_id is None:
        raise HTTPException(403, "Active institutional membership is required to record schedule consent")
    try:
        following = next_occurrence(datetime.now(timezone.utc), payload.frequency, payload.day_of_week, payload.day_of_month, payload.local_time, payload.timezone)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    schedule = AnalyticsReportSchedule(institution_id=tenant, version_id=payload.version_id, follow_current_version=payload.follow_current_version,
        frequency=payload.frequency, day_of_week=payload.day_of_week, day_of_month=payload.day_of_month,
        local_time=payload.local_time, timezone=payload.timezone, recipient_user_ids=payload.recipient_user_ids,
        status="PAUSED", consent_confirmed_at=datetime.now(timezone.utc), consent_confirmed_by_user_id=actor_user_id,
        created_by_user_id=actor_user_id, next_run_at=following)
    db.add(schedule)
    await db.commit()
    await db.refresh(schedule)
    return _public(schedule)

@router.patch("/schedules/{schedule_id}")
async def update_schedule(schedule_id: int, payload: SchedulePatch, actor=Depends(require_roles(EDITOR_ROLES)), db: AsyncSession = Depends(get_db)):
    tenant = _tenant(actor, db)
    schedule = await db.scalar(select(AnalyticsReportSchedule).where(AnalyticsReportSchedule.id == schedule_id, AnalyticsReportSchedule.institution_id == tenant))
    if schedule is None: raise HTTPException(404, "Schedule not found")
    schedule.status = payload.status
    schedule.schedule_revision += 1
    if payload.status == "ACTIVE" and schedule.next_run_at is None:
        schedule.next_run_at = next_occurrence(datetime.now(timezone.utc), schedule.frequency, schedule.day_of_week, schedule.day_of_month, schedule.local_time, schedule.timezone)
    await db.commit()
    await db.refresh(schedule)
    return _public(schedule)
