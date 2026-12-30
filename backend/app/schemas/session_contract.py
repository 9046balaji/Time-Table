"""Versioned canonical calendar and teaching-session contracts.

These types are an additive boundary model. They deliberately do not replace
the legacy ``TimeSlot``/``TimetableEntry`` persistence representation yet.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


CONTRACT_VERSION = "1.0"


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CalendarPeriod(ContractModel):
    period_id: str = Field(min_length=1, max_length=100)
    weekday_key: str = Field(min_length=1, max_length=40)
    # Ordering is explicit. It need not be contiguous or start at one.
    order_index: int = Field(ge=0)
    label: str = Field(min_length=1, max_length=80)
    starts_at: time
    ends_at: time

    @model_validator(mode="after")
    def valid_period_interval(self) -> "CalendarPeriod":
        if self.starts_at >= self.ends_at:
            raise ValueError("period starts_at must be earlier than ends_at")
        return self


class CalendarBreak(ContractModel):
    break_id: str = Field(min_length=1, max_length=100)
    weekday_key: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=80)
    starts_at: time
    ends_at: time

    @model_validator(mode="after")
    def valid_break_interval(self) -> "CalendarBreak":
        if self.starts_at >= self.ends_at:
            raise ValueError("break starts_at must be earlier than ends_at")
        return self


class CalendarDefinition(ContractModel):
    contract_version: Literal["1.0", "1.1"] = CONTRACT_VERSION
    calendar_id: str = Field(min_length=1, max_length=100)
    calendar_version: str = Field(min_length=1, max_length=60)
    institution_id: int = Field(gt=0)
    timezone: str = Field(min_length=1, max_length=100)
    valid_from: date
    valid_to: date
    weekday_keys: tuple[str, ...] = Field(min_length=1)
    # Binds institution-defined day labels to Gregorian dates without
    # restricting labels to MON-SAT or requiring every ISO weekday.
    weekday_iso_numbers: dict[str, int]
    periods: tuple[CalendarPeriod, ...] = Field(min_length=1)
    breaks: tuple[CalendarBreak, ...] = ()

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"unknown IANA timezone: {value}") from exc
        return value

    @model_validator(mode="after")
    def validate_calendar(self) -> "CalendarDefinition":
        if self.valid_from > self.valid_to:
            raise ValueError("calendar valid_from must not follow valid_to")
        if len(set(self.weekday_keys)) != len(self.weekday_keys):
            raise ValueError("weekday_keys must be unique")
        allowed_days = set(self.weekday_keys)
        if set(self.weekday_iso_numbers) != allowed_days:
            raise ValueError("weekday_iso_numbers must map every declared weekday key exactly once")
        if any(number < 1 or number > 7 for number in self.weekday_iso_numbers.values()):
            raise ValueError("weekday ISO numbers must be in the range 1..7")
        if len(set(self.weekday_iso_numbers.values())) != len(self.weekday_iso_numbers):
            raise ValueError("weekday keys cannot map to the same ISO weekday")
        if any(p.weekday_key not in allowed_days for p in self.periods):
            raise ValueError("every period weekday_key must be declared by the calendar")
        if any(b.weekday_key not in allowed_days for b in self.breaks):
            raise ValueError("every break weekday_key must be declared by the calendar")
        period_ids = [p.period_id for p in self.periods]
        if len(set(period_ids)) != len(period_ids):
            raise ValueError("period_id values must be unique within a calendar")
        break_ids = [b.break_id for b in self.breaks]
        if len(set(break_ids)) != len(break_ids):
            raise ValueError("break_id values must be unique within a calendar")
        for weekday in self.weekday_keys:
            periods = sorted((p for p in self.periods if p.weekday_key == weekday), key=lambda p: p.order_index)
            if len({p.order_index for p in periods}) != len(periods):
                raise ValueError(f"period order_index values must be unique on {weekday}")
            for left, right in zip(periods, periods[1:]):
                if left.ends_at > right.starts_at:
                    raise ValueError(f"period intervals overlap on {weekday}")
            breaks = [b for b in self.breaks if b.weekday_key == weekday]
            for brk in breaks:
                if any(p.starts_at < brk.ends_at and brk.starts_at < p.ends_at for p in periods):
                    raise ValueError(f"break {brk.break_id} overlaps a teaching period on {weekday}")
            for i, left in enumerate(breaks):
                for right in breaks[i + 1 :]:
                    if left.starts_at < right.ends_at and right.starts_at < left.ends_at:
                        raise ValueError(f"break intervals overlap on {weekday}")
        return self

    def periods_for(self, weekday_key: str) -> tuple[CalendarPeriod, ...]:
        return tuple(sorted(
            (p for p in self.periods if p.weekday_key == weekday_key),
            key=lambda period: period.order_index,
        ))


class FacultyAssignment(ContractModel):
    faculty_id: int = Field(gt=0)
    role: str = Field(min_length=1, max_length=40)


class SessionRecurrence(ContractModel):
    frequency: Literal["WEEKLY", "ONCE"]
    weekday_keys: tuple[str, ...] = ()
    starts_on: date
    ends_on: date

    @model_validator(mode="after")
    def valid_recurrence(self) -> "SessionRecurrence":
        if self.starts_on > self.ends_on:
            raise ValueError("recurrence starts_on must not follow ends_on")
        if self.frequency == "WEEKLY" and not self.weekday_keys:
            raise ValueError("weekly recurrence requires at least one weekday_key")
        if self.frequency == "ONCE" and len(self.weekday_keys) > 1:
            raise ValueError("once recurrence accepts at most one weekday_key")
        if len(set(self.weekday_keys)) != len(self.weekday_keys):
            raise ValueError("recurrence weekday_keys must be unique")
        return self


class TeachingSession(ContractModel):
    contract_version: Literal["1.0", "1.1"] = CONTRACT_VERSION
    teaching_session_id: str = Field(min_length=1, max_length=120)
    institution_id: int = Field(gt=0)
    academic_year_id: int = Field(gt=0)
    calendar_id: str = Field(min_length=1, max_length=100)
    calendar_version: str = Field(min_length=1, max_length=60)
    policy_version: str = Field(min_length=1, max_length=100)
    data_version: str = Field(min_length=1, max_length=100)
    activity_kind: Literal["TEACHING", "TEACHING_ROOM_PENDING", "PROTECTED_NON_TEACHING"]
    activity_type: str = Field(min_length=1, max_length=40)
    subject_id: int | None = Field(default=None, gt=0)
    component_id: str | None = Field(default=None, min_length=1, max_length=120)
    participating_section_ids: tuple[int, ...] = ()
    faculty: tuple[FacultyAssignment, ...] = ()
    venue_id: int | None = Field(default=None, gt=0)
    resource_ids: tuple[str, ...] = ()
    weekday_key: str = Field(min_length=1, max_length=40)
    occupied_period_ids: tuple[str, ...] = Field(min_length=1)
    starts_at: datetime
    ends_at: datetime
    recurrence: SessionRecurrence
    protected_authority: str | None = Field(default=None, min_length=1, max_length=2000)
    protected_reason: str | None = Field(default=None, min_length=1, max_length=2000)

    @model_validator(mode="after")
    def valid_session_shape(self) -> "TeachingSession":
        if not self.participating_section_ids and self.activity_kind in {"TEACHING", "TEACHING_ROOM_PENDING"}:
            raise ValueError("teaching sessions require at least one participating section")
        if len(set(self.participating_section_ids)) != len(self.participating_section_ids):
            raise ValueError("participating_section_ids must be unique")
        faculty_ids = [item.faculty_id for item in self.faculty]
        if len(set(faculty_ids)) != len(faculty_ids):
            raise ValueError("faculty assignments must not duplicate a faculty_id")
        if len(set(self.occupied_period_ids)) != len(self.occupied_period_ids):
            raise ValueError("occupied_period_ids must be unique")
        if self.starts_at.tzinfo is None or self.starts_at.utcoffset() is None:
            raise ValueError("session starts_at must be timezone-aware")
        if self.ends_at.tzinfo is None or self.ends_at.utcoffset() is None:
            raise ValueError("session ends_at must be timezone-aware")
        if self.starts_at.astimezone(timezone.utc) >= self.ends_at.astimezone(timezone.utc):
            raise ValueError("session starts_at instant must be earlier than ends_at instant")
        if self.activity_kind in {"TEACHING", "TEACHING_ROOM_PENDING"}:
            if self.subject_id is None or self.component_id is None:
                raise ValueError("teaching sessions require subject_id and component_id")
            if self.protected_authority or self.protected_reason:
                raise ValueError("teaching sessions cannot carry protected-activity authority")
            if self.activity_kind == "TEACHING":
                if not self.faculty:
                    raise ValueError("teaching sessions require explicit faculty assignments")
                if self.venue_id is None:
                    raise ValueError("teaching sessions require an explicit venue_id (use a declared virtual venue)")
            else:
                if self.venue_id is not None:
                    raise ValueError("roomless teaching sessions require venue_id to be None")
        else:
            if not self.protected_authority or not self.protected_reason:
                raise ValueError("protected non-teaching activity requires authority and reason")
            if self.subject_id is not None or self.component_id is not None:
                raise ValueError("protected non-teaching activity cannot disguise curriculum demand")
        if self.weekday_key not in self.recurrence.weekday_keys:
            raise ValueError("session weekday_key must be included in recurrence.weekday_keys")
        if self.recurrence.frequency == "WEEKLY" and self.recurrence.weekday_keys != (self.weekday_key,):
            raise ValueError("weekly session recurrence must contain exactly its session weekday_key")
        if self.recurrence.frequency == "ONCE" and (
            self.recurrence.weekday_keys != (self.weekday_key,)
            or self.recurrence.starts_on != self.recurrence.ends_on
        ):
            raise ValueError("once session recurrence must name one weekday and one exact date")
        return self


class PeriodProjection(ContractModel):
    """One stored timetable row projected to a canonical period identity."""

    legacy_time_slot_id: int = Field(gt=0)
    period_id: str = Field(min_length=1, max_length=100)
    teaching_session_id: str = Field(min_length=1, max_length=120)
    ordinal: int = Field(ge=0)


def validate_session_against_calendar(
    calendar: CalendarDefinition,
    session: TeachingSession,
    *,
    max_practical_periods: int = 2,
) -> TeachingSession:
    """Validate all period/resource-independent invariants for one session.

    Raises ``ValueError`` for missing, out-of-order, non-consecutive, break-
    crossing, version-mismatched or time-mismatched calendar mappings.
    """
    if session.institution_id != calendar.institution_id:
        raise ValueError("session and calendar institutions do not match")
    if (session.calendar_id, session.calendar_version) != (calendar.calendar_id, calendar.calendar_version):
        raise ValueError("session references a different calendar identity/version")
    if session.weekday_key not in calendar.weekday_keys:
        raise ValueError("session weekday_key is not declared by its calendar")
    if session.recurrence.starts_on < calendar.valid_from or session.recurrence.ends_on > calendar.valid_to:
        raise ValueError("session recurrence falls outside calendar validity")
    if session.recurrence.weekday_keys != (session.weekday_key,):
        raise ValueError("session recurrence must contain exactly its session weekday_key")
    if session.weekday_key not in calendar.weekday_keys:
        raise ValueError("session recurrence contains an unknown calendar weekday")
    first_matching_date = session.recurrence.starts_on + timedelta(
        days=(calendar.weekday_iso_numbers[session.weekday_key] - session.recurrence.starts_on.isoweekday()) % 7
    )
    if first_matching_date > session.recurrence.ends_on:
        raise ValueError("recurrence date range contains no occurrence for the session weekday")

    by_id = {period.period_id: period for period in calendar.periods}
    try:
        periods = [by_id[period_id] for period_id in session.occupied_period_ids]
    except KeyError as exc:
        raise ValueError(f"unknown occupied period_id: {exc.args[0]}") from exc
    if any(period.weekday_key != session.weekday_key for period in periods):
        raise ValueError("all occupied periods must belong to the session weekday")
    ordered = list(calendar.periods_for(session.weekday_key))
    positions = {period.period_id: index for index, period in enumerate(ordered)}
    if [positions[p.period_id] for p in periods] != sorted(positions[p.period_id] for p in periods):
        raise ValueError("occupied_period_ids must follow calendar order")
    if any(right != left + 1 for left, right in zip(
        [positions[p.period_id] for p in periods],
        [positions[p.period_id] for p in periods][1:],
    )):
        raise ValueError("one teaching session must occupy consecutive calendar periods")

    day_breaks = [brk for brk in calendar.breaks if brk.weekday_key == session.weekday_key]
    starts_local = session.starts_at.astimezone(ZoneInfo(calendar.timezone))
    ends_local = session.ends_at.astimezone(ZoneInfo(calendar.timezone))
    if starts_local.date() != ends_local.date():
        raise ValueError("one teaching session cannot cross a local calendar date")
    if session.recurrence.frequency == "ONCE" and starts_local.date() != session.recurrence.starts_on:
        raise ValueError("once occurrence date must equal its single recurrence date")
    if starts_local.date() < session.recurrence.starts_on or starts_local.date() > session.recurrence.ends_on:
        raise ValueError("concrete session occurrence is outside its recurrence date range")
    if starts_local.date().isoweekday() != calendar.weekday_iso_numbers[session.weekday_key]:
        raise ValueError("concrete occurrence date does not match the calendar weekday_key")
    if starts_local.time().replace(tzinfo=None) != periods[0].starts_at:
        raise ValueError("session start does not match its first occupied period")
    if ends_local.time().replace(tzinfo=None) != periods[-1].ends_at:
        raise ValueError("session end does not match its last occupied period")
    for brk in day_breaks:
        if starts_local.time().replace(tzinfo=None) < brk.ends_at and brk.starts_at < ends_local.time().replace(tzinfo=None):
            raise ValueError(f"session crosses protected break {brk.break_id}")
    if max_practical_periods < 1:
        raise ValueError("max_practical_periods must be >= 1")
    if (
        session.activity_kind == "TEACHING"
        and session.activity_type.upper() in {"P", "PRACTICAL", "LAB"}
        and len(periods) > max_practical_periods
    ):
        if max_practical_periods == 2:
            raise ValueError("practical/lab sessions are limited to two continuous periods")
        raise ValueError(
            f"practical/lab sessions are limited to {max_practical_periods} continuous periods"
        )
    return session


def legacy_slot_to_period_projection(
    *,
    legacy_time_slot_id: int,
    teaching_session_id: str,
    ordinal: int,
    canonical_period_by_legacy_id: dict[int, str],
) -> PeriodProjection:
    """Map a legacy time slot only when an explicit canonical mapping exists."""
    if legacy_time_slot_id not in canonical_period_by_legacy_id:
        raise ValueError(f"legacy time_slot_id {legacy_time_slot_id} has no canonical period mapping")
    period_id = canonical_period_by_legacy_id[legacy_time_slot_id]
    if not period_id:
        raise ValueError(f"legacy time_slot_id {legacy_time_slot_id} maps to an empty period_id")
    return PeriodProjection(
        legacy_time_slot_id=legacy_time_slot_id,
        period_id=period_id,
        teaching_session_id=teaching_session_id,
        ordinal=ordinal,
    )


def session_to_legacy_slot_projections(
    session: TeachingSession,
    *,
    legacy_time_slot_by_period_id: dict[str, int],
) -> tuple[PeriodProjection, ...]:
    """Project every occupied period to a legacy slot row, without dropping spans.

    The mapping must cover the whole session and be one-to-one. This is a
    representation adapter only; it does not create or persist ORM rows.
    """
    missing = [period_id for period_id in session.occupied_period_ids if period_id not in legacy_time_slot_by_period_id]
    if missing:
        raise ValueError(f"canonical period IDs have no legacy slot mapping: {', '.join(missing)}")
    slot_ids = [legacy_time_slot_by_period_id[period_id] for period_id in session.occupied_period_ids]
    if any(slot_id <= 0 for slot_id in slot_ids):
        raise ValueError("legacy slot mappings must use positive IDs")
    if len(set(slot_ids)) != len(slot_ids):
        raise ValueError("multiple canonical periods cannot map to the same legacy time_slot_id")
    return tuple(
        PeriodProjection(
            legacy_time_slot_id=legacy_time_slot_by_period_id[period_id],
            period_id=period_id,
            teaching_session_id=session.teaching_session_id,
            ordinal=ordinal,
        )
        for ordinal, period_id in enumerate(session.occupied_period_ids)
    )
