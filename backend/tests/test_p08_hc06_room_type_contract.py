"""HC-06 bidirectional room-type enforcement regressions."""

import pytest

from backend.solver.conflict_checker import ConflictChecker
from backend.solver.constraints import ConstraintRules
from backend.solver.csat_solver import CPSATSolver, SolverConfig


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("subject_type", "subject_code", "room_type", "room_code", "expected"),
    [
        ("L", "THEORY101", "classroom", "NB607", True),
        ("L", "THEORY101", "computer_lab", "LAB-01", False),
        ("L", "THEORY101", "gpu_lab", "AFTF-12", False),
        ("P", "PRACTICAL101", "computer_lab", "LAB-01", True),
        ("P", "PRACTICAL101", "gpu_lab", "AFTF-12", True),
        ("P", "PRACTICAL101", "classroom", "NB607", False),
        ("T", "MATH-TUTORIAL", "computer_lab", "LAB-01", False),
        ("T", "CS-PROGRAMMING", "computer_lab", "LAB-01", True),
        ("T", "CS-PROGRAMMING", "classroom", "NB607", True),
        ("L", "THEORY101", "virtual_room", "VIRTUAL_LIBRARY", True),
    ],
)
def test_room_type_compatibility_covers_both_directions_and_virtual_exception(
    subject_type, subject_code, room_type, room_code, expected,
):
    assert ConstraintRules.is_room_compatible(
        subject_type, room_type, room_code, subject_code,
    ) is expected


@pytest.mark.no_db
def test_independent_hc06_detects_theory_in_lab_and_practical_in_classroom():
    entries = [
        {"section_id": 1, "section": "II SYNTH-A", "subject_code": "THEORY101",
         "subject_type": "L", "room": "LAB-01", "room_type": "computer_lab",
         "day": "MON", "period": 1},
        {"section_id": 2, "section": "II SYNTH-B", "subject_code": "PRACTICAL101",
         "subject_type": "P", "room": "NB607", "room_type": "classroom",
         "day": "MON", "period": 2},
    ]
    report = ConflictChecker().detect(entries, check_extended_rules=True)
    assert report.room_type_clashes == 2
    assert all("ROOM_TYPE_CLASH" in detail.message for detail in report.details
               if detail.clash_type == "ROOM_TYPE")


@pytest.mark.no_db
def test_solver_domains_theory_to_classroom_and_practical_to_lab():
    result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections=[{"id": 1, "name": "II SYNTH-A", "year_level": 2, "student_count": 12}],
        section_subjects=[
            {"section_id": 1, "subject_id": "theory", "subject_code": "THEORY101",
             "subject_type": "L", "total_slots_needed": 1, "continuous_slots": 1,
             "faculty_name": "Synthetic Theory Faculty"},
            {"section_id": 1, "subject_id": "practical", "subject_code": "PRACTICAL101",
             "subject_type": "P", "total_slots_needed": 1, "continuous_slots": 1,
             "faculty_name": "Synthetic Lab Faculty"},
        ],
        rooms=[
            {"id": 1, "code": "NB607", "room_type": "classroom", "capacity": 24},
            {"id": 2, "code": "LAB-01", "room_type": "computer_lab", "capacity": 24},
        ],
        time_slots=[
            {"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False},
            {"id": "MON_3", "day": "MON", "period": 3, "is_blocked": False},
        ],
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    by_subject = {entry["subject_id"]: entry for entry in result["entries"]}
    assert by_subject["theory"]["room_type"] == "classroom"
    assert by_subject["practical"]["room_type"] == "computer_lab"
