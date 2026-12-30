"""Small synthetic acceptance checks for the Genetic Algorithm worker adapter."""
import pytest

from backend.tasks import solver_tasks
from backend.solver.benders_decomposer import LBBDTimetableSolver
from app.services.constraint_context_service import ConstraintContextService


def test_tiny_ga_candidate_is_normalized_and_demand_checked(monkeypatch):
    progress_events = []
    monkeypatch.setattr(solver_tasks, "_hydrate_constraints", lambda institution_id: None)
    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", lambda: [])
    monkeypatch.setattr(solver_tasks.run_solver_task, "update_state",
                        lambda **kwargs: progress_events.append(kwargs["meta"]))
    monkeypatch.setattr(solver_tasks.redis, "Redis", lambda **kwargs: None)

    result = solver_tasks.run_solver_task.run(
        institution_id=1,
        config_dict={
            "algorithm": "GeneticAlgorithm",
            "population_size": 4,
            "generations": 0,
            "mutation_rate": 0,
        },
        sections=[{
            "id": "II SYNTH-A",
            "name": "II SYNTH-A",
            "year_level": 2,
            "student_count": 20,
        }],
        section_subjects=[{
            "section_id": "II SYNTH-A",
            "subject_id": 901,
            "subject_code": "SYNTH101",
            "subject_type": "L",
            "faculty_name": "Synthetic Faculty",
            "total_slots_needed": 1,
        }],
        rooms=[{"code": "SYNTH-ROOM", "capacity": 30}],
        time_slots=[{"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False}],
    )

    assert result["algorithm"] == "GeneticAlgorithm"
    # This legacy worker only reconciles demand; its output remains an
    # unaccepted candidate until the independent schedule acceptance path runs.
    assert result["status"] == "CANDIDATE"
    assert result["entries_count"] == 1
    assert len(result["entries"]) == 1
    assert result["entries"][0]["subject_code"] == "SYNTH101"
    assert result["entries"][0]["subject_type"] == "L"
    assert result["is_complete"] is True
    assert result["unscheduled_demand"] == 0
    assert result["validation_status"] == "DEMAND_VALIDATED"
    assert result["is_validated"] is False
    assert result["accepted"] is False
    assert result["hard_rule_validation_status"] == "NOT_EVALUATED"
    assert result["persistence_status"] == "NOT_ATTEMPTED"
    assert progress_events[-1]["entries_count"] == 1


def test_ga_adapter_fails_closed_on_malformed_or_partial_candidates():
    malformed = solver_tasks._normalize_genetic_algorithm_result(
        {"optimized_entries": [{"section": "S"}, "not-an-entry"], "hard_violations": 0},
        expected_entries=2,
    )
    assert malformed["status"] == "INVALID_OUTPUT"
    assert malformed["entries"] == []
    assert malformed["hard_violations"] == 1
    assert malformed["is_validated"] is False

    partial = solver_tasks._normalize_genetic_algorithm_result(
        {"optimized_entries": [{"section": "S"}], "is_validated": True, "status": "FEASIBLE"},
        expected_entries=2,
    )
    assert partial["status"] == "PARTIAL"
    assert partial["solver_status"] == "FEASIBLE"
    assert partial["entries_count"] == 1
    assert partial["is_complete"] is False
    assert "1 entries for 2 requested slots" in partial["candidate_output_error"]


def test_ga_local_checker_flag_cannot_be_promoted_to_schedule_acceptance(monkeypatch):
    monkeypatch.setattr(solver_tasks, "_hydrate_constraints", lambda institution_id: None)
    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", lambda: [])
    monkeypatch.setattr(solver_tasks.run_solver_task, "update_state", lambda **kwargs: None)
    monkeypatch.setattr(solver_tasks.redis, "Redis", lambda **kwargs: None)

    class LocallyValidatedCandidate:
        def __init__(self, **kwargs):
            pass

        def optimize(self, initial_entries):
            candidate = [dict(entry) for entry in initial_entries]
            candidate[0]["day"] = "WED"
            candidate[0]["period"] = 5
            return {
                "algorithm": "GeneticAlgorithm",
                "status": "FEASIBLE",
                "is_validated": True,
                "hard_violations": 0,
                "optimized_entries": candidate,
            }

    monkeypatch.setattr(solver_tasks, "GeneticAlgorithmOptimizer", LocallyValidatedCandidate)
    result = solver_tasks.run_solver_task.run(
        institution_id=1,
        config_dict={"algorithm": "GeneticAlgorithm"},
        sections=[{"id": "II SYNTH-A", "name": "II SYNTH-A", "year_level": 2, "student_count": 20}],
        section_subjects=[{
            "section_id": "II SYNTH-A", "subject_id": 901, "subject_code": "SYNTH101",
            "subject_type": "L", "faculty_name": "Synthetic Faculty", "total_slots_needed": 1,
        }],
        rooms=[{"code": "SYNTH-ROOM", "capacity": 30}],
        time_slots=[{"id": "WED_5", "day": "WED", "period": 5, "is_blocked": False}],
    )

    assert result["solver_status"] == "FEASIBLE"
    assert result["is_complete"] is True
    assert result["validation_status"] == "DEMAND_VALIDATED"
    assert result["is_validated"] is False
    assert result["accepted"] is False
    assert result["hard_rule_validation_status"] == "NOT_EVALUATED"
    assert result["persistence_status"] == "NOT_ATTEMPTED"


@pytest.mark.parametrize("year2_library_periods", [None, 2])
def test_ga_candidate_demand_gate_uses_exact_input_without_policy_injection_or_normalization(
    monkeypatch, year2_library_periods,
):
    """GA emits supplied periods only; its acceptance denominator must do the same."""
    monkeypatch.setattr(solver_tasks, "_hydrate_constraints", lambda institution_id: None)
    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", lambda: [])
    monkeypatch.setattr(solver_tasks.run_solver_task, "update_state", lambda **kwargs: None)
    monkeypatch.setattr(solver_tasks.redis, "Redis", lambda **kwargs: None)

    class ExactInputCandidate:
        def __init__(self, **kwargs):
            pass

        def optimize(self, initial_entries):
            candidate = [dict(entry) for entry in initial_entries]
            days = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
            for index, entry in enumerate(candidate):
                entry["day"] = days[index // 8]
                entry["period"] = index % 8 + 1
            return {"algorithm": "GeneticAlgorithm", "status": "FEASIBLE",
                    "is_validated": True, "hard_violations": 0,
                    "optimized_entries": candidate}

    monkeypatch.setattr(solver_tasks, "GeneticAlgorithmOptimizer", ExactInputCandidate)
    sections = [
        {"id": "II SYNTH-Y2", "name": "II SYNTH-Y2", "year_level": 2, "student_count": 20},
        *[
            {"id": f"I SYNTH-{index:02d}", "name": f"I SYNTH-{index:02d}",
             "year_level": 1, "student_count": 20}
            for index in range(1, 30)
        ],
    ]
    section_subjects = [{
        "section_id": section["id"], "subject_id": f"SUB-{index}",
        "subject_code": f"SYNTH{index:03d}", "subject_type": "L",
        "faculty_name": f"FAC-{index}", "total_slots_needed": 1,
    } for index, section in enumerate(sections)]
    if year2_library_periods is not None:
        section_subjects.append({
            "section_id": sections[0]["id"], "subject_id": "LIB-Y2",
            "subject_code": "LIB", "subject_type": "LIBRARY",
            "total_slots_needed": year2_library_periods,
        })
    time_slots = [
        {"id": f"{day}_{period}", "day": day, "period": period, "is_blocked": False}
        for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
        for period in range(1, 9)
    ]

    result = solver_tasks.run_solver_task.run(
        institution_id=1,
        config_dict={"algorithm": "GeneticAlgorithm", "generations": 0},
        sections=sections,
        section_subjects=section_subjects,
        rooms=[{"code": "SYNTH-ROOM", "capacity": 30}],
        time_slots=time_slots,
    )

    supplied_periods = sum(row["total_slots_needed"] for row in section_subjects)
    assert result["solver_status"] == "FEASIBLE"
    assert result["is_complete"] is True
    assert result["validation_status"] == "DEMAND_VALIDATED"
    assert result["demand_report"]["total_normalized_demand"] == supplied_periods
    assert result["demand_report"]["total_valid_covered_periods"] == supplied_periods
    assert result["demand_report"]["total_unscheduled_periods"] == 0
    assert result["demand_report"]["total_excess_periods"] == 0
    assert result["accepted"] is False  # Demand-only is not full schedule validation.


def test_lbbd_does_not_drop_positive_demand_when_no_legal_slots_exist():
    """The alternative must not label an empty schedule OPTIMAL when demand exists."""
    result = LBBDTimetableSolver(timeout_seconds=2).solve(
        sections=[{"id": "SYNTH-SEC", "student_count": 20}],
        section_subjects=[{
            "section_id": "SYNTH-SEC", "subject_id": "SYNTH-SUB",
            "subject_type": "L", "total_slots_needed": 1,
        }],
        rooms=[{"id": "R1", "code": "R1", "room_type": "classroom", "capacity": 30}],
        time_slots=[{"id": "BLOCKED", "day": "MON", "period": 1, "is_blocked": True}],
    )

    assert result["status"] == "INFEASIBLE"
    assert result["schedule"] == []


def test_lbbd_does_not_call_incomplete_room_match_feasible_at_iteration_limit():
    result = LBBDTimetableSolver(timeout_seconds=2, max_benders_iterations=1).solve(
        sections=[
            {"id": "SYNTH-A", "student_count": 20},
            {"id": "SYNTH-B", "student_count": 20},
        ],
        section_subjects=[
            {"section_id": "SYNTH-A", "subject_id": "A101", "subject_type": "L", "faculty_name": "FA", "total_slots_needed": 1},
            {"section_id": "SYNTH-B", "subject_id": "B101", "subject_type": "L", "faculty_name": "FB", "total_slots_needed": 1},
        ],
        rooms=[{"id": "ONLY-ROOM", "code": "ONLY-ROOM", "room_type": "classroom", "capacity": 30}],
        time_slots=[{"id": "MON_3", "day": "MON", "period": 3, "is_blocked": False}],
    )

    assert result["status"] == "PARTIAL"
    assert result["class_coverage_status"] == "FAIL"
    assert result["class_coverage_accepted"] is False
    assert result["demand_report"]["total_unscheduled_periods"] == 1
    assert len(result["schedule"]) == 1
    assert result["total_entries"] == 1
    assert len(result["unassigned_sessions"]) == 1
    assert result["unassigned_sessions"][0]["slot_id"] == "MON_3"


def test_lbbd_preserves_feasible_master_status_after_successful_room_matching(monkeypatch):
    solver = LBBDTimetableSolver(timeout_seconds=2)
    master_schedule = [{
        "section_id": "SYNTH-A", "subject_id": "A101", "subject_type": "L",
        "subject_code": "A101", "slot_id": "MON_3", "student_count": 20, "section": "SYNTH-A",
    }]
    monkeypatch.setattr(
        solver,
        "_solve_master_problem",
        lambda *args, **kwargs: {"status": "FEASIBLE", "schedule": master_schedule},
    )

    result = solver.solve(
        sections=[{"id": "SYNTH-A", "student_count": 20}],
        section_subjects=[{
            "section_id": "SYNTH-A", "subject_id": "A101", "subject_code": "A101",
            "subject_type": "L", "total_slots_needed": 1,
        }],
        rooms=[{"code": "SYNTH-ROOM", "room_type": "classroom", "capacity": 30}],
        time_slots=[{"id": "MON_3", "day": "MON", "period": 3, "is_blocked": False}],
    )

    assert result["status"] == "FEASIBLE"
    assert result["class_coverage_status"] == "PASS"
    assert result["class_coverage_accepted"] is True
    assert result["demand_report"]["total_valid_covered_periods"] == 1
    assert result["total_entries"] == 1
    assert result["schedule"][0]["room_code"] == "SYNTH-ROOM"


def test_lbbd_does_not_return_feasible_when_master_output_misses_required_periods(monkeypatch):
    solver = LBBDTimetableSolver(timeout_seconds=2)
    master_schedule = [{
        "section_id": "SYNTH-A", "subject_id": "A101", "subject_code": "A101",
        "subject_type": "L", "slot_id": "MON_3", "student_count": 20,
        "section": "SYNTH-A", "day": "MON", "period": 3,
    }]
    monkeypatch.setattr(
        solver,
        "_solve_master_problem",
        lambda *args, **kwargs: {"status": "OPTIMAL", "schedule": master_schedule},
    )

    result = solver.solve(
        sections=[{"id": "SYNTH-A", "name": "SYNTH-A", "student_count": 20}],
        section_subjects=[{
            "section_id": "SYNTH-A", "subject_id": "A101", "subject_code": "A101",
            "subject_type": "L", "total_slots_needed": 2,
        }],
        rooms=[{"code": "SYNTH-ROOM", "room_type": "classroom", "capacity": 30}],
        time_slots=[{"id": "MON_3", "day": "MON", "period": 3, "is_blocked": False}],
    )

    assert result["status"] == "PARTIAL"
    assert result["solver_status"] == "OPTIMAL"
    assert result["class_coverage_status"] == "FAIL"
    assert result["class_coverage_accepted"] is False
    assert result["demand_report"]["total_unscheduled_periods"] == 1


def test_lbbd_nogood_cut_does_not_cap_unrelated_sessions_at_same_slot():
    solver = LBBDTimetableSolver(timeout_seconds=2)
    result = solver._solve_master_problem(
        sections=[
            {"id": "SYNTH-A", "student_count": 20},
            {"id": "SYNTH-B", "student_count": 20},
        ],
        section_subjects=[
            {"section_id": "SYNTH-A", "subject_id": "THEORY-A", "subject_type": "L", "faculty_name": "FA", "total_slots_needed": 1},
            {"section_id": "SYNTH-B", "subject_id": "THEORY-B", "subject_type": "L", "faculty_name": "FB", "total_slots_needed": 1},
        ],
        usable_slots=[{"id": "MON_3", "day": "MON", "period": 3}],
        benders_cuts=[{
            "slot_id": "MON_3",
            "sessions": [("SYNTH-X", "LAB-X"), ("SYNTH-Y", "LAB-Y")],
        }],
    )

    assert result["status"] in ("OPTIMAL", "FEASIBLE")
    assert len(result["schedule"]) == 2
