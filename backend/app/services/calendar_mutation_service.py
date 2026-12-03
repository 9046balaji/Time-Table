"""Tenant-scoped proposal and decision lifecycle for calendar exceptions."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.calendar_exception import (
    CalendarEventSeries,
    CalendarOccurrenceMutation,
    CalendarPublicationApproval,
)
from app.models.timetable import TimetableVersion
from app.models.user import User
from app.schemas.calendar_exception import OccurrenceMutationDecision, OccurrenceMutationProposal


class CalendarMutationUnavailable(ValueError):
    """Raised when an occurrence proposal or decision is not authorized/current."""


SUBMITTER_ROLES = {"ADMIN", "INSTITUTION_ADMIN", "HOD", "DEPT_COORDINATOR"}
DECIDER_ROLES = {"ADMIN", "INSTITUTION_ADMIN"}


def _utc_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def proposal_digest(series_id: int, payload: OccurrenceMutationProposal) -> str:
    canonical = {
        "series_id": series_id,
        "occurrence_start": _utc_iso(payload.occurrence_start),
        "replacement_start": _utc_iso(payload.replacement_start),
        "replacement_end": _utc_iso(payload.replacement_end),
        "summary": payload.summary,
        "room": payload.room,
        "faculty": payload.faculty,
        "reason": payload.reason,
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def persisted_proposal_digest(mutation: CalendarOccurrenceMutation) -> str:
    canonical = {
        "series_id": int(mutation.series_id),
        "occurrence_start": _utc_iso(mutation.occurrence_start),
        "replacement_start": _utc_iso(mutation.replacement_start),
        "replacement_end": _utc_iso(mutation.replacement_end),
        "summary": mutation.summary,
        "room": mutation.room,
        "faculty": mutation.faculty,
        "reason": mutation.proposal_reason,
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def persisted_decision_digest(mutation: CalendarOccurrenceMutation) -> str:
    if not mutation.decision_at:
        return ""
    value = {
        "mutation_id": mutation.id,
        "revision": mutation.revision,
        "decision": mutation.status,
        "actor_id": mutation.decision_by,
        "at": _utc_iso(mutation.decision_at),
        "reference": mutation.decision_ref,
        "provenance": mutation.decision_provenance,
        "proposal_sha256": mutation.proposal_sha256,
        "idempotency_key": mutation.decision_idempotency_key,
    }
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


async def resolve_calendar_actor(db: AsyncSession, claims: dict[str, Any], allowed_roles: set[str]) -> User:
    institution_id = db.info.get("institution_id")
    email = claims.get("sub")
    role = str(claims.get("role") or "").upper()
    if type(institution_id) is not int or institution_id < 1 or not isinstance(email, str) or role not in allowed_roles:
        raise CalendarMutationUnavailable("An authenticated tenant actor with an authorized role is required.")
    actor = (await db.execute(select(User).where(
        User.institution_id == institution_id,
        func.lower(User.email) == email.strip().lower(),
        User.is_active.is_(True),
    ))).scalar_one_or_none()
    if actor is None or str(actor.role).upper() != role:
        raise CalendarMutationUnavailable("The authenticated account is not an active matching tenant member.")
    return actor


async def _current_approved_series(db: AsyncSession, series: CalendarEventSeries) -> None:
    institution_id = db.info.get("institution_id")
    if (series.publication_status != "PUBLISHED" or series.approval_status != "APPROVED"
            or series.recurrence_frequency != "WEEKLY" or not series.uid):
        raise CalendarMutationUnavailable("Only an approved, published weekly series can be changed.")
    version = (await db.execute(select(TimetableVersion).where(
        TimetableVersion.id == series.version_id,
        TimetableVersion.institution_id == institution_id,
    ))).scalar_one_or_none()
    if version is None or version.is_current is not True or not version.session_contract_snapshot:
        raise CalendarMutationUnavailable("The source version is no longer the current published version.")
    approval = (await db.execute(select(CalendarPublicationApproval).where(
        CalendarPublicationApproval.id == series.publication_approval_id,
        CalendarPublicationApproval.institution_id == institution_id,
        CalendarPublicationApproval.version_id == series.version_id,
    ))).scalar_one_or_none()
    try:
        current_digest = _snapshot_digest(version.session_contract_snapshot)
    except (TypeError, ValueError) as exc:
        raise CalendarMutationUnavailable("The canonical source snapshot is no longer valid.") from exc
    if (approval is None or approval.snapshot_sha256 == "" or not approval.approval_ref
            or approval.snapshot_sha256 != current_digest):
        raise CalendarMutationUnavailable("The series publication approval is missing or no longer matches its snapshot.")


def _snapshot_digest(raw_snapshot: dict[str, Any]) -> str:
    from app.services.session_compatibility_bridge import SessionContractSnapshot, verify_snapshot_digest

    snapshot = SessionContractSnapshot.model_validate(raw_snapshot)
    verify_snapshot_digest(snapshot)
    return snapshot.content_sha256


def _validate_occurrence(series: CalendarEventSeries, payload: OccurrenceMutationProposal) -> None:
    try:
        zone = ZoneInfo(series.timezone_name)
        original_local = payload.occurrence_start.astimezone(zone)
        replacement_start_local = payload.replacement_start.astimezone(zone)
        replacement_end_local = payload.replacement_end.astimezone(zone)
        master_start = datetime.strptime(series.local_start_time, "%H:%M:%S").time()
        master_end = datetime.strptime(series.local_end_time, "%H:%M:%S").time()
    except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
        raise CalendarMutationUnavailable("The published series has invalid timezone or local-time metadata.") from exc
    if original_local.date() < series.starts_on or original_local.date() > series.ends_on:
        raise CalendarMutationUnavailable("The recurrence date is outside the approved series date range.")
    try:
        weekdays = {int(item) for item in series.weekdays_iso.split(",") if item}
    except ValueError as exc:
        raise CalendarMutationUnavailable("The published series has invalid weekday metadata.") from exc
    if original_local.isoweekday() not in weekdays or original_local.time().replace(tzinfo=None) != master_start:
        raise CalendarMutationUnavailable("The occurrence start does not identify an occurrence in this series.")
    master_duration = (datetime.combine(series.starts_on, master_end) - datetime.combine(series.starts_on, master_start))
    replacement_duration = payload.replacement_end.astimezone(timezone.utc) - payload.replacement_start.astimezone(timezone.utc)
    if replacement_duration != master_duration:
        raise CalendarMutationUnavailable("Occurrence changes must preserve the canonical session duration.")
    if replacement_start_local.date() < series.starts_on or replacement_start_local.date() > series.ends_on:
        raise CalendarMutationUnavailable("Replacement time must remain within the approved academic date range.")
    if replacement_end_local.date() > series.ends_on:
        raise CalendarMutationUnavailable("Replacement interval must end within the approved academic date range.")


def _idempotency_key(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 128:
        raise CalendarMutationUnavailable("A non-empty Idempotency-Key of at most 128 characters is required.")
    return value.strip()


def _proposal_idempotency_lock_key(institution_id: int, idempotency_key: str) -> int:
    """Serialize requests by the unique tenant-scoped key, not by their payload."""
    material = f"calendar-mutation:{institution_id}:{idempotency_key}".encode("utf-8")
    # Keep the advisory lock within PostgreSQL's positive signed bigint range.
    return int(hashlib.sha256(material).hexdigest()[:15], 16)


async def submit_occurrence_mutation(
    db: AsyncSession, *, claims: dict[str, Any], series_id: int,
    payload: OccurrenceMutationProposal, idempotency_key: str,
) -> dict[str, Any]:
    institution_id = db.info.get("institution_id")
    actor = await resolve_calendar_actor(db, claims, SUBMITTER_ROLES)
    key = _idempotency_key(idempotency_key)
    digest = proposal_digest(series_id, payload)
    if db.bind and db.bind.dialect.name == "postgresql":
        await db.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": _proposal_idempotency_lock_key(institution_id, key)},
        )
    series = (await db.execute(select(CalendarEventSeries).where(
        CalendarEventSeries.institution_id == institution_id,
        CalendarEventSeries.id == series_id,
    ).with_for_update())).scalar_one_or_none()
    if series is None:
        raise CalendarMutationUnavailable("Published calendar series was not found in this tenant.")
    await _current_approved_series(db, series)
    _validate_occurrence(series, payload)
    existing = (await db.execute(select(CalendarOccurrenceMutation).where(
        CalendarOccurrenceMutation.institution_id == institution_id,
        CalendarOccurrenceMutation.idempotency_key == key,
    ).with_for_update())).scalar_one_or_none()
    if existing is not None:
        if existing.proposal_sha256 != digest or existing.series_id != series_id:
            raise CalendarMutationUnavailable("Idempotency-Key was already used for a different occurrence proposal.")
        await db.commit()
        return _mutation_result(existing, replayed=True)
    mutation = CalendarOccurrenceMutation(
        institution_id=institution_id, series_id=series_id,
        occurrence_start=payload.occurrence_start.astimezone(timezone.utc),
        replacement_start=payload.replacement_start.astimezone(timezone.utc),
        replacement_end=payload.replacement_end.astimezone(timezone.utc),
        summary=payload.summary, room=payload.room, faculty=payload.faculty,
        proposed_by=actor.id, proposal_reason=payload.reason, proposal_sha256=digest,
        status="PENDING", revision=1, idempotency_key=key,
    )
    db.add(mutation)
    await db.flush()
    result = _mutation_result(mutation, replayed=False)
    await db.commit()
    return result


async def decide_occurrence_mutation(
    db: AsyncSession, *, claims: dict[str, Any], mutation_id: int,
    payload: OccurrenceMutationDecision, idempotency_key: str,
) -> dict[str, Any]:
    institution_id = db.info.get("institution_id")
    actor = await resolve_calendar_actor(db, claims, DECIDER_ROLES)
    key = _idempotency_key(idempotency_key)
    # Lock series before mutation, matching the emitter's serialization order.
    mutation = (await db.execute(select(CalendarOccurrenceMutation).where(
        CalendarOccurrenceMutation.institution_id == institution_id,
        CalendarOccurrenceMutation.id == mutation_id,
    ))).scalar_one_or_none()
    if mutation is None:
        raise CalendarMutationUnavailable("Occurrence proposal was not found in this tenant.")
    series = (await db.execute(select(CalendarEventSeries).where(
        CalendarEventSeries.institution_id == institution_id,
        CalendarEventSeries.id == mutation.series_id,
    ).with_for_update())).scalar_one_or_none()
    mutation = (await db.execute(select(CalendarOccurrenceMutation).where(
        CalendarOccurrenceMutation.institution_id == institution_id,
        CalendarOccurrenceMutation.id == mutation_id,
    ).with_for_update())).scalar_one_or_none()
    if series is None or mutation is None:
        raise CalendarMutationUnavailable("Occurrence proposal series was not found in this tenant.")
    if str(mutation.status) != "PENDING":
        if (mutation.decision_idempotency_key == key and mutation.decision_by == actor.id
                and str(mutation.status) == payload.decision
                and mutation.decision_ref == payload.reference
                and mutation.decision_provenance == payload.provenance):
            await db.commit()
            return _mutation_result(mutation, replayed=True)
        raise CalendarMutationUnavailable("Occurrence proposal already has a final decision.")
    if int(mutation.revision) != payload.expected_revision:
        raise CalendarMutationUnavailable("Occurrence proposal revision is stale.")
    if int(mutation.proposed_by) == actor.id:
        raise CalendarMutationUnavailable("The proposer cannot approve or reject their own occurrence proposal.")
    await _current_approved_series(db, series)
    if persisted_proposal_digest(mutation) != str(mutation.proposal_sha256):
        raise CalendarMutationUnavailable("Occurrence proposal digest does not match its persisted fields.")
    decision_at = datetime.now(timezone.utc)
    decision_digest = hashlib.sha256(json.dumps({
        "mutation_id": mutation.id, "revision": int(mutation.revision) + 1,
        "decision": payload.decision, "actor_id": actor.id, "at": _utc_iso(decision_at),
        "reference": payload.reference, "provenance": payload.provenance,
        "proposal_sha256": mutation.proposal_sha256, "idempotency_key": key,
    }, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
    target_mutation: Any = mutation
    target_mutation.status = payload.decision
    target_mutation.revision += 1
    target_mutation.decision_by = actor.id
    target_mutation.decision_at = decision_at
    target_mutation.decision_ref = payload.reference
    target_mutation.decision_provenance = payload.provenance
    target_mutation.decision_idempotency_key = key
    target_mutation.decision_sha256 = decision_digest
    if payload.decision == "APPROVED":
        target_mutation.approval_ref = payload.reference
        target_mutation.approved_by = actor.id
        target_mutation.approved_at = decision_at
    # Recompute through the same persisted-record path used by the emitter.
    if persisted_decision_digest(mutation) != decision_digest:
        raise CalendarMutationUnavailable("Calendar decision digest did not match its persisted evidence.")
    await db.flush()
    result = _mutation_result(mutation, replayed=False)
    await db.commit()
    return result


def _mutation_result(mutation: CalendarOccurrenceMutation, *, replayed: bool) -> dict[str, Any]:
    return {
        "mutation_id": mutation.id,
        "series_id": mutation.series_id,
        "status": mutation.status,
        "revision": mutation.revision,
        "proposal_sha256": mutation.proposal_sha256,
        "decision_sha256": mutation.decision_sha256,
        "proposed_by": mutation.proposed_by,
        "decision_by": mutation.decision_by,
        "decision_ref": mutation.decision_ref,
        "replayed": replayed,
    }
