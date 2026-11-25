"""Roster boundaries for actual wizard source inputs."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.wizard_solve import _validate_selected_sections, _persisted_candidate_faculty_names


def test_unknown_or_inactive_section_is_not_fabricated():
    with pytest.raises(HTTPException) as exc:
        _validate_selected_sections(["II ACTIVE", "II MISSING"],
            [SimpleNamespace(name="II ACTIVE", strength=60)], False)
    assert exc.value.status_code == 422
    assert exc.value.detail["unavailable_sections"] == ["II MISSING"]


@pytest.mark.parametrize("strength", [None, 0, -1])
def test_staffed_generation_requires_recorded_positive_strength(strength):
    with pytest.raises(HTTPException) as exc:
        _validate_selected_sections(["II ACTIVE"], [SimpleNamespace(name="II ACTIVE", strength=strength)], False)
    assert exc.value.status_code == 422


def test_class_only_coverage_can_defer_enrollment():
    _validate_selected_sections(["II ACTIVE"], [SimpleNamespace(name="II ACTIVE", strength=None)], True)


def test_provisional_persistence_never_reintroduces_source_co_instructors():
    candidate = {"facultyNames": [], "faculty": ""}
    assert _persisted_candidate_faculty_names(candidate, ["Dr Co Instructor"], True) == []
    assert _persisted_candidate_faculty_names(candidate, ["Dr Co Instructor"], False) == ["Dr Co Instructor"]
    candidate = {"facultyNames": ["Dr Lead"], "faculty": "Dr Lead"}
    assert _persisted_candidate_faculty_names(candidate, ["Dr Co Instructor"], True) == []
    assert _persisted_candidate_faculty_names(candidate, ["Dr Co Instructor"], False) == ["Dr Lead"]
