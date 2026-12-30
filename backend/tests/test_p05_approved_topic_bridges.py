"""Synthetic P02 topic consumer tests; no real institutional approvals/data."""
import pytest
from datetime import date

from app.services.academic_policy_compiler import (
    IncompleteAcademicPolicy,
    _scope_covers,
    _validate_sat_p8_calendar_binding,
    _validate_policy_parameters,
    compile_approved_policy_snapshot,
)
from backend.solver.conflict_checker import ConflictChecker


@pytest.mark.asyncio
async def test_explicit_p02_topic_consumers_pass_and_reject(async_db_session):
    from app.models.branch import Branch
    from app.models.department import Department
    from app.models.section import Section
    from wizard_persistence_support import ensure_synthetic_calendar, seed_approved_policy_bundle

    db = async_db_session
    await ensure_synthetic_calendar(db, institution_id=1, academic_year_id=1,
                                    working_days=("MON", "TUE", "WED", "THU", "FRI", "SAT"),
                                    daily_periods=8)
    department = Department(institution_id=1, code="P05BR", name="P05 bridge fixture")
    db.add(department)
    await db.flush()
    branch = Branch(institution_id=1, dept_id=department.id, code="P05BR", name="P05 bridge")
    db.add(branch)
    await db.flush()
    section = Section(institution_id=1, name="II P05BR-A", label="A", branch_id=branch.id,
                      academic_year_id=1, year_level=2, strength=20)
    db.add(section)
    await db.flush()
    await seed_approved_policy_bundle(
        db, institution_id=1, academic_year_id=1, section_ids={section.id},
        year_levels={2}, quota_by_section={section.id: 3},
        policy_overrides={
            "SAT_P8": {"blocked": True, "day": "SAT", "period": 8},
            "LAB_SPAN": {"max_continuous_periods": 1},
            "GPU_ROOMS": {"applicable": True, "course_room_codes": {"GPU101": ["GPU-A"]}},
            "BELL_TIMES": {"working_days": ["MON", "TUE", "WED", "THU", "FRI", "SAT"],
                           "daily_periods": 8,
                           "periods": [{"day": day, "period": period}
                                       for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
                                       for period in range(1, 9 if day == "SAT" else 4)]},
        },
        program_codes=["P05BR"], components=["L", "P"],
    )
    snapshot = await compile_approved_policy_snapshot(
        db, institution_id=1, academic_year_id=1, as_of=date.today(),
        section_ids={section.id}, year_levels={2}, program_codes={"P05BR"}, components={"L", "P"},
    )
    assert all(policy.get("exceptions") == [] for policy in snapshot.policies.values())
    base = {
        "section_id": section.id, "section": section.name, "institution_id": 1,
        "academic_year_id": 1, "student_count": 20, "room_capacity": 30,
        "faculty": "Synthetic Faculty", "subject_type": "L",
    }
    checker = ConflictChecker()
    good = [
        {**base, "day": "MON", "period": 1, "subject_code": "LAB101", "subject_type": "P", "room": "LAB-A"},
        {**base, "day": "MON", "period": 3, "subject_code": "LAB101", "subject_type": "P", "room": "LAB-A"},
        {**base, "day": "TUE", "period": 2, "subject_code": "GPU101(P)", "subject_type": "P", "room": "GPU-A"},
        {**base, "day": "TUE", "period": 3, "subject_code": "GPU101", "subject_type": "L", "room": "CLASS-A"},
        {**base, "day": "WED", "period": 3, "subject_code": "THEORY101", "room": "CLASS-A"},
    ]
    matrix = checker.generate_constraint_satisfaction_matrix(good, context={"approved_policy_snapshot": snapshot})
    for code in ("P02-SAT-P8", "P02-LAB-SPAN", "P02-GPU-ROOMS", "P02-BELL-TIMES"):
        assert matrix["rules"][code]["status"] == "PASS", matrix["rules"][code]
    for code in ("P02-YEAR3_SL", "P02-YEAR4_SL", "P02-CREDITS"):
        assert matrix["rules"][code]["status"] == "NOT_APPLICABLE"

    from app.services.academic_policy_solver_bridge import annotate_solver_subjects
    from backend.solver.csat_solver import CPSATSolver, SolverConfig
    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False))
    gpu_subject = {"section_id": 1, "subject_id": 10, "subject_code": "GPU101(P)",
                   "gpu_required": True, "subject_type": "P", "continuous_slots": 1,
                   "total_slots_needed": 1}
    annotate_solver_subjects([gpu_subject], snapshot)
    gpu_result = solver.solve(
        [{"id": 1, "name": "II P05BR-A", "student_count": 20}], [gpu_subject],
        [{"id": 1, "code": "GPU-A", "room_type": "lab", "capacity": 30},
         {"id": 2, "code": "LAB-B", "room_type": "lab", "capacity": 30}],
        [{"id": 1, "day": "MON", "period": 1, "is_blocked": False}],
    )
    assert gpu_result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert {str(row.get("room") or row.get("room_code")) for row in gpu_result["entries"]} == {"GPU-A"}

    lecture_subject = {"section_id": 1, "subject_id": 12, "subject_code": "GPU101",
                       "gpu_required": True, "subject_type": "L", "continuous_slots": 1,
                       "total_slots_needed": 1}
    annotate_solver_subjects([lecture_subject], snapshot)
    assert "policy_allowed_room_codes" not in lecture_subject
    lecture_result = solver.solve(
        [{"id": 1, "name": "II P05BR-A", "student_count": 20}], [lecture_subject],
        [{"id": 1, "code": "GPU-A", "room_type": "lab", "capacity": 30},
         {"id": 2, "code": "CLASS-A", "room_type": "classroom", "capacity": 30}],
        [{"id": 1, "day": "MON", "period": 1, "is_blocked": False}],
    )
    assert lecture_result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert {str(row.get("room") or row.get("room_code")) for row in lecture_result["entries"]} == {"CLASS-A"}

    span_subject = {"section_id": 1, "subject_id": 11, "subject_code": "LAB101",
                    "subject_type": "P", "continuous_slots": 1, "total_slots_needed": 2}
    annotate_solver_subjects([span_subject], snapshot)
    span_slots = [{"id": i, "day": "MON", "period": period, "is_blocked": False}
                  for i, period in enumerate((1, 2, 3), start=1)]
    span_result = solver.solve(
        [{"id": 1, "name": "II P05BR-A", "student_count": 20}], [span_subject],
        [{"id": 1, "code": "LAB-A", "room_type": "lab", "capacity": 30}], span_slots,
    )
    assert span_result["status"] in {"OPTIMAL", "FEASIBLE"}
    assigned_periods = sorted(int(row["period"]) for row in span_result["entries"])
    assert len(assigned_periods) == 2 and assigned_periods[1] - assigned_periods[0] > 1
    infeasible = solver.solve(
        [{"id": 1, "name": "II P05BR-A", "student_count": 20}], [span_subject],
        [{"id": 1, "code": "LAB-A", "room_type": "lab", "capacity": 30}], span_slots[:2],
    )
    assert infeasible["status"] == "INFEASIBLE"

    cases = [
        (good + [{**base, "day": "MON", "period": 2, "subject_code": "LAB101", "subject_type": "P", "room": "LAB-A"}], "P02-LAB-SPAN"),
        ([{**base, "day": "TUE", "period": 2, "subject_code": "GPU101(P)", "subject_type": "P", "room": "CLASS-A"}], "P02-GPU-ROOMS"),
        ([{**base, "day": "SAT", "period": 8, "subject_code": "THEORY101", "room": "CLASS-A"}], "P02-SAT-P8"),
        ([{**base, "day": "WED", "period": 4, "subject_code": "THEORY101", "room": "CLASS-A"}], "P02-BELL-TIMES"),
    ]
    for rows, code in cases:
        result = checker.generate_constraint_satisfaction_matrix(rows, context={"approved_policy_snapshot": snapshot})
        assert result["rules"][code]["status"] == "FAIL", (code, result["rules"][code])


@pytest.mark.no_db
def test_scoped_policy_is_not_applied_without_full_program_component_context():
    assert not _scope_covers(
        {"section_ids": [], "cohort_years": [], "program_codes": ["AIML"], "components": []},
        section_ids={1}, year_levels={2},
    )
    assert not _scope_covers(
        {"section_ids": [], "cohort_years": [], "program_codes": [], "components": ["P"]},
        section_ids={1}, year_levels={2},
    )
    assert _scope_covers(
        {"section_ids": [1], "cohort_years": [2], "program_codes": ["AIML"], "components": ["P"]},
        section_ids={1}, year_levels={2}, program_codes={"aiml"}, components={"p"},
    )


@pytest.mark.no_db
@pytest.mark.parametrize("topic,parameters", [
    ("SAT_P8", {"blocked": 1, "day": "SAT", "period": 8}),
    ("SAT_P8", {"blocked": True, "day": "SUN", "period": 8}),
    ("LAB_SPAN", {"max_continuous_periods": True}),
    ("GPU_ROOMS", {"applicable": True, "course_room_codes": {"DL": []}}),
    ("BELL_TIMES", {"working_days": ["MON"], "daily_periods": 2,
                    "periods": [{"day": "MON", "period": 1}]}),
    ("YEAR3_SL", {"applicable": True, "allowed_slots": [{"day": "MON", "period": 17}]}),
    ("YEAR3_SL", {"applicable": True, "allowed_slots": [{"day": "MON", "period": 0}]}),
    ("YEAR3_SL", {"applicable": True, "allowed_slots": [{"day": "MON", "period": 1}, {"day": "MON", "period": 1}]}),
    ("YEAR4_SL", {"applicable": True, "allowed_slots": [{"day": "SAT", "period": 17}]}),
    ("MINORS", {"applicable": True, "weekdays": ["FUNDAY"], "periods": [7]}),
    ("MINORS", {"applicable": True, "weekdays": ["WED", "Wednesday"], "periods": [7]}),
    ("MINORS", {"applicable": True, "weekdays": ["WED"], "periods": [True]}),
    ("MINORS", {"applicable": True, "weekdays": ["WED"], "periods": ["7"]}),
    ("MINORS", {"applicable": True, "weekdays": ["WED"], "periods": [0]}),
    ("COUNSELLING", {"day": "MON", "period": 17}),
    ("LIBRARY", {"required_periods_by_section": {"section-1": 0}, "allowed_days": ["MON"], "allowed_periods": [17]}),
    ("MINORS", {"applicable": True, "weekdays": ["MON"], "periods": [17]}),
    ("MINORS", {"applicable": True, "weekdays": ["WED"], "periods": [7, 7]}),
    ("MINORS", {"applicable": True, "weekdays": ["WED"], "periods": []}),
    ("CREDITS", {"unit": "credits", "coverage_scope": "all_selected_components", "component_count": 1,
                  "component_manifest_sha256": "A" * 64, "source_ref": "synthetic://manifest"}),
    ("CREDITS", {"unit": "weekly_periods", "coverage_scope": "all_selected_components", "component_count": 0,
                  "component_manifest_sha256": "A" * 64, "source_ref": "synthetic://manifest"}),
    ("CREDITS", {"unit": "weekly_periods", "coverage_scope": "all_selected_components", "component_count": 1,
                  "component_manifest_sha256": "short", "source_ref": "synthetic://manifest"}),
    ("RELIEF", {"unit": "weekly_contact_periods", "coverage_scope": "all_solver_eligible_faculty",
                 "faculty_count": 0, "faculty_manifest_sha256": "C" * 64,
                 "limits_by_cadre": {"SYNTHETIC": {"weekly_limit": 10}},
                 "source_ref": "synthetic://relief/manifest"}),
])
def test_malformed_approved_topic_values_fail_compilation(topic, parameters):
    with pytest.raises(IncompleteAcademicPolicy):
        _validate_policy_parameters(topic, parameters)


@pytest.mark.no_db
def test_minors_approved_window_is_typed_and_canonicalized_before_digest_use():
    compiled = _validate_policy_parameters(
        "MINORS",
        {"applicable": True, "weekdays": ["Thursday", " WEDNESDAY "], "periods": [8, 7]},
    )
    assert compiled["weekdays"] == ["THU", "WED"]
    assert compiled["periods"] == [7, 8]


@pytest.mark.no_db
def test_approved_policy_coordinates_accept_the_configured_calendar_ceiling():
    counselling = _validate_policy_parameters("COUNSELLING", {"day": "SUN", "period": 16})
    library = _validate_policy_parameters("LIBRARY", {
        "required_periods_by_section": {"section-1": 0},
        "allowed_days": ["SUN"],
        "allowed_periods": [16],
    })
    minors = _validate_policy_parameters("MINORS", {
        "applicable": True,
        "weekdays": ["SUN"],
        "periods": [16],
    })

    assert counselling == {"day": "SUN", "period": 16}
    assert library["allowed_days"] == ["SUN"]
    assert library["allowed_periods"] == [16]
    assert minors["weekdays"] == ["SUN"]
    assert minors["periods"] == [16]


@pytest.mark.no_db
def test_p16_counselling_is_independently_checked_and_solver_gap_blocks_execution():
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
    from app.services.academic_policy_solver_bridge import policy_topic_execution_coverage

    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=1,
        as_of=date.today(),
        policies={"COUNSELLING": {"parameters": {"day": "SUN", "period": 16}}},
        policy_sha256="synthetic-p16-policy-digest",
    )
    source = [{
        "section_id": 1,
        "section_name": "Flexible Cohort",
        "subject_code": "ADVISING",
        "subject_type": "COUNSELLING",
    }]
    coverage = policy_topic_execution_coverage(
        snapshot,
        section_ids={1},
        section_subjects=source,
        calendar_coordinates={("SUN", 16)},
    )
    counselling = next(row for row in coverage["topics"] if row["topic"] == "COUNSELLING")
    assert counselling["solver"] == "CONNECTED"
    assert counselling["independent"] == "CONNECTED"

    candidate = {
        "day": "SUN", "period": 16, "section": "Flexible Cohort", "section_id": 1,
        "institution_id": 1, "academic_year_id": 1, "subject_code": "CS101",
        "subject_type": "L", "faculty": "Synthetic Faculty", "faculty_id": 1,
        "room": "SYNTH-R", "room_capacity": 80, "student_count": 20,
    }
    matrix = ConflictChecker(operating_days=("SUN",), max_period=16).generate_constraint_satisfaction_matrix(
        [candidate], context={"approved_policy_snapshot": snapshot},
    )
    assert matrix["rules"]["HC-15"]["name"] == "Approved Counselling Window"
    assert matrix["rules"]["HC-15"]["status"] == "FAIL"


@pytest.mark.no_db
def test_bell_times_accepts_sunday_and_period_nine_with_exact_grid():
    working_days = ["SUN", "MON"]
    periods_per_day = 9
    compiled = _validate_policy_parameters("BELL_TIMES", {
        "working_days": working_days,
        "daily_periods": periods_per_day,
        "periods": [
            {"day": day, "period": period}
            for day in working_days
            for period in range(1, periods_per_day + 1)
        ],
    })
    assert compiled["working_days"] == working_days
    assert {tuple((row["day"], row["period"])) for row in compiled["periods"]} == {
        (day, period)
        for day in working_days
        for period in range(1, periods_per_day + 1)
    }


@pytest.mark.no_db
def test_bell_times_accepts_independent_shift_grids():
    compiled = _validate_policy_parameters("BELL_TIMES", {
        "shift_calendars": {
            "morning": {
                "working_days": ["MON", "WED"],
                "daily_periods": 3,
                "periods": [
                    {"day": day, "period": period}
                    for day, count in [("MON", 3), ("WED", 2)]
                    for period in range(1, count + 1)
                ],
            },
            "Evening": {
                "working_days": ["TUE"],
                "daily_periods": 1,
                "periods": [{"day": "TUE", "period": 1}],
            },
        },
    })

    assert set(compiled["shift_calendars"]) == {"MORNING", "EVENING"}
    assert compiled["shift_calendars"]["MORNING"]["working_days"] == ["MON", "WED"]
    assert compiled["shift_calendars"]["EVENING"]["periods"] == [{"day": "TUE", "period": 1}]


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("periods", "daily_periods", "message"),
    [
        ([{"day": "MON", "period": 1}, {"day": "MON", "period": 3}], 3, "contiguous"),
        ([{"day": "MON", "period": 1}], 2, "largest configured"),
    ],
)
def test_bell_times_rejects_holes_or_wrong_maximum(periods, daily_periods, message):
    with pytest.raises(IncompleteAcademicPolicy, match=message):
        _validate_policy_parameters("BELL_TIMES", {
            "shift_calendars": {"MORNING": {
                "working_days": ["MON"],
                "daily_periods": daily_periods,
                "periods": periods,
            }},
        })


@pytest.mark.no_db
def test_bell_times_rejects_duplicate_shift_keys_after_normalization():
    grid = {"working_days": ["MON"], "daily_periods": 1, "periods": [{"day": "MON", "period": 1}]}
    with pytest.raises(IncompleteAcademicPolicy, match="unique"):
        _validate_policy_parameters("BELL_TIMES", {
            "shift_calendars": {"morning": grid, " MORNING ": grid},
        })


@pytest.mark.no_db
def test_sat_p8_requires_coordinate_in_every_compiled_shift_calendar():
    policies = {
        "SAT_P8": {"parameters": {"blocked": True, "day": "SAT", "period": 8}},
        "BELL_TIMES": {"parameters": {"shift_calendars": {
            "DAY": {"periods": [{"day": "SAT", "period": period} for period in range(1, 9)]},
            "EVENING": {"periods": [{"day": "MON", "period": 1}]},
        }}},
    }

    with pytest.raises(IncompleteAcademicPolicy, match="EVENING.*cannot target"):
        _validate_sat_p8_calendar_binding(policies)


@pytest.mark.no_db
def test_sat_p8_accepts_matching_legacy_bell_calendar_and_nonapplicable_record():
    _validate_sat_p8_calendar_binding({
        "SAT_P8": {"parameters": {"blocked": False, "day": "SAT", "period": 8}},
        "BELL_TIMES": {"parameters": {
            "working_days": ["SAT"],
            "daily_periods": 8,
            "periods": [{"day": "SAT", "period": period} for period in range(1, 9)],
        }},
    })
    _validate_sat_p8_calendar_binding({
        "SAT_P8": {"parameters": {
            "applicable": False,
            "not_applicable_reason": "No Saturday teaching in this approved scope.",
        }},
        "BELL_TIMES": {"parameters": {"shift_calendars": {}}},
    })


@pytest.mark.no_db
def test_bell_times_conflict_check_resolves_candidate_section_shift():
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot

    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=7,
        academic_year_id=2026,
        as_of=date.today(),
        policies={"BELL_TIMES": {"parameters": {
            "shift_calendars": {
                "MORNING": {"periods": [{"day": "MON", "period": 1}]},
                "EVENING": {"periods": [{"day": "TUE", "period": 1}]},
            },
        }}},
        policy_sha256="test-digest",
    )
    common = {
        "institution_id": 7, "academic_year_id": 2026, "period": 1,
        "subject": "SUBJECT", "faculty": "FACULTY", "room": "ROOM",
    }
    rows = [
        {**common, "section": "M", "section_id": 1, "day": "MON"},
        {**common, "section": "E", "section_id": 2, "day": "MON"},
    ]

    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(rows, context={
        "approved_policy_snapshot": snapshot,
        "section_shift_codes_by_name": {"M": "MORNING", "E": "EVENING"},
    })

    assert matrix["rules"]["P02-BELL-TIMES"]["status"] == "FAIL"
    assert matrix["rules"]["P02-BELL-TIMES"]["violations_count"] == 1
    assert "shift EVENING" in matrix["rules"]["P02-BELL-TIMES"]["details"][0]


@pytest.mark.no_db
@pytest.mark.parametrize("mutate", ["duplicate", "out_of_range"])
def test_bell_times_still_rejects_duplicate_or_out_of_range_grid_coordinates(mutate):
    periods = [{"day": "SUN", "period": period} for period in range(1, 10)]
    if mutate == "duplicate":
        periods[-1] = {"day": "SUN", "period": 8}
    else:
        periods[-1] = {"day": "SUN", "period": 17}
    with pytest.raises(IncompleteAcademicPolicy):
        _validate_policy_parameters("BELL_TIMES", {
            "working_days": ["SUN"],
            "daily_periods": 9,
            "periods": periods,
        })


@pytest.mark.no_db
def test_compiled_exception_records_are_digest_bound_but_not_executable():
    # Exceptions are retained by the compiler in each topic record. Their
    # rule-specific bypass semantics are intentionally not inferred here.
    from app.services.academic_policy_compiler import _digest
    baseline = {"policy": {"version_id": 1, "exceptions": []}}
    exception = {"policy": {"version_id": 1, "exceptions": [{"exception_id": "EX-1", "reason": "synthetic"}]}}
    assert _digest(baseline) != _digest(exception)


@pytest.mark.no_db
def test_sat_p8_is_independently_reported_even_without_approved_policy():
    row = {"day": "SAT", "period": 8, "section": "II SYNTH-A", "section_id": 1,
           "institution_id": 1, "academic_year_id": 1, "subject_code": "THEORY101",
           "subject_type": "L", "faculty": "Synthetic Faculty", "room": "SYNTH-R",
           "room_capacity": 80, "student_count": 20}
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix([row])
    assert matrix["rules"]["R-07"]["status"] == "NOT_EVALUATED"
    assert matrix["rules"]["P02-SAT-P8"]["status"] == "NOT_EVALUATED"


@pytest.mark.no_db
def test_soft_rules_do_not_claim_pass_without_independent_metrics():
    row = {
        "day": "MON", "period": 3, "section": "II SYNTH-A", "section_id": 1,
        "institution_id": 1, "academic_year_id": 1, "subject_code": "THEORY101",
        "subject_type": "L", "faculty": "Synthetic Faculty", "room": "SYNTH-R",
        "room_capacity": 80, "student_count": 20,
    }

    matrix = ConflictChecker().generate_constraint_satisfaction_matrix([row])
    soft_rules = [f"SC-{index:02d}" for index in range(1, 13)]
    assert all(matrix["rules"][code]["status"] == "NOT_EVALUATED" for code in soft_rules)
    assert all(matrix["rules"][code]["evidence"] for code in soft_rules)
    assert matrix["rules"]["SC-05"]["raw_metrics"]["measurement_status"] == "measured"
    assert matrix["rules"]["SC-10"]["raw_metrics"]["measurement_status"] == "unavailable"
    assert matrix["rules"]["SC-12"]["raw_metrics"]["values"]["section_days_with_quiet_period"] is None
    assert matrix["soft_rules_summary"]["passed"] == 0
    assert matrix["soft_rules_summary"]["not_evaluated"] == len(soft_rules)


@pytest.mark.no_db
def test_hc14_counts_solver_recognized_22lb_library_component():
    """HC-14 must count the same canonical Library code CP-SAT schedules."""
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot

    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=1,
        as_of=date.today(),
        policies={
            "LIBRARY": {
                "parameters": {
                    "required_periods_by_section": {"1": 1},
                    "allowed_days": ["WED"],
                    "allowed_periods": [3, 4, 5],
                }
            }
        },
        policy_sha256="synthetic-policy-digest",
    )
    row = {
        "day": "WED", "period": 3, "section": "II SYNTH-A", "section_id": 1,
        "institution_id": 1, "academic_year_id": 1, "subject_code": "22LB101",
        "subject_type": "L", "faculty": "Synthetic Faculty", "room": "SYNTH-R",
        "room_capacity": 80, "student_count": 20,
    }

    from solver.legacy_compat import legacy_policy_scope
    with legacy_policy_scope({"enable_legacy_vfstr_subject_aliases": True}):
        matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
            [row], context={"approved_policy_snapshot": snapshot}
        )
        assert matrix["rules"]["HC-14"]["status"] == "PASS", matrix["rules"]["HC-14"]
        from app.services.academic_policy_solver_bridge import annotate_solver_subjects
        from backend.solver.csat_solver import CPSATSolver

        solver_subject = {
            "section_id": 1, "subject_id": 22, "subject_code": "22LB101",
            "subject_type": "L", "total_slots_needed": 1,
        }
        annotate_solver_subjects([solver_subject], snapshot)
        assert solver_subject["policy_library_allowed_days"] == ["WED"]
        assert CPSATSolver.is_library_subject("22LB101", "L")


@pytest.mark.no_db
def test_soft_objective_raw_metrics_measure_candidate_but_do_not_assign_policy_status():
    rows = [
        {"day": "MON", "period": 1, "section_id": 1, "section": "II SYNTH-A",
         "subject_id": 10, "subject_code": "THEORY101", "subject_type": "L",
         "faculty": "Faculty A", "room": "R-A", "room_capacity": 80, "student_count": 20,
         "campus_block": "A"},
        {"day": "MON", "period": 2, "section_id": 1, "section": "II SYNTH-A",
         "subject_id": 10, "subject_code": "THEORY101", "subject_type": "L",
         "faculty": "Faculty A", "room": "R-A", "room_capacity": 80, "student_count": 20,
         "campus_block": "A"},
        {"day": "MON", "period": 4, "section_id": 1, "section": "II SYNTH-A",
         "subject_id": 10, "subject_code": "THEORY101", "subject_type": "L",
         "faculty": "Faculty A", "room": "R-A", "room_capacity": 80, "student_count": 20,
         "campus_block": "A"},
        {"day": "MON", "period": 5, "section_id": 1, "section": "II SYNTH-A",
         "subject_id": 11, "subject_code": "THEORY102", "subject_type": "L",
         "faculty": "Faculty A", "room": "R-B", "room_capacity": 40, "student_count": 20,
         "campus_block": "B"},
        {"day": "MON", "period": 6, "section_id": 1, "section": "II SYNTH-A",
         "subject_id": 12, "subject_code": "TUT101", "subject_type": "T",
         "faculty": "Faculty B", "room": "R-B", "room_capacity": 40, "student_count": 20,
         "campus_block": "B"},
        {"day": "TUE", "period": 8, "section_id": 1, "section": "II SYNTH-A",
         "subject_id": 13, "subject_code": "GPU101", "subject_type": "P",
         "faculty": "Faculty B", "room": "GPU-A", "room_type": "gpu_lab", "gpu_required": True,
         "room_gpu_capable": True, "room_capacity": 24, "student_count": 20},
    ]

    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        rows,
        context={
            "soft_objective_policy": {
                "quiet_period": 8,
                "tutorial_bookend_periods": [1, 6],
                "theory_preferred_periods": [1, 2, 3, 4],
                "active_preferred_periods": [1, 2, 3, 4, 5, 6, 7, 8],
            }
        },
    )
    assert all(matrix["rules"][f"SC-{index:02d}"]["status"] == "NOT_EVALUATED" for index in range(1, 13))
    assert matrix["rules"]["SC-01"]["raw_metrics"]["values"]["total_contact_periods"] == 6
    assert matrix["rules"]["SC-02"]["raw_metrics"]["values"]["max_contact_periods_per_faculty_day"] == 4
    assert matrix["rules"]["SC-04"]["raw_metrics"]["values"]["extra_same_day_theory_sessions"] == 1
    assert matrix["rules"]["SC-05"]["raw_metrics"]["values"]["total_unused_seats"] == 224
    assert matrix["rules"]["SC-06"]["raw_metrics"]["values"]["explicitly_gpu_capable_assignments"] == 1
    assert matrix["rules"]["SC-07"]["raw_metrics"]["values"]["adjacent_period_block_transitions"] == 1
    assert matrix["rules"]["SC-08"]["raw_metrics"]["values"]["practical_assigned_periods"] == 1
    assert matrix["rules"]["SC-09"]["raw_metrics"]["values"]["periods_outside_configured_time_bands"] == 1
    assert matrix["rules"]["SC-10"]["raw_metrics"]["values"]["tutorials_at_configured_bookends"] == 1
    assert matrix["rules"]["SC-11"]["raw_metrics"]["values"]["internal_idle_periods"] == 1
    assert matrix["rules"]["SC-12"]["raw_metrics"]["values"]["section_days_with_quiet_period"] == 1


@pytest.mark.no_db
@pytest.mark.parametrize(
    "legacy_audit_results",
    [
        {
            "audit_faculty_daily_hours_cap": {"violations_count": 0},
            "audit_subject_daily_limit_989": {"multi_lecture_violations_count": 0},
            "audit_block_transit": {"student_midday_crossings": 0},
            "audit_diurnal_pedagogical_shift": {"misaligned_assignments": 0},
            "audit_schedule_compactness": {"idle_gaps_count": 0},
        },
        {
            "audit_faculty_daily_hours_cap": {"violations_count": 4},
            "audit_subject_daily_limit_989": {"multi_lecture_violations_count": 2},
            "audit_block_transit": {"student_midday_crossings": 3},
            "audit_diurnal_pedagogical_shift": {"misaligned_assignments": 5},
            "audit_schedule_compactness": {"idle_gaps_count": 6},
        },
    ],
)
def test_legacy_soft_audit_counts_never_create_sc_pass_or_fail_without_approved_targets(
    monkeypatch, legacy_audit_results,
):
    from backend.solver.conflict_checker import ConstraintRules

    for method_name, metrics in legacy_audit_results.items():
        monkeypatch.setattr(
            ConstraintRules, method_name, lambda _rows, result=metrics: result,
            raising=False,
        )
    row = {
        "day": "MON", "period": 3, "section": "II SYNTH-A", "section_id": 1,
        "institution_id": 1, "academic_year_id": 1, "subject_code": "THEORY101",
        "subject_type": "L", "faculty": "Synthetic Faculty", "room": "SYNTH-R",
        "room_capacity": 80, "student_count": 20, "campus_block": "A",
    }

    matrix = ConflictChecker().generate_constraint_satisfaction_matrix([row])
    for index in range(1, 13):
        rule = matrix["rules"][f"SC-{index:02d}"]
        assert rule["status"] not in {"PASS", "FAIL"}
        if index != 1:
            assert rule["status"] == "NOT_EVALUATED"


@pytest.mark.no_db
@pytest.mark.parametrize(
    "metrics",
    [
        ({},),
        ({"overloaded_faculty_count": None, "audited_faculty_count": 1,
          "compliance_pct": 100.0}),
        ({"overloaded_faculty_count": 0, "audited_faculty_count": 0,
          "compliance_pct": 100.0}),
        ({"overloaded_faculty_count": 0, "audited_faculty_count": 1,
          "compliance_pct": 100.0}),
        ({"overloaded_faculty_count": 1, "audited_faculty_count": 1,
          "compliance_pct": 0.0}),
    ],
)
def test_sc01_evaluates_explicit_faculty_id_relief_profile(monkeypatch, metrics):
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
    from backend.solver.conflict_checker import ConstraintRules
    from app.services.academic_policy_solver_bridge import relief_manifest_sha256
    relief_manifest = [{"faculty_id": 10, "cadre": "SYNTHETIC", "relief_periods": 0}]

    # This unit fixture checks matrix mapping only; approval history is covered
    # by the P02 compiler and routed policy acceptance tests.
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=1,
        as_of=date.today(),
        policies={"RELIEF": {"parameters": {
            "unit": "weekly_contact_periods", "coverage_scope": "all_solver_eligible_faculty",
            "faculty_count": 1, "faculty_manifest_sha256": relief_manifest_sha256(relief_manifest),
            "limits_by_cadre": {"SYNTHETIC": {"weekly_limit": 5}},
            "source_ref": "synthetic://relief/manifest-v1",
        }}},
        policy_sha256="synthetic-test-digest",
    )
    monkeypatch.setattr(
        ConstraintRules,
        "audit_faculty_workload_balance",
        lambda _rows: metrics,
        raising=False,
    )
    row = {
        "day": "MON", "period": 3, "section": "II SYNTH-A", "section_id": 1,
        "institution_id": 1, "academic_year_id": 1, "subject_code": "THEORY101",
        "subject_type": "L", "faculty": "Synthetic Faculty", "faculty_id": 10, "room": "SYNTH-R",
        "room_capacity": 80, "student_count": 20,
    }

    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        [row], context={"approved_policy_snapshot": snapshot, "relief_source_manifest": relief_manifest},
    )
    assert matrix["rules"]["SC-01"]["status"] == "PASS"
    assert matrix["rules"]["SC-01"]["violations_count"] == 0
    assert matrix["rules"]["SC-01"]["evaluated_items_count"] == 1
    assert "manifest-bound faculty limits" in matrix["rules"]["SC-01"]["evidence"]


@pytest.mark.no_db
def test_sc01_fails_when_explicit_net_relief_limit_is_exceeded():
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
    from app.services.academic_policy_solver_bridge import relief_manifest_sha256
    relief_manifest = [{"faculty_id": 10, "cadre": "SYNTHETIC", "relief_periods": 0}]
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1, academic_year_id=1, as_of=date.today(),
        policies={"RELIEF": {"parameters": {
            "unit": "weekly_contact_periods", "coverage_scope": "all_solver_eligible_faculty",
            "faculty_count": 1, "faculty_manifest_sha256": relief_manifest_sha256(relief_manifest),
            "limits_by_cadre": {"SYNTHETIC": {"weekly_limit": 1}},
            "source_ref": "synthetic://relief/manifest-v1",
        }}}, policy_sha256="synthetic-test-digest",
    )
    rows = [{
        "day": "MON", "period": period, "section": "II SYNTH-A", "section_id": 1,
        "institution_id": 1, "academic_year_id": 1, "subject_code": f"THEORY{period}",
        "subject_type": "L", "faculty": "Synthetic Faculty", "faculty_id": 10,
        "room": "SYNTH-R", "room_capacity": 80, "student_count": 20,
    } for period in (1, 2)]
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        rows, context={"approved_policy_snapshot": snapshot, "relief_source_manifest": relief_manifest},
    )
    assert matrix["rules"]["SC-01"]["status"] == "FAIL"
    assert matrix["rules"]["SC-01"]["violations_count"] == 1


@pytest.mark.no_db
def test_independent_year_three_sl_window_passes_and_fails_exact_coordinates():
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
    from datetime import date
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1, academic_year_id=1, as_of=date.today(),
        policies={"YEAR3_SL": {"parameters": {
            "applicable": True, "allowed_slots": [{"day": "MON", "period": 6}],
        }}}, policy_sha256="synthetic-test-digest",
    )
    base = {
        "section": "III SYNTH-A", "section_id": 30, "institution_id": 1,
        "academic_year_id": 1, "subject_code": "22SL401", "subject_type": "SL",
        "faculty": "Synthetic Faculty", "faculty_id": 10, "room": "SYNTH-R",
        "room_capacity": 80, "student_count": 20,
    }
    valid = ConflictChecker().generate_constraint_satisfaction_matrix(
        [{**base, "day": "MON", "period": 6}],
        context={"approved_policy_snapshot": snapshot, "section_years_by_id": {30: 3}},
    )
    invalid = ConflictChecker().generate_constraint_satisfaction_matrix(
        [{**base, "day": "MON", "period": 5}],
        context={"approved_policy_snapshot": snapshot, "section_years_by_id": {30: 3}},
    )
    assert valid["rules"]["P02-YEAR3_SL"]["status"] == "PASS"
    assert invalid["rules"]["P02-YEAR3_SL"]["status"] == "FAIL"


@pytest.mark.no_db
def test_independent_year_four_sl_split_window_rejects_out_of_window_row():
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
    from datetime import date
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1, academic_year_id=1, as_of=date.today(),
        policies={"YEAR4_SL": {"parameters": {
            "applicable": True,
            "allowed_slots": [
                {"day": day, "period": period}
                for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
                for period in (1, 2)
            ],
        }}}, policy_sha256="synthetic-test-digest",
    )
    row = {
        "day": "SAT", "period": 1, "section": "IV SYNTH-A", "section_id": 40,
        "institution_id": 1, "academic_year_id": 1, "subject_code": "SL_EL",
        "subject_type": "SL_EL", "faculty": "Synthetic Faculty", "faculty_id": 10,
        "room": "SYNTH-R", "room_capacity": 80, "student_count": 20,
    }
    valid = ConflictChecker().generate_constraint_satisfaction_matrix(
        [row], context={"approved_policy_snapshot": snapshot, "section_years_by_id": {40: 4}},
    )
    invalid = ConflictChecker().generate_constraint_satisfaction_matrix(
        [{**row, "day": "SAT", "period": 6}],
        context={"approved_policy_snapshot": snapshot, "section_years_by_id": {40: 4}},
    )
    assert valid["rules"]["P02-YEAR4_SL"]["status"] == "PASS"
    assert invalid["rules"]["P02-YEAR4_SL"]["status"] == "FAIL"


@pytest.mark.no_db
def test_independent_credit_weekly_period_reconciliation_checks_candidate_count():
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
    from app.services.academic_policy_solver_bridge import credits_manifest_sha256
    from datetime import date
    source_manifest = [{"section_id": 1, "subject_code": "SYNTH101", "component_type": "L", "weekly_periods": 2}]
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1, academic_year_id=1, as_of=date.today(),
        policies={"CREDITS": {"parameters": {
            "unit": "weekly_periods", "coverage_scope": "all_selected_components",
            "component_count": 1, "component_manifest_sha256": credits_manifest_sha256(source_manifest),
            "source_ref": "synthetic://credits/manifest-v1",
        }}}, policy_sha256="synthetic-test-digest",
    )
    base = {
        "section": "II SYNTH-A", "section_id": 1, "institution_id": 1,
        "academic_year_id": 1, "subject_code": "SYNTH101(L)", "subject_type": "L",
        "faculty": "Synthetic Faculty", "faculty_id": 10, "room": "SYNTH-R",
        "room_capacity": 80, "student_count": 20,
    }
    valid = ConflictChecker().generate_constraint_satisfaction_matrix(
        [{**base, "day": "MON", "period": period} for period in (1, 2)],
        context={"approved_policy_snapshot": snapshot, "credits_source_manifest": source_manifest},
    )
    invalid = ConflictChecker().generate_constraint_satisfaction_matrix(
        [{**base, "day": "MON", "period": 1}],
        context={"approved_policy_snapshot": snapshot, "credits_source_manifest": source_manifest},
    )
    assert valid["rules"]["P02-CREDITS"]["status"] == "PASS"
    assert invalid["rules"]["P02-CREDITS"]["status"] == "FAIL"

    not_applicable = ApprovedAcademicPolicySnapshot(
        institution_id=1, academic_year_id=1, as_of=date.today(),
        policies={"CREDITS": {"parameters": {
            "applicable": False,
            "not_applicable_reason": "Synthetic scope has explicit period demand.",
        }}}, policy_sha256="synthetic-test-digest",
    )
    na_matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        [{**base, "day": "MON", "period": 1}],
        context={"approved_policy_snapshot": not_applicable},
    )
    assert na_matrix["rules"]["P02-CREDITS"]["status"] == "NOT_APPLICABLE"
    assert na_matrix["rules"]["P02-CREDITS"]["violations_count"] == 0


@pytest.mark.no_db
def test_independent_credit_reconciliation_reuses_exact_idp_to_lecture_alias_only(monkeypatch):
    monkeypatch.setenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", "true")
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
    from app.services.academic_policy_solver_bridge import credits_manifest_sha256
    from solver.demand_ledger import VFSTR_LEGACY_COMPONENT_ALIASES
    from datetime import date

    manifest = [{"section_id": 1, "subject_code": "22AM302", "component_type": "L", "weekly_periods": 2}]
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1, academic_year_id=1, as_of=date.today(),
        policies={"CREDITS": {"parameters": {
            "unit": "weekly_periods", "coverage_scope": "all_selected_components",
            "component_count": 1, "component_manifest_sha256": credits_manifest_sha256(manifest),
            "source_ref": "synthetic://credits/22am302-v1",
        }}}, policy_sha256="synthetic-test-digest",
    )
    base = {
        "section": "III SYNTH-A", "section_id": 1, "institution_id": 1,
        "academic_year_id": 1, "subject_code": "22AM302", "subject_type": "IDP",
        "faculty": "Synthetic Faculty", "faculty_id": 10, "room": "SYNTH-R",
        "room_capacity": 80, "student_count": 20, "day": "MON",
    }
    exact = ConflictChecker().generate_constraint_satisfaction_matrix(
        [{**base, "period": period} for period in (1, 2)],
        context={
            "approved_policy_snapshot": snapshot,
            "credits_source_manifest": manifest,
            "legacy_component_aliases": VFSTR_LEGACY_COMPONENT_ALIASES,
        },
    )
    near_miss = ConflictChecker().generate_constraint_satisfaction_matrix(
        [{**base, "subject_code": "22AM303", "period": period} for period in (1, 2)],
        context={
            "approved_policy_snapshot": snapshot,
            "credits_source_manifest": manifest,
            "legacy_component_aliases": VFSTR_LEGACY_COMPONENT_ALIASES,
        },
    )
    assert exact["rules"]["P02-CREDITS"]["status"] == "PASS"
    assert len(exact["rules"]["P02-CREDITS"]["identity_alias_matches"]) == 2
    assert near_miss["rules"]["P02-CREDITS"]["status"] == "FAIL"
    assert near_miss["rules"]["P02-CREDITS"]["violations_count"] == 3


@pytest.mark.no_db
def test_relief_manifest_round_trips_from_immutable_policy_execution_snapshot():
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
    from app.services.academic_policy_solver_bridge import (
        build_policy_execution_inputs_snapshot,
        build_relief_faculty_manifest,
        policy_topic_execution_coverage,
        relief_faculty_map_from_policy_execution_snapshot,
        relief_manifest_sha256,
    )

    approved_digest = "approved-policy-snapshot-v1"
    manifest = [{"faculty_id": 10, "cadre": "SYNTHETIC", "relief_periods": 2}]
    source = build_policy_execution_inputs_snapshot(
        approved_policy_sha256=approved_digest,
        relief_source_manifest=manifest,
    )
    eligible = relief_faculty_map_from_policy_execution_snapshot(
        source, approved_policy_sha256=approved_digest,
    )
    assert build_relief_faculty_manifest(eligible) == manifest
    assert relief_faculty_map_from_policy_execution_snapshot(
        source, approved_policy_sha256="different-approved-policy",
    ) == {}

    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1, academic_year_id=1, as_of=date.today(),
        policies={"RELIEF": {"parameters": {
            "unit": "weekly_contact_periods", "coverage_scope": "all_solver_eligible_faculty",
            "faculty_count": 1, "faculty_manifest_sha256": relief_manifest_sha256(manifest),
            "limits_by_cadre": {"SYNTHETIC": {"weekly_limit": 8}},
            "source_ref": "synthetic://relief/source-manifest",
        }}}, policy_sha256=approved_digest,
    )
    coverage = policy_topic_execution_coverage(
        snapshot, section_ids={1}, section_subjects=[], calendar_coordinates=set(),
        eligible_faculty_by_id=eligible, total_active_sections=1,
    )
    relief = next(item for item in coverage["topics"] if item["topic"] == "RELIEF")
    assert relief["solver"] == "CONNECTED"
    assert relief["independent"] == "CONNECTED"
    assert not any(item["topic"] == "RELIEF" for item in coverage["blockers"])

    with pytest.raises(ValueError, match="snapshot digest is invalid"):
        relief_faculty_map_from_policy_execution_snapshot(
            {**source, "relief_manifest_sha256": "F" * 64},
            approved_policy_sha256=approved_digest,
        )


@pytest.mark.no_db
def test_sc01_respects_explicit_relief_not_applicable_decision():
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot

    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=1,
        as_of=date.today(),
        policies={"RELIEF": {"parameters": {
            "applicable": False,
            "not_applicable_reason": "Synthetic scope has no workload authority supplied.",
        }}},
        policy_sha256="synthetic-test-digest",
    )
    row = {
        "day": "MON", "period": 3, "section": "II SYNTH-A", "section_id": 1,
        "institution_id": 1, "academic_year_id": 1, "subject_code": "THEORY101",
        "subject_type": "L", "faculty": "Synthetic Faculty", "room": "SYNTH-R",
        "room_capacity": 80, "student_count": 20,
    }
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        [row], context={"approved_policy_snapshot": snapshot},
    )
    assert matrix["rules"]["SC-01"]["status"] == "NOT_APPLICABLE"
    assert "Synthetic scope has no workload authority supplied" in matrix["rules"]["SC-01"]["evidence"]

