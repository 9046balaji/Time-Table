import logging
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from pydantic import BaseModel, Field
from datetime import date, datetime, timezone
from app.core.database import get_db
from app.core.auth import require_roles
from app.models.faculty import Faculty
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.agent import AgentSession
from app.models.time_slot import TimeSlot

logger = logging.getLogger("vfstr.substitute")


router = APIRouter()


async def _version_teaching_periods_for_day(
    db: AsyncSession,
    *,
    institution_id: int,
    version: TimetableVersion,
    day_code: str,
) -> set[int]:
    """Return teaching periods from this version's immutable calendar, with a legacy DB fallback."""
    snapshot = version.period_config_snapshot
    if isinstance(snapshot, dict) and isinstance(snapshot.get("teaching_slots"), list):
        periods: set[int] = set()
        for row in snapshot["teaching_slots"]:
            if not isinstance(row, dict) or str(row.get("day") or "").strip().upper() != day_code:
                continue
            raw_period = row.get("period")
            if isinstance(raw_period, bool) or row.get("is_blocked") is True:
                continue
            try:
                period = int(raw_period)
            except (TypeError, ValueError):
                continue
            if period > 0 and str(raw_period).strip() in {str(period), f"{period}.0"}:
                periods.add(period)
        return periods

    # Older versions may not have a calendar snapshot. Prefer the selected
    # year's persisted rows exclusively; global REGULAR rows are only a legacy
    # fallback when that year has no scoped calendar records at all.
    if version.academic_year_id is not None:
        has_year_calendar = await db.scalar(
            select(TimeSlot.id)
            .where(
                TimeSlot.institution_id == institution_id,
                TimeSlot.academic_year_id == version.academic_year_id,
            )
            .limit(1)
        )
    else:
        has_year_calendar = None

    calendar_filters = [
        TimeSlot.institution_id == institution_id,
        TimeSlot.day == day_code,
        TimeSlot.period.is_not(None),
        TimeSlot.is_blocked.is_(False),
    ]
    if has_year_calendar is not None:
        calendar_filters.append(TimeSlot.academic_year_id == version.academic_year_id)
    else:
        calendar_filters.append(TimeSlot.academic_year_id.is_(None))
        snapshot_shift = (
            str(snapshot.get("shift_code") or snapshot.get("shift_id") or "").strip().upper()
            if isinstance(snapshot, dict)
            else ""
        )
        if snapshot_shift:
            calendar_filters.append(TimeSlot.shift_code == snapshot_shift)
        else:
            distinct_shifts = (
                await db.execute(
                    select(TimeSlot.shift_code)
                    .where(
                        TimeSlot.institution_id == institution_id,
                        TimeSlot.academic_year_id.is_(None),
                        TimeSlot.is_blocked.is_(False),
                    )
                    .distinct()
                )
            ).scalars().all()
            non_empty_shifts = {str(s).strip().upper() for s in distinct_shifts if s and str(s).strip()}
            if len(non_empty_shifts) == 1:
                calendar_filters.append(TimeSlot.shift_code == next(iter(non_empty_shifts)))
            elif "REGULAR" in non_empty_shifts:
                calendar_filters.append(TimeSlot.shift_code == "REGULAR")
            else:
                raise HTTPException(
                    status_code=409,
                    detail="Cannot determine the canonical shift calendar for this legacy timetable version; configure an academic-year shift snapshot.",
                )
    rows = (await db.execute(select(TimeSlot.period).where(*calendar_filters))).scalars().all()
    return {int(period) for period in rows if period is not None and int(period) > 0}


class AbsenceLogRequest(BaseModel):
    faculty_id: int = Field(..., examples=[12])
    absence_date: str = Field(..., examples=["2026-10-05"])
    impacted_periods: List[int] = Field(..., examples=[[3, 4]])
    reason: Optional[str] = Field("Medical Emergency", examples=["Medical Emergency"])
    version_id: Optional[int] = Field(None, gt=0)


class SubstituteMatch(BaseModel):
    faculty_id: int
    faculty_name: str
    employee_id: Optional[str] = None
    designation: Optional[str] = None
    current_weekly_hours: Optional[int] = None
    max_weekly_hours: Optional[int] = None
    match_score: Optional[float] = None
    status: str  # DISPATCHED, PENDING, CONFIRMED


class AbsenceLogResponse(BaseModel):
    dispatch_id: str
    faculty_id: int
    faculty_name: str
    absence_date: str
    impacted_periods: List[int]
    candidates_notified: List[SubstituteMatch]
    auto_cascade_timeout_mins: int
    message: str
    failures: List[Dict[str, Any]] = Field(default_factory=list)


class SubstituteOutboxRetryRequest(BaseModel):
    confirmed_not_delivered: bool = False
    reason: str = Field("", max_length=2000)


@router.post("/absence", response_model=AbsenceLogResponse)
async def log_faculty_absence_and_dispatch(
    payload: AbsenceLogRequest = Body(...),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    """Create real durable offers for classes in the selected faculty's current timetable."""
    institution_id = int(actor["institution_id"])
    try:
        absent_date = date.fromisoformat(payload.absence_date)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="absence_date must be an ISO date (YYYY-MM-DD)") from exc
    if not payload.impacted_periods or any(type(period) is not int or period < 1 for period in payload.impacted_periods):
        raise HTTPException(status_code=422, detail="impacted_periods must contain positive period numbers")
    if len(set(payload.impacted_periods)) != len(payload.impacted_periods):
        raise HTTPException(status_code=422, detail="impacted_periods must not contain duplicates")

    res = await db.execute(select(Faculty).where(
        Faculty.institution_id == institution_id,
        Faculty.id == payload.faculty_id,
    ))
    absent_fac = res.scalar_one_or_none()
    if absent_fac is None:
        raise HTTPException(status_code=404, detail="Faculty member was not found in this institution")
    version_stmt = select(TimetableVersion).where(
        TimetableVersion.institution_id == institution_id,
        TimetableVersion.is_current.is_(True),
    )
    if payload.version_id is not None:
        version_stmt = select(TimetableVersion).where(
            TimetableVersion.institution_id == institution_id,
            TimetableVersion.id == payload.version_id,
        )
    version = (await db.execute(version_stmt.order_by(TimetableVersion.id.desc()).limit(1))).scalar_one_or_none()
    if version is None:
        raise HTTPException(status_code=409, detail="No current timetable version is available for substitute matching")

    day_code = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")[absent_date.weekday()]
    allowed_periods = await _version_teaching_periods_for_day(
        db,
        institution_id=institution_id,
        version=version,
        day_code=day_code,
    )
    invalid_periods = sorted(set(payload.impacted_periods) - allowed_periods)
    if invalid_periods:
        allowed_text = ", ".join(str(period) for period in sorted(allowed_periods)) or "none"
        raise HTTPException(
            status_code=422,
            detail=(
                f"impacted_periods are not teaching periods in this version's {day_code} calendar: "
                f"{invalid_periods}. Allowed periods: {allowed_text}."
            ),
        )

    entries = (await db.execute(select(TimetableEntry).where(
        TimetableEntry.institution_id == institution_id,
        TimetableEntry.timetable_version_id == version.id,
    ).options(
        selectinload(TimetableEntry.time_slot),
        selectinload(TimetableEntry.section),
        selectinload(TimetableEntry.subject),
        selectinload(TimetableEntry.room),
    ))).scalars().all()
    requested_periods = set(payload.impacted_periods)
    impacted = []
    for entry in entries:
        slot = entry.time_slot
        if not slot or slot.day != day_code or payload.faculty_id not in (entry.faculty_ids or []):
            continue
        start = int(slot.period or 0)
        occupied = set(range(start, start + max(1, int(entry.span_periods or 1))))
        overlap = requested_periods & occupied
        if overlap:
            impacted.append((entry, sorted(overlap)))
    if not impacted:
        raise HTTPException(status_code=409, detail="The selected faculty has no scheduled timetable entries in the requested date and periods")

    session = AgentSession(
        institution_id=institution_id,
        goal=f"Cover faculty absence for {absent_fac.name} on {absent_date.isoformat()}",
        status="active",
    )
    db.add(session)
    await db.flush()
    from app.services.substitute_dispatcher import SubstituteDispatcher
    notified = []
    failures = []
    offer_ids = []
    for entry, matched_periods in impacted:
        try:
            result = await SubstituteDispatcher.request_substitute_via_whatsapp(
                db=db,
                session_id=int(session.id),
                entry_id=int(entry.id),
                original_faculty_name=absent_fac.name,
                reason=(payload.reason or "Faculty absence")[:2000],
                idempotency_key=f"absence:{institution_id}:{absent_date.isoformat()}:{entry.id}:{payload.faculty_id}",
            )
            offer_ids.append(str(result["offer_id"]))
            candidate = (await db.execute(select(Faculty).where(
                Faculty.institution_id == institution_id,
                Faculty.id == result["substitute_faculty_id"],
            ))).scalar_one()
            delivery = result.get("dispatch_record") or {}
            candidate_hours = sum(
                max(1, int(item.span_periods or 1))
                for item in entries
                if candidate.id in (item.faculty_ids or [])
            )
            notified.append(SubstituteMatch(
                faculty_id=int(candidate.id),
                faculty_name=candidate.name,
                employee_id=candidate.employee_id,
                designation=candidate.designation,
                current_weekly_hours=candidate_hours,
                max_weekly_hours=int(candidate.max_hours_per_week) if candidate.max_hours_per_week is not None else None,
                match_score=None,
                status=str(delivery.get("status") or "QUEUED"),
            ))
        except (ValueError, RuntimeError) as exc:
            failures.append({"entry_id": int(entry.id), "periods": matched_periods, "reason": str(exc)})

    if not offer_ids:
        raise HTTPException(status_code=409, detail={
            "message": "No eligible, contactable substitute could be offered for the impacted timetable entries.",
            "failures": failures,
        })
    dispatch_id = "offers-" + "-".join(offer_ids)

    return AbsenceLogResponse(
        dispatch_id=dispatch_id,
        faculty_id=payload.faculty_id,
        faculty_name=absent_fac.name,
        absence_date=payload.absence_date,
        impacted_periods=payload.impacted_periods,
        candidates_notified=notified,
        auto_cascade_timeout_mins=15,
        message=f"Created {len(offer_ids)} durable substitute offer(s) for {len(impacted)} impacted timetable entry/entries.",
        failures=failures,
    )


@router.get("/dispatches")
async def list_active_substitute_dispatches(
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    """Read active dispatch status from this institution's durable offer tables."""
    from app.services.substitute_offer_service import list_offers
    from app.models.substitute_offer import SubstituteOfferOutbox
    institution_id = int(actor["institution_id"])
    offers = await list_offers(db, institution_id)
    if not offers:
        return []
    rows = (await db.execute(select(SubstituteOfferOutbox).where(
        SubstituteOfferOutbox.institution_id == institution_id,
        SubstituteOfferOutbox.offer_id.in_([int(item.id) for item in offers]),
    ).order_by(SubstituteOfferOutbox.id.asc()))).scalars().all()
    latest = {}
    for row in rows:
        latest[int(row.offer_id)] = row
    return [{
        "dispatch_id": f"offer-{offer.id}",
        "offer_id": int(offer.id),
        "entry_id": int(offer.timetable_entry_id),
        "assigned_substitute_name": offer.candidate_name,
        "status": offer.status,
        "delivery_status": getattr(latest.get(int(offer.id)), "status", "UNKNOWN"),
        "channel": "WHATSAPP",
        "timestamp": offer.created_at.isoformat() if offer.created_at else None,
    } for offer in offers]


@router.post("/dispatches/{offer_id}/outbox/{outbox_id}/retry")
async def retry_substitute_outbox_delivery(
    offer_id: int,
    outbox_id: int,
    payload: SubstituteOutboxRetryRequest = Body(...),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
):
    """Requeue a durable offer message after an authorized delivery reconciliation.

    An ambiguous provider result needs explicit confirmation and a reason before
    it can become retryable. A row already in RETRY can be re-enqueued safely
    after a broker outage: the worker claims it under a row lock and is
    idempotent for duplicate Celery messages.
    """
    from app.models.substitute_offer import SubstituteOfferOutbox
    from app.services.substitute_offer_service import authorize_retry

    institution_id = int(actor["institution_id"])
    stmt = select(SubstituteOfferOutbox).where(
        SubstituteOfferOutbox.institution_id == institution_id,
        SubstituteOfferOutbox.offer_id == offer_id,
        SubstituteOfferOutbox.id == outbox_id,
    ).with_for_update()
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Substitute delivery intent was not found")

    if row.status == "AMBIGUOUS":
        try:
            row = await authorize_retry(
                db,
                institution_id,
                outbox_id,
                confirmed_not_delivered=payload.confirmed_not_delivered,
                reason=payload.reason,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    elif row.status != "RETRY":
        raise HTTPException(
            status_code=409,
            detail=f"Delivery intent cannot be retried from status {row.status}.",
        )

    try:
        from backend.tasks.substitute_offer_tasks import deliver_substitute_offer_outbox
        deliver_substitute_offer_outbox.delay(institution_id, offer_id, row.message_kind, int(row.id))
    except Exception as exc:
        # The row remains RETRY and can be safely re-enqueued after the broker
        # recovers. Do not include broker details in the API response.
        logger.warning(
            "Substitute outbox requeue failed for tenant=%s offer=%s outbox=%s (%s)",
            institution_id,
            offer_id,
            outbox_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="The retry remains recorded and can be re-enqueued when the worker queue is available.",
            headers={"Retry-After": "3"},
        ) from exc

    return {
        "status": "RETRY_QUEUED",
        "offer_id": offer_id,
        "outbox_id": outbox_id,
        "message_kind": row.message_kind,
    }
