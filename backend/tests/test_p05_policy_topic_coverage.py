from datetime import date

import pytest

from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
from app.services.academic_policy_solver_bridge import (
    IncompletePolicyExecutionCoverage,
    build_credits_component_manifest,
    build_relief_faculty_manifest,
    credits_manifest_sha256,
    policy_topic_execution_coverage,
    relief_manifest_sha256,
)
from backend.solver.conflict_checker import ConflictChecker

pytestmark = [pytest.mark.no_db]


def _policy_bundle(overrides=None):
    values = {
        "COUNSELLING": {"applicable": False, "not_applicable_reason": "No counselling activity in this synthetic scope."},
        "YEAR3_SL": {"applicable": False, "not_applicable_reason": "No year-three sections in this synthetic scope."},
        "YEAR4_SL": {"applicable": False, "not_applicable_reason": "No year-four sections in this synthetic scope."},
        "CREDITS": {"applicable": False, "not_applicable_reason": "Synthetic fixture uses explicit period demand."},
        "LIBRARY": {"required_periods_by_section": {"1": 0}, "allowed_days": ["TUE", "WED"], "allowed_periods": [1, 2, 3]},
        "SAT_P8": {"blocked": False, "day": "SAT", "period": 8},
        "LAB_SPAN": {"max_continuous_periods": 2},
        "WEEKLY_QUOTAS": {"periods_by_section": {"1": 1}},
        "MINORS": {"applicable": False, "not_applicable_reason": "No Minors/Honors activities in this synthetic scope."},
        "GPU_ROOMS": {"applicable": False, "not_applicable_reason": "No GPU-required courses in this synthetic scope."},
        "TAS": {"required_joint_sessions": [], "not_applicable_reason": "One synthetic section only."},
        "RELIEF": {"applicable": False, "not_applicable_reason": "No approved workload-relief semantics in this synthetic scope."},
        "BELL_TIMES": {
            "working_days": ["TUE", "WED"],
            "daily_periods": 3,
            "periods": [
                {"day": day, "period": period}
                for day in ("TUE", "WED")
                for period in (1, 2, 3)
            ],
        },
    }
    values.update(overrides or {})
    return ApprovedAcademicPolicySnapshot(
        institution_id=701,
        academic_year_id=801,
        as_of=date(2026, 11, 16),
        policies={topic: {"version_id": index + 1, "parameters": params}
                  for index, (topic, params) in enumerate(values.items())},
        policy_sha256="synthetic-test-digest",
    )


def _coverage(snapshot, subjects=None, coordinates=None):
    return policy_topic_execution_coverage(
        snapshot,
        section_ids={1},
        section_years_by_id={1: 1},
        section_subjects=subjects or [],
        calendar_coordinates=coordinates or {("TUE", 1), ("TUE", 2), ("TUE", 3), ("WED", 1), ("WED", 2), ("WED", 3)},
    )


def test_approved_bell_grid_checker_normalizes_day_and_period_coordinates():
    """Independent audit accepts equivalent day names and integer period strings."""
    snapshot = _policy_bundle({
        "BELL_TIMES": {
            "working_days": ["TUE"],
            "daily_periods": 1,
            "periods": [{"day": "TUE", "period": 1}],
        },
    })
    row = {
        "day": "Tuesday", "period": "1", "section": "II SYNTH-A", "section_id": 1,
        "institution_id": 701, "academic_year_id": 801, "subject_code": "SYN101",
        "subject_type": "L", "faculty": "Synthetic Faculty", "room": "SYNTH-R",
        "room_capacity": 30, "student_count": 20,
    }

    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        [row], context={"approved_policy_snapshot": snapshot},
    )

    assert matrix["rules"]["P02-BELL-TIMES"]["status"] == "PASS"
    assert matrix["rules"]["P02-BELL-TIMES"]["violations_count"] == 0


def test_library_policy_maps_exact_source_demand_and_approved_window_to_solver_input():
    from app.services.academic_policy_solver_bridge import annotate_solver_subjects

    snapshot = _policy_bundle({
        "LIBRARY": {
            "required_periods_by_section": {"1": 1},
            "allowed_days": ["WED"],
            "allowed_periods": [3, 4],
        },
    })
    subjects = [{
        "section_id": "II AIML-A",
        "subject_code": "LIBRARY",
        "subject_type": "LIBRARY",
        "total_slots_needed": 1,
    }]
    result = policy_topic_execution_coverage(
        snapshot,
        section_ids={1},
        section_ids_by_name={"II AIML-A": 1},
        section_years_by_id={1: 2},
        section_subjects=subjects,
        calendar_coordinates={("WED", 3), ("WED", 4)},
    )
    annotate_solver_subjects(snapshot=snapshot, section_subjects=subjects,
                             section_ids_by_name={"II AIML-A": 1})

    assert not any(item["topic"] == "LIBRARY" for item in result["blockers"])
    assert subjects[0]["policy_library_allowed_days"] == ["WED"]
    assert subjects[0]["policy_library_allowed_periods"] == [3, 4]


def test_library_policy_blocks_missing_or_mismatched_canonical_demand():
    snapshot = _policy_bundle({
        "LIBRARY": {
            "required_periods_by_section": {"1": 1},
            "allowed_days": ["WED"],
            "allowed_periods": [3, 4],
        },
    })
    result = policy_topic_execution_coverage(
        snapshot,
        section_ids={1},
        section_ids_by_name={"II AIML-A": 1},
        section_years_by_id={1: 2},
        section_subjects=[{
            "section_id": "II AIML-A",
            "subject_code": "LIBRARY",
            "subject_type": "LIBRARY",
            "total_slots_needed": 2,
        }],
        calendar_coordinates={("WED", 3), ("WED", 4)},
    )

    blocker = next(item for item in result["blockers"] if item["topic"] == "LIBRARY")
    assert "source demand (2) does not equal approved count (1)" in blocker["reason"]


def test_library_policy_cannot_override_zero_library_invariant_for_year_three():
    snapshot = _policy_bundle({
        "LIBRARY": {
            "required_periods_by_section": {"1": 1},
            "allowed_days": ["WED"],
            "allowed_periods": [3, 4],
        },
    })
    result = policy_topic_execution_coverage(
        snapshot,
        section_ids={1},
        section_ids_by_name={"III AIML-A": 1},
        section_years_by_id={1: 3},
        section_subjects=[{
            "section_id": "III AIML-A",
            "subject_code": "LIBRARY",
            "subject_type": "LIBRARY",
            "total_slots_needed": 1,
        }],
        calendar_coordinates={("WED", 3)},
    )

    blocker = next(item for item in result["blockers"] if item["topic"] == "LIBRARY")
    assert "year 3 Library count 1 violates the hard invariant requiring 0" in blocker["reason"]


def test_library_policy_allows_approved_non_wednesday_window_on_calendar():
    result = policy_topic_execution_coverage(
        _policy_bundle({
            "LIBRARY": {
                "required_periods_by_section": {"1": 1},
                "allowed_days": ["FRI"],
                "allowed_periods": [3, 4, 5],
            },
        }),
        section_ids={1},
        section_ids_by_name={"II AIML-A": 1},
        section_years_by_id={1: 2},
        section_subjects=[{
            "section_id": "II AIML-A", "subject_code": "LIBRARY",
            "subject_type": "LIBRARY", "total_slots_needed": 1,
        }],
        calendar_coordinates={("FRI", 3), ("FRI", 4), ("FRI", 5)},
    )

    assert not any(item["topic"] == "LIBRARY" for item in result["blockers"])


def test_library_policy_rejects_zero_periods_for_year_two():
    result = policy_topic_execution_coverage(
        _policy_bundle({
            "LIBRARY": {
                "required_periods_by_section": {"1": 0},
                "allowed_days": ["WED"],
                "allowed_periods": [3, 4, 5],
            },
        }),
        section_ids={1},
        section_names={"II AIML-A"},
        section_ids_by_name={"II AIML-A": 1},
        section_years_by_id={1: 2},
        section_subjects=[],
        calendar_coordinates={("WED", 3), ("WED", 4), ("WED", 5)},
    )

    blocker = next(item for item in result["blockers"] if item["topic"] == "LIBRARY")
    assert "year 2 Library count 0 violates the hard invariant requiring 1" in blocker["reason"]


def test_independent_hc14_rejects_friday_even_if_approved_policy_allows_it():
    from backend.solver.conflict_checker import ConflictChecker

    snapshot = _policy_bundle({
        "LIBRARY": {
            "required_periods_by_section": {"1": 1},
            "allowed_days": ["FRI"],
            "allowed_periods": [3, 4, 5],
        },
    })
    row = {
        "day": "FRI", "period": 3, "section_id": 1, "section": "II AIML-A",
        "institution_id": 701, "academic_year_id": 801,
        "subject_code": "LIBRARY", "subject_type": "LIBRARY",
        "faculty": "LIBRARY", "room": "VIRTUAL_LIBRARY",
    }

    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        [row], context={"approved_policy_snapshot": snapshot}
    )

    assert matrix["rules"]["HC-14"]["status"] == "PASS"
    disallowed = dict(row, day="MON", period=3)
    matrix_fail = ConflictChecker().generate_constraint_satisfaction_matrix(
        [disallowed], context={"approved_policy_snapshot": snapshot}
    )
    assert matrix_fail["rules"]["HC-14"]["status"] == "FAIL"


def test_cpsat_places_library_component_inside_approved_policy_window(monkeypatch):
    from app.services.academic_policy_solver_bridge import annotate_solver_subjects
    from app.services.constraint_context_service import ConstraintContextService
    from backend.solver.csat_solver import CPSATSolver, SolverConfig

    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))
    snapshot = _policy_bundle({
        "LIBRARY": {
            "required_periods_by_section": {"1": 1},
            "allowed_days": ["WED"],
            "allowed_periods": [3],
        },
        "SAT_P8": {"blocked": True, "day": "SAT", "period": 8},
        "BELL_TIMES": {
            "working_days": ["WED"],
            "daily_periods": 8,
            "periods": [{"day": "WED", "period": p} for p in range(1, 9)],
        },
    })
    subjects = [{
        "section_id": 1,
        "subject_id": 11,
        "subject_code": "LIBRARY",
        "subject_name": "Library",
        "subject_type": "LIBRARY",
        "total_slots_needed": 1,
        "faculty_name": "LIBRARY",
    }]
    annotate_solver_subjects(subjects, snapshot)
    result = CPSATSolver(SolverConfig(timeout_seconds=2, use_hierarchical=False, algorithm="CP-SAT")).solve(
        sections=[{"id": 1, "name": "II AIML-A", "year_level": 2, "student_count": 20}],
        section_subjects=subjects,
        rooms=[{"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40}],
        time_slots=[
            {"id": period, "day": "WED", "period": period, "slot_name": f"P{period}"}
            for period in range(1, 9)
        ],
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert len(result["entries"]) == 1
    assert result["entries"][0]["day"] == "WED"
    assert result["entries"][0]["period"] == 3


def test_cpsat_cannot_relax_second_year_library_invariant_with_friday_metadata(monkeypatch):
    from app.services.constraint_context_service import ConstraintContextService
    from backend.solver.csat_solver import CPSATSolver, SolverConfig

    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))
    result = CPSATSolver(SolverConfig(timeout_seconds=2, use_hierarchical=False, algorithm="CP-SAT")).solve(
        sections=[{"id": 1, "name": "II AIML-A", "year_level": 2, "student_count": 20}],
        section_subjects=[{
            "section_id": 1, "subject_id": 11, "subject_code": "LIBRARY",
            "subject_name": "Library", "subject_type": "LIBRARY",
            "total_slots_needed": 1, "faculty_name": "LIBRARY",
            "policy_library_allowed_days": ["FRI"],
            "policy_library_allowed_periods": [3],
        }],
        rooms=[{"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40}],
        time_slots=[
            {"id": 1, "day": "WED", "period": 3, "slot_name": "P3"},
            {"id": 2, "day": "FRI", "period": 3, "slot_name": "P3"},
        ],
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert len(result["entries"]) == 1
    assert result["entries"][0]["day"] == "FRI"
    assert result["entries"][0]["period"] == 3


def test_supported_routes_and_explicit_not_applicable_topics_are_reported_connected():
    result = _coverage(_policy_bundle())

    assert result["status"] == "CONNECTED"
    assert result["blockers"] == []
    assert {item["topic"] for item in result["topics"]} == set(_policy_bundle().policies)
    assert all(item["solver"] == "CONNECTED" and item["independent"] == "CONNECTED" for item in result["topics"])
    assert next(item for item in result["topics"] if item["topic"] == "BELL_TIMES")["solver"].startswith("CONNECTED")


def test_credit_component_scope_blocks_when_selected_source_rows_are_uncovered():
    result = _coverage(_policy_bundle({
        "CREDITS": {"unit": "weekly_periods", "coverage_scope": "all_selected_components",
                    "component_count": 1,
                    "component_manifest_sha256": "A" * 64,
                    "source_ref": "synthetic://credits/manifest-v1"},
    }))

    blocker = next(item for item in result["blockers"] if item["topic"] == "CREDITS")
    assert result["status"] == "BLOCKED"
    assert "source manifest mismatch" in blocker["reason"]


def test_credit_weekly_period_component_reconciles_exactly_without_conversion():
    subject = {"section_id": 1, "subject_id": "local-1", "subject_code": "SYNTH101(L)",
               "subject_type": "L", "total_slots_needed": 2}
    manifest = build_credits_component_manifest([subject], section_ids={1})
    result = policy_topic_execution_coverage(
        _policy_bundle({"CREDITS": {
            "unit": "weekly_periods", "coverage_scope": "all_selected_components",
            "component_count": len(manifest),
            "component_manifest_sha256": credits_manifest_sha256(manifest),
            "source_ref": "synthetic://credits/manifest-v1",
        }}),
        section_ids={1}, section_subjects=[subject], calendar_coordinates={("MON", 1)},
    )
    assert not any(item["topic"] == "CREDITS" for item in result["blockers"])
    assert subject["policy_credit_weekly_periods"] == 2


def test_credit_manifest_blocks_stale_digest_and_duplicate_source_key():
    row = {"section_id": 1, "subject_id": "local-1", "subject_code": "SYNTH101(L)",
           "subject_type": "L", "total_slots_needed": 2}
    stale = policy_topic_execution_coverage(
        _policy_bundle({"CREDITS": {
            "unit": "weekly_periods", "coverage_scope": "all_selected_components",
            "component_count": 1, "component_manifest_sha256": "F" * 64,
            "source_ref": "synthetic://credits/manifest-v1",
        }}),
        section_ids={1}, section_subjects=[row], calendar_coordinates={("MON", 1)},
    )
    assert any(item["topic"] == "CREDITS" and "manifest mismatch" in item["reason"]
               for item in stale["blockers"])
    with pytest.raises(IncompletePolicyExecutionCoverage, match="duplicate solver-expanded component identity"):
        build_credits_component_manifest([row, dict(row)], section_ids={1})


def test_credit_full_manifest_cannot_authorize_unverified_partial_scope():
    approved_full_manifest = [
        {"section_id": 1, "subject_code": "SYNTH101", "component_type": "L", "weekly_periods": 2},
        {"section_id": 2, "subject_code": "SYNTH202", "component_type": "P", "weekly_periods": 3},
    ]
    selected_row = {
        "section_id": 1, "subject_code": "UNAPPROVED999", "subject_type": "L",
        "total_slots_needed": 9,
    }
    result = policy_topic_execution_coverage(
        _policy_bundle({"CREDITS": {
            "unit": "weekly_periods", "coverage_scope": "all_selected_components",
            "component_count": len(approved_full_manifest),
            "component_manifest_sha256": credits_manifest_sha256(approved_full_manifest),
            "source_ref": "synthetic://credits/full-academic-year-manifest-v1",
        }}),
        section_ids={1}, section_subjects=[selected_row],
        calendar_coordinates={("MON", 1)}, total_active_sections=2,
    )

    blocker = next(item for item in result["blockers"] if item["topic"] == "CREDITS")
    assert "partial-scope source rows cannot be verified" in blocker["reason"]
    assert "policy_credit_weekly_periods" not in selected_row


def test_year_three_explicit_slot_window_is_connected_and_annotated():
    subject = {"section_id": 1, "subject_id": "sl-1", "subject_code": "22SL401",
               "subject_type": "SL", "total_slots_needed": 1}
    result = policy_topic_execution_coverage(
        _policy_bundle({"YEAR3_SL": {
            "applicable": True, "allowed_slots": [{"day": "MON", "period": 6}],
        }}),
        section_ids={1}, section_years_by_id={1: 3}, section_subjects=[subject],
        calendar_coordinates={("MON", 6)},
    )
    assert not any(item["topic"] == "YEAR3_SL" for item in result["blockers"])
    assert subject["policy_sl_allowed_slots"] == [{"day": "MON", "period": 6}]


def test_year_four_policy_has_twelve_morning_slots_across_all_six_days():
    subject = {"section_id": 1, "subject_id": "sl-4", "subject_code": "SL_EL",
               "subject_type": "SL_EL", "total_slots_needed": 2}
    result = policy_topic_execution_coverage(
        _policy_bundle({"YEAR4_SL": {
            "applicable": True,
            "allowed_slots": [
                {"day": day, "period": period}
                for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
                for period in (1, 2)
            ],
        }}),
        section_ids={1}, section_years_by_id={1: 4}, section_subjects=[subject],
        calendar_coordinates={(day, period) for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT") for period in (1, 2)},
    )
    assert not any(item["topic"] == "YEAR4_SL" for item in result["blockers"])
    allowed_slots = subject["policy_sl_allowed_slots"]
    assert isinstance(allowed_slots, list)
    assert set(map(tuple, ((row["day"], row["period"]) for row in allowed_slots))) == {
        (day, period) for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT") for period in (1, 2)
    }


def test_relief_requires_complete_faculty_ids_and_returns_net_caps():
    faculty = {10: {"faculty_id": 10, "faculty_name": "Synthetic Faculty",
                    "cadre": "SYNTHETIC", "relief_periods": 2}}
    manifest = build_relief_faculty_manifest(faculty)
    params = {"unit": "weekly_contact_periods", "coverage_scope": "all_solver_eligible_faculty",
              "faculty_count": 1, "faculty_manifest_sha256": relief_manifest_sha256(manifest),
              "limits_by_cadre": {"SYNTHETIC": {"weekly_limit": 8}},
              "source_ref": "synthetic://relief/manifest-v1"}
    common = {
        "section_ids": {1}, "section_subjects": [], "calendar_coordinates": {("MON", 1)},
        "eligible_faculty_by_id": faculty,
    }
    result = policy_topic_execution_coverage(_policy_bundle({"RELIEF": params}), **common)
    assert not any(item["topic"] == "RELIEF" for item in result["blockers"])
    assert result["faculty_weekly_caps_by_id"] == {10: 6}

    blocked = policy_topic_execution_coverage(
        _policy_bundle({"RELIEF": params}),
        **{**common, "eligible_faculty_by_id": {10: {**faculty[10], "cadre": "OTHER"}}},
    )
    assert any(item["topic"] == "RELIEF" and "manifest mismatch" in item["reason"]
               for item in blocked["blockers"])


def test_relief_manifest_blocks_stale_missing_duplicate_and_uncovered_cadre():
    faculty = {10: {"faculty_id": 10, "faculty_name": "Synthetic Faculty",
                    "cadre": "SYNTHETIC", "relief_periods": 0}}
    manifest = build_relief_faculty_manifest(faculty)
    parameters = {"unit": "weekly_contact_periods", "coverage_scope": "all_solver_eligible_faculty",
                  "faculty_count": 1, "faculty_manifest_sha256": relief_manifest_sha256(manifest),
                  "limits_by_cadre": {"SYNTHETIC": {"weekly_limit": 8}},
                  "source_ref": "synthetic://relief/manifest-v1"}
    base = {"section_ids": {1}, "section_subjects": [], "calendar_coordinates": {("MON", 1)},
            "eligible_faculty_by_id": faculty}

    stale = policy_topic_execution_coverage(
        _policy_bundle({"RELIEF": {**parameters, "faculty_manifest_sha256": "D" * 64}}), **base,
    )
    missing = policy_topic_execution_coverage(
        _policy_bundle({"RELIEF": parameters}), **{**base, "eligible_faculty_by_id": {}},
    )
    uncovered_cadre = policy_topic_execution_coverage(
        _policy_bundle({"RELIEF": {**parameters, "limits_by_cadre": {}}}), **base,
    )
    assert any(item["topic"] == "RELIEF" and "manifest mismatch" in item["reason"] for item in stale["blockers"])
    assert any(item["topic"] == "RELIEF" and "manifest mismatch" in item["reason"] for item in missing["blockers"])
    assert any(item["topic"] == "RELIEF" and "no explicit weekly limit" in item["reason"] for item in uncovered_cadre["blockers"])
    with pytest.raises(IncompletePolicyExecutionCoverage, match="conflicts with faculty_id"):
        build_relief_faculty_manifest({
            10: faculty[10],
            11: {**faculty[10], "faculty_id": 10},
        })


def test_custom_counselling_window_is_not_claimed_as_solver_integrated():
    result = _coverage(_policy_bundle({
        "COUNSELLING": {"day": "TUE", "period": 2},
    }), subjects=[{
        "section_id": 1,
        "subject_code": "22CN001",
        "subject_type": "COUNSELLING",
    }])

    assert not any(item["topic"] == "COUNSELLING" for item in result["blockers"])


def test_supported_counselling_window_requires_every_selected_section_component():
    snapshot = _policy_bundle({
        "COUNSELLING": {"applicable": True, "day": "WED", "period": 5},
    })
    result = policy_topic_execution_coverage(
        snapshot,
        section_ids={1, 2},
        section_names={"II A", "II B"},
        section_subjects=[
            {"section_id": "II A", "subject_code": "22CN001", "subject_type": "COUNSELLING"},
            {"section_id": "II B", "subject_code": "22CN001", "subject_type": "COUNSELLING"},
        ],
        calendar_coordinates={("WED", 5)},
    )

    assert not any(item["topic"] == "COUNSELLING" for item in result["blockers"])


def test_minors_window_must_match_the_cp_sat_static_default():
    result = _coverage(_policy_bundle({
        "MINORS": {"applicable": True, "weekdays": ["WED", "THU"], "periods": [6, 7]},
    }))

    assert not any(item["topic"] == "MINORS" for item in result["blockers"])


def test_incomplete_joint_cohort_binding_is_blocked_with_typed_reason():
    result = _coverage(_policy_bundle({
        "TAS": {
            "required_joint_sessions": [
                {"section_ids": [1, 2], "subject_code": "COMBINED", "periods": 1},
            ],
            "not_applicable_reason": "",
        },
    }))

    blocker = next(item for item in result["blockers"] if item["topic"] == "TAS")
    assert blocker["reason"] == (
        "TAS joint-session requirement is missing required fields: "
        "component_type, faculty_mode, group_id, source_ref"
    )


def test_missing_topic_is_a_coverage_blocker():
    snapshot = _policy_bundle()
    policies = dict(snapshot.policies)
    policies.pop("BELL_TIMES")
    partial = ApprovedAcademicPolicySnapshot(
        institution_id=snapshot.institution_id,
        academic_year_id=snapshot.academic_year_id,
        as_of=snapshot.as_of,
        policies=policies,
        policy_sha256=snapshot.policy_sha256,
    )

    result = _coverage(partial)

    assert {"topic": "BELL_TIMES", "reason": "The compiled snapshot does not contain this required topic."} in result["blockers"]


def test_gpu_policy_blocks_when_in_scope_gpu_requirement_is_unmapped():
    result = _coverage(_policy_bundle({
        "GPU_ROOMS": {"applicable": True, "course_room_codes": {"GPU101": ["LAB1"]}},
    }), subjects=[{"section_id": 1, "subject_code": "GPU202", "gpu_required": True}])

    blocker = next(item for item in result["blockers"] if item["topic"] == "GPU_ROOMS")
    assert "lack an approved solver/evaluator mapping" in blocker["reason"]


def test_gpu_policy_maps_generated_component_suffix_to_base_course():
    snapshot = _policy_bundle({
        "GPU_ROOMS": {"applicable": True, "course_room_codes": {"GPU101": ["GPU-LAB"]}},
    })
    subjects = [{"section_id": 1, "subject_code": "GPU101(P)", "gpu_required": True}]

    result = _coverage(snapshot, subjects=subjects)
    from app.services.academic_policy_solver_bridge import annotate_solver_subjects
    annotate_solver_subjects(subjects, snapshot)

    assert not any(item["topic"] == "GPU_ROOMS" for item in result["blockers"])
    assert subjects[0]["policy_allowed_room_codes"] == ["GPU-LAB"]


def test_gpu_policy_room_map_applies_to_practical_but_not_same_course_lecture():
    snapshot = _policy_bundle({
        "GPU_ROOMS": {"applicable": True, "course_room_codes": {"GPU101": ["GPU-LAB"]}},
    })
    subjects = [
        # Course metadata may say that this course has GPU work, while its
        # lecture component still uses a classroom.
        {"section_id": 1, "subject_code": "GPU101", "subject_type": "L", "gpu_required": True},
        {"section_id": 1, "subject_code": "GPU101(P)", "subject_type": "P", "gpu_required": True},
    ]

    from app.services.academic_policy_solver_bridge import annotate_solver_subjects
    annotate_solver_subjects(subjects, snapshot)

    assert "policy_allowed_room_codes" not in subjects[0]
    assert subjects[1]["policy_allowed_room_codes"] == ["GPU-LAB"]


def test_gpu_policy_blocks_when_subject_requirement_metadata_is_missing():
    result = _coverage(_policy_bundle({
        "GPU_ROOMS": {"applicable": True, "course_room_codes": {"GPU101": ["LAB1"]}},
    }), subjects=[{"section_id": 1, "subject_code": "GPU202"}])

    blocker = next(item for item in result["blockers"] if item["topic"] == "GPU_ROOMS")
    assert "metadata is incomplete" in blocker["reason"]


def test_gpu_policy_not_applicable_requires_no_gpu_required_subjects():
    result = _coverage(_policy_bundle({
        "GPU_ROOMS": {"applicable": False, "course_room_codes": {}, "not_applicable_reason": "No GPU course."},
    }), subjects=[{"section_id": 1, "subject_code": "GPU202", "gpu_required": True}])

    blocker = next(item for item in result["blockers"] if item["topic"] == "GPU_ROOMS")
    assert "approved not applicable but in-scope GPU-required subjects exist" in blocker["reason"]


def _sat8_row(section="II AIML-A", subject="THEORY101", subject_type="L"):
    return {
        "day": "SAT", "period": 8, "section_id": 1, "section": section,
        "institution_id": 701, "academic_year_id": 801,
        "subject_code": subject, "subject_type": subject_type,
        "faculty": "Synthetic Faculty", "room": "SYNTH-R",
        "room_capacity": 40, "student_count": 20,
    }


def test_sat_p8_policy_drives_solver_calendar_and_independent_acceptance(monkeypatch):
    from app.services.academic_policy_solver_bridge import apply_sat_p8_policy_to_calendar
    from app.services.constraint_context_service import ConstraintContextService
    from backend.solver.conflict_checker import ConflictChecker
    from backend.solver.csat_solver import CPSATSolver, SolverConfig

    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))
    slots = [{"id": 1, "day": "SAT", "period": 8, "is_blocked": False}]
    unblocked = _policy_bundle({"SAT_P8": {"blocked": False, "day": "SAT", "period": 8}})
    apply_sat_p8_policy_to_calendar(slots, unblocked)
    assert slots[0]["is_blocked"] is False

    subject = {"section_id": 1, "subject_id": 101, "subject_code": "THEORY101",
               "subject_type": "L", "total_slots_needed": 1, "faculty_name": "F1"}
    solver_result = CPSATSolver(SolverConfig(timeout_seconds=2, use_hierarchical=False, algorithm="CP-SAT")).solve(
        sections=[{"id": 1, "name": "II AIML-A", "year_level": 2, "student_count": 20}],
        section_subjects=[dict(subject)],
        rooms=[{"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40}],
        time_slots=slots,
    )
    assert solver_result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert [(row["day"], row["period"]) for row in solver_result["entries"]] == [("SAT", 8)]

    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        [_sat8_row()], context={"approved_policy_snapshot": unblocked}
    )
    assert matrix["rules"]["P02-SAT-P8"]["status"] == "PASS"
    assert matrix["rules"]["R-07"]["status"] == "PASS"


def test_sat_p8_approved_block_prunes_solver_and_fails_independent_validation(monkeypatch):
    from app.services.academic_policy_solver_bridge import apply_sat_p8_policy_to_calendar
    from app.services.constraint_context_service import ConstraintContextService
    from backend.solver.conflict_checker import ConflictChecker
    from backend.solver.csat_solver import CPSATSolver, SolverConfig

    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))
    snapshot = _policy_bundle({"SAT_P8": {"blocked": True, "day": "SAT", "period": 8}})
    slots = [
        {"id": 1, "day": "SAT", "period": 8, "is_blocked": False},
        {"id": 2, "day": "SAT", "period": 7, "is_blocked": False},
    ]
    apply_sat_p8_policy_to_calendar(slots, snapshot)
    assert slots[0]["is_blocked"] is True
    assert slots[1]["is_blocked"] is False

    subject = {"section_id": 1, "subject_id": 101, "subject_code": "THEORY101",
               "subject_type": "L", "total_slots_needed": 1, "faculty_name": "F1"}
    solver_result = CPSATSolver(SolverConfig(timeout_seconds=2, use_hierarchical=False, algorithm="CP-SAT")).solve(
        sections=[{"id": 1, "name": "II AIML-A", "year_level": 2, "student_count": 20}],
        section_subjects=[dict(subject)],
        rooms=[{"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40}],
        time_slots=slots,
    )
    assert solver_result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert [(row["day"], row["period"]) for row in solver_result["entries"]] == [("SAT", 7)]

    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        [_sat8_row()], context={"approved_policy_snapshot": snapshot}
    )
    assert matrix["rules"]["P02-SAT-P8"]["status"] == "FAIL"
    assert matrix["rules"]["R-07"]["status"] == "FAIL"
    assert matrix["is_valid"] is False


def test_hc10_year_four_sl_el_uses_only_the_two_saturday_starting_periods(monkeypatch):
    from app.services.academic_policy_solver_bridge import apply_sat_p8_policy_to_calendar
    from app.services.constraint_context_service import ConstraintContextService
    from backend.solver.conflict_checker import ConflictChecker
    from backend.solver.csat_solver import CPSATSolver, SolverConfig

    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))
    snapshot = _policy_bundle({"SAT_P8": {"blocked": False, "day": "SAT", "period": 8}})
    slots = [
        {"id": 1, "day": "SAT", "period": 1, "is_blocked": False},
        {"id": 2, "day": "SAT", "period": 2, "is_blocked": False},
        {"id": 3, "day": "SAT", "period": 8, "is_blocked": False},
    ]
    apply_sat_p8_policy_to_calendar(slots, snapshot)
    subject = {"section_id": 1, "subject_id": 102, "subject_code": "SL_EL",
               "subject_type": "SL", "total_slots_needed": 1, "faculty_name": "F1"}
    solver_result = CPSATSolver(SolverConfig(timeout_seconds=2, use_hierarchical=False, algorithm="CP-SAT")).solve(
        sections=[{"id": 1, "name": "IV AIML-A", "year_level": 4, "student_count": 20}],
        section_subjects=[dict(subject)],
        rooms=[{"id": 101, "code": "R101", "room_type": "classroom", "capacity": 40}],
        time_slots=slots,
    )
    assert solver_result["status"] in {"OPTIMAL", "FEASIBLE", "PARTIAL"}
    if solver_result["status"] == "PARTIAL":
        assert solver_result["is_complete"] is False
        assert solver_result["demand_report"] is not None
    assert len(solver_result["entries"]) == 1
    assert (solver_result["entries"][0]["day"], solver_result["entries"][0]["period"]) in {
        ("SAT", 1), ("SAT", 2),
    }

    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        [{**_sat8_row(section="IV AIML-A", subject="SL_EL", subject_type="SL"), "section_id": 1}],
        context={"approved_policy_snapshot": snapshot, "section_years_by_id": {1: 4}},
    )
    assert matrix["rules"]["HC-10"]["status"] == "FAIL"
    assert matrix["rules"]["P02-SAT-P8"]["status"] == "PASS"


def test_sat_p8_missing_or_malformed_policy_fails_closed_independently():
    from backend.solver.conflict_checker import ConflictChecker

    snapshot = _policy_bundle()
    snapshot.policies.pop("SAT_P8")
    missing = ConflictChecker().generate_constraint_satisfaction_matrix(
        [_sat8_row()], context={"approved_policy_snapshot": snapshot}
    )
    assert missing["rules"]["P02-SAT-P8"]["status"] == "NOT_EVALUATED"
    assert missing["rules"]["R-07"]["status"] == "NOT_EVALUATED"
    assert missing["is_valid"] is False

    malformed = _policy_bundle({"SAT_P8": {"blocked": True, "day": "FRI", "period": 8}})
    rejected = ConflictChecker().generate_constraint_satisfaction_matrix(
        [_sat8_row()], context={"approved_policy_snapshot": malformed}
    )
    assert rejected["rules"]["P02-SAT-P8"]["status"] == "NOT_EVALUATED"
    assert rejected["is_valid"] is False
