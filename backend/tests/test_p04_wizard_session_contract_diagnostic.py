"""The legacy wizard must report P04's unavailable canonical snapshot plainly."""

import pytest

from app.services.wizard_session_contract_diagnostic import wizard_session_contract_diagnostic

pytestmark = pytest.mark.no_db


def test_legacy_wizard_reports_canonical_session_contract_unavailable_with_exact_gaps():
    diagnostic = wizard_session_contract_diagnostic()

    assert diagnostic["session_contract_status"] == "UNAVAILABLE_LEGACY"
    reasons = diagnostic["session_contract_unavailable_reasons"]
    assert isinstance(reasons, list)
    assert len(reasons) == 8
    assert any("does not produce a canonical session envelope" in reason for reason in reasons)
    assert any("expanded period-row projection and exact row links" in reason for reason in reasons)
    assert any("AcademicYear.start_date and end_date" in reason and "must not be guessed" in reason for reason in reasons)
    assert any("calendar ID/version" in reason for reason in reasons)
    assert any("SectionSubject component identity" in reason for reason in reasons)
    assert any("Incremental legacy rows" in reason and "source-component links" in reason for reason in reasons)
    assert any("Roomless provisional class-coverage" in reason and "requires venue_id" in reason for reason in reasons)
    assert any("intentionally has no assigned faculty" in reason and "requires faculty IDs" in reason for reason in reasons)


def test_wizard_response_schema_exposes_unavailable_status_without_claiming_snapshot():
    from app.schemas.wizard import WizardGenerationResponse

    fields = WizardGenerationResponse.model_fields
    assert fields["session_contract_status"].default == "UNAVAILABLE_LEGACY"
    assert "session_contract_unavailable_reasons" in fields
    assert "session_contract_snapshot" not in fields
