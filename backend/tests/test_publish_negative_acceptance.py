"""Negative publication acceptance tests verifying incomplete/invalid persisted
versions are rejected and the previously published version remains unchanged."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.department import Department
from app.models.institution import Institution
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.services.version_lifecycle_service import VersionLifecycleService


@pytest.fixture
async def pub_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as session:
        session.info["institution_id"] = 1
        inst = Institution(id=1, name="Pub Test Univ", short_name="PTU", timezone="UTC")
        dept = Department(id=1, institution_id=1, name="CSE", code="CSE")
        branch = Branch(id=1, institution_id=1, dept_id=1, name="CSE", code="CSE")
        from datetime import time as dt_time
        ay = AcademicYear(id=1, institution_id=1, year=2026, semester=1, label="2026-27 Sem 1", is_current=True)
        sec = Section(id=1, institution_id=1, branch_id=1, academic_year_id=1, year_level=1, label="A", name="SEC-A", strength=60, is_active=True)
        subj_a = Subject(id=1, institution_id=1, code="CS101", name="Course A")
        subj_b = Subject(id=2, institution_id=1, code="CS102", name="Course B")
        room = Room(id=1, institution_id=1, code="R-101", room_type="classroom", capacity=60, block="B1")
        ts1 = TimeSlot(id=1, institution_id=1, academic_year_id=1, day="MON", period=1, shift_code="REGULAR", start_time=dt_time(8, 0), end_time=dt_time(9, 0), is_blocked=False)
        ts2 = TimeSlot(id=2, institution_id=1, academic_year_id=1, day="MON", period=2, shift_code="REGULAR", start_time=dt_time(9, 0), end_time=dt_time(10, 0), is_blocked=False)
        session.add_all([inst, dept, branch, ay, sec, subj_a, subj_b, room, ts1, ts2])
        await session.flush()

        # Demand: CS101 needs 1 L, CS102 needs 1 L (total 2 L)
        session.add_all([
            SectionSubject(institution_id=1, section_id=1, subject_id=1, lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0),
            SectionSubject(institution_id=1, section_id=1, subject_id=2, lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0),
        ])

        # Previously published good version
        v_good = TimetableVersion(
            id=1,
            institution_id=1,
            academic_year_id=1,
            version_label="Published Good",
            source="CP-SAT",
            is_current=True,
            period_config_snapshot={"slots": [{"day": "MON", "period": 1}]},
            constraint_config_snapshot={"rules": "active"},
        )
        session.add(v_good)
        await session.flush()
        session.add_all([
            TimetableEntry(institution_id=1, timetable_version_id=1, section_id=1, subject_id=1, room_id=1, time_slot_id=1, entry_type="L"),
            TimetableEntry(institution_id=1, timetable_version_id=1, section_id=1, subject_id=2, room_id=1, time_slot_id=2, entry_type="L"),
        ])
        await session.commit()
        yield session
    await engine.dispose()


async def _assert_good_still_current(db: AsyncSession):
    v1 = (await db.execute(select(TimetableVersion).where(TimetableVersion.id == 1))).scalar_one()
    assert v1.is_current is True


@pytest.mark.asyncio
async def test_reject_missing_snapshots(pub_db: AsyncSession):
    v = TimetableVersion(id=2, institution_id=1, academic_year_id=1, version_label="No Snap", source="CP-SAT", is_current=False)
    pub_db.add(v)
    await pub_db.commit()
    with pytest.raises(HTTPException) as exc:
        await VersionLifecycleService.publish_version(
            pub_db, 2, enforce_section_coverage=True, enforce_snapshots=True, enforce_room_completeness=True
        )
    assert exc.value.status_code == 400
    assert "SNAPSHOT_REQUIRED" in str(exc.value.detail)
    await _assert_good_still_current(pub_db)


@pytest.mark.asyncio
async def test_reject_swapped_component_demand_with_same_total_entries(pub_db: AsyncSession):
    """2 entries total (matches aggregate sum 2), but CS101 scheduled twice and CS102 zero times."""
    v = TimetableVersion(
        id=3,
        institution_id=1,
        academic_year_id=1,
        version_label="Swapped Demand",
        source="CP-SAT",
        is_current=False,
        period_config_snapshot={"slots": [{"day": "MON", "period": 1}]},
        constraint_config_snapshot={"rules": "active"},
    )
    pub_db.add(v)
    await pub_db.flush()
    pub_db.add_all([
        TimetableEntry(institution_id=1, timetable_version_id=3, section_id=1, subject_id=1, room_id=1, time_slot_id=1, entry_type="L"),
        TimetableEntry(institution_id=1, timetable_version_id=3, section_id=1, subject_id=1, room_id=1, time_slot_id=2, entry_type="L"),
    ])
    await pub_db.commit()
    with pytest.raises(HTTPException) as exc:
        await VersionLifecycleService.publish_version(
            pub_db, 3, enforce_section_coverage=True, enforce_snapshots=True, enforce_room_completeness=True
        )
    assert exc.value.status_code in (400, 409, 422)
    await _assert_good_still_current(pub_db)


@pytest.mark.asyncio
async def test_reject_missing_room_assignment(pub_db: AsyncSession):
    v = TimetableVersion(
        id=4,
        institution_id=1,
        academic_year_id=1,
        version_label="Missing Room",
        source="CP-SAT",
        is_current=False,
        period_config_snapshot={"slots": [{"day": "MON", "period": 1}]},
        constraint_config_snapshot={"rules": "active"},
    )
    pub_db.add(v)
    await pub_db.flush()
    pub_db.add_all([
        TimetableEntry(institution_id=1, timetable_version_id=4, section_id=1, subject_id=1, room_id=None, time_slot_id=1, entry_type="L"),
        TimetableEntry(institution_id=1, timetable_version_id=4, section_id=1, subject_id=2, room_id=1, time_slot_id=2, entry_type="L"),
    ])
    await pub_db.commit()
    with pytest.raises(HTTPException) as exc:
        await VersionLifecycleService.publish_version(
            pub_db, 4, enforce_section_coverage=True, enforce_snapshots=True, enforce_room_completeness=True
        )
    assert exc.value.status_code in (400, 409, 422)
    assert "ROOM_PENDING" in str(exc.value.detail)
    await _assert_good_still_current(pub_db)


@pytest.mark.asyncio
async def test_reject_provisional_class_only_candidate(pub_db: AsyncSession):
    v = TimetableVersion(
        id=5,
        institution_id=1,
        academic_year_id=1,
        version_label="Provisional",
        source="CLASS_ONLY",
        is_current=False,
        period_config_snapshot={"slots": [{"day": "MON", "period": 1}]},
        constraint_config_snapshot={"provisional_class_coverage": True},
    )
    pub_db.add(v)
    await pub_db.commit()
    with pytest.raises(HTTPException) as exc:
        await VersionLifecycleService.publish_version(
            pub_db, 5, enforce_section_coverage=True, enforce_snapshots=True, enforce_room_completeness=True
        )
    assert exc.value.status_code == 422
    await _assert_good_still_current(pub_db)
