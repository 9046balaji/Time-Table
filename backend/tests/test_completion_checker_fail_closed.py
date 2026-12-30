"""Negative regression tests proving manifest-driven check_saas_completion.py fails closed."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHECKER = ROOT / "scripts/check_saas_completion.py"


def _checker_code() -> str:
    return CHECKER.read_text(encoding="utf-8")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _setup_minimal_repo(tmp_path: Path) -> tuple[Path, Path, dict]:
    """Build an isolated repo tree with valid tracker, manifest, and copy of checker."""
    audit = tmp_path / "docs/audits/2026-12-21-multi-institution"
    audit.mkdir(parents=True)
    sdir = tmp_path / "scripts"
    sdir.mkdir()
    copy_script = sdir / "check_saas_completion.py"
    copy_script.write_text(_checker_code(), encoding="utf-8")

    tracker_lines = [
        f"| PLAN-{i:02d} | Area | Desc | Owner | `VERIFIED_LOCAL` | `VERIFIED_STAGING_GATE_B` |"
        for i in range(1, 53)
    ]
    (tmp_path / "MASTER_SAAS_IMPLEMENTATION_TRACKER.md").write_text("\n".join(tracker_lines), encoding="utf-8")

    # Minimal build input
    inp = tmp_path / "backend/pyproject.toml"
    inp.parent.mkdir(parents=True, exist_ok=True)
    inp.write_text('[project]\nname = "test"\n', encoding="utf-8")

    manifest = {
        "manifest_version": "test-1.0",
        "source_identity": {
            "git_head": "0" * 40,
            "alembic_head": "test_head",
            "source_tree_sha256": "a" * 64,
            "inputs_sha256": {"backend/pyproject.toml": _sha256_file(inp)},
        },
        "images": {
            role: {"tag": f"img:{role}", "image_id": f"sha256:{str(i) * 64}"}
            for i, role in enumerate(("backend", "celery_worker", "frontend", "test_runner", "playwright", "k6"), 1)
        },
        "artifacts": {},
        "evidence_bindings": {},
    }
    return audit, copy_script, manifest


def _put_artifact(tmp_path: Path, manifest: dict, rel: str, content: str, bind_key: str | None = None) -> Path:
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    manifest["artifacts"][rel] = {"sha256": _sha256_file(p), "bytes": p.stat().st_size}
    if bind_key:
        manifest["evidence_bindings"][bind_key] = rel
    return p


def _run_checker(script: Path, manifest_path: Path | None = None, *flags: str) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, str(script)]
    if manifest_path is not None:
        cmd += ["--manifest", str(manifest_path)]
    cmd += list(flags)
    return subprocess.run(cmd, capture_output=True, text=True)


def test_checker_has_no_hardcoded_version_evidence_filenames():
    src = _checker_code()
    for forbidden in (
        "trivy_vuln_backend_v25_final.json",
        "trivy_vuln_frontend_v29.json",
        "trivy_vuln_test_runner_v25_final.json",
        "FULL_LOCAL_PYTEST_V32.xml",
        "FULL_LOCAL_PYTEST_V26.xml",
        "V31_MCP_SDK_V2.xml",
        "V30_HYPOTHESIS_EXPANDED.xml",
        "linux_v25_final.xml",
    ):
        assert forbidden not in src, f"Checker must not hardcode version-specific filename: {forbidden}"
    for required_mechanism in (
        "evidence_bindings",
        "trivy_vuln_by_role",
        "inputs_sha256",
        "Metadata",
        "ImageID",
        "_verify_approved_exceptions",
    ):
        assert required_mechanism in src, f"Checker missing dynamic mechanism: {required_mechanism}"


def test_checker_rejects_missing_manifest_and_corrupted_json(tmp_path: Path):
    audit, script, _ = _setup_minimal_repo(tmp_path)
    proc = _run_checker(script, None, "--json", "--strict")
    assert proc.returncode == 1
    out = json.loads(proc.stdout)
    assert "Authoritative release manifest missing" in out["evidence_failures"]
    assert out["gates"]["overall_technical_certification"] == "INCOMPLETE"

    bad = audit / "RELEASE_MANIFEST.json"
    bad.write_text("{not-json", encoding="utf-8")
    proc2 = _run_checker(script, bad, "--json", "--strict")
    assert proc2.returncode == 1
    assert any("Release manifest invalid" in f for f in json.loads(proc2.stdout)["evidence_failures"])


def test_checker_rejects_tampered_artifact_hash_and_stale_build_input(tmp_path: Path):
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    xml_p = _put_artifact(
        tmp_path,
        manifest,
        "docs/audits/2026-12-21-multi-institution/focused.xml",
        '<testsuite tests="1" errors="0" failures="0" skipped="0"></testsuite>',
        "focused_local_xml",
    )
    # Tamper with artifact after hashing
    xml_p.write_text('<testsuite tests="2" errors="0" failures="0" skipped="0"></testsuite>', encoding="utf-8")
    # Modify build input after hashing (stale manifest)
    (tmp_path / "backend/pyproject.toml").write_text('[project]\nname = "drifted"\n', encoding="utf-8")

    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode == 1
    fails = json.loads(proc.stdout)["evidence_failures"]
    assert any("sha256 mismatch" in f for f in fails)
    assert any("build input hash drift" in f for f in fails)


def test_checker_rejects_trivy_image_mismatch_and_missing_metadata(tmp_path: Path):
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    # Backend Trivy scan bound to WRONG ImageID (stale scan!)
    be_rel = "docs/audits/2026-12-21-multi-institution/trivy_be.json"
    _put_artifact(
        tmp_path,
        manifest,
        be_rel,
        json.dumps({
            "Trivy": {"Version": "0.77.0"},
            "CreatedAt": "2026-12-24T10:00:00Z",
            "Metadata": {"ImageID": "sha256:" + "f" * 64},
            "Results": [],
        }),
    )
    # Frontend Trivy scan missing scanner metadata
    fe_rel = "docs/audits/2026-12-21-multi-institution/trivy_fe.json"
    _put_artifact(
        tmp_path,
        manifest,
        fe_rel,
        json.dumps({
            "Metadata": {"ImageID": manifest["images"]["frontend"]["image_id"]},
            "Results": [],
        }),
    )
    # Test runner Trivy scan has fixable HIGH vuln
    tr_rel = "docs/audits/2026-12-21-multi-institution/trivy_tr.json"
    _put_artifact(
        tmp_path,
        manifest,
        tr_rel,
        json.dumps({
            "Trivy": {"Version": "0.77.0"},
            "CreatedAt": "2026-12-24T10:00:00Z",
            "Metadata": {"ImageID": manifest["images"]["test_runner"]["image_id"]},
            "Results": [{
                "Type": "python-pkg",
                "Vulnerabilities": [{"Severity": "HIGH", "FixedVersion": "2.0.0", "VulnerabilityID": "CVE-2026-99999"}],
            }],
        }),
    )
    manifest["evidence_bindings"]["trivy_vuln_by_role"] = {
        "backend": be_rel,
        "frontend": fe_rel,
        "test_runner": tr_rel,
    }
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode == 1
    sec = json.loads(proc.stdout)["gates"]["security"]
    assert "trivy-image-mismatch(backend:" in sec
    assert "trivy-missing-metadata(frontend)" in sec
    assert "trivy-vuln-fail(test_runner:crit=0,fixable_high=1)" in sec


def test_checker_rejects_expired_or_incomplete_residual_risk_approval(tmp_path: Path):
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    be_rel = "docs/audits/2026-12-21-multi-institution/trivy_be.json"
    _put_artifact(
        tmp_path,
        manifest,
        be_rel,
        json.dumps({
            "Trivy": {"Version": "0.77.0"},
            "CreatedAt": "2026-12-24T10:00:00Z",
            "Metadata": {"ImageID": manifest["images"]["backend"]["image_id"]},
            "Results": [{
                "Type": "python-pkg",
                "Vulnerabilities": [{"Severity": "MEDIUM", "FixedVersion": "", "VulnerabilityID": "CVE-2026-137940"}],
            }],
        }),
    )
    manifest["evidence_bindings"]["trivy_vuln_by_role"] = {"backend": be_rel}
    _put_artifact(
        tmp_path,
        manifest,
        "docs/audits/2026-12-21-multi-institution/risk_reg.json",
        json.dumps({"summary": {"unique_debian_cve_ids": 0, "dev_only_js_advisories": 0, "semgrep_xml_escape_review_items": 0}}),
        "residual_risk_register",
    )
    _put_artifact(
        tmp_path,
        manifest,
        "docs/audits/2026-12-21-multi-institution/approved.json",
        json.dumps({
            "approved_by": "security-owner",
            "approved_at": "2025-01-01T00:00:00Z",
            "entries": [{"advisory_id": "CVE-2026-137940", "expiry": "2025-06-01T00:00:00Z"}],
        }),
        "approved_residual_risk_exceptions",
    )
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode == 1
    sec = json.loads(proc.stdout)["gates"]["security"]
    assert "reason=approval-expired(CVE-2026-137940)" in sec


def test_checker_rejects_failed_lns_dupes_bad_k6_and_tampered_registers(tmp_path: Path):
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/src_drift.csv",
        "path,scope_status\n" + "a,same_bytes\n" * 1143, "source_drift_csv",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/rec.csv",
        "item,source_freshness,next_verification,verification_disposition\n" + "x,same_bytes,CLOSED,VERIFIED_SOURCE_INSPECTED\n" * 2470,
        "item_reconciliation_csv",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/routes.csv",
        "method,path\nGET,/api/v1/health\nGET,/api/v1/health\n", "route_inventory_csv",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/algo.json",
        json.dumps({"runs": [{"algorithm": "LNS_LOCAL_REPAIR", "repair_accepted": False, "post_validation_hard_violations": 6}]}),
        "multiseed_algorithm_eval",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/k6.json",
        json.dumps({"metrics": {"http_reqs": {"count": 200}, "checks": {"fails": 0}, "http_req_duration": {"min": -1.5}}}),
        "baseline_k6",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/hc.json",
        json.dumps({"paths": {"scanned": ["a.py"]}, "errors": [], "results": [{"check_id": "hc-1"}]}),
        "hardcoding_semgrep",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/reg.json",
        json.dumps({"fresh_v32_pg_redis_celery_live_passes": 38, "unknown_status_count": 3, "unresolved_failures": 1, "unresolved_mandatory_skips": 0}),
        "test_identity_register",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/conc.json",
        json.dumps({"results": [{"hard_violations": 1, "raw_summary": {"checker_is_valid": False, "demand_completion_pct": 90.0}}]}),
        "concurrent_multi_inst_solve",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/a11y.json",
        json.dumps({"total_violations": 0, "suites": {"admin_light": {"auth_content": 17}, "admin_dark": {"auth_content": 0}}}),
        "accessibility_matrix",
    )
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode == 1
    out = json.loads(proc.stdout)
    fails = "\n".join(out["evidence_failures"])
    assert "VERIFIED_SOURCE_INSPECTED" in fails
    assert "duplicate route" in fails
    assert "LNS_LOCAL_REPAIR failed acceptance" in fails
    assert "impossible negative timing" in fails
    assert out["gates"]["hardcoding_semgrep"].startswith("FAIL")
    assert out["gates"]["fresh_pg_redis_celery"] == "PARTIAL (38/39)"
    assert out["gates"]["test_identity_register"].startswith("FAIL")
    assert "concurrent_solve=FAIL" in out["gates"]["extended_performance"]
    assert out["gates"]["accessibility"].startswith("PARTIAL")
    assert out["gates"]["overall_technical_certification"] == "INCOMPLETE"


def test_checker_rejects_missing_image_role_and_unbound_cross_lane_xmls(tmp_path: Path):
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    del manifest["images"]["k6"]
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode == 1
    fails = json.loads(proc.stdout)["evidence_failures"]
    assert "manifest missing image role: k6" in fails
    assert "mcp_v2_xml unbound in manifest" in fails
    assert "hypothesis_xml unbound in manifest" in fails
    assert "linux_ws_xml unbound in manifest" in fails


def test_checker_rejects_incomplete_operational_recovery_evidence(tmp_path: Path):
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    # Provide only a single non-recovery test XML; must NOT pass operational_recovery!
    _put_artifact(
        tmp_path,
        manifest,
        "docs/audits/2026-12-21-multi-institution/only_role.xml",
        '<testsuite tests="1" errors="0" failures="0" skipped="0">'
        '<testcase classname="tests.test_roles" name="test_self_service_role_only"/>'
        "</testsuite>",
        "operational_recovery_xmls",
    )
    manifest["evidence_bindings"]["operational_recovery_xmls"] = [
        "docs/audits/2026-12-21-multi-institution/only_role.xml"
    ]
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode == 1
    op = json.loads(proc.stdout)["gates"]["operational_recovery"]
    assert op.startswith("PARTIAL (")
    for cap in ("worker_redelivery", "crash_recovery", "backup_restore", "rollback_and_headers", "publish_lock_immutability"):
        assert cap in op


def test_checker_rejects_stale_acceptance_image_ids_incomplete_d17_and_contradictions(tmp_path: Path):
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/fia.json",
        json.dumps({
            "all_checks_passed": True,
            "image_ids": {
                "backend_local_image_id": "sha256:" + "9" * 64,
                "frontend_local_image_id": manifest["images"]["frontend"]["image_id"],
            },
            "checks": {"fresh_schema_and_alembic_head": {"ok": True}},
        }),
        "final_image_acceptance",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/pc.json",
        json.dumps({
            "all_checks_passed": True,
            "image_ids": {
                "backend_local_image_id": manifest["images"]["backend"]["image_id"],
                "frontend_local_image_id": "sha256:" + "8" * 64,
            },
            "checks": {
                "nginx_frontend_headers_deduped": {"duplicate_headers": {}},
                "nginx_static_asset_headers": {"cache_control": ["immutable", "immutable"]},
            },
        }),
        "prod_compose_stack_acceptance",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/cr.json",
        json.dumps({
            "v32_r01_r17_corrective_requirements": [
                {"id": "V32-R15", "disposition": "BLOCKED_CLONE_AUTH", "status": "VERIFIED_CLOSED"},
            ],
        }),
        "cumulative_reconciliation_json",
    )
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode == 1
    out = json.loads(proc.stdout)
    fails = "\n".join(out["evidence_failures"])
    assert "final_image_acceptance backend image mismatch" in fails
    assert "final_image_acceptance incomplete D17 checks" in fails
    assert "prod_compose_stack_acceptance frontend image mismatch" in fails
    assert "duplicate static Cache-Control header" in fails
    assert "cumulative_reconciliation contradictory status on V32-R15" in fails
    assert out["gates"]["production_artifacts"].startswith("PARTIAL")


def test_checker_rejects_blanket_debian_exception_and_stale_risk_register_pillow_id(tmp_path: Path):
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    be_rel = "docs/audits/2026-12-21-multi-institution/trivy_be.json"
    _put_artifact(
        tmp_path, manifest, be_rel,
        json.dumps({
            "Trivy": {"Version": "0.77.0"},
            "CreatedAt": "2026-12-24T10:00:00Z",
            "Metadata": {"ImageID": manifest["images"]["backend"]["image_id"]},
            "Results": [{
                "Type": "debian",
                "Vulnerabilities": [{"Severity": "HIGH", "FixedVersion": "", "VulnerabilityID": "CVE-2026-119373"}],
            }],
        }),
    )
    manifest["evidence_bindings"]["trivy_vuln_by_role"] = {"backend": be_rel}
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/rr.json",
        json.dumps({
            "summary": {"dev_only_js_advisories": 0, "semgrep_xml_escape_review_items": 0},
            "categories": [{
                "category": "python_runtime_dependency",
                "entries": [{
                    "advisory_id": "CVE-2026-137940",
                    "images": ["vfstr-p10-backend:v32"],
                    "image_ids": ["sha256:" + "0" * 64],
                }],
            }],
        }),
        "residual_risk_register",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/approved.json",
        json.dumps({
            "approved_by": "owner",
            "approved_at": "2026-12-24T00:00:00Z",
            "covers_debian_unfixed_cves": True,
            "entries": [{"advisory_id": "CVE-2026-137940", "expiry": "2027-03-01T00:00:00Z"}],
        }),
        "approved_residual_risk_exceptions",
    )
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode == 1
    sec = json.loads(proc.stdout)["gates"]["security"]
    assert "risk-register-image-mismatch(CVE-2026-137940:vfstr-p10-backend)" in sec
    assert "reason=approval-blanket-wildcard-rejected" in sec


def test_checker_rejects_stale_license_deps_inventory_trivy_db_zap_and_semgrep_timeout(tmp_path: Path):
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    manifest["source_identity"] = {
        "source_tree_sha256": "a" * 64,
        "total_source_files_hashed": 100,
    }
    manifest["scanner_metadata"] = {
        "trivy_db_image_id": "sha256:" + "4" * 64,
        "trivy_db_updated_at": "2026-12-20T00:00:00Z",
        "trivy_db_next_update": "2026-12-21T00:00:00Z",
        "trivy_backend_scan_created_at": "2026-12-24T00:00:00Z",
    }
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/lic.json",
        json.dumps({"roles": {"backend": {"component_count": 0}, "frontend": {"component_count": 5, "image_id": "sha256:" + "2" * 64}}}),
        "license_inventory",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/brd.json",
        json.dumps({"local_image_id": "sha256:" + "3" * 64, "package_count": 0}),
        "backend_runtime_dependencies",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/sfi.json",
        json.dumps({"source_tree_sha256": "b" * 64, "total_files": 99}),
        "source_file_inventory",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/zap_auth.json",
        json.dumps({"site": [{"alerts": [{"riskdesc": "High (Medium)", "alert": "SQL Injection"}]}]}),
        "owasp_zap_api_auth",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/sg_to.json",
        json.dumps({"errors": [{"message": "Timeout"}], "results": [{"check_id": "x"}], "paths": {"scanned": ["a.py"]}}),
        "semgrep_timeout_recheck",
    )
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode == 1
    fails = "\n".join(json.loads(proc.stdout)["evidence_failures"])
    assert "license_inventory missing components for backend" in fails
    assert "license_inventory frontend image mismatch" in fails
    assert "backend_runtime_dependencies package_count must be > 0" in fails
    assert "backend_runtime_dependencies image mismatch" in fails
    assert "source_file_inventory source_tree_sha256 mismatch" in fails
    assert "source_file_inventory total_files mismatch" in fails
    assert "trivy_db_image_id mismatch" in fails
    assert "trivy_db stale at scan time" in fails
    assert "owasp_zap_api_auth reported High alert" in fails
    assert "semgrep_timeout_recheck has 1 error" in fails
    assert "semgrep_timeout_recheck has 1 finding" in fails
    assert "semgrep_timeout_recheck scanned fewer than 3" in fails


def test_checker_rejects_register_drift_md_desync_and_incomplete_deep_d17(tmp_path: Path):
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/reg2.json",
        json.dumps({
            "fresh_v32_pg_redis_celery_live_passes": 39,
            "unknown_status_count": 0,
            "unresolved_failures": 0,
            "unresolved_mandatory_skips": 0,
            "status_counts": {"PASS": 2},
            "classification_counts": {"FRESH": 1},
            "pytest_identities": [
                {"node_id": "a::t1", "status": "PASS", "classification": "FRESH", "evidence_sha256": "abc"},
                {"node_id": "a::t1", "status": "PASS", "classification": "NEW"},
            ],
        }),
        "test_identity_register",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/cr2.json",
        json.dumps({
            "generated_at": "2026-12-24T18:00:00+00:00",
            "devsecops_completeness_summary": {"total_controls": 25},
        }),
        "cumulative_reconciliation_json",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/cr2.md",
        "# Cumulative\ngenerated_at: 2026-12-24T10:00:00+00:00\n",
        "cumulative_reconciliation_md",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/dm2.json",
        json.dumps({"controls": [{"control": f"c{i}"} for i in range(27)]}),
        "devsecops_completeness_matrix",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/fia2.json",
        json.dumps({
            "all_checks_passed": True,
            "image_ids": {
                "backend_local_image_id": manifest["images"]["backend"]["image_id"],
                "frontend_local_image_id": manifest["images"]["frontend"]["image_id"],
            },
            "checks": {
                "demand_and_hard_violation_validation": {
                    "ok": True,
                    "component_demand_reconciliation": {"exact_match": False},
                    "hard_constraint_matrix": {"failed": [], "not_evaluated": ["HC-10"]},
                },
                "background_export_read_only_safe": {"ok": False},
            },
        }),
        "final_image_acceptance",
    )
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode == 1
    fails = "\n".join(json.loads(proc.stdout)["evidence_failures"])
    assert "duplicates=1" in fails
    assert "classification_total_mismatch(1!=2)" in fails
    assert "missing_evidence_sha256=1" in fails
    assert "JSON/MD generated_at out of sync" in fails
    assert "total_controls mismatch (25 != 27)" in fails
    assert "component_demand_reconciliation is not exact_match=true" in fails
    assert "not_evaluated=['HC-10']" in fails
    assert "background_export_read_only_safe failed" in fails


def test_checker_rejects_missing_deep_d17_objects_empty_browser_and_empty_zap(tmp_path: Path):
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/fia3.json",
        json.dumps({
            "all_checks_passed": True,
            "image_ids": {
                "backend_local_image_id": manifest["images"]["backend"]["image_id"],
                "frontend_local_image_id": manifest["images"]["frontend"]["image_id"],
            },
            "checks": {
                "demand_and_hard_violation_validation": {"ok": True},
                "authenticated_browser_acceptance": {"ok": True, "actions": []},
            },
        }),
        "final_image_acceptance",
    )
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/zap_empty.json",
        json.dumps({"site": []}),
        "owasp_zap_api_auth",
    )
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode == 1
    fails = "\n".join(json.loads(proc.stdout)["evidence_failures"])
    assert "missing mandatory component_demand_reconciliation" in fails
    assert "missing mandatory hard_constraint_matrix" in fails
    assert "missing mandatory background_export_read_only_safe" in fails
    assert "empty or failed actions" in fails
    assert "contains no scanned site entries" in fails


def test_checker_rejects_stale_sbom_image_id(tmp_path: Path) -> None:
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    stale_sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "metadata": {
            "component": {
                "name": "img:backend",
                "properties": [
                    {"name": "aquasecurity:trivy:ImageID", "value": f"sha256:{'9' * 64}"}
                ],
            }
        },
        "components": [{"name": "pkg", "version": "1.0.0"}],
    }
    fe_sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "metadata": {
            "component": {
                "name": "img:frontend",
                "properties": [
                    {"name": "aquasecurity:trivy:ImageID", "value": manifest["images"]["frontend"]["image_id"]}
                ],
            }
        },
        "components": [{"name": "pkg-fe", "version": "1.0.0"}],
    }
    be_rel = "docs/audits/2026-12-21-multi-institution/security-v32/sbom_backend.cdx.json"
    fe_rel = "docs/audits/2026-12-21-multi-institution/security-v32/sbom_frontend.cdx.json"
    _put_artifact(tmp_path, manifest, be_rel, json.dumps(stale_sbom))
    _put_artifact(tmp_path, manifest, fe_rel, json.dumps(fe_sbom))
    manifest["evidence_bindings"]["sbom_cyclonedx_by_role"] = {
        "backend": be_rel,
        "frontend": fe_rel,
    }
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode != 0
    payload = json.loads(proc.stdout)
    assert "sbom-image-mismatch(backend:" in str(payload.get("gates", {}).get("security", ""))


def test_checker_rejects_short_vs_fq_test_duplicates_and_checkpoint_mismatch(tmp_path: Path) -> None:
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    reg = {
        "total_pytest_identities": 2,
        "status_counts": {"PASS": 2},
        "classification_counts": {"FRESH_CURRENT_CANDIDATE_PASS": 2},
        "pytest_identities": [
            {"canonical_id": "tests.test_mod.TestA::test_x", "status": "PASS", "classification": "FRESH_CURRENT_CANDIDATE_PASS", "evidence_sha256": "a" * 64},
            {"canonical_id": "TestA::test_x", "status": "PASS", "classification": "FRESH_CURRENT_CANDIDATE_PASS", "evidence_sha256": "a" * 64},
        ],
    }
    _put_artifact(tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/reg.json", json.dumps(reg), "test_identity_register")
    stale_cp = {
        "release_candidate_images": {
            "backend_digest": f"sha256:{'f' * 64}",
            "playwright_digest": manifest["images"]["playwright"]["image_id"],
        },
        "images": {"backend": manifest["images"]["backend"]["image_id"]},
    }
    _put_artifact(tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/ORCHESTRATION_CHECKPOINT.json", json.dumps(stale_cp), "orchestration_checkpoint")
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode != 0
    payload = json.loads(proc.stdout)
    assert "short_vs_fq_duplicates=1" in str(payload.get("gates", {}).get("test_identity_register", ""))
    fails = "\n".join(payload.get("evidence_failures", []))
    assert "release_candidate_images.backend_digest mismatch" in fails
    assert "contradictory backend image fields" in fails


@pytest.mark.integration
def test_canonical_test_identity_deduplication_and_history_preservation(tmp_path: Path) -> None:
    import importlib.util

    refresher_path = Path(__file__).resolve().parents[2] / "scripts" / "refresh_release_evidence.py"
    spec = importlib.util.spec_from_file_location("refresh_release_evidence", refresher_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # 1. Identical class/function names in DIFFERENT modules MUST remain distinct
    assert mod.canonical_test_key("tests.test_a.TestShared::test_same") != mod.canonical_test_key(
        "tests.test_b.TestShared::test_same"
    )
    # 2. Identical test filenames in DIFFERENT directories MUST remain distinct
    assert mod.canonical_test_key("backend/tests/dir1/test_f.py::test_x") != mod.canonical_test_key(
        "backend/tests/dir2/test_f.py::test_x"
    )
    # 3. Distinct parameter strings MUST NOT be collapsed (a/n vs a\n vs a\\n)
    assert mod.canonical_test_key("tests.test_cfg::test_csv[a/nb]") != mod.canonical_test_key(
        "tests.test_cfg::test_csv[a\\nb]"
    )
    assert mod.canonical_test_key("tests.test_cfg::test_csv[a\\nb]") != mod.canonical_test_key(
        "tests.test_cfg::test_csv[a\\\\nb]"
    )
    # 4. Short-name alias with MULTIPLE matches MUST be preserved as AMBIGUOUS (not guessed)
    amb_reg = {
        "pytest_identities": [
            {"canonical_id": "tests.test_a.TestShared::test_same", "status": "PASS", "classification": "FRESH_CURRENT_CANDIDATE_PASS", "evidence_sha256": "1" * 64},
            {"canonical_id": "tests.test_b.TestShared::test_same", "status": "PASS", "classification": "FRESH_CURRENT_CANDIDATE_PASS", "evidence_sha256": "2" * 64},
            {"canonical_id": "TestShared::test_same", "status": "PASS", "classification": "FRESH_CURRENT_CANDIDATE_PASS", "evidence_sha256": "3" * 64},
        ]
    }
    amb_out = mod.rebuild_register_with_xmls(amb_reg, [], "2026-12-25T05:00:00+00:00", "sha256:" + "0" * 64)
    assert amb_out["total_pytest_identities"] == 3
    assert len(amb_out["ambiguous_aliases"]) == 1
    assert amb_out["ambiguous_aliases"][0]["alias"] == "TestShared::test_same"

    # 5. Unique short-name alias merges cleanly, preserves execution history, and is idempotent
    uniq_reg = {
        "pytest_identities": [
            {
                "node_id": "TestUnique::test_only",
                "canonical_id": "TestUnique::test_only",
                "status": "PASS",
                "classification": "FRESH_CURRENT_CANDIDATE_PASS",
                "evidence_artifact": "old.xml",
                "evidence_sha256": "1" * 64,
            },
            {
                "node_id": "tests.test_u.TestUnique::test_only",
                "canonical_id": "tests.test_u.TestUnique::test_only",
                "status": "PASS",
                "classification": "CURRENT_CANDIDATE_AFFECTED_REGRESSION",
                "evidence_artifact": "new.xml",
                "evidence_sha256": "2" * 64,
            },
            {
                "node_id": "tests.test_otel_sanitization::test_otel_disabled_by_default",
                "canonical_id": "tests.test_otel_sanitization::test_otel_disabled_by_default",
                "status": "PASS",
                "classification": "CURRENT_CANDIDATE_AFFECTED_REGRESSION",
                "evidence_sha256": "3" * 64,
            },
            {
                "node_id": "test_otel_feature_flag::test_otel_disabled_by_default",
                "canonical_id": "test_otel_feature_flag::test_otel_disabled_by_default",
                "status": "PASS",
                "classification": "FRESH_CURRENT_CANDIDATE_PASS",
                "evidence_sha256": "4" * 64,
            },
        ]
    }
    merged = mod.rebuild_register_with_xmls(uniq_reg, [], "2026-12-25T05:00:00+00:00", "sha256:" + "0" * 64)
    merged2 = mod.rebuild_register_with_xmls(merged, [], "2026-12-25T05:01:00+00:00", "sha256:" + "0" * 64)
    assert merged2["total_pytest_identities"] == 3
    assert merged2["status_counts"] == {"PASS": 3}
    merged_entry = next(e for e in merged2["pytest_identities"] if "TestUnique::test_only" in e["canonical_id"])
    assert merged_entry["classification"] == "FRESH_CURRENT_CANDIDATE_PASS"
    assert len(merged_entry.get("execution_history", [])) >= 2


def test_checker_c03_semantic_safeguards_reject_drift_and_contradictions(tmp_path: Path) -> None:
    audit, script, manifest = _setup_minimal_repo(tmp_path)
    # Write a live file that source_file_inventory claims has a wrong hash
    src_f = tmp_path / "backend/app/sample.py"
    src_f.parent.mkdir(parents=True, exist_ok=True)
    src_f.write_text("x = 1\n", encoding="utf-8")
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/sfi.json",
        json.dumps({
            "source_tree_sha256": manifest["source_identity"]["source_tree_sha256"],
            "total_files": 1,
            "files": {"backend/app/sample.py": {"sha256": "0" * 64, "bytes": 6}},
        }),
        "source_file_inventory",
    )
    # 482 CSV with wrong row count
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/hc.csv",
        "id,file,current_source_sha256\nHC39-0001,backend/app/sample.py," + "f" * 64 + "\n",
        "hardcoding_reconciliation_v39_csv",
    )
    # Workflow manifest missing a live workflow
    wf = tmp_path / ".github/workflows/ci.yml"
    wf.parent.mkdir(parents=True, exist_ok=True)
    wf.write_text("name: ci\n", encoding="utf-8")
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/ws.json",
        json.dumps({"workflows_sha256": {}}),
        "workflow_security_v39",
    )
    # Privacy JSON with OTel contradiction and wrong backend image id
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/priv.json",
        json.dumps({
            "backend_image_id": "sha256:" + "9" * 64,
            "otel_enablement_caveat": "Optional OTel SDK is intentionally absent in lean image.",
            "otel_sanitization_evidence": {"in_image_sanitization_check": {"otel_sdk_installed_in_lean_image": True}},
        }),
        "nginx_otel_log_privacy",
    )
    # Obsolete duplicate checkpoint keys + wrong test_register_total
    _put_artifact(
        tmp_path, manifest, "docs/audits/2026-12-21-multi-institution/ORCHESTRATION_CHECKPOINT.json",
        json.dumps({
            "head": manifest["source_identity"]["git_head"],
            "git_head": "deadbeef",
            "updated_at_utc": "2026-12-25T00:00:00Z",
            "updated_at": "2026-12-24T00:00:00Z",
            "release_candidate_images": {
                "backend_digest": manifest["images"]["backend"]["image_id"],
                "playwright_digest": manifest["images"]["playwright"]["image_id"],
            },
            "images": {"backend": manifest["images"]["backend"]["image_id"]},
            "test_register_total": 9999,
        }),
        "orchestration_checkpoint",
    )
    mp = audit / "RELEASE_MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _run_checker(script, mp, "--json", "--strict")
    assert proc.returncode != 0
    fails = "\n".join(json.loads(proc.stdout)["evidence_failures"])
    assert "contradictory/obsolete parallel field 'images'" in fails
    assert "contradictory/obsolete parallel field 'git_head'" in fails
    assert "contradictory/obsolete parallel field 'updated_at'" in fails
    assert "source_file_inventory stale vs live disk" in fails
    assert "hardcoding_reconciliation_v39_csv expected 482 rows" in fails
    assert "hardcoding_reconciliation_v39_csv source hash mismatch" in fails
    assert "workflow_security_v39 missing workflow(s)" in fails
    assert "nginx_otel_log_privacy backend_image_id mismatch" in fails
    assert "nginx_otel_log_privacy contradicts itself" in fails



