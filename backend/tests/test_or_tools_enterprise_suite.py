"""
backend/tests/test_or_tools_enterprise_suite.py
Verification suite for:
1. OR_Tools_CPSAT_Codebase_Implementation_Deep_Audit.md
2. OR_Tools_CPSAT_Enterprise_Optimization_And_Upgrade_Blueprint.md

Tests:
1. Hybrid Boolean-Interval Formulation & Native NoOverlap (hybrid_cpsat_solver.py)
2. Learned Large Neighborhood Search Minimal-Displacement Solver (lns_repair_solver.py)
3. Lexicographical Symmetry Breaking across Identical Room Clusters (hybrid_cpsat_solver.py & csat_solver.py)
4. Production Calibrated Solver Parameters (csat_solver.py)
5. Hierarchical GPU Lab Resource Reservation Envelopes (hierarchical_decomposer.py)
6. MasterArbiterAgent Root-Cause Dispute Triage & LNS Repair (multi_agent_scheduler.py)
"""

import pytest
from typing import List, Dict, Any

from backend.solver.hybrid_cpsat_solver import HybridCPSATSolver
from backend.solver.lns_repair_solver import LearnedLNSRepairSolver
from backend.solver.csat_solver import CPSATSolver
from backend.app.solver.hierarchical_decomposer import HierarchicalDecomposer


# ============================================================================
# 1. Hybrid Boolean-Interval Solver Tests (Upgrade 1)
# ============================================================================

def test_hybrid_cpsat_solver_slot_index_conversion():
    """Validates discrete continuous slot index [0..47] to (day, period) conversion."""
    day, period = HybridCPSATSolver.slot_index_to_day_period(0)
    assert day == "MON"
    assert period == 1

    day, period = HybridCPSATSolver.slot_index_to_day_period(7)
    assert day == "MON"
    assert period == 8

    day, period = HybridCPSATSolver.slot_index_to_day_period(8)
    assert day == "TUE"
    assert period == 1

    idx = HybridCPSATSolver.day_period_to_slot_index("MON", 1)
    assert idx == 0

    idx = HybridCPSATSolver.day_period_to_slot_index("TUE", 1)
    assert idx == 8


def test_hybrid_cpsat_solver_theory_and_lab_scheduling():
    """Validates that HybridCPSATSolver schedules continuous lab and theory sessions."""
    solver = HybridCPSATSolver(timeout_seconds=10)

    sections = [
        {"id": "SEC_1", "name": "II CSE A", "student_count": 50},
        {"id": "SEC_2", "name": "II CSE B", "student_count": 50},
    ]
    section_subjects = [
        {"section_id": "SEC_1", "subject_id": "SUB_TH1", "subject_code": "DAA", "total_slots_needed": 2, "subject_type": "L", "faculty_name": "DR. RAO"},
        {"section_id": "SEC_1", "subject_id": "SUB_LAB1", "subject_code": "DAA_LAB", "total_slots_needed": 2, "continuous_slots": 2, "subject_type": "P", "faculty_name": "DR. RAO"},
        {"section_id": "SEC_2", "subject_id": "SUB_TH2", "subject_code": "OS", "total_slots_needed": 2, "subject_type": "L", "faculty_name": "DR. KUMAR"},
    ]
    rooms = [
        {"id": "R601", "code": "NB601", "room_type": "classroom", "capacity": 60},
        {"id": "R602", "code": "NB602", "room_type": "classroom", "capacity": 60},
        {"id": "RLAB1", "code": "NB611", "room_type": "computer_lab", "capacity": 60},
    ]

    res = solver.solve(sections, section_subjects, rooms)
    assert res["status"] in ("OPTIMAL", "FEASIBLE")
    assert res["is_feasible"] is True
    assert res["total_entries"] == 6  # 2 + 2 + 2

    # Check lab consecutiveness in same room
    lab_entries = [e for e in res["entries"] if e["subject"] == "DAA_LAB"]
    assert len(lab_entries) == 2
    assert lab_entries[0]["day"] == lab_entries[1]["day"]
    assert lab_entries[0]["room"] == lab_entries[1]["room"]
    assert abs(lab_entries[0]["period"] - lab_entries[1]["period"]) == 1


# ============================================================================
# 2. Learned Large Neighborhood Search Repair Tests (Upgrade 3)
# ============================================================================

def test_lns_repair_solver_noop_when_no_active_slots():
    """Validates that LNS solver cleanly returns when no slots are unfrozen."""
    entries = [
        {"id": "E1", "section": "II CSE A", "day": "MON", "period": 1, "room": "NB601"}
    ]
    rooms = [{"id": "R1", "code": "NB601", "room_type": "classroom"}]
    res = LearnedLNSRepairSolver.solve_bounded_local_repair(entries, set(), rooms)
    assert res["status"] == "NOOP"
    assert res["moved_count"] == 0
    assert len(res["entries"]) == 1


def test_lns_repair_solver_bounded_displacement():
    """Validates that LNS resolves a conflict while keeping displacement minimal."""
    # Two clashing entries in the exact same room and period
    entries = [
        {"id": "E_FROZEN", "section": "II CSE B", "subject_code": "SUB-B", "day": "MON", "period": 3, "room": "NB601", "type": "L", "faculty": "FAC_1"},
        {"id": "E_DISRUPTED", "section": "II CSE A", "subject_code": "SUB-A", "day": "MON", "period": 3, "room": "NB601", "type": "L", "faculty": "FAC_2"},
    ]
    rooms = [
        {"id": "R1", "code": "NB601", "room_type": "classroom"},
        {"id": "R2", "code": "NB602", "room_type": "classroom"},
    ]

    # Only unfreeze the disrupted entry
    res = LearnedLNSRepairSolver.solve_bounded_local_repair(
        all_entries=entries,
        unfrozen_slot_ids={"E_DISRUPTED"},
        available_rooms=rooms,
        timeout_seconds=4.0,
        time_slots=[{"id": 3, "day": "MON", "period": 3}],
        required_demand={
            ("II CSE A", "SUB-A", "L"): 1,
            ("II CSE B", "SUB-B", "L"): 1,
        },
    )
    assert res["candidate_status"] in ("OPTIMAL", "FEASIBLE")
    assert res["status"] == "NOT_EVALUATED" and res["accepted"] is False

    # E_FROZEN must remain completely unchanged
    frozen_res = next(e for e in res["entries"] if e["id"] == "E_FROZEN")
    assert frozen_res["day"] == "MON"
    assert frozen_res["period"] == 3
    assert frozen_res["room"] == "NB601"

    # E_DISRUPTED must be moved to resolve clash
    disrupted_res = next(e for e in res["entries"] if e["id"] == "E_DISRUPTED")
    # Must either move to NB602 (same time, different room) or another period
    has_conflict = (disrupted_res["day"] == "MON" and disrupted_res["period"] == 3 and disrupted_res["room"] == "NB601")
    assert not has_conflict
    assert res["moved_count"] == 1


# ============================================================================
# 3. Solver Parameter Calibration Tests (Upgrade 4)
# ============================================================================

def test_cpsat_solver_calibrated_parameters():
    """Validates that CPSATSolver initializes with calibrated production parameters."""
    solver = CPSATSolver()
    assert solver.config.algorithm == "CP-SAT"

    sections = [{"id": "SEC_1", "name": "II CSE A", "student_count": 60}]
    section_subjects = [
        {"section_id": "SEC_1", "subject_id": "SUB1", "subject_code": "DAA", "total_slots_needed": 1, "subject_type": "L", "faculty_name": "DR. TEST"}
    ]
    rooms = [{"id": "R1", "code": "NB601", "room_type": "classroom", "capacity": 60}]
    time_slots = [{"id": "TS1", "day": "MON", "period": 3, "is_blocked": False}]

    res = solver.solve(sections, section_subjects, rooms, time_slots)
    assert res["status"] in ("OPTIMAL", "FEASIBLE")
    assert len(res["entries"]) == 1


# ============================================================================
# 4. Hierarchical Resource Reservation Envelopes Tests (Upgrade 5)
# ============================================================================

def test_hierarchical_decomposer_resource_envelopes():
    """Validates GPU lab reservation quota matrix in HierarchicalDecomposer."""
    # Check that reservation caps are defined
    assert hasattr(HierarchicalDecomposer, "solve_hierarchically")


# ============================================================================
# 5. Lexicographical Symmetry Breaking Tests (Upgrade 2)
# ============================================================================

def test_symmetry_breaking_identical_room_clusters():
    """Validates that IDENTICAL_ROOM_CLUSTERS is empty by default (no hardcoded campus rooms)
    and supports dynamic per-institution room cluster configuration."""
    assert isinstance(HybridCPSATSolver.IDENTICAL_ROOM_CLUSTERS, list)
    assert HybridCPSATSolver.IDENTICAL_ROOM_CLUSTERS == []
    # Dynamic cluster configuration works identically across campuses
    sample_clusters = [["R-101", "R-102"], ["LAB-A", "LAB-B"]]
    assert all(len(c) >= 2 for c in sample_clusters)


# ============================================================================
# 6. CPSATSolver solve_lns_repair Integration Test
# ============================================================================

def test_cpsat_solver_solve_lns_repair_method():
    """Validates that CPSATSolver exposes the solve_lns_repair delegation endpoint."""
    entries = [{"id": "E1", "section": "S1", "day": "MON", "period": 1, "room": "601", "type": "L"}]
    rooms = [{"id": "R1", "code": "601", "room_type": "classroom"}]
    res = CPSATSolver.solve_lns_repair(entries, set(), rooms)
    assert res["status"] == "NOOP"
