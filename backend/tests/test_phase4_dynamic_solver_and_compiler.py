"""Phase 4 end-to-end tests: DynamicConstraintCompiler, dynamic CP-SAT, CBCS baskets, profiles & ConflictChecker."""

from datetime import time

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import RoomProfile, SectionProfile, SubjectProfile
from app.models.department import Department
from app.models.institution import Institution
from app.models.institution_config import ElectiveBasket, ElectiveBasketSubject, SectionBatch
from app.models.room import Room
from app.models.section import Section
from app.models.subject import Subject
from app.services.constraint_context_service import ConstraintContextService
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.constraints import ConstraintRules
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.dynamic_constraint_compiler import (
    TimeGridTopology,
    preflight_pigeonhole_audit,
)
from backend.solver.graph_feasibility import TimetableConflictGraph
from backend.solver.reified_relaxation import ReifiedRelaxationManager
from backend.tasks.solver_tasks import _calendar_candidate_errors


def _make_gulf_sun_thu_slots(periods_per_day: int = 7, prayer_after: int = 4) -> list[dict]:
    days = ("SUN", "MON", "TUE", "WED", "THU")
    slots: list[dict] = []
    idx = 1
    for day in days:
        cursor = 7 * 60 + 30
        for p in range(1, periods_per_day + 1):
            sh, sm = divmod(cursor, 60)
            eh, em = divmod(cursor + 45, 60)
            slots.append({
                "id": idx,
                "day": day,
                "period": p,
                "slot_label": f"P{p}",
                "slot_name": f"P{p}",
                "start_time": time(sh, sm),
                "end_time": time(eh, em),
                "is_blocked": False,
                "shift_id": "GULF_MAIN",
            })
            idx += 1
            cursor += 45
            if p == prayer_after:
                psh, psm = divmod(cursor, 60)
                peh, pem = divmod(cursor + 45, 60)
                slots.append({
                    "id": idx,
                    "day": day,
                    "period": 0,
                    "slot_label": "DHUHR PRAYER",
                    "slot_name": "DHUHR PRAYER",
                    "start_time": time(psh, psm),
                    "end_time": time(peh, pem),
                    "is_blocked": True,
                    "interval_type": "PRAYER_INTERVAL",
                    "shift_id": "GULF_MAIN",
                })
                idx += 1
                cursor += 45
    return slots


def _make_extended_slots(days: tuple[str, ...], periods_per_day: int, breaks_after: tuple[int, ...]) -> list[dict]:
    slots: list[dict] = []
    idx = 1
    for day in days:
        cursor = 7 * 60 + 30
        for p in range(1, periods_per_day + 1):
            sh, sm = divmod(cursor, 60)
            eh, em = divmod(cursor + 45, 60)
            slots.append({
                "id": idx,
                "day": day,
                "period": p,
                "slot_label": f"P{p}",
                "slot_name": f"P{p}",
                "start_time": time(sh, sm),
                "end_time": time(eh, em),
                "is_blocked": False,
                "shift_id": "REGULAR",
            })
            idx += 1
            cursor += 45
            if p in breaks_after:
                bsh, bsm = divmod(cursor, 60)
                beh, bem = divmod(cursor + 30, 60)
                slots.append({
                    "id": idx,
                    "day": day,
                    "period": 0,
                    "slot_label": f"BREAK_{p}",
                    "slot_name": f"BREAK_{p}",
                    "start_time": time(bsh, bsm),
                    "end_time": time(beh, bem),
                    "is_blocked": True,
                    "interval_type": "INSTITUTIONAL_BREAK",
                    "shift_id": "REGULAR",
                })
                idx += 1
                cursor += 30
    return slots


@pytest.mark.no_db
def test_timegrid_topology_derives_break_guards_and_lab_starts():
    gulf = _make_gulf_sun_thu_slots(periods_per_day=7, prayer_after=4)
    topo = TimeGridTopology.from_time_slots(gulf)
    assert topo.operating_days == ("SUN", "MON", "TUE", "WED", "THU")
    assert topo.max_period == 7
    assert topo.break_guard_pairs == {(4, 5)}
    assert topo.valid_lab_starts_union(span=2) == {1, 2, 3, 5, 6}
    assert topo.is_valid_span("SUN", 4, span=2) is False
    assert topo.is_valid_span("SUN", 5, span=2) is True

    ext = _make_extended_slots(("SUN", "MON", "TUE", "WED", "THU"), periods_per_day=12, breaks_after=(4, 8))
    ext_topo = TimeGridTopology.from_time_slots(ext)
    assert ext_topo.max_period == 12
    assert ext_topo.break_guard_pairs == {(4, 5), (8, 9)}
    assert ext_topo.is_valid_span("SUN", 11, span=2) is True
    assert ext_topo.is_valid_span("THU", 8, span=2) is False
    assert 11 in ConstraintRules.derive_valid_lab_start_periods(ext, span=2)


@pytest.mark.no_db
def test_preflight_pigeonhole_and_equipment_rejection_before_cpsat():
    gulf = _make_gulf_sun_thu_slots(periods_per_day=7, prayer_after=4)
    sections = [{"id": 1, "name": "Y2-GULF-A", "student_count": 60}]
    rooms = [{"id": 10, "code": "G101", "capacity": 70, "room_type": "classroom"}]
    sub_profiles = {501: {"required_equipment_tags": ["A100"], "lab_batch_required": False}}
    room_profiles = {10: {"equipment_tags": ["PROJECTOR"]}}

    audit = preflight_pigeonhole_audit(
        sections,
        [{"section_id": 1, "subject_id": 501, "subject_code": "DL501", "subject_type": "L", "total_slots_needed": 38}],
        rooms,
        gulf,
        room_profiles=room_profiles,
        subject_profiles=sub_profiles,
    )
    assert audit["feasible"] is False
    codes = {b["proof_code"] for b in audit["blockers"]}
    assert "SECTION_DEMAND_EXCEEDS_WEEKLY_SLOTS" in codes
    assert "NO_ELIGIBLE_ROOM_FOR_SUBJECT" in codes

    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False, allow_dynamic_calendar=True))
    res = solver.solve(
        sections=sections,
        section_subjects=[{"section_id": 1, "subject_id": 501, "subject_code": "DL501", "subject_type": "L", "total_slots_needed": 38}],
        rooms=rooms,
        time_slots=gulf,
        room_profiles=room_profiles,
        subject_profiles=sub_profiles,
    )
    assert res["status"] == "INFEASIBLE"
    assert res["preflight_blockers"]


@pytest.mark.no_db
def test_end_to_end_real_cpsat_solve_gulf_sun_thu_prayer_and_lab_guard():
    slots = _make_gulf_sun_thu_slots(periods_per_day=7, prayer_after=4)
    sections = [{"id": 1, "name": "Y2-GULF-A", "student_count": 50}]
    rooms = [
        {"id": 101, "code": "G-101", "capacity": 60, "room_type": "classroom"},
        {"id": 102, "code": "GLAB-1", "capacity": 60, "room_type": "computer_lab"},
    ]
    section_subjects = [
        {
            "section_id": 1,
            "subject_id": 201,
            "subject_code": "CS201",
            "name": "Algorithms",
            "subject_type": "L",
            "total_slots_needed": 4,
            "faculty_name": "Dr. Tariq",
        },
        {
            "section_id": 1,
            "subject_id": 202,
            "subject_code": "CS202L",
            "name": "Algorithms Lab",
            "subject_type": "P",
            "total_slots_needed": 2,
            "continuous_slots": 2,
            "faculty_name": "Prof. Amina",
        },
    ]

    solver = CPSATSolver(SolverConfig(timeout_seconds=10, use_hierarchical=False, allow_dynamic_calendar=True))
    res = solver.solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=slots,
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    entries = res["entries"]
    # 4 lectures + 2 occupied lab periods = 6 rows (1 row per occupied period)
    assert len(entries) == 6
    assert {e["day"] for e in entries}.issubset({"SUN", "MON", "TUE", "WED", "THU"})

    lab_periods = sorted(int(e["period"]) for e in entries if e["subject_code"] == "CS202L")
    assert len(lab_periods) == 2 and lab_periods[1] == lab_periods[0] + 1
    assert (lab_periods[0], lab_periods[1]) != (4, 5)  # Must never cross Dhuhr prayer break

    checker = ConflictChecker(time_slots=slots, allow_dynamic_calendar=True)
    report = checker.detect(entries)
    assert report.is_valid is True
    assert _calendar_candidate_errors(entries, slots) == []


@pytest.mark.no_db
def test_end_to_end_cpsat_extended_10_period_cbcs_baskets_equipment_and_sub_batch():
    slots = _make_extended_slots(("MON", "TUE", "WED", "THU", "FRI"), periods_per_day=10, breaks_after=(5,))
    sections = [
        {"id": 1, "name": "III-EXT-A", "student_count": 60},
        {"id": 2, "name": "III-EXT-B", "student_count": 60},
    ]
    rooms = [
        {"id": 11, "code": "RM-MAIN-1", "capacity": 65, "room_type": "classroom"},
        {"id": 12, "code": "RM-MAIN-2", "capacity": 65, "room_type": "classroom"},
        {"id": 13, "code": "LAB-FPGA-35", "capacity": 35, "room_type": "computer_lab"},
        {"id": 14, "code": "LAB-EVE-ONLY", "capacity": 70, "room_type": "computer_lab"},
    ]
    room_profiles = {
        11: {"equipment_tags": [], "allowed_shift_codes": ["REGULAR"]},
        12: {"equipment_tags": [], "allowed_shift_codes": ["REGULAR"]},
        13: {"equipment_tags": ["FPGA"], "allowed_shift_codes": ["REGULAR"]},
        14: {"equipment_tags": ["FPGA"], "allowed_shift_codes": ["EVENING"]},
    }
    section_profiles = {
        1: {"shift_code": "REGULAR"},
        2: {"shift_code": "REGULAR"},
    }
    subject_profiles = {
        301: {"required_equipment_tags": [], "lab_batch_required": False},
        302: {"required_equipment_tags": [], "lab_batch_required": False},
        303: {"required_equipment_tags": ["FPGA"], "lab_batch_required": True},
    }
    section_batches = {
        1: [{"id": 1, "batch_name": "B1", "student_count": 30}, {"id": 2, "batch_name": "B2", "student_count": 30}],
    }
    elective_baskets = [
        {"id": 9, "code": "CBCS-PE1", "year_level": 3, "slots_per_week": 2, "subject_ids": [301, 302], "is_active": True}
    ]
    section_subjects = [
        {"section_id": 1, "subject_id": 301, "subject_code": "PE301", "name": "Cloud Economics", "subject_type": "L", "total_slots_needed": 2, "faculty_name": "Fac E1"},
        {"section_id": 2, "subject_id": 302, "subject_code": "PE302", "name": "Robotics Ethics", "subject_type": "L", "total_slots_needed": 2, "faculty_name": "Fac E2"},
        {"section_id": 1, "subject_id": 303, "subject_code": "VLSI303L", "name": "FPGA Lab", "subject_type": "P", "total_slots_needed": 2, "continuous_slots": 2, "faculty_name": "Fac Lab"},
    ]

    solver = CPSATSolver(SolverConfig(timeout_seconds=10, use_hierarchical=False, allow_dynamic_calendar=True))
    res = solver.solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=slots,
        elective_baskets=elective_baskets,
        room_profiles=room_profiles,
        section_profiles=section_profiles,
        subject_profiles=subject_profiles,
        section_batches=section_batches,
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    entries = res["entries"]

    # Sub-batch (30 <= 35) + equipment tag ("FPGA") + shift ("REGULAR") must route VLSI303L strictly to LAB-FPGA-35 (never LAB-EVE-ONLY)
    vlsi_rooms = {e["room_code"] for e in entries if e["subject_code"] == "VLSI303L"}
    assert vlsi_rooms == {"LAB-FPGA-35"}

    # CBCS Elective Basket sync: PE301 and PE302 must land on identical (day, period) coordinates
    pe301_coords = {(e["day"], int(e["period"])) for e in entries if e["subject_code"] == "PE301"}
    pe302_coords = {(e["day"], int(e["period"])) for e in entries if e["subject_code"] == "PE302"}
    assert len(pe301_coords) == 2
    assert pe301_coords == pe302_coords

    assert _calendar_candidate_errors(entries, slots) == []


@pytest.mark.no_db
def test_graph_feasibility_and_reified_relaxation_parameterized():
    slots_35 = _make_gulf_sun_thu_slots(periods_per_day=7, prayer_after=4)
    graph = TimetableConflictGraph(
        sections=[{"id": 1, "name": "SEC-1"}],
        section_subjects=[
            {"section_id": 1, "subject_id": 11, "total_slots_needed": 3, "faculty_name": "Fac A"},
            {"section_id": 1, "subject_id": 12, "total_slots_needed": 3, "faculty_name": "Fac B"},
        ],
        time_slots=slots_35,
        elective_baskets=[{"id": 1, "subject_ids": [11, 12], "is_active": True}],
    )
    assert graph.max_slots_per_week == 35
    # Since subjects 11 and 12 belong to the same parallel elective basket with distinct teachers, chromatic bound stays 3 (not 6!)
    audit = graph.audit_feasibility()
    assert audit["max_clique_size"] == 3
    assert audit["is_feasible"] is True

    rm = ReifiedRelaxationManager(penalty_overrides={"HC-09": 99999, "HC-01": 1})
    assert rm.is_immutable("HC-01") is True
    assert rm.get_penalty_weight("HC-09") == 99999
    assert rm.get_penalty_weight("HC-01") != 1


@pytest.mark.asyncio
async def test_constraint_context_service_loads_institution_calendar_baskets_and_profiles(async_db_session: AsyncSession):
    inst2 = await async_db_session.get(Institution, 2)
    if inst2 is None:
        inst2 = Institution(
            id=2,
            short_name="T2GULF",
            name="Gulf Campus",
            working_days=["SUN", "MON", "TUE", "WED", "THU"],
            daily_periods=10,
            is_active=True,
        )
        async_db_session.add(inst2)
    else:
        inst2.working_days = ["SUN", "MON", "TUE", "WED", "THU"]
        inst2.daily_periods = 10

    async_db_session.info["institution_id"] = 2
    dept = Department(institution_id=2, code="CSG", name="CS Gulf")
    async_db_session.add(dept)
    await async_db_session.flush()
    br = Branch(institution_id=2, code="CSG", name="CSG", dept_id=dept.id)
    ay = AcademicYear(institution_id=2, year=2, semester=1, label="Y2S1", is_current=True)
    rm = Room(institution_id=2, dept_id=dept.id, code="GLAB-9", capacity=40, room_type="lab")
    async_db_session.add_all([br, ay, rm])
    await async_db_session.flush()

    sec = Section(institution_id=2, branch_id=br.id, academic_year_id=ay.id, year_level=2, label="A", name="G2-A", strength=60)
    sub = Subject(institution_id=2, dept_id=dept.id, code="DL9", full_name="DL Lab", slot_type="P", is_lab=True, lab_hours=2)
    async_db_session.add_all([sec, sub])
    await async_db_session.flush()

    async_db_session.add(RoomProfile(institution_id=2, room_id=rm.id, equipment_tags=["H100"], allowed_shift_codes=["GULF"]))
    async_db_session.add(SectionProfile(institution_id=2, section_id=sec.id, shift_code="GULF"))
    async_db_session.add(SubjectProfile(institution_id=2, subject_id=sub.id, delivery_modality="LABORATORY", required_equipment_tags=["H100"], lab_batch_required=True))
    async_db_session.add(SectionBatch(institution_id=2, section_id=sec.id, batch_name="B1", student_count=30))
    basket = ElectiveBasket(institution_id=2, academic_year_id=ay.id, code="CBCS1", name="Basket 1", year_level=2, slots_per_week=2, is_active=True)
    async_db_session.add(basket)
    await async_db_session.flush()
    async_db_session.add(ElectiveBasketSubject(institution_id=2, basket_id=basket.id, subject_id=sub.id))
    await async_db_session.commit()

    tok = set_current_institution_id(2)
    try:
        ConstraintContextService.invalidate_cache(2)
        await ConstraintContextService.refresh_if_needed(db=async_db_session, force=True)
        assert ConstraintContextService.get_operating_days() == ("SUN", "MON", "TUE", "WED", "THU")
        assert ConstraintContextService.get_max_periods_per_day() == 10
        assert ConstraintContextService.get_room_profiles()[int(rm.id)]["equipment_tags"] == ["H100"]
        assert ConstraintContextService.get_section_profiles()[int(sec.id)]["shift_code"] == "GULF"
        assert ConstraintContextService.get_subject_profiles()[int(sub.id)]["lab_batch_required"] is True
        assert ConstraintContextService.get_section_batches()[int(sec.id)][0]["student_count"] == 30
        assert ConstraintContextService.get_elective_baskets()[0]["subject_ids"] == [sub.id]
    finally:
        reset_current_institution_id(tok)
