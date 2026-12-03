"""Phase 14 parity tests comparing baseline 'boolean' vs 'interval_v2' AddNoOverlap mode."""

from __future__ import annotations

import pytest

from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig


@pytest.mark.no_db
@pytest.mark.parametrize("solver_mode", ["boolean", "interval_v2"])
def test_boolean_and_interval_v2_solver_modes_produce_valid_schedules(solver_mode: str):
    days = ["MON", "TUE", "WED", "THU", "FRI"]
    time_slots = []
    for d in days:
        cur_m = 8 * 60 + 30
        for p in range(1, 7):
            time_slots.append(
                {
                    "id": f"{d}_{p}",
                    "day": d,
                    "period": p,
                    "start_time": f"{cur_m // 60:02d}:{cur_m % 60:02d}",
                    "end_time": f"{(cur_m + 50) // 60:02d}:{(cur_m + 50) % 60:02d}",
                    "is_blocked": False,
                    "slot_label": f"P{p}",
                    "shift_id": "REGULAR",
                }
            )
            cur_m += 50

    sections = [
        {"id": 1, "name": "IV-SEC-A", "year_level": 2, "strength": 50},
        {"id": 2, "name": "IV-SEC-B", "year_level": 2, "strength": 50},
    ]
    rooms = [
        {"id": 11, "code": "IV-CR1", "room_type": "CLASSROOM", "capacity": 60, "block": "B1"},
        {"id": 12, "code": "IV-LAB1", "room_type": "COMPUTER_LAB", "capacity": 60, "block": "B1"},
    ]
    section_subjects = [
        {
            "section_id": 1,
            "section_name": "IV-SEC-A",
            "subject_id": 101,
            "subject_code": "IV101",
            "name": "Theory A",
            "subject_type": "L",
            "total_slots_needed": 3,
            "lecture_slots_needed": 3,
            "tutorial_slots_needed": 0,
            "lab_slots_needed": 0,
            "lecture_faculty_id": 201,
            "faculty_name": "Fac A",
        },
        {
            "section_id": 1,
            "section_name": "IV-SEC-A",
            "subject_id": 102,
            "subject_code": "IV101P",
            "name": "Lab A",
            "subject_type": "P",
            "total_slots_needed": 2,
            "continuous_slots": 2,
            "lecture_slots_needed": 0,
            "tutorial_slots_needed": 0,
            "lab_slots_needed": 2,
            "lab_lead_faculty_id": 202,
            "faculty_name": "Fac B",
        },
        {
            "section_id": 2,
            "section_name": "IV-SEC-B",
            "subject_id": 101,
            "subject_code": "IV101",
            "name": "Theory A",
            "subject_type": "L",
            "total_slots_needed": 3,
            "lecture_slots_needed": 3,
            "tutorial_slots_needed": 0,
            "lab_slots_needed": 0,
            "lecture_faculty_id": 203,
            "faculty_name": "Fac C",
        },
    ]
    cfg = SolverConfig(
        algorithm="CP-SAT",
        institution_id=1,
        timeout_seconds=15.0,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
        inject_institutional_slots=False,
        solver_mode=solver_mode,
        random_seed=42,
        num_search_workers=2,
    )
    solver = CPSATSolver(cfg)
    res = solver.solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=time_slots,
    )
    assert res.get("status") in ("OPTIMAL", "FEASIBLE")
    entries = res.get("entries", [])
    assert len(entries) == 8
    checker = ConflictChecker(
        operating_days=days,
        max_period=6,
        time_slots=time_slots,
        allow_dynamic_calendar=True,
    )
    assert checker.detect(entries).is_valid is True
