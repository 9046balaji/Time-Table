from datetime import time

import pytest
from sqlalchemy import select
from pydantic import ValidationError

from app.core.exceptions import ConflictException
from app.models.academic_year import AcademicYear
from app.models.campus import CalendarShift
from app.models.institution_config import InstitutionPeriodConfig
from app.schemas.multi_campus import PeriodConfigSlotInput, TimeGridPresetRequest
from app.services.multi_campus_timegrid_service import MultiCampusTimeGridService


def _period_payload(academic_year_id: int, shift_code: str) -> PeriodConfigSlotInput:
    return PeriodConfigSlotInput(
        academic_year_id=academic_year_id,
        shift_id=shift_code,
        day="MON",
        period=1,
        slot_label="P1",
        start_time=time(8, 0),
        end_time=time(8, 50),
    )


@pytest.mark.asyncio
async def test_period_config_upsert_rejects_unknown_shift_without_persisting(async_db_session):
    year = AcademicYear(institution_id=1, year=2098, semester=1, label="Shift owner test")
    async_db_session.add(year)
    await async_db_session.flush()
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)

    with pytest.raises(ConflictException, match="is not configured"):
        await service.upsert_period_slot(_period_payload(int(year.id), "ORPHAN"))

    rows = (await async_db_session.execute(select(InstitutionPeriodConfig).where(
        InstitutionPeriodConfig.institution_id == 1,
        InstitutionPeriodConfig.academic_year_id == year.id,
        InstitutionPeriodConfig.shift_id == "ORPHAN",
    ))).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_period_config_upsert_allows_active_inherited_shift_and_reads_it_back(async_db_session):
    year = AcademicYear(institution_id=1, year=2099, semester=1, label="Inherited shift test")
    shift = CalendarShift(
        institution_id=1,
        academic_year_id=None,
        code="PERSISTTEST",
        name="Persistence Test",
        is_default=False,
        is_active=True,
    )
    async_db_session.add_all([year, shift])
    await async_db_session.flush()
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)

    await service.upsert_period_slot(_period_payload(int(year.id), "PERSISTTEST"))
    saved = await service.list_period_configs("PERSISTTEST", int(year.id))

    assert len(saved) == 1
    assert saved[0].academic_year_id == year.id
    assert saved[0].shift_id == "PERSISTTEST"
    assert saved[0].start_time == time(8, 0)
    assert saved[0].end_time == time(8, 50)


@pytest.mark.asyncio
async def test_inactive_year_shift_override_blocks_inherited_active_shift(async_db_session):
    year = AcademicYear(institution_id=1, year=2100, semester=1, label="Inactive shift override test")
    inherited = CalendarShift(
        institution_id=1,
        academic_year_id=None,
        code="OVERRIDE1",
        name="Inherited",
        is_default=False,
        is_active=True,
    )
    override = CalendarShift(
        institution_id=1,
        academic_year_id=None,  # assigned after the year receives its database ID
        code="OVERRIDE1",
        name="Year override",
        is_default=False,
        is_active=False,
    )
    async_db_session.add_all([year, inherited])
    await async_db_session.flush()
    override.academic_year_id = int(year.id)
    async_db_session.add(override)
    await async_db_session.flush()
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)

    with pytest.raises(ConflictException, match="is inactive"):
        await service.upsert_period_slot(_period_payload(int(year.id), "OVERRIDE1"))


@pytest.mark.parametrize(
    ("period", "is_blocked", "slot_label"),
    [
        (0, False, "Lunch"),
        (0, True, "   "),
        (-1, False, "Tea break"),
        (-1, True, None),
    ],
)
def test_period_config_schema_rejects_invalid_non_teaching_rows(
    period: int, is_blocked: bool, slot_label: str | None
):
    with pytest.raises(ValidationError, match="Non-teaching calendar intervals"):
        PeriodConfigSlotInput(
            day="MON",
            period=period,
            slot_label=slot_label,
            start_time=time(9, 0),
            end_time=time(9, 15),
            is_blocked=is_blocked,
        )


def test_period_config_schema_accepts_labeled_blocked_storage_coordinate():
    payload = PeriodConfigSlotInput(
        day="MON",
        period=-1,
        slot_label="Lunch",
        start_time=time(12, 0),
        end_time=time(12, 45),
        is_blocked=True,
    )

    assert payload.period == -1
    assert payload.is_blocked is True


@pytest.mark.asyncio
async def test_period_config_service_rejects_invalid_non_teaching_row_without_write(async_db_session):
    year = AcademicYear(institution_id=1, year=2101, semester=1, label="Malformed calendar row")
    shift = CalendarShift(
        institution_id=1,
        academic_year_id=None,
        code="BLOCKTEST",
        name="Block test",
        is_default=False,
        is_active=True,
    )
    async_db_session.add_all([year, shift])
    await async_db_session.flush()
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)
    invalid_payload = PeriodConfigSlotInput.model_construct(
        academic_year_id=int(year.id),
        shift_id="BLOCKTEST",
        day="MON",
        period=0,
        slot_label="Lunch",
        start_time=time(9, 0),
        end_time=time(9, 15),
        is_blocked=False,
        block_reason=None,
        interval_type="TEACHING_PERIOD",
    )

    with pytest.raises(ConflictException, match="must be marked blocked"):
        await service.upsert_period_slot(invalid_payload)

    rows = (await async_db_session.execute(select(InstitutionPeriodConfig).where(
        InstitutionPeriodConfig.institution_id == 1,
        InstitutionPeriodConfig.academic_year_id == year.id,
        InstitutionPeriodConfig.shift_id == "BLOCKTEST",
    ))).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_preset_rejects_inactive_year_shift_without_persisting_calendar(async_db_session):
    year = AcademicYear(institution_id=1, year=2102, semester=1, label="Inactive preset shift")
    async_db_session.add(year)
    await async_db_session.flush()
    shift = CalendarShift(
        institution_id=1,
        academic_year_id=int(year.id),
        code="INACTIVE",
        name="Inactive shift",
        is_default=False,
        is_active=False,
    )
    async_db_session.add(shift)
    await async_db_session.flush()
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)

    with pytest.raises(ConflictException, match="is inactive"):
        await service.generate_timegrid_from_preset(TimeGridPresetRequest(
            academic_year_id=int(year.id),
            preset_key="CUSTOM",
            shift_code="INACTIVE",
            working_days=["MON"],
            daily_periods=2,
            period_duration_minutes=50,
            breaks=[],
        ))

    rows = (await async_db_session.execute(select(InstitutionPeriodConfig).where(
        InstitutionPeriodConfig.institution_id == 1,
        InstitutionPeriodConfig.academic_year_id == year.id,
        InstitutionPeriodConfig.shift_id == "INACTIVE",
    ))).scalars().all()
    assert rows == []
