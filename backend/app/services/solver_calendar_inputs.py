"""Translate a tenant's persisted calendar into legacy CP-SAT slot inputs."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import time
from types import SimpleNamespace
from typing import Any
from app.core.calendar_limits import MAX_CALENDAR_PERIODS


SOLVER_DAY_ORDER = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
ALL_WEEKDAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
_DAY_ALIASES = {
    "MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
    "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT",
    "SUNDAY": "SUN",
}


class InvalidSolverCalendar(ValueError):
    """The institution calendar or persisted period rows are inconsistent."""


def validate_legacy_solver_time_slots(rows: Any, *, include_sunday: bool = False,
                                      max_period: int = 8) -> set[tuple[str, int]]:
    """Validate coordinates passed directly to the legacy six-day/eight-period solvers.

    This accepts partial grids for small synthetic tests, but rejects coordinates
    that the solver's static day/period rules cannot represent. Blocked rows are
    validated for uniqueness and omitted from the returned available set.
    """
    if not isinstance(rows, list) or not rows:
        raise InvalidSolverCalendar("An explicit non-empty solver time-slot list is required")
    seen: set[tuple[str, int]] = set()
    available: set[tuple[str, int]] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise InvalidSolverCalendar(f"Solver time-slot row {index} must be a mapping")
        raw_day = str(row.get("day") or "").strip().upper()
        day = _DAY_ALIASES.get(raw_day, raw_day)
        if day not in (ALL_WEEKDAYS if include_sunday else SOLVER_DAY_ORDER):
            raise InvalidSolverCalendar(f"Legacy solver does not support weekday {raw_day!r}")
        raw_period = row.get("period")
        if raw_period in (None, 0):
            if row.get("is_blocked") is not True:
                raise InvalidSolverCalendar(f"Solver time-slot row {index} has no teaching period")
            continue
        if isinstance(raw_period, bool):
            raise InvalidSolverCalendar(f"Solver time-slot row {index} has an invalid period")
        try:
            period = int(raw_period)
        except (TypeError, ValueError, OverflowError) as exc:
            raise InvalidSolverCalendar(f"Solver time-slot row {index} has an invalid period") from exc
        if str(raw_period).strip() not in {str(period), f"{period}.0"} or not 1 <= period <= max_period:
            raise InvalidSolverCalendar(
                f"Legacy solver supports teaching periods 1–{max_period}; got {raw_period!r} on {day}"
            )
        coordinate = (day, period)
        if coordinate in seen:
            raise InvalidSolverCalendar(f"Duplicate solver time-slot coordinate {day} P{period}")
        seen.add(coordinate)
        if row.get("is_blocked") is not True:
            available.add(coordinate)
    if not available:
        raise InvalidSolverCalendar("Solver calendar has no available teaching coordinates")
    return available


@dataclass(frozen=True)
class SolverCalendarInputs:
    """Numbered teaching slots plus separately preserved blocked intervals."""

    teaching_slots: list[dict[str, Any]]
    blocked_intervals: list[dict[str, Any]]


def normalize_working_days(value: Any) -> tuple[str, ...]:
    days = value
    if isinstance(days, str):
        try:
            days = json.loads(days)
        except (TypeError, ValueError) as exc:
            raise InvalidSolverCalendar("Institution working_days must be a JSON array") from exc
    if not isinstance(days, Sequence) or isinstance(days, (bytes, bytearray)):
        raise InvalidSolverCalendar("Institution working_days must be an ordered list of weekdays")
    normalized = tuple(_DAY_ALIASES.get(str(day).strip().upper(), str(day).strip().upper()) for day in days)
    if not normalized or len(set(normalized)) != len(normalized):
        raise InvalidSolverCalendar("Institution working_days must be non-empty and contain no duplicates")
    unsupported = sorted(set(normalized) - set(SOLVER_DAY_ORDER))
    if unsupported:
        raise InvalidSolverCalendar(f"Legacy CP-SAT does not support weekdays: {unsupported}")
    return tuple(day for day in SOLVER_DAY_ORDER if day in normalized)


def build_solver_calendar_inputs(institution: Any, rows: Sequence[Any]) -> SolverCalendarInputs:
    """Build exact tenant slot inputs and reject missing/duplicate/out-of-calendar rows."""
    days = normalize_working_days(getattr(institution, "working_days", None))
    periods_per_day = getattr(institution, "daily_periods", None)
    if isinstance(periods_per_day, bool):
        raise InvalidSolverCalendar("Institution daily_periods must be a positive integer")
    try:
        periods = int(periods_per_day)
    except (TypeError, ValueError, OverflowError) as exc:
        raise InvalidSolverCalendar("Institution daily_periods must be a positive integer") from exc
    if periods < 1 or periods > 8 or str(periods_per_day).strip() not in {str(periods), f"{periods}.0"}:
        raise InvalidSolverCalendar("The legacy CP-SAT slot model supports 1–8 periods per teaching day")

    expected = {(day, period) for day in days for period in range(1, periods + 1)}
    by_coordinate: dict[tuple[str, int], Any] = {}
    break_rows: list[Any] = []
    for row in rows:
        day = _DAY_ALIASES.get(str(getattr(row, "day", "")).strip().upper(), str(getattr(row, "day", "")).strip().upper())
        raw_period = getattr(row, "period", None)
        if isinstance(raw_period, bool):
            raise InvalidSolverCalendar("Time slot periods must be integers")
        if raw_period in (None, 0):
            label = str(getattr(row, "slot_label", "") or "").strip()
            starts_at = getattr(row, "start_time", None)
            ends_at = getattr(row, "end_time", None)
            if day not in days or not bool(getattr(row, "is_blocked", False)) or not label:
                raise InvalidSolverCalendar(
                    "Non-teaching calendar rows require a configured weekday, blocked status, and a label"
                )
            if not isinstance(starts_at, time) or not isinstance(ends_at, time) or starts_at >= ends_at:
                raise InvalidSolverCalendar(f"Blocked calendar row {label!r} needs valid increasing time bounds")
            break_rows.append(row)
            continue
        try:
            period = int(raw_period)
        except (TypeError, ValueError, OverflowError) as exc:
            raise InvalidSolverCalendar("Time slot periods must be integers") from exc
        if str(raw_period).strip() not in {str(period), f"{period}.0"}:
            raise InvalidSolverCalendar("Time slot periods must be exact integers")
        if int(getattr(row, "coordinate_span", 1) or 1) != 1:
            raise InvalidSolverCalendar(
                "Composite calendar coordinates require the dynamic solver calendar path"
            )
        coordinate = (day, period)
        if coordinate not in expected:
            raise InvalidSolverCalendar(f"Time slot {coordinate!r} is outside the institution calendar")
        if coordinate in by_coordinate:
            raise InvalidSolverCalendar(f"Institution calendar has duplicate time slot {coordinate!r}")
        by_coordinate[coordinate] = row

    missing = sorted(expected - set(by_coordinate), key=lambda item: (SOLVER_DAY_ORDER.index(item[0]), item[1]))
    if missing:
        raise InvalidSolverCalendar(f"Institution calendar is missing persisted time slots: {missing[:8]}")

    for teaching_row in by_coordinate.values():
        teaching_start = getattr(teaching_row, "start_time", None)
        teaching_end = getattr(teaching_row, "end_time", None)
        if not isinstance(teaching_start, time) or not isinstance(teaching_end, time) or teaching_start >= teaching_end:
            raise InvalidSolverCalendar("Teaching period rows need valid increasing time bounds")

    # A break/lunch row may be represented with a NULL period. Retain it as
    # blocked diagnostic input, and ensure its exact clock interval does not
    # overlap any teaching period. Blocked numbered periods remain in the
    # normal grid above and are never filtered out by this special case.
    for break_row in break_rows:
        day = _DAY_ALIASES.get(str(getattr(break_row, "day", "")).strip().upper(), str(getattr(break_row, "day", "")).strip().upper())
        break_start = getattr(break_row, "start_time")
        break_end = getattr(break_row, "end_time")
        for (slot_day, _period), teaching_row in by_coordinate.items():
            if slot_day != day:
                continue
            teaching_start = getattr(teaching_row, "start_time")
            teaching_end = getattr(teaching_row, "end_time")
            if max(break_start, teaching_start) < min(break_end, teaching_end):
                raise InvalidSolverCalendar(
                    f"Blocked calendar interval {getattr(break_row, 'slot_label', '')!r} overlaps teaching periods on {day}"
                )

    solver_rows = [
        {
            "id": by_coordinate[(day, period)].id,
            "shift_id": str(getattr(by_coordinate[(day, period)], "shift_id", None) or getattr(by_coordinate[(day, period)], "shift_code", None) or "REGULAR").strip().upper(),
            "day": day,
            "period": period,
            "slot_name": getattr(by_coordinate[(day, period)], "slot_label", None) or f"P{period}",
            "start_time": by_coordinate[(day, period)].start_time.strftime("%H:%M"),
            "end_time": by_coordinate[(day, period)].end_time.strftime("%H:%M"),
            "duration_minutes": int((
                by_coordinate[(day, period)].end_time.hour * 60
                + by_coordinate[(day, period)].end_time.minute
            ) - (
                by_coordinate[(day, period)].start_time.hour * 60
                + by_coordinate[(day, period)].start_time.minute
            )),
            "coordinate_span": int(getattr(by_coordinate[(day, period)], "coordinate_span", 1) or 1),
            "is_blocked": bool(getattr(by_coordinate[(day, period)], "is_blocked", False)),
        }
        for day in days
        for period in range(1, periods + 1)
    ]
    blocked_intervals = [
        {
            "id": row.id,
            "shift_id": str(getattr(row, "shift_id", None) or getattr(row, "shift_code", None) or "REGULAR").strip().upper(),
            "day": _DAY_ALIASES.get(str(row.day).strip().upper(), str(row.day).strip().upper()),
            "period": None,
            "slot_name": str(row.slot_label).strip(),
            "start_time": row.start_time.strftime("%H:%M"),
            "end_time": row.end_time.strftime("%H:%M"),
            "duration_minutes": int(
                row.end_time.hour * 60 + row.end_time.minute
                - row.start_time.hour * 60 - row.start_time.minute
            ),
            "interval_type": _decode_interval_type(row),
            "is_blocked": True,
        }
        for row in break_rows
    ]
    return SolverCalendarInputs(teaching_slots=solver_rows, blocked_intervals=blocked_intervals)


def build_solver_time_slots(institution: Any, rows: Sequence[Any]) -> list[dict[str, Any]]:
    """Compatibility helper returning only numbered solver-domain slots."""
    return build_solver_calendar_inputs(institution, rows).teaching_slots


def build_synthetic_solver_time_slots(
    working_days: Sequence[str] = SOLVER_DAY_ORDER,
    daily_periods: int = 8,
) -> list[dict[str, Any]]:
    """Build an explicit synthetic grid through the same validation path.

    This helper is only for isolated SQLite fallback and benchmark fixtures;
    it must not stand in for a persisted tenant calendar.
    """
    if not isinstance(working_days, Sequence) or isinstance(working_days, (str, bytes, bytearray)):
        raise InvalidSolverCalendar("Synthetic working_days must be an ordered weekday list")
    if type(daily_periods) is not int or not 1 <= daily_periods <= 8:
        raise InvalidSolverCalendar("The synthetic legacy calendar supports 1–8 periods per day")
    institution = SimpleNamespace(working_days=list(working_days), daily_periods=daily_periods)
    rows = []
    for day in working_days:
        for period in range(1, daily_periods + 1):
            start_minutes = 8 * 60 + 15 + (period - 1) * 60
            start_hour, start_minute = divmod(start_minutes, 60)
            end_hour, end_minute = divmod(start_minutes + 50, 60)
            rows.append(SimpleNamespace(
                id=f"SYNTHETIC_{day.upper()}_{period}",
                day=day.upper(),
                period=period,
                slot_label=f"P{period}",
                start_time=time(start_hour, start_minute),
                end_time=time(end_hour, end_minute),
                is_blocked=False,
            ))
    return build_solver_calendar_inputs(institution, rows).teaching_slots


async def load_tenant_solver_calendar_inputs(
    session: Any,
    institution_id: int,
    *,
    shift_id: str | None = None,
    academic_year_id: int | None = None,
    allow_dynamic: bool = False,
) -> SolverCalendarInputs:
    """Load both teaching slots and breaks from one scoped tenant calendar."""
    from sqlalchemy import select
    from app.models.institution import Institution
    from app.models.institution_config import InstitutionPeriodConfig
    from app.models.time_slot import TimeSlot

    if type(institution_id) is not int or institution_id < 1:
        raise InvalidSolverCalendar("A positive authenticated institution ID is required")
    institution = (await session.execute(select(Institution).where(
        Institution.id == institution_id,
        Institution.is_active.is_(True),
    ))).scalar_one_or_none()
    if institution is None:
        raise InvalidSolverCalendar("The authenticated institution calendar is unavailable")

    if allow_dynamic:
        pc_stmt = select(InstitutionPeriodConfig).where(InstitutionPeriodConfig.institution_id == institution_id)
        if academic_year_id is not None:
            pc_stmt = pc_stmt.where(
                (InstitutionPeriodConfig.academic_year_id == academic_year_id)
                | InstitutionPeriodConfig.academic_year_id.is_(None)
            )
        if shift_id:
            pc_stmt = pc_stmt.where(InstitutionPeriodConfig.shift_id == shift_id.strip().upper())
        pc_rows = (
            await session.execute(pc_stmt.order_by(InstitutionPeriodConfig.day, InstitutionPeriodConfig.period, InstitutionPeriodConfig.start_time))
        ).scalars().all()
        if academic_year_id is not None:
            configured_year_shifts = {
                row.shift_id for row in pc_rows if row.academic_year_id == academic_year_id
            }
            pc_rows = [
                row for row in pc_rows
                if row.academic_year_id == academic_year_id
                or row.shift_id not in configured_year_shifts
            ]
        if pc_rows:
            scoped_rows = [
                row for row in pc_rows
                if not shift_id or str(row.shift_id).strip().upper() == shift_id.strip().upper()
            ]
            day_rank = {day: idx for idx, day in enumerate(ALL_WEEKDAYS)}
            calendar_days = sorted(
                {str(row.day).strip().upper() for row in scoped_rows},
                key=lambda day: day_rank.get(day, len(day_rank)),
            )
            return build_dynamic_timegrid_inputs(
                institution,
                pc_rows,
                shift_id=shift_id,
                working_days=calendar_days or None,
            )

    slot_stmt = select(TimeSlot).where(TimeSlot.institution_id == institution_id)
    if academic_year_id is not None:
        normalized_shift = str(shift_id or "REGULAR").strip().upper()
        slot_stmt = slot_stmt.where(
            TimeSlot.academic_year_id == academic_year_id,
            TimeSlot.shift_code == normalized_shift,
        )
        rows = (await session.execute(slot_stmt.order_by(TimeSlot.day, TimeSlot.period, TimeSlot.start_time))).scalars().all()
        # Global institution-wide calendars (academic_year_id IS NULL) are a safe
        # fallback for the exact same shift_code when this year has no override rows.
        if not rows:
            rows = (await session.execute(select(TimeSlot).where(
                TimeSlot.institution_id == institution_id,
                TimeSlot.academic_year_id.is_(None),
                TimeSlot.shift_code == normalized_shift,
            ).order_by(TimeSlot.day, TimeSlot.period, TimeSlot.start_time))).scalars().all()
    else:
        rows = (await session.execute(select(TimeSlot).where(
            TimeSlot.institution_id == institution_id,
            TimeSlot.academic_year_id.is_(None),
            TimeSlot.shift_code == "REGULAR",
        ).order_by(TimeSlot.day, TimeSlot.period, TimeSlot.start_time))).scalars().all()
    for row in rows:
        # The dynamic calendar adapter uses the config model's `shift_id` name.
        row.shift_id = row.shift_code
    if not rows:
        raise InvalidSolverCalendar("The authenticated institution has no persisted teaching calendar")
    if allow_dynamic:
        return build_dynamic_timegrid_inputs(institution, rows, shift_id=shift_id)
    return build_solver_calendar_inputs(institution, rows)


async def load_tenant_solver_calendar(
    session: Any,
    institution_id: int,
    *,
    shift_id: str | None = None,
    academic_year_id: int | None = None,
    allow_dynamic: bool = False,
) -> list[dict[str, Any]]:
    """Compatibility helper returning the teaching slots for one calendar."""
    return (await load_tenant_solver_calendar_inputs(
        session,
        institution_id,
        shift_id=shift_id,
        academic_year_id=academic_year_id,
        allow_dynamic=allow_dynamic,
    )).teaching_slots


def _decode_interval_type(row: Any) -> str:
    raw_reason = str(getattr(row, "block_reason", "") or "").strip()
    if ":" in raw_reason:
        prefix = raw_reason.split(":", 1)[0].strip().upper()
        if prefix in {"TEACHING_PERIOD", "TRANSITION", "INSTITUTIONAL_BREAK", "MEAL_INTERVAL", "PRAYER_INTERVAL", "ASSEMBLY_INTERVAL"}:
            return prefix
    if raw_reason.upper() == "TRANSITION":
        return "TRANSITION"
    if getattr(row, "is_blocked", False):
        label_up = (str(getattr(row, "slot_label", "") or "") + " " + raw_reason).upper()
        if "TRANSITION" in label_up:
            return "TRANSITION"
        if any(k in label_up for k in ("LUNCH", "MEAL", "DINNER")):
            return "MEAL_INTERVAL"
        if any(k in label_up for k in ("PRAYER", "JUMMAH", "DHUHR")):
            return "PRAYER_INTERVAL"
        if "ASSEMBLY" in label_up:
            return "ASSEMBLY_INTERVAL"
        return "INSTITUTIONAL_BREAK"
    return "TEACHING_PERIOD"


def build_dynamic_timegrid_inputs(
    institution: Any,
    rows: Sequence[Any],
    *,
    shift_id: str | None = None,
    working_days: Sequence[str] | None = None,
) -> SolverCalendarInputs:
    """Translate one arbitrary multi-day (MON..SUN), variable-period shift calendar."""
    raw_days = working_days if working_days is not None else getattr(institution, "working_days", None)
    if isinstance(raw_days, str):
        try:
            raw_days = json.loads(raw_days)
        except (TypeError, ValueError) as exc:
            raise InvalidSolverCalendar("Institution working_days must be a JSON array") from exc
    if raw_days:
        days = tuple(_DAY_ALIASES.get(str(d).strip().upper(), str(d).strip().upper()) for d in raw_days)
        if any(d not in ALL_WEEKDAYS for d in days):
            raise InvalidSolverCalendar(f"Unsupported weekdays in calendar: {days}")
    else:
        days = SOLVER_DAY_ORDER

    target_shift = shift_id.strip().upper() if shift_id else None
    row_shifts = {
        str(getattr(row, "shift_id", None) or getattr(row, "shift_code", None) or "REGULAR").strip().upper()
        for row in rows
    }
    if target_shift is None and len(row_shifts) > 1:
        raise InvalidSolverCalendar(
            "Calendar contains multiple shifts; select one shift before building a solver domain"
        )
    teaching_slots: list[dict[str, Any]] = []
    blocked_intervals: list[dict[str, Any]] = []
    seen_coords: set[tuple[str, str, int]] = set()
    logical_coords: set[tuple[str, str, int]] = set()
    by_day_shift: dict[tuple[str, str], list[tuple[int, int, str]]] = {}

    for row in rows:
        row_shift = str(getattr(row, "shift_id", None) or getattr(row, "shift_code", None) or "REGULAR").strip().upper()
        if target_shift and row_shift != target_shift:
            continue
        day = _DAY_ALIASES.get(str(getattr(row, "day", "")).strip().upper(), str(getattr(row, "day", "")).strip().upper())
        if day not in days:
            continue
        start_t = getattr(row, "start_time", None)
        end_t = getattr(row, "end_time", None)
        if not isinstance(start_t, time) or not isinstance(end_t, time) or end_t <= start_t:
            raise InvalidSolverCalendar(f"Calendar interval on {day} must have valid increasing start/end times")

        start_min = start_t.hour * 60 + start_t.minute
        end_min = end_t.hour * 60 + end_t.minute
        raw_period = getattr(row, "period", None)
        is_blocked = bool(getattr(row, "is_blocked", False))
        interval_type = _decode_interval_type(row)
        slot_name = getattr(row, "slot_label", None) or (f"P{raw_period}" if raw_period else interval_type)

        for prev_start, prev_end, prev_label in by_day_shift.get((row_shift, day), []):
            if start_min < prev_end and end_min > prev_start:
                raise InvalidSolverCalendar(
                    f"Interval '{slot_name}' ({start_t}-{end_t}) overlaps '{prev_label}' on {day} shift {row_shift}"
                )
        by_day_shift.setdefault((row_shift, day), []).append((start_min, end_min, str(slot_name)))

        parsed_period: int | None = None
        if raw_period is None:
            is_non_teaching_period = True
        elif isinstance(raw_period, bool):
            raise InvalidSolverCalendar("Period must be an integer")
        else:
            try:
                parsed_period = int(raw_period)
            except (TypeError, ValueError, OverflowError) as exc:
                raise InvalidSolverCalendar("Period must be an integer") from exc
            # int(1.5) silently truncates to 1. A malformed calendar must fail
            # closed instead of aliasing a different teaching coordinate.
            if isinstance(raw_period, str):
                if raw_period.strip() not in {str(parsed_period), f"{parsed_period}.0"}:
                    raise InvalidSolverCalendar("Period must be an integer")
            elif raw_period != parsed_period:
                raise InvalidSolverCalendar("Period must be an integer")
            if parsed_period < 0 and not is_blocked:
                raise InvalidSolverCalendar("Negative periods are reserved for explicitly blocked intervals")
            # The calendar generator uses distinct negative period keys for
            # multiple breaks on one day because the persisted coordinate is
            # unique. They are storage identities only, never solver periods.
            is_non_teaching_period = parsed_period <= 0

        if is_non_teaching_period:
            if not is_blocked or not str(getattr(row, "slot_label", "") or "").strip():
                raise InvalidSolverCalendar(
                    "Non-teaching calendar intervals require a label and must be marked blocked"
                )
            blocked_intervals.append({
                "id": getattr(row, "id", None),
                "shift_id": row_shift,
                "day": day,
                "period": None,
                "slot_name": str(slot_name).strip(),
                "interval_type": interval_type,
                "start_time": start_t.strftime("%H:%M"),
                "end_time": end_t.strftime("%H:%M"),
                "start_minutes": start_min,
                "end_minutes": end_min,
                "duration_minutes": end_min - start_min,
                "is_blocked": True,
            })
            continue

        if parsed_period is None:
            raise InvalidSolverCalendar("Period must be an integer")
        period = parsed_period
        if not 1 <= period <= MAX_CALENDAR_PERIODS:
            raise InvalidSolverCalendar(f"Dynamic calendar supports periods 1-{MAX_CALENDAR_PERIODS}; got {period} on {day}")
        raw_coordinate_span = getattr(row, "coordinate_span", 1)
        if isinstance(raw_coordinate_span, bool):
            raise InvalidSolverCalendar(f"Coordinate span must be an integer from 1 to {MAX_CALENDAR_PERIODS}")
        try:
            coordinate_span = int(raw_coordinate_span or 1)
        except (TypeError, ValueError, OverflowError) as exc:
            raise InvalidSolverCalendar(f"Coordinate span must be an integer from 1 to {MAX_CALENDAR_PERIODS}") from exc
        if str(raw_coordinate_span).strip() not in {str(coordinate_span), f"{coordinate_span}.0"} or not 1 <= coordinate_span <= MAX_CALENDAR_PERIODS:
            raise InvalidSolverCalendar(f"Coordinate span must be an integer from 1 to {MAX_CALENDAR_PERIODS}")
        if period + coordinate_span - 1 > MAX_CALENDAR_PERIODS:
            raise InvalidSolverCalendar(f"Coordinate span at {day} P{period} exceeds P{MAX_CALENDAR_PERIODS}")
        coord = (row_shift, day, period)
        if coord in seen_coords:
            raise InvalidSolverCalendar(f"Duplicate period coordinate {coord}")
        span_coords = {
            (row_shift, day, occupied_period)
            for occupied_period in range(period, period + coordinate_span)
        }
        overlap = span_coords & logical_coords
        if overlap:
            raise InvalidSolverCalendar(f"Overlapping logical teaching coordinates: {sorted(overlap)}")
        logical_coords.update(span_coords)
        seen_coords.add(coord)

        payload = {
            "id": getattr(row, "id", None),
            "shift_id": row_shift,
            "day": day,
            "period": period,
            "slot_name": str(slot_name),
            "interval_type": interval_type,
            "start_time": start_t.strftime("%H:%M"),
            "end_time": end_t.strftime("%H:%M"),
            "start_minutes": start_min,
            "end_minutes": end_min,
            "duration_minutes": end_min - start_min,
            "coordinate_span": coordinate_span,
            "is_blocked": is_blocked,
        }
        if is_blocked:
            blocked_intervals.append(payload)
        else:
            teaching_slots.append(payload)

    if not teaching_slots:
        raise InvalidSolverCalendar("Dynamic calendar contains no active teaching periods")
    day_rank = {d: idx for idx, d in enumerate(days)}
    teaching_slots.sort(key=lambda item: (item["shift_id"], day_rank.get(item["day"], 99), item["period"]))
    blocked_intervals.sort(key=lambda item: (item["shift_id"], day_rank.get(item["day"], 99), item["start_minutes"]))
    return SolverCalendarInputs(teaching_slots=teaching_slots, blocked_intervals=blocked_intervals)


def build_dynamic_multi_shift_timegrid_inputs(
    institution: Any,
    rows: Sequence[Any],
    *,
    shift_codes: Sequence[str],
    working_days_by_shift: Mapping[str, Sequence[str]] | None = None,
) -> SolverCalendarInputs:
    """Build independent dynamic topologies and combine them without aliasing coordinates.

    The result retains ``shift_id`` on every teaching and blocked interval. A
    caller must still use a solver that honors that dimension for section
    domains, lab topology, persistence and export.
    """
    normalized_shifts = [str(code or "").strip().upper() for code in shift_codes]
    if not normalized_shifts or any(not code or len(code) > 20 for code in normalized_shifts):
        raise InvalidSolverCalendar("At least one valid shift code is required")
    if len(set(normalized_shifts)) != len(normalized_shifts):
        raise InvalidSolverCalendar("Shift codes must be unique after normalization")
    if working_days_by_shift is not None:
        normalized_days = {
            str(code or "").strip().upper(): days
            for code, days in working_days_by_shift.items()
        }
        if set(normalized_days) != set(normalized_shifts):
            raise InvalidSolverCalendar("Working-day settings must be provided for exactly the selected shifts")
    else:
        normalized_days = {}

    teaching: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    ids_by_shift: dict[Any, str] = {}
    for shift in normalized_shifts:
        scoped_rows = [
            row for row in rows
            if str(getattr(row, "shift_id", None) or getattr(row, "shift_code", None) or "REGULAR").strip().upper() == shift
        ]
        if not scoped_rows:
            raise InvalidSolverCalendar(f"Shift {shift} has no calendar rows")
        calendar = build_dynamic_timegrid_inputs(
            institution,
            scoped_rows,
            shift_id=shift,
            working_days=normalized_days.get(shift),
        )
        for row in [*calendar.teaching_slots, *calendar.blocked_intervals]:
            row_id = row.get("id")
            if row_id is None:
                raise InvalidSolverCalendar(f"Shift {shift} calendar row has no stable slot ID")
            try:
                previous_shift = ids_by_shift.get(row_id)
            except TypeError as exc:
                raise InvalidSolverCalendar(f"Shift {shift} calendar row has an invalid slot ID") from exc
            if row_id in ids_by_shift:
                raise InvalidSolverCalendar(
                    f"Calendar row ID {row_id!r} is reused by shifts {previous_shift} and {shift}"
                )
            ids_by_shift[row_id] = shift
        teaching.extend(calendar.teaching_slots)
        blocked.extend(calendar.blocked_intervals)

    day_order = {day: index for index, day in enumerate(ALL_WEEKDAYS)}
    teaching.sort(key=lambda row: (row["shift_id"], day_order.get(row["day"], 99), row["period"]))
    blocked.sort(key=lambda row: (row["shift_id"], day_order.get(row["day"], 99), row["start_minutes"]))
    return SolverCalendarInputs(teaching_slots=teaching, blocked_intervals=blocked)
