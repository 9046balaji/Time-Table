"""Regression tests for studio tenant isolation, Sunday/period-9+ relocation, and UTC iCal defaults."""

from __future__ import annotations

import pytest
from datetime import time
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
from app.models.academic_year import AcademicYear
from app.models.base import Base
from app.models.branch import Branch
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.institution import Institution
from app.models.institutional_slot_lock import InstitutionalSlotLock
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableVersion
from app.services.calendar_sync_service import CalendarSyncService
from app.services.studio_operations import operational_report
from app.services.studio_room_relocation import DAYS, relocate_rooms


def test_relocate_rooms_supports_sunday_and_period_gt_8():
    assert "SUN" in DAYS
    entries = [
        {
            "id": 1,
            "day": "SUN",
            "period": 10,
            "span_periods": 1,
            "section": "SEC-A",
            "room": "R1",
            "roomCode": "R1",
        }
    ]
    rooms = [
        {"code": "R1", "room_type": "classroom", "capacity": 60, "building_block": "B1", "is_available": True},
        {"code": "R2", "room_type": "classroom", "capacity": 70, "building_block": "B1", "is_available": True},
    ]
    sections = [{"name": "SEC-A", "student_count": 50}]

    res = relocate_rooms(
        entries,
        rooms,
        sections,
        "R1",
        {"scope": "IMMEDIATE", "policy": "MINIMAL_MOVES", "day": "SUN", "period": 10},
    )
    assert res["status"] == "FEASIBLE"
    assert res["moved_count"] == 1
    assert res["entries"][0]["room"] == "R2"


def test_calendar_sync_exception_defaults_to_utc_and_supports_period_gt_8():
    ics = CalendarSyncService.generate_exception_ical(
        event_uid="evt-test-1@timetable.local",
        occurrence_date="2026-12-27",
        period=9,
        subject="Physics",
        section="S1",
        start_time="17:00:00",
        end_time="17:50:00",
    )
    assert "TZID=UTC" in ics
    assert "Asia/Kolkata" not in ics
    assert "20261227T170000" in ics
    assert "20261227T175000" in ics


@pytest.mark.asyncio
async def test_studio_operations_strictly_isolates_tenant_records():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as db:
        inst_a = Institution(short_name="TA", name="Tenant A", country="US", timezone="America/New_York", working_days=["MON", "TUE"])
        inst_b = Institution(short_name="TB", name="Tenant B", country="DE", timezone="Europe/Berlin", working_days=["SUN", "MON"])
        db.add_all([inst_a, inst_b])
        await db.commit()

    async with session_factory() as db:
        tok_a = set_current_institution_id(inst_a.id)
        try:
            db.info["institution_id"] = inst_a.id
            yr_a = AcademicYear(institution_id=inst_a.id, year=2026, semester=1, label="2026-27 A")
            dept_a = Department(institution_id=inst_a.id, code="DA", name="Dept A")
            db.add_all([yr_a, dept_a])
            await db.flush()
            br_a = Branch(institution_id=inst_a.id, dept_id=dept_a.id, code="BA", name="Branch A")
            db.add(br_a)
            await db.flush()
            ver_a = TimetableVersion(
                institution_id=inst_a.id,
                academic_year_id=yr_a.id,
                version_label="VA",
                is_current=True,
                period_config_snapshot={
                    "teaching_slots": [
                        {
                            "day": "MON",
                            "period": 1,
                            "start_time": "09:00:00",
                            "end_time": "10:00:00",
                            "shift_code": "DAY",
                            "is_blocked": False,
                        }
                    ]
                },
            )
            room_a = Room(institution_id=inst_a.id, code="A-101", room_type="classroom", capacity=60, is_available=True)
            fac_a = Faculty(institution_id=inst_a.id, name="Alice A", max_hours_per_week=16)
            sec_a = Section(institution_id=inst_a.id, branch_id=br_a.id, academic_year_id=yr_a.id, label="A", name="A-S1", year_level=1, student_count=40)
            subj_a = Subject(institution_id=inst_a.id, code="SUB-A", full_name="Subject A")
            slot_a = TimeSlot(institution_id=inst_a.id, academic_year_id=yr_a.id, day="MON", period=1, start_time=time(9, 0), end_time=time(10, 0), shift_code="DAY")
            lock_a = InstitutionalSlotLock(institution_id=inst_a.id, day="MON", period=1, lock_type="COUNSELLING", description="Lock A", is_active=True)
            db.add_all([ver_a, room_a, fac_a, sec_a, subj_a, slot_a, lock_a])
            await db.flush()
            db.add(SectionSubject(institution_id=inst_a.id, section_id=sec_a.id, subject_id=subj_a.id, lecture_slots_needed=2))
            await db.commit()
        finally:
            reset_current_institution_id(tok_a)

    async with session_factory() as db:
        tok_b = set_current_institution_id(inst_b.id)
        try:
            db.info["institution_id"] = inst_b.id
            yr_b = AcademicYear(institution_id=inst_b.id, year=2026, semester=1, label="2026-27 B")
            dept_b = Department(institution_id=inst_b.id, code="DB", name="Dept B")
            db.add_all([yr_b, dept_b])
            await db.flush()
            br_b = Branch(institution_id=inst_b.id, dept_id=dept_b.id, code="BB", name="Branch B")
            db.add(br_b)
            await db.flush()
            ver_b = TimetableVersion(
                institution_id=inst_b.id,
                academic_year_id=yr_b.id,
                version_label="VB",
                is_current=True,
                period_config_snapshot={
                    "teaching_slots": [
                        {
                            "day": "SUN",
                            "period": 1,
                            "start_time": "09:00:00",
                            "end_time": "10:00:00",
                            "shift_code": "DAY",
                            "is_blocked": False,
                        }
                    ]
                },
            )
            room_b = Room(institution_id=inst_b.id, code="B-999", room_type="classroom", capacity=60, is_available=True)
            fac_b = Faculty(institution_id=inst_b.id, name="Bob B", max_hours_per_week=16)
            sec_b = Section(institution_id=inst_b.id, branch_id=br_b.id, academic_year_id=yr_b.id, label="B", name="B-S1", year_level=1, student_count=40)
            subj_b = Subject(institution_id=inst_b.id, code="SUB-B", full_name="Subject B")
            slot_b = TimeSlot(institution_id=inst_b.id, academic_year_id=yr_b.id, day="SUN", period=1, start_time=time(9, 0), end_time=time(10, 0), shift_code="DAY")
            lock_b = InstitutionalSlotLock(institution_id=inst_b.id, day="SUN", period=1, lock_type="COUNSELLING", description="Lock B", is_active=True)
            db.add_all([ver_b, room_b, fac_b, sec_b, subj_b, slot_b, lock_b])
            await db.flush()
            db.add(SectionSubject(institution_id=inst_b.id, section_id=sec_b.id, subject_id=subj_b.id, lecture_slots_needed=3))
            await db.commit()
        finally:
            reset_current_institution_id(tok_b)

    from unittest.mock import AsyncMock, patch

    async with session_factory() as db:
        token = set_current_institution_id(inst_a.id)
        try:
            db.info["institution_id"] = inst_a.id
            with patch(
                "app.services.version_calendar_scope.resolve_all_version_calendar_slots",
                new=AsyncMock(return_value=[slot_a]),
            ):
                rooms_rep = await operational_report(db, "rooms", ver_a.id)
                assert [r["Room"] for r in rooms_rep] == ["A-101"]

                fac_rep = await operational_report(db, "faculty", ver_a.id)
                assert [f["Faculty"] for f in fac_rep] == ["Alice A"]

                curr_rep = await operational_report(db, "curriculum", ver_a.id)
                assert [(c["Section"], c["Course"]) for c in curr_rep] == [("A-S1", "SUB-A")]

                locks_rep = await operational_report(db, "protected", ver_a.id)
                assert [lk["Reason"] for lk in locks_rep] == ["Lock A"]
        finally:
            reset_current_institution_id(token)

    await engine.dispose()
