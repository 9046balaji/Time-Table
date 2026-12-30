"""Regression tests for opt-in, section-scoped HC-09 class coverage."""

import pytest
from datetime import date

from backend.solver.csat_solver import CPSATSolver, SolverConfig, cp_model
from backend.solver.constraints import ConstraintRules
from backend.solver.conflict_checker import ConflictChecker
from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot


def test_hc09_global_default_and_explicit_section_enrollment_scope(monkeypatch):
    monkeypatch.setattr(
        ConstraintRules,
        "get_minors_honors_config",
        classmethod(lambda cls: {"days": ["WED", "THU"], "periods": [7, 8]}),
    )

    # Existing callers keep the historical global reservation by default.
    assert not ConstraintRules.check_minors_honors_slot_protection("WED", 8, "CS101")
    # In the opt-in mode, only a section with Minors/Honors enrollment reserves
    # those cells; ordinary curriculum remains free for other sections.
    assert ConstraintRules.check_minors_honors_slot_protection(
        "WED", 8, "CS101", section_name="II AIML-E",
        scope_mode="section_enrollment", section_has_minors=False,
    )
    assert not ConstraintRules.check_minors_honors_slot_protection(
        "WED", 8, "CS101", section_name="III AIML-A",
        scope_mode="section_enrollment", section_has_minors=True,
    )
    # A Minor/Honors class is still required to stay inside its configured window.
    assert ConstraintRules.check_minors_honors_slot_protection(
        "WED", 8, "22MH301", scope_mode="section_enrollment", section_has_minors=True,
    )
    assert not ConstraintRules.check_minors_honors_slot_protection(
        "WED", 6, "22MH301", scope_mode="section_enrollment", section_has_minors=True,
    )


def test_compiled_minors_policy_accepts_only_the_typed_optional_scope():
    from app.services.academic_policy_compiler import (
        IncompleteAcademicPolicy,
        _validate_policy_parameters,
    )

    # Existing signed policies without scope_mode keep the global default.
    assert _validate_policy_parameters("MINORS", {
        "applicable": True, "weekdays": ["WED", "THU"], "periods": [7, 8],
    })["periods"] == [7, 8]
    assert _validate_policy_parameters("MINORS", {
        "applicable": True, "weekdays": ["WED", "THU"], "periods": [7, 8],
        "scope_mode": "section_enrollment",
    })["scope_mode"] == "section_enrollment"
    with pytest.raises(IncompleteAcademicPolicy, match="scope_mode"):
        _validate_policy_parameters("MINORS", {
            "applicable": True, "weekdays": ["WED", "THU"], "periods": [7, 8],
            "scope_mode": "everyone_everywhere",
        })


def _tiny_scope_problem():
    return {
        "sections": [{"id": "1", "name": "II SYN-A", "year_level": 2, "strength": 20}],
        "section_subjects": [{
            "section_id": "1", "subject_id": "101", "subject_code": "CS101",
            "subject_name": "Synthetic Theory", "subject_type": "L",
            "total_slots_needed": 2, "continuous_slots": 1,
            "faculty_name": "Synthetic Faculty",
        }],
        "rooms": [{"id": "R1", "code": "CLASS-1", "room_type": "classroom",
                   "capacity": 100, "is_available": True}],
        "time_slots": [
            {"id": 1, "day": "WED", "period": 8},
            {"id": 2, "day": "THU", "period": 7},
        ],
        "faculty_subject_map": {"Synthetic Faculty": ["CS101"]},
    }


def test_solver_section_scope_and_class_coverage_mode_keep_global_defaults(monkeypatch):
    assert SolverConfig().class_coverage_only is False
    assert SolverConfig().minors_honors_scope_mode == "global"

    calls = []
    original_minimize = cp_model.CpModel.minimize

    def record_minimize(model, *args, **kwargs):
        calls.append(True)
        return original_minimize(model, *args, **kwargs)

    monkeypatch.setattr(cp_model.CpModel, "minimize", record_minimize)
    config = SolverConfig(
        algorithm="CP-SAT",
        use_hierarchical=False,
        timeout_seconds=5,
        global_minors_honors_scope=True,
        minors_honors_scope_mode="section_enrollment",
        class_coverage_only=True,
    )
    result = CPSATSolver(config).solve(**_tiny_scope_problem())

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert result["is_complete"] is True, result.get("demand_report")
    assert len(result["entries"]) == 2
    assert {(row["day"], int(row["period"])) for row in result["entries"]} == {
        ("WED", 8), ("THU", 7),
    }
    assert calls == []  # class-coverage mode does not attach the soft objective


def test_class_coverage_objective_maximizes_periods_when_full_demand_is_impossible(monkeypatch):
    """Class-only mode must prefer the maximum legal coverage over a partial zero-cost solution."""
    minimize_calls = []
    maximize_calls = []
    original_minimize = cp_model.CpModel.minimize
    original_maximize = cp_model.CpModel.maximize

    def record_minimize(model, *args, **kwargs):
        minimize_calls.append(True)
        return original_minimize(model, *args, **kwargs)

    def record_maximize(model, *args, **kwargs):
        maximize_calls.append(True)
        return original_maximize(model, *args, **kwargs)

    monkeypatch.setattr(cp_model.CpModel, "minimize", record_minimize)
    monkeypatch.setattr(cp_model.CpModel, "maximize", record_maximize)

    result = CPSATSolver(SolverConfig(
        algorithm="CP-SAT",
        use_hierarchical=False,
        timeout_seconds=5,
        class_coverage_only=True,
    )).solve(
        sections=[{"id": "1", "name": "II SYN-A", "year_level": 2, "strength": 20}],
        section_subjects=[
            {"section_id": "1", "subject_id": "101", "subject_code": "CS101",
             "subject_type": "L", "total_slots_needed": 2, "faculty_name": ""},
            {"section_id": "1", "subject_id": "102", "subject_code": "CS102",
             "subject_type": "L", "total_slots_needed": 2, "faculty_name": ""},
        ],
        rooms=[{"id": "R1", "code": "CLASS-1", "room_type": "classroom",
                "capacity": 100, "is_available": True}],
        time_slots=[{"id": 1, "day": "MON", "period": 3}],
    )

    assert result["status"] == "PARTIAL", result
    assert len(result["entries"]) == 1, result["entries"]
    assert result["demand_report"]["total_valid_covered_periods"] == 1
    assert result["demand_report"]["total_unscheduled_periods"] == 3
    assert minimize_calls == []
    assert maximize_calls == [True]


def test_minors_four_periods_can_use_two_reserved_periods_on_each_day():
    """HC-09's four reserved cells must not be blocked by generic day spreading."""
    result = CPSATSolver(SolverConfig(
        algorithm="CP-SAT",
        use_hierarchical=False,
        timeout_seconds=5,
        minors_honors_scope_mode="section_enrollment",
        class_coverage_only=True,
    )).solve(
        sections=[{"id": "1", "name": "III SYN-A", "year_level": 3, "strength": 20}],
        section_subjects=[{
            "section_id": "1", "subject_id": "MH", "subject_code": "22MH301",
            "subject_name": "Global Minors / Honours Slot", "subject_type": "MINORS",
            "total_slots_needed": 4, "continuous_slots": 1, "faculty_name": "",
        }],
        rooms=[{"id": "R1", "code": "CLASS-1", "room_type": "classroom",
                "capacity": 100, "is_available": True}],
        time_slots=[
            {"id": 1, "day": "WED", "period": 7},
            {"id": 2, "day": "WED", "period": 8},
            {"id": 3, "day": "THU", "period": 7},
            {"id": 4, "day": "THU", "period": 8},
        ],
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert result["is_complete"] is True, result.get("demand_report")
    assert {(row["day"], int(row["period"])) for row in result["entries"]} == {
        ("WED", 7), ("WED", 8), ("THU", 7), ("THU", 8),
    }


def test_global_scope_still_blocks_nonminor_entries_in_reserved_windows():
    result = CPSATSolver(SolverConfig(
        algorithm="CP-SAT",
        use_hierarchical=False,
        timeout_seconds=3,
        global_minors_honors_scope=True,
        minors_honors_scope_mode="global",
        class_coverage_only=True,
    )).solve(**_tiny_scope_problem())
    assert result["is_complete"] is False, result
    assert result["entries"] == []
    assert result["unscheduled_demand"] == 2


def test_hc09_matrix_uses_module_constraint_rules_without_local_import_shadowing():
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=1,
        as_of=date.today(),
        policies={"MINORS": {
            "version_id": "synthetic-v1",
            "parameters": {
                "applicable": True,
                "weekdays": ["WED", "THU"],
                "periods": [7, 8],
                "scope_mode": "section_enrollment",
            },
        }},
        policy_sha256="synthetic-digest",
    )
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        [{
            "institution_id": 1,
            "academic_year_id": 1,
            "section_id": 101,
            "section": "II AIML-E",
            "subject_code": "DBMS(T)",
            "subject_type": "T",
            "day": "WED",
            "period": 7,
        }],
        context={
            "approved_policy_snapshot": snapshot,
            "minors_honors_scope_mode": "section_enrollment",
            "minors_honors_participating_sections": ["III AIML-A"],
        },
    )
    assert matrix["rules"]["HC-09"]["status"] == "PASS"


def test_hc09_rejection_identifies_protected_coordinate(monkeypatch):
    monkeypatch.setattr(ConstraintRules, "get_minors_honors_config",
                        classmethod(lambda cls: {"days": ["WED"], "periods": [7]}))
    entry = dict(section="Example", section_id=1, day="WED", period=7,
                 subject_code="CS101", subject_type="L", room="A", room_type="classroom")
    result = ConflictChecker().detect([entry], check_extended_rules=True)
    assert result.special_slot_clashes == 1
    assert [(d.day, d.period) for d in result.details if d.clash_type == "HC-09"] == [("WED", 7)]
    allowed = ConflictChecker().detect([dict(entry, period=6)], check_extended_rules=True)
    assert not any(d.clash_type == "HC-09" for d in allowed.details)


@pytest.mark.parametrize("cancelled", [True, False])
def test_model_build_interruption_preserves_demand(cancelled):
    import time

    result = CPSATSolver(SolverConfig(use_hierarchical=False, timeout_seconds=5)).solve(
        **_tiny_scope_problem(),
        cancel_check=lambda: cancelled,
        deadline_monotonic=time.monotonic() + (5 if cancelled else -1),
    )
    assert result["status"] == ("CANCELLED" if cancelled else "TIMEOUT")
    assert result["solver_diagnostics"]["phase"] == "variable_construction"
    assert not result["is_complete"] and not result["entries"]
    assert result["unscheduled_demand"] == 2
    assert not result["objective_contract_honored"]


def test_parent_scope_requires_policy_even_for_ordinary_slice():
    config = SolverConfig(global_minors_honors_scope=True, allow_dynamic_calendar=True)
    with pytest.raises(ValueError, match="approved MINORS policy"):
        CPSATSolver.solve_hierarchically(config=config, **_tiny_scope_problem())


def test_independent_absolute_exclusions_are_explicit_and_scoped():
    from backend.solver.independent_reference_validator import validate_schedule_independently

    entries = [{"day": "WED", "period": 8}, {"day": "THU", "period": 7}]
    report = validate_schedule_independently(entries, blocked_day_periods=[("wed", 8)])
    assert report.violations["BLOCKED_DAY_PERIOD"] == [{"index": 0, "day": "WED", "period": 8}]
    assert "BLOCKED_DAY_PERIOD" not in validate_schedule_independently(entries).violations
    with pytest.raises(ValueError):
        validate_schedule_independently(entries, blocked_day_periods=[("WED", True)])


@pytest.mark.parametrize("other", [2, None, 0])
def test_hybrid_demands_reject_inconsistent_scope(other):
    data = _tiny_scope_problem()
    data["sections"][0]["institution_id"] = 1
    data["section_subjects"][0]["institution_id"] = other
    with pytest.raises(ValueError, match="institution scope"):
        CPSATSolver(SolverConfig(algorithm="HYBRID", use_hierarchical=False)).solve(**data)
