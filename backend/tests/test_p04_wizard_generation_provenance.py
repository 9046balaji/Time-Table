"""Hash-only wizard provenance persistence envelope; no database fixtures."""

import pytest

from backend.app.services.wizard_generation_provenance import (
    GENERATION_PROVENANCE_KEY,
    add_wizard_generation_provenance,
    build_wizard_generation_provenance,
)
from backend.solver.diagnostics import canonical_snapshot_sha256


pytestmark = pytest.mark.no_db


def _provenance():
    value = {
        "schema_version": 1,
        "tenant": {"institution_id": 7, "status": "tenant_context_matches_resolved_institution"},
        "request": {
            "status": "hashed_validated_request",
            "validated_request_sha256": "1" * 64,
            "raw_request": {"student_names": ["must-not-persist"]},
        },
        "policy": {
            "status": "verified_approved_snapshot",
            "policy_sha256": "2" * 64,
            "academic_year_id": 21,
            "source": "database_verified_p02_events",
            "institutional_authority_status": "not_established_by_hash_provenance",
        },
        "calendar": {
            "status": "verified_calendar_snapshot",
            "calendar_sha256": "3" * 64,
            "teaching_slot_count": 48,
            "blocked_interval_count": 2,
            "raw_calendar": {"student_names": ["must-not-persist"]},
        },
        "source": {
            "status": "hashed_derived_solver_inputs",
            "solver_input_sha256": "4" * 64,
            "solver_input_hash_status": "available_from_solver",
            "derived_solver_input_sha256": "5" * 64,
            "derived_solver_input_hash_status": "available",
            "snapshot_id": None,
            "snapshot_id_status": "unavailable_no_immutable_master_data_snapshot_id",
            "repository_revision": None,
            "repository_revision_status": "unavailable_not_resolved_by_generation_request",
        },
    }
    value["provenance_sha256"] = canonical_snapshot_sha256(value)
    return value


def test_generation_provenance_envelope_verifies_digest_and_keeps_hashes_only():
    safe = build_wizard_generation_provenance({"api_provenance": _provenance()})

    assert safe["status"] == "HASHED_PROVENANCE_AVAILABLE"
    assert safe["integrity_status"] == "VERIFIED"
    assert safe["api_provenance_sha256"] == _provenance()["provenance_sha256"]
    assert safe["request"]["validated_request_sha256"] == "1" * 64
    assert safe["policy"]["policy_sha256"] == "2" * 64
    assert safe["calendar"]["calendar_sha256"] == "3" * 64
    assert safe["calendar"]["teaching_slot_count"] == 48
    assert safe["source"]["derived_solver_input_sha256"] == "5" * 64
    assert safe["source"]["snapshot_id_status"].startswith("unavailable_")
    assert "raw_request" not in safe["request"]
    assert "raw_calendar" not in safe["calendar"]
    assert "institution_id" not in safe
    assert "academic_year_id" not in safe["policy"]
    assert "repository_revision" not in safe["source"]


def test_generation_provenance_rejects_tampered_digest_and_does_not_copy_raw_inputs():
    source = _provenance()
    source["calendar"]["calendar_sha256"] = "f" * 64
    safe = build_wizard_generation_provenance({"api_provenance": source})

    assert safe["status"] == "PROVENANCE_UNVERIFIED"
    assert safe["integrity_status"] == "INVALID"
    assert safe["api_provenance_sha256"] is None
    assert safe["calendar"]["calendar_sha256"] == "f" * 64
    assert "raw_request" not in safe["request"]
    assert "raw_calendar" not in safe["calendar"]


def test_generation_provenance_sanitizes_noncanonical_status_text():
    source = _provenance()
    source["calendar"]["status"] = "error: database secret must-not-persist"
    source["provenance_sha256"] = canonical_snapshot_sha256(
        {key: value for key, value in source.items() if key != "provenance_sha256"}
    )

    safe = build_wizard_generation_provenance({"api_provenance": source})

    assert safe["integrity_status"] == "VERIFIED"
    assert safe["calendar"]["status"] == "unavailable_noncanonical_status"
    assert "secret" not in str(safe)


def test_generation_provenance_missing_diagnostics_is_explicitly_unavailable():
    safe = build_wizard_generation_provenance({"solver_diagnostics": {}})

    assert safe["status"] == "UNAVAILABLE"
    assert safe["integrity_status"] == "NOT_CHECKED"
    assert safe["reason"] == "api_provenance_missing"
    assert safe["calendar"]["calendar_sha256"] is None
    assert safe["source"]["derived_solver_input_sha256"] is None


def test_generation_provenance_addition_preserves_profile_without_mutating_input():
    existing = {"acceptance_profile": "CLASS_COMPLETE_ROOM_PENDING", "policy": {"sha": "abc"}}
    result = add_wizard_generation_provenance(existing, {"api_provenance": _provenance()})

    assert result is not existing
    assert result["acceptance_profile"] == existing["acceptance_profile"]
    assert result["policy"] == existing["policy"]
    assert result[GENERATION_PROVENANCE_KEY]["integrity_status"] == "VERIFIED"
    assert GENERATION_PROVENANCE_KEY not in existing

