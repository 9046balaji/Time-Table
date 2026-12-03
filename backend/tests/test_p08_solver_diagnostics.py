import hashlib
import json
import os
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from backend.solver.diagnostics import (
    P08DomainDiagnostics,
    aggregate_stage_solver_diagnostics,
    build_status_demotion_reasons,
    canonical_snapshot_sha256,
    demand_component_diagnostics,
    solver_status_diagnostics,
)
from backend.solver.csat_solver import (
    CPSATSolver,
    LiveSolutionCallback,
    SolverConfig,
    _write_hierarchical_solver_input_snapshot,
)
from ortools.sat.python import cp_model


class _FakeCpModel:
    OPTIMAL = 4
    FEASIBLE = 2
    INFEASIBLE = 3
    MODEL_INVALID = 1
    UNKNOWN = 0


class _FakeSolver:
    def status_name(self, status):
        return {
            0: "UNKNOWN",
            1: "MODEL_INVALID",
            2: "FEASIBLE",
            3: "INFEASIBLE",
            4: "OPTIMAL",
        }[status]

    def wall_time(self):
        return 0.5

    def user_time(self):
        return 0.25

    def objective_value(self):
        return 11

    def best_objective_bound(self):
        return 9


def test_live_solution_callback_reports_actual_incumbent_bound_and_gap():
    model = cp_model.CpModel()
    decision = model.new_int_var(0, 10, "decision")
    model.add(decision >= 3)
    model.minimize(decision)
    updates = []
    callback = LiveSolutionCallback(progress_callback=updates.append)

    status = cp_model.CpSolver().solve(model, callback)

    assert status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    assert updates
    update = updates[-1]
    assert update["objective_value"] == 3.0
    assert update["best_objective_bound"] == 3.0
    assert update["relative_gap"] == 0.0
    assert "hard_violations" not in update
    assert "soft_violations" not in update


def test_status_demotion_reasons_distinguish_internal_ledger_and_inherited_hc10():
    demand_incomplete = {
        "is_complete": False,
        "total_unscheduled_periods": 2,
        "total_excess_periods": 1,
        "total_unmapped_periods": 0,
        "total_duplicate_periods": 1,
        "unexplained_demand_reductions": 3,
    }
    ledger_reason = build_status_demotion_reasons(
        engine_status="OPTIMAL",
        demand_report=demand_incomplete,
        inherited_faculty_consecutive_conflicts=[],
    )
    assert ledger_reason is not None
    assert ledger_reason["returned_status"] == "PARTIAL"
    assert ledger_reason["reasons"] == ["DEMAND_LEDGER_INCOMPLETE"]
    assert ledger_reason["demand_ledger"]["total_unscheduled_periods"] == 2
    assert ledger_reason["demand_ledger"]["unexplained_demand_reductions"] == 3

    hc10_reason = build_status_demotion_reasons(
        engine_status="FEASIBLE",
        demand_report={"is_complete": True},
        inherited_faculty_consecutive_conflicts=[{
            "rule_id": "F11_CONSECUTIVE_MORNING_PERIODS",
            "faculty": "not copied to the report",
            "day": "MON",
            "window_periods": [1, 2, 3, 4],
            "prior_committed_count": 4,
            "max_allowed": 3,
        }],
    )
    assert hc10_reason is not None
    assert hc10_reason["reasons"] == ["INHERITED_HC10_CONSECUTIVE_CONFLICTS"]
    assert hc10_reason["inherited_hc10_conflicts"]["count"] == 1
    assert "faculty" not in json.dumps(hc10_reason)

    combined_reason = build_status_demotion_reasons(
        engine_status="OPTIMAL",
        demand_report=None,
        inherited_faculty_consecutive_conflicts=[{"day": "TUE", "window_periods": [2, 3, 4, 5]}],
    )
    assert combined_reason is not None
    assert combined_reason["reasons"] == [
        "DEMAND_LEDGER_UNAVAILABLE", "INHERITED_HC10_CONSECUTIVE_CONFLICTS",
    ]
    assert build_status_demotion_reasons(
        engine_status="INFEASIBLE", demand_report=None,
        inherited_faculty_consecutive_conflicts=[],
    ) is None


@pytest.mark.no_db
def test_hierarchical_input_snapshot_is_canonical_hashed_and_exclusive(monkeypatch):
    destination = Path.cwd() / "logs" / f"p08-input-snapshot-unit-{uuid.uuid4().hex}.json"
    source_revision = "git:unit-test;source_sha256:synthetic"
    payload = {
        "solver_inputs": {
            "sections": [{"id": 9, "name": "II SYN-A"}],
            "section_subjects": [{"section_id": 9, "subject_code": "SYN101", "slots_needed": 2}],
            "rooms": [{"id": 4, "code": "R4", "capacity": 36}],
            "time_slots": [{"day": "MON", "period": 3}],
            "combined_groups": [{"group_id": "G1", "section_ids": [9, 10]}],
        },
        "resource_locks_and_occupancy": {
            "blocked_room_slots_input": {("R1", "MON_3")},
            "blocked_faculty_slots_input": {("FAC-1", "MON_3")},
            "initial_occupied_room_slots": {("R1", "MON_3"), ("r1", "MON_3")},
            "initial_occupied_faculty_slots": {("FAC-1", "MON_3")},
        },
        "execution": {
            "solver_config": {"timeout_seconds": 120, "random_seed": 5, "num_search_workers": 4},
            "stage_order": [{"stage": 1, "section_ids": [9, 10]}],
            "source_revision": source_revision,
        },
    }
    monkeypatch.setenv("TIMETABLE_SOLVER_INPUT_SNAPSHOT_PATH", str(destination))
    monkeypatch.setenv(
        "TIMETABLE_SOLVER_INPUT_SNAPSHOT_CLASSIFICATION",
        "SYNTHETIC_TEST_ONLY_NOT_ACADEMIC_APPROVAL",
    )
    monkeypatch.setenv("TIMETABLE_SOLVER_INPUT_SNAPSHOT_SCENARIO_ID", "synthetic-acse-unit-test-v1")
    monkeypatch.setenv("TIMETABLE_SOLVER_SOURCE_REVISION", source_revision)

    metadata = _write_hierarchical_solver_input_snapshot(payload)

    assert metadata is not None and metadata["status"] == "written"
    snapshot_bytes = destination.read_bytes()
    envelope = json.loads(snapshot_bytes)
    canonical_payload = json.dumps(
        envelope["payload"], sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")
    assert hashlib.sha256(canonical_payload).hexdigest().upper() == envelope["snapshot_sha256"]
    assert hashlib.sha256(snapshot_bytes).hexdigest().upper() == metadata["file_sha256"]
    assert envelope["schema_version"] == 1
    assert envelope["capture_point"] == "hierarchical_solver_after_stage_partition_before_stage_1"
    assert envelope["data_classification"] == "SYNTHETIC_TEST_ONLY_NOT_ACADEMIC_APPROVAL"
    assert envelope["scenario_id"] == "synthetic-acse-unit-test-v1"
    assert envelope["source_revision"] == source_revision
    assert envelope["payload"]["execution"]["stage_order"] == [{"stage": 1, "section_ids": [9, 10]}]
    assert envelope["payload"]["resource_locks_and_occupancy"]["initial_occupied_room_slots"] == [
        ["R1", "MON_3"], ["r1", "MON_3"],
    ]

    second_write = _write_hierarchical_solver_input_snapshot(payload)
    assert second_write is not None and second_write["status"] == "failed"
    assert destination.read_bytes() == snapshot_bytes

    reordered_destination = destination.with_name(f"{destination.stem}-reordered.json")
    monkeypatch.setenv("TIMETABLE_SOLVER_INPUT_SNAPSHOT_PATH", str(reordered_destination))
    reordered_payload = {
        key: dict(reversed(list(value.items()))) if isinstance(value, dict) else value
        for key, value in reversed(list(payload.items()))
    }
    reordered_metadata = _write_hierarchical_solver_input_snapshot(reordered_payload)
    assert reordered_metadata is not None and reordered_metadata["status"] == "written"
    assert reordered_metadata["snapshot_sha256"] == metadata["snapshot_sha256"]

    rejected_destination = destination.with_name(f"{destination.stem}-unclassified.json")
    monkeypatch.setenv("TIMETABLE_SOLVER_INPUT_SNAPSHOT_PATH", str(rejected_destination))
    monkeypatch.delenv("TIMETABLE_SOLVER_INPUT_SNAPSHOT_CLASSIFICATION")
    rejected = _write_hierarchical_solver_input_snapshot(payload)
    assert rejected == {
        "status": "rejected",
        "path": str(rejected_destination),
        "reason": "explicit synthetic test classification and scenario ID are required",
    }
    assert not rejected_destination.exists()


def test_domain_diagnostics_are_exact_bounded_and_stable():
    collector = P08DomainDiagnostics()
    key = collector.begin_component("section-1", "subject-1", "L", 3, 4)
    collector.exclude_rooms(key, "room_policy", 4, ["r1"])
    collector.exclude_slot(key, "leadership_morning", {"id": 1, "day": "MON", "period": 1}, 2)
    collector.exclude_room_slot(key, "room_blocked", {"id": 2, "day": "TUE", "period": 2}, "r2")
    collector.accept(key)

    result = collector.as_dict()
    component = result["components"][key]
    assert component["initial_candidate_assignments"] == 12
    assert component["accounted_candidate_assignments"] == 8
    assert component["accepted_candidate_assignments"] == 1
    assert component["room_pool_exclusions"] == {"room_policy": 4}
    assert component["slot_exclusions"] == {"leadership_morning": 2}
    assert component["room_slot_exclusions"] == {"room_blocked": 1}
    assert "do not include CP-SAT propagation" in component["domain_accounting_note"]
    assert result == collector.as_dict()


def test_room_slot_and_global_slot_witnesses_are_capped_with_exact_totals():
    import json

    collector = P08DomainDiagnostics()
    key = collector.begin_component("section-1", "subject-1", "L", 1000, 48)
    for index in range(5000):
        slot = {"id": index, "day": "MON", "period": (index % 8) + 1}
        collector.exclude_room_slot(key, "room_pending", slot, f"room-{index}")
    for index in range(100):
        collector.exclude_global_slot("calendar", {"id": index, "day": "MON", "period": 1})

    diagnostics = collector.as_dict()
    component = diagnostics["components"][key]
    assert component["room_slot_exclusions"] == {"room_pending": 5000}
    assert len(component["room_slot_exclusion_candidates"]["room_pending"]) == collector.MAX_EXCLUSION_SAMPLES
    assert component["room_slot_exclusion_candidate_counts"]["room_pending"] == {
        "total": 5000, "sampled": collector.MAX_EXCLUSION_SAMPLES, "truncated": True,
    }
    assert diagnostics["global_slot_exclusions"] == {"calendar": 100}
    assert len(diagnostics["global_slot_exclusion_candidates"]["calendar"]) == collector.MAX_EXCLUSION_SAMPLES
    assert diagnostics["global_slot_exclusion_candidate_counts"]["calendar"] == {
        "total": 100, "sampled": collector.MAX_EXCLUSION_SAMPLES, "truncated": True,
    }
    assert len(json.dumps(diagnostics)) < 20000


def test_room_code_match_cache_preserves_alias_semantics_and_is_bounded():
    match = CPSATSolver.is_room_code_match
    match.cache_clear()
    assert match("NB-601", "601") is True
    first_info = match.cache_info()
    assert match("NB-601", "601") is True
    second_info = match.cache_info()
    assert second_info.hits == first_info.hits + 1
    assert match("NB-601", "NB-602") is False
    assert second_info.maxsize == 32768


def test_room_code_match_cache_evicts_old_pairs_at_its_bound():
    match = CPSATSolver.is_room_code_match
    match.cache_clear()
    for index in range(32769):
        match(f"ROOM-{index}", "ROOM-OTHER")
    cache_info = match.cache_info()
    assert cache_info.maxsize == 32768
    assert cache_info.currsize == 32768


def test_domain_diagnostics_aggregate_duplicate_component_records_without_losing_counts():
    collector = P08DomainDiagnostics()
    key = collector.begin_component(1, 11, "L", room_count=2, usable_slot_count=2)
    collector.exclude_slot(key, "calendar", {"id": 1, "day": "MON", "period": 1}, 2)
    collector.accept(key, 2)

    same_key = collector.begin_component(1, 11, "L", room_count=1, usable_slot_count=1, task_multiplicity=2)
    assert same_key == key
    collector.exclude_rooms(key, "room_filter", 1, [101])
    collector.accept(key, 1)

    component = collector.as_dict()["components"][key]
    assert component["component_instances"] == 2
    assert component["task_multiplicity"] == 3
    assert component["initial_candidate_assignments"] == 6
    assert component["accounted_candidate_assignments"] == 6
    assert component["unclassified_candidate_assignments"] == 0


def test_solver_telemetry_preserves_infeasible_unknown_and_model_invalid():
    solver = _FakeSolver()
    for status, expected in ((3, "INFEASIBLE"), (0, "UNKNOWN"), (1, "MODEL_INVALID")):
        result = solver_status_diagnostics(solver, status, _FakeCpModel, 0.75)
        assert result["status_name"] == expected
        assert result["is_feasible"] is False
        assert result["objective_value"] is None
        assert result["best_objective_bound"] == (9.0 if status == _FakeCpModel.UNKNOWN else None)
    feasible = solver_status_diagnostics(solver, 2, _FakeCpModel, 0.75)
    assert feasible["status_name"] == "FEASIBLE"
    assert feasible["objective_value"] == 11.0
    assert feasible["best_objective_bound"] == 9.0
    assert feasible["wall_time_seconds"] == 0.5
    assert feasible["user_time_seconds"] == 0.25


def test_component_demand_report_preserves_expected_generated_and_unscheduled():
    item = SimpleNamespace(
        section_id=1, section_name="II CS-A", year_level=2, subject_id=7,
        subject_code="CS101", subject_name="Algorithms", activity_type="L",
        raw_required_periods=4, normalized_solver_demand=4, assigned_periods=3,
        unscheduled_periods=1, valid_covered_periods=3, excess_periods=0,
        duplicate_periods=0, assigned_slots=[{"day": "MON", "period": 1}],
    )
    report = SimpleNamespace(section_summaries={"1": SimpleNamespace(items=[item])})
    key = P08DomainDiagnostics.component_key(1, 7, "L")
    rows = demand_component_diagnostics(report, {key: {"accepted_candidate_assignments": 10}})
    assert rows == [{
        "section_id": "1", "section_name": "II CS-A", "year_level": 2,
        "subject_id": "7", "subject_code": "CS101", "subject_name": "Algorithms",
        "activity_type": "L", "expected_raw_periods": 4,
        "expected_normalized_periods": 4, "generated_candidate_assignment_periods": 3,
        "unscheduled_periods": 1, "valid_covered_periods": 3, "excess_periods": 0,
        "duplicate_periods": 0, "assigned_slots": [{"day": "MON", "period": 1}],
        "domain": {"accepted_candidate_assignments": 10}, "domain_status": "captured",
    }]


def test_synthetic_solver_result_carries_p08_diagnostics(monkeypatch):
    from app.services.constraint_context_service import ConstraintContextService

    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))
    solver = CPSATSolver(SolverConfig(timeout_seconds=2, use_hierarchical=False, algorithm="CP-SAT"))
    result = solver.solve(
        sections=[{
            "id": 1, "institution_id": 1, "name": "I CS-A", "year_level": 1,
            "student_count": 20,
        }],
        section_subjects=[{
            "id": 1, "institution_id": 1, "section_id": 1, "subject_id": 11,
            "subject_code": "CS101", "subject_name": "Algorithms", "subject_type": "L",
            "total_slots_needed": 1, "continuous_slots": 1, "faculty_name": "Faculty A",
        }],
        rooms=[{"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40}],
        time_slots=[
            {"id": 1, "day": "MON", "period": 3, "slot_name": "P3"},
            {"id": 2, "day": "TUE", "period": 3, "slot_name": "P3"},
        ],
    )

    diagnostics = result["solver_diagnostics"]
    assert diagnostics["schema_version"] == 1
    assert diagnostics["cp_sat"]["status_name"] in {"OPTIMAL", "FEASIBLE"}
    assert diagnostics["reproducibility"]["input_snapshot_sha256"]
    assert diagnostics["reproducibility"]["random_seed"] == cp_model.CpSolver().parameters.random_seed
    assert diagnostics["domain"]["components"]
    assert diagnostics["component_demand"]
    cp_sat = diagnostics["cp_sat"]
    assert cp_sat["model_build_seconds"] >= 0
    assert cp_sat["model_variable_count"] >= 1
    assert cp_sat["model_constraint_count"] >= 1


def test_external_source_context_is_bound_into_solver_certificate(monkeypatch):
    from app.services.constraint_context_service import ConstraintContextService

    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))
    solver_inputs = {
        "sections": [{
            "id": 1, "institution_id": 1, "name": "I CS-A", "year_level": 1,
            "student_count": 20,
        }],
        "section_subjects": [{
            "id": 1, "institution_id": 1, "section_id": 1, "subject_id": 11,
            "subject_code": "CS101", "subject_name": "Algorithms", "subject_type": "L",
            "total_slots_needed": 1, "continuous_slots": 1, "faculty_name": "Faculty A",
        }],
        "rooms": [{"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40}],
        "time_slots": [{"id": 1, "day": "MON", "period": 3, "slot_name": "P3"}],
    }
    hashes = []
    for baseline_digest in ("a" * 64, "b" * 64):
        solver = CPSATSolver(SolverConfig(
            timeout_seconds=2,
            use_hierarchical=False,
            algorithm="CP-SAT",
            external_input_context_sha256=baseline_digest,
        ))
        result = solver.solve(**solver_inputs)
        hashes.append(result["solver_diagnostics"]["reproducibility"]["input_snapshot_sha256"])

    assert hashes[0]
    assert hashes[1]
    assert hashes[0] != hashes[1]


def test_hierarchical_aggregation_preserves_attempts_and_selected_domain_without_global_claims():
    diag = {
        "schema_version": 1,
        "application_status": "FEASIBLE",
        "status_demotion_reasons": {
            "schema_version": 1, "engine_status": "OPTIMAL", "returned_status": "PARTIAL",
            "reasons": ["DEMAND_LEDGER_INCOMPLETE"],
            "demand_ledger": {"is_complete": False, "total_unscheduled_periods": 1},
            "inherited_hc10_conflicts": {"count": 0, "examples": [], "examples_omitted_count": 0},
        },
        "cp_sat": {"status_code": 2, "status_name": "FEASIBLE", "python_runtime_seconds": 0.2},
        "reproducibility": {"input_snapshot_sha256": "stage-hash"},
        "domain": {
            "schema_version": 1,
            "scope": "candidate variable construction only",
            "components": {"1|10|L": {"accepted_candidate_assignments": 2}},
            "global_slot_exclusions": {"calendar": 3},
            "global_slot_exclusion_candidates": {"calendar": [{"time_slot_id": "1"}]},
        },
    }
    result = aggregate_stage_solver_diagnostics(
        application_status="PARTIAL",
        execution_mode="hierarchical_cp_sat",
        run_elapsed_seconds=1.5,
        configured_timeout_seconds=30,
        stage_records=[
            {
                "stage": 1, "sections": ["II TEST-A"], "status": "FEASIBLE", "entries": 1,
                "status_demotion_reasons": diag["status_demotion_reasons"],
                "selected_attempt": 1,
                "attempts": [
                    {"attempt": 1, "budget_seconds": 10, "status": "UNKNOWN", "runtime_seconds": 1.0,
                     "diagnostics": {"cp_sat": {"status_name": "UNKNOWN", "python_runtime_seconds": 0.4},
                                     "reproducibility": {"input_snapshot_sha256": "failed-hash"}}},
                    {"attempt": 2, "budget_seconds": 20, "status": "FEASIBLE", "runtime_seconds": 0.2,
                     "diagnostics": diag},
                ],
            },
            {
                "stage": 2, "sections": ["III TEST-B"], "status": "PREFLIGHT_FAIL", "entries": 0,
                "selected_attempt": None, "attempts": [], "preflight_reason": "no subject rows",
            },
        ],
    )

    assert result["execution_mode"] == "hierarchical_cp_sat"
    assert result["application_status"] == "PARTIAL"
    assert result["attempts"]["count"] == 2
    assert result["attempts"]["status_counts"] == {"FEASIBLE": 1, "UNKNOWN": 1}
    assert result["attempts"]["allocated_timeout_seconds_sum"] == 30
    assert result["attempts"]["solver_python_runtime_seconds_sum"] == 0.6
    assert result["stages"][0]["selected_attempt"] == 2
    assert result["stages"][0]["status_demotion_reasons"]["reasons"] == ["DEMAND_LEDGER_INCOMPLETE"]
    assert result["stages"][0]["attempts"][1]["status_demotion_reasons"]["reasons"] == [
        "DEMAND_LEDGER_INCOMPLETE",
    ]
    assert result["stages"][1]["preflight_reason"] == "no subject rows"
    assert result["domain"]["components"] == {"1|10|L": {"accepted_candidate_assignments": 2}}
    assert result["domain"]["global_slot_exclusions"] == {"calendar": 3}
    assert result["reproducibility"]["child_stage_hashes"][0]["input_snapshot_sha256"] == "failed-hash"
    assert "no synthetic run-level CP-SAT status/objective" in result["cp_sat"]["scope"]
    assert "does not prove global infeasibility" in result["scope_note"]


def test_hierarchical_solver_exposes_stage_p08_envelope(monkeypatch):
    from app.services.constraint_context_service import ConstraintContextService

    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))
    result = CPSATSolver.solve_hierarchically(
        sections=[{
            "id": 1, "institution_id": 1, "name": "I CS-A", "year_level": 1,
            "student_count": 20,
        }],
        section_subjects=[{
            "id": 1, "institution_id": 1, "section_id": 1, "subject_id": 11,
            "subject_code": "CS101", "subject_name": "Algorithms", "subject_type": "L",
            "total_slots_needed": 1, "continuous_slots": 1, "faculty_name": "Faculty A",
        }],
        rooms=[{"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40}],
        time_slots=[{"id": 1, "day": "MON", "period": 3, "slot_name": "P3"}],
        config=SolverConfig(timeout_seconds=10, use_hierarchical=True, algorithm="CP-SAT"),
    )

    diagnostics = result["solver_diagnostics"]
    assert diagnostics["execution_mode"] == "hierarchical_cp_sat"
    assert diagnostics["application_status"] == result["status"]
    assert diagnostics["stages"]
    assert diagnostics["attempts"]["count"] >= 1
    assert diagnostics["reproducibility"]["input_snapshot_sha256"]
    assert diagnostics["domain"]["status"] in {"captured", "partial"}
    assert "institutional acceptance" in diagnostics["scope_note"]


def test_hc09_global_minors_window_survives_child_stage_without_minors(monkeypatch):
    """A child section without a MINORS row still reserves the global HC-09 window."""
    from app.services.constraint_context_service import ConstraintContextService

    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))
    days = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
    time_slots = [
        {"id": day_idx * 8 + period, "day": day, "period": period, "slot_name": f"P{period}",
         "is_blocked": not (day == "WED" and period == 7)}
        for day_idx, day in enumerate(days)
        for period in range(1, 9)
    ]
    sections = [
        {"id": 1, "institution_id": 1, "name": "II WITH-MINORS", "year_level": 2, "student_count": 20},
        {"id": 2, "institution_id": 1, "name": "II WITHOUT-MINORS", "year_level": 2, "student_count": 20},
    ]
    subjects = [
        {"id": 1, "institution_id": 1, "section_id": 1, "subject_id": 101,
         "subject_code": "22MH301", "subject_name": "Minors", "subject_type": "MINORS",
         "total_slots_needed": 1, "continuous_slots": 1, "faculty_name": "Faculty Minors"},
        {"id": 2, "institution_id": 1, "section_id": 2, "subject_id": 102,
         "subject_code": "CS201", "subject_name": "Algorithms", "subject_type": "L",
         "total_slots_needed": 1, "continuous_slots": 1, "faculty_name": "Faculty Regular"},
    ]
    result = CPSATSolver(SolverConfig(timeout_seconds=10, use_hierarchical=True, algorithm="CP-SAT")).solve(
        sections=sections,
        section_subjects=subjects,
        rooms=[{"id": 1, "code": "R1", "room_type": "classroom", "capacity": 40}],
        time_slots=time_slots,
    )

    entries = result["entries"]
    assert any(entry.get("subject_code") == "22MH301" and entry.get("day") == "WED" and entry.get("period") == 7
               for entry in entries)
    assert not any(entry.get("subject_code") == "CS201" and entry.get("day") == "WED" and entry.get("period") == 7
                   for entry in entries)
    diagnostics = result["solver_diagnostics"]
    regular_component = next(
        value for key, value in diagnostics["domain"]["components"].items()
        if key.startswith("2|102|")
    )
    assert regular_component["slot_exclusions"].get("protected_minors_honors_cohort_slot", 0) > 0


def test_hc09_global_scope_propagates_to_relaxed_and_continuation_stages(monkeypatch):
    """Fallback and continuation child solvers must retain the parent HC-09 scope."""
    from app.services.constraint_context_service import ConstraintContextService

    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))
    config_scope_observations = []

    def fake_solve(self, **kwargs):
        config_scope_observations.append(self.config.global_minors_honors_scope)
        section = kwargs["sections"][0]
        subject = kwargs["section_subjects"][0]
        return {
            "status": "PARTIAL",
            "entries": [{
                "section_id": section["id"],
                "section": section["name"],
                "subject_id": subject["subject_id"],
                "subject_code": subject["subject_code"],
                "day": "MON",
                "period": 1,
                "room": "R1",
                "time_slot_id": 1,
            }],
            "valid_demand_covered_periods": 1,
            "runtime_seconds": 0.01,
        }

    monkeypatch.setattr(CPSATSolver, "solve", fake_solve)
    sections = [
        {"id": 1, "institution_id": 1, "name": "II WITH-MINORS", "year_level": 2, "student_count": 20},
        {"id": 2, "institution_id": 1, "name": "II WITHOUT-MINORS", "year_level": 2, "student_count": 20},
    ]
    subjects = [
        {"id": 1, "institution_id": 1, "section_id": 1, "subject_id": 101,
         "subject_code": "22MH301", "subject_name": "Minors", "subject_type": "MINORS",
         "total_slots_needed": 2, "continuous_slots": 1, "faculty_name": "Faculty Minors"},
        {"id": 2, "institution_id": 1, "section_id": 2, "subject_id": 102,
         "subject_code": "CS201", "subject_name": "Algorithms", "subject_type": "L",
         "total_slots_needed": 2, "continuous_slots": 1, "faculty_name": "Faculty Regular"},
    ]
    time_slots = [
        {"id": day_idx * 8 + period, "day": day, "period": period, "slot_name": f"P{period}"}
        for day_idx, day in enumerate(("MON", "TUE", "WED", "THU", "FRI", "SAT"))
        for period in range(1, 9)
    ]

    CPSATSolver.solve_hierarchically(
        sections=sections,
        section_subjects=subjects,
        rooms=[{"id": 1, "code": "R1", "room_type": "classroom", "capacity": 40}],
        time_slots=time_slots,
        config=SolverConfig(timeout_seconds=5, use_hierarchical=True, algorithm="CP-SAT"),
    )

    # Each fake stage covers one of two demanded periods, forcing the fallback
    # and continuation paths. All child solvers must retain the global HC-09 scope.
    assert len(config_scope_observations) == 6
    assert all(config_scope_observations)


def test_hybrid_solver_exposes_truthful_partial_domain_telemetry(monkeypatch):
    from app.services.constraint_context_service import ConstraintContextService

    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))
    result = CPSATSolver(SolverConfig(timeout_seconds=2, use_hierarchical=False, algorithm="HYBRID")).solve(
        sections=[{
            "id": 1, "institution_id": 1, "name": "I CS-A", "year_level": 1,
            "student_count": 20,
        }],
        section_subjects=[{
            "id": 1, "institution_id": 1, "section_id": 1, "subject_id": 11,
            "subject_code": "CS101", "subject_name": "Algorithms", "subject_type": "L",
            "total_slots_needed": 1, "continuous_slots": 1, "faculty_name": "Faculty A",
        }],
        rooms=[{"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40}],
        time_slots=[{"id": 1, "day": "MON", "period": 3, "slot_name": "P3"}],
    )

    diagnostics = result["solver_diagnostics"]
    assert diagnostics["execution_mode"] == "hybrid_interval_cp_sat"
    assert diagnostics["cp_sat"]["status_name"] in {"OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "MODEL_INVALID"}
    assert diagnostics["reproducibility"]["input_snapshot_sha256"]
    assert diagnostics["domain"]["status"] == "captured"
    assert diagnostics["domain"]["calendar_input"]["status"] == "applied"
    component = next(iter(diagnostics["domain"]["components"].values()))
    assert component["initial_candidate_assignments"] == 48
    assert component["accepted_candidate_assignments"] == 1
    assert component["accepted_candidate_assignments"] == 1
    assert component["unclassified_candidate_assignments"] == 0
    assert diagnostics["component_demand"]
    assert "does not include CP-SAT propagation" in diagnostics["scope_note"]


def _hybrid_result(subject_type="L", duration=1, total=1, rooms=None, slots=None, hints=None):
    from backend.solver.hybrid_cpsat_solver import HybridCPSATSolver

    section = {"id": 1, "name": "I CS-A", "year_level": 1, "student_count": 20}
    subject = {
        "id": 1, "section_id": 1, "subject_id": 11, "subject_code": "CS101",
        "subject_name": "Algorithms", "subject_type": subject_type,
        "total_slots_needed": total, "continuous_slots": duration, "faculty_name": "Faculty A",
    }
    return HybridCPSATSolver(timeout_seconds=2).solve(
        [section], [subject], rooms or [{"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40}],
        time_slots=slots, warm_start_hints=hints,
    )


def test_hybrid_candidate_domain_counts_duration_templates_and_room_filters():
    theory = _hybrid_result()
    theory_domain = next(iter(theory["solver_diagnostics"]["domain"]["components"].values()))
    assert theory_domain["initial_candidate_assignments"] == 48
    assert theory_domain["accepted_candidate_assignments"] == 48
    assert theory_domain["unclassified_candidate_assignments"] == 0

    double_theory = _hybrid_result(duration=2, total=2)
    double_theory_domain = next(iter(double_theory["solver_diagnostics"]["domain"]["components"].values()))
    assert double_theory_domain["accepted_candidate_assignments"] == 30
    assert double_theory_domain["unclassified_candidate_assignments"] == 0

    practical = _hybrid_result(
        subject_type="P", duration=2, total=2,
        rooms=[{"id": 101, "code": "LAB1", "room_type": "lab", "capacity": 40}],
    )
    practical_domain = next(iter(practical["solver_diagnostics"]["domain"]["components"].values()))
    assert practical_domain["accepted_candidate_assignments"] == 25
    assert practical_domain["unclassified_candidate_assignments"] == 0

    filtered = _hybrid_result(rooms=[
        {"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40},
        {"id": 102, "code": "LAB1", "room_type": "lab", "capacity": 40},
        {"id": 103, "code": "R103", "room_type": "classroom", "capacity": 10},
    ])
    filtered_domain = next(iter(filtered["solver_diagnostics"]["domain"]["components"].values()))
    assert filtered_domain["initial_candidate_assignments"] == 144
    assert filtered_domain["room_pool_exclusions"] == {
        "activity_room_type_eligibility": 48,
        "room_capacity": 48,
    }
    assert filtered_domain["accepted_candidate_assignments"] == 48
    assert filtered_domain["unclassified_candidate_assignments"] == 0


def test_hybrid_respects_supplied_calendar_and_blocked_slots_fail_closed():
    import pytest
    from app.services.solver_calendar_inputs import InvalidSolverCalendar

    available = [{"id": 1003, "day": "MON", "period": 3, "slot_name": "P3"}]
    result = _hybrid_result(slots=available)
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert {(row["day"], row["period"]) for row in result["entries"]} == {("MON", 3)}
    calendar = result["solver_diagnostics"]["domain"]["calendar_input"]
    assert calendar["status"] == "applied"
    assert calendar["usable_coordinate_count"] == 1

    blocked = [{**available[0], "is_blocked": True}]
    with pytest.raises(InvalidSolverCalendar, match="no available teaching coordinates"):
        _hybrid_result(slots=blocked)


def test_hybrid_warm_start_hints_do_not_change_candidate_domain_accounting():
    baseline = _hybrid_result()
    hinted = _hybrid_result(hints=[{"section_id": 1, "subject_id": 11, "day": "MON", "period": 3}])
    base_component = next(iter(baseline["solver_diagnostics"]["domain"]["components"].values()))
    hinted_component = next(iter(hinted["solver_diagnostics"]["domain"]["components"].values()))
    assert base_component["initial_candidate_assignments"] == hinted_component["initial_candidate_assignments"]
    assert base_component["accepted_candidate_assignments"] == hinted_component["accepted_candidate_assignments"]


def test_canonical_diagnostic_input_hash_is_order_independent():
    left = {"z": 1, "nested": {"b": 2, "a": [1, 2]}}
    right = {"nested": {"a": [1, 2], "b": 2}, "z": 1}
    assert canonical_snapshot_sha256(left) == canonical_snapshot_sha256(right)
