import json

from app.services.wizard_diagnostic_payload import (
    bounded_agent_findings,
    bounded_candidate_entries,
    bounded_constraint_matrix,
    bounded_solver_diagnostic_fields,
    bounded_stage_manifest,
)


def test_candidate_summary_has_stable_count_hash_and_bounded_nonfaculty_preview():
    rows = [
        {"section": f"II SYN-{index}", "day": "MON", "period": index, "subject": "CS101",
         "faculty": f"Sensitive faculty {index}", "faculty_id": index, "extra": "x" * 5000}
        for index in range(100)
    ]
    first = bounded_candidate_entries(rows)
    second = bounded_candidate_entries(rows)

    assert first == second
    assert first["row_count"] == 100
    assert len(first["rows_sha256"]) == 64
    assert len(first["preview"]) == 12
    assert first["preview_omitted_count"] == 88
    assert all("faculty" not in row and "extra" not in row for row in first["preview"])
    assert len(json.dumps(first)) < 10_000


def test_stage_summary_omits_nested_solver_diagnostics_but_keeps_attempt_statuses():
    manifest = [{
        "stage": 1,
        "sections": ["II A"],
        "status": "PARTIAL",
        "entries": 4,
        "runtime_seconds": 2.3,
        "selected_attempt": 2,
        "status_demotion_reasons": {
            "schema_version": 1, "engine_status": "OPTIMAL", "returned_status": "PARTIAL",
            "reasons": ["DEMAND_LEDGER_INCOMPLETE"],
            "demand_ledger": {"is_complete": False, "total_unscheduled_periods": 2},
            "inherited_hc10_conflicts": {"count": 0, "examples": [], "examples_omitted_count": 0},
        },
        "attempts": [
            {"attempt": 1, "status": "UNKNOWN", "runtime_seconds": 1.0,
             "diagnostics": {"domain": {"room_slots": ["x" * 1_000_000]}}},
            {"attempt": 2, "status": "PARTIAL", "runtime_seconds": 1.3,
             "status_demotion_reasons": {
                 "schema_version": 1, "engine_status": "OPTIMAL", "returned_status": "PARTIAL",
                 "reasons": ["INHERITED_HC10_CONSECUTIVE_CONFLICTS"],
                 "demand_ledger": {"is_complete": True},
                 "inherited_hc10_conflicts": {"count": 1, "examples": [{
                     "rule_id": "HC-10", "day": "MON", "window_periods": [1, 2, 3, 4],
                     "prior_committed_count": 4, "max_allowed": 3,
                 }], "examples_omitted_count": 0},
             },
             "diagnostics": {"domain": {"room_slots": ["y" * 1_000_000]}}},
        ],
    }]
    result = bounded_stage_manifest(manifest)

    assert result["stage_count"] == 1
    assert result["nested_solver_diagnostics_included"] is False
    assert result["stages"][0]["status"] == "PARTIAL"
    assert result["stages"][0]["status_demotion_reasons"]["reasons"] == ["DEMAND_LEDGER_INCOMPLETE"]
    assert [attempt["status"] for attempt in result["stages"][0]["attempts"]] == ["UNKNOWN", "PARTIAL"]
    assert result["stages"][0]["attempts"][1]["status_demotion_reasons"]["reasons"] == [
        "INHERITED_HC10_CONSECUTIVE_CONFLICTS",
    ]
    assert "diagnostics" not in result["stages"][0]["attempts"][0]
    assert len(json.dumps(result)) < 10_000


def test_wizard_diagnostic_fields_and_matrix_are_bounded_and_keep_rejection_evidence():
    fields = bounded_solver_diagnostic_fields(
        [{"section": "II A", "day": "WED", "period": 7, "subject": "CS101", "faculty": "secret"}],
        [{"stage": 1, "sections": ["II A"], "status": "PARTIAL", "entries": 1,
          "attempts": [{"attempt": 1, "status": "UNKNOWN", "diagnostics": {"huge": "z" * 100_000}}]}],
        {"input_snapshot_sha256": "input-digest", "random_seed": 4,
         "hierarchical_input_snapshot": {
             "status": "written", "path": "synthetic-snapshot.json",
             "snapshot_sha256": "snapshot-digest", "file_sha256": "file-digest", "bytes": 123,
             "data_classification": "SYNTHETIC_TEST_ONLY_NOT_ACADEMIC_APPROVAL",
             "scenario_id": "synthetic-acse-test",
             "large_payload": "should not be included",
         }},
    )
    matrix = bounded_constraint_matrix({
        "is_valid": False,
        "total_slots": 1,
        "total_hard_violations": 1,
        "rules": {"HC-02": {
            "code": "HC-02", "category": "HARD", "status": "FAIL", "violations_count": 1,
            "details": ["faculty overlap"] * 100,
        }},
        "report": {"unbounded": "x" * 1_000_000},
    })
    serialized = json.dumps({**fields, "constraint_matrix": matrix})

    assert fields["candidate_entries_summary"]["row_count"] == 1
    snapshot = fields["solver_reproducibility"]["hierarchical_input_snapshot"]
    assert snapshot["status"] == "written"
    assert snapshot["snapshot_sha256"] == "snapshot-digest"
    assert snapshot["data_classification"] == "SYNTHETIC_TEST_ONLY_NOT_ACADEMIC_APPROVAL"
    assert snapshot["scenario_id"] == "synthetic-acse-test"
    assert "large_payload" not in serialized
    assert matrix["is_valid"] is False
    assert matrix["rules"]["HC-02"]["violations_count"] == 1
    assert matrix["rules"]["HC-02"]["details_omitted_count"] == 92
    assert "unbounded" not in serialized
    assert len(serialized) < 20_000


def test_agent_finding_summary_keeps_bounded_rule_counts_and_examples():
    from backend.app.services.multi_agent_scheduler import AgentVote

    vote = AgentVote(
        agent_name="SectionCurriculumAgent", vote="REJECT", has_veto_power=True,
        violations_detected=4, rationale="Rejected: 4 curriculum findings.",
        metrics={
            "finding_counts_by_rule_id": {"HC-09_MINORS_HONORS": 4},
            "sample_issues": ["Issue one", "Issue two", "Issue three", "Issue four"],
            "unbounded": "x" * 1_000_000,
        },
    )
    result = bounded_agent_findings([vote])
    serialized = json.dumps(result)
    assert result["items"][0]["finding_counts_by_rule_id"] == {"HC-09_MINORS_HONORS": 4}
    assert result["items"][0]["sample_issues"] == ["Issue one", "Issue two", "Issue three"]
    assert "unbounded" not in serialized
    assert len(serialized) < 5_000
