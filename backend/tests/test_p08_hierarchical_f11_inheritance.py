from types import SimpleNamespace

from ortools.sat.python import cp_model

from backend.app.services.multi_agent_scheduler import (
    FacultyWorkloadAgent,
    SectionCurriculumAgent,
    ValidatorAgent,
)
from backend.solver.csat_solver import (
    CPSATSolver,
    SolverConfig,
    _add_hierarchical_faculty_morning_windows,
    _hierarchical_entry_period,
)


def test_child_morning_window_counts_prior_committed_periods_as_hard_occupancy():
    model = cp_model.CpModel()
    candidate_vars = {
        period: model.new_bool_var(f"child_p{period}") for period in (2, 3, 4)
    }
    vars_by_period = {
        ("FACULTY1", "MON", period): [variable]
        for period, variable in candidate_vars.items()
    }
    _add_hierarchical_faculty_morning_windows(
        model,
        vars_by_period,
        {("FACULTY1", "MON_1")},
        {("FACULTY1", "MON")},
    )
    model.maximize(sum(candidate_vars.values()))

    solver = cp_model.CpSolver()
    assert solver.solve(model) == cp_model.OPTIMAL
    assert sum(solver.value(variable) for variable in candidate_vars.values()) == 2


def test_three_prior_periods_are_allowed_but_child_cannot_add_a_fourth():
    model = cp_model.CpModel()
    candidate_p4 = model.new_bool_var("child_p4")
    conflicts = _add_hierarchical_faculty_morning_windows(
        model,
        {("FACULTY1", "MON", 4): [candidate_p4]},
        {
            ("FACULTY1", "MON_1"),
            ("FACULTY1", "MON_2"),
            ("FACULTY1", "MON_3"),
        },
        {("FACULTY1", "MON")},
    )
    model.maximize(candidate_p4)

    solver = cp_model.CpSolver()
    assert solver.solve(model) == cp_model.OPTIMAL
    assert solver.value(candidate_p4) == 0
    assert conflicts == []


def test_lab_rows_with_span_metadata_only_block_their_emitted_slots():
    lab_rows = [
        {"day": "FRI", "period": 1, "span_periods": 2},
        {"day": "FRI", "period": 2, "span_periods": 2},
        {"day": "FRI", "period": 4, "span_periods": 1},
    ]
    blocked_periods = {_hierarchical_entry_period(row)[1] for row in lab_rows}
    assert blocked_periods == {1, 2, 4}

    # A later P3 would complete a real P1-P4 streak, so it remains prohibited;
    # the existing rows alone are not a false inherited violation.
    model = cp_model.CpModel()
    candidate_p3 = model.new_bool_var("child_p3")
    conflicts = _add_hierarchical_faculty_morning_windows(
        model,
        {("FACULTY1", "FRI", 3): [candidate_p3]},
        {("FACULTY1", f"FRI_{period}") for period in blocked_periods},
        {("FACULTY1", "FRI")},
    )
    model.maximize(candidate_p3)
    solver = cp_model.CpSolver()
    assert solver.solve(model) == cp_model.OPTIMAL
    assert solver.value(candidate_p3) == 0
    assert conflicts == []


def test_inherited_morning_violation_is_reported_and_child_cannot_worsen_it():
    model = cp_model.CpModel()
    candidate_p5 = model.new_bool_var("child_p5")
    conflicts = _add_hierarchical_faculty_morning_windows(
        model,
        {("FACULTY1", "MON", 5): [candidate_p5]},
        {
            ("FACULTY1", "MON_1"),
            ("FACULTY1", "MON_2"),
            ("FACULTY1", "MON_3"),
            ("FACULTY1", "MON_4"),
        },
        {("FACULTY1", "MON")},
    )
    model.maximize(candidate_p5)

    solver = cp_model.CpSolver()
    assert solver.solve(model) == cp_model.OPTIMAL
    assert solver.value(candidate_p5) == 0
    assert conflicts == [{
        "rule_id": "F11_CONSECUTIVE_MORNING_PERIODS",
        "faculty": "FACULTY1",
        "day": "MON",
        "window_periods": [1, 2, 3, 4],
        "prior_committed_periods": [1, 2, 3, 4],
        "prior_committed_count": 4,
        "max_allowed": 3,
    }]


def test_solver_surfaces_inherited_f11_conflict_and_does_not_accept_child():
    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False))
    result = solver.solve(
        sections=[{"id": "SEC1", "name": "II TEST", "student_count": 60}],
        section_subjects=[{
            "id": "SUB1", "subject_id": "SUB1", "section_id": "SEC1",
            "subject_code": "SUB1", "faculty_name": "Dr. Fixed",
            "slots_needed": 1, "continuous_slots": 1,
        }],
        rooms=[{"id": "R1", "code": "NB101", "room_type": "classroom", "capacity": 60}],
        time_slots=[{"id": "MON5", "day": "MON", "period": 5, "is_blocked": False}],
        blocked_faculty_slots={
            ("Dr. Fixed", "MON_1"), ("Dr. Fixed", "MON_2"),
            ("Dr. Fixed", "MON_3"), ("Dr. Fixed", "MON_4"),
        },
    )

    conflicts = result["solver_diagnostics"]["inherited_faculty_consecutive_conflicts"]
    assert any(
        item["faculty"] == "DRFIXED"
        and item["day"] == "MON"
        and item["window_periods"] == [1, 2, 3, 4]
        for item in conflicts
    )
    assert result["status"] not in ("OPTIMAL", "FEASIBLE")
    assert result["is_complete"] is False


def test_five_nonconsecutive_daily_hours_keep_sc02_as_soft_penalty():
    slots = [
        {"section": "II TEST", "day": "MON", "period": period,
         "subject": f"SUB{period}", "faculty": "Dr. Soft"}
        for period in (1, 3, 4, 6, 8)
    ]

    critiques = FacultyWorkloadAgent.audit(slots)
    fatigue = [item for item in critiques if item.rule_id == "SC-02_DAILY_FATIGUE"]
    assert len(fatigue) == 1
    assert fatigue[0].severity == "SOFT_PENALTY"
    assert FacultyWorkloadAgent.cast_vote(slots).vote == "APPROVE"


def test_small_third_year_quota_message_reports_measurement_without_lock_claim():
    slots = [
        {"section": "III SYN-29", "day": "MON", "period": (index % 8) + 1,
         "subject": f"SUB{index}", "faculty": f"Faculty {index}"}
        for index in range(23)
    ]

    critiques = SectionCurriculumAgent.audit(slots)
    quota = next(item for item in critiques if item.rule_id == "SECTION_QUOTA")
    assert "23 teaching slots" in quota.message
    assert "Expected: 25-80" in quota.message
    assert "Structural policy lock" not in quota.message
    assert "43 usable" not in quota.message


def test_validator_metrics_separate_overlap_pairs_from_physical_clashes(monkeypatch):
    report = SimpleNamespace(
        total_hard_violations=0,
        room_clashes=30,
        physical_room_clashes=0,
        faculty_clashes=0,
        student_clashes=0,
        candidate_coordinate_unevaluated_items=0,
        custom_rule_unevaluated_items=0,
        is_valid=True,
    )
    monkeypatch.setattr("backend.app.services.multi_agent_scheduler.ConflictChecker.detect", lambda self, slots: report)

    vote = ValidatorAgent.cast_vote([{"section": "S1", "day": "MON", "period": 1}])
    assert vote.vote == "APPROVE"
    assert vote.metrics["room_overlap_pairs"] == 30
    assert vote.metrics["physical_room_clashes"] == 0
    assert vote.metrics["room_clashes"] == 30  # legacy overlap-pair field
