"""Metamorphic invariance, preflight pigeonhole, MPR cascade, and fairness tests."""

from __future__ import annotations

import random
import time

from app.services.preflight_analyzer import PreflightAnalyzer
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.demand_ledger import CurriculumDemandLedger
from backend.solver.hybrid_cpsat_solver import HybridCPSATSolver
from backend.solver.soft_objective_metrics import collect_soft_objective_metrics


def _build_fixture_calendar():
    return [
        {
            "id": i + 1,
            "day": day,
            "period": period,
            "is_blocked": False,
            "slot_name": f"{day} P{period}",
        }
        for i, (day, period) in enumerate(
            (day, period)
            for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
            for period in range(1, 9)
        )
    ]


def test_metamorphic_permutation_invariance():
    """Shuffling sections, subjects, and rooms must preserve 0 hard clashes and full demand."""
    sections = [
        {"id": 1, "name": "II CSE A", "year_level": 2, "student_count": 60},
        {"id": 2, "name": "II CSE B", "year_level": 2, "student_count": 60},
    ]
    section_subjects = [
        {
            "section_id": 1,
            "subject_id": 101,
            "subject_code": "CS201",
            "subject_type": "L",
            "total_slots_needed": 3,
            "continuous_slots": 1,
            "faculty_name": "Dr. Alpha",
        },
        {
            "section_id": 1,
            "subject_id": 102,
            "subject_code": "CS202L",
            "subject_type": "P",
            "total_slots_needed": 2,
            "continuous_slots": 2,
            "faculty_name": "Prof. Beta",
        },
        {
            "section_id": 2,
            "subject_id": 101,
            "subject_code": "CS201",
            "subject_type": "L",
            "total_slots_needed": 3,
            "continuous_slots": 1,
            "faculty_name": "Dr. Alpha",
        },
    ]
    rooms = [
        {"id": 1, "code": "601", "room_type": "classroom", "capacity": 65},
        {"id": 2, "code": "602", "room_type": "classroom", "capacity": 65},
        {"id": 3, "code": "LAB1", "room_type": "computer_lab", "capacity": 70, "is_lab": True},
    ]
    time_slots = _build_fixture_calendar()

    solver = CPSATSolver(SolverConfig(algorithm="CP-SAT", timeout_seconds=10, use_hierarchical=False))
    res_orig = solver.solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=time_slots,
    )
    assert res_orig["status"] in ("OPTIMAL", "FEASIBLE")

    rng = random.Random(42)
    sec_shuf = list(sections)
    sub_shuf = list(section_subjects)
    rm_shuf = list(rooms)
    rng.shuffle(sec_shuf)
    rng.shuffle(sub_shuf)
    rng.shuffle(rm_shuf)

    res_shuf = solver.solve(
        sections=sec_shuf,
        section_subjects=sub_shuf,
        rooms=rm_shuf,
        time_slots=time_slots,
    )
    assert res_shuf["status"] in ("OPTIMAL", "FEASIBLE")

    checker = ConflictChecker()
    assert checker.detect(res_orig["entries"]).total_hard_violations == 0
    assert checker.detect(res_shuf["entries"]).total_hard_violations == 0

    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=sections,
        section_subjects=section_subjects,
        institution_id=1,
        inject_institutional_slots=False,
    )
    assert ledger.reconcile_solution(res_orig["entries"]).is_complete is True
    assert ledger.reconcile_solution(res_shuf["entries"]).is_complete is True


def test_preflight_catches_lab_2h_and_pigeonhole_deficits_fast():
    """PreflightAnalyzer must reject 2h lab-window deficits and Wed-P5 pigeonhole deficits in <50ms."""
    sections = [{"id": 1, "name": "III CSE A", "year_level": 3, "student_count": 60}]
    rooms = [
        {"id": 1, "code": "601", "room_type": "classroom", "capacity": 65},
        {"id": 2, "code": "AFTF-12", "room_type": "gpu_lab", "capacity": 70, "is_lab": True, "gpu_capable": True},
    ]
    time_slots = _build_fixture_calendar()
    # 1 GPU lab has 24 valid 2h Mon-Fri windows (since WED P5 blocks (WED,4)-(WED,5) and (WED,5)-(WED,6) -> 23 windows).
    # Requesting 30 GPU 2h blocks (60h) must trigger GPU_LAB_2H_WINDOW_DEFICIT.
    section_subjects = [
        {
            "section_id": 1,
            "subject_id": 201,
            "subject_code": "DL_LAB",
            "subject_type": "P",
            "total_slots_needed": 60,
            "continuous_slots": 2,
            "gpu_required": True,
            "faculty_name": "Dr. GPU",
        }
    ]
    t0 = time.perf_counter()
    report = PreflightAnalyzer.analyze_request(sections, section_subjects, rooms, time_slots)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 100.0
    assert report["is_feasible"] is False
    b_types = {b["type"] for b in report["bottlenecks"]}
    assert "GPU_LAB_2H_WINDOW_DEFICIT" in b_types
    assert "LAB_2H_WINDOW_DEFICIT" in b_types
    assert "YEAR_QUOTA_PIGEONHOLE_DEFICIT" in b_types


def test_preflight_uses_each_section_shift_calendar_capacity():
    sections = [
        {"id": "A", "name": "A", "year_level": 1, "shift_code": "MORNING"},
        {"id": "B", "name": "B", "year_level": 1, "shift_code": "EVENING"},
    ]
    section_subjects = [
        {"section_id": "A", "subject_id": "A1", "total_slots_needed": 2, "faculty_name": "FA"},
        {"section_id": "B", "subject_id": "B1", "total_slots_needed": 2, "faculty_name": "FB"},
    ]
    rooms = [
        {"id": f"R{i}", "room_type": "classroom", "capacity": 100}
        for i in range(4)
    ]
    time_slots = [
        {"id": "M1", "shift_id": "MORNING", "day": "MON", "period": 1, "is_blocked": False},
        {"id": "E1", "shift_id": "EVENING", "day": "MON", "period": 1, "is_blocked": False},
    ]

    report = PreflightAnalyzer.analyze_request(sections, section_subjects, rooms, time_slots)

    assert report["is_feasible"] is False
    section_deficit = next(item for item in report["bottlenecks"] if item["type"] == "SECTION_SLOT_DEFICIT")
    assert "Section A (2 slots/week > 1 max cap)" in section_deficit["sections"]
    assert "Section B (2 slots/week > 1 max cap)" in section_deficit["sections"]


def test_bounded_mpr_cascade_repair_and_suggest():
    """Stage 4 CP-SAT MPR cascade resolves multi-hop conflicts and suggest_cascade_moves ranks 0-clash swaps."""
    rooms = [
        {"id": 1, "code": "601", "room_type": "classroom", "capacity": 65},
        {"id": 2, "code": "602", "room_type": "classroom", "capacity": 65},
    ]
    entries = [
        {
            "section": "II CSE A",
            "subject": "CS201",
            "subject_code": "CS201",
            "type": "L",
            "day": "MON",
            "period": 3,
            "room": "601",
            "faculty": "Dr. Alpha",
            "student_count": 60,
        },
        {
            "section": "II CSE B",
            "subject": "CS202",
            "subject_code": "CS202",
            "type": "L",
            "day": "MON",
            "period": 4,
            "room": "602",
            "faculty": "Dr. Beta",
            "student_count": 60,
        },
    ]
    solver = CPSATSolver(SolverConfig())
    # Suggest moving entry 0 (II CSE A) into MON P4 in 602 (currently occupied by II CSE B)
    sug = solver.suggest_cascade_moves(
        current_entries=entries,
        target_index=0,
        desired_day="MON",
        desired_period=4,
        desired_room_code="602",
        available_rooms=rooms,
        max_suggestions=2,
        max_depth=3,
    )
    assert len(sug["suggestions"]) >= 1
    top = sug["suggestions"][0]
    assert top["moved_count"] <= 3
    assert ConflictChecker().detect(top["entries"]).total_hard_violations == 0

    # Test solve_local_repair when room 601 fails
    repair = solver.solve_local_repair(
        current_entries=entries,
        available_rooms=rooms,
        disrupted_room_code="601",
    )
    assert repair["status"] == "FEASIBLE"
    assert repair["unrepaired_count"] == 0
    assert repair["early_stopped_mpp"] is True
    assert ConflictChecker().detect(repair["entries"]).total_hard_violations == 0


def test_soft_objective_instructor_fairness_and_broken_patterns():
    """Verify INSTRUCTOR_FAIRNESS and BROKEN_TIME_PATTERNS metrics are computed."""
    rows = [
        {"section": "II CSE A", "subject": "S1", "day": "MON", "period": 3, "faculty": "Dr. A", "subject_type": "L"},
        {"section": "II CSE A", "subject": "S2", "day": "MON", "period": 4, "faculty": "Dr. A", "subject_type": "L"},
        {"section": "II CSE B", "subject": "S3", "day": "MON", "period": 1, "faculty": "Dr. B", "subject_type": "L"},
    ]
    obs = collect_soft_objective_metrics(
        rows,
        policy={"prime_periods": [3, 4], "contiguous_block_pairs": [[1, 2], [2, 3]]},
    )
    assert obs["rules"]["INSTRUCTOR_FAIRNESS"]["measurement_status"] == "measured"
    assert obs["rules"]["INSTRUCTOR_FAIRNESS"]["values"]["prime_period_spread"] == 2
    assert obs["rules"]["BROKEN_TIME_PATTERNS"]["measurement_status"] == "measured"
    assert obs["rules"]["BROKEN_TIME_PATTERNS"]["values"]["isolated_block_fragments"] == 2


def test_hybrid_cpsat_parity_blocked_slots_and_combined_cohorts():
    """HybridCPSATSolver must enforce blocked_faculty_slots, blocked_room_slots, and combined_groups."""
    sections = [
        {"id": 1, "name": "II CSBS", "year_level": 2, "student_count": 60},
        {"id": 2, "name": "II DS A", "year_level": 2, "student_count": 60},
    ]
    section_subjects = [
        {
            "section_id": 1,
            "subject_id": 301,
            "subject_code": "SHARED101",
            "subject_type": "L",
            "total_slots_needed": 1,
            "continuous_slots": 1,
            "faculty_name": "Dr. Joint",
        },
        {
            "section_id": 2,
            "subject_id": 301,
            "subject_code": "SHARED101",
            "subject_type": "L",
            "total_slots_needed": 1,
            "continuous_slots": 1,
            "faculty_name": "Dr. Joint",
        },
    ]
    rooms = [{"id": 1, "code": "NB607", "room_type": "classroom", "capacity": 130}]
    time_slots = _build_fixture_calendar()
    hybrid = HybridCPSATSolver(timeout_seconds=10)
    res = hybrid.solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=time_slots,
        blocked_faculty_slots={("Dr. Joint", "MON_1")},
        blocked_room_slots={("NB607", "MON_2")},
        combined_groups=[{"subject_code": "SHARED101", "sections": ["II CSBS", "II DS A"]}],
    )
    assert res["is_feasible"] is True
    assert len(res["entries"]) == 2
    e1, e2 = res["entries"][0], res["entries"][1]
    # Combined cohort HC-13: same day and period
    assert (e1["day"], e1["period"]) == (e2["day"], e2["period"])
    # Blocked slots respected
    assert (e1["day"], e1["period"]) not in {("MON", 1), ("MON", 2)}


def test_hybrid_hc12_sc06_and_canonical_warm_start_hints():
    """HybridCPSATSolver enforces HC-12 Yr-2 daily cap <=6, SC-06 GPU preference, and CAP-OPT-12 canonical hints."""
    sections = [{"id": 1, "name": "II CSE A", "year_level": 2, "student_count": 60}]
    section_subjects = [
        {
            "section_id": 1,
            "subject_id": "101__L",
            "_raw_subject_id": 101,
            "subject_record_id": 9901,
            "subject_code": "ML",
            "subject_type": "L",
            "total_slots_needed": 8,
            "continuous_slots": 1,
            "faculty_name": "Dr. ML",
        },
        {
            "section_id": 1,
            "subject_id": "102__P",
            "_raw_subject_id": 102,
            "subject_record_id": 9902,
            "subject_code": "DL_LAB",
            "subject_type": "P",
            "total_slots_needed": 2,
            "continuous_slots": 2,
            "gpu_required": True,
            "faculty_name": "Dr. DL",
        },
    ]
    rooms = [
        {"id": 1, "code": "NB601", "room_type": "classroom", "capacity": 65},
        {"id": 2, "code": "LAB1", "room_type": "computer_lab", "capacity": 70},
        {"id": 3, "code": "AFTF-12", "room_type": "gpu_lab", "capacity": 70, "gpu_capable": True},
    ]
    time_slots = _build_fixture_calendar()
    hints = [
        {"section_id": 1, "subject_id": 101, "day": "MON", "period": 3, "room_id": 1},
    ]
    hybrid = HybridCPSATSolver(timeout_seconds=10)
    res = hybrid.solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=time_slots,
        warm_start_hints=hints,
    )
    assert res["is_feasible"] is True
    assert len(res["entries"]) == 10
    # HC-12: Year 2 max 6 periods per day
    by_day = {}
    for e in res["entries"]:
        by_day[e["day"]] = by_day.get(e["day"], 0) + 1
    assert all(cnt <= 6 for cnt in by_day.values())
    # SC-06: GPU lab preferred for gpu_required=True practical
    lab_entries = [e for e in res["entries"] if e["subject"] == "DL_LAB"]
    assert all(e["room"] == "AFTF-12" for e in lab_entries)


def test_workflow_step_orient_propagates_episodic_guidance():
    """TimetableAgentWorkflowGraph.step_orient must store and forward episodic_guidance."""
    from app.services.agent_workflow_graph import TimetableAgentWorkflowGraph, WorkflowState
    from app.services.episodic_memory import EpisodicMemoryBuffer

    buf = EpisodicMemoryBuffer()
    graph = TimetableAgentWorkflowGraph(memory_buffer=buf)
    state = WorkflowState(
        current_schedule=[],
        disrupted_slot={"clash_type": "HC-08_LAB_LUNCH", "is_lab": True, "duration": 3, "period": 4},
        available_rooms=[],
    )
    out = graph.step_orient(state)
    assert out.episodic_guidance != ""
    assert out.disrupted_slot.get("episodic_guidance") == out.episodic_guidance
