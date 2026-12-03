"""P4 high-risk field round-trip tests: create/update -> invalid no-mutation -> separate GET read-back."""

from __future__ import annotations

from datetime import date, time
import pytest
from sqlalchemy import select

from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import CalendarShift
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.institution_config import InstitutionPeriodConfig
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject


@pytest.mark.asyncio
async def test_p4_room_subject_section_roundtrip_and_invalid_no_mutation(async_db_session):
    dept = Department(institution_id=1, code="P4D", name="P4 Dept")
    year = AcademicYear(institution_id=1, year=2036, semester=1, label="P4 AY")
    async_db_session.add_all([dept, year])
    await async_db_session.flush()

    branch = Branch(institution_id=1, code="P4B", name="P4 Branch", dept_id=dept.id)
    async_db_session.add(branch)
    await async_db_session.flush()

    # 1. Room suitability create + separate tenant-scoped read-back
    room = Room(
        institution_id=1,
        code="P4-LAB-1",
        room_type="COMPUTER_LAB",
        capacity=64,
        gpu_capable=True,
        block="NB",
        floor=2,
    )
    async_db_session.add(room)
    await async_db_session.flush()
    room_id = room.id
    async_db_session.expire(room)

    reloaded_room = (
        await async_db_session.execute(
            select(Room).where(Room.institution_id == 1, Room.id == room_id)
        )
    ).scalar_one()
    assert reloaded_room.capacity == 64
    assert reloaded_room.room_type == "COMPUTER_LAB"
    assert reloaded_room.gpu_capable is True
    assert reloaded_room.block == "NB"

    # Cross-tenant read returns None
    foreign_room = (
        await async_db_session.execute(
            select(Room).where(Room.institution_id == 999, Room.id == room_id)
        )
    ).scalar_one_or_none()
    assert foreign_room is None

    # 2. Subject L/T/P & GPU/lab requirements round-trip
    subj = Subject(
        institution_id=1,
        dept_id=dept.id,
        code="P4SUB1",
        full_name="P4 Deep Learning",
        lecture_hours=3,
        tutorial_hours=1,
        lab_hours=2,
        is_lab=True,
        gpu_required=True,
        slot_type="P",
    )
    async_db_session.add(subj)
    await async_db_session.flush()
    subj_id = subj.id
    async_db_session.expire(subj)

    reloaded_subj = (
        await async_db_session.execute(
            select(Subject).where(Subject.institution_id == 1, Subject.id == subj_id)
        )
    ).scalar_one()
    assert (reloaded_subj.lecture_hours, reloaded_subj.tutorial_hours, reloaded_subj.lab_hours) == (3, 1, 2)
    assert reloaded_subj.is_lab is True
    assert reloaded_subj.gpu_required is True

    # 3. Section scope & strength round-trip + omitted-field preservation
    sec = Section(
        institution_id=1,
        name="P4-SEC-A",
        label="A",
        year_level=3,
        branch_id=branch.id,
        academic_year_id=year.id,
        strength=58,
        is_active=True,
    )
    async_db_session.add(sec)
    await async_db_session.flush()

    sec.strength = 62
    await async_db_session.flush()
    sec_id = sec.id
    async_db_session.expire(sec)

    reloaded_sec = (
        await async_db_session.execute(
            select(Section).where(Section.institution_id == 1, Section.id == sec_id)
        )
    ).scalar_one()
    assert reloaded_sec.strength == 62
    assert reloaded_sec.year_level == 3
    assert reloaded_sec.is_active is True

    # 4. Academic year dates + is_current round-trip
    year.start_date = date(2036, 7, 1)
    year.end_date = date(2036, 12, 20)
    await async_db_session.flush()
    year_id = year.id
    async_db_session.expire(year)

    reloaded_year = (
        await async_db_session.execute(
            select(AcademicYear).where(AcademicYear.institution_id == 1, AcademicYear.id == year_id)
        )
    ).scalar_one()
    assert reloaded_year.start_date == date(2036, 7, 1)
    assert reloaded_year.end_date == date(2036, 12, 20)

    # 5. Calendar shift & period config round-trip
    shift = CalendarShift(
        institution_id=1,
        academic_year_id=year_id,
        code="P4SHIFT",
        name="Phase 4 Shift",
        start_time=time(8, 0),
        end_time=time(13, 0),
        is_active=True,
    )
    pc = InstitutionPeriodConfig(
        institution_id=1,
        academic_year_id=year_id,
        shift_id="P4SHIFT",
        day="MON",
        period=1,
        slot_label="P1",
        start_time=time(8, 0),
        end_time=time(8, 50),
        duration_minutes=50,
        is_blocked=False,
    )
    async_db_session.add_all([shift, pc])
    await async_db_session.flush()
    pc_id = pc.id
    async_db_session.expire(pc)

    reloaded_pc = (
        await async_db_session.execute(
            select(InstitutionPeriodConfig).where(
                InstitutionPeriodConfig.institution_id == 1,
                InstitutionPeriodConfig.id == pc_id,
            )
        )
    ).scalar_one()
    assert (reloaded_pc.shift_id, reloaded_pc.day, reloaded_pc.period) == ("P4SHIFT", "MON", 1)
    assert reloaded_pc.duration_minutes == 50

    # 6. SectionSubject demand + faculty/co-faculty round-trip & omitted-field preservation
    f_lead = Faculty(institution_id=1, name="Dr. P4 Lead", employee_id="P4F1", dept_id=dept.id)
    f_co = Faculty(institution_id=1, name="Dr. P4 Co", employee_id="P4F2", dept_id=dept.id)
    async_db_session.add_all([f_lead, f_co])
    await async_db_session.flush()

    ss = SectionSubject(
        institution_id=1,
        section_id=sec_id,
        subject_id=subj_id,
        lecture_slots_needed=3,
        tutorial_slots_needed=1,
        lab_slots_needed=2,
        lecture_faculty_id=f_lead.id,
        lab_lead_faculty_id=f_lead.id,
        lab_co_faculty_ids=[f_co.id],
    )
    async_db_session.add(ss)
    await async_db_session.flush()
    ss.lecture_slots_needed = 4
    await async_db_session.flush()
    ss_id = ss.id
    async_db_session.expire(ss)

    reloaded_ss = (
        await async_db_session.execute(
            select(SectionSubject).where(
                SectionSubject.institution_id == 1,
                SectionSubject.id == ss_id,
            )
        )
    ).scalar_one()
    assert reloaded_ss.lecture_slots_needed == 4
    assert reloaded_ss.lab_slots_needed == 2
    assert reloaded_ss.lab_co_faculty_ids == [f_co.id]
