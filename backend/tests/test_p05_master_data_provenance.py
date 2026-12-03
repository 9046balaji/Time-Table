"""Integrity contract for hash-only master-data provenance snapshots."""

import pytest
from fastapi import HTTPException

from backend.app.services.version_lifecycle_service import _validate_master_data_snapshot_integrity
from backend.app.services.wizard_generation_provenance import (
    MASTER_DATA_SNAPSHOT_KEY,
    append_master_data_snapshot_history,
    add_incremental_policy_update,
    add_master_data_snapshot,
    verify_master_data_snapshot,
)


pytestmark = pytest.mark.no_db


def _source():
    return {
        "institution_id": 7,
        "institution_input_revision": 0,
        "section_record_ids": [10],
        "academic_year_ids": [21],
        "section_inputs": [{"id": 10, "name": "CSE-A", "strength": 62}],
        "course_inputs": [{"section_id": 10, "subject_id": 100, "lecture_slots": 3}],
        "room_inputs": [{"id": 500, "code": "LAB-1", "capacity": 40, "kind": "LAB"}],
        "faculty_subject_map": {"faculty-1": [100]},
        "faculty_weekly_caps": {"faculty-1": 18},
        "faculty_daily_caps": {"faculty-1": 4},
        "faculty_availability": {"faculty-1": {"MON": [1, 2]}},
        "faculty_cadres": {"faculty-1": "ASSISTANT_PROFESSOR"},
        "blocked_faculty_slots": [],
        "blocked_room_slots": [],
        "combined_groups": [],
        "approved_policy_sha256": "a" * 64,
        "solver_config": {"max_time_seconds": 30},
        "locked_sections": [],
    }


def test_master_data_snapshot_hashes_demand_resources_assignments_and_policy_without_copying_rows():
    base = {"acceptance_profile": "STANDARD"}
    result = add_master_data_snapshot(
        base,
        _source(),
        job_id="job-123",
        version_id=77,
        solver_certificate_sha256="b" * 64,
        source_revision="git:abc123",
    )
    manifest = result[MASTER_DATA_SNAPSHOT_KEY]

    assert result is not base
    assert MASTER_DATA_SNAPSHOT_KEY not in base
    assert manifest["status"] == "HASHED"
    assert manifest["source_sha256"]
    assert manifest["groups"]["section_demand"]["status"] == "HASHED"
    assert manifest["groups"]["faculty_and_availability"]["status"] == "HASHED"
    assert manifest["groups"]["rooms_and_profiles"]["status"] == "HASHED"
    assert manifest["groups"]["subject_profiles_and_assignments"]["status"] == "HASHED"
    assert manifest["groups"]["policy_and_constraints"]["status"] == "HASHED"
    assert manifest["binding"] == {
        "job_id": "job-123",
        "version_id": 77,
        "solver_certificate_sha256": "b" * 64,
        "certificate_status": "BOUND",
        "source_revision": "git:abc123",
        "source_revision_status": "AVAILABLE_FROM_BUILD_ENV",
        "institution_input_revision": 0,
        "institution_input_revision_status": "BOUND",
    }
    assert "CSE-A" not in str(manifest)
    assert "faculty-1" not in str(manifest)
    assert verify_master_data_snapshot(manifest)
    _validate_master_data_snapshot_integrity(result, version_id=77)


def test_master_data_snapshot_digest_detects_payload_and_binding_tampering():
    original = add_master_data_snapshot(None, _source(), job_id="job-123", version_id=77)[MASTER_DATA_SNAPSHOT_KEY]

    altered_source = {**original, "source_sha256": "f" * 64}
    altered_binding = {**original, "binding": {**original["binding"], "version_id": 78}}

    assert not verify_master_data_snapshot(altered_source)
    assert not verify_master_data_snapshot(altered_binding)
    with pytest.raises(HTTPException) as raised:
        _validate_master_data_snapshot_integrity({MASTER_DATA_SNAPSHOT_KEY: altered_source})
    assert raised.value.status_code == 422
    assert "MASTER_DATA_SNAPSHOT_TAMPERED" in raised.value.detail


def test_master_data_snapshot_unavailable_inputs_are_explicit_and_legacy_remains_accepted():
    snapshot = add_master_data_snapshot(
        None, {}, solver_certificate_sha256="c" * 64,
    )[MASTER_DATA_SNAPSHOT_KEY]

    assert snapshot["status"] == "UNAVAILABLE"
    assert "complete_solver_source" in snapshot["unavailable_groups"]
    assert not verify_master_data_snapshot(snapshot)
    with pytest.raises(HTTPException) as raised:
        _validate_master_data_snapshot_integrity({MASTER_DATA_SNAPSHOT_KEY: snapshot})
    assert raised.value.status_code == 422
    assert "MASTER_DATA_SNAPSHOT_TAMPERED" in raised.value.detail
    _validate_master_data_snapshot_integrity({"approved_policy_sha256": "c" * 64})


def test_v1_master_data_manifest_without_tenant_revision_fails_closed():
    source = _source()
    source.pop("institution_input_revision")
    manifest = add_master_data_snapshot(
        None, source, solver_certificate_sha256="c" * 64,
    )[MASTER_DATA_SNAPSHOT_KEY]

    assert not verify_master_data_snapshot(manifest)
    with pytest.raises(HTTPException) as raised:
        _validate_master_data_snapshot_integrity({MASTER_DATA_SNAPSHOT_KEY: manifest})
    assert raised.value.status_code == 422
    assert "MASTER_DATA_SNAPSHOT_TAMPERED" in raised.value.detail


def test_publish_integrity_requires_the_same_version_binding():
    snapshot = add_master_data_snapshot(
        None,
        _source(),
        job_id="job-456",
        version_id=77,
        solver_certificate_sha256="d" * 64,
        source_revision="git:abc123",
    )

    with pytest.raises(HTTPException) as raised:
        _validate_master_data_snapshot_integrity(snapshot, version_id=78)
    assert raised.value.status_code == 422
    assert "MASTER_DATA_VERSION_BINDING_MISMATCH" in raised.value.detail


def test_incremental_master_snapshot_advances_head_and_keeps_prior_digest_history():
    first = add_master_data_snapshot(
        None, _source(), job_id="job-1", version_id=77,
        solver_certificate_sha256="1" * 64, source_revision="git:first",
    )[MASTER_DATA_SNAPSHOT_KEY]
    version_snapshot = append_master_data_snapshot_history(
        {MASTER_DATA_SNAPSHOT_KEY: first}, first,
    )
    updated_source = _source()
    updated_source["faculty_availability"] = {"faculty-1": {"MON": [3]}}
    second = add_master_data_snapshot(
        None, updated_source, job_id="job-2", version_id=77,
        solver_certificate_sha256="2" * 64, source_revision="git:second",
    )[MASTER_DATA_SNAPSHOT_KEY]
    updated = append_master_data_snapshot_history(version_snapshot, second)

    assert updated[MASTER_DATA_SNAPSHOT_KEY] == first
    assert updated["latest_master_data_snapshot_v1"] == second
    assert [item["snapshot_sha256"] for item in updated["master_data_snapshot_history_v1"]] == [
        first["snapshot_sha256"], second["snapshot_sha256"],
    ]
    _validate_master_data_snapshot_integrity(updated, version_id=77)

    tampered_history = {**updated, "master_data_snapshot_history_v1": [second]}
    with pytest.raises(HTTPException) as raised:
        _validate_master_data_snapshot_integrity(tampered_history, version_id=77)
    assert "MASTER_DATA_SNAPSHOT_TAMPERED" in raised.value.detail


def test_master_data_snapshot_change_isolated_to_source_group_hashes():
    original = add_master_data_snapshot(None, _source())[MASTER_DATA_SNAPSHOT_KEY]
    changed = _source()
    changed["faculty_availability"] = {"faculty-1": {"MON": [3]}}
    updated = add_master_data_snapshot(None, changed)[MASTER_DATA_SNAPSHOT_KEY]

    assert original["groups"]["section_demand"]["sha256"] == updated["groups"]["section_demand"]["sha256"]
    assert original["groups"]["rooms_and_profiles"]["sha256"] == updated["groups"]["rooms_and_profiles"]["sha256"]
    assert original["groups"]["faculty_and_availability"]["sha256"] != updated["groups"]["faculty_and_availability"]["sha256"]
    assert original["source_sha256"] != updated["source_sha256"]


def test_incremental_policy_update_appends_without_replacing_original_immutable_provenance():
    original_master = add_master_data_snapshot(None, _source())[MASTER_DATA_SNAPSHOT_KEY]
    base = {
        "approved_policy_sha256": "c" * 64,
        "approved_policy_provenance": "database_verified_p02_events",
        MASTER_DATA_SNAPSHOT_KEY: original_master,
        "generation_provenance_v1": {"api_provenance_sha256": "d" * 64},
    }

    updated = add_incremental_policy_update(
        base,
        solver_run_id=901,
        policy_sha256="e" * 64,
        policy_provenance="database_verified_p02_events",
        academic_year_id=21,
    )

    assert updated is not base
    assert updated["approved_policy_sha256"] == "c" * 64
    assert updated["approved_policy_provenance"] == "database_verified_p02_events"
    assert updated["generation_provenance_v1"] == base["generation_provenance_v1"]
    assert updated[MASTER_DATA_SNAPSHOT_KEY] == original_master
    assert updated["incremental_policy_updates"] == [{
        "solver_run_id": 901,
        "approved_policy_sha256": "e" * 64,
        "approved_policy_provenance": "database_verified_p02_events",
        "academic_year_id": 21,
    }]
    assert "incremental_policy_updates" not in base


def test_wizard_generation_provenance_binds_master_input_manifest_to_job_and_solver_hash(monkeypatch):
    from backend.app.api.v1.wizard_solve import _bind_solver_diagnostic_provenance

    monkeypatch.setenv("TIMETABLE_SOLVER_SOURCE_REVISION", "git:unit-test")
    result = {"solver_diagnostics": {"reproducibility": {"input_snapshot_sha256": "f" * 64}}}

    class _Request:
        @staticmethod
        def model_dump(**_kwargs):
            return {"sections": ["CSE-A"]}

    _bind_solver_diagnostic_provenance(
        result,
        request=_Request(),
        institution_id=7,
        tenant_context_id=7,
        approved_policy_snapshot=None,
        policy_compile_error=None,
        calendar_status="verified_calendar_snapshot",
        time_slots=[{"id": 1, "day": "MON", "period": 1}],
        blocked_calendar_intervals=[],
        solver_source_snapshot=_source(),
        job_id="job-456",
    )

    manifest = result["solver_diagnostics"][MASTER_DATA_SNAPSHOT_KEY]
    assert manifest["status"] == "HASHED"
    assert manifest["binding"]["job_id"] == "job-456"
    assert manifest["binding"]["version_id"] is None
    assert manifest["binding"]["solver_certificate_sha256"] == "f" * 64
    assert manifest["binding"]["source_revision"] == "git:unit-test"
    assert result["solver_diagnostics"]["api_provenance"]["source"]["repository_revision"] == "git:unit-test"
    assert verify_master_data_snapshot(manifest)
