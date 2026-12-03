"""Small CP-SAT proofs for custom rules not covered by the broader API suite."""

import pytest

from app.services.constraint_context_service import ConstraintContextService
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.custom_rules import compile_active_custom_rules, parse_custom_rule


def _solve(
    monkeypatch, rule_type, parameters, *, subject_type="L", total_slots_needed=1, rooms=None, slots=None
):
    compiled = compile_active_custom_rules([{
        "code": "SYNTH-RULE",
        "type": rule_type,
        "weight": 100_000,
        "is_active": True,
        "is_custom": True,
        "parameters": parameters,
    }])
    monkeypatch.setattr(ConstraintContextService, "get_compiled_custom_rules", lambda: compiled)
    return CPSATSolver(SolverConfig(timeout_seconds=3, use_hierarchical=False)).solve(
        [{"id": 1, "name": "SYNTH-A", "year_level": 2, "student_count": 20}],
        [{"section_id": 1, "subject_id": 101, "subject_code": "SYNTH101",
          "subject_type": subject_type, "faculty_name": "Dr Synthetic Instructor",
          "total_slots_needed": total_slots_needed}],
        rooms or [{"id": 1, "code": "SYNTH-R", "room_type": "classroom", "capacity": 80}],
        slots or [
            {"id": 1, "day": "MON", "period": 3, "is_blocked": False},
            {"id": 2, "day": "TUE", "period": 3, "is_blocked": False},
        ],
        elective_baskets=[], room_profiles={}, section_profiles={}, subject_profiles={}, section_batches={},
        warm_start_hints=[{"section_id": -1}],
    )


@pytest.mark.no_db
def test_pin_slot_requires_multiperiod_lab_to_start_at_pinned_period(monkeypatch):
    result = _solve(
        monkeypatch,
        "HARD",
        {"kind": "pin_slot", "subject_code": "SYNTH101", "day": "MON", "period": 4},
        subject_type="P",
        total_slots_needed=2,
        rooms=[{"id": 1, "code": "SYNTH-LAB", "room_type": "computer_lab", "capacity": 80}],
        slots=[
            {"id": 1, "day": "MON", "period": 3, "is_blocked": False},
            {"id": 2, "day": "MON", "period": 4, "is_blocked": False},
        ],
    )

    # P3-P4 is the only valid two-period lab span. Occupying P4 must not
    # satisfy a rule that pins the activity's start at P4.
    assert result["status"] == "INFEASIBLE"

    start_pinned = _solve(
        monkeypatch,
        "HARD",
        {"kind": "pin_slot", "subject_code": "SYNTH101", "day": "MON", "period": 3},
        subject_type="P",
        total_slots_needed=2,
        rooms=[{"id": 1, "code": "SYNTH-LAB", "room_type": "computer_lab", "capacity": 80}],
        slots=[
            {"id": 1, "day": "MON", "period": 3, "is_blocked": False},
            {"id": 2, "day": "MON", "period": 4, "is_blocked": False},
        ],
    )
    assert start_pinned["status"] in {"OPTIMAL", "FEASIBLE"}
    assert any(entry["period"] == 3 for entry in start_pinned["entries"])


@pytest.mark.no_db
def test_require_room_code_rejects_values_that_normalize_to_empty():
    with pytest.raises(ValueError, match="valid room codes"):
        parse_custom_rule(
            "HARD",
            100,
            {
                "kind": "require_room_code",
                "allowed_rooms": ["!!!"],
                "subject_code": "SYNTH101",
            },
        )


@pytest.mark.no_db
def test_soft_max_daily_rule_cannot_weaken_same_weight_hard_rule(monkeypatch):
    rules = [
        {
            "code": "A-SOFT-CAP",
            "type": "SOFT",
            "weight": 100,
            "is_active": True,
            "is_custom": True,
            "parameters": {
                "kind": "max_daily_periods",
                "subject_code": "SYNTH101",
                "day": "MON",
                "max_periods": 0,
            },
        },
        {
            "code": "Z-HARD-CAP",
            "type": "HARD",
            "weight": 100,
            "is_active": True,
            "is_custom": True,
            "parameters": {
                "kind": "max_daily_periods",
                "subject_code": "SYNTH101",
                "day": "MON",
                "max_periods": 0,
            },
        },
    ]
    compiled = compile_active_custom_rules(rules)
    monkeypatch.setattr(ConstraintContextService, "get_compiled_custom_rules", lambda: compiled)

    result = CPSATSolver(SolverConfig(timeout_seconds=3, use_hierarchical=False)).solve(
        [{"id": 1, "name": "SYNTH-A", "year_level": 2, "student_count": 20}],
        [{"section_id": 1, "subject_id": 101, "subject_code": "SYNTH101",
          "subject_type": "L", "faculty_name": "Dr Synthetic Instructor",
          "total_slots_needed": 1}],
        [{"id": 1, "code": "SYNTH-R", "room_type": "classroom", "capacity": 80}],
        [{"id": 1, "day": "MON", "period": 3, "is_blocked": False}],
        elective_baskets=[], room_profiles={}, section_profiles={}, subject_profiles={}, section_batches={},
        warm_start_hints=[{"section_id": -1}],
    )

    assert result["status"] == "INFEASIBLE"


@pytest.mark.no_db
def test_ban_faculty_slot_forbids_only_the_matching_faculty_period(monkeypatch):
    result = _solve(
        monkeypatch,
        "HARD",
        {"kind": "ban_faculty_slot", "faculty_name": "Dr Synthetic Instructor", "day": "MON", "period": 3},
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert (result["entries"][0]["day"], result["entries"][0]["period"]) == ("TUE", 3)


@pytest.mark.no_db
def test_require_room_type_forces_a_compatible_room_with_that_type(monkeypatch):
    result = _solve(
        monkeypatch,
        "HARD",
        {"kind": "require_room_type", "subject_code": "SYNTH101", "room_type": "gpu_lab"},
        subject_type="P",
        rooms=[
            {"id": 1, "code": "SYNTH-CPU-LAB", "room_type": "computer_lab", "capacity": 80},
            {"id": 2, "code": "SYNTH-GPU-LAB", "room_type": "gpu_lab", "capacity": 80},
        ],
        slots=[{"id": 1, "day": "MON", "period": 3, "is_blocked": False}],
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    entry = result["entries"][0]
    assert entry["room"] in {"SYNTH-GPU-LAB", "SYNTHGPULAB"}
    assert entry["room_type"] == "gpu_lab"


@pytest.mark.no_db
def test_prefer_slot_guides_solver_to_the_preferred_period(monkeypatch):
    result = _solve(
        monkeypatch,
        "SOFT",
        {"kind": "prefer_slot", "day": "TUE", "period": 3},
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert len(result["entries"]) == 1
    assert (result["entries"][0]["day"], result["entries"][0]["period"]) == ("TUE", 3)


@pytest.mark.no_db
def test_minimum_room_capacity_excludes_smaller_room_from_solver_candidates(monkeypatch):
    result = _solve(
        monkeypatch,
        "HARD",
        {"kind": "minimum_room_capacity", "minimum_capacity": 60},
        rooms=[
            {"id": 1, "code": "SYNTH-SMALL", "room_type": "classroom", "capacity": 40},
            {"id": 2, "code": "SYNTH-LARGE", "room_type": "classroom", "capacity": 80},
        ],
        slots=[{"id": 1, "day": "MON", "period": 3, "is_blocked": False}],
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert len(result["entries"]) == 1
    assert result["entries"][0]["room"] in {"SYNTH-LARGE", "SYNTHLARGE", "LARGE"}


@pytest.mark.no_db
def test_baseline_sc03_remains_explicitly_advisory_until_policy_is_approved():
    from app.services.constraint_service import BASELINE_CONSTRAINTS

    preference_rule = next(row for row in BASELINE_CONSTRAINTS if row["code"] == "SC-03")

    assert preference_rule["is_active"] is False
    assert preference_rule["weight"] == 0
    description = preference_rule["description"].lower()
    assert "advisory" in description
    assert "not evaluated" in description
