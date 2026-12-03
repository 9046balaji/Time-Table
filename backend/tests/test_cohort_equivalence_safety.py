"""Course overlap must never manufacture academic equivalence."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.cohort_parity_reconciler import CohortParityReconciler
from backend.solver import combined_cohorts


@pytest.mark.parametrize("subject", ["22TP202", "22TP302X", "22TP", "", "DS"])
def test_unapproved_code_or_substring_cannot_authorize_joint_class(monkeypatch, subject):
    monkeypatch.setattr(combined_cohorts, "get_official_combined_cohort_directives", lambda: [{
        "id": "COMB_17", "primary_section": "A", "secondary_sections": ["B"],
        "subject_code": "22TP302", "subject_name": "Quantitative Aptitude",
    }])
    assert not combined_cohorts.is_authorized_combined_cohort("A", "B", subject, subject)
    assert combined_cohorts.get_official_combined_groups()[0]["subject_ids"] == [
        "22TP302", "Quantitative Aptitude",
    ]


def test_exact_directive_remains_authorized(monkeypatch):
    monkeypatch.setattr(combined_cohorts, "get_official_combined_cohort_directives", lambda: [{
        "id": "X", "primary_section": "A", "secondary_sections": ["B"],
        "subject_code": "22CS201", "subject_name": "Database Management Systems",
    }])
    assert combined_cohorts.is_authorized_combined_cohort("A", "B", "22CS201", "22CS201")


def test_joint_room_requires_the_directive_room(monkeypatch):
    monkeypatch.setattr(combined_cohorts, "get_official_combined_groups", lambda: [
        {"section_ids": ["A", "B"], "subject_ids": ["22CS201"], "room_id": "607"}
    ])
    assert combined_cohorts.is_authorized_combined_cohort("A", "B", "22CS201", "22CS201", room="607")
    assert not combined_cohorts.is_authorized_combined_cohort("A", "B", "22CS201", "22CS201", room="608")


def result(rows):
    return SimpleNamespace(fetchall=lambda: rows)


@pytest.mark.asyncio
async def test_shared_courses_are_sorted_review_candidates_not_equivalences():
    directive = SimpleNamespace(code="X", subject_code="MISSING", subject_name="Target",
                                primary_section_name="A", secondary_section_names=["B"])
    courses = [
        SimpleNamespace(section_name="A", code="Z", full_name="Z course"),
        SimpleNamespace(section_name="A", code="A", full_name="A course"),
        SimpleNamespace(section_name="B", code="A", full_name="A course"),
        SimpleNamespace(section_name="B", code="Z", full_name="Z course"),
    ]
    db = SimpleNamespace(execute=AsyncMock(side_effect=[result([directive]), result(courses)]))
    report = await CohortParityReconciler.reconcile_cohort_directives(db, institution_id=2)
    assert report["aligned_by_curriculum_count"] == 0
    assert report["review_required_count"] == 1
    assert report["academic_equivalence_approved"] is False
    finding = report["findings"][0]
    assert finding["status"] == "REVIEW_REQUIRED"
    assert finding["shared_courses"] == ["A", "Z"]
    assert finding["recommended_aligned_code"] is None
    assert db.execute.await_count == 2  # directive query plus one batched section-course query
    for call in db.execute.call_args_list:
        assert call.args[1]["inst_id"] == 2


@pytest.mark.asyncio
async def test_single_member_does_not_pass_directive():
    directive = SimpleNamespace(code="X", subject_code="A", subject_name="Course",
                                primary_section_name="A", secondary_section_names=[])
    db = SimpleNamespace(execute=AsyncMock(side_effect=[
        result([directive]),
        result([SimpleNamespace(section_name="A", code="A", full_name="Course")]),
    ]))
    report = await CohortParityReconciler.reconcile_cohort_directives(db)
    assert report["exact_pass_count"] == 0
    assert report["findings"][0]["status"] == "CURRICULUM_MISMATCH"


@pytest.mark.asyncio
@pytest.mark.parametrize("institution_id", [0, -1, True, "1"])
async def test_invalid_institution_rejected_before_queries(institution_id):
    db = SimpleNamespace(execute=AsyncMock())
    with pytest.raises(ValueError):
        await CohortParityReconciler.reconcile_cohort_directives(db, institution_id)
    db.execute.assert_not_called()
