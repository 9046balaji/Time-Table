"""Focused tests for explicit year/shift calendar expectation manifests."""

from datetime import time

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.exceptions import ConflictException
from app.models.academic_year import AcademicYear
from app.models.campus import CalendarShift
from app.schemas.multi_campus import (
    BreakWindowInput,
    CalendarShiftCreate,
    PeriodConfigCalendarReplace,
    PeriodConfigSlotInput,
    TimeGridPresetRequest,
)
from app.services.multi_campus_timegrid_service import (
    MultiCampusTimeGridService,
    get_preset_catalog,
    resolve_preset_defaults,
)


@pytest.mark.no_db
def test_calendar_expectation_schema_requires_canonical_matching_day_and_period_lists():
    configured = TimeGridPresetRequest(
        working_days=["WED", "MON"],
        per_day_period_caps={"MON": 2, "WED": 1},
        expected_working_days=["WED", "MON"],
        expected_periods_by_day={"WED": [1], "MON": [2, 1]},
    )
    assert configured.expected_working_days == ["MON", "WED"]
    assert configured.expected_periods_by_day == {"MON": [1, 2], "WED": [1]}
    assert configured.working_days == ["MON", "WED"]

    with pytest.raises(ValidationError, match="exactly the configured expected_working_days"):
        TimeGridPresetRequest(
            expected_working_days=["MON"],
            expected_periods_by_day={"TUE": [1]},
        )
    with pytest.raises(ValidationError, match="must be unique"):
        PeriodConfigCalendarReplace(
            shift_id="REGULAR",
            expected_working_days=["MON"],
            expected_periods_by_day={"MON": [1, 1]},
            rows=[{
                "day": "MON", "period": 1, "start_time": time(8), "end_time": time(8, 50),
            }],
        )


@pytest.mark.no_db
def test_custom_preset_has_catalog_and_generation_defaults():
    defaults = resolve_preset_defaults("CUSTOM")
    catalog = get_preset_catalog()

    assert defaults["working_days"] == ["MON", "TUE", "WED", "THU", "FRI"]
    assert defaults["daily_periods"] == 7
    assert defaults["period_duration_minutes"] == 50
    assert defaults["morning_start"] == time(9)
    assert [(item.after_period, item.duration_minutes) for item in defaults["breaks"]] == [(4, 45)]
    assert any(item["key"] == "CUSTOM" for item in catalog)
    with pytest.raises(ValueError, match="Unsupported time-grid preset key"):
        resolve_preset_defaults("UNKNOWN")


@pytest.mark.asyncio
async def test_generated_calendar_accepts_break_after_sixteenth_period(async_db_session):
    year = AcademicYear(institution_id=1, year=2099, semester=1, label="Sixteen-period calendar")
    async_db_session.add(year)
    await async_db_session.flush()
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)

    request = TimeGridPresetRequest(
        academic_year_id=year.id,
        preset_key="CUSTOM",
        shift_code="LONGDAY",
        working_days=["MON"],
        expected_working_days=["MON"],
        expected_periods_by_day={"MON": list(range(1, 17))},
        daily_periods=16,
        per_day_period_caps={"MON": 16},
        period_duration_minutes=30,
        morning_start=time(6),
        breaks=[BreakWindowInput(
            label="Closing interval",
            after_period=16,
            duration_minutes=10,
            days=["MON"],
        )],
    )
    result = await service.generate_timegrid_from_preset(request)

    saved_rows = await service.list_period_configs(shift_id="LONGDAY", academic_year_id=year.id)
    p16 = next(row for row in saved_rows if row.day == "MON" and row.period == 16)
    closing_interval = next(row for row in saved_rows if row.day == "MON" and row.is_blocked)
    assert result["created_period_configs"] == 17
    assert p16.end_time == time(14)
    assert closing_interval.start_time == time(14)
    assert closing_interval.end_time == time(14, 10)


@pytest.mark.asyncio
async def test_preset_persists_explicit_manifest_and_omission_clears_stale_values(async_db_session):
    year = AcademicYear(institution_id=1, year=2097, semester=1, label="Scope manifest preset")
    async_db_session.add(year)
    await async_db_session.flush()
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)

    await service.generate_timegrid_from_preset(TimeGridPresetRequest(
        academic_year_id=year.id,
        preset_key="CUSTOM",
        shift_code="MANIFEST",
        shift_name="Manifest Shift",
        working_days=["MON", "WED"],
        daily_periods=2,
        per_day_period_caps={"MON": 2, "WED": 1},
        expected_working_days=["MON", "WED"],
        expected_periods_by_day={"MON": [1, 2], "WED": [1]},
        breaks=[],
    ))
    saved = (await async_db_session.execute(
        select(CalendarShift).where(
            CalendarShift.institution_id == 1,
            CalendarShift.academic_year_id == year.id,
            CalendarShift.code == "MANIFEST",
        )
    )).scalar_one()
    assert saved.expected_working_days == ["MON", "WED"]
    assert saved.expected_periods_by_day == {"MON": [1, 2], "WED": [1]}

    with pytest.raises(ConflictException, match="exactly match submitted teaching"):
        await service.generate_timegrid_from_preset(TimeGridPresetRequest(
            academic_year_id=year.id,
            preset_key="CUSTOM",
            shift_code="MANIFEST",
            working_days=["MON", "WED"],
            daily_periods=2,
            expected_working_days=["MON", "WED"],
            expected_periods_by_day={"MON": [1], "WED": [1]},
            breaks=[],
        ))

    await service.generate_timegrid_from_preset(TimeGridPresetRequest(
        academic_year_id=year.id,
        preset_key="CUSTOM",
        shift_code="MANIFEST",
        working_days=["MON", "WED"],
        daily_periods=2,
        per_day_period_caps={"MON": 2, "WED": 1},
        breaks=[],
    ))
    await async_db_session.refresh(saved)
    assert saved.expected_working_days is None
    assert saved.expected_periods_by_day is None


@pytest.mark.asyncio
async def test_atomic_calendar_replace_persists_only_matching_scope_manifest(async_db_session):
    year = AcademicYear(institution_id=1, year=2098, semester=1, label="Scope manifest replacement")
    async_db_session.add(year)
    await async_db_session.flush()
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)
    await service.create_shift(CalendarShiftCreate(
        academic_year_id=year.id,
        code="CUSTOM",
        name="Custom Shift",
    ))

    rows = [
        PeriodConfigSlotInput(day="MON", period=1, start_time=time(8), end_time=time(8, 50)),
        PeriodConfigSlotInput(day="MON", period=2, start_time=time(8, 50), end_time=time(9, 40)),
        PeriodConfigSlotInput(day="MON", period=-1, slot_label="Tea", start_time=time(9, 40), end_time=time(9, 55), is_blocked=True),
        PeriodConfigSlotInput(day="WED", period=1, start_time=time(8), end_time=time(8, 50)),
    ]
    await service.replace_period_calendar(PeriodConfigCalendarReplace(
        academic_year_id=year.id,
        shift_id="CUSTOM",
        expected_working_days=["MON", "WED"],
        expected_periods_by_day={"MON": [1, 2], "WED": [1]},
        rows=rows,
    ))
    saved = (await async_db_session.execute(
        select(CalendarShift).where(
            CalendarShift.institution_id == 1,
            CalendarShift.academic_year_id == year.id,
            CalendarShift.code == "CUSTOM",
        )
    )).scalar_one()
    assert saved.expected_working_days == ["MON", "WED"]
    assert saved.expected_periods_by_day == {"MON": [1, 2], "WED": [1]}

    with pytest.raises(ConflictException, match="exactly match submitted teaching"):
        await service.replace_period_calendar(PeriodConfigCalendarReplace(
            academic_year_id=year.id,
            shift_id="CUSTOM",
            expected_working_days=["MON"],
            expected_periods_by_day={"MON": [1, 2]},
            rows=rows,
        ))
    await async_db_session.refresh(saved)
    assert saved.expected_working_days == ["MON", "WED"]
    assert saved.expected_periods_by_day == {"MON": [1, 2], "WED": [1]}
