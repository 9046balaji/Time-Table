"""Regression tests for ISSUE-04: single-shift fallback & multi-shift SectionProfile guard."""
from datetime import date, time
import pytest

from fastapi import HTTPException
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import CalendarShift, SectionProfile
from app.models.department import Department
from app.models.institution import Institution
from app.models.section import Section
from app.services.institution_service import InstitutionService


@pytest.mark.asyncio
async def test_single_shift_non_regular_resolves_without_section_profile(async_db_session):
    db = async_db_session
    inst = Institution(
        name="Day Shift Inst",
        short_name="DAYINST",
        working_days=["SUN", "MON", "TUE", "WED", "THU"],
        daily_periods=7,
        period_duration_minutes=55,
        morning_start=time(9, 0),
        is_active=True,
    )
    db.add(inst)
    await db.flush()
    db.info["institution_id"] = inst.id

    yr = AcademicYear(
        institution_id=inst.id, year=2026, semester=1, label="2026-27",
        start_date=date(2026, 7, 1), end_date=date(2027, 5, 31), is_current=True,
    )
    dept = Department(institution_id=inst.id, code="ECE", name="ECE")
    db.add_all([yr, dept])
    await db.flush()
    br = Branch(institution_id=inst.id, dept_id=dept.id, code="ECE", name="ECE")
    db.add(br)
    await db.flush()
    sec = Section(
        institution_id=inst.id, branch_id=br.id, academic_year_id=yr.id,
        year_level=2, label="A", name="ECE-A", strength=40, is_active=True,
    )
    shift = CalendarShift(
        institution_id=inst.id, academic_year_id=yr.id,
        code="DAY", name="Day Shift", start_time=time(9, 0), end_time=time(16, 0), is_active=True,
    )
    db.add_all([sec, shift])
    await db.flush()

    report = await InstitutionService.evaluate_active_section_shifts(
        db, inst.id, academic_year_id=yr.id
    )
    assert report.shift_code == "DAY" or getattr(report, "shift_codes", None) == ["DAY"]


@pytest.mark.asyncio
async def test_multi_shift_without_section_profile_raises_409(async_db_session):
    db = async_db_session
    inst = Institution(
        name="Multi Shift Inst",
        short_name="MULTISHIFT",
        working_days=["MON", "TUE", "WED", "THU", "FRI"],
        daily_periods=8,
        period_duration_minutes=50,
        morning_start=time(8, 15),
        is_active=True,
    )
    db.add(inst)
    await db.flush()
    db.info["institution_id"] = inst.id

    yr = AcademicYear(
        institution_id=inst.id, year=2026, semester=1, label="2026-27",
        start_date=date(2026, 7, 1), end_date=date(2027, 5, 31), is_current=True,
    )
    dept = Department(institution_id=inst.id, code="CSE", name="CSE")
    db.add_all([yr, dept])
    await db.flush()
    br = Branch(institution_id=inst.id, dept_id=dept.id, code="CSE", name="CSE")
    db.add(br)
    await db.flush()
    sec = Section(
        institution_id=inst.id, branch_id=br.id, academic_year_id=yr.id,
        year_level=2, label="A", name="CSE-A", strength=40, is_active=True,
    )
    s1 = CalendarShift(
        institution_id=inst.id, academic_year_id=yr.id,
        code="MORNING", name="Morning", start_time=time(8, 0), end_time=time(13, 0), is_active=True,
    )
    s2 = CalendarShift(
        institution_id=inst.id, academic_year_id=yr.id,
        code="EVENING", name="Evening", start_time=time(14, 0), end_time=time(19, 0), is_active=True,
    )
    db.add_all([sec, s1, s2])
    await db.flush()

    with pytest.raises(HTTPException) as exc:
        await InstitutionService.evaluate_active_section_shifts(
            db, inst.id, academic_year_id=yr.id
        )
    assert exc.value.status_code == 409
    assert isinstance(exc.value.detail, dict)
    assert exc.value.detail["code"] == "SECTION_SHIFT_PROFILE_REQUIRED"

    # Once SectionProfile is added, it resolves cleanly to EVENING
    db.add(SectionProfile(institution_id=inst.id, section_id=sec.id, shift_code="EVENING", shift_profile_id=s2.id))
    await db.flush()
    report = await InstitutionService.evaluate_active_section_shifts(
        db, inst.id, academic_year_id=yr.id
    )
    assert report.shift_code == "EVENING" or getattr(report, "shift_codes", None) == ["EVENING"]


@pytest.mark.asyncio
async def test_readiness_d3_respects_dynamic_activity_definitions_without_hardcoding(async_db_session):
    from app.models.faculty import Faculty
    from app.models.room import Room
    from app.models.section_subject import SectionSubject
    from app.models.subject import Subject
    from app.models.system_setting import SystemSetting
    from app.models.time_slot import TimeSlot

    db = async_db_session
    inst = Institution(
        name="Dynamic Policy Inst", short_name="DYNINST",
        working_days=["MON", "TUE", "WED", "THU", "FRI"],
        daily_periods=6, period_duration_minutes=50, morning_start=time(9, 0), is_active=True,
    )
    db.add(inst)
    await db.flush()
    db.info["institution_id"] = inst.id

    yr = AcademicYear(
        institution_id=inst.id, year=2026, semester=1, label="2026-27",
        start_date=date(2026, 7, 1), end_date=date(2027, 5, 31), is_current=True,
    )
    dept = Department(institution_id=inst.id, code="CSE", name="CSE")
    db.add_all([yr, dept])
    await db.flush()
    br = Branch(institution_id=inst.id, dept_id=dept.id, code="CSE", name="CSE")
    db.add(br)
    await db.flush()
    sec = Section(
        institution_id=inst.id, branch_id=br.id, academic_year_id=yr.id,
        year_level=3, label="A", name="CSE-A", strength=40, is_active=True,
    )
    shift = CalendarShift(
        institution_id=inst.id, academic_year_id=yr.id,
        code="DAY", name="Day", start_time=time(9, 0), end_time=time(15, 0), is_default=True, is_active=True,
    )
    room = Room(institution_id=inst.id, code="C101", block="A", capacity=60, room_type="classroom", is_available=True)
    fac = Faculty(institution_id=inst.id, name="Dr. Alice", dept_id=dept.id, max_hours_per_week=18)
    sub_core = Subject(institution_id=inst.id, code="CS301", full_name="Algorithms", dept_id=dept.id, slot_type="L", lecture_hours=3)
    sub_custom = Subject(institution_id=inst.id, code="ACT1", full_name="Custom Club", dept_id=dept.id, slot_type="CLUB_HOUR", lecture_hours=1)
    db.add_all([sec, shift, room, fac, sub_core, sub_custom])
    await db.flush()
    for day in ("MON", "TUE", "WED", "THU", "FRI"):
        for period in range(1, 5):
            db.add(TimeSlot(
                institution_id=inst.id, academic_year_id=yr.id, shift_code="DAY",
                day=day, period=period, start_time=time(8 + period, 0), end_time=time(8 + period, 50), is_blocked=False,
            ))
    db.add_all([
        SectionProfile(institution_id=inst.id, section_id=sec.id, shift_code="DAY", shift_profile_id=shift.id),
        SectionSubject(institution_id=inst.id, section_id=sec.id, subject_id=sub_core.id, lecture_slots_needed=3, lecture_faculty_id=fac.id),
        SectionSubject(institution_id=inst.id, section_id=sec.id, subject_id=sub_custom.id, lecture_slots_needed=1),
    ])
    await db.flush()

    # Without tenant config, custom activity code requires faculty
    blocked = await InstitutionService.evaluate_readiness(db, inst.id, academic_year_id=yr.id, shift_code="DAY")
    assert any("no assigned faculty" in b for b in blocked.blockers)

    # Once tenant configures requires_faculty=False dynamically, it is exempted
    db.add(SystemSetting(
        institution_id=inst.id,
        key="custom_activity_definitions",
        value=[{"code": "CLUB_HOUR", "name": "Club Hour", "requires_faculty": False}],
    ))
    await db.flush()
    cleared = await InstitutionService.evaluate_readiness(db, inst.id, academic_year_id=yr.id, shift_code="DAY")
    assert not any("no assigned faculty" in b for b in cleared.blockers), cleared.blockers
