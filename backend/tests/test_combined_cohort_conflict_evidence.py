"""Only exact resource-bound evidence may exempt joint-class conflicts."""
import copy
import pytest
from backend.solver.conflict_checker import ConflictChecker
from backend.solver import combined_cohorts


def entries():
    return [
        {"section_id": 1, "section": "A", "subject_id": 11, "subject_code": "22CS201",
         "subject_type": "L", "faculty": "Instructor", "faculty_id": 7, "room": "607",
         "room_capacity": 80, "student_count": 30, "day": "MON", "period": 3},
        {"section_id": 2, "section": "B", "subject_id": 12, "subject_code": "22CS201",
         "subject_type": "L", "faculty": "Instructor", "faculty_id": 7, "room": "607",
         "room_capacity": 80, "student_count": 30, "day": "MON", "period": 3},
    ]


def binding():
    return {"policy_exact_binding": True, "section_ids": [1, 2],
            "subject_ids_by_section": {"1": 11, "2": 12}, "subject_code": "22CS201",
            "component_type": "L", "shared_faculty_id": 7, "capacity_needed": 60, "room_id": "607"}


def test_unverified_legacy_directive_cannot_excuse_real_conflicts(monkeypatch):
    monkeypatch.setattr(combined_cohorts, "is_authorized_combined_cohort", lambda **kwargs: True)
    result = ConflictChecker().detect(entries())
    assert result.physical_room_clashes == 1
    assert result.faculty_clashes == 1


def test_exact_complete_solver_binding_excuses_joint_conflicts():
    result = ConflictChecker().detect(entries(), context={"verified_solver_combined_groups": [binding()]})
    assert result.physical_room_clashes == 0
    assert result.faculty_clashes == 0


@pytest.mark.parametrize("mutation", ["room", "faculty", "capacity", "missing_room_capacity", "membership", "subject"])
def test_incomplete_or_wrong_binding_does_not_authorize(mutation):
    group, rows = binding(), entries()
    if mutation == "room": group["room_id"] = "608"
    elif mutation == "faculty": group["shared_faculty_id"] = 9
    elif mutation == "capacity": rows[0]["room_capacity"] = 50
    elif mutation == "missing_room_capacity": rows[0].pop("room_capacity")
    elif mutation == "membership": group["section_ids"] = [1, 3]
    else: group["subject_code"] = "22CS202"
    result = ConflictChecker().detect(rows, context={"verified_solver_combined_groups": [group]})
    assert result.physical_room_clashes == 1
    assert result.faculty_clashes == 1
