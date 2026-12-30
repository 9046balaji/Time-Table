"""Regression test for ISSUE-10: academic_year and institution_id propagation."""
from __future__ import annotations

import pytest

from solver.conflict_checker import ConflictChecker
from solver.csat_solver import CPSATSolver, SolverConfig


@pytest.mark.parametrize(
    ("inst_id", "days", "periods", "sec_id", "sec_name", "sub_code"),
    [
        (101, ["MON", "TUE", "WED", "THU", "FRI", "SAT"], 8, 1001, "CSE-A", "CS201"),
        (102, ["SUN", "MON", "TUE", "WED", "THU"], 7, 2001, "CSE-A", "EC301"),
        (103, ["MON", "TUE", "WED", "THU", "FRI"], 6, 3001, "ME-A", "ME101"),
        (104, ["MON", "TUE", "WED", "THU", "FRI", "SAT"], 10, 4001, "IT-A", "IT201"),
    ],
)
def test_solver_propagates_academic_year_for_demand_reconciliation(
    inst_id: int,
    days: list[str],
    periods: int,
    sec_id: int,
    sec_name: str,
    sub_code: str,
) -> None:
    """Sections carrying academic_year must still reconcile OPTIMAL with 0 unmapped periods."""
    time_slots = [
        {"id": idx + 1, "day": day, "period": period, "is_lab_slot": True}
        for idx, (day, period) in enumerate(
            (d, p) for d in days for p in range(1, periods + 1)
        )
    ]
    sections = [
        {
            "id": sec_id,
            "name": sec_name,
            "strength": 50,
            "year": 2,
            "year_level": 2,
            "department": "CSE",
            "academic_year": "2026-27",
        }
    ]
    rooms = [
        {
            "id": 300 + inst_id,
            "code": f"R-{inst_id}01",
            "room_type": "classroom",
            "capacity": 70,
            "is_available": True,
        }
    ]
    section_subjects = [
        {
            "section_id": sec_id,
            "section_record_id": sec_id,
            "section": sec_name,
            "subject_id": 100 + inst_id,
            "subject_code": sub_code,
            "subject_name": f"{sub_code} Theory",
            "component": "L",
            "subject_type": "L",
            "activity_type": "L",
            "faculty_id": 200 + inst_id,
            "faculty_name": f"Dr. Tenant{inst_id}",
            "slots_needed": 3,
            "total_slots_needed": 3,
            "lecture_slots_needed": 3,
            "tutorial_slots_needed": 0,
            "lab_slots_needed": 0,
            "slot_type": "L",
            "is_lab": False,
        }
    ]

    result = CPSATSolver(config=SolverConfig(timeout_seconds=10, relative_gap_limit=0.0, num_search_workers=1)).solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=time_slots,
        allow_dynamic_calendar=True,
    )

    entries = result.get("entries", [])
    assert result.get("status") == "OPTIMAL"
    assert result.get("is_complete") is True
    assert result.get("completion_rate") == 100.0
    assert len(entries) == 3
    assert all(e.get("academic_year") == "2026-27" for e in entries)
    assert all(e.get("room") or e.get("room_code") or e.get("room_id") for e in entries)

    demand_report = result.get("demand_report") or {}
    assert demand_report.get("total_unmapped_periods") == 0
    assert demand_report.get("total_unscheduled_periods") == 0

    clashes = ConflictChecker().detect(entries, check_extended_rules=True)
    assert clashes.total_hard_violations == 0
