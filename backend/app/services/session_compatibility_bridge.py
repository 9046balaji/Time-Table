"""Strict bridge between canonical P04 sessions and legacy timetable rows.

The legacy solver/checker/persistence APIs operate on period rows. A canonical
multi-period session is therefore expanded to one row per participating section
and occupied period. Session identity and fields that legacy rows cannot prove
are retained in a separately versioned timetable-version sidecar snapshot.
"""

from __future__ import annotations

import hashlib
import json
from datetime import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.session_contract import (
    CalendarDefinition,
    TeachingSession,
    validate_session_against_calendar,
)


BRIDGE_VERSION = "1.0"
_ISO_TO_DAY = {1: "MON", 2: "TUE", 3: "WED", 4: "THU", 5: "FRI", 6: "SAT", 7: "SUN"}


class BridgeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LegacyPeriodBinding(BridgeModel):
    """Explicit map from a canonical period to a real legacy TimeSlot row."""

    period_id: str = Field(min_length=1, max_length=100)
    time_slot_id: int = Field(gt=0)
    day: Literal["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
    period: int = Field(gt=0)
    starts_at: time
    ends_at: time


class LegacySectionBinding(BridgeModel):
    section_id: int = Field(gt=0)
    section_name: str = Field(min_length=1, max_length=100)
    year_level: int | None = Field(default=None, ge=1)


class LegacySubjectBinding(BridgeModel):
    subject_id: int = Field(gt=0)
    subject_code: str = Field(min_length=1, max_length=100)
    subject_name: str = Field(min_length=1, max_length=200)


class LegacyVenueBinding(BridgeModel):
    venue_id: int = Field(gt=0)
    room_code: str = Field(min_length=1, max_length=100)


class LegacyFacultyBinding(BridgeModel):
    faculty_id: int = Field(gt=0)
    faculty_name: str = Field(min_length=1, max_length=200)


class LegacyEntityBindings(BridgeModel):
    sections: tuple[LegacySectionBinding, ...] = Field(min_length=1)
    subjects: tuple[LegacySubjectBinding, ...] = ()
    venues: tuple[LegacyVenueBinding, ...] = ()
    faculty: tuple[LegacyFacultyBinding, ...] = ()
    # Maps canonical activity_type (for example L/T/P) to the exact legacy
    # TimetableEntry.entry_type enum/value. No string guessing is allowed.
    entry_type_by_activity: dict[str, str]


class LegacySessionRow(BridgeModel):
    """One fully projected section/period row accepted by legacy interfaces."""

    canonical_session_id: str
    canonical_period_id: str
    legacy_row_key: str
    entry_id: int | None = None
    institution_id: int = Field(gt=0)
    section_id: int = Field(gt=0)
    section: str
    subject_id: int
    subject: str
    subject_code: str
    room_id: int | None = None
    room: str | None = None
    faculty_ids: tuple[int, ...] = ()
    faculty: tuple[str, ...] = ()
    faculty_roles: tuple[str, ...] = ()
    day: Literal["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
    period: int = Field(gt=0)
    time_slot_id: int = Field(gt=0)
    entry_type: str
    subject_type: str
    span_periods: Literal[1] = 1
    is_global_sync: bool = False

    def as_legacy_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json")
        data["faculty_ids"] = list(self.faculty_ids)
        data["faculty"] = list(self.faculty)
        data["faculty_list"] = list(self.faculty)
        data["facultyNames"] = list(self.faculty)
        data["subject_code"] = self.subject_code
        data["subjectCode"] = self.subject_code
        data["subject_name"] = self.subject
        data["subjectName"] = self.subject
        data["subject"] = self.subject_code
        data["room_code"] = self.room
        data["roomCode"] = self.room
        data["room_id"] = self.room_id
        data["roomId"] = self.room_id
        data["sectionName"] = self.section
        data["type"] = self.subject_type
        return data


class LegacyRowLink(BridgeModel):
    canonical_session_id: str
    canonical_period_id: str
    legacy_row_key: str
    section_id: int = Field(gt=0)
    time_slot_id: int = Field(gt=0)
    day: str
    period: int = Field(gt=0)
    entry_id: int | None = None


class SessionContractSnapshot(BridgeModel):
    """Immutable sidecar payload stored on a timetable version.

    The digest detects accidental/corrupt changes; it is not a signature or a
    cryptographic claim about who authorized the snapshot.
    """

    bridge_version: Literal["1.0", "1.1"] = BRIDGE_VERSION
    calendar: CalendarDefinition
    sessions: tuple[TeachingSession, ...] = Field(min_length=1)
    period_bindings: tuple[LegacyPeriodBinding, ...] = Field(min_length=1)
    entity_bindings: LegacyEntityBindings
    legacy_rows: tuple[LegacySessionRow, ...] = ()
    row_links: tuple[LegacyRowLink, ...] = ()
    content_sha256: str = ""


def _canonical_json(value: dict[str, Any]) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def snapshot_digest(snapshot: SessionContractSnapshot) -> str:
    payload = snapshot.model_dump(mode="json", exclude={"content_sha256"})
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def verify_snapshot_digest(snapshot: SessionContractSnapshot) -> None:
    if not snapshot.content_sha256 or snapshot.content_sha256 != snapshot_digest(snapshot):
        raise ValueError("session contract snapshot digest is missing or does not match its contents")


def require_legacy_clone_supported(session_contract_snapshot: dict[str, Any] | None) -> None:
    """Fail closed where a legacy clone path would silently drop canonical IDs."""
    if session_contract_snapshot is not None:
        raise ValueError(
            "This version has a canonical session snapshot. The legacy incremental wizard cannot clone or edit it without remapping teaching-session identities; use a canonical-session-aware workflow."
        )


async def assert_legacy_mutation_supported(db, version_id: int) -> None:
    """Reject legacy row mutations that would invalidate canonical sidecars."""
    from sqlalchemy import select
    from app.models.timetable import TimetableVersion

    result = await db.execute(
        select(TimetableVersion.session_contract_snapshot).where(TimetableVersion.id == version_id)
    )
    snapshot = result.scalar_one_or_none()
    if snapshot is not None:
        raise ValueError(
            "This timetable version has a canonical session contract; legacy row mutations are disabled until a canonical-aware repair workflow is available."
        )


def _unique_map(rows, key_name: str, value_name: str, label: str) -> dict[int, Any]:
    result = {int(getattr(row, key_name)): getattr(row, value_name) for row in rows}
    if len(result) != len(rows):
        raise ValueError(f"duplicate {label} IDs in legacy bridge bindings")
    return result


def build_session_contract_snapshot(
    *,
    calendar: CalendarDefinition,
    sessions: tuple[TeachingSession, ...] | list[TeachingSession],
    period_bindings: tuple[LegacyPeriodBinding, ...] | list[LegacyPeriodBinding],
    entity_bindings: LegacyEntityBindings,
) -> SessionContractSnapshot:
    """Validate and project canonical sessions into exact legacy period rows."""
    if not sessions:
        raise ValueError("session bridge requires at least one canonical session")
    period_by_id = {binding.period_id: binding for binding in period_bindings}
    if len(period_by_id) != len(period_bindings):
        raise ValueError("duplicate canonical period IDs in legacy slot bindings")
    if set(period_by_id) != {period.period_id for period in calendar.periods}:
        missing = sorted({period.period_id for period in calendar.periods} - set(period_by_id))
        extra = sorted(set(period_by_id) - {period.period_id for period in calendar.periods})
        raise ValueError(f"legacy slot bindings must cover the calendar exactly (missing={missing}, extra={extra})")
    legacy_slots = [(binding.day, binding.period) for binding in period_bindings]
    legacy_slot_ids = [binding.time_slot_id for binding in period_bindings]
    if len(set(legacy_slots)) != len(legacy_slots):
        raise ValueError("multiple calendar periods map to the same legacy day/period")
    if len(set(legacy_slot_ids)) != len(legacy_slot_ids):
        raise ValueError("multiple calendar periods map to the same legacy time_slot_id")

    period_definitions = {period.period_id: period for period in calendar.periods}
    for period_id, binding in period_by_id.items():
        period_definition = period_definitions[period_id]
        expected_iso = calendar.weekday_iso_numbers[period_definition.weekday_key]
        if _ISO_TO_DAY[expected_iso] != binding.day:
            raise ValueError(f"legacy day binding for period {period_id} disagrees with calendar ISO weekday")
        if (binding.starts_at, binding.ends_at) != (period_definition.starts_at, period_definition.ends_at):
            raise ValueError(f"legacy time-slot bounds for period {period_id} differ from the canonical calendar")

    section_names = _unique_map(entity_bindings.sections, "section_id", "section_name", "section")
    subject_bindings_by_id = _unique_map(entity_bindings.subjects, "subject_id", "subject_code", "subject")
    subject_names = _unique_map(entity_bindings.subjects, "subject_id", "subject_name", "subject")
    venue_codes = _unique_map(entity_bindings.venues, "venue_id", "room_code", "venue")
    faculty_names = _unique_map(entity_bindings.faculty, "faculty_id", "faculty_name", "faculty")
    entry_types = {key.upper(): value for key, value in entity_bindings.entry_type_by_activity.items()}
    if len(entry_types) != len(entity_bindings.entry_type_by_activity) or any(not value for value in entry_types.values()):
        raise ValueError("legacy activity entry-type mappings must be unique, non-empty values")

    seen_session_ids: set[str] = set()
    for session in sessions:
        if session.teaching_session_id in seen_session_ids:
            raise ValueError(f"duplicate teaching_session_id: {session.teaching_session_id}")
        seen_session_ids.add(session.teaching_session_id)
        validate_session_against_calendar(calendar, session)
        missing_sections = set(session.participating_section_ids) - set(section_names)
        if missing_sections:
            raise ValueError(f"session {session.teaching_session_id} has unmapped section IDs: {sorted(missing_sections)}")
        if session.activity_kind in {"TEACHING", "TEACHING_ROOM_PENDING"}:
            if session.subject_id not in subject_bindings_by_id:
                raise ValueError(f"session {session.teaching_session_id} has no legacy subject binding")
            if session.activity_kind == "TEACHING":
                if session.venue_id not in venue_codes:
                    raise ValueError(f"session {session.teaching_session_id} has no legacy venue binding")
                missing_faculty = {assignment.faculty_id for assignment in session.faculty} - set(faculty_names)
                if missing_faculty:
                    raise ValueError(f"session {session.teaching_session_id} has unmapped faculty IDs: {sorted(missing_faculty)}")
            elif session.activity_kind == "TEACHING_ROOM_PENDING":
                if session.venue_id is not None:
                    raise ValueError(f"roomless session {session.teaching_session_id} must not have a venue_id")
                if session.faculty:
                    missing_faculty = {assignment.faculty_id for assignment in session.faculty} - set(faculty_names)
                    if missing_faculty:
                        raise ValueError(f"session {session.teaching_session_id} has unmapped faculty IDs: {sorted(missing_faculty)}")
            if session.activity_type.upper() not in entry_types:
                raise ValueError(f"session {session.teaching_session_id} has no legacy entry_type binding")

    # A protected event may apply to every section (empty section list) or to a
    # selected subset. Never let a teaching session occupy one of its periods.
    protected = [s for s in sessions if s.activity_kind == "PROTECTED_NON_TEACHING"]
    for event in protected:
        protected_periods = set(event.occupied_period_ids)
        for teaching in (s for s in sessions if s.activity_kind in {"TEACHING", "TEACHING_ROOM_PENDING"}):
            common_sections = (
                not event.participating_section_ids
                or bool(set(event.participating_section_ids) & set(teaching.participating_section_ids))
            )
            recurrence_overlaps = not (
                event.recurrence.ends_on < teaching.recurrence.starts_on
                or teaching.recurrence.ends_on < event.recurrence.starts_on
            )
            if (common_sections and recurrence_overlaps and event.weekday_key == teaching.weekday_key
                    and protected_periods.intersection(teaching.occupied_period_ids)):
                raise ValueError(
                    f"teaching session {teaching.teaching_session_id} overlaps protected activity {event.teaching_session_id}"
                )

    rows: list[LegacySessionRow] = []
    row_links: list[LegacyRowLink] = []
    occupied_section_slots: set[tuple[int, int]] = set()
    for session in sessions:
        # Protected activities remain canonical-only sidecar records. The
        # legacy teaching writer has no authority/reason fields and the
        # curriculum-demand gate must not interpret them as teaching demand.
        if session.activity_kind not in {"TEACHING", "TEACHING_ROOM_PENDING"}:
            continue
        faculty_ids = tuple(assignment.faculty_id for assignment in session.faculty)
        faculty_roles = tuple(assignment.role.upper() for assignment in session.faculty)
        faculty_labels = tuple(faculty_names[fid] for fid in faculty_ids)
        venue_code = venue_codes[session.venue_id] if session.venue_id is not None else None
        for ordinal, period_id in enumerate(session.occupied_period_ids):
            period_binding = period_by_id[period_id]
            for section_id in session.participating_section_ids:
                natural_key = (section_id, period_binding.time_slot_id)
                if natural_key in occupied_section_slots:
                    raise ValueError(f"multiple sessions project onto section/time_slot {natural_key}")
                occupied_section_slots.add(natural_key)
                row_key = f"{session.institution_id}:{section_id}:{period_binding.time_slot_id}"
                row = LegacySessionRow(
                    canonical_session_id=session.teaching_session_id,
                    canonical_period_id=period_id,
                    legacy_row_key=row_key,
                    institution_id=session.institution_id,
                    section_id=section_id,
                    section=section_names[section_id],
                    subject_id=session.subject_id,
                    subject=subject_names.get(session.subject_id) if session.subject_id is not None else None,
                    subject_code=subject_bindings_by_id.get(session.subject_id) if session.subject_id is not None else None,
                    room_id=session.venue_id,
                    room=venue_code,
                    faculty_ids=faculty_ids,
                    faculty=faculty_labels,
                    faculty_roles=faculty_roles,
                    day=period_binding.day,
                    period=period_binding.period,
                    time_slot_id=period_binding.time_slot_id,
                    entry_type=entry_types[session.activity_type.upper()],
                    subject_type=session.activity_type,
                    is_global_sync=len(session.participating_section_ids) > 1,
                )
                rows.append(row)
                row_links.append(LegacyRowLink(
                    canonical_session_id=session.teaching_session_id,
                    canonical_period_id=period_id,
                    legacy_row_key=row_key,
                    section_id=section_id,
                    time_slot_id=period_binding.time_slot_id,
                    day=period_binding.day,
                    period=period_binding.period,
                ))

    if not rows:
        raise ValueError("session envelope contains no teaching sessions to persist")
    # One LEAD and remaining CO_INSTRUCTOR roles match the current draft writer
    # exactly. Other roles remain valid canonical data but cannot be persisted
    # by that legacy path without losing role semantics.
    for session in sessions:
        if session.activity_kind == "TEACHING":
            roles = [assignment.role.upper() for assignment in session.faculty]
            if not roles or roles[0] != "LEAD" or any(role != "CO_INSTRUCTOR" for role in roles[1:]):
                raise ValueError(f"legacy writer cannot preserve faculty role semantics for {session.teaching_session_id}")
        elif session.activity_kind == "TEACHING_ROOM_PENDING" and session.faculty:
            roles = [assignment.role.upper() for assignment in session.faculty]
            if roles[0] != "LEAD" or any(role != "CO_INSTRUCTOR" for role in roles[1:]):
                raise ValueError(f"legacy writer cannot preserve faculty role semantics for {session.teaching_session_id}")

    snapshot = SessionContractSnapshot(
        calendar=calendar,
        sessions=tuple(sessions),
        period_bindings=tuple(period_bindings),
        entity_bindings=entity_bindings,
        legacy_rows=tuple(rows),
        row_links=tuple(row_links),
    )
    snapshot = snapshot.model_copy(update={"content_sha256": snapshot_digest(snapshot)})
    return snapshot


def validate_write_entries_against_snapshot(
    entries: list[dict[str, Any]], snapshot: SessionContractSnapshot
) -> None:
    verify_snapshot_digest(snapshot)
    expected = {row.legacy_row_key: row for row in snapshot.legacy_rows}
    actual: dict[str, dict[str, Any]] = {}
    sections = {binding.section_id: binding.section_name for binding in snapshot.entity_bindings.sections}
    period_by_pair: dict[tuple[str, int], LegacyPeriodBinding] = {(str(binding.day), int(binding.period)): binding for binding in snapshot.period_bindings}
    for entry in entries:
        try:
            section_id = int(entry["section_id"])
            day = str(entry["day"]).upper()
            period = int(entry["period"])
            binding = period_by_pair[(day, period)]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("legacy write row lacks an exact section/day/period mapping") from exc
        row_key = f"{snapshot.calendar.institution_id}:{section_id}:{binding.time_slot_id}"
        if row_key in actual:
            raise ValueError(f"duplicate legacy write row {row_key}")
        actual[row_key] = entry
    if set(actual) != set(expected):
        raise ValueError(
            f"legacy write rows differ from the typed session projection (missing={sorted(set(expected)-set(actual))}, extra={sorted(set(actual)-set(expected))})"
        )
    for row_key, expected_row in expected.items():
        entry = actual[row_key]
        expected_values = {
            "section_id": expected_row.section_id,
            "subject_id": expected_row.subject_id,
            "room_id": expected_row.room_id,
            "time_slot_id": expected_row.time_slot_id,
            "day": expected_row.day,
            "period": expected_row.period,
            "entry_type": expected_row.entry_type,
            "span_periods": 1,
            "faculty_ids": list(expected_row.faculty_ids),
        }
        # Candidate rows often carry display labels rather than IDs for room or
        # subject. The canonical projection includes both; only compare values
        # the existing writer consumes and which the sidecar can prove.
        for field, expected_value in expected_values.items():
            if field not in entry:
                if field in {"subject_id", "room_id"}:
                    continue
                raise ValueError(f"legacy write row {row_key} is missing {field}")
            actual_value = entry[field]
            if field == "faculty_ids":
                actual_value = [int(fid) for fid in (actual_value or [])]
            elif field in {"section_id", "subject_id", "room_id", "time_slot_id", "period", "span_periods"} and actual_value is not None:
                actual_value = int(actual_value)
            if actual_value != expected_value:
                raise ValueError(f"legacy write row {row_key} field {field} differs from typed session snapshot")
        if str(entry.get("section") or "") != sections[expected_row.section_id]:
            raise ValueError(f"legacy write row {row_key} section display identity differs from snapshot")
        if str(entry.get("subject_code") or entry.get("subjectCode") or "") != expected_row.subject_code:
            raise ValueError(f"legacy write row {row_key} subject code differs from snapshot")
        actual_room = entry.get("room") or entry.get("roomCode")
        if expected_row.room is not None:
            if str(actual_room or "") != expected_row.room:
                raise ValueError(f"legacy write row {row_key} venue code differs from snapshot")
        else:
            if actual_room is not None and str(actual_room).strip() != "":
                raise ValueError(f"legacy write row {row_key} venue code differs from snapshot; expected None")


def bind_persisted_entry_ids(
    snapshot: SessionContractSnapshot,
    entry_id_by_natural_key: dict[tuple[int, int], int],
) -> SessionContractSnapshot:
    verify_snapshot_digest(snapshot)
    expected_keys = {(link.section_id, link.time_slot_id) for link in snapshot.row_links}
    if set(entry_id_by_natural_key) != expected_keys:
        raise ValueError("persisted timetable row IDs do not cover the exact session projection")
    if len(set(entry_id_by_natural_key.values())) != len(entry_id_by_natural_key):
        raise ValueError("one timetable entry ID cannot identify multiple session periods")
    links = tuple(
        link.model_copy(update={"entry_id": entry_id_by_natural_key[(link.section_id, link.time_slot_id)]})
        for link in snapshot.row_links
    )
    rows = tuple(
        row.model_copy(update={"entry_id": entry_id_by_natural_key[(row.section_id, row.time_slot_id)]})
        for row in snapshot.legacy_rows
    )
    bound = snapshot.model_copy(update={"row_links": links, "legacy_rows": rows, "content_sha256": ""})
    return bound.model_copy(update={"content_sha256": snapshot_digest(bound)})


def _read_persisted_faculty_ids(entry: dict[str, Any], row: LegacySessionRow) -> tuple[int, ...]:
    if not row.faculty_ids:
        raw_ids = entry.get("faculty_ids")
        if raw_ids is None or raw_ids == [] or raw_ids == ():
            return ()
    if "faculty_ids" not in entry or entry.get("faculty_ids") is None:
        raise ValueError(f"legacy read row {row.legacy_row_key} is missing persisted field faculty_ids")
    raw_ids = entry["faculty_ids"]
    if not isinstance(raw_ids, (list, tuple)):
        raise ValueError(f"legacy read row {row.legacy_row_key} has invalid faculty identity")
    parsed_ids = []
    for raw_id in raw_ids:
        if isinstance(raw_id, bool):
            raise ValueError(f"legacy read row {row.legacy_row_key} has invalid faculty identity")
        try:
            faculty_id = int(raw_id)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"legacy read row {row.legacy_row_key} has invalid faculty identity") from exc
        if faculty_id < 1 or str(raw_id).strip() != str(faculty_id):
            raise ValueError(f"legacy read row {row.legacy_row_key} has invalid faculty identity")
        parsed_ids.append(faculty_id)
    return tuple(parsed_ids)


def restore_sessions_from_legacy_read(
    snapshot_data: dict[str, Any] | SessionContractSnapshot,
    legacy_read_entries: list[dict[str, Any]],
) -> tuple[TeachingSession, ...]:
    """Restore only after exact read-row coverage/content parity succeeds."""
    snapshot = snapshot_data if isinstance(snapshot_data, SessionContractSnapshot) else SessionContractSnapshot.model_validate(snapshot_data)
    verify_snapshot_digest(snapshot)
    by_entry_id = {row.entry_id: row for row in snapshot.legacy_rows if row.entry_id is not None}
    by_section_slot = {(row.section_id, row.time_slot_id): row for row in snapshot.legacy_rows}
    if len(by_section_slot) != len(snapshot.legacy_rows):
        raise ValueError("snapshot contains ambiguous section/time_slot row mappings")
    bindings: dict[tuple[str, int], LegacyPeriodBinding] = {(str(binding.day), int(binding.period)): binding for binding in snapshot.period_bindings}
    seen: set[str] = set()
    for entry in legacy_read_entries:
        try:
            section_id = int(entry["section_id"])
            day = str(entry["day"]).upper()
            period = int(entry["period"])
            time_slot_id = int(entry["time_slot_id"]) if entry.get("time_slot_id") is not None else bindings[(day, period)].time_slot_id
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("legacy read row lacks an unambiguous section/day/period identity") from exc
        row = by_entry_id.get(int(entry["id"])) if entry.get("id") is not None else None
        row = row or by_section_slot.get((section_id, time_slot_id))
        if row is None:
            raise ValueError(f"legacy read contains an unlinked timetable row {(section_id, time_slot_id)}")
        if row.legacy_row_key in seen:
            raise ValueError(f"legacy read duplicated row {row.legacy_row_key}")
        seen.add(row.legacy_row_key)
        checked = {
            "institution_id": row.institution_id,
            "section_id": row.section_id,
            "day": row.day,
            "period": row.period,
            "time_slot_id": row.time_slot_id,
            "subject_id": row.subject_id,
            "room_id": row.room_id,
            "entry_type": row.entry_type,
            "span_periods": 1,
            "is_global_sync": row.is_global_sync,
        }
        for name, expected in checked.items():
            if name == "room_id" and expected is None:
                if entry.get("room_id") is not None:
                    raise ValueError(f"legacy read row {row.legacy_row_key} changed room_id; expected None")
                continue
            if name not in entry or entry.get(name) is None:
                raise ValueError(f"legacy read row {row.legacy_row_key} is missing persisted field {name}")
            actual_val = int(entry[name]) if name in {"institution_id", "section_id", "period", "time_slot_id", "subject_id", "room_id", "span_periods"} else entry[name]
            if actual_val != expected:
                raise ValueError(f"legacy read row {row.legacy_row_key} changed {name}")
        if entry.get("id") is not None and row.entry_id is not None and int(entry["id"]) != row.entry_id:
            raise ValueError(f"legacy read row {row.legacy_row_key} changed persisted entry identity")
        actual_subject_code = entry.get("subject_code") or entry.get("subjectCode")
        if actual_subject_code is not None and str(actual_subject_code).upper().removesuffix("(P)").removesuffix("(T)").removesuffix("(L)") != row.subject_code.upper():
            raise ValueError(f"legacy read row {row.legacy_row_key} changed subject identity")
        actual_room = entry.get("room") or entry.get("roomCode")
        if row.room is not None:
            if str(actual_room or "") != row.room:
                raise ValueError(f"legacy read row {row.legacy_row_key} changed venue identity")
        else:
            if actual_room is not None and str(actual_room).strip() != "":
                raise ValueError(f"legacy read row {row.legacy_row_key} changed venue identity; expected None")
        if _read_persisted_faculty_ids(entry, row) != row.faculty_ids:
            raise ValueError(f"legacy read row {row.legacy_row_key} changed faculty identity/order")
    expected_keys = {row.legacy_row_key for row in snapshot.legacy_rows}
    if seen != expected_keys:
        raise ValueError(f"legacy read omitted projected rows: {sorted(expected_keys-seen)}")
    # Protected activities are represented only in this immutable sidecar;
    # they are not silently inferred from teaching rows or counted as demand.
    return snapshot.sessions


def snapshot_for_ics(
    snapshot_data: dict[str, Any] | SessionContractSnapshot,
) -> list[dict[str, Any]]:
    """Convert sidecar sessions to a typed calendar-export event shape.

    The existing export's hardcoded PERIOD_TIMES path is intentionally not
    called. This returns exact local times and recurrence metadata for a
    consumer that explicitly understands canonical events.
    """
    snapshot = snapshot_data if isinstance(snapshot_data, SessionContractSnapshot) else SessionContractSnapshot.model_validate(snapshot_data)
    verify_snapshot_digest(snapshot)
    period_by_id = {period.period_id: period for period in snapshot.calendar.periods}
    section_names = {item.section_id: item.section_name for item in snapshot.entity_bindings.sections}
    subject_codes = {item.subject_id: item.subject_code for item in snapshot.entity_bindings.subjects}
    subject_names = {item.subject_id: item.subject_name for item in snapshot.entity_bindings.subjects}
    room_codes = {item.venue_id: item.room_code for item in snapshot.entity_bindings.venues}
    faculty_names = {item.faculty_id: item.faculty_name for item in snapshot.entity_bindings.faculty}
    events = []
    for session in snapshot.sessions:
        first = period_by_id[session.occupied_period_ids[0]]
        last = period_by_id[session.occupied_period_ids[-1]]
        events.append({
            "uid": f"{session.teaching_session_id}@{snapshot.calendar.calendar_id}.timetable.local",
            "teaching_session_id": session.teaching_session_id,
            "calendar_id": snapshot.calendar.calendar_id,
            "calendar_version": snapshot.calendar.calendar_version,
            "timezone": snapshot.calendar.timezone,
            "activity_kind": session.activity_kind,
            "activity_type": session.activity_type,
            "weekday_key": session.weekday_key,
            "weekday_iso_number": snapshot.calendar.weekday_iso_numbers[session.weekday_key],
            "starts_at_local": first.starts_at.isoformat(),
            "ends_at_local": last.ends_at.isoformat(),
            "recurrence_frequency": session.recurrence.frequency,
            "recurrence_weekday_iso_numbers": [snapshot.calendar.weekday_iso_numbers[key] for key in session.recurrence.weekday_keys],
            "recurrence_starts_on": session.recurrence.starts_on.isoformat(),
            "recurrence_ends_on": session.recurrence.ends_on.isoformat(),
            "participating_section_ids": list(session.participating_section_ids),
            "sections": [section_names[sid] for sid in session.participating_section_ids],
            "subject_id": session.subject_id,
            "subject_code": subject_codes.get(session.subject_id) if session.subject_id is not None else None,
            "subject": subject_names.get(session.subject_id) if session.subject_id is not None else session.activity_type,
            "venue_id": session.venue_id,
            "room": room_codes.get(session.venue_id) if session.venue_id is not None else None,
            "faculty": [faculty_names[item.faculty_id] for item in session.faculty],
            "faculty_roles": [item.role for item in session.faculty],
            "resource_ids": list(session.resource_ids),
            "protected_authority": session.protected_authority,
            "protected_reason": session.protected_reason,
            "policy_version": session.policy_version,
            "data_version": session.data_version,
        })
    return events


async def publish_session_contract_schedule(
    db,
    *,
    session_id: int,
    snapshot_data: dict[str, Any] | SessionContractSnapshot,
    version_label: str,
    source_version_id: int,
    notes: str = "",
) -> dict[str, Any]:
    """Persist a canonical session candidate through the established draft writer.

    The writer still runs its regular ConflictChecker and exact demand gate. This
    bridge rejects protected activities until they have an independently
    revalidated P02 approval reference; caller-supplied authority text is never
    accepted as authorization.
    """
    snapshot = (
        snapshot_data if isinstance(snapshot_data, SessionContractSnapshot)
        else SessionContractSnapshot.model_validate(snapshot_data)
    )
    verify_snapshot_digest(snapshot)
    if any(session.activity_kind == "PROTECTED_NON_TEACHING" for session in snapshot.sessions):
        raise ValueError(
            "Protected activities require a revalidated approved P02 policy reference; payload authority/reason text is not authorization."
        )
    from app.services.write_tools import publish_schedule
    entries = [row.as_legacy_dict() for row in snapshot.legacy_rows]
    return await publish_schedule(
        db,
        session_id,
        entries,
        version_label,
        source_version_id=source_version_id,
        notes=notes,
        session_contract_snapshot=snapshot.model_dump(mode="json"),
    )
