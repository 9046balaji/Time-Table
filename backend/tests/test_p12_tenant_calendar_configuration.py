"""P12 regressions for tenant-isolated institutional calendar configuration."""

from datetime import time

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import ResourceNotFoundException
from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
from app.models.base import BaseModel
from app.models.institution import Institution
from app.models.time_slot import TimeSlot
from app.schemas.institutional_configure import TimeSlotCreate, TimeSlotUpdate
from app.services.institutional_configure_service import InstitutionalConfigureService


@pytest.mark.asyncio
async def test_calendar_configuration_is_scoped_to_authenticated_tenant():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(BaseModel.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as db:
        db.add_all([
            Institution(id=7101, name="Synthetic Calendar A", short_name="P12CA",
                        working_days=["MON"], daily_periods=3),
            Institution(id=7102, name="Synthetic Calendar B", short_name="P12CB",
                        working_days=["MON", "TUE"], daily_periods=2),
        ])
        db.info["institution_id"] = 7101
        db.add(TimeSlot(
            institution_id=7101, day="MON", period=1, slot_label="A P1",
            start_time=time(8, 15), end_time=time(9, 5), is_blocked=False,
        ))
        db.add(TimeSlot(
            institution_id=7101, day="MON", period=3, slot_label="A P3",
            start_time=time(10, 10), end_time=time(11, 0), is_blocked=False,
        ))
        await db.commit()
        foreign_slot_id = (await db.execute(
            select(TimeSlot.id).where(
                TimeSlot.institution_id == 7101,
                TimeSlot.day == "MON",
                TimeSlot.period == 1,
            )
        )).scalar_one()

    async with factory() as db:
        db.info["institution_id"] = 7102
        token = set_current_institution_id(7102)
        try:
            service = InstitutionalConfigureService(db)
            # A may use the same weekday/period and clock interval as B; the
            # collision rules apply within one institution's calendar only.
            first = await service.create_time_slot(TimeSlotCreate(
                day="MON", period=1, slot_label="B P1",
                start_time=time(8, 15), end_time=time(9, 5), is_blocked=False,
            ))
            # This also overlaps A's P3 but does not overlap B's own P1.
            second = await service.create_time_slot(TimeSlotCreate(
                day="MON", period=2, slot_label="B P2",
                start_time=time(10, 10), end_time=time(11, 0), is_blocked=False,
            ))
            visible = await service.list_time_slots()
            assert {slot.id for slot in visible} == {first.id, second.id}

            with pytest.raises(ResourceNotFoundException):
                await service.update_time_slot(
                    foreign_slot_id, TimeSlotUpdate(slot_label="foreign edit"),
                )
        finally:
            reset_current_institution_id(token)

    await engine.dispose()
