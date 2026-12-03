"""P5 rule taxonomy guard (SC-03 advisory) and additional custom-rule CP-SAT effect proofs."""

import pytest

from app.services.constraint_context_service import ConstraintContextService
from app.services.constraint_service import BASELINE_CONSTRAINTS, ConstraintService
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.custom_rules import compile_active_custom_rules


def _solve(monkeypatch, rule_type, parameters, *, rooms=None, slots=None):
    compiled = compile_active_custom_rules([{
        "code": "SYNTH-RULE",
        "type": rule_type,
        "weight": 100_000,
        "is_active": True,
        "is_custom": True,
        "parameters": parameters,
    }])
    monkeypatch.setattr(ConstraintContextService, "get_compiled_custom_rules", lambda: compiled)
    return CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        [{"id": 1, "name": "SYNTH-A", "year_level": 2, "student_count": 20}],
        [{
            "section_id": 1,
            "subject_id": 101,
            "subject_code": "SYNTH101",
            "subject_type": "L",
            "faculty_name": "Dr Synthetic Instructor",
            "total_slots_needed": 1,
        }],
        rooms or [{"id": 1, "code": "SYNTH-R1", "room_type": "classroom", "capacity": 80, "block": "NB"}],
        slots or [
            {"id": 1, "day": "MON", "period": 3, "is_blocked": False},
            {"id": 2, "day": "TUE", "period": 3, "is_blocked": False},
        ],
        elective_baskets=[],
        room_profiles={},
        section_profiles={},
        subject_profiles={},
        section_batches={},
        warm_start_hints=[{"section_id": -1}],
    )


@pytest.mark.no_db
def test_sc03_advisory_taxonomy_and_catalog_guard():
    sc03_rows = [row for row in BASELINE_CONSTRAINTS if str(row.get("code", "")).upper() == "SC-03"]
    assert len(sc03_rows) == 1
    sc03 = sc03_rows[0]
    assert sc03.get("is_active") is False
    assert int(sc03.get("default_weight", -1)) == 0
    assert ConstraintService.classify_enforcement_mode("SC-03") == "ADVISORY"
    assert "preference" in str(sc03.get("name", "")).lower() or "preference" in str(sc03.get("description", "")).lower()


@pytest.mark.no_db
def test_ban_slot_forces_alternative_slot(monkeypatch):
    res = _solve(
        monkeypatch,
        "HARD",
        {"kind": "ban_slot", "subject_code": "SYNTH101", "day": "MON", "period": 3},
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert (res["entries"][0]["day"], res["entries"][0]["period"]) == ("TUE", 3)


@pytest.mark.no_db
def test_ban_day_forces_alternative_day(monkeypatch):
    res = _solve(
        monkeypatch,
        "HARD",
        {"kind": "ban_day", "subject_code": "SYNTH101", "day": "MON"},
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert res["entries"][0]["day"] == "TUE"


@pytest.mark.no_db
def test_require_building_selects_matching_building_room(monkeypatch):
    res = _solve(
        monkeypatch,
        "HARD",
        {"kind": "require_building", "subject_code": "SYNTH101", "allowed_buildings": ["AF"]},
        rooms=[
            {"id": 1, "code": "NB-101", "room_type": "classroom", "capacity": 80, "block": "NB"},
            {"id": 2, "code": "AF-201", "room_type": "classroom", "capacity": 80, "block": "AF"},
        ],
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert res["entries"][0]["room"] == "AF-201"


@pytest.mark.no_db
def test_prefer_room_code_selects_preferred_room(monkeypatch):
    res = _solve(
        monkeypatch,
        "SOFT",
        {"kind": "prefer_room_code", "subject_code": "SYNTH101", "allowed_rooms": ["SYNTH-102"]},
        rooms=[
            {"id": 1, "code": "SYNTH-101", "room_type": "classroom", "capacity": 80, "block": "NB"},
            {"id": 2, "code": "SYNTH-102", "room_type": "classroom", "capacity": 80, "block": "NB"},
        ],
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert res["entries"][0]["room"] == "SYNTH-102"


@pytest.mark.no_db
def test_avoid_slot_prefers_non_avoided_slot(monkeypatch):
    res = _solve(
        monkeypatch,
        "SOFT",
        {"kind": "avoid_slot", "subject_code": "SYNTH101", "day": "MON", "period": 3},
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert (res["entries"][0]["day"], res["entries"][0]["period"]) == ("TUE", 3)


@pytest.mark.no_db
def test_pin_slot_forces_exact_pinned_slot(monkeypatch):
    res = _solve(
        monkeypatch,
        "HARD",
        {"kind": "pin_slot", "subject_code": "SYNTH101", "day": "TUE", "period": 3},
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert (res["entries"][0]["day"], res["entries"][0]["period"]) == ("TUE", 3)


@pytest.mark.no_db
def test_prefer_day_selects_preferred_day(monkeypatch):
    res = _solve(
        monkeypatch,
        "SOFT",
        {"kind": "prefer_day", "subject_code": "SYNTH101", "allowed_days": ["TUE"]},
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert res["entries"][0]["day"] == "TUE"


@pytest.mark.no_db
def test_time_window_restricts_to_allowed_days_and_periods(monkeypatch):
    res = _solve(
        monkeypatch,
        "HARD",
        {"kind": "time_window", "subject_code": "SYNTH101", "allowed_days": ["TUE"], "allowed_periods": [4]},
        slots=[
            {"id": 1, "day": "MON", "period": 3, "is_blocked": False},
            {"id": 2, "day": "TUE", "period": 3, "is_blocked": False},
            {"id": 3, "day": "TUE", "period": 4, "is_blocked": False},
        ],
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert (res["entries"][0]["day"], res["entries"][0]["period"]) == ("TUE", 4)


@pytest.mark.no_db
def test_faculty_allowed_sections_blocks_disallowed_section(monkeypatch):
    res = _solve(
        monkeypatch,
        "HARD",
        {
            "kind": "faculty_allowed_sections",
            "faculty_name": "Dr Synthetic Instructor",
            "allowed_sections": ["OTHER-SEC"],
        },
    )
    assert res["status"] == "INFEASIBLE"


@pytest.mark.no_db
def test_require_room_code_forces_exact_room(monkeypatch):
    res = _solve(
        monkeypatch,
        "HARD",
        {"kind": "require_room_code", "subject_code": "SYNTH101", "allowed_rooms": ["SYNTH-202"]},
        rooms=[
            {"id": 1, "code": "SYNTH-201", "room_type": "classroom", "capacity": 80, "block": "NB"},
            {"id": 2, "code": "SYNTH-202", "room_type": "classroom", "capacity": 80, "block": "NB"},
        ],
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert res["entries"][0]["room"] == "SYNTH-202"


@pytest.mark.no_db
def test_max_daily_periods_enforces_zero_cap_on_monday(monkeypatch):
    res = _solve(
        monkeypatch,
        "HARD",
        {"kind": "max_daily_periods", "subject_code": "SYNTH101", "day": "MON", "max_periods": 0},
    )
    assert res["status"] in {"OPTIMAL", "FEASIBLE"}
    assert res["entries"][0]["day"] == "TUE"
