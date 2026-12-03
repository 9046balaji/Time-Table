from types import SimpleNamespace

import pytest

from app.services.institution_service import _elective_basket_coverage_issues, _lab_batch_coverage_issues


@pytest.mark.parametrize(
    ("batches", "expected_code"),
    [
        ([], "MISSING_LAB_BATCHES"),
        ([{"batch_name": "B1", "student_count": 60}], "INVALID_LAB_BATCHES"),
        ([{"batch_name": "B1", "student_count": 20}, {"batch_name": "B2", "student_count": 20}], "INCOMPLETE_LAB_BATCH_COVERAGE"),
        ([{"batch_name": "B1", "student_count": 30}, {"batch_name": "B1", "student_count": 30}], "INVALID_LAB_BATCHES"),
        ([{"batch_name": "B1", "student_count": 31}, {"batch_name": "B2", "student_count": 30}], "INVALID_LAB_BATCHES"),
        ([{"batch_name": "B1", "student_count": 36}, {"batch_name": "B2", "student_count": 24}], "INVALID_LAB_BATCHES"),
    ],
)
def test_required_lab_batches_fail_closed_on_missing_or_bad_coverage(batches, expected_code):
    section = SimpleNamespace(id=10, name="II-A", strength=60)
    assignment = SimpleNamespace(section_id=10, subject_id=20, lab_slots_needed=2)

    issues = _lab_batch_coverage_issues(
        sections=[section],
        section_subject_rows=[assignment],
        subject_profiles={20: {"lab_batch_required": True}},
        batches_by_section={10: batches},
        subject_codes={20: "CS301L"},
        max_lab_capacity=35,
    )

    assert [issue["code"] for issue in issues] == [expected_code]
    assert "II-A · CS301L" in issues[0]["message"]


def test_required_lab_batch_coverage_accepts_exact_two_batch_split():
    issues = _lab_batch_coverage_issues(
        sections=[SimpleNamespace(id=10, name="II-A", strength=60)],
        section_subject_rows=[SimpleNamespace(section_id=10, subject_id=20, lab_slots_needed=2)],
        subject_profiles={20: {"lab_batch_required": True}},
        batches_by_section={10: [
            {"batch_name": "B1", "student_count": 30},
            {"batch_name": "B2", "student_count": 30},
        ]},
        subject_codes={20: "CS301L"},
        max_lab_capacity=35,
    )

    assert issues == []


def test_non_lab_course_does_not_require_batches_even_when_profile_is_marked():
    issues = _lab_batch_coverage_issues(
        sections=[SimpleNamespace(id=10, name="II-A", strength=60)],
        section_subject_rows=[SimpleNamespace(section_id=10, subject_id=20, lab_slots_needed=0)],
        subject_profiles={20: {"lab_batch_required": True}},
        batches_by_section={},
        subject_codes={20: "CS301L"},
        max_lab_capacity=35,
    )

    assert issues == []


@pytest.mark.parametrize("subject_ids", [[], [21]])
def test_active_elective_basket_requires_two_subjects_for_solver_synchronization(subject_ids):
    issues = _elective_basket_coverage_issues([
        {"code": "PE-A", "subject_ids": subject_ids, "is_active": True},
    ])

    assert len(issues) == 1
    assert issues[0]["code"] == "INCOMPLETE_ELECTIVE_BASKET"
    assert "at least two subjects" in issues[0]["message"]


def test_complete_or_inactive_elective_basket_does_not_block_readiness():
    issues = _elective_basket_coverage_issues([
        {"code": "PE-A", "subject_ids": [21, 22], "is_active": True},
        {"code": "PE-DRAFT", "subject_ids": [], "is_active": False},
    ])

    assert issues == []
