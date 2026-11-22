"""Approved quota policies must preserve canonical curriculum demand."""

import pytest
from fastapi import HTTPException

from app.api.v1.wizard_solve import _validate_weekly_quota_matches_source_demand


pytestmark = pytest.mark.no_db


def test_approved_weekly_quota_equal_to_source_demand_is_accepted():
    _validate_weekly_quota_matches_source_demand(
        section_name="II AIML-A",
        source_demand=36,
        approved_quota=36,
        working_demand=36,
    )


@pytest.mark.parametrize("approved_quota", [35, 37])
def test_approved_weekly_quota_mismatch_fails_closed_without_changing_source(
    approved_quota,
):
    source_subjects = [
        {"subject_code": "DS", "total_slots_needed": 18},
        {"subject_code": "OS", "total_slots_needed": 18},
    ]
    before = [dict(subject) for subject in source_subjects]

    with pytest.raises(HTTPException) as exc_info:
        _validate_weekly_quota_matches_source_demand(
            section_name="II AIML-A",
            source_demand=sum(row["total_slots_needed"] for row in source_subjects),
            approved_quota=approved_quota,
            working_demand=36,
        )

    assert exc_info.value.status_code == 422
    assert isinstance(exc_info.value.detail, dict)
    assert exc_info.value.detail["code"] == "APPROVED_WEEKLY_QUOTA_SOURCE_DEMAND_MISMATCH"
    assert exc_info.value.detail["canonical_source_demand"] == 36
    assert exc_info.value.detail["approved_weekly_quota"] == approved_quota
    assert source_subjects == before


def test_matching_quota_still_fails_if_earlier_normalization_changed_source_demand():
    with pytest.raises(HTTPException) as exc_info:
        _validate_weekly_quota_matches_source_demand(
            section_name="IV CSE-A",
            source_demand=39,
            approved_quota=39,
            working_demand=35,
        )

    assert isinstance(exc_info.value.detail, dict)
    assert exc_info.value.detail["code"] == "APPROVED_WEEKLY_QUOTA_SOURCE_DEMAND_MISMATCH"
    assert exc_info.value.detail["canonical_source_demand"] == 39
    assert exc_info.value.detail["current_solver_demand"] == 35


@pytest.mark.parametrize("approved_quota", [None, -1, True, 36.0])
def test_invalid_approved_weekly_quota_fails_closed(approved_quota):
    with pytest.raises(HTTPException) as exc_info:
        _validate_weekly_quota_matches_source_demand(
            section_name="II AIML-A",
            source_demand=36,
            approved_quota=approved_quota,
        )

    assert exc_info.value.status_code == 422
    assert isinstance(exc_info.value.detail, dict)
    assert exc_info.value.detail["code"] == "APPROVED_WEEKLY_QUOTA_INVALID"
