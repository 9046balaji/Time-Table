"""Pure adapter from legacy solver rows to the canonical P04 session envelope.

This module deliberately has no database, HTTP, solver, or application-route
dependencies. It converts a candidate only when the caller supplies explicit
calendar/entity/component/role/provenance bindings. It does not authorize the
candidate or claim that any existing generation route uses this adapter.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo

from app.schemas.session_contract import (
    CalendarDefinition,
    FacultyAssignment,
    SessionRecurrence,
    TeachingSession,
)
from app.services.session_compatibility_bridge import (
    LegacyEntityBindings,
    LegacyPeriodBinding,
    SessionContractSnapshot,
    build_session_contract_snapshot,
)


_ISO_TO_DAY = {1: "MON", 2: "TUE", 3: "WED", 4: "THU", 5: "FRI", 6: "SAT", 7: "SUN"}
_DAY_ALIASES = {
    "MONDAY": "MON", "TUESDAY": "TUE", "TUES": "TUE", "WEDNESDAY": "WED",
    "THURSDAY": "THU", "THUR": "THU", "THURS": "THU", "FRIDAY": "FRI",
    "SATURDAY": "SAT", "SUNDAY": "SUN",
}


def _value(row: Mapping[str, Any], *names: str) -> Any:
    for name in names:
        result = row.get(name)
        if result is not None:
            return result
    return None


def _required_int(row: Mapping[str, Any], names: tuple[str, ...], label: str) -> int:
    raw = _value(row, *names)
    if isinstance(raw, bool):
        raise ValueError(f"candidate row is missing a valid {label}")
    try:
        result = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"candidate row is missing a valid {label}") from exc
    if result < 1 or str(raw).strip() != str(result):
        raise ValueError(f"candidate row is missing a valid {label}")
    return result


def _row_day_token(raw: Any) -> str:
    token = str(raw or "").strip().upper()
    return _DAY_ALIASES.get(token, token[:3])


def _binding_indexes(period_bindings: Sequence[LegacyPeriodBinding]):
    by_day_period: dict[tuple[str, int], LegacyPeriodBinding] = {}
    by_slot_id: dict[int, LegacyPeriodBinding] = {}
    for binding in period_bindings:
        pair = (binding.day, binding.period)
        if pair in by_day_period or binding.time_slot_id in by_slot_id:
            raise ValueError("calendar period bindings must have unique legacy day/period and slot IDs")
        by_day_period[pair] = binding
        by_slot_id[binding.time_slot_id] = binding
    return by_day_period, by_slot_id


def _first_occurrence(calendar: CalendarDefinition, weekday_key: str, starts_on: date) -> date:
    iso_day = calendar.weekday_iso_numbers[weekday_key]
    candidate = starts_on + timedelta(days=(iso_day - starts_on.isoweekday()) % 7)
    return candidate


def _stable_candidate_id(identity: dict[str, Any]) -> str:
    """Deterministic for the same assignment; moving an assignment changes it.

    A solver candidate has no durable identity before persistence. This ID is
    therefore a stable digest of the candidate's explicit logical/temporal
    identity, not a promise that the same class keeps its ID after rescheduling.
    Callers needing identity across edits must provide `teaching_session_id`.
    """
    body = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "candidate-" + hashlib.sha256(body.encode("utf-8")).hexdigest()[:32]


def canonical_component_id_from_section_subject(
    section_subject_record_id: Any,
    activity_type: str,
) -> str:
    """Build a deterministic component identity from an exact source row.

    ``SectionSubject.id`` identifies the persisted section/course allocation;
    the activity suffix identifies which of its L/T/P demand fields is meant.
    This identifies a source component only. It does not verify that the source
    row belongs to a candidate section/subject or authorize that data; callers
    must obtain the row from their tenant-scoped source query and bind it to
    those candidate fields before using this helper.
    """
    if isinstance(section_subject_record_id, bool):
        raise ValueError("section_subject_record_id must be a positive integer")
    try:
        source_id = int(section_subject_record_id)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("section_subject_record_id must be a positive integer") from exc
    if source_id < 1 or str(section_subject_record_id).strip() != str(source_id):
        raise ValueError("section_subject_record_id must be a positive integer")
    activity = (activity_type or "").strip().upper()
    if activity not in {"L", "T", "P"}:
        raise ValueError("activity_type must be one of L, T, or P")
    return f"section-subject:{source_id}:{activity}"


def _candidate_component_id(
    row: Mapping[str, Any], *, section_id: int, subject_id: int, activity_type: str,
    component_id_by_key: Mapping[tuple[int, int, str], str],
) -> str:
    raw = _value(row, "component_id", "componentId", "curriculum_component_id")
    if raw is None:
        raw = component_id_by_key.get((section_id, subject_id, activity_type.upper()))
    if raw is None:
        source_row_id = _value(row, "section_subject_record_id", "sectionSubjectRecordId")
        if source_row_id is not None:
            raw = canonical_component_id_from_section_subject(source_row_id, activity_type)
    component_id = str(raw or "").strip()
    if not component_id:
        raise ValueError(
            "candidate row has no explicit curriculum component identity; supply component_id "
            "or an exact (section_id, subject_id, activity_type) component binding"
        )
    return component_id


def _candidate_faculty(
    row: Mapping[str, Any], *, entity_bindings: LegacyEntityBindings,
) -> tuple[FacultyAssignment, ...]:
    names_by_id = {item.faculty_id: item.faculty_name for item in entity_bindings.faculty}
    ids_by_name: dict[str, list[int]] = defaultdict(list)
    for faculty_id, name in names_by_id.items():
        ids_by_name[name.strip()].append(faculty_id)

    raw_ids = _value(row, "faculty_ids", "facultyIds")
    raw_names = _value(row, "faculty_names", "facultyNames", "faculty_list")
    if raw_names is None:
        raw_names = _value(row, "faculty")
    if isinstance(raw_names, str):
        raw_names = [raw_names]
    if isinstance(raw_ids, int) and not isinstance(raw_ids, bool):
        raw_ids = [raw_ids]
    if raw_ids is None:
        if not isinstance(raw_names, (list, tuple)) or not raw_names:
            raise ValueError("candidate row must identify every assigned faculty member")
        resolved_ids = []
        for name in raw_names:
            matches = ids_by_name.get(str(name).strip(), [])
            if len(matches) != 1:
                raise ValueError(f"candidate faculty name {name!r} has no unique explicit ID binding")
            resolved_ids.append(matches[0])
    elif isinstance(raw_ids, (list, tuple)) and raw_ids:
        resolved_ids = []
        for raw_id in raw_ids:
            if isinstance(raw_id, bool):
                raise ValueError("candidate faculty IDs must be positive integers")
            try:
                faculty_id = int(raw_id)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("candidate faculty IDs must be positive integers") from exc
            # Match the strict parser used for section, subject, venue and
            # time-slot IDs. In particular, never truncate 501.9 to 501 or
            # normalize "0501" into a different source identity.
            if faculty_id < 1 or str(raw_id).strip() != str(faculty_id):
                raise ValueError("candidate faculty IDs must be positive integers")
            resolved_ids.append(faculty_id)
    else:
        raise ValueError("candidate row must identify every assigned faculty member")

    if any(faculty_id not in names_by_id for faculty_id in resolved_ids):
        raise ValueError("candidate faculty ID has no explicit entity binding")
    raw_roles = _value(row, "faculty_roles", "facultyRoles")
    if isinstance(raw_roles, str):
        raw_roles = [raw_roles]
    if not isinstance(raw_roles, (list, tuple)) or len(raw_roles) != len(resolved_ids):
        raise ValueError("candidate row must provide one explicit faculty role for every faculty ID")
    if raw_names is not None and isinstance(raw_names, (list, tuple)):
        if len(raw_names) != len(resolved_ids):
            raise ValueError("candidate faculty names and IDs have different lengths")
        for faculty_id, name in zip(resolved_ids, raw_names):
            if names_by_id.get(faculty_id) != str(name).strip():
                raise ValueError("candidate faculty name does not match its explicit faculty ID binding")
    roles = [str(role).strip().upper() for role in raw_roles]
    if any(not role for role in roles):
        raise ValueError("candidate faculty roles must be non-empty")
    return tuple(FacultyAssignment(faculty_id=fid, role=role) for fid, role in zip(resolved_ids, roles))


def _candidate_resource_ids(row: Mapping[str, Any]) -> tuple[str, ...]:
    raw = _value(row, "resource_ids", "resourceIds")
    if raw is None:
        return ()
    if not isinstance(raw, (list, tuple)):
        raise ValueError("candidate resource_ids must be a list or tuple of non-empty strings")
    resource_ids = []
    for resource_id in raw:
        if not isinstance(resource_id, str) or not resource_id.strip():
            raise ValueError("candidate resource_ids must be a list or tuple of non-empty strings")
        resource_ids.append(resource_id.strip())
    if len(resource_ids) != len(set(resource_ids)):
        raise ValueError("candidate resource_ids must not contain duplicates")
    return tuple(resource_ids)


def adapt_legacy_candidate_to_session_snapshot(
    *,
    candidate_rows: Sequence[Mapping[str, Any]],
    calendar: CalendarDefinition,
    period_bindings: Sequence[LegacyPeriodBinding],
    entity_bindings: LegacyEntityBindings,
    academic_year_id: int,
    policy_version: str,
    data_version: str,
    recurrence_starts_on: date,
    recurrence_ends_on: date,
    component_id_by_key: Mapping[tuple[int, int, str], str] | None = None,
    allow_roomless: bool = False,
    allow_unassigned_faculty: bool = False,
) -> SessionContractSnapshot:
    """Convert solver candidate rows to a validated canonical session snapshot.

    Each row represents one candidate session start plus its `span_periods`.
    Rows sharing an explicit `teaching_session_id`/`canonical_session_id` are
    treated as one joint session with distinct section membership. Without an
    explicit shared identity, each row is a separate session; this avoids
    inferring combined-cohort membership from coincident room/time values.

    Candidate rows must carry an explicit component ID (or exact mapping), all
    faculty IDs and roles, and a canonical section/subject/venue binding. The
    supplied recurrence interval applies to each candidate's calendar weekday.
    The returned snapshot is validated and digested, but it does not imply
    policy approval, academic-data authority, or route integration.
    """
    if not candidate_rows:
        raise ValueError("legacy solver candidate must contain at least one row")
    if type(academic_year_id) is not int or academic_year_id < 1:
        raise ValueError("academic_year_id must be a positive integer")
    if (not isinstance(policy_version, str) or not policy_version.strip()
            or not isinstance(data_version, str) or not data_version.strip()):
        raise ValueError("policy_version and data_version must be explicit non-empty values")
    if recurrence_starts_on > recurrence_ends_on:
        raise ValueError("recurrence start date must not follow recurrence end date")
    if recurrence_starts_on < calendar.valid_from or recurrence_ends_on > calendar.valid_to:
        raise ValueError("candidate recurrence interval must be within the explicit calendar validity")

    by_day_period, by_slot_id = _binding_indexes(period_bindings)
    section_by_id = {item.section_id: item for item in entity_bindings.sections}
    section_ids_by_name: dict[str, list[int]] = defaultdict(list)
    for section_id, binding in section_by_id.items():
        section_ids_by_name[binding.section_name.strip()].append(section_id)
    subject_by_id = {item.subject_id: item for item in entity_bindings.subjects}
    subject_ids_by_code: dict[str, list[int]] = defaultdict(list)
    for subject_id, binding in subject_by_id.items():
        subject_ids_by_code[binding.subject_code.strip()].append(subject_id)
    venue_by_id = {item.venue_id: item for item in entity_bindings.venues}
    venue_ids_by_code: dict[str, list[int]] = defaultdict(list)
    for venue_id, binding in venue_by_id.items():
        venue_ids_by_code[binding.room_code.strip()].append(venue_id)
    periods_by_day = {
        weekday_key: list(calendar.periods_for(weekday_key)) for weekday_key in calendar.weekday_keys
    }
    grouped: dict[str, list[Mapping[str, Any]]] = {}

    # Resolve a session's explicit identity first. Otherwise use each source
    # row as an independent session until its candidate-derived digest is known.
    for index, row in enumerate(candidate_rows):
        if not isinstance(row, Mapping):
            raise ValueError(f"candidate row {index} must be a mapping")
        supplied_id = _value(row, "teaching_session_id", "canonical_session_id")
        provisional = str(supplied_id).strip() if supplied_id is not None else f"__candidate_row_{index}"
        if not provisional:
            raise ValueError("explicit teaching_session_id cannot be empty")
        grouped.setdefault(provisional, []).append(row)

    sessions: list[TeachingSession] = []
    used_ids: set[str] = set()
    for supplied_or_provisional, rows in grouped.items():
        first = rows[0]
        resolved_rows: list[dict[str, Any]] = []
        for row in rows:
            candidate_institution_id = _value(row, "institution_id", "institutionId")
            if candidate_institution_id is not None and _required_int(
                row, ("institution_id", "institutionId"), "institution_id"
            ) != calendar.institution_id:
                raise ValueError("candidate institution_id does not match the explicit calendar")
            candidate_year_id = _value(row, "academic_year_id", "academicYearId")
            if candidate_year_id is not None and _required_int(
                row, ("academic_year_id", "academicYearId"), "academic_year_id"
            ) != academic_year_id:
                raise ValueError("candidate academic_year_id does not match the explicit binding")
            raw_section_id = _value(row, "section_id", "sectionId")
            if raw_section_id is not None:
                section_id = _required_int(row, ("section_id", "sectionId"), "section_id")
            else:
                section_name = str(_value(row, "section", "sectionName") or "").strip()
                matches = section_ids_by_name.get(section_name, [])
                if len(matches) != 1:
                    raise ValueError(f"candidate section name {section_name!r} has no unique explicit ID binding")
                section_id = matches[0]
            if section_id not in section_by_id:
                raise ValueError(f"candidate section_id {section_id} has no explicit entity binding")
            candidate_section_name = _value(row, "section", "sectionName")
            if candidate_section_name is not None and str(candidate_section_name).strip() != section_by_id[section_id].section_name:
                raise ValueError("candidate section name does not match its explicit section ID binding")

            raw_subject_id = _value(row, "subject_id", "subjectId")
            if raw_subject_id is not None:
                subject_id = _required_int(row, ("subject_id", "subjectId"), "subject_id")
            else:
                subject_code = str(_value(row, "subject_code", "subjectCode", "subject") or "").strip()
                matches = subject_ids_by_code.get(subject_code, [])
                if len(matches) != 1:
                    raise ValueError(f"candidate subject code {subject_code!r} has no unique explicit ID binding")
                subject_id = matches[0]
            if subject_id not in subject_by_id:
                raise ValueError(f"candidate subject_id {subject_id} has no explicit entity binding")
            candidate_subject_code = _value(row, "subject_code", "subjectCode")
            if candidate_subject_code is not None and str(candidate_subject_code).strip() != subject_by_id[subject_id].subject_code:
                raise ValueError("candidate subject code does not match its explicit subject ID binding")

            raw_activity = _value(row, "activity_type", "subject_type", "subjectType", "type", "entry_type")
            activity_type = str(raw_activity or "").strip().upper()
            if not activity_type:
                raise ValueError("candidate row must provide an explicit activity_type")
            component_id = _candidate_component_id(
                row, section_id=section_id, subject_id=subject_id, activity_type=activity_type,
                component_id_by_key=component_id_by_key or {},
            )
            raw_room_id = _value(row, "venue_id", "room_id", "roomId")
            room_code = str(_value(row, "room_code", "roomCode", "room") or "").strip()
            if raw_room_id is not None:
                room_id = _required_int(row, ("venue_id", "room_id", "roomId"), "venue_id")
                if room_id not in venue_by_id:
                    raise ValueError(f"candidate venue_id {room_id} has no explicit entity binding")
                candidate_room_code = _value(row, "room_code", "roomCode", "room")
                if candidate_room_code is not None and str(candidate_room_code).strip() != venue_by_id[room_id].room_code:
                    raise ValueError("candidate room code does not match its explicit venue ID binding")
            elif room_code:
                matches = venue_ids_by_code.get(room_code, [])
                if len(matches) != 1:
                    raise ValueError(f"candidate room code {room_code!r} has no unique explicit venue binding")
                room_id = matches[0]
                if room_id not in venue_by_id:
                    raise ValueError(f"candidate venue_id {room_id} has no explicit entity binding")
            elif allow_roomless:
                room_id = None
            else:
                raise ValueError("candidate row needs an explicit room_id or room_code")

            if room_id is None:
                activity_kind = "TEACHING_ROOM_PENDING"
            else:
                activity_kind = "TEACHING"

            raw_ids = _value(row, "faculty_ids", "facultyIds")
            raw_names = _value(row, "faculty_names", "facultyNames", "faculty_list", "faculty")
            if (raw_ids is None or raw_ids == [] or raw_ids == ()) and (raw_names is None or raw_names == [] or raw_names == "") and (allow_unassigned_faculty or activity_kind == "TEACHING_ROOM_PENDING"):
                faculty = ()
            else:
                faculty = _candidate_faculty(row, entity_bindings=entity_bindings)
            raw_slot_id = _value(row, "time_slot_id", "timeSlotId")
            if raw_slot_id is not None:
                slot_id = _required_int(row, ("time_slot_id", "timeSlotId"), "time_slot_id")
                binding = by_slot_id.get(slot_id)
                if binding is None:
                    raise ValueError(f"candidate time_slot_id {slot_id} has no explicit calendar binding")
                raw_day = _value(row, "day")
                raw_period = _value(row, "period")
                if raw_day is not None and raw_period is not None:
                    legacy_day = _row_day_token(raw_day)
                    candidate_period = _required_int(row, ("period",), "period")
                    if (legacy_day, candidate_period) != (binding.day, binding.period):
                        raise ValueError("candidate time_slot_id disagrees with its day/period coordinates")
            else:
                raw_day = _value(row, "day")
                raw_period = _value(row, "period")
                if raw_day is None or raw_period is None:
                    raise ValueError("candidate row needs a mapped time_slot_id or explicit day and period")
                legacy_day = _row_day_token(raw_day)
                period_number = _required_int(row, ("period",), "period")
                binding = by_day_period.get((legacy_day, period_number))
                if binding is None:
                    raise ValueError(f"candidate day/period {(legacy_day, period_number)} has no explicit calendar binding")

            period_id = binding.period_id
            period_definition = next((p for p in calendar.periods if p.period_id == period_id), None)
            if period_definition is None:
                raise ValueError(f"calendar has no definition for mapped period {period_id}")
            ordered_periods = periods_by_day[period_definition.weekday_key]
            position = next(i for i, period in enumerate(ordered_periods) if period.period_id == period_id)
            raw_span = _value(row, "span_periods", "spanPeriods")
            if raw_span is None:
                raw_span = 1
            span = _required_int({"span_periods": raw_span}, ("span_periods",), "span_periods")
            if span < 1 or position + span > len(ordered_periods):
                raise ValueError("candidate span_periods extends beyond its calendar day")
            occupied_period_ids = tuple(p.period_id for p in ordered_periods[position:position + span])
            resolved_rows.append({
                "section_id": section_id,
                "subject_id": subject_id,
                "component_id": component_id,
                "activity_type": activity_type,
                "activity_kind": activity_kind,
                "room_id": room_id,
                "faculty": faculty,
                "weekday_key": period_definition.weekday_key,
                "occupied_period_ids": occupied_period_ids,
                "span": span,
                "resource_ids": _candidate_resource_ids(row),
            })

        canonical_identity_fields = {
            key: resolved_rows[0][key]
            for key in ("subject_id", "component_id", "activity_type", "activity_kind", "room_id", "faculty", "weekday_key", "occupied_period_ids", "span", "resource_ids")
        }
        for resolved in resolved_rows[1:]:
            if any(resolved[key] != value for key, value in canonical_identity_fields.items()):
                raise ValueError(
                    f"rows sharing teaching_session_id {supplied_or_provisional!r} disagree on subject, component, room, faculty, calendar period or span"
                )
        section_ids = tuple(sorted(row["section_id"] for row in resolved_rows))
        if len(set(section_ids)) != len(section_ids):
            raise ValueError(f"candidate session {supplied_or_provisional!r} repeats a section row")
        first_resolved = resolved_rows[0]
        day_iso = calendar.weekday_iso_numbers[first_resolved["weekday_key"]]
        legacy_day = _ISO_TO_DAY[day_iso]
        first_period_id = first_resolved["occupied_period_ids"][0]
        mapped_start = next(p for p in calendar.periods if p.period_id == first_period_id)
        last_period_id = first_resolved["occupied_period_ids"][-1]
        mapped_end = next(p for p in calendar.periods if p.period_id == last_period_id)
        first_date = _first_occurrence(calendar, first_resolved["weekday_key"], recurrence_starts_on)
        if first_date > recurrence_ends_on:
            raise ValueError(f"recurrence interval contains no {legacy_day} occurrence")
        if supplied_or_provisional.startswith("__candidate_row_"):
            candidate_identity = {
                "institution_id": calendar.institution_id,
                "academic_year_id": academic_year_id,
                "sections": section_ids,
                **{key: value for key, value in canonical_identity_fields.items() if key != "faculty"},
                "faculty": [(item.faculty_id, item.role) for item in canonical_identity_fields["faculty"]],
            }
            teaching_session_id = _stable_candidate_id(candidate_identity)
        else:
            teaching_session_id = supplied_or_provisional
        if teaching_session_id in used_ids:
            raise ValueError(f"candidate rows resolve to duplicate teaching_session_id {teaching_session_id!r}")
        used_ids.add(teaching_session_id)
        zone = ZoneInfo(calendar.timezone)
        activity_kind = first_resolved["activity_kind"]
        sessions.append(TeachingSession(
            contract_version="1.1" if activity_kind == "TEACHING_ROOM_PENDING" else "1.0",
            teaching_session_id=teaching_session_id,
            institution_id=calendar.institution_id,
            academic_year_id=academic_year_id,
            calendar_id=calendar.calendar_id,
            calendar_version=calendar.calendar_version,
            policy_version=policy_version,
            data_version=data_version,
            activity_kind=activity_kind,
            activity_type=first_resolved["activity_type"],
            subject_id=first_resolved["subject_id"],
            component_id=first_resolved["component_id"],
            participating_section_ids=section_ids,
            faculty=first_resolved["faculty"],
            venue_id=first_resolved["room_id"],
            resource_ids=first_resolved["resource_ids"],
            weekday_key=first_resolved["weekday_key"],
            occupied_period_ids=first_resolved["occupied_period_ids"],
            starts_at=datetime.combine(first_date, mapped_start.starts_at, tzinfo=zone),
            ends_at=datetime.combine(first_date, mapped_end.ends_at, tzinfo=zone),
            recurrence=SessionRecurrence(
                frequency="WEEKLY",
                weekday_keys=(first_resolved["weekday_key"],),
                starts_on=recurrence_starts_on,
                ends_on=recurrence_ends_on,
            ),
        ))

    return build_session_contract_snapshot(
        calendar=calendar,
        sessions=sessions,
        period_bindings=period_bindings,
        entity_bindings=entity_bindings,
    )
