"""Regressions for safe continuation of incomplete hierarchical CP-SAT stages."""

from types import SimpleNamespace
import time

from backend.solver.csat_solver import CPSATSolver, SolverConfig


def _case_inputs():
    section = {"id": 1, "name": "III SYN-A", "year_level": 3, "student_count": 30}
    subject = {
        "id": 10, "section_id": 1, "subject_id": 20, "subject_code": "SYN101",
        "subject_name": "Synthetic Course", "subject_type": "L", "total_slots_needed": 45,
        "continuous_slots": 1, "faculty_name": "Faculty A",
    }
    slots = [
        {"id": d * 8 + p, "day": day, "period": p, "slot_name": f"P{p}"}
        for d, day in enumerate(("MON", "TUE", "WED", "THU", "FRI", "SAT"))
        for p in range(1, 9)
    ]
    return [section], [subject], [{"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40}], slots


def _entries(count):
    days = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
    return [
        {
            "section_id": 1, "section": "III SYN-A", "subject_id": 20,
            "subject_code": "SYN101", "subject_name": "Synthetic Course",
            "entry_type": "L", "room_id": 101, "room": "R101",
            "time_slot_id": i + 1, "day": days[i // 8], "period": i % 8 + 1,
            "faculty": "Faculty A", "span_periods": 1,
        }
        for i in range(count)
    ]


def _no_clash(_entries):
    return SimpleNamespace(faculty_clashes=0, physical_room_clashes=0, total_hard_violations=0)


def test_partial_39_of_45_continues_with_full_demand_and_completes(monkeypatch):
    from backend.solver.conflict_checker import ConflictChecker

    monkeypatch.setattr(ConflictChecker, "detect", _no_clash)
    calls = []

    def fake_solve(self, **kwargs):
        calls.append(kwargs)
        if len(calls) <= 2:
            return {"status": "PARTIAL", "entries": _entries(39), "is_complete": False, "runtime_seconds": 0.01}
        return {"status": "FEASIBLE", "entries": _entries(45), "is_complete": True, "runtime_seconds": 0.01}

    monkeypatch.setattr(CPSATSolver, "solve", fake_solve)
    sections, subjects, rooms, slots = _case_inputs()
    result = CPSATSolver.solve_hierarchically(
        sections, subjects, rooms, slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert len(calls) == 3  # first attempt, fallback, full-demand continuation
    assert calls[2]["section_subjects"][0]["total_slots_needed"] == 45
    assert calls[2]["warm_start_hints"]
    assert len(result["entries"]) == 45
    assert result["demand_report"]["is_complete"]
    assert result["status"] == "FEASIBLE"


def test_continuation_replaces_only_initial_warm_start_hints(monkeypatch):
    from backend.solver.conflict_checker import ConflictChecker

    monkeypatch.setattr(ConflictChecker, "detect", _no_clash)
    calls = []
    initial_hints = [{"section_id": 1, "subject_id": 20, "room_id": 101, "time_slot_id": 1}]

    def fake_solve(self, **kwargs):
        calls.append(kwargs)
        if len(calls) <= 2:
            return {"status": "PARTIAL", "entries": _entries(39), "is_complete": False, "runtime_seconds": 0.01}
        return {"status": "FEASIBLE", "entries": _entries(45), "is_complete": True, "runtime_seconds": 0.01}

    monkeypatch.setattr(CPSATSolver, "solve", fake_solve)
    sections, subjects, rooms, slots = _case_inputs()
    result = CPSATSolver.solve_hierarchically(
        sections, subjects, rooms, slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[], warm_start_hints=initial_hints,
    )

    assert result["status"] == "FEASIBLE"
    assert calls[0]["warm_start_hints"] == initial_hints
    assert calls[1]["warm_start_hints"] == initial_hints
    assert len(calls[2]["warm_start_hints"]) == 39
    assert calls[2]["warm_start_hints"] != initial_hints


def test_unresolved_partial_remains_partial_and_incomplete(monkeypatch):
    from backend.solver.conflict_checker import ConflictChecker

    monkeypatch.setattr(ConflictChecker, "detect", _no_clash)
    monkeypatch.setattr(
        CPSATSolver, "solve",
        lambda self, **kwargs: {"status": "PARTIAL", "entries": _entries(39), "is_complete": False, "runtime_seconds": 0.01},
    )
    sections, subjects, rooms, slots = _case_inputs()
    result = CPSATSolver.solve_hierarchically(
        sections, subjects, rooms, slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert result["status"] == "PARTIAL"
    assert result["is_complete"] is False
    assert len(result["entries"]) == 39
    assert result["demand_report"]["total_unscheduled_periods"] == 6


def test_complete_demand_still_fails_independent_hard_gate(monkeypatch):
    from backend.solver.conflict_checker import ConflictChecker

    checker_calls = []

    def one_hard_violation(self, _entries, context=None):
        checker_calls.append(context)
        return SimpleNamespace(faculty_clashes=0, physical_room_clashes=0, total_hard_violations=1)

    monkeypatch.setattr(ConflictChecker, "detect", one_hard_violation)
    monkeypatch.setattr(
        CPSATSolver, "solve",
        lambda self, **kwargs: {"status": "FEASIBLE", "entries": _entries(45), "is_complete": True, "runtime_seconds": 0.01},
    )
    sections, subjects, rooms, slots = _case_inputs()
    result = CPSATSolver.solve_hierarchically(
        sections, subjects, rooms, slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert result["demand_report"]["is_complete"]
    assert result["status"] == "PARTIAL"
    assert result["hard_violations"] >= 1
    assert checker_calls
    assert checker_calls[0] is not None
    assert checker_calls[0]["verified_solver_combined_groups"] == []


def test_hierarchical_attempts_do_not_start_after_global_deadline(monkeypatch):
    calls = []

    def slow_unknown(self, **kwargs):
        calls.append(kwargs)
        time.sleep(1.1)
        return {"status": "UNKNOWN", "entries": [], "runtime_seconds": 1.1}

    monkeypatch.setattr(CPSATSolver, "solve", slow_unknown)
    sections, subjects, rooms, slots = _case_inputs()
    result = CPSATSolver.solve_hierarchically(
        sections, subjects, rooms, slots,
        config=SolverConfig(timeout_seconds=1, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert len(calls) == 1
    assert len(result["manifest"][0]["attempts"]) == 1


def test_unknown_stages_do_not_become_global_infeasible(monkeypatch):
    monkeypatch.setattr(
        CPSATSolver, "solve",
        lambda self, **kwargs: {"status": "UNKNOWN", "entries": [], "runtime_seconds": 0.01},
    )
    sections, subjects, rooms, slots = _case_inputs()
    sections.append({"id": 2, "name": "III SYN-B", "year_level": 3, "student_count": 30})
    subjects.append({**subjects[0], "id": 11, "section_id": 2, "subject_id": 21, "subject_code": "SYN102"})

    result = CPSATSolver.solve_hierarchically(
        sections, subjects, rooms, slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert result["status"] == "UNKNOWN"
    assert result["entries"] == []
    assert result["is_complete"] is False


def test_single_global_stage_can_report_proven_infeasible(monkeypatch):
    monkeypatch.setattr(
        CPSATSolver, "solve",
        lambda self, **kwargs: {"status": "INFEASIBLE", "entries": [], "runtime_seconds": 0.01},
    )
    sections, subjects, rooms, slots = _case_inputs()

    result = CPSATSolver.solve_hierarchically(
        sections, subjects, rooms, slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert result["status"] == "INFEASIBLE"
    assert result["entries"] == []
    assert result["is_complete"] is False


def test_hc09_preflight_proof_may_report_infeasible(monkeypatch):
    sections, subjects, rooms, slots = _case_inputs()
    subjects[0] = {**subjects[0], "subject_code": "MINOR101", "total_slots_needed": 5}

    result = CPSATSolver.solve_hierarchically(
        sections, subjects, rooms, slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert result["status"] == "INFEASIBLE"
    assert result["manifest"][0]["preflight_proof_code"] == "HC09_OVER_DEMAND"


def test_hierarchical_hc09_preflight_uses_section_shift_calendar_topology():
    section = {"id": 1, "name": "III SYN-A", "year_level": 3, "student_count": 30}
    subject = {
        "id": 10, "section_id": 1, "subject_id": 20, "subject_code": "MINOR101",
        "subject_name": "Minor course", "subject_type": "L", "total_slots_needed": 2,
        "faculty_name": "Faculty A",
    }
    slots = [
        {"id": "m-wed-p7", "day": "WED", "period": 7, "shift_id": "MORNING"},
        {"id": "e-wed-p7", "day": "WED", "period": 7, "shift_id": "EVENING"},
        {"id": "e-wed-p8", "day": "WED", "period": 8, "shift_id": "EVENING"},
        {"id": "e-thu-p7", "day": "THU", "period": 7, "shift_id": "EVENING"},
        {"id": "e-thu-p8", "day": "THU", "period": 8, "shift_id": "EVENING"},
    ]

    result = CPSATSolver.solve_hierarchically(
        [section], [subject], [{"id": 101, "code": "R101", "capacity": 40}], slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
        section_profiles={1: {"shift_code": "MORNING"}},
    )

    assert result["status"] == "INFEASIBLE"
    assert result["manifest"][0]["preflight_proof_code"] == "HC09_OVER_DEMAND"


def test_hierarchical_later_stage_blocks_shared_resources_across_overlapping_shift_clocks(monkeypatch):
    from backend.solver.conflict_checker import ConflictChecker

    monkeypatch.setattr(ConflictChecker, "detect", _no_clash)
    sections = [
        {"id": 1, "name": "II MORNING-A", "year_level": 2, "student_count": 30, "shift_code": "MORNING"},
        {"id": 2, "name": "III EVENING-A", "year_level": 3, "student_count": 30, "shift_code": "EVENING"},
    ]
    subjects = [
        {"id": 10, "section_id": 1, "subject_id": 110, "subject_code": "M101", "subject_type": "L",
         "total_slots_needed": 1, "faculty_name": "Shared Faculty"},
        {"id": 20, "section_id": 2, "subject_id": 120, "subject_code": "E101", "subject_type": "L",
         "total_slots_needed": 1, "faculty_name": "Shared Faculty"},
    ]
    slots = [
        {"id": "morning-mon-p4", "day": "MON", "period": 4, "shift_id": "MORNING",
         "start_time": "09:00", "end_time": "10:00"},
        {"id": "evening-mon-p1", "day": "MON", "period": 1, "shift_id": "EVENING",
         "start_time": "09:30", "end_time": "10:30"},
    ]
    calls = []

    def fake_solve(self, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return {
                "status": "FEASIBLE",
                "runtime_seconds": 0.01,
                "entries": [{
                    "section_id": 1, "section": "II MORNING-A", "subject_id": 110,
                    "subject_code": "M101", "entry_type": "L", "time_slot_id": "morning-mon-p4",
                    "day": "MON", "period": 4, "room_id": 101, "room": "R101",
                    "faculty": "Shared Faculty", "span_periods": 1,
                }],
            }
        return {"status": "FEASIBLE", "runtime_seconds": 0.01, "entries": []}

    monkeypatch.setattr(CPSATSolver, "solve", fake_solve)
    CPSATSolver.solve_hierarchically(
        sections,
        subjects,
        [{"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40}],
        slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert len(calls) == 2
    assert ("R101", "EVENING-MON-P1") in calls[1]["blocked_room_slots"]
    assert ("SHARED FACULTY", "EVENING-MON-P1") in calls[1]["blocked_faculty_slots"]


def test_missing_subjects_are_invalid_input_not_infeasible(monkeypatch):
    sections, _, rooms, slots = _case_inputs()

    result = CPSATSolver.solve_hierarchically(
        sections, [], rooms, slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert result["status"] == "INVALID_INPUT"
    assert result["manifest"][0]["preflight_proof_code"] == "MISSING_SUBJECTS"


def test_empty_section_input_is_reported_as_empty(monkeypatch):
    result = CPSATSolver.solve_hierarchically(
        [], [], [], [],
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert result["status"] == "EMPTY"


def test_unknown_without_incumbent_gets_only_bounded_deferred_retry(monkeypatch):
    calls = []

    def unknown(self, **kwargs):
        calls.append((self.config, kwargs))
        return {"status": "UNKNOWN", "entries": [], "runtime_seconds": 0.01}

    monkeypatch.setattr(CPSATSolver, "solve", unknown)
    sections, subjects, rooms, slots = _case_inputs()
    result = CPSATSolver.solve_hierarchically(
        sections, subjects, rooms, slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert len(calls) == 2  # initial attempt then deferred retry, no relaxed fallback
    assert result["status"] == "UNKNOWN"
    assert result["manifest"][0]["attempts"][0]["status"] == "UNKNOWN"
    retry_attempt = result["manifest"][0]["attempts"][1]
    assert retry_attempt["kind"] == "DEFERRED_UNKNOWN_RETRY"
    assert retry_attempt["random_seed"] != 1
    assert calls[1][1]["max_classes_per_teacher_per_day"] is None
    assert calls[1][1]["blocked_room_slots"] == set()
    assert calls[1][1]["blocked_faculty_slots"] == set()


def test_proven_infeasible_stage_keeps_relaxed_fallback_attempt(monkeypatch):
    calls = []

    def infeasible_then_unknown(self, **kwargs):
        calls.append(kwargs)
        return {"status": "INFEASIBLE" if len(calls) == 1 else "UNKNOWN", "entries": [], "runtime_seconds": 0.01}

    monkeypatch.setattr(CPSATSolver, "solve", infeasible_then_unknown)
    sections, subjects, rooms, slots = _case_inputs()
    result = CPSATSolver.solve_hierarchically(
        sections, subjects, rooms, slots,
        config=SolverConfig(timeout_seconds=3, use_hierarchical=True, algorithm="CP-SAT"),
        combined_groups=[],
    )

    assert len(calls) == 2
    assert result["manifest"][0]["attempts"][1]["status"] == "UNKNOWN"
    assert result["status"] == "INFEASIBLE"

