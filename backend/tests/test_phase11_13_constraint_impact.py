"""Focused tests for Phase 11/13 ConstraintService enforcement classification and impact endpoint."""

import pytest

from app.services.constraint_service import ConstraintService


@pytest.mark.no_db
def test_constraint_enforcement_classification_matches_coverage_contract():
    assert ConstraintService.classify_enforcement_mode("HC-01") == "EXECUTABLE_HARD"
    assert ConstraintService.classify_enforcement_mode("SC-05") == "EXECUTABLE_SOFT"
    assert ConstraintService.classify_enforcement_mode("SC-03") == "ADVISORY"
    assert ConstraintService.classify_enforcement_mode("QUOTA-01") == "EXECUTABLE_SOFT"
    assert ConstraintService.classify_enforcement_mode("QUOTA-04") == "REFERENCE_METADATA"
    assert ConstraintService.classify_enforcement_mode("GRID-01") == "REFERENCE_METADATA"
    assert ConstraintService.classify_enforcement_mode("CADRE-01") == "REFERENCE_METADATA"
    assert ConstraintService.classify_enforcement_mode("TYPO-01") == "REFERENCE_METADATA"
    assert ConstraintService.classify_enforcement_mode("CUSTOM-1", is_custom=True) == "EXECUTABLE_CUSTOM"


@pytest.mark.asyncio
async def test_get_constraint_impact_returns_tenant_counts_and_mode(async_db_session):
    svc = ConstraintService(async_db_session)
    await svc.ensure_baseline_seeded()
    impact = await svc.get_constraint_impact("HC-01")
    assert impact["code"] == "HC-01"
    assert impact["enforcement_mode"] == "EXECUTABLE_HARD"
    assert impact["affected_sections"] >= 0
    assert impact["affected_faculty"] >= 0
    assert impact["affected_rooms"] >= 0
