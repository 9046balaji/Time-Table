"""Independent deterministic checks for canonical teaching-session schedules.

This validator consumes a P04 ``SessionContractSnapshot`` rather than solver
variables or legacy entry rows. It is deliberately pure: it does not mutate
the snapshot, consult a database, or make academic-approval decisions.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.session_contract import CalendarDefinition, TeachingSession, validate_session_against_calendar
from app.services.session_compatibility_bridge import SessionContractSnapshot, verify_snapshot_digest


VenueKind = Literal["PHYSICAL", "VIRTUAL"]
_ISO_TO_DAY = {1: "MON", 2: "TUE", 3: "WED", 4: "THU", 5: "FRI", 6: "SAT", 7: "SUN"}


class CanonicalScheduleViolation(BaseModel):
    """One deterministic failure with stable resource/session witnesses."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    session_ids: tuple[str, ...] = ()
    resource_type: str | None = None
    resource_id: str | None = None
    weekday_key: str | None = None
    period_id: str | None = None


class CanonicalSessionScheduleReport(BaseModel):
    """Outcome of independent canonical schedule validation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["PASS", "FAIL"]
    sessions_evaluated: int = Field(ge=0)
    violations: tuple[CanonicalScheduleViolation, ...] = ()


def _shared_occurrence_exists(left: TeachingSession, right: TeachingSession, calendar: CalendarDefinition) -> bool:
    """Return whether two same-weekday recurrence envelopes share an occurrence."""
    if left.weekday_key != right.weekday_key:
        return False
    starts = max(left.recurrence.starts_on, right.recurrence.starts_on)
    ends = min(left.recurrence.ends_on, right.recurrence.ends_on)
    if starts > ends:
        return False
    iso_day = calendar.weekday_iso_numbers[left.weekday_key]
    if left.recurrence.frequency == "ONCE":
        occurrence = left.recurrence.starts_on
        if occurrence < starts or occurrence > ends:
            return False
        return right.recurrence.frequency == "ONCE" or occurrence.isoweekday() == iso_day
    if right.recurrence.frequency == "ONCE":
        occurrence = right.recurrence.starts_on
        return starts <= occurrence <= ends and occurrence.isoweekday() == iso_day
    first = starts + timedelta(days=(iso_day - starts.isoweekday()) % 7)
    return first <= ends


def _binding_counts(rows, attr: str) -> Counter[int]:
    return Counter(int(getattr(row, attr)) for row in rows)


def validate_canonical_session_schedule(
    snapshot: SessionContractSnapshot,
    *,
    calendar: CalendarDefinition,
    venue_kind_by_id: Mapping[int, VenueKind] | None,
) -> CanonicalSessionScheduleReport:
    """Validate session calendar semantics and section/faculty/room exclusivity.

    ``venue_kind_by_id`` must explicitly classify every used venue as
    ``PHYSICAL`` or ``VIRTUAL``. Only explicitly virtual venues are exempt
    from physical room exclusivity. Missing or invalid bindings produce a
    failing report, never a passing/unknown-suppressed result.
    """
    violations: list[CanonicalScheduleViolation] = []
    sessions = tuple(snapshot.sessions)

    def add(
        code: str,
        message: str,
        *,
        session_ids: tuple[str, ...] = (),
        resource_type: str | None = None,
        resource_id: str | None = None,
        weekday_key: str | None = None,
        period_id: str | None = None,
    ) -> None:
        violations.append(CanonicalScheduleViolation(
            code=code,
            message=message,
            session_ids=session_ids,
            resource_type=resource_type,
            resource_id=resource_id,
            weekday_key=weekday_key,
            period_id=period_id,
        ))

    if calendar != snapshot.calendar:
        add(
            "CALENDAR_IDENTITY_MISMATCH",
            "The explicit calendar does not exactly match the calendar embedded in the session snapshot.",
        )
        return CanonicalSessionScheduleReport(status="FAIL", sessions_evaluated=0, violations=tuple(violations))

    try:
        verify_snapshot_digest(snapshot)
    except (TypeError, ValueError) as exc:
        add("SNAPSHOT_DIGEST_INVALID", str(exc))
        return CanonicalSessionScheduleReport(status="FAIL", sessions_evaluated=0, violations=tuple(violations))

    session_id_counts = Counter(session.teaching_session_id for session in sessions)
    for session_id, count in sorted(session_id_counts.items()):
        if count != 1:
            add(
                "DUPLICATE_SESSION_ID",
                f"Teaching session identity {session_id!r} appears {count} times.",
                session_ids=(session_id,),
                resource_type="SESSION",
                resource_id=session_id,
            )

    section_counts = _binding_counts(snapshot.entity_bindings.sections, "section_id")
    subject_counts = _binding_counts(snapshot.entity_bindings.subjects, "subject_id")
    faculty_counts = _binding_counts(snapshot.entity_bindings.faculty, "faculty_id")
    venue_counts = _binding_counts(snapshot.entity_bindings.venues, "venue_id")
    period_counts = Counter(binding.period_id for binding in snapshot.period_bindings)
    period_definitions = {period.period_id: period for period in calendar.periods}
    period_by_id = {binding.period_id: binding for binding in snapshot.period_bindings}
    used_period_ids = {period_id for session in sessions for period_id in session.occupied_period_ids}
    calendar_period_ids = set(period_definitions)
    snapshot_period_ids = set(period_counts)
    for period_id in sorted(calendar_period_ids - snapshot_period_ids):
        add("PERIOD_BINDING_MISSING", f"Canonical period {period_id} has no legacy period binding.",
            resource_type="PERIOD", resource_id=period_id, period_id=period_id)
    for period_id, count in sorted(period_counts.items()):
        if count != 1:
            add("PERIOD_BINDING_AMBIGUOUS", f"Canonical period {period_id} has {count} legacy period bindings.",
                resource_type="PERIOD", resource_id=period_id, period_id=period_id)
        definition = period_definitions.get(period_id)
        binding = period_by_id[period_id]
        if definition is not None:
            expected_day = _ISO_TO_DAY[calendar.weekday_iso_numbers[definition.weekday_key]]
            if (binding.day != expected_day
                    or (binding.starts_at, binding.ends_at) != (definition.starts_at, definition.ends_at)):
                add("PERIOD_BINDING_MISMATCH",
                    f"Legacy binding for canonical period {period_id} disagrees with its calendar day or time bounds.",
                    resource_type="PERIOD", resource_id=period_id, period_id=period_id)
    for period_id in sorted(snapshot_period_ids - calendar_period_ids):
        add("PERIOD_BINDING_UNKNOWN", f"Period binding {period_id} is absent from the canonical calendar.",
            resource_type="PERIOD", resource_id=period_id, period_id=period_id)
    slot_id_counts = Counter(binding.time_slot_id for binding in snapshot.period_bindings)
    day_period_counts = Counter((binding.day, binding.period) for binding in snapshot.period_bindings)
    for period_id in sorted(used_period_ids):
        if period_counts[period_id] == 0:
            # Already represented in the full-calendar missing list; include a
            # session witness so a caller can identify the affected candidate.
            for session in sessions:
                if period_id in session.occupied_period_ids:
                    add("SESSION_PERIOD_BINDING_MISSING",
                        f"Session {session.teaching_session_id} uses period {period_id} without a unique binding.",
                        session_ids=(session.teaching_session_id,), resource_type="PERIOD",
                        resource_id=period_id, weekday_key=session.weekday_key, period_id=period_id)
    for binding in snapshot.period_bindings:
        if slot_id_counts[binding.time_slot_id] != 1 or day_period_counts[(binding.day, binding.period)] != 1:
            if binding.period_id in used_period_ids:
                add("PERIOD_BINDING_AMBIGUOUS",
                    f"Period {binding.period_id} shares a legacy slot ID or day/period coordinate.",
                    resource_type="PERIOD", resource_id=binding.period_id, period_id=binding.period_id)
    used_venue_ids = {session.venue_id for session in sessions if session.venue_id is not None}
    bound_venue_ids = {item.venue_id for item in snapshot.entity_bindings.venues}
    venue_kinds = venue_kind_by_id if venue_kind_by_id is not None else {}
    for venue_id in sorted(used_venue_ids):
        if venue_counts[venue_id] != 1:
            add(
                "VENUE_BINDING_MISSING" if venue_counts[venue_id] == 0 else "VENUE_BINDING_AMBIGUOUS",
                f"Venue {venue_id} must have exactly one entity binding.",
                resource_type="VENUE",
                resource_id=str(venue_id),
            )
        if venue_id not in venue_kinds:
            add(
                "VENUE_KIND_BINDING_MISSING",
                f"Venue {venue_id} has no explicit PHYSICAL/VIRTUAL classification.",
                resource_type="VENUE",
                resource_id=str(venue_id),
            )
        elif venue_kinds[venue_id] not in {"PHYSICAL", "VIRTUAL"}:
            add(
                "VENUE_KIND_BINDING_INVALID",
                f"Venue {venue_id} has an invalid kind; expected PHYSICAL or VIRTUAL.",
                resource_type="VENUE",
                resource_id=str(venue_id),
            )
        if venue_id not in bound_venue_ids:
            # Preserve a distinct witness when the kind map names a venue that
            # is absent from the canonical entity bindings.
            if venue_counts[venue_id] == 0:
                add(
                    "VENUE_ENTITY_UNBOUND",
                    f"Venue {venue_id} referenced by a session is absent from canonical entity bindings.",
                    resource_type="VENUE",
                    resource_id=str(venue_id),
                )

    valid_sessions: list[TeachingSession] = []
    for session in sessions:
        sid = session.teaching_session_id
        try:
            validate_session_against_calendar(calendar, session)
        except (TypeError, ValueError) as exc:
            add(
                "SESSION_CALENDAR_INVALID",
                str(exc),
                session_ids=(sid,),
                resource_type="SESSION",
                resource_id=sid,
                weekday_key=session.weekday_key,
            )
            continue

        session_bindings_valid = True
        for section_id in session.participating_section_ids:
            if section_counts[section_id] != 1:
                code = "SECTION_BINDING_MISSING" if section_counts[section_id] == 0 else "SECTION_BINDING_AMBIGUOUS"
                add(code, f"Section {section_id} must have exactly one entity binding.",
                    session_ids=(sid,), resource_type="SECTION", resource_id=str(section_id),
                    weekday_key=session.weekday_key)
                session_bindings_valid = False
        if session.subject_id is not None and subject_counts[session.subject_id] != 1:
            code = "SUBJECT_BINDING_MISSING" if subject_counts[session.subject_id] == 0 else "SUBJECT_BINDING_AMBIGUOUS"
            add(code, f"Subject {session.subject_id} must have exactly one entity binding.",
                session_ids=(sid,), resource_type="SUBJECT", resource_id=str(session.subject_id),
                weekday_key=session.weekday_key)
            session_bindings_valid = False
        for assignment in session.faculty:
            if faculty_counts[assignment.faculty_id] != 1:
                code = "FACULTY_BINDING_MISSING" if faculty_counts[assignment.faculty_id] == 0 else "FACULTY_BINDING_AMBIGUOUS"
                add(code, f"Faculty {assignment.faculty_id} must have exactly one entity binding.",
                    session_ids=(sid,), resource_type="FACULTY", resource_id=str(assignment.faculty_id),
                    weekday_key=session.weekday_key)
                session_bindings_valid = False
        if session.venue_id is None or venue_counts[session.venue_id] != 1:
            session_bindings_valid = False
        if session.venue_id is not None and venue_kinds.get(session.venue_id) not in {"PHYSICAL", "VIRTUAL"}:
            session_bindings_valid = False
        if session_bindings_valid:
            valid_sessions.append(session)

    for index, left in enumerate(valid_sessions):
        for right in valid_sessions[index + 1:]:
            common_periods = sorted(set(left.occupied_period_ids) & set(right.occupied_period_ids))
            if not common_periods or not _shared_occurrence_exists(left, right, calendar):
                continue
            pair_ids = (left.teaching_session_id, right.teaching_session_id)
            for period_id in common_periods:
                shared_sections = sorted(set(left.participating_section_ids) & set(right.participating_section_ids))
                for section_id in shared_sections:
                    add(
                        "SECTION_EXCLUSIVITY",
                        f"Section {section_id} is assigned to overlapping teaching sessions.",
                        session_ids=pair_ids,
                        resource_type="SECTION",
                        resource_id=str(section_id),
                        weekday_key=left.weekday_key,
                        period_id=period_id,
                    )
                left_faculty = {item.faculty_id for item in left.faculty}
                right_faculty = {item.faculty_id for item in right.faculty}
                for faculty_id in sorted(left_faculty & right_faculty):
                    add(
                        "FACULTY_EXCLUSIVITY",
                        f"Faculty {faculty_id} is assigned to overlapping teaching sessions.",
                        session_ids=pair_ids,
                        resource_type="FACULTY",
                        resource_id=str(faculty_id),
                        weekday_key=left.weekday_key,
                        period_id=period_id,
                    )
                left_venue = left.venue_id
                right_venue = right.venue_id
                if (left_venue is not None and left_venue == right_venue
                        and venue_kinds.get(left_venue) == "PHYSICAL"):
                    add(
                        "PHYSICAL_VENUE_EXCLUSIVITY",
                        f"Physical venue {left_venue} is assigned to overlapping teaching sessions.",
                        session_ids=pair_ids,
                        resource_type="VENUE",
                        resource_id=str(left_venue),
                        weekday_key=left.weekday_key,
                        period_id=period_id,
                    )

    return CanonicalSessionScheduleReport(
        status="FAIL" if violations else "PASS",
        sessions_evaluated=len(sessions),
        violations=tuple(violations),
    )
