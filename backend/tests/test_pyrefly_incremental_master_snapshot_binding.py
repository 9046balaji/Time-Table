"""Regression coverage for incremental master-data snapshot persistence."""

import pytest

pytestmark = pytest.mark.no_db


def test_incremental_snapshot_is_bound_when_approved_policy_is_unavailable():
    from backend.app.api.v1.wizard_solve import _update_incremental_version_provenance
    from backend.app.services.wizard_generation_provenance import MASTER_DATA_SNAPSHOT_KEY

    diagnostics = {"reproducibility": {"input_snapshot_sha256": "f" * 64}}
    constraint_snapshot, manifest = _update_incremental_version_provenance(
        constraint_snapshot={"acceptance_profile": "STANDARD"},
        approved_policy_snapshot=None,
        solver_diagnostics=diagnostics,
        solver_source_snapshot={
            "institution_id": 7,
            "institution_input_revision": 0,
            "section_record_ids": [10],
            "academic_year_ids": [21],
            "section_inputs": [{"id": 10, "name": "SYNTHETIC-A", "strength": 30}],
            "course_inputs": [{"section_id": 10, "subject_id": 100, "lecture_slots": 1}],
            "room_inputs": [],
            "faculty_subject_map": {},
            "locked_sections": [],
        },
        solver_run_id=901,
        job_id="synthetic-incremental-run",
        version_id=77,
        source_revision="git:synthetic",
    )

    assert manifest["status"] == "HASHED"
    assert manifest["binding"]["version_id"] == 77
    assert manifest["binding"]["solver_certificate_sha256"] == "f" * 64
    assert constraint_snapshot["latest_master_data_snapshot_v1"] == manifest
    assert diagnostics[MASTER_DATA_SNAPSHOT_KEY] == manifest
    assert "incremental_policy_updates" not in constraint_snapshot
