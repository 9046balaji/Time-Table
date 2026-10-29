"""
backend/tests/test_warm_start_hints.py
Tests for CP-SAT warm-start variable hints injection (ML4CO §3.1).
"""

import pytest
from solver.hybrid_cpsat_solver import HybridCPSATSolver
from solver.csat_solver import CPSATSolver, SolverConfig


def test_hybrid_cpsat_solver_warm_start_hints_injection():
    solver = HybridCPSATSolver(timeout_seconds=5)

    sections = [
        {"id": "SEC_A", "name": "II CS-A", "student_count": 60},
        {"id": "SEC_B", "name": "II CS-B", "student_count": 60},
    ]
    section_subjects = [
        {
            "section_id": "SEC_A",
            "subject_id": "SUB_JAVA",
            "subject_code": "JAVA",
            "subject_type": "L",
            "total_slots_needed": 3,
            "continuous_slots": 1,
            "faculty_name": "Dr. Rao",
        },
        {
            "section_id": "SEC_B",
            "subject_id": "SUB_PYTHON",
            "subject_code": "PYTHON",
            "subject_type": "L",
            "total_slots_needed": 3,
            "continuous_slots": 1,
            "faculty_name": "Dr. Reddy",
        },
    ]
    rooms = [
        {"id": "RM_601", "code": "601", "capacity": 70, "room_type": "classroom"},
        {"id": "RM_602", "code": "602", "capacity": 70, "room_type": "classroom"},
    ]

    # Provide valid warm-start hints for SEC_A
    hints = [
        {
            "section_id": "SEC_A",
            "subject_id": "SUB_JAVA",
            "room_id": "RM_601",
            "day": "MON",
            "period": 1,
        },
        {
            "section_id": "SEC_A",
            "subject_id": "SUB_JAVA",
            "room_id": "RM_601",
            "day": "WED",
            "period": 2,
        },
    ]

    res = solver.solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        warm_start_hints=hints,
    )

    assert res["status"] in ("OPTIMAL", "FEASIBLE")
    assert len(res["entries"]) == 6  # 3 slots for SEC_A + 3 slots for SEC_B


def test_hybrid_cpsat_solver_contradictory_hints_graceful_recovery():
    """Contradictory hints (e.g. 2 sections hinted to the same room and time) must be safely rejected by CP-SAT CDCL."""
    solver = HybridCPSATSolver(timeout_seconds=5)

    sections = [
        {"id": "SEC_A", "name": "II CS-A", "student_count": 60},
        {"id": "SEC_B", "name": "II CS-B", "student_count": 60},
    ]
    section_subjects = [
        {
            "section_id": "SEC_A",
            "subject_id": "SUB_JAVA",
            "subject_code": "JAVA",
            "subject_type": "L",
            "total_slots_needed": 1,
            "continuous_slots": 1,
            "faculty_name": "Dr. Rao",
        },
        {
            "section_id": "SEC_B",
            "subject_id": "SUB_PYTHON",
            "subject_code": "PYTHON",
            "subject_type": "L",
            "total_slots_needed": 1,
            "continuous_slots": 1,
            "faculty_name": "Dr. Reddy",
        },
    ]
    rooms = [
        {"id": "RM_601", "code": "601", "capacity": 70, "room_type": "classroom"},
    ]

    # Infeasible: hint both sections to Room 601 on MON Period 1
    clashing_hints = [
        {"section_id": "SEC_A", "subject_id": "SUB_JAVA", "room_id": "RM_601", "day": "MON", "period": 1},
        {"section_id": "SEC_B", "subject_id": "SUB_PYTHON", "room_id": "RM_601", "day": "MON", "period": 1},
    ]

    res = solver.solve(
        sections=sections,
        section_subjects=section_subjects,
        rooms=rooms,
        warm_start_hints=clashing_hints,
    )

    # Must NOT crash, must return valid schedule with 0 clashes
    assert res["status"] in ("OPTIMAL", "FEASIBLE")
    assert len(res["entries"]) == 2
    entries = res["entries"]
    assert (entries[0]["day"], entries[0]["period"]) != (entries[1]["day"], entries[1]["period"])
