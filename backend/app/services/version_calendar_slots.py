import logging
from datetime import time as datetime_time
from typing import Any, Dict, Iterable, Tuple

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException
from app.models.time_slot import TimeSlot
from app.models.campus import CalendarShift
from app.models.institution_config import InstitutionPeriodConfig
from app.models.timetable import TimetableVersion

logger = logging.getLogger(__name__)


def _clock(value: Any) -> datetime_time:
    if isinstance(value, datetime_time):
        return value
    return datetime_time.fromisoformat(str(value))


def _period_number(value: Any) -> int:
    """Accept only a positive integer coordinate; coercion can alias P1 to True or 1.5."""
    if type(value) is not int or value < 1:
        raise ValueError("Calendar teaching period must be a positive integer")
    return value


def _coordinate_span(value: Any) -> int:
    """Require a bounded logical span instead of silently coercing values."""
    if type(value) is not int or not 1 <= value <= 16:
        raise ValueError("Calendar coordinate span must be an integer between 1 and 16")
    return value


async def ensure_version_calendar_time_slots(
    db: AsyncSession,
    *,
    institution_id: int,
    academic_year_id: int,
    shift_code: str,
    teaching_slots: Iterable[Dict[str, Any]],
) -> Dict[Tuple[str, int], int]:
    """Resolve/create TimeSlot rows bound to the exact version calendar.

    Legacy rows are deliberately excluded. A day/period coordinate alone is
    insufficient when academic years or shifts have different clock windows.
    """
    normalized_shift = str(shift_code or "").strip().upper()
    if not normalized_shift:
        raise ValueError("A calendar shift is required to persist timetable slots")

    shift_owner = await db.scalar(select(CalendarShift.id).where(
        CalendarShift.institution_id == institution_id,
        CalendarShift.code == normalized_shift,
        or_(
            CalendarShift.academic_year_id == academic_year_id,
            CalendarShift.academic_year_id.is_(None),
        ),
    ).limit(1))
    config_owner = await db.scalar(select(InstitutionPeriodConfig.id).where(
        InstitutionPeriodConfig.institution_id == institution_id,
        InstitutionPeriodConfig.shift_id == normalized_shift,
        or_(
            InstitutionPeriodConfig.academic_year_id == academic_year_id,
            InstitutionPeriodConfig.academic_year_id.is_(None),
        ),
    ).limit(1))
    if shift_owner is None and config_owner is None:
        any_shift = await db.scalar(select(CalendarShift.id).where(
            CalendarShift.institution_id == institution_id,
        ).limit(1))
        any_calendar_row = await db.scalar(select(InstitutionPeriodConfig.id).where(
            InstitutionPeriodConfig.institution_id == institution_id,
        ).limit(1))
        # Backward-compatible path for installations that still have only the
        # original institution-wide REGULAR TimeSlot grid. Once a tenant has
        # any explicit shift/calendar configuration, an unowned code fails.
        if normalized_shift != "REGULAR" or any_shift is not None or any_calendar_row is not None:
            raise ValueError(
                f"Calendar shift {normalized_shift!r} is not configured for institution {institution_id} "
                f"and academic year {academic_year_id}"
            )

    by_coordinate: dict[tuple[str, int, datetime_time, datetime_time], Dict[str, Any]] = {}
    for slot in teaching_slots:
        if not isinstance(slot, dict) or slot.get("period") is None:
            continue
        slot_shift = str(slot.get("shift_id") or normalized_shift).strip().upper()
        if slot_shift != normalized_shift:
            raise ValueError("Cannot persist a slot from a different calendar shift")
        day = str(slot.get("day") or "").strip().upper()[:3]
        period = _period_number(slot["period"])
        coordinate_span = _coordinate_span(slot.get("coordinate_span", 1))
        start, end = _clock(slot.get("start_time")), _clock(slot.get("end_time"))
        if not day or end <= start:
            raise ValueError("Calendar slot must contain a day and increasing clock interval")
        key = (day, period, start, end)
        if any(existing[:2] == key[:2] for existing in by_coordinate):
            raise ValueError(f"Selected calendar has duplicate teaching coordinates: {key[:2]}")
        by_coordinate[key] = {**slot, "coordinate_span": coordinate_span}

    existing_result = await db.execute(
        select(TimeSlot).where(
            TimeSlot.institution_id == institution_id,
            TimeSlot.academic_year_id == academic_year_id,
            TimeSlot.shift_code == normalized_shift,
        )
    )
    existing = {
        (str(row.day).upper(), int(row.period), row.start_time, row.end_time): row
        for row in existing_result.scalars().all()
        if row.period is not None
    }
    rows_to_add = []
    result: dict[tuple[str, int], int] = {}
    for key, source in by_coordinate.items():
        row = existing.get(key)
        if row is None:
            row = TimeSlot(
                institution_id=institution_id,
                academic_year_id=academic_year_id,
                shift_code=normalized_shift,
                day=key[0],
                period=key[1],
                slot_label=str(source.get("slot_name") or f"P{key[1]}")[:20],
                start_time=key[2],
                end_time=key[3],
                coordinate_span=source["coordinate_span"],
                is_blocked=bool(source.get("is_blocked", False)),
            )
            rows_to_add.append(row)
            existing[key] = row
        elif _coordinate_span(getattr(row, "coordinate_span", 1)) != source["coordinate_span"]:
            raise ValueError(
                f"Persisted calendar coordinate span differs from the selected snapshot at {key[:2]}"
            )
        result[(key[0], key[1])] = row.id
    if rows_to_add:
        db.add_all(rows_to_add)
        await db.flush()
        for key, row in existing.items():
            if key in by_coordinate:
                result[(key[0], key[1])] = row.id
    return result


async def resolve_version_calendar_time_slots(
    db: AsyncSession,
    *,
    institution_id: int,
    version_id: int,
    shift_code: str | None = None,
) -> list[TimeSlot]:
    """Return only the slot rows represented by a version's immutable snapshot.

    Versions created before calendar snapshots have no verifiable historical
    calendar and are rejected; current global REGULAR rows are not a safe
    substitute. For snapshot versions, row identity includes exact clock bounds;
    if the snapshot cannot be mapped unambiguously, fail closed. A v2
    multi-shift snapshot must be resolved one shift at a time; omitting
    ``shift_code`` is accepted only when the snapshot contains one shift.
    """
    version = (await db.execute(select(TimetableVersion).where(
        TimetableVersion.id == version_id,
        TimetableVersion.institution_id == institution_id,
    ))).scalar_one_or_none()
    if version is None:
        raise ValueError("Timetable version is unavailable in this institution")
    snapshot = version.period_config_snapshot
    if not isinstance(snapshot, dict) or not snapshot:
        logger.warning(
            "version_calendar_unavailable reason=historical_snapshot_missing institution_id=%s version_id=%s",
            institution_id,
            version_id,
        )
        raise ConflictException(
            "The historical calendar for this legacy timetable version is unavailable. "
            "Current institution time slots cannot verify its original period and break times."
        )

    from app.services.wizard_generation_provenance import verify_period_config_snapshot

    if not verify_period_config_snapshot(snapshot):
        raise ValueError("Version calendar snapshot integrity check failed")
    snapshot_institution_id = snapshot.get("institution_id")
    if type(snapshot_institution_id) is not int or snapshot_institution_id != institution_id:
        raise ValueError("Version calendar snapshot institution does not match its timetable version")

    snapshot_year_id = snapshot.get("academic_year_id")
    version_year_id = int(version.academic_year_id)
    if snapshot_year_id is not None and (
        type(snapshot_year_id) is not int or snapshot_year_id != version_year_id
    ):
        raise ValueError("Version calendar snapshot academic year does not match its timetable version")
    year_id = version_year_id
    if snapshot.get("schema_version") == 2:
        calendars = snapshot.get("shift_calendars")
        if not isinstance(calendars, dict) or not calendars:
            raise ValueError("Version calendar snapshot has no shift calendars")
        if shift_code is None:
            if len(calendars) != 1:
                raise ValueError("Version calendar snapshot contains multiple shifts; select a shift explicitly")
            shift_code = next(iter(calendars))
        normalized_shift = str(shift_code or "").strip().upper()
        calendar = calendars.get(normalized_shift)
        if not isinstance(calendar, dict):
            raise ValueError(f"Version calendar snapshot does not contain shift {normalized_shift!r}")
        teaching_slots = calendar.get("teaching_slots")
    else:
        normalized_shift = str(snapshot.get("shift_code") or "").strip().upper()
        if shift_code is not None and str(shift_code).strip().upper() != normalized_shift:
            raise ValueError("Requested shift does not match the version calendar snapshot")
        teaching_slots = snapshot.get("teaching_slots")
    if not normalized_shift:
        raise ValueError("Version calendar snapshot has no shift_code")
    if not isinstance(teaching_slots, list) or not teaching_slots:
        raise ValueError("Version calendar snapshot has no teaching slots")
    result = await db.execute(select(TimeSlot).where(
        TimeSlot.institution_id == institution_id,
        TimeSlot.academic_year_id == year_id,
        TimeSlot.shift_code == normalized_shift,
    ).order_by(TimeSlot.day, TimeSlot.period, TimeSlot.start_time))
    rows = list(result.scalars().all())
    by_key: dict[tuple[str, int, datetime_time, datetime_time], TimeSlot] = {}
    for row in rows:
        if row.period is None:
            continue
        key = (str(row.day).upper()[:3], int(row.period), row.start_time, row.end_time)
        if key in by_key:
            raise ValueError(f"Version calendar has duplicate persisted slot identity {key[:2]}")
        by_key[key] = row
    selected: dict[int, TimeSlot] = {}
    coordinates: set[tuple[str, int]] = set()
    for item in teaching_slots:
        if not isinstance(item, dict) or item.get("period") is None:
            continue
        coord = (str(item.get("day") or "").upper()[:3], _period_number(item["period"]))
        expected_span = _coordinate_span(item.get("coordinate_span", 1))
        if not coord[0] or coord in coordinates:
            raise ValueError(f"Version snapshot has duplicate/invalid teaching coordinate {coord}")
        coordinates.add(coord)
        if item.get("start_time") is not None and item.get("end_time") is not None:
            key = (*coord, _clock(item["start_time"]), _clock(item["end_time"]))
            row = by_key.get(key)
        else:
            matches = [row for key, row in by_key.items() if key[:2] == coord]
            row = matches[0] if len(matches) == 1 else None
        if row is None:
            raise ValueError(f"Version calendar snapshot cannot resolve slot {coord} unambiguously")
        if _coordinate_span(getattr(row, "coordinate_span", 1)) != expected_span:
            raise ValueError(f"Version calendar snapshot coordinate span does not match persisted slot {coord}")
        selected[int(row.id)] = row
    if not selected:
        raise ValueError("Version calendar snapshot resolved no persisted teaching slots")
    return sorted(selected.values(), key=lambda row: (row.day, row.period or 0, row.start_time))
