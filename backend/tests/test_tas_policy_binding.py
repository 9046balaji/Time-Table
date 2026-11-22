"""Synthetic tests for exact P02 TAS-to-CP-SAT shared-session bindings."""
from datetime import date

import pytest

from app.services.academic_policy_compiler import (
    ApprovedAcademicPolicySnapshot,
    IncompleteAcademicPolicy,
    _validate_policy_parameters,
)
from app.services.academic_policy_solver_bridge import (
    IncompletePolicyExecutionCoverage,
    build_tas_solver_groups,
    policy_topic_execution_coverage,
)
from backend.solver.conflict_checker import ConflictChecker, _hard_rules_are_acceptable
from backend.solver.csat_solver import CPSATSolver, SolverConfig


def _requirement(**overrides):
    value = {
        "group_id": "SYNTH-GROUP-L",
        "section_ids": [1, 2],
        "subject_code": "SYNTH101",
        "component_type": "L",
        "periods": 2,
        "source_ref": "synthetic-fixture://COMB-L/rows-1-2",
        "faculty_mode": "SHARED_LEAD",
    }
    value.update(overrides)
    return value


def _snapshot(requirements, reason=""):
    return ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=2099,
        as_of=date(2099, 1, 1),
        policies={"TAS": {"parameters": {
            "required_joint_sessions": requirements,
            "not_applicable_reason": reason,
        }}},
        policy_sha256="synthetic-tas-digest",
    )


def test_gpu_room_policy_is_deferred_only_for_room_pending_candidates():
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=2099,
        as_of=date(2099, 1, 1),
        policies={"GPU_ROOMS": {"parameters": {
            "applicable": True,
            "course_room_codes": {"GPU101": ["GPU-A"]},
        }}},
        policy_sha256="synthetic-gpu-digest",
    )
    row = {
        "institution_id": 1,
        "academic_year_id": 2099,
        "section_id": 1,
        "section": "II SYN-A",
        "subject_code": "GPU101(P)",
        "subject_type": "P",
        "day": "MON",
        "period": 3,
        "faculty": "SYN-FAC-1",
        "room": None,
        "room_code": None,
    }
    checker = ConflictChecker()

    roomless = checker.generate_constraint_satisfaction_matrix(
        [row], context={"approved_policy_snapshot": snapshot, "rooms_deferred": True},
    )
    assert roomless["rules"]["P02-GPU-ROOMS"]["status"] == "DEFERRED"
    assert roomless["rules"]["P02-GPU-ROOMS"]["violations_count"] == 0
    assert "not evaluated" in roomless["rules"]["P02-GPU-ROOMS"]["evidence"]
    assert [roomless["rules"][code]["status"] for code in ("HC-01", "HC-05", "HC-06")] == [
        "DEFERRED", "DEFERRED", "DEFERRED",
    ]

    physical = checker.generate_constraint_satisfaction_matrix(
        [row], context={"approved_policy_snapshot": snapshot, "rooms_deferred": False},
    )
    assert physical["rules"]["P02-GPU-ROOMS"]["status"] == "FAIL"
    assert physical["rules"]["P02-GPU-ROOMS"]["violations_count"] == 1

    missing_mapping = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=2099,
        as_of=date(2099, 1, 1),
        policies={"GPU_ROOMS": {"parameters": {"applicable": True, "course_room_codes": {}}}},
        policy_sha256="synthetic-gpu-missing-map-digest",
    )
    missing_map_roomless = checker.generate_constraint_satisfaction_matrix(
        [row], context={"approved_policy_snapshot": missing_mapping, "rooms_deferred": True},
    )
    assert missing_map_roomless["rules"]["P02-GPU-ROOMS"]["status"] == "DEFERRED"
    assert missing_map_roomless["rules"]["P02-GPU-ROOMS"]["violations_count"] == 0
    assert "no executable" in missing_map_roomless["rules"]["P02-GPU-ROOMS"]["evidence"]
    missing_map_physical = checker.generate_constraint_satisfaction_matrix(
        [row], context={"approved_policy_snapshot": missing_mapping, "rooms_deferred": False},
    )
    assert missing_map_physical["rules"]["P02-GPU-ROOMS"]["status"] == "FAIL"

    deferred_room_rules = [
        {"code": code, "status": "DEFERRED"}
        for code in ("HC-01", "HC-05", "HC-06", "P02-GPU-ROOMS")
    ]
    assert _hard_rules_are_acceptable(deferred_room_rules, rooms_deferred=True)
    assert not _hard_rules_are_acceptable(deferred_room_rules, rooms_deferred=False)
    assert not _hard_rules_are_acceptable(
        deferred_room_rules + [{"code": "HC-02", "status": "DEFERRED"}],
        rooms_deferred=True,
    )


def _source_rows(first_periods=2, second_periods=2):
    return [
        {"section_id": 1, "subject_id": "local-subject-a", "subject_code": "SYNTH101(L)",
         "subject_type": "L", "total_slots_needed": first_periods, "faculty_name": "SYNTH-FAC", "faculty_id": 10},
        {"section_id": 2, "subject_id": "local-subject-b", "subject_code": "SYNTH101(L)",
         "subject_type": "L", "total_slots_needed": second_periods, "faculty_name": "SYNTH-FAC", "faculty_id": 10},
    ]


def _rooms(small_capacity=20, large_capacity=24):
    return [
        {"id": 1, "code": "R-SMALL", "room_type": "classroom", "capacity": small_capacity},
        {"id": 2, "code": "R-LARGE", "room_type": "classroom", "capacity": large_capacity},
    ]


@pytest.mark.no_db
def test_tas_compiler_accepts_exact_provenanced_requirement_and_normalizes_codes():
    parsed = _validate_policy_parameters("TAS", {
        "required_joint_sessions": [_requirement(subject_code=" synth101 ")],
        "not_applicable_reason": "",
    })
    assert parsed["required_joint_sessions"][0]["subject_code"] == "SYNTH101"
    assert parsed["required_joint_sessions"][0]["source_ref"] == "synthetic-fixture://COMB-L/rows-1-2"
    assert parsed["not_applicable_reason"] == ""


@pytest.mark.no_db
@pytest.mark.parametrize("requirement", [
    _requirement(group_id=""),
    _requirement(section_ids=[1, 1]),
    _requirement(section_ids=[1, True]),
    _requirement(subject_code=""),
    _requirement(component_type="X"),
    _requirement(periods=True),
    _requirement(source_ref=""),
    _requirement(faculty_mode="UNKNOWN"),
    {**_requirement(), "unexpected": "ignored fields are forbidden"},
])
def test_tas_compiler_rejects_incomplete_or_ambiguous_requirements(requirement):
    with pytest.raises(IncompleteAcademicPolicy):
        _validate_policy_parameters("TAS", {
            "required_joint_sessions": [requirement],
            "not_applicable_reason": "",
        })


@pytest.mark.no_db
def test_tas_requires_reason_when_no_joint_sessions_are_declared():
    with pytest.raises(IncompleteAcademicPolicy, match="not_applicable_reason"):
        _validate_policy_parameters("TAS", {
            "required_joint_sessions": [],
            "not_applicable_reason": "",
        })


@pytest.mark.no_db
def test_tas_compiler_rejects_duplicate_component_binding_with_different_group_ids():
    first = _requirement(group_id="COMB-05-L")
    duplicate = _requirement(group_id="COMB-16-L")
    with pytest.raises(IncompleteAcademicPolicy, match="duplicate section/course/component"):
        _validate_policy_parameters("TAS", {
            "required_joint_sessions": [first, duplicate],
            "not_applicable_reason": "",
        })


@pytest.mark.no_db
def test_tas_resolver_binds_distinct_local_subject_ids_and_aggregate_capacity():
    groups = build_tas_solver_groups(
        _snapshot([_requirement()]),
        section_ids={1, 2},
        section_subjects=_source_rows(),
        rooms=_rooms(),
        section_enrollments_by_id={1: 12, 2: 12},
    )
    assert groups == [{
        "group_id": "SYNTH-GROUP-L",
        "section_ids": [1, 2],
        "subject_ids": ["SYNTH101"],
        "subject_ids_by_section": {"1": "local-subject-a", "2": "local-subject-b"},
        "subject_code": "SYNTH101",
        "component_type": "L",
        "periods": 2,
        "room_id": None,
        "capacity_needed": 24,
        "policy_exact_binding": True,
        "source_ref": "synthetic-fixture://COMB-L/rows-1-2",
        "faculty_mode": "SHARED_LEAD",
        "shared_lead_identity": "SYNTH-FAC",
        "shared_faculty_id": 10,
    }]


@pytest.mark.no_db
def test_tas_resolver_maps_wizard_section_names_only_through_selected_tenant_ids():
    rows = _source_rows()
    rows[0]["section_id"] = "II SYNTH-A"
    rows[1]["section_id"] = "II SYNTH-B"
    groups = build_tas_solver_groups(
        _snapshot([_requirement()]),
        section_ids={1, 2},
        section_ids_by_name={"II SYNTH-A": 1, "II SYNTH-B": 2},
        section_subjects=rows,
        rooms=_rooms(),
        section_enrollments_by_id={1: 12, 2: 12},
    )
    assert groups[0]["subject_ids_by_section"] == {
        "1": "local-subject-a", "2": "local-subject-b",
    }


@pytest.mark.no_db
def test_tas_resolver_rejects_same_named_row_with_foreign_section_id():
    rows = _source_rows()
    rows[0].update(section_id="II SYNTH-A", section_record_id=999)
    rows[1]["section_id"] = "II SYNTH-B"
    with pytest.raises(IncompletePolicyExecutionCoverage, match="conflicting section ID/name identities"):
        build_tas_solver_groups(
            _snapshot([_requirement()]),
            section_ids={1, 2},
            section_ids_by_name={"II SYNTH-A": 1, "II SYNTH-B": 2},
            section_subjects=rows,
            rooms=_rooms(),
            section_enrollments_by_id={1: 12, 2: 12},
        )


@pytest.mark.no_db
def test_tas_resolver_rejects_ambiguous_selected_section_name_mapping():
    with pytest.raises(IncompletePolicyExecutionCoverage, match="maps ambiguously"):
        build_tas_solver_groups(
            _snapshot([_requirement()]),
            section_ids={1, 2},
            section_ids_by_name={"II SYNTH-A": 1, "ii synth-a": 2},
            section_subjects=_source_rows(),
            rooms=_rooms(),
            section_enrollments_by_id={1: 12, 2: 12},
        )


@pytest.mark.no_db
def test_tas_execution_coverage_connects_only_after_exact_binding_and_room_proof():
    snapshot = _snapshot([_requirement(periods=2)])
    common = {
        "section_ids": {1, 2},
        "section_subjects": _source_rows(),
        "calendar_coordinates": {("MON", period) for period in range(1, 9)},
        "rooms": _rooms(),
        "section_enrollments_by_id": {1: 12, 2: 12},
    }
    connected = policy_topic_execution_coverage(snapshot, **common)
    tas_topic = next(topic for topic in connected["topics"] if topic["topic"] == "TAS")
    assert tas_topic["solver"] == "CONNECTED"
    assert tas_topic["independent"] == "CONNECTED"
    assert len(connected["combined_groups"]) == 1

    blocked = policy_topic_execution_coverage(
        snapshot, **{**common, "rooms": _rooms(large_capacity=23)}
    )
    tas_topic = next(topic for topic in blocked["topics"] if topic["topic"] == "TAS")
    assert tas_topic["solver"] == "UNWIRED"
    assert "combined enrollment 24" in tas_topic["reason"]


@pytest.mark.no_db
@pytest.mark.parametrize("rows,rooms,enrollments,match", [
    (_source_rows(first_periods=3, second_periods=2), _rooms(), {1: 12, 2: 12}, "demand mismatch"),
    (_source_rows()[:1], _rooms(), {1: 12, 2: 12}, "found 0"),
    (_source_rows(), _rooms(large_capacity=23), {1: 12, 2: 12}, "combined enrollment 24"),
    (_source_rows(), _rooms(), {1: 12}, "missing or invalid enrollment"),
])
def test_tas_resolver_blocks_mismatch_or_unverified_capacity(rows, rooms, enrollments, match):
    with pytest.raises(IncompletePolicyExecutionCoverage, match=match):
        build_tas_solver_groups(
            _snapshot([_requirement()]),
            section_ids={1, 2},
            section_subjects=rows,
            rooms=rooms,
            section_enrollments_by_id=enrollments,
        )


@pytest.mark.no_db
def test_tas_resolver_rejects_different_leads_without_coteaching_contract():
    rows = _source_rows()
    rows[0]["faculty_name"] = "SYNTH-FAC-1"
    rows[1]["faculty_name"] = "SYNTH-FAC-2"
    with pytest.raises(IncompletePolicyExecutionCoverage, match="different lead faculty"):
        build_tas_solver_groups(
            _snapshot([_requirement()]), section_ids={1, 2},
            section_subjects=rows, rooms=_rooms(),
            section_enrollments_by_id={1: 12, 2: 12},
        )


@pytest.mark.no_db
def test_tas_resolver_rejects_different_stable_faculty_ids_even_when_names_match():
    rows = _source_rows()
    rows[1]["faculty_id"] = 11
    with pytest.raises(IncompletePolicyExecutionCoverage, match="different faculty IDs"):
        build_tas_solver_groups(
            _snapshot([_requirement()]), section_ids={1, 2},
            section_subjects=rows, rooms=_rooms(),
            section_enrollments_by_id={1: 12, 2: 12},
        )


@pytest.mark.no_db
def test_cpsat_synchronizes_distinct_local_ids_once_in_same_room_and_coordinate():
    section_subjects = [
        {"section_id": 1, "subject_id": "local-subject-a", "subject_code": "SYNTH101(L)",
         "subject_type": "L", "total_slots_needed": 1, "continuous_slots": 1,
         "faculty_name": "Synthetic Shared Lead", "faculty_id": 10},
        {"section_id": 2, "subject_id": "local-subject-b", "subject_code": "SYNTH101(L)",
         "subject_type": "L", "total_slots_needed": 1, "continuous_slots": 1,
         "faculty_name": "Synthetic Shared Lead", "faculty_id": 10},
    ]
    group = build_tas_solver_groups(
        _snapshot([_requirement(periods=1)]), section_ids={1, 2},
        section_subjects=section_subjects, rooms=_rooms(),
        section_enrollments_by_id={1: 12, 2: 12},
    )
    result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections=[
            {"id": 1, "name": "II SYNTH-A", "year_level": 2, "student_count": 12},
            {"id": 2, "name": "II SYNTH-B", "year_level": 2, "student_count": 12},
        ],
        section_subjects=section_subjects,
        rooms=_rooms(),
        time_slots=[
            {"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False},
            {"id": "MON_2", "day": "MON", "period": 2, "is_blocked": False},
        ],
        combined_groups=group,
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert len(result["entries"]) == 2
    assert len({(row["day"], row["period"], row["room"]) for row in result["entries"]}) == 1
    assert {row["section_id"] for row in result["entries"]} == {1, 2}
    assert {row["room"] for row in result["entries"]} == {"R-LARGE"}


@pytest.mark.no_db
def test_exact_tas_practical_uses_required_room_and_prunes_other_lab_candidates():
    rows = [
        {"section_id": 1, "subject_id": "local-subject-a", "subject_code": "SYNTH101(P)",
         "subject_type": "P", "total_slots_needed": 1, "continuous_slots": 1,
         "faculty_name": "SYNTH-FAC", "faculty_id": 10},
        {"section_id": 2, "subject_id": "local-subject-b", "subject_code": "SYNTH101(P)",
         "subject_type": "P", "total_slots_needed": 1, "continuous_slots": 1,
         "faculty_name": "SYNTH-FAC", "faculty_id": 10},
    ]
    rooms = [
        {"id": 1, "code": "LAB-01", "room_type": "computer_lab", "capacity": 24},
        {"id": 2, "code": "LAB-02", "room_type": "computer_lab", "capacity": 24},
    ]
    group = build_tas_solver_groups(
        _snapshot([_requirement(component_type="P", periods=1, room_code="LAB-02")]),
        section_ids={1, 2}, section_subjects=rows, rooms=rooms,
        section_enrollments_by_id={1: 12, 2: 12},
    )
    result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections=[
            {"id": 1, "name": "II SYNTH-A", "year_level": 2, "student_count": 12},
            {"id": 2, "name": "II SYNTH-B", "year_level": 2, "student_count": 12},
        ],
        section_subjects=rows,
        rooms=rooms,
        time_slots=[{"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False}],
        combined_groups=group,
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert {entry["room"] for entry in result["entries"]} == {"LAB-02"}
    domain = result["solver_diagnostics"]["domain"]["components"]
    assert domain["1|local-subject-a|P"]["room_pool_exclusions"]["designated_combined_cohort_room"] > 0


@pytest.mark.no_db
def test_exact_tas_room_missing_from_child_candidate_pool_fails_closed():
    rows = [
        {"section_id": 1, "subject_id": "local-subject-a", "subject_code": "SYNTH101(P)",
         "subject_type": "P", "total_slots_needed": 1, "continuous_slots": 1,
         "faculty_name": "SYNTH-FAC", "faculty_id": 10},
        {"section_id": 2, "subject_id": "local-subject-b", "subject_code": "SYNTH101(P)",
         "subject_type": "P", "total_slots_needed": 1, "continuous_slots": 1,
         "faculty_name": "SYNTH-FAC", "faculty_id": 10},
    ]
    rooms = [
        {"id": 1, "code": "LAB-01", "room_type": "computer_lab", "capacity": 24},
        {"id": 2, "code": "LAB-02", "room_type": "computer_lab", "capacity": 24},
    ]
    group = build_tas_solver_groups(
        _snapshot([_requirement(component_type="P", periods=1, room_code="LAB-02")]),
        section_ids={1, 2}, section_subjects=rows, rooms=rooms,
        section_enrollments_by_id={1: 12, 2: 12},
    )
    with pytest.raises(ValueError, match="requires room LAB-02"):
        CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
            sections=[
                {"id": 1, "name": "II SYNTH-A", "year_level": 2, "student_count": 12},
                {"id": 2, "name": "II SYNTH-B", "year_level": 2, "student_count": 12},
            ],
            section_subjects=rows,
            rooms=[rooms[0]],
            time_slots=[{"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False}],
            combined_groups=group,
        )


@pytest.mark.no_db
def test_hierarchical_cpsat_keeps_joint_members_in_one_shared_resource_stage():
    section_subjects = _source_rows(first_periods=1, second_periods=1)
    group = build_tas_solver_groups(
        _snapshot([_requirement(periods=1)]), section_ids={1, 2},
        section_subjects=section_subjects, rooms=_rooms(),
        section_enrollments_by_id={1: 12, 2: 12},
    )
    result = CPSATSolver.solve_hierarchically(
        sections=[
            {"id": 1, "name": "II SYNTH-A", "year_level": 2, "student_count": 12},
            {"id": 2, "name": "II SYNTH-B", "year_level": 2, "student_count": 12},
        ],
        section_subjects=section_subjects,
        rooms=_rooms(),
        time_slots=[
            {"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False},
            {"id": "MON_2", "day": "MON", "period": 2, "is_blocked": False},
        ],
        combined_groups=group,
        config=SolverConfig(timeout_seconds=10),
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert len(result["entries"]) == 2
    assert len(result["manifest"]) == 1
    assert set(result["manifest"][0]["sections"]) == {"II SYNTH-A", "II SYNTH-B"}
    assert len({(row["day"], row["period"], row["room"]) for row in result["entries"]}) == 1
    assert {row["faculty_id"] for row in result["entries"]} == {10}


@pytest.mark.no_db
def test_wizard_display_names_bind_policy_database_ids_to_one_joint_assignment():
    # Wizard solver IDs are display names; P02 TAS IDs are selected tenant DB
    # identities. Carry both identities through staging and CP-SAT binding.
    section_a, section_b = "II SYNTH-A", "II SYNTH-B"
    sections = [
        {"id": section_a, "name": section_a, "section_record_id": 101,
         "year_level": 2, "student_count": 12},
        {"id": section_b, "name": section_b, "section_record_id": 102,
         "year_level": 2, "student_count": 12},
    ]
    subjects = [
        {"section_id": section_a, "section_record_id": 101, "subject_id": "local-subject-a",
         "subject_code": "SYNTH101(L)", "subject_type": "L", "total_slots_needed": 1,
         "continuous_slots": 1, "faculty_name": "Synthetic Shared Lead", "faculty_id": 10},
        {"section_id": section_b, "section_record_id": 102, "subject_id": "local-subject-b",
         "subject_code": "SYNTH101(L)", "subject_type": "L", "total_slots_needed": 1,
         "continuous_slots": 1, "faculty_name": "Synthetic Shared Lead", "faculty_id": 10},
    ]
    groups = build_tas_solver_groups(
        _snapshot([_requirement(section_ids=[101, 102], periods=1)]),
        section_ids={101, 102},
        section_ids_by_name={section_a: 101, section_b: 102},
        section_subjects=subjects,
        rooms=_rooms(),
        section_enrollments_by_id={101: 12, 102: 12},
    )
    assert groups[0]["section_ids"] == [101, 102]
    assert groups[0]["subject_ids_by_section"] == {
        "101": "local-subject-a", "102": "local-subject-b",
    }

    result = CPSATSolver.solve_hierarchically(
        sections=sections,
        section_subjects=subjects,
        rooms=_rooms(),
        time_slots=[
            {"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False},
            {"id": "MON_2", "day": "MON", "period": 2, "is_blocked": False},
        ],
        combined_groups=groups,
        config=SolverConfig(timeout_seconds=10),
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert len(result["manifest"]) == 1, result["manifest"]
    assert set(result["manifest"][0]["sections"]) == {section_a, section_b}
    entries = result["entries"]
    assert len(entries) == 2, entries
    assert {entry["section_record_id"] for entry in entries} == {101, 102}
    assert len({(entry["day"], entry["period"], entry["room"]) for entry in entries}) == 1
    assert {entry["faculty_id"] for entry in entries} == {10}


@pytest.mark.no_db
def test_hierarchical_child_filters_global_exact_groups_outside_its_stage():
    section_a, section_b, section_c = "II SYNTH-A", "II SYNTH-B", "II OTHER-C"
    sections = [
        {"id": section_a, "name": section_a, "section_record_id": 101,
         "year_level": 2, "student_count": 12},
        {"id": section_b, "name": section_b, "section_record_id": 102,
         "year_level": 2, "student_count": 12},
        {"id": section_c, "name": section_c, "section_record_id": 103,
         "year_level": 2, "student_count": 12},
    ]
    subjects = [
        {"section_id": section_a, "section_record_id": 101, "subject_id": "local-subject-a",
         "subject_code": "SYNTH101(L)", "subject_type": "L", "total_slots_needed": 1,
         "continuous_slots": 1, "faculty_name": "Synthetic Shared Lead", "faculty_id": 10},
        {"section_id": section_b, "section_record_id": 102, "subject_id": "local-subject-b",
         "subject_code": "SYNTH101(L)", "subject_type": "L", "total_slots_needed": 1,
         "continuous_slots": 1, "faculty_name": "Synthetic Shared Lead", "faculty_id": 10},
        {"section_id": section_c, "section_record_id": 103, "subject_id": "local-subject-c",
         "subject_code": "OTHER101(L)", "subject_type": "L", "total_slots_needed": 1,
         "continuous_slots": 1, "faculty_name": "Synthetic Other Faculty", "faculty_id": 11},
    ]
    groups = build_tas_solver_groups(
        _snapshot([_requirement(section_ids=[101, 102], periods=1)]),
        section_ids={101, 102, 103},
        section_ids_by_name={section_a: 101, section_b: 102, section_c: 103},
        section_subjects=subjects,
        rooms=_rooms(),
        section_enrollments_by_id={101: 12, 102: 12, 103: 12},
    )
    result = CPSATSolver.solve_hierarchically(
        sections=sections,
        section_subjects=subjects,
        rooms=_rooms(),
        time_slots=[
            {"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False},
            {"id": "MON_2", "day": "MON", "period": 2, "is_blocked": False},
        ],
        combined_groups=groups,
        config=SolverConfig(timeout_seconds=10),
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert len(result["manifest"]) == 2, result["manifest"]
    assert set(result["manifest"][0]["sections"]) == {section_a, section_b}
    assert result["manifest"][1]["sections"] == [section_c]
    joint_entries = [entry for entry in result["entries"] if entry["section_record_id"] in {101, 102}]
    assert len(joint_entries) == 2
    assert len({(entry["day"], entry["period"], entry["room"]) for entry in joint_entries}) == 1
    assert {entry["faculty_id"] for entry in joint_entries} == {10}


@pytest.mark.no_db
def test_hierarchical_cpsat_emits_cross_year_joint_component_once():
    section_subjects = _source_rows(first_periods=1, second_periods=1)
    group = build_tas_solver_groups(
        _snapshot([_requirement(periods=1)]), section_ids={1, 2},
        section_subjects=section_subjects, rooms=_rooms(),
        section_enrollments_by_id={1: 12, 2: 12},
    )
    result = CPSATSolver.solve_hierarchically(
        sections=[
            {"id": 1, "name": "II SYNTH-A", "year_level": 2, "student_count": 12},
            {"id": 2, "name": "III SYNTH-B", "year_level": 3, "student_count": 12},
        ],
        section_subjects=section_subjects,
        rooms=_rooms(),
        time_slots=[
            {"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False},
            {"id": "MON_2", "day": "MON", "period": 2, "is_blocked": False},
        ],
        combined_groups=group,
        config=SolverConfig(timeout_seconds=10),
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}, result
    assert len(result["manifest"]) == 1
    assert set(result["manifest"][0]["sections"]) == {"II SYNTH-A", "III SYNTH-B"}
    assert len(result["entries"]) == 2
    assert {row["section_id"] for row in result["entries"]} == {1, 2}
    assert len({(row["day"], row["period"], row["room"]) for row in result["entries"]}) == 1


@pytest.mark.no_db
def test_cpsat_rejects_split_locked_slots_for_a_joint_directive():
    section_subjects = _source_rows(first_periods=1, second_periods=1)
    group = build_tas_solver_groups(
        _snapshot([_requirement(periods=1)]), section_ids={1, 2},
        section_subjects=section_subjects, rooms=_rooms(),
        section_enrollments_by_id={1: 12, 2: 12},
    )
    result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections=[
            {"id": 1, "name": "II SYNTH-A", "year_level": 2, "student_count": 12},
            {"id": 2, "name": "II SYNTH-B", "year_level": 2, "student_count": 12},
        ],
        section_subjects=section_subjects,
        rooms=_rooms(),
        time_slots=[
            {"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False},
            {"id": "TUE_1", "day": "TUE", "period": 1, "is_blocked": False},
        ],
        combined_groups=group,
        locked_slot_assignments=[
            {"section_id": 1, "subject_id": "local-subject-a", "subject_code": "SYNTH101",
             "room_id": "R-LARGE", "slot_id": "MON_1", "day": "MON", "period": 1},
            {"section_id": 2, "subject_id": "local-subject-b", "subject_code": "SYNTH101",
             "room_id": "R-LARGE", "slot_id": "TUE_1", "day": "TUE", "period": 1},
        ],
    )
    assert result["status"] == "INFEASIBLE"
    assert result["entries"] == []


@pytest.mark.no_db
def test_cpsat_does_not_emit_joint_assignments_when_room_is_below_aggregate_capacity():
    section_subjects = _source_rows(first_periods=1, second_periods=1)
    group = build_tas_solver_groups(
        _snapshot([_requirement(periods=1)]), section_ids={1, 2},
        section_subjects=section_subjects, rooms=_rooms(),
        section_enrollments_by_id={1: 12, 2: 12},
    )
    result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections=[
            {"id": 1, "name": "II SYNTH-A", "year_level": 2, "student_count": 12},
            {"id": 2, "name": "II SYNTH-B", "year_level": 2, "student_count": 12},
        ],
        section_subjects=section_subjects,
        rooms=[{"id": 2, "code": "R-TOO-SMALL", "room_type": "classroom", "capacity": 23}],
        time_slots=[{"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False}],
        combined_groups=group,
    )
    assert result["status"] not in {"OPTIMAL", "FEASIBLE"}
    assert result["entries"] == []


@pytest.mark.no_db
def test_cpsat_rejects_member_faculty_conflicting_with_verified_joint_directive():
    section_subjects = _source_rows(first_periods=1, second_periods=1)
    group = build_tas_solver_groups(
        _snapshot([_requirement(periods=1)]), section_ids={1, 2},
        section_subjects=section_subjects, rooms=_rooms(),
        section_enrollments_by_id={1: 12, 2: 12},
    )
    conflicted = [dict(row) for row in section_subjects]
    conflicted[1]["faculty_id"] = 11
    with pytest.raises(ValueError, match="conflicts with its verified shared faculty assignment"):
        CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
            sections=[
                {"id": 1, "name": "II SYNTH-A", "year_level": 2, "student_count": 12},
                {"id": 2, "name": "II SYNTH-B", "year_level": 2, "student_count": 12},
            ],
            section_subjects=conflicted,
            rooms=_rooms(),
            time_slots=[{"id": "MON_1", "day": "MON", "period": 1, "is_blocked": False}],
            combined_groups=group,
        )


@pytest.mark.no_db
@pytest.mark.parametrize("mutation", ["members", "room", "faculty", "capacity"])
def test_hierarchical_checker_only_excuses_exact_complete_joint_binding(mutation):
    rows = _source_rows(first_periods=1, second_periods=1)
    group = build_tas_solver_groups(
        _snapshot([_requirement(periods=1)]), section_ids={1, 2},
        section_subjects=rows, rooms=_rooms(),
        section_enrollments_by_id={1: 12, 2: 12},
    )[0]
    entries = [
        {"section_id": 1, "section": "II SYNTH-A", "subject_id": "local-subject-a",
         "subject_code": "SYNTH101(L)", "subject_type": "L", "faculty": "SYNTH-FAC",
         "faculty_id": 10, "room": "R-LARGE", "room_capacity": 24, "student_count": 12,
         "day": "MON", "period": 1},
        {"section_id": 2, "section": "II SYNTH-B", "subject_id": "local-subject-b",
         "subject_code": "SYNTH101(L)", "subject_type": "L", "faculty": "SYNTH-FAC",
         "faculty_id": 10, "room": "R-LARGE", "room_capacity": 24, "student_count": 12,
         "day": "MON", "period": 1},
    ]
    invalid = dict(group)
    if mutation == "members":
        invalid["section_ids"] = [1, 3]
    elif mutation == "room":
        invalid["room_id"] = "R-SMALL"
    elif mutation == "faculty":
        invalid["shared_faculty_id"] = 11
    elif mutation == "capacity":
        invalid["capacity_needed"] = 23

    checker = ConflictChecker()
    accepted = checker.detect(entries, context={"verified_solver_combined_groups": [group]})
    rejected = checker.detect(entries, context={"verified_solver_combined_groups": [invalid]})
    assert accepted.physical_room_clashes == 0
    assert accepted.faculty_clashes == 0
    assert rejected.physical_room_clashes == 1
    assert rejected.faculty_clashes == 1


@pytest.mark.no_db
def test_room_pending_solver_binding_allows_only_exact_shared_cohort_faculty_pair():
    group = build_tas_solver_groups(
        _snapshot([_requirement(periods=1)]), section_ids={1, 2},
        section_subjects=_source_rows(first_periods=1, second_periods=1), rooms=_rooms(),
        section_enrollments_by_id={1: 12, 2: 12},
    )[0]
    group["room_id"] = "ROOM-PENDING-GROUP-1"
    entries = [
        {"section_id": 1, "section": "II SYNTH-A", "subject_id": "local-subject-a",
         "subject_code": "SYNTH101(L)", "subject_type": "L", "faculty": "SYNTH-FAC",
         "faculty_id": 10, "room": "", "room_capacity": None, "student_count": 12,
         "section_strength": 12, "day": "MON", "period": 1},
        {"section_id": 2, "section": "II SYNTH-B", "subject_id": "local-subject-b",
         "subject_code": "SYNTH101(L)", "subject_type": "L", "faculty": "SYNTH-FAC",
         "faculty_id": 10, "room": "", "room_capacity": None, "student_count": 12,
         "section_strength": 12, "day": "MON", "period": 1},
    ]
    context = {"verified_solver_combined_groups": [group], "rooms_deferred": True}

    accepted = ConflictChecker().detect(entries, context=context)
    assert accepted.faculty_clashes == 0
    room_assignment_required = ConflictChecker().detect(
        entries, context={"verified_solver_combined_groups": [group], "rooms_deferred": False},
    )
    assert room_assignment_required.faculty_clashes == 1

    unrelated = entries + [{
        **entries[0], "section_id": 3, "section": "II SYNTH-C", "subject_id": "other-subject",
    }]
    still_clashes = ConflictChecker().detect(unrelated, context=context)
    assert still_clashes.faculty_clashes == 2


@pytest.mark.no_db
def test_room_pending_matrix_validates_exact_joint_class_without_claiming_room_capacity():
    requirement = _requirement(periods=1)
    group = build_tas_solver_groups(
        _snapshot([requirement]), section_ids={1, 2},
        section_subjects=_source_rows(first_periods=1, second_periods=1), rooms=_rooms(),
        section_enrollments_by_id={1: 12, 2: 12},
    )[0]
    group["room_id"] = "ROOM-PENDING-GROUP-1"
    entries = [
        {"institution_id": 1, "academic_year_id": 2099, "section_id": 1,
         "section": "II SYNTH-A", "subject_id": "local-subject-a",
         "subject_code": "SYNTH101(L)", "subject_type": "L", "faculty": "SYNTH-FAC",
         "lead_faculty": "SYNTH-FAC", "faculty_id": 10, "room": "",
         "room_capacity": None, "student_count": 12, "day": "MON", "period": 1},
        {"institution_id": 1, "academic_year_id": 2099, "section_id": 2,
         "section": "II SYNTH-B", "subject_id": "local-subject-b",
         "subject_code": "SYNTH101(L)", "subject_type": "L", "faculty": "SYNTH-FAC",
         "lead_faculty": "SYNTH-FAC", "faculty_id": 10, "room": "",
         "room_capacity": None, "student_count": 12, "day": "MON", "period": 1},
    ]
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        entries,
        context={
            "approved_policy_snapshot": _snapshot([requirement]),
            "verified_solver_combined_groups": [group],
            "rooms_deferred": True,
        },
    )

    assert matrix["rules"]["HC-02"]["status"] == "PASS"
    assert matrix["rules"]["HC-13"]["status"] == "PASS"
    assert "physical venue capacity is deferred" in matrix["rules"]["HC-13"]["evidence"]


@pytest.mark.no_db
@pytest.mark.parametrize("rows,expected_status", [
    ([
        {"section_id": 1, "section": "II SYNTH-A", "institution_id": 1, "academic_year_id": 2099,
         "day": "MON", "period": 1, "subject_code": "SYNTH101(L)", "subject_type": "L",
         "room": "R-LARGE", "room_capacity": 24, "student_count": 12, "faculty": "SYNTH-FAC", "faculty_id": 10},
        {"section_id": 2, "section": "II SYNTH-B", "institution_id": 1, "academic_year_id": 2099,
         "day": "MON", "period": 1, "subject_code": "SYNTH101(L)", "subject_type": "L",
         "room": "R-LARGE", "room_capacity": 24, "student_count": 12, "faculty": "SYNTH-FAC", "faculty_id": 10},
    ], "PASS"),
    ([
        {"section_id": 1, "section": "II SYNTH-A", "institution_id": 1, "academic_year_id": 2099,
         "day": "MON", "period": 1, "subject_code": "SYNTH101(L)", "subject_type": "L",
         "room": "R-LARGE", "room_capacity": 24, "student_count": 12, "faculty": "SYNTH-FAC-A", "faculty_id": 10},
        {"section_id": 2, "section": "II SYNTH-B", "institution_id": 1, "academic_year_id": 2099,
         "day": "MON", "period": 1, "subject_code": "SYNTH101(L)", "subject_type": "L",
         "room": "R-SMALL", "room_capacity": 20, "student_count": 12, "faculty": "SYNTH-FAC-B", "faculty_id": 10},
    ], "FAIL"),
    ([
        {"section_id": 1, "section": "II SYNTH-A", "institution_id": 1, "academic_year_id": 2099,
         "day": "MON", "period": 1, "subject_code": "SYNTH101(L)", "subject_type": "L",
         "room": "R-LARGE", "room_capacity": 24, "student_count": 12, "faculty": "SYNTH-FAC-A", "faculty_id": 10},
        {"section_id": 2, "section": "II SYNTH-B", "institution_id": 1, "academic_year_id": 2099,
         "day": "MON", "period": 1, "subject_code": "SYNTH101(L)", "subject_type": "L",
         "room": "R-LARGE", "room_capacity": 24, "student_count": 12, "faculty": "SYNTH-FAC-B", "faculty_id": 11},
    ], "FAIL"),
])
def test_hc13_requires_same_room_and_verified_combined_enrollment_capacity(rows, expected_status):
    requirement = _requirement(periods=1)
    snapshot = _snapshot([requirement])
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        rows, context={"approved_policy_snapshot": snapshot},
    )
    assert matrix["rules"]["HC-13"]["status"] == expected_status

