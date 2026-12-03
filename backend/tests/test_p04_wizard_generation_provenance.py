"""Hash-only wizard provenance persistence envelope; no database fixtures."""

import pytest
from fastapi import HTTPException

from backend.app.services.wizard_generation_provenance import (
    GENERATION_PROVENANCE_KEY,
    add_wizard_generation_provenance,
    build_period_config_snapshot,
    build_wizard_generation_provenance,
    verify_period_config_snapshot,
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


def test_period_config_snapshot_binds_year_shift_times_and_detects_tampering():
    snapshot = build_period_config_snapshot(
        institution_id=7,
        academic_year_id=21,
        shift_code=" morning ",
        calendar_status="persisted_tenant_institution_and_time_slot_rows",
        teaching_slots=[
            {
                "id": 101,
                "shift_id": "MORNING",
                "day": "MON",
                "period": 1,
                "slot_name": "P1",
                "start_time": "08:00",
                "end_time": "08:50",
                "duration_minutes": 50,
                "is_blocked": False,
            }
        ],
        blocked_intervals=[
            {
                "id": 102,
                "shift_id": "MORNING",
                "day": "MON",
                "period": None,
                "slot_name": "LUNCH",
                "start_time": "12:10",
                "end_time": "13:00",
                "duration_minutes": 50,
                "interval_type": "MEAL_INTERVAL",
                "is_blocked": True,
            }
        ],
    )

    assert snapshot["academic_year_id"] == 21
    assert snapshot["shift_code"] == "MORNING"
    assert snapshot["teaching_slots"][0]["start_time"] == "08:00"
    assert verify_period_config_snapshot(snapshot)

    tampered = {**snapshot, "teaching_slots": [{**snapshot["teaching_slots"][0], "start_time": "08:10"}]}
    assert not verify_period_config_snapshot(tampered)

    from backend.app.services.version_lifecycle_service import _validate_calendar_snapshot_integrity

    with pytest.raises(HTTPException) as raised:
        _validate_calendar_snapshot_integrity(tampered)
    assert raised.value.status_code == 422
    assert "CALENDAR_SNAPSHOT_TAMPERED" in raised.value.detail


def test_multi_shift_calendar_snapshot_preserves_duplicate_coordinates_and_binds_each_shift():
    from backend.app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot

    snapshot = build_multi_shift_period_config_snapshot(
        institution_id=7,
        academic_year_id=21,
        calendar_status="DYNAMIC",
        shift_calendars={
            " morning ": {
                "teaching_slots": [{
                    "shift_id": "MORNING", "day": "MON", "period": 1,
                    "start_time": "08:00", "end_time": "08:50",
                }],
                "blocked_intervals": [{
                    "shift_id": "MORNING", "day": "MON", "period": None,
                    "slot_name": "Morning break", "start_time": "08:50", "end_time": "09:00",
                }],
            },
            "EVENING": {
                "teaching_slots": [{
                    "shift_id": "EVENING", "day": "MON", "period": 1,
                    "start_time": "14:00", "end_time": "14:50",
                }],
                "blocked_intervals": [],
            },
        },
    )

    assert snapshot["schema_version"] == 2
    assert set(snapshot["shift_calendars"]) == {"EVENING", "MORNING"}
    morning = snapshot["shift_calendars"]["MORNING"]["teaching_slots"][0]
    evening = snapshot["shift_calendars"]["EVENING"]["teaching_slots"][0]
    assert (morning["day"], morning["period"]) == (evening["day"], evening["period"])
    assert (morning["start_time"], evening["start_time"]) == ("08:00", "14:00")
    assert snapshot["shift_calendars"]["MORNING"]["blocked_intervals"][0]["shift_id"] == "MORNING"
    assert verify_period_config_snapshot(snapshot)

    tampered = {
        **snapshot,
        "shift_calendars": {
            **snapshot["shift_calendars"],
            "EVENING": {
                **snapshot["shift_calendars"]["EVENING"],
                "teaching_slots": [{
                    **snapshot["shift_calendars"]["EVENING"]["teaching_slots"][0],
                    "start_time": "15:00",
                }],
            },
        },
    }
    assert not verify_period_config_snapshot(tampered)


def test_multi_shift_calendar_snapshot_rejects_rows_owned_by_another_shift():
    from backend.app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot

    with pytest.raises(ValueError, match="different shift"):
        build_multi_shift_period_config_snapshot(
            institution_id=7,
            academic_year_id=21,
            calendar_status="DYNAMIC",
            shift_calendars={
                "MORNING": {
                    "teaching_slots": [{
                        "shift_id": "EVENING", "day": "MON", "period": 1,
                        "start_time": "08:00", "end_time": "08:50",
                    }],
                    "blocked_intervals": [],
                },
            },
        )


def test_legacy_calendar_snapshot_shapes_remain_publish_compatible():
    from backend.app.services.version_lifecycle_service import _validate_calendar_snapshot_integrity

    _validate_calendar_snapshot_integrity({"daily_periods": 8, "lunch": "12:40-13:40"})

