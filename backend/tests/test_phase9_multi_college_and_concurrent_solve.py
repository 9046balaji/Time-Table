"""Phase 9 integration tests: 5-day, 7-period, HC-09/HC-14 toggles, and concurrent multi-tenant solve."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List

import pytest

from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig


def _make_slots(days: List[str], periods_per_day: int) -> List[Dict[str, Any]]:
    slots: List[Dict[str, Any]] = []
    for d in days:
        cur_m = 8 * 60 + 30
        for p in range(1, periods_per_day + 1):
            slots.append(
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
    return slots


def _solve_institution(
    *,
    institution_id: int,
    prefix: str,
    days: List[str],
    periods_per_day: int,
    constraint_params: Dict[str, Any] | None = None,
    inject_institutional_slots: bool = False,
) -> Dict[str, Any]:
    time_slots = _make_slots(days, periods_per_day)
    sections = [
        {"id": institution_id * 100 + 1, "name": f"{prefix}-SEC-A", "year_level": 2, "strength": 50},
        {"id": institution_id * 100 + 2, "name": f"{prefix}-SEC-B", "year_level": 2, "strength": 50},
    ]
    rooms = [
        {"id": institution_id * 100 + 11, "code": f"{prefix}-R1", "room_type": "CLASSROOM", "capacity": 60, "block": prefix},
        {"id": institution_id * 100 + 12, "code": f"{prefix}-R2", "room_type": "CLASSROOM", "capacity": 60, "block": prefix},
    ]
    section_subjects = [
        {
            "section_id": sections[0]["id"],
            "section_name": sections[0]["name"],
            "subject_id": institution_id * 1000 + 1,
            "subject_code": f"{prefix}101",
            "name": f"{prefix} Algorithms",
            "subject_type": "L",
            "total_slots_needed": 3,
            "lecture_slots_needed": 3,
            "tutorial_slots_needed": 0,
            "lab_slots_needed": 0,
            "lecture_faculty_id": institution_id * 1000 + 10,
            "faculty_name": f"{prefix} Faculty 1",
        },
        {
            "section_id": sections[0]["id"],
            "section_name": sections[0]["name"],
            "subject_id": institution_id * 1000 + 2,
            "subject_code": f"{prefix}102",
            "name": f"{prefix} Systems",
            "subject_type": "L",
            "total_slots_needed": 3,
            "lecture_slots_needed": 3,
            "tutorial_slots_needed": 0,
            "lab_slots_needed": 0,
            "lecture_faculty_id": institution_id * 1000 + 11,
            "faculty_name": f"{prefix} Faculty 2",
        },
        {
            "section_id": sections[1]["id"],
            "section_name": sections[1]["name"],
            "subject_id": institution_id * 1000 + 1,
            "subject_code": f"{prefix}101",
            "name": f"{prefix} Algorithms",
            "subject_type": "L",
            "total_slots_needed": 3,
            "lecture_slots_needed": 3,
            "tutorial_slots_needed": 0,
            "lab_slots_needed": 0,
            "lecture_faculty_id": institution_id * 1000 + 12,
            "faculty_name": f"{prefix} Faculty 3",
        },
    ]
    cfg = SolverConfig(
        algorithm="CP-SAT",
        institution_id=institution_id,
        timeout_seconds=15.0,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
        inject_institutional_slots=inject_institutional_slots,
        constraint_params=constraint_params or {},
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
    checker = ConflictChecker(
        operating_days=days,
        max_period=periods_per_day,
        time_slots=time_slots,
        allow_dynamic_calendar=True,
    )
    report = checker.detect(entries)
    return {
        "institution_id": institution_id,
        "prefix": prefix,
        "status": res.get("status"),
        "entries": entries,
        "is_valid": report.is_valid,
    }


@pytest.mark.no_db
def test_5day_mon_fri_schedule_solves_cleanly():
    out = _solve_institution(
        institution_id=101,
        prefix="FIVE",
        days=["MON", "TUE", "WED", "THU", "FRI"],
        periods_per_day=6,
    )
    assert out["status"] in ("OPTIMAL", "FEASIBLE")
    assert len(out["entries"]) == 9
    assert out["is_valid"] is True
    assert all(e["day"] in {"MON", "TUE", "WED", "THU", "FRI"} for e in out["entries"])


@pytest.mark.no_db
def test_7period_schedule_solves_cleanly():
    out = _solve_institution(
        institution_id=102,
        prefix="SEV",
        days=["MON", "TUE", "WED", "THU", "FRI", "SAT"],
        periods_per_day=7,
    )
    assert out["status"] in ("OPTIMAL", "FEASIBLE")
    assert len(out["entries"]) == 9
    assert out["is_valid"] is True
    assert all(1 <= int(e["period"]) <= 7 for e in out["entries"])


@pytest.mark.no_db
def test_deactivated_hc09_and_hc14_no_library_and_p7_p8_available():
    # Minimal 2-day grid where ONLY WED P7, WED P8, THU P7 are open.
    # If HC-09 locked WED/THU P7-P8, this 3-hour demand would be INFEASIBLE.
    days = ["WED", "THU"]
    slots = [
        {"id": "WED_7", "day": "WED", "period": 7, "start_time": "14:30", "end_time": "15:20", "is_blocked": False, "slot_label": "P7", "shift_id": "REGULAR"},
        {"id": "WED_8", "day": "WED", "period": 8, "start_time": "15:20", "end_time": "16:10", "is_blocked": False, "slot_label": "P8", "shift_id": "REGULAR"},
        {"id": "THU_7", "day": "THU", "period": 7, "start_time": "14:30", "end_time": "15:20", "is_blocked": False, "slot_label": "P7", "shift_id": "REGULAR"},
    ]
    cfg = SolverConfig(
        algorithm="CP-SAT",
        institution_id=103,
        timeout_seconds=10.0,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
        inject_institutional_slots=False,
        constraint_params={
            "HC-09": {"is_active": False},
            "HC-14": {"is_active": False},
        },
        random_seed=42,
        num_search_workers=1,
    )
    solver = CPSATSolver(cfg)
    res = solver.solve(
        sections=[{"id": 901, "name": "HC-OFF-A", "year_level": 3, "strength": 50}],
        section_subjects=[{
            "section_id": 901,
            "section_name": "HC-OFF-A",
            "subject_id": 9001,
            "subject_code": "CS301",
            "name": "Theory",
            "subject_type": "L",
            "total_slots_needed": 3,
            "lecture_slots_needed": 3,
            "tutorial_slots_needed": 0,
            "lab_slots_needed": 0,
            "lecture_faculty_id": 9010,
            "faculty_name": "Prof. Off",
        }],
        rooms=[{"id": 911, "code": "R-911", "room_type": "CLASSROOM", "capacity": 60, "block": "B1"}],
        time_slots=slots,
    )
    assert res.get("status") in ("OPTIMAL", "FEASIBLE")
    entries = res.get("entries", [])
    assert len(entries) == 3
    assert all("22LB" not in str(e.get("subject_code", "")) for e in entries)


@pytest.mark.no_db
def test_concurrent_two_institution_solve_isolated():
    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_a = pool.submit(
            _solve_institution,
            institution_id=201,
            prefix="INSTA",
            days=["MON", "TUE", "WED", "THU", "FRI"],
            periods_per_day=7,
        )
        fut_b = pool.submit(
            _solve_institution,
            institution_id=202,
            prefix="INSTB",
            days=["SUN", "MON", "TUE", "WED", "THU"],
            periods_per_day=6,
        )
        res_a = fut_a.result(timeout=30)
        res_b = fut_b.result(timeout=30)

    assert res_a["status"] in ("OPTIMAL", "FEASIBLE") and res_a["is_valid"] is True
    assert res_b["status"] in ("OPTIMAL", "FEASIBLE") and res_b["is_valid"] is True
    assert all(str(e.get("room", "")).startswith("INSTA-") for e in res_a["entries"])
    assert all(str(e.get("room", "")).startswith("INSTB-") for e in res_b["entries"])
    assert all(e["day"] != "SUN" for e in res_a["entries"])
    assert all(e["day"] != "FRI" for e in res_b["entries"])
