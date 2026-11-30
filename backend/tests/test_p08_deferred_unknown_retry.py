"""Focused regressions for bounded, non-displacing UNKNOWN-stage retries."""

from types import SimpleNamespace
from typing import Any

from backend.solver.csat_solver import CPSATSolver, SolverConfig


def _entry(section_id, section_name, subject_id, code, room, faculty):
    return {
        "section_id": section_id,
        "section": section_name,
        "subject_id": subject_id,
        "subject_code": code,
        "subject_name": code,
        "entry_type": "L",
        "room_id": room,
        "room": room,
        "room_code": room,
        "time_slot_id": "MON1",
        "day": "MON",
        "period": 1,
        "faculty": faculty,
        "faculty_name": faculty,
        "span_periods": 1,
    }


def test_unknown_no_entry_stage_retries_with_existing_occupancy_and_deadline_budget(monkeypatch):
    from backend.solver.conflict_checker import ConflictChecker

    monkeypatch.setattr(
        ConflictChecker,
        "detect",
        lambda self, entries, context=None: SimpleNamespace(
            faculty_clashes=0, physical_room_clashes=0, total_hard_violations=0,
        ),
    )

    sections = [
        {"id": 1, "name": "III SYN-A", "year_level": 3, "student_count": 30},
        {"id": 2, "name": "III SYN-B", "year_level": 3, "student_count": 30},
        {"id": 3, "name": "III SYN-C", "year_level": 3, "student_count": 30},
    ]
    subjects = [
        {"id": 11, "section_id": 1, "subject_id": 101, "subject_code": "SYN-A",
         "subject_name": "Synthetic A", "subject_type": "L", "total_slots_needed": 1,
         "continuous_slots": 1, "faculty_name": "Faculty A"},
        {"id": 12, "section_id": 2, "subject_id": 102, "subject_code": "SHARED",
         "subject_name": "Shared Synthetic Course", "subject_type": "L", "total_slots_needed": 1,
         "continuous_slots": 1, "faculty_name": "Faculty B"},
        {"id": 13, "section_id": 3, "subject_id": 103, "subject_code": "SHARED",
         "subject_name": "Shared Synthetic Course", "subject_type": "L", "total_slots_needed": 1,
         "continuous_slots": 1, "faculty_name": "Faculty C"},
    ]
    rooms = [
        {"id": 201, "code": "R201", "room_type": "classroom", "capacity": 40},
        {"id": 202, "code": "R202", "room_type": "classroom", "capacity": 40},
        {"id": 203, "code": "R203", "room_type": "classroom", "capacity": 40},
    ]
    slots = [
        {"id": "MON1", "day": "MON", "period": 1},
        {"id": "TUE1", "day": "TUE", "period": 1},
        {"id": "WED1", "day": "WED", "period": 1},
    ]

    combined_group = {
        "group_id": "SYN-COMB-BC",
        "primary_section": "III SYN-B",
        "secondary_sections": ["III SYN-C"],
        "section_ids": ["III SYN-B", "III SYN-C"],
        "subject_code": "SHARED",
    }
    calls: list[dict[str, Any]] = []

    def fake_solve(self, **kwargs):
        sections_in_stage = kwargs["sections"]
        stage_names = tuple(section["name"] for section in sections_in_stage)
        calls.append({"stage_names": stage_names, "config": self.config, **kwargs})
        if stage_names == ("III SYN-A",):
            return {
                "status": "FEASIBLE", "is_complete": True,
                "entries": [_entry(1, "III SYN-A", 101, "SYN-A", "R201", "Faculty A")],
                "runtime_seconds": 0.01,
            }
        if len([call for call in calls if len(call["stage_names"]) == 2]) == 1:
            return {"status": "UNKNOWN", "is_complete": False, "entries": [], "runtime_seconds": 0.01}
        return {
            "status": "PARTIAL", "is_complete": False,
            "entries": [
                _entry(2, "III SYN-B", 102, "SYN-B", "R202", "Faculty B")
                | {"day": "TUE", "time_slot_id": "TUE1"},
                _entry(3, "III SYN-C", 103, "SYN-C", "R202", "Faculty B")
                | {"day": "TUE", "time_slot_id": "TUE1"},
            ],
            "runtime_seconds": 0.01,
        }

    monkeypatch.setattr(CPSATSolver, "solve", fake_solve)
    result = CPSATSolver.solve_hierarchically(
        sections, subjects, rooms, slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[combined_group],
    )

    assert [call["stage_names"] for call in calls] == [
        ("III SYN-B", "III SYN-C"), ("III SYN-A",), ("III SYN-B", "III SYN-C"),
    ]
    initial_group_call: dict[str, Any] = calls[0]
    retry_group_call: dict[str, Any] = calls[2]
    assert ("R201", "MON_1") in retry_group_call["blocked_room_slots"]
    assert ("FACULTY A", "MON_1") in retry_group_call["blocked_faculty_slots"]
    assert retry_group_call["combined_groups"] == [combined_group]
    assert retry_group_call["locked_slot_assignments"] is None
    assert retry_group_call["max_classes_per_teacher_per_day"] is None
    assert 0 < retry_group_call["config"].timeout_seconds <= 3
    assert retry_group_call["config"].random_seed == 1002
    assert initial_group_call["combined_groups"] == [combined_group]

    assert len(result["entries"]) == 3
    assert result["status"] == "PARTIAL"
    retry_audit = result["manifest"][0]
    assert retry_audit["status"] == "PARTIAL"
    assert retry_audit["attempts"][-1]["kind"] == "DEFERRED_UNKNOWN_RETRY"
    assert retry_audit["attempts"][-1]["status"] == "PARTIAL"
    assert retry_audit["attempts"][-1]["budget_seconds"] <= 3


def test_proven_infeasible_stage_is_not_added_to_deferred_retry_queue(monkeypatch):
    from backend.solver.conflict_checker import ConflictChecker

    monkeypatch.setattr(
        ConflictChecker,
        "detect",
        lambda self, entries, context=None: SimpleNamespace(
            faculty_clashes=0, physical_room_clashes=0, total_hard_violations=0,
        ),
    )
    section = {"id": 3, "name": "III SYN-C", "year_level": 3, "student_count": 30}
    subject = {
        "id": 13, "section_id": 3, "subject_id": 103, "subject_code": "SYN-C",
        "subject_name": "Synthetic C", "subject_type": "L", "total_slots_needed": 1,
        "continuous_slots": 1, "faculty_name": "Faculty C",
    }
    calls: list[dict[str, Any]] = []

    def fake_solve(self, **kwargs):
        calls.append(self.config.random_seed)
        return {"status": "INFEASIBLE", "is_complete": False, "entries": [], "runtime_seconds": 0.01}

    monkeypatch.setattr(CPSATSolver, "solve", fake_solve)
    result = CPSATSolver.solve_hierarchically(
        [section], [subject],
        [{"id": 203, "code": "R203", "room_type": "classroom", "capacity": 40}],
        [{"id": "MON1", "day": "MON", "period": 1}],
        config=SolverConfig(timeout_seconds=1, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert len(calls) == 2  # initial plus existing INFEASIBLE fallback only
    assert not any(
        attempt.get("kind") == "DEFERRED_UNKNOWN_RETRY"
        for stage in result["manifest"]
        for attempt in stage["attempts"]
    )
