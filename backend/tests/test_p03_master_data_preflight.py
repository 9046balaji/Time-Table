import copy
import csv
from types import SimpleNamespace

import pytest

from app.services.p03_master_data_preflight import (
    audit_master_data,
    diagnose_missing_faculty_references,
    write_report,
)


def curriculum_row(**changes):
    row = {
        "canonical_key": "1:1:10:20:1:L",
        "institution_id": "1",
        "academic_year_id": "1",
        "section_id": "10",
        "section_name": "II TEST-A",
        "subject_id": "20",
        "subject_code": "CS101",
        "section_subject_id": "1",
        "component": "L",
        "activity_id": "1:L",
        "database_requirement_value": "3",
        "approved_contact_periods": "",
        "protected_empty_periods": "",
        "credit_only_value": "NOT_DERIVED",
        "faculty_id": "5",
        "co_faculty_ids": "[]",
        "recorded_span_override": "1",
        "status": "NEEDS_ACADEMIC_APPROVAL",
        "source": "section_subjects.id=1.lecture_slots_needed",
        "owner": "Curriculum coordinator / HoD",
        "acceptance": "Approved source evidence",
    }
    row.update(changes)
    return row


def cohort_row(**changes):
    row = {
        "code": "COMB_01",
        "institution_id": "1",
        "subject_code": "CS101",
        "sections": '["II TEST-A", "II TEST-B"]',
        "room_id": "50",
        "room_code": "R-50",
        "declared_attendance": "60",
        "recorded_capacity": "60",
        "shortfall": "0",
        "sum_unverified_section_strengths": "0",
        "status": "NEEDS_ACADEMIC_APPROVAL",
        "source": "cohort and room catalog",
        "owner": "Timetable committee",
        "next_action": "Verify authorized attendance",
        "acceptance": "Attendance does not exceed verified room capacity",
    }
    row.update(changes)
    return row


def test_missing_approved_demand_is_not_inferred_from_database_slots():
    report = audit_master_data([curriculum_row()], [cohort_row()])
    assert report["source_counts"]["curriculum_component_rows"] == 1
    assert report["approval_counts"]["approved_contact_period_rows_with_complete_evidence"] == 0
    assert report["unresolved_demand"][0]["database_requirement_value"] == "3"
    assert report["ready_for_solver_input"] is False


def test_component_rows_roll_up_to_distinct_section_subject_identity():
    lecture = curriculum_row()
    practical = curriculum_row(
        canonical_key="1:1:10:20:1:P", component="P", activity_id="1:P",
    )
    report = audit_master_data([lecture, practical], [cohort_row()])
    assert report["source_counts"]["curriculum_component_rows"] == 2
    assert report["source_counts"]["section_subject_identities"] == 1
    assert report["source_counts"]["section_identities"] == 1


def test_approved_demand_requires_value_status_and_provenance_fields():
    complete = curriculum_row(
        approved_contact_periods="3",
        status="APPROVED",
        approval_reference="POLICY-42",
        approved_by="committee-1",
        approved_at="2026-11-16T10:00:00+05:30",
    )
    report = audit_master_data([complete], [cohort_row()])
    assert report["approval_counts"]["approved_contact_period_rows_with_complete_evidence"] == 0
    assert report["approval_counts"]["approval_shaped_but_unverified_rows"] == 1
    assert report["ready_for_solver_input"] is False

    incomplete = curriculum_row(approved_contact_periods="3", status="APPROVED")
    report = audit_master_data([incomplete], [cohort_row()])
    assert report["approval_counts"]["unresolved_contact_period_rows"] == 1
    assert report["approval_counts"]["approval_shaped_but_unverified_rows"] == 0


def test_blank_faculty_reference_requires_explicit_state_and_trusted_exemption():
    report = audit_master_data([curriculum_row(faculty_id="")], [cohort_row()])
    assert report["faculty_counts"]["UNRESOLVED"] == 1
    assert report["unresolved_faculty"][0]["faculty_state"] == "UNRESOLVED"

    unassigned = curriculum_row(faculty_id="", faculty_state="UNASSIGNED")
    report = audit_master_data([unassigned], [cohort_row()])
    assert report["faculty_counts"]["UNASSIGNED"] == 1
    assert report["ready_for_solver_input"] is False

    exemption = curriculum_row(
        faculty_id="", faculty_state="APPROVED_EXEMPTION",
        faculty_exemption_id="EX-1", faculty_exemption_approval="signed approval",
    )
    report = audit_master_data([exemption], [cohort_row()])
    assert report["faculty_counts"]["APPROVED_EXEMPTION"] == 1
    assert report["unresolved_faculty"] == []
    # Demand is still unapproved in this fixture, so the whole input remains blocked.
    assert report["ready_for_solver_input"] is False


def test_capacity_shortfall_is_reported_and_never_corrected():
    row = cohort_row(declared_attendance="70", recorded_capacity="60", shortfall="10")
    report = audit_master_data([curriculum_row()], [row])
    assert report["capacity_counts"] == {"directives_with_shortfall": 1, "total_recorded_shortfall": 10}
    assert report["unresolved_capacity"][0]["recorded_capacity"] == 60
    assert report["unresolved_capacity"][0]["shortfall"] == 10


def test_inconsistent_capacity_math_is_rejected():
    with pytest.raises(ValueError, match="shortfall"):
        audit_master_data([curriculum_row()], [cohort_row(declared_attendance="70", shortfall="0")])


def test_duplicate_component_identity_is_rejected_without_mutating_inputs():
    original = curriculum_row()
    duplicate = copy.deepcopy(original)
    with pytest.raises(ValueError, match="duplicated"):
        audit_master_data([original, duplicate], [cohort_row()])
    assert original["status"] == "NEEDS_ACADEMIC_APPROVAL"


def test_duplicate_component_identity_is_rejected_even_with_a_different_key():
    first = curriculum_row()
    second = curriculum_row(canonical_key="different-label-same-component")
    with pytest.raises(ValueError, match="Duplicate section-subject component identity"):
        audit_master_data([first, second], [cohort_row()])


def test_cohort_ledger_requires_structured_members_and_positive_references():
    with pytest.raises(ValueError, match="JSON array"):
        audit_master_data([curriculum_row()], [cohort_row(sections="not-json")])
    with pytest.raises(ValueError, match="room_id"):
        audit_master_data([curriculum_row()], [cohort_row(room_id="0")])


def test_single_or_duplicate_cohort_members_are_reported_for_owner_review():
    report = audit_master_data(
        [curriculum_row()],
        [cohort_row(sections='["II TEST-A"]'), cohort_row(code="COMB_02", sections='["II TEST-B", "II TEST-B"]')],
    )
    assert {row["code"] for row in report["unresolved_cohort_identity"]} == {"COMB_01", "COMB_02"}
    assert report["blocking_counts"]["unresolved_cohort_identity"] == 2
    assert report["ready_for_solver_input"] is False


def test_owner_decision_queue_is_traceable_open_and_never_guesses(tmp_path):
    curriculum = curriculum_row(faculty_id="")
    cohorts = [
        cohort_row(
            sections='["II TEST-A"]', declared_attendance="70",
            recorded_capacity="60", shortfall="10",
        ),
    ]
    report = audit_master_data([curriculum], cohorts)

    queue = report["owner_decision_queue"]
    kinds = {item["finding_type"] for item in queue}
    assert kinds == {
        "UNRESOLVED_COMPONENT_DEMAND",
        "UNRESOLVED_FACULTY_ASSIGNMENT",
        "UNRESOLVED_VENUE_CAPACITY",
        "UNRESOLVED_COHORT_IDENTITY",
    }
    assert report["owner_decision_queue_count"] == len(queue) == 4
    for item in queue:
        assert item["decision_id"].startswith("P03-")
        assert item["source_reference"]
        assert item["source_provenance"]
        assert item["database_key"]
        assert item["owner"]
        assert item["resolution_status"] == "OPEN"
        assert item["decision_status"] == "UNSET"
        assert item["approved_value"] == ""
        assert item["approval_reference"] == ""
        assert item["approved_by"] == ""
        assert item["approved_at"] == ""
    assert report["ready_for_solver_input"] is False

    write_report(report, tmp_path)
    with (tmp_path / "owner_decision_queue.csv").open(encoding="utf-8", newline="") as source:
        written = list(csv.DictReader(source))
    assert len(written) == 4
    assert {item["finding_type"] for item in written} == kinds
    assert all(item["decision_status"] == "UNSET" for item in written)


def test_missing_faculty_diagnosis_separates_cap_signals_from_unknown_eligibility():
    rows = [
        {
            "canonical_key": "missing-lecture", "section_name": "II TEST-A",
            "section_id": "10",
            "subject_id": "20", "subject_code": "CS101", "component": "L",
            "faculty_id": "", "faculty_state": "UNASSIGNED", "activity_id": "20:L",
        },
        {
            "canonical_key": "missing-library", "section_name": "II TEST-A",
            "section_id": "10",
            "subject_id": "21", "subject_code": "LIBRARY", "component": "L",
            "faculty_id": "", "faculty_state": "UNASSIGNED", "activity_id": "LIBRARY",
        },
    ]
    assignments = [
        SimpleNamespace(
            subject_id=20, section_id=10, lecture_slots_needed=14, lecture_faculty_id=5,
            tutorial_slots_needed=0, tutorial_faculty_id=None,
            lab_slots_needed=0, lab_lead_faculty_id=None, lab_co_faculty_ids=[],
        ),
        SimpleNamespace(
            subject_id=20, section_id=12, lecture_slots_needed=6, lecture_faculty_id=6,
            tutorial_slots_needed=0, tutorial_faculty_id=None,
            lab_slots_needed=0, lab_lead_faculty_id=None, lab_co_faculty_ids=[],
        ),
        SimpleNamespace(
            subject_id=20, section_id=10, lecture_slots_needed=0, lecture_faculty_id=None,
            tutorial_slots_needed=2, tutorial_faculty_id=7,
            lab_slots_needed=0, lab_lead_faculty_id=None, lab_co_faculty_ids=[],
        ),
        SimpleNamespace(
            subject_id=20, section_id=10, lecture_slots_needed=3, lecture_faculty_id=None,
            tutorial_slots_needed=0, tutorial_faculty_id=None,
            lab_slots_needed=0, lab_lead_faculty_id=None, lab_co_faculty_ids=[],
        ),
    ]
    faculty = {
        5: SimpleNamespace(max_hours_per_week=12, availability=None),
        6: SimpleNamespace(max_hours_per_week=16, availability={"MON": [1, 2]}),
        7: SimpleNamespace(max_hours_per_week=16, availability=None),
    }
    subjects = {
        20: SimpleNamespace(code="CS101", slot_type="L"),
        21: SimpleNamespace(code="LIBRARY", slot_type="LIBRARY"),
    }

    report = diagnose_missing_faculty_references(
        rows, assignments, faculty_by_id=faculty, subjects_by_id=subjects,
    )

    lecture, library = report["items"]
    assert lecture["same_subject_component_reference_candidate_ids"] == [5, 6]
    assert lecture["same_subject_other_component_reference_ids"] == [7]
    assert lecture["candidate_capacity_signal"] == "SOME_REFERENCE_CANDIDATE_NUMERIC_DIFFERENCE_POSITIVE_UNIT_UNVERIFIED"
    assert [item["numeric_difference_cap_minus_linked_periods_unit_unverified"]
            for item in lecture["candidate_workload_evidence"]] == [-2, 10]
    assert {item["cap_period_unit_compatibility"] for item in lecture["candidate_workload_evidence"]} == {"UNVERIFIED"}
    assert lecture["qualification_status"] == "UNKNOWN_NOT_REPRESENTED_IN_SOURCE_SCHEMA"
    assert lecture["availability_status"] == "UNKNOWN_OR_NOT_COMPARED_WITH_OCCURRENCE_COORDINATES"
    assert lecture["section_or_time_conflict_status"] == "NOT_EVALUATED_NO_SCHEDULE_COORDINATES"
    assert lecture["root_cause_status"] == "UNDETERMINED_FROM_AVAILABLE_EVIDENCE"
    causes = lecture["cause_assessment"]
    assert causes["source_assignment"]["status"] == "COMPONENT_FACULTY_REFERENCE_BLANK"
    assert causes["source_assignment"]["meaning"].endswith("does not mean no eligible faculty exists.")
    assert causes["weekly_workload_limit"]["status"] == "NUMERIC_SIGNAL_ONLY_UNITS_AND_FULL_LOAD_UNVERIFIED"
    assert causes["section_teaching_limit"]["status"] == "SOURCE_DEMAND_RECORDED_LIMIT_AND_SCHEDULE_OCCUPANCY_UNKNOWN"
    section_evidence = lecture["section_source_demand_evidence"]
    assert section_evidence["section_id"] == 10
    assert section_evidence["assignment_row_count"] == 3
    assert section_evidence["recorded_periods_by_component"] == {"L": 17, "T": 2, "P": 0}
    assert section_evidence["recorded_total_periods"] == 19
    assert section_evidence["limit_status"] == "UNKNOWN_NO_APPROVED_PER_SECTION_LIMIT"
    assert section_evidence["schedule_occupancy_status"] == "UNKNOWN_NO_SCHEDULE_COORDINATES"
    assert causes["subject_eligibility"]["status"] == "NOT_ASSESSABLE_QUALIFICATION_MAP_MISSING"
    assert causes["faculty_availability"]["status"] == "NOT_ASSESSABLE_EFFECTIVE_AVAILABILITY_OR_OCCURRENCES_MISSING"
    assert causes["no_eligible_faculty"]["status"] == "NOT_ESTABLISHED"
    assert library["classification"] == "POTENTIAL_SELF_DIRECTED_REQUIRES_OWNER_CONFIRMATION"
    assert library["candidate_capacity_signal"] == "NO_SAME_SUBJECT_COMPONENT_REFERENCE_FOUND"
    assert report["qualification_data_available"] is False
    assert report["availability_candidate_count"] == 2
    assert report["availability_recorded_candidate_count"] == 1
    assert report["availability_unknown_candidate_count"] == 1
    assert report["availability_complete"] is False
