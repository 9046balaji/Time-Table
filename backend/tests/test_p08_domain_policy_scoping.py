"""Regressions for year-scoped morning locks and six-day practical domains."""

import pytest
from sqlalchemy.dialects import postgresql

from backend.app.api.v1.wizard_solve import _available_tenant_rooms_statement
from backend.solver.csat_solver import CPSATSolver, SolverConfig


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("year_level", "section_name"),
    # BS(DS) cohorts have a separate blank-morning policy; use a generic Year 1
    # section here to isolate the six-day practical-domain rule.
    [(1, "I SYN-A"), (2, "II SYNTH-A"), (3, "III SYNTH-A")],
)
def test_saturday_practical_start_remains_in_y1_y2_y3_domains(year_level, section_name):
    result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections=[{"id": section_name, "name": section_name, "year_level": year_level,
                   "student_count": 12}],
        section_subjects=[
            {"section_id": section_name, "subject_id": "practical", "subject_code": "SYNTH101(P)",
             "subject_type": "P", "total_slots_needed": 1, "continuous_slots": 1,
             "faculty_name": "Synthetic Lab Faculty"},
        ],
        rooms=[{"id": 2, "code": "LAB-01", "room_type": "computer_lab", "capacity": 24}],
        time_slots=[{"id": "SAT_1", "day": "SAT", "period": 1, "is_blocked": False}],
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert len(result["entries"]) == 1, result["entries"]
    assert result["entries"][0]["day"] == "SAT"
    assert result["entries"][0]["period"] == 1
    component = result["solver_diagnostics"]["domain"]["components"][f"{section_name}|practical|P"]
    assert component["accepted_candidate_assignments"] > 0
    assert "practical_sessions_saturday_ban" not in component["slot_exclusions"]


@pytest.mark.no_db
def test_wizard_room_source_query_has_explicit_tenant_predicate():
    statement = _available_tenant_rooms_statement(314)
    compiled = statement.compile(dialect=postgresql.dialect())
    assert "rooms.institution_id =" in str(compiled)
    assert "rooms.is_available IS true" in str(compiled)
    assert 314 in compiled.params.values()


@pytest.mark.no_db
@pytest.mark.parametrize("start_period", [1, 3, 4, 6, 7])
def test_hc08_legal_two_period_saturday_starts_are_available(start_period):
    periods = [start_period, start_period + 1]
    result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections=[{"id": "II SYNTH-A", "name": "II SYNTH-A", "year_level": 2,
                   "student_count": 12}],
        section_subjects=[
            {"section_id": "II SYNTH-A", "subject_id": "practical", "subject_code": "SYNTH101(P)",
             "subject_type": "P", "total_slots_needed": 2, "continuous_slots": 2,
             "faculty_name": "Synthetic Lab Faculty"},
        ],
        rooms=[{"id": 2, "code": "LAB-01", "room_type": "computer_lab", "capacity": 24}],
        time_slots=[
            {"id": f"SAT_{period}", "day": "SAT", "period": period, "is_blocked": False}
            for period in periods
        ],
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert {entry["period"] for entry in result["entries"]} == set(periods)
    component = result["solver_diagnostics"]["domain"]["components"]["II SYNTH-A|practical|P"]
    assert component["accepted_candidate_assignments"] > 0


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("year_level", "section_name", "morning_ban_expected"),
    [
        # BS(DS) is intentionally covered by the blank-morning policy and is
        # not a valid fixture for checking the Year-4-only regular-subject ban.
        (1, "I SYN-A", False),
        (2, "II SYNTH-A", False),
        (3, "III SYNTH-A", False),
        (4, "IV SYNTH-A", True),
    ],
)
def test_regular_subject_p1_hard_domain_exclusion_is_year4_only(
    year_level, section_name, morning_ban_expected,
):
    result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections=[{"id": section_name, "name": section_name, "year_level": year_level,
                   "student_count": 12}],
        section_subjects=[
            {"section_id": section_name, "subject_id": "theory", "subject_code": "SYNTH101",
             "subject_type": "L", "total_slots_needed": 1, "continuous_slots": 1,
             "faculty_name": "Synthetic Theory Faculty"},
        ],
        rooms=[{"id": 1, "code": "NB607", "room_type": "classroom", "capacity": 24}],
        time_slots=[
            {"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False},
            {"id": "MON_3", "day": "MON", "period": 3, "is_blocked": False},
        ],
    )
    component = result["solver_diagnostics"]["domain"]["components"][f"{section_name}|theory|L"]
    excluded = component["slot_exclusions"].get("fourth_year_regular_subject_morning_ban", 0)
    assert (excluded > 0) is morning_ban_expected, component
    if not morning_ban_expected:
        assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
        assert "fourth_year_regular_subject_morning_ban" not in component["slot_exclusions"]
    else:
        assert excluded == 1
        assert all(not (entry["day"] == "MON" and entry["period"] in (1, 2))
                   for entry in result["entries"])


@pytest.mark.no_db
def test_bs_ds_cohort_keeps_its_explicit_blank_morning_policy():
    section_name = "I BS(DS)-A"
    result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections=[{"id": section_name, "name": section_name, "year_level": 1,
                   "student_count": 12}],
        section_subjects=[
            {"section_id": section_name, "subject_id": "theory", "subject_code": "SYNTH101",
             "subject_type": "L", "total_slots_needed": 1, "continuous_slots": 1,
             "faculty_name": "Synthetic Theory Faculty"},
        ],
        rooms=[{"id": 1, "code": "NB607", "room_type": "classroom", "capacity": 24}],
        time_slots=[
            {"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False},
            {"id": "MON_3", "day": "MON", "period": 3, "is_blocked": False},
        ],
    )

    component = result["solver_diagnostics"]["domain"]["components"][f"{section_name}|theory|L"]
    assert component["slot_exclusions"].get("fourth_year_regular_subject_morning_ban", 0) == 1
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert [(entry["day"], entry["period"]) for entry in result["entries"]] == [("MON", 3)]
