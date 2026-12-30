"""V12 Phase 2 regression tests: configurable 3-4 period labs on dynamic calendars,
split-interval rejection, and year/shift-scoped calendar continuity checks.
"""
from __future__ import annotations

from datetime import time as dt_time

import pytest

from app.core.exceptions import ConflictException
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import AcademicRegulation, Program, SectionProfile
from app.models.department import Department
from app.models.institution import Institution
from app.models.section import Section
from app.models.time_slot import TimeSlot
from app.services.configure_service import ConfigureService
from solver.csat_solver import CPSATSolver, SolverConfig
from solver.independent_reference_validator import validate_schedule_independently


def _continuous_slots(day: str, start_hour: int, count: int) -> list[dict]:
    return [
        {
            "id": p,
            "day": day,
            "period": p,
            "start_time": f"{start_hour + p - 1:02d}:00",
            "end_time": f"{start_hour + p:02d}:00",
            "is_blocked": False,
        }
        for p in range(1, count + 1)
    ]


@pytest.mark.parametrize("span", [3, 4])
def test_dynamic_calendar_allows_3_and_4_period_lab_starting_at_period_1(span: int):
    """Dynamic calendars without a break at P1-P4 must allow 3- and 4-period labs
    starting at period 1 (previously blocked by ungated legacy long_practical_period_1_2_guard).
    """
    sections = [{"id": 1, "name": "STUDIO-A", "student_count": 30}]
    rooms = [{"id": 10, "code": "LAB-1", "room_type": "lab", "capacity": 40}]
    slots = _continuous_slots("MON", 9, span)
    section_subjects = [
        {
            "section_id": 1,
            "subject_id": 101,
            "subject_code": "ARCH101(P)",
            "subject_type": "P",
            "total_slots_needed": span,
            "continuous_slots": span,
            "policy_max_continuous_periods": span,
            "faculty_id": 1,
            "faculty_name": "Prof. Studio",
        }
    ]
    solver = CPSATSolver(
        SolverConfig(
            timeout_seconds=10,
            use_hierarchical=False,
            allow_dynamic_calendar=True,
            inject_institutional_slots=False,
        )
    )
    res = solver.solve(sections, section_subjects, rooms, slots, allow_dynamic_calendar=True)
    assert res["status"] in ("OPTIMAL", "FEASIBLE"), res
    assert res["entries_count"] == span
    periods = sorted(int(e["period"]) for e in res["entries"])
    assert periods == list(range(1, span + 1))

    indep = validate_schedule_independently(
        res["entries"],
        sections=sections,
        rooms=rooms,
        time_slots=slots,
        section_subjects=section_subjects,
    )
    assert indep.valid is True, indep.to_dict()


def test_dynamic_calendar_rejects_3_period_lab_when_calendar_split_by_break():
    """A 3-period lab cannot fit in a day split into 2+2 around a lunch break."""
    sections = [{"id": 1, "name": "ENG-A", "student_count": 30}]
    rooms = [{"id": 10, "code": "LAB-1", "room_type": "lab", "capacity": 40}]
    slots = [
        {"id": 1, "day": "MON", "period": 1, "start_time": "09:00", "end_time": "10:00", "is_blocked": False},
        {"id": 2, "day": "MON", "period": 2, "start_time": "10:00", "end_time": "11:00", "is_blocked": False},
        {"id": 3, "day": "MON", "period": 3, "start_time": "11:00", "end_time": "12:00", "is_blocked": True},
        {"id": 4, "day": "MON", "period": 4, "start_time": "12:00", "end_time": "13:00", "is_blocked": False},
        {"id": 5, "day": "MON", "period": 5, "start_time": "13:00", "end_time": "14:00", "is_blocked": False},
    ]
    section_subjects = [
        {
            "section_id": 1,
            "subject_id": 102,
            "subject_code": "CHEM101(P)",
            "subject_type": "P",
            "total_slots_needed": 3,
            "continuous_slots": 3,
            "policy_max_continuous_periods": 3,
            "faculty_id": 1,
            "faculty_name": "Prof. Chem",
        }
    ]
    solver = CPSATSolver(
        SolverConfig(
            timeout_seconds=10,
            use_hierarchical=False,
            allow_dynamic_calendar=True,
            inject_institutional_slots=False,
        )
    )
    res = solver.solve(sections, section_subjects, rooms, slots, allow_dynamic_calendar=True)
    # Must never produce a complete valid 3-period contiguous schedule across the break
    if res["entries"]:
        indep = validate_schedule_independently(
            res["entries"],
            sections=sections,
            rooms=rooms,
            time_slots=slots,
            section_subjects=section_subjects,
        )
        assert indep.valid is False
    else:
        assert res["status"] not in ("OPTIMAL", "FEASIBLE") or res["entries_count"] == 0


def test_independent_validator_rejects_split_lab_and_clock_gap():
    sections = [{"id": 1, "name": "S1", "student_count": 30}]
    rooms = [{"id": 1, "code": "L1", "room_type": "lab", "capacity": 40}]
    ss = [
        {
            "section_id": 1,
            "subject_id": 10,
            "subject_code": "LAB3",
            "subject_type": "P",
            "total_slots_needed": 3,
            "continuous_slots": 3,
            "policy_max_continuous_periods": 4,
        }
    ]
    # Split across period gap (P1, P2, P4)
    split_entries = [
        {"section_id": 1, "section": "S1", "subject_id": 10, "subject_code": "LAB3", "subject_type": "P", "room_id": 1, "room": "L1", "day": "MON", "period": p, "start_time": f"{8+p:02d}:00", "end_time": f"{9+p:02d}:00"}
        for p in (1, 2, 4)
    ]
    rep = validate_schedule_independently(split_entries, sections=sections, rooms=rooms, section_subjects=ss)
    assert rep.valid is False
    assert "LAB_CONTINUITY" in rep.violations

    # Consecutive period numbers (P1, P2, P3) with a 30-min lunch gap between P2 and P3
    gap_entries = [
        {"section_id": 1, "section": "S1", "subject_id": 10, "subject_code": "LAB3", "subject_type": "P", "room_id": 1, "room": "L1", "day": "MON", "period": 1, "start_time": "09:00", "end_time": "10:00"},
        {"section_id": 1, "section": "S1", "subject_id": 10, "subject_code": "LAB3", "subject_type": "P", "room_id": 1, "room": "L1", "day": "MON", "period": 2, "start_time": "10:00", "end_time": "11:00"},
        {"section_id": 1, "section": "S1", "subject_id": 10, "subject_code": "LAB3", "subject_type": "P", "room_id": 1, "room": "L1", "day": "MON", "period": 3, "start_time": "11:30", "end_time": "12:30"},
    ]
    rep_gap = validate_schedule_independently(gap_entries, sections=sections, rooms=rooms, section_subjects=ss)
    assert rep_gap.valid is False
    assert "LAB_CONTINUITY" in rep_gap.violations


@pytest.mark.asyncio
async def test_configure_service_calendar_capacity_is_scoped_by_year_and_shift(async_db_session):
    """A section must not borrow a 4-period continuous run from another academic year or shift."""
    db = async_db_session
    inst = Institution(name="Scope Inst", short_name="SCP", country="IN", timezone="UTC", academic_year_start_month=7)
    db.add(inst)
    await db.flush()
    db.info["institution_id"] = int(inst.id)

    dept = Department(institution_id=inst.id, code="ENG", name="Engineering")
    db.add(dept)
    await db.flush()
    branch = Branch(institution_id=inst.id, dept_id=dept.id, code="B1", name="Branch 1")
    ay1 = AcademicYear(institution_id=inst.id, year=2026, semester=1, label="2026-S1", is_current=True)
    ay2 = AcademicYear(institution_id=inst.id, year=2027, semester=1, label="2027-S1", is_current=False)
    db.add_all([branch, ay1, ay2])
    await db.flush()

    sec = Section(institution_id=inst.id, branch_id=branch.id, academic_year_id=ay1.id, year_level=1, label="A", name="I A", strength=30)
    db.add(sec)
    await db.flush()
    db.add(SectionProfile(institution_id=inst.id, section_id=sec.id, shift_code="MORNING"))

    # ay1 / MORNING has max run of 3 continuous periods
    for p in (1, 2, 3):
        db.add(TimeSlot(institution_id=inst.id, academic_year_id=ay1.id, shift_code="MORNING", day="MON", period=p, start_time=dt_time(8 + p, 0), end_time=dt_time(9 + p, 0), is_blocked=False))
    # ay2 / MORNING has 4 continuous periods (must NOT be borrowed by ay1 section)
    for p in (1, 2, 3, 4):
        db.add(TimeSlot(institution_id=inst.id, academic_year_id=ay2.id, shift_code="MORNING", day="MON", period=p, start_time=dt_time(8 + p, 0), end_time=dt_time(9 + p, 0), is_blocked=False))
    # ay1 / EVENING has 4 continuous periods (must NOT be borrowed by MORNING section)
    for p in (1, 2, 3, 4):
        db.add(TimeSlot(institution_id=inst.id, academic_year_id=ay1.id, shift_code="EVENING", day="MON", period=p, start_time=dt_time(13 + p, 0), end_time=dt_time(14 + p, 0), is_blocked=False))
    await db.flush()

    svc = ConfigureService(db)
    await svc._validate_continuous_calendar_capacity(inst_id=int(inst.id), required_consecutive=3, section_id=int(sec.id))
    with pytest.raises(ConflictException, match="continuous non-blocked wall-clock calendar run"):
        await svc._validate_continuous_calendar_capacity(inst_id=int(inst.id), required_consecutive=4, section_id=int(sec.id))


@pytest.mark.asyncio
async def test_configure_service_rejects_missing_or_inactive_assigned_regulation(async_db_session):
    db = async_db_session
    inst = Institution(name="Reg Inst", short_name="REG", country="IN", timezone="UTC", academic_year_start_month=7)
    db.add(inst)
    await db.flush()
    db.info["institution_id"] = int(inst.id)

    dept = Department(institution_id=inst.id, code="ENG", name="Engineering")
    db.add(dept)
    await db.flush()
    prog = Program(institution_id=inst.id, dept_id=dept.id, code="PR", name="Program")
    branch = Branch(institution_id=inst.id, dept_id=dept.id, code="B1", name="Branch")
    ay = AcademicYear(institution_id=inst.id, year=2026, semester=1, label="2026-S1", is_current=True)
    db.add_all([prog, branch, ay])
    await db.flush()

    # Inactive regulation assigned to section, plus an active institution default that MUST NOT mask it
    reg_inactive = AcademicRegulation(institution_id=inst.id, program_id=prog.id, code="OLD", name="Inactive", default_lab_block_size=2, is_active=False)
    reg_default = AcademicRegulation(institution_id=inst.id, program_id=None, code="DEF", name="Default", default_lab_block_size=2, is_active=True)
    sec = Section(institution_id=inst.id, branch_id=branch.id, academic_year_id=ay.id, year_level=1, label="A", name="I A", strength=30)
    db.add_all([reg_inactive, reg_default, sec])
    await db.flush()
    db.add(SectionProfile(institution_id=inst.id, section_id=sec.id, program_id=prog.id, regulation_id=reg_inactive.id, shift_code="REGULAR"))
    await db.flush()

    svc = ConfigureService(db)
    with pytest.raises(ConflictException, match="missing, inactive or invalid"):
        await svc._resolve_practical_policy(section_id=int(sec.id))
