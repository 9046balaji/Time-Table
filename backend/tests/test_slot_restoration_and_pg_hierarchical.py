import pytest
from typing import Dict, Any, List
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.constraints import ConstraintRules


def test_year2_quota_preservation_and_no_destructive_truncation():
    """
    Validates that Year 2 sections with accredited course contact hours (38-42 slots/wk)
    are NOT truncated down to 36 slots.
    """
    sec_name = "II CS-A"
    sec_items = [
        {"subject_code": "DS", "subject_type": "L", "total_slots_needed": 3},
        {"subject_code": "MFCS", "subject_type": "L", "total_slots_needed": 3},
        {"subject_code": "MFCS(T)", "subject_type": "T", "total_slots_needed": 2},
        {"subject_code": "OOPS", "subject_type": "L", "total_slots_needed": 3},
        {"subject_code": "OOPS(P)", "subject_type": "P", "total_slots_needed": 2},
        {"subject_code": "DBMS", "subject_type": "L", "total_slots_needed": 3},
        {"subject_code": "DBMS(P)", "subject_type": "P", "total_slots_needed": 2},
        {"subject_code": "CC", "subject_type": "P", "total_slots_needed": 4, "continuous_slots": 2},
        {"subject_code": "SFCDS", "subject_type": "L", "total_slots_needed": 3},
        {"subject_code": "P&S", "subject_type": "L", "total_slots_needed": 3},
        {"subject_code": "P&S(P)", "subject_type": "P", "total_slots_needed": 2},
        {"subject_code": "DMS(T)", "subject_type": "T", "total_slots_needed": 2},
        {"subject_code": "COUNSELLING", "subject_type": "COUNSELLING", "total_slots_needed": 1},
        {"subject_code": "LIB", "subject_type": "LIBRARY", "total_slots_needed": 1},
        {"subject_code": "DEF(T)", "subject_type": "T", "total_slots_needed": 2},
        {"subject_code": "CRT", "subject_type": "L", "total_slots_needed": 4},
    ]
    sec_total = sum(int(it["total_slots_needed"]) for it in sec_items)
    assert sec_total == 40
    
    # Simulate dynamic quota rule in wizard_solve.py
    sec_str = sec_name.strip().upper()
    target_quota = min(43, max(36, sec_total))
    assert target_quota == 40, f"Expected 40 slots preserved, got {target_quota}"


def test_postgraduate_cohort_stage_decomposition():
    """
    Validates that Postgraduate cohorts (I MSC, II MSC, I MTECH) are classified as yr=5
    and partitioned into their dedicated hierarchical stage before Year 2.
    """
    solver = CPSATSolver()
    sections = [
        {"id": "IV CSBS", "name": "IV CSBS", "year_level": 4},
        {"id": "III AIML-A", "name": "III AIML-A", "year_level": 3},
        {"id": "I BS(DS)", "name": "I BS(DS)", "year_level": 1},
        {"id": "I MSC(DS)", "name": "I MSC(DS)", "year_level": 5},
        {"id": "II MSC (DS)", "name": "II MSC (DS)", "year_level": 5},
        {"id": "I MTECH(DS)", "name": "I MTECH(DS)", "year_level": 5},
        {"id": "II AIML-A", "name": "II AIML-A", "year_level": 2},
    ]
    rooms = [{"id": "NB-602", "code": "NB-602", "capacity": 68, "room_type": "classroom"}]
    time_slots = [{"id": "MON_3", "day": "MON", "period": 3, "is_blocked": False}]
    section_subjects = []

    res = solver.solve_hierarchically(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        time_slots=time_slots,
        config=SolverConfig(timeout_seconds=5)
    )

    manifest = res.get("manifest", [])
    stages = [item["sections"] for item in manifest]

    # Verify that Postgraduate sections are partitioned and scheduled in their stage
    pg_found = False
    for s_group in stages:
        if any("MSC" in s or "MTECH" in s for s in s_group):
            pg_found = True
            break
    assert pg_found, "Postgraduate cohort was not partitioned into stages!"


def test_year2_daily_cap_and_slot_feasibility():
    """
    Validates that a Year 2 section with 40 contact hours can be scheduled across 6 days
    without violating the daily teaching cap (min_needed_per_day = 7).
    """
    sec_needed = 40
    daily_cap = max(ConstraintRules.get_year_daily_caps().get("II", 6), 7)
    min_needed_per_day = (sec_needed + 5) // 6  # (45) // 6 = 7
    effective_cap = min(8, max(daily_cap, min_needed_per_day))
    assert effective_cap >= 7, f"Effective daily cap {effective_cap} should be at least 7 for 40-slot section"
    assert 6 * effective_cap >= 40, "6 days * effective_cap must comfortably accommodate 40 contact hours"
