"""Regression test for ISSUE-12: dynamic-calendar >=30-section solves must not inject phantom VFSTR slots."""
from __future__ import annotations

from solver.conflict_checker import ConflictChecker
from solver.csat_solver import CPSATSolver, SolverConfig, _should_inject_institutional_slots


def test_should_inject_institutional_slots_respects_dynamic_calendar() -> None:
    # Legacy VFSTR mode (allow_dynamic_calendar=False) preserves >=30 rule
    assert _should_inject_institutional_slots(SolverConfig(allow_dynamic_calendar=False), 44) is True
    assert _should_inject_institutional_slots(SolverConfig(allow_dynamic_calendar=False), 29) is False
    # Generic dynamic calendar mode never auto-injects phantom slots
    assert _should_inject_institutional_slots(SolverConfig(allow_dynamic_calendar=True), 44) is False
    # Explicit override always wins
    assert _should_inject_institutional_slots(
        SolverConfig(allow_dynamic_calendar=True, inject_institutional_slots=True), 10
    ) is True
    assert _should_inject_institutional_slots(
        SolverConfig(allow_dynamic_calendar=False, inject_institutional_slots=False), 44
    ) is False


def test_44_section_roomed_dynamic_calendar_is_optimal_without_phantom_demand() -> None:
    days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    time_slots = [
        {"id": i + 1, "day": d, "period": p, "is_lab_slot": p in (1, 2, 3, 4, 5, 6)}
        for i, (d, p) in enumerate((d, p) for d in days for p in range(1, 9))
    ]
    sections = [
        {
            "id": 1000 + i,
            "name": f"Y{(i // 11) + 1}-SEC-{(i % 11) + 1:02d}",
            "strength": 55,
            "year": (i // 11) + 1,
            "year_level": (i // 11) + 1,
            "department": "CSE",
            "academic_year": "2026-27",
        }
        for i in range(44)
    ]
    rooms = [
        {"id": 5000 + i, "code": f"CR-{i + 1:02d}", "room_type": "classroom", "capacity": 70, "is_available": True}
        for i in range(50)
    ]
    section_subjects = []
    for i, sec in enumerate(sections):
        yr = sec["year"]
        for j in range(3):
            fid = 2000 + ((i * 3 + j) % 60)
            section_subjects.append(
                {
                    "section_id": sec["id"],
                    "section_record_id": sec["id"],
                    "section": sec["name"],
                    "subject_id": 3000 + yr * 10 + j,
                    "subject_code": f"CS{yr}0{j + 1}",
                    "subject_name": f"Course Y{yr}-{j + 1}",
                    "component": "L",
                    "subject_type": "L",
                    "activity_type": "L",
                    "faculty_id": fid,
                    "faculty_name": f"Dr. F{fid}",
                    "slots_needed": 3,
                    "total_slots_needed": 3,
                    "lecture_slots_needed": 3,
                    "tutorial_slots_needed": 0,
                    "lab_slots_needed": 0,
                    "slot_type": "L",
                    "is_lab": False,
                }
            )

    # Use real SolverConfig fields (time_limit_seconds was ignored by Pydantic)
    # and deterministic single-worker two_stage solving (~2s vs ~80s / CI timeout
    # across 44 sequential boolean stages under parallel xdist contention).
    res = CPSATSolver(
        config=SolverConfig(
            solver_mode="two_stage",
            timeout_seconds=60,
            num_search_workers=1,
            random_seed=42,
        )
    ).solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=time_slots,
        allow_dynamic_calendar=True,
    )
    entries = res.get("entries", [])
    dr = res.get("demand_report") or {}
    clashes = ConflictChecker().detect(entries, check_extended_rules=True)

    assert res.get("status") in ("OPTIMAL", "FEASIBLE")
    assert res.get("is_complete") is True
    assert res.get("completion_rate") == 100.0
    assert len(entries) == 396
    assert dr.get("total_raw_periods") == 396
    assert dr.get("total_normalized_demand") == 396
    assert dr.get("total_unmapped_periods") == 0
    assert dr.get("total_unscheduled_periods") == 0
    assert sum(1 for e in entries if e.get("room")) == 396
    assert sum(1 for e in entries if e.get("academic_year") == "2026-27") == 396
    assert clashes.total_hard_violations == 0
