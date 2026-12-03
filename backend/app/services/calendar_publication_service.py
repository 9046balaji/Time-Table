"""Approval-gated provisioning of stable canonical calendar series."""

from __future__ import annotations

from datetime import datetime, time, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.calendar_exception import CalendarEventSeries, CalendarPublicationApproval
from app.models.timetable import TimetableVersion


class CalendarPublicationUnavailable(ValueError):
    """Raised when a version cannot be authoritatively published to calendars."""


async def approve_and_provision_calendar_series(
    db: AsyncSession,
    *,
    version_id: int,
    approver_id: int,
    approval_ref: str,
    provenance: str,
) -> dict[str, Any]:
    """Record an authenticated publication approval and provision series atomically.

    The timetable must already be the active published version and carry a
    digest-verified canonical snapshot. Draft and legacy versions fail closed.
    Repeating the same approval is idempotent; conflicting approval metadata
    for one version is rejected.
    """
    from app.services.session_compatibility_bridge import (
        SessionContractSnapshot, snapshot_for_ics, verify_snapshot_digest,
    )

    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        raise CalendarPublicationUnavailable("A verified tenant context is required.")
    if type(approver_id) is not int or approver_id < 1:
        raise CalendarPublicationUnavailable("An authenticated approver identity is required.")
    approval_ref = approval_ref.strip() if isinstance(approval_ref, str) else ""
    provenance = provenance.strip() if isinstance(provenance, str) else ""
    if not approval_ref or len(approval_ref) > 128 or not provenance or len(provenance) > 2000:
        raise CalendarPublicationUnavailable("Approval reference and provenance are required and bounded.")

    version = (await db.execute(select(TimetableVersion).where(
        TimetableVersion.id == version_id,
        TimetableVersion.institution_id == institution_id,
    ).with_for_update())).scalar_one_or_none()
    if version is None:
        raise CalendarPublicationUnavailable("Timetable version was not found in this tenant.")
    if not version.is_current:
        raise CalendarPublicationUnavailable("Draft timetable versions cannot provision calendar series; publish the version first.")
    if not version.session_contract_snapshot:
        raise CalendarPublicationUnavailable("Calendar publication requires a canonical session contract snapshot.")
    try:
        snapshot = SessionContractSnapshot.model_validate(version.session_contract_snapshot)
        verify_snapshot_digest(snapshot)
        if snapshot.calendar.institution_id != institution_id:
            raise ValueError("snapshot institution does not match the authenticated tenant")
        events = snapshot_for_ics(snapshot)
    except (TypeError, ValueError) as exc:
        raise CalendarPublicationUnavailable(f"Canonical calendar snapshot is not verified: {exc}") from exc
    events = [event for event in events if event["activity_kind"] == "TEACHING"]
    if not events:
        raise CalendarPublicationUnavailable("Canonical snapshot contains no exportable teaching series.")
    snapshot_sha256 = snapshot.content_sha256

    approval = (await db.execute(select(CalendarPublicationApproval).where(
        CalendarPublicationApproval.institution_id == institution_id,
        CalendarPublicationApproval.version_id == version_id,
    ).with_for_update())).scalar_one_or_none()
    if approval is not None:
        if (approval.approval_ref != approval_ref or approval.provenance != provenance
                or approval.snapshot_sha256 != snapshot_sha256):
            raise CalendarPublicationUnavailable("Version already has a different calendar publication approval.")
    else:
        approval = CalendarPublicationApproval(
            institution_id=institution_id, version_id=version_id,
            approval_ref=approval_ref, approved_by=approver_id,
            approved_at=datetime.now(timezone.utc), provenance=provenance,
            snapshot_sha256=snapshot_sha256,
        )
        db.add(approval)
        await db.flush()

    sessions_by_id = {item.teaching_session_id: item for item in snapshot.sessions}
    session_ids = list(dict.fromkeys(event["teaching_session_id"] for event in events))
    existing_rows = (await db.execute(select(CalendarEventSeries).where(
            CalendarEventSeries.institution_id == institution_id,
            CalendarEventSeries.version_id == version_id,
            CalendarEventSeries.teaching_session_id.in_(session_ids),
        ).order_by(CalendarEventSeries.teaching_session_id).with_for_update())).scalars().all()
    existing_by_session = {row.teaching_session_id: row for row in existing_rows}

    missing_uids = set()
    for event in events:
        session_id = event["teaching_session_id"]
        if session_id not in sessions_by_id:
            raise CalendarPublicationUnavailable("Canonical snapshot event has no matching teaching session.")
        if session_id not in existing_by_session:
            missing_uids.add(event["uid"])

    # Acquire every shared UID lock in a stable order before allocating any
    # sequence. Concurrent versions may enumerate sessions differently; a
    # common lock order prevents cross-UID advisory-lock deadlocks.
    from app.services.calendar_sequence_lock import lock_calendar_uid_sequence
    for uid in sorted(missing_uids):
        await lock_calendar_uid_sequence(db, institution_id, uid)

    provisioned = 0
    for event in events:
        session = sessions_by_id.get(event["teaching_session_id"])
        if session is None:
            raise CalendarPublicationUnavailable("Canonical snapshot event has no matching teaching session.")
        existing = existing_by_session.get(session.teaching_session_id)
        if existing is not None:
            if existing.publication_approval_id != approval.id or existing.uid != event["uid"]:
                raise CalendarPublicationUnavailable("Existing calendar series does not match the approved snapshot.")
            if existing.publication_status != "PUBLISHED" or existing.approval_status != "APPROVED":
                raise CalendarPublicationUnavailable("Existing canonical series is no longer approved and published.")
            continue
        prior_sequence = await db.scalar(select(func.max(CalendarEventSeries.sequence)).where(
            CalendarEventSeries.institution_id == institution_id,
            CalendarEventSeries.uid == event["uid"],
        ))
        recurrence = session.recurrence
        weekdays = tuple(sorted(snapshot.calendar.weekday_iso_numbers[key] for key in recurrence.weekday_keys))
        if recurrence.frequency == "ONCE" and not weekdays:
            weekdays = (recurrence.starts_on.isoweekday(),)
        series = CalendarEventSeries(
            institution_id=institution_id, version_id=version_id,
            publication_approval_id=approval.id,
            teaching_session_id=session.teaching_session_id,
            uid=event["uid"], timezone_name=snapshot.calendar.timezone,
            weekdays_iso=",".join(str(day) for day in weekdays),
            recurrence_frequency=recurrence.frequency,
            starts_on=recurrence.starts_on, ends_on=recurrence.ends_on,
            local_start_time=time.fromisoformat(event["starts_at_local"]).isoformat(),
            local_end_time=time.fromisoformat(event["ends_at_local"]).isoformat(),
            sequence=0 if prior_sequence is None else int(prior_sequence) + 1,
            publication_status="PUBLISHED", approval_status="APPROVED",
            approval_ref=approval_ref, published_at=datetime.now(timezone.utc),
            approved_at=approval.approved_at,
        )
        db.add(series)
        provisioned += 1

    await db.commit()
    return {
        "status": "PUBLISHED",
        "version_id": version_id,
        "approval_id": approval.id,
        "approval_ref": approval.approval_ref,
        "approved_by": approval.approved_by,
        "snapshot_sha256": snapshot_sha256,
        "series_count": len(events),
        "series_created": provisioned,
    }
