"""Roster boundaries for actual wizard source inputs."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.wizard_solve import (
    _configured_section_year_level,
    _configured_effective_faculty_cap,
    _configured_daily_faculty_cap,
    _is_pseudo_or_section_faculty,
    _validate_selected_sections,
    _persisted_candidate_faculty_names,
)


@pytest.mark.parametrize(
    ("section", "expected"),
    [
        (SimpleNamespace(year_level=8, name="II OLD LABEL"), 8),
        (SimpleNamespace(year_level=4, name="Year 2 MISLEADING LABEL"), 4),
        (SimpleNamespace(year_level=None, name="IV NAME ONLY"), None),
        (SimpleNamespace(name="Year 2 NAME ONLY"), None),
        (SimpleNamespace(year_level=0, name="IV INVALID LEVEL"), None),
    ],
)
def test_wizard_policy_scope_uses_only_explicit_positive_year_level(section, expected):
    assert _configured_section_year_level(section) == expected


def test_wizard_faculty_identity_uses_exact_tenant_section_names_not_branch_patterns():
    section_names = {"year 8 bio-x"}

    assert _is_pseudo_or_section_faculty("Year 8 BIO-X", section_names)
    assert not _is_pseudo_or_section_faculty("Dr. AIML Specialist", section_names)
    assert not _is_pseudo_or_section_faculty("I. T. Reddy", section_names)
    assert not _is_pseudo_or_section_faculty("123 Dr. T. Reddy", section_names)
    assert not _is_pseudo_or_section_faculty("Registrar: Dr. T. Reddy", section_names)
    assert _is_pseudo_or_section_faculty("Mentor (Year 8 BIO-X)", section_names)


@pytest.mark.parametrize(
    ("max_hours", "relief_hours", "expected"),
    [(3, 0, 3), (48, 0, 48), (60, 12, 48), (18, 18, 0)],
)
def test_wizard_uses_persisted_faculty_cap_and_relief(max_hours, relief_hours, expected):
    assert _configured_effective_faculty_cap(max_hours, relief_hours) == expected


@pytest.mark.parametrize(("max_hours", "relief_hours"), [(None, 0), (0, 0), (12, -1), (8, 9)])
def test_wizard_rejects_invalid_faculty_cap_instead_of_using_a_default(max_hours, relief_hours):
    with pytest.raises(ValueError):
        _configured_effective_faculty_cap(max_hours, relief_hours)


@pytest.mark.parametrize("max_daily", [None, 0, -1, "5"])
def test_wizard_rejects_missing_or_invalid_daily_faculty_cap(max_daily):
    with pytest.raises(ValueError):
        _configured_daily_faculty_cap(max_daily)


def test_unknown_or_inactive_section_is_not_fabricated():
    with pytest.raises(HTTPException) as exc:
        _validate_selected_sections(["II ACTIVE", "II MISSING"],
            [SimpleNamespace(name="II ACTIVE", strength=60)], False)
    assert exc.value.status_code == 422
    detail = exc.value.detail
    assert isinstance(detail, dict)
    assert detail["unavailable_sections"] == ["II MISSING"]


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
