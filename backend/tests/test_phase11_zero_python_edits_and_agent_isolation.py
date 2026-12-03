"""Phase 11 tests: Zero-Python-Edits non-VFSTR institution solve & ConstraintContextService tenant isolation."""

from __future__ import annotations

import pytest

from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig


@pytest.mark.no_db
def test_non_vfstr_college_solves_without_python_edits():
    """Verify an institution with completely foreign subject codes, room prefixes, and SUN-THU + prayer grid."""
    days = ["SUN", "MON", "TUE", "WED", "THU"]
    time_slots = []
    for d in days:
        cur_m = 8 * 60
        for p in range(1, 8):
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
                    "interval_type": "TEACHING_PERIOD",
                }
            )
            cur_m += 50
            if p == 4:
                time_slots.append(
                    {
                        "id": f"{d}_PRAYER",
                        "day": d,
                        "period": None,
                        "start_time": f"{cur_m // 60:02d}:{cur_m % 60:02d}",
                        "end_time": f"{(cur_m + 35) // 60:02d}:{(cur_m + 35) % 60:02d}",
                        "is_blocked": True,
                        "slot_label": "DHUHR PRAYER",
                        "shift_id": "REGULAR",
                        "interval_type": "PRAYER_INTERVAL",
                    }
                )
                cur_m += 35

    sections = [
        {"id": 5001, "name": "BIO-Y1-A", "year_level": 1, "strength": 45},
        {"id": 5002, "name": "CHEM-Y1-A", "year_level": 1, "strength": 45},
    ]
    rooms = [
        {"id": 6001, "code": "SCI-101", "room_type": "CLASSROOM", "capacity": 55, "block": "SCI"},
        {"id": 6002, "code": "SCI-102", "room_type": "CLASSROOM", "capacity": 55, "block": "SCI"},
        {"id": 6003, "code": "WETLAB-1", "room_type": "COMPUTER_LAB", "capacity": 55, "block": "SCI"},
    ]
    section_subjects = [
        {
            "section_id": 5001,
            "section_name": "BIO-Y1-A",
            "subject_id": 7001,
            "subject_code": "BIO101",
            "name": "Cell Biology",
            "subject_type": "L",
            "total_slots_needed": 3,
            "lecture_slots_needed": 3,
            "tutorial_slots_needed": 0,
            "lab_slots_needed": 0,
            "lecture_faculty_id": 8001,
            "faculty_name": "Dr. Layla Hassan",
        },
        {
            "section_id": 5001,
            "section_name": "BIO-Y1-A",
            "subject_id": 7002,
            "subject_code": "BIO101P",
            "name": "Cell Biology Lab",
            "subject_type": "P",
            "total_slots_needed": 2,
            "continuous_slots": 2,
            "lecture_slots_needed": 0,
            "tutorial_slots_needed": 0,
            "lab_slots_needed": 2,
            "lab_lead_faculty_id": 8002,
            "faculty_name": "Dr. Tariq Mansour",
        },
        {
            "section_id": 5002,
            "section_name": "CHEM-Y1-A",
            "subject_id": 7003,
            "subject_code": "CHEM101",
            "name": "Organic Chemistry",
            "subject_type": "L",
            "total_slots_needed": 3,
            "lecture_slots_needed": 3,
            "tutorial_slots_needed": 0,
            "lab_slots_needed": 0,
            "lecture_faculty_id": 8003,
            "faculty_name": "Dr. Nadia Al-Farsi",
        },
    ]

    cfg = SolverConfig(
        algorithm="CP-SAT",
        institution_id=77,
        timeout_seconds=15.0,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
        inject_institutional_slots=False,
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
    entries = res.get("entries", [])
    assert res.get("status") in ("OPTIMAL", "FEASIBLE")
    assert len(entries) == 8

    checker = ConflictChecker(
        operating_days=days,
        max_period=7,
        time_slots=time_slots,
        allow_dynamic_calendar=True,
    )
    report = checker.detect(entries)
    assert report.is_valid is True
    assert all(e["day"] in set(days) for e in entries)
    assert all(str(e["room"]).startswith(("SCI-", "WETLAB-")) for e in entries)
