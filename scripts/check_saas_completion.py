"""Manifest-driven, fail-closed multi-institution SaaS completion checker.

Eliminates hardcoded version-specific evidence filenames. All evidence artifacts,
image digests, source inputs, scanner metadata, and SHA-256 hashes are resolved
dynamically through the authoritative release manifest (`--manifest <path>` or
latest `RELEASE_MANIFEST*.json` in the audit directory).

Fail-closed guarantees:
- Tampered, missing, unparseable, or hash-mismatched artifacts fail immediately.
- Security scans must match the exact `Metadata.ImageID` of the manifest's images.
- Scanner version and timestamp metadata must be present and valid.
- Unfixed advisories keep `security` PARTIAL unless covered by a non-expired,
  hash-verified explicit approval artifact (never fabricated).
- Modified build inputs (`inputs_sha256`) invalidate the manifest as stale.
- Focused passing XML can never substitute for full offline regression evidence.
- Negative k6 timings, duplicate routes, LNS/CP-SAT failures, light-only a11y,
  and unverified historical tests cannot produce a passing technical certification.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EXPECTED_PLAN_IDS = [f"PLAN-{i:02d}" for i in range(1, 53)]
MIN_SOURCE_DRIFT_ROWS = 1143
MIN_RECONCILIATION_ROWS = 2470
REQUIRED_IMAGE_ROLES = ("backend", "celery_worker", "frontend", "test_runner", "playwright", "k6")
REQUIRED_TRIVY_ROLES = ("backend", "frontend", "test_runner")
TIMING_KEYS = (
    "http_req_duration",
    "http_req_waiting",
    "http_req_receiving",
    "http_req_sending",
    "iteration_duration",
)
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _is_valid_sha256_hex(val: Any) -> bool:
    return isinstance(val, str) and bool(HEX64_RE.match(val))


def _is_valid_image_digest(val: Any) -> bool:
    return isinstance(val, str) and val.startswith("sha256:") and _is_valid_sha256_hex(val[7:])


def _resolve_manifest_path(root: Path, audit_dir: Path, argv: list[str]) -> Path | None:
    if "--manifest" in argv:
        idx = argv.index("--manifest")
        if idx + 1 >= len(argv):
            return None
        p = Path(argv[idx + 1])
        return p if p.is_absolute() else (root / p)

    stable = audit_dir / "RELEASE_MANIFEST.json"
    if stable.exists():
        return stable

    candidates = sorted(audit_dir.glob("RELEASE_MANIFEST_V*.json"), key=lambda p: _version_sort_key(p.stem))
    return candidates[-1] if candidates else None


def _version_sort_key(stem: str) -> tuple[int, str]:
    m = re.search(r"_V(\d+)", stem)
    return (int(m.group(1)) if m else -1, stem)


def _junit_testcase_outcomes(xml_path: Path) -> tuple[set[str], set[str], int]:
    """Return (passed_ids, failed_or_error_ids, error_count) keyed by timetable_nodeid or classname::name."""
    passed: set[str] = set()
    failed: set[str] = set()
    errors = 0
    if not xml_path.exists():
        return passed, failed, 1
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError:
        return passed, failed, 1
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    for s in suites:
        errors += int(s.attrib.get("errors", 0))
        for tc in s.findall("testcase"):
            tid = None
            props = tc.find("properties")
            if props is not None:
                for prop in props.findall("property"):
                    if prop.attrib.get("name") == "timetable_nodeid" and prop.attrib.get("value"):
                        tid = prop.attrib["value"]
                        break
            if not tid:
                tid = f"{tc.attrib.get('classname', '')}::{tc.attrib.get('name', '')}"
            if tc.find("failure") is not None or tc.find("error") is not None:
                failed.add(tid)
            elif tc.find("skipped") is None:
                passed.add(tid)
    return passed, failed, errors


def _check_junit_xml(xml_path: Path, *, allow_skips: bool = False) -> tuple[bool, str, dict[str, Any]]:
    if not xml_path.exists():
        return False, f"MISSING ({xml_path.name})", {"status": "MISSING", "path": xml_path.name}
    try:
        tree = ET.parse(xml_path)
    except ET.ParseError as exc:
        return False, f"PARSE_ERROR ({exc})", {"status": "INVALID", "path": xml_path.name}

    root = tree.getroot()
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    if not suites:
        return False, "NO_TESTSUITES_FOUND", {"status": "INVALID", "path": xml_path.name}

    tests = sum(int(s.attrib.get("tests", 0)) for s in suites)
    errors = sum(int(s.attrib.get("errors", 0)) for s in suites)
    failures = sum(int(s.attrib.get("failures", 0)) for s in suites)
    skipped = sum(int(s.attrib.get("skipped", 0)) for s in suites)
    ok = tests > 0 and errors == 0 and failures == 0 and (allow_skips or skipped == 0)
    meta = {
        "status": "PASS" if ok else "FAIL",
        "path": xml_path.name,
        "sha256": _sha256(xml_path),
        "tests": tests,
        "errors": errors,
        "failures": failures,
        "skipped": skipped,
        "mtime": xml_path.stat().st_mtime,
    }
    summary = f"{meta['status']} (tests={tests}, errors={errors}, failures={failures}, skipped={skipped})"
    return ok, summary, meta


def _check_csv_register(csv_path: Path, min_rows: int, count_field: str) -> tuple[bool, str]:
    if not csv_path.exists():
        return False, f"MISSING ({csv_path.name})"
    try:
        with csv_path.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
    except OSError as exc:
        return False, f"READ_ERROR ({exc})"
    counts = Counter(r.get(count_field, "<missing>") for r in rows)
    ok = len(rows) >= min_rows
    return ok, f"{'PASS' if ok else 'FAIL'} ({len(rows)} rows, min={min_rows}) {dict(counts)}"


def _check_latest_browser_summary(browser_root: Path, reference_mtime: float | None) -> tuple[bool, str, dict[str, Any]]:
    if not browser_root.exists():
        return False, f"MISSING_DIR ({browser_root.name})", {"status": "MISSING"}
    candidates = list(browser_root.glob("*/real_browser_result.json")) + list(browser_root.glob("*/summary.json"))
    if not candidates:
        return False, "MISSING_SUMMARY", {"status": "MISSING"}
    latest = max(candidates, key=lambda p: p.stat().st_mtime)
    latest_mtime = latest.stat().st_mtime
    run_date = datetime.fromtimestamp(latest_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        data = json.loads(latest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"INVALID_JSON ({exc})", {"status": "INVALID"}

    if latest.name == "real_browser_result.json":
        rp = latest.parent / "runner_result.json"
        status_val = "UNKNOWN"
        if rp.exists():
            try:
                status_val = str(json.loads(rp.read_text(encoding="utf-8")).get("status", "UNKNOWN")).upper()
            except (OSError, json.JSONDecodeError):
                status_val = "INVALID"
        run_id = data.get("run_id") or "unknown"
        total_entries = data.get("persisted_entry_count")
        section_count = data.get("section_count")
    else:
        status_val = str(data.get("status", "UNKNOWN")).upper()
        db_job = data.get("database_job") or {}
        run_id = db_job.get("run_id") or "unknown"
        total_entries = db_job.get("total_entries")
        section_count = (data.get("synthetic") or {}).get("section_count")

    is_fresh = reference_mtime is not None and latest_mtime >= reference_mtime
    ok = status_val in {"PASS", "PASSED"} and total_entries is not None and section_count is not None and is_fresh
    summary = (
        f"{'PASS' if ok else 'FAIL'} (dir={latest.parent.name}, run_id={run_id}, "
        f"status={status_val}, total_entries={total_entries}, section_count={section_count}, "
        f"freshness={'FRESH' if is_fresh else 'HISTORICAL'} ({run_date}))"
    )
    return ok, summary, {"status": "PASS" if ok else "FAIL", "dir": latest.parent.name, "run_id": run_id}


def _evaluate_k6_metrics(metrics: dict[str, Any]) -> tuple[bool, list[str]]:
    errs: list[str] = []
    checks = metrics.get("checks") or {}
    failed_checks = int(checks.get("fails", -1))
    total_reqs = int((metrics.get("http_reqs") or {}).get("count", 0))
    if total_reqs < 100 or failed_checks != 0:
        errs.append(f"invalid counts: reqs={total_reqs}, failed_checks={failed_checks}")
    for key in TIMING_KEYS:
        mv = metrics.get(key)
        if isinstance(mv, dict) and "min" in mv and float(mv["min"]) < 0:
            errs.append(f"impossible negative timing {key}.min={mv['min']}")
    return len(errs) == 0, errs


def _load_json(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.exists():
        return None, "missing"
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"invalid_json({exc})"
    if not isinstance(obj, dict):
        return None, "not_object"
    return obj, None


def _binding_path(root: Path, bindings: dict[str, Any], key: str) -> Path | None:
    rel = bindings.get(key)
    if isinstance(rel, str) and rel.strip():
        return root / rel
    return None


def _binding_paths(root: Path, bindings: dict[str, Any], key: str) -> list[Path]:
    val = bindings.get(key)
    if isinstance(val, list):
        return [root / r for r in val if isinstance(r, str) and r.strip()]
    if isinstance(val, str) and val.strip():
        return [root / val]
    return []


def _verify_manifest_integrity(
    root: Path,
    manifest: dict[str, Any],
) -> tuple[list[str], dict[str, str], dict[str, dict[str, Any]]]:
    """Verify source identity, build-input hashes, image digests, and all artifact SHA-256s."""
    failures: list[str] = []
    verified_hashes: dict[str, str] = {}
    images: dict[str, dict[str, Any]] = {}

    src = manifest.get("source_identity") or {}
    if not _is_valid_sha256_hex(src.get("source_tree_sha256")):
        failures.append("manifest source_identity.source_tree_sha256 missing or invalid")
    if not str(src.get("alembic_head") or "").strip():
        failures.append("manifest source_identity.alembic_head missing")
    if not str(src.get("git_head") or "").strip():
        failures.append("manifest source_identity.git_head missing")

    inputs = src.get("inputs_sha256") or {}
    if not inputs:
        failures.append("manifest source_identity.inputs_sha256 empty")
    for rel, expected in inputs.items():
        p = root / rel
        if not p.exists():
            failures.append(f"build input missing: {rel}")
        elif not _is_valid_sha256_hex(expected):
            failures.append(f"build input expected sha256 invalid: {rel}")
        else:
            actual = _sha256(p)
            if actual != expected:
                failures.append(f"build input hash drift (stale manifest): {rel}")

    raw_images = manifest.get("images") or {}
    for role in REQUIRED_IMAGE_ROLES:
        info = raw_images.get(role)
        if not isinstance(info, dict):
            failures.append(f"manifest missing image role: {role}")
            continue
        digest = info.get("image_id") or info.get("id")
        if not _is_valid_image_digest(digest):
            failures.append(f"manifest image role {role} missing valid sha256 image_id")
            continue
        images[role] = {"tag": info.get("tag"), "image_id": digest}

    artifacts = manifest.get("artifacts") or {}
    if not artifacts:
        failures.append("manifest artifacts map empty")
    for rel, meta in artifacts.items():
        expected = meta.get("sha256") if isinstance(meta, dict) else meta
        p = root / rel
        if not p.exists():
            failures.append(f"manifest artifact missing: {rel}")
            continue
        if not _is_valid_sha256_hex(expected):
            failures.append(f"manifest artifact invalid expected sha256: {rel}")
            continue
        actual = _sha256(p)
        if actual != expected:
            failures.append(f"manifest artifact sha256 mismatch (corrupted/tampered): {rel}")
            continue
        verified_hashes[rel] = actual

    return failures, verified_hashes, images


def _verify_approved_exceptions(
    exc_path: Path | None,
    required_advisories: set[str],
    now_utc: datetime,
    images: dict[str, dict[str, Any]] | None = None,
) -> tuple[bool, str]:
    if exc_path is None or not exc_path.exists():
        return False, "approval-file-absent"
    data, err = _load_json(exc_path)
    if err or data is None:
        return False, f"approval-file-{err}"
    if data.get("covers_debian_unfixed_cves") is True:
        return False, "approval-blanket-wildcard-rejected"
    approver = str(data.get("approved_by") or "").strip()
    approved_at = str(data.get("approved_at") or "").strip()
    if not approver or not approved_at:
        return False, "approval-missing-owner-or-timestamp"
    entries = data.get("entries")
    if not isinstance(entries, list) or not entries:
        return False, "approval-empty-entries"
    valid_image_ids = {
        str((meta or {}).get("image_id") or "")
        for meta in (images or {}).values()
        if isinstance(meta, dict) and meta.get("image_id")
    }
    covered: set[str] = set()
    for e in entries:
        if not isinstance(e, dict):
            return False, "approval-invalid-entry"
        adv = str(e.get("advisory_id") or "").strip()
        exp_raw = str(e.get("expiry") or "").strip()
        if not adv or not exp_raw:
            return False, f"approval-entry-incomplete({adv or 'unknown'})"
        if valid_image_ids and "image_ids" in e:
            entry_ids = e.get("image_ids")
            if not isinstance(entry_ids, list) or not entry_ids or not all(str(x) in valid_image_ids for x in entry_ids):
                return False, f"approval-image-mismatch({adv})"
        try:
            exp_dt = datetime.fromisoformat(exp_raw.replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return False, f"approval-invalid-expiry({adv})"
        if exp_dt <= now_utc:
            return False, f"approval-expired({adv})"
        covered.add(adv)
    missing = sorted(required_advisories - covered)
    if missing:
        return False, f"approval-missing-advisories({','.join(missing[:5])})"
    return True, "APPROVED"


def _evaluate_security_gate(
    root: Path,
    bindings: dict[str, Any],
    images: dict[str, dict[str, Any]],
    verified_hashes: dict[str, str],
    now_utc: datetime,
) -> tuple[str, dict[str, Any]]:
    sec_missing: list[str] = []
    details: dict[str, Any] = {"trivy_images": {}, "unique_unfixed_python_advisories": []}

    def _require_bound(key: str, label: str) -> Path | None:
        p = _binding_path(root, bindings, key)
        if p is None:
            sec_missing.append(f"unbound-{label}")
            return None
        rel = bindings[key]
        if rel not in verified_hashes:
            sec_missing.append(f"unverified-{label}")
            return None
        return p

    # Bandit
    bandit_p = _require_bound("bandit", "bandit")
    if bandit_p is not None:
        bd, err = _load_json(bandit_p)
        if err or bd is None:
            sec_missing.append(f"bandit-{err}")

    # Gitleaks or secret/misconfig scan (Gitleaks emits a JSON list; Trivy emits a JSON object)
    secret_p = _require_bound("secret_scan", "secret-scan")
    if secret_p is not None:
        try:
            secret_raw = json.loads(secret_p.read_text(encoding="utf-8"))
            if not isinstance(secret_raw, (dict, list)):
                sec_missing.append("secret-scan-invalid_shape")
            elif isinstance(secret_raw, list) and len(secret_raw) > 0:
                details["secret_scan_raw_hits"] = len(secret_raw)
        except (OSError, json.JSONDecodeError) as exc:
            sec_missing.append(f"secret-scan-invalid_json({exc})")

    # Semgrep security audit
    sg_p = _require_bound("semgrep_security", "semgrep-security-audit")
    sg_xml_findings = 0
    if sg_p is not None:
        sgd, err = _load_json(sg_p)
        if err or sgd is None:
            sec_missing.append(f"semgrep-security-{err}")
        else:
            if sgd.get("errors") or not ((sgd.get("paths") or {}).get("scanned")):
                sec_missing.append("semgrep-security-incomplete")
            sg_xml_findings = sum(
                1 for r in (sgd.get("results") or [])
                if "use-defused-xml" in str(r.get("check_id", ""))
            )
            details["semgrep_security_version"] = sgd.get("version")
            details["semgrep_security_findings"] = len(sgd.get("results") or [])
            details["semgrep_xml_findings"] = sg_xml_findings

    # Trivy container vulnerability scans — STRICTLY BOUND to manifest image IDs
    trivy_bindings = bindings.get("trivy_vuln_by_role") or {}
    unfixed_py_unique: set[str] = set()
    unfixed_py_occurrences = 0
    unfixed_deb_unique_cves: set[str] = set()
    for role in REQUIRED_TRIVY_ROLES:
        rel = trivy_bindings.get(role)
        if not isinstance(rel, str) or not rel.strip():
            sec_missing.append(f"trivy-unbound({role})")
            continue
        if rel not in verified_hashes:
            sec_missing.append(f"trivy-unverified-hash({role})")
            continue
        tp = root / rel
        td, err = _load_json(tp)
        if err or td is None:
            sec_missing.append(f"trivy-invalid({role}:{err})")
            continue
        expected_id = (images.get(role) or {}).get("image_id")
        actual_id = (td.get("Metadata") or {}).get("ImageID")
        if not expected_id or actual_id != expected_id:
            sec_missing.append(f"trivy-image-mismatch({role}:expected={expected_id},actual={actual_id})")
            continue
        trivy_ver = (td.get("Trivy") or {}).get("Version")
        created_at = td.get("CreatedAt")
        if not trivy_ver or not created_at:
            sec_missing.append(f"trivy-missing-metadata({role})")
            continue
        crit = 0
        fixable_high = 0
        role_deb = 0
        role_py = 0
        for res in td.get("Results") or []:
            rtype = res.get("Type")
            for vuln in res.get("Vulnerabilities") or []:
                sev = str(vuln.get("Severity", "")).upper()
                vid = str(vuln.get("VulnerabilityID") or "")
                if sev == "CRITICAL":
                    crit += 1
                elif sev == "HIGH" and vuln.get("FixedVersion"):
                    fixable_high += 1
                elif rtype == "python-pkg" and not vuln.get("FixedVersion"):
                    role_py += 1
                    unfixed_py_occurrences += 1
                    if vid:
                        unfixed_py_unique.add(vid)
                elif rtype == "debian" and not vuln.get("FixedVersion"):
                    role_deb += 1
                    if vid:
                        unfixed_deb_unique_cves.add(vid)
        details["trivy_images"][role] = {
            "artifact": rel,
            "image_id": actual_id,
            "trivy_version": trivy_ver,
            "created_at": created_at,
            "critical": crit,
            "fixable_high": fixable_high,
            "unfixed_python": role_py,
            "unfixed_debian_entries": role_deb,
        }
        if crit > 0 or fixable_high > 0:
            sec_missing.append(f"trivy-vuln-fail({role}:crit={crit},fixable_high={fixable_high})")

    details["unique_unfixed_python_advisories"] = sorted(unfixed_py_unique)
    details["unfixed_python_occurrences"] = unfixed_py_occurrences
    details["unique_debian_cves"] = len(unfixed_deb_unique_cves)

    # OSV resolved lockfile scan
    osv_p = _require_bound("osv_backend_uvlock", "osv-backend-uvlock")
    if osv_p is not None:
        _, err = _load_json(osv_p)
        if err:
            sec_missing.append(f"osv-backend-uvlock-{err}")

    # pip-audit
    pa_p = _require_bound("pip_audit", "pip-audit")
    if pa_p is not None:
        _, err = _load_json(pa_p)
        if err:
            sec_missing.append(f"pip-audit-{err}")

    # npm audit prod
    npm_p = _require_bound("npm_audit_prod", "npm-audit-prod")
    if npm_p is not None:
        nd, err = _load_json(npm_p)
        if err or nd is None:
            sec_missing.append(f"npm-audit-prod-{err}")
        else:
            npm_meta = (nd.get("metadata") or {}).get("vulnerabilities")
            if not isinstance(npm_meta, dict):
                sec_missing.append("npm-audit-prod-incomplete")
            else:
                high_crit = int(npm_meta.get("high", 0)) + int(npm_meta.get("critical", 0))
                if high_crit > 0:
                    sec_missing.append(f"npm-prod-high-crit({high_crit})")

    # Residual risk register & explicit approval check
    reg_p = _binding_path(root, bindings, "residual_risk_register")
    dev_js = 0
    reg_xml_items = sg_xml_findings
    if reg_p is None or bindings.get("residual_risk_register") not in verified_hashes:
        sec_missing.append("residual-risk-register-missing-or-unverified")
    else:
        rd, err = _load_json(reg_p)
        if err or rd is None:
            sec_missing.append(f"residual-risk-register-{err}")
        else:
            rs = rd.get("summary") or {}
            dev_js = int(rs.get("dev_only_js_advisories", 0))
            reg_xml_items = int(rs.get("semgrep_xml_escape_review_items", sg_xml_findings))
            # Verify every image_id inside risk register categories matches manifest images
            role_by_tag = {
                "vfstr-p10-backend": (images.get("backend") or {}).get("image_id"),
                "vfstr-frontend-prod": (images.get("frontend") or {}).get("image_id"),
                "vfstr-test-runner": (images.get("test_runner") or {}).get("image_id"),
            }
            for cat in rd.get("categories") or []:
                if not isinstance(cat, dict):
                    continue
                for ent in cat.get("entries") or []:
                    if not isinstance(ent, dict):
                        continue
                    e_imgs = ent.get("images") or []
                    e_ids = ent.get("image_ids") or []
                    if isinstance(e_imgs, list) and isinstance(e_ids, list) and len(e_imgs) == len(e_ids):
                        for img_ref, img_id in zip(e_imgs, e_ids):
                            prefix = str(img_ref).split(":", 1)[0]
                            exp_id = role_by_tag.get(prefix)
                            if exp_id and img_id != exp_id:
                                sec_missing.append(
                                    f"risk-register-image-mismatch({ent.get('advisory_id')}:{prefix})"
                                )

    # CycloneDX SBOM presence, structure, and embedded ImageID verification
    sbom_bindings = bindings.get("sbom_cyclonedx_by_role") or {}
    if isinstance(sbom_bindings, dict):
        for role in ("backend", "frontend"):
            srel = sbom_bindings.get(role)
            if isinstance(srel, str) and srel.strip():
                if srel not in verified_hashes:
                    sec_missing.append(f"sbom-unverified-hash({role})")
                else:
                    sd, serr = _load_json(root / srel)
                    if serr or sd is None or sd.get("bomFormat") != "CycloneDX" or not (sd.get("components") or []):
                        sec_missing.append(f"sbom-invalid({role})")
                    else:
                        role_img = (images.get(role) or {}).get("image_id") if isinstance(images, dict) else None
                        comp_props = ((sd.get("metadata") or {}).get("component") or {}).get("properties") or []
                        sbom_img_id = next(
                            (p.get("value") for p in comp_props if isinstance(p, dict) and p.get("name") == "aquasecurity:trivy:ImageID"),
                            None,
                        )
                        if role_img and sbom_img_id != role_img:
                            sec_missing.append(
                                f"sbom-image-mismatch({role}:expected={role_img},actual={sbom_img_id})"
                            )

    if unfixed_py_unique or unfixed_deb_unique_cves or dev_js > 0:
        exc_rel = bindings.get("approved_residual_risk_exceptions")
        exc_p = (root / exc_rel) if isinstance(exc_rel, str) and exc_rel.strip() else None
        if exc_p is not None and exc_rel not in verified_hashes:
            exc_ok, exc_reason = False, "approval-unverified-hash"
        else:
            all_required = set(unfixed_py_unique) | set(unfixed_deb_unique_cves)
            exc_ok, exc_reason = _verify_approved_exceptions(exc_p, all_required, now_utc, images=images)
        if not exc_ok:
            sec_missing.append(
                f"residual-risk-auth-pending(unique_py={len(unfixed_py_unique)},"
                f"py_occurrences={unfixed_py_occurrences},"
                f"deb_cves={len(unfixed_deb_unique_cves)},"
                f"dev_js={dev_js},"
                f"semgrep_xml={reg_xml_items},"
                f"reason={exc_reason})"
            )

    status = "PASS" if not sec_missing else f"PARTIAL ({', '.join(sec_missing)})"
    return status, details


def main() -> int:
    as_json = "--json" in sys.argv
    strict = "--strict" in sys.argv
    root = Path(__file__).resolve().parents[1]
    audit_dir = root / "docs/audits/2026-12-21-multi-institution"
    tracker = root / "MASTER_SAAS_IMPLEMENTATION_TRACKER.md"
    now_utc = datetime.now(timezone.utc)
    evidence_failures: list[str] = []

    if not tracker.exists():
        print("FAIL: MASTER_SAAS_IMPLEMENTATION_TRACKER.md missing")
        return 1

    # 1. Load & verify authoritative release manifest (zero hardcoded version filenames)
    manifest_path = _resolve_manifest_path(root, audit_dir, sys.argv)
    manifest: dict[str, Any] = {}
    verified_hashes: dict[str, str] = {}
    images: dict[str, dict[str, Any]] = {}
    if manifest_path is None or not manifest_path.exists():
        evidence_failures.append("Authoritative release manifest missing")
    else:
        loaded, err = _load_json(manifest_path)
        if err or loaded is None:
            evidence_failures.append(f"Release manifest invalid ({manifest_path.name}: {err})")
        else:
            manifest = loaded
            m_fails, verified_hashes, images = _verify_manifest_integrity(root, manifest)
            evidence_failures.extend(m_fails)

    bindings = manifest.get("evidence_bindings") or {}

    # 2. Tracker PLAN-01..PLAN-52 check
    text = tracker.read_text(encoding="utf-8")
    plan_pattern = re.compile(
        r"^\|\s*(PLAN-\d{2})\s*\|[^|]+\|[^|]+\|[^|]+\|\s*`([^`]+)`\s*\|\s*`([^`]+)`\s*\|$",
        re.MULTILINE,
    )
    matches = plan_pattern.findall(text)
    found_ids = [pid for pid, _, _ in matches]
    exact_ids_ok = len(found_ids) == len(EXPECTED_PLAN_IDS) and sorted(found_ids) == EXPECTED_PLAN_IDS
    if not exact_ids_ok:
        evidence_failures.append(f"Tracker PLAN-01..PLAN-52 mismatch (count={len(found_ids)})")

    ga_counts = Counter(ga for _, ga, _ in matches)
    gb_counts = Counter(gb for _, _, gb in matches)
    unresolved_a = sum(1 for _, ga, gb in matches if ga == "PARTIAL_SOURCE" and gb != "OPEN_LIVE_GATE_C")
    unresolved_b = gb_counts.get("OPEN_STAGING_GATE_B", 0)

    # 3. Focused test XML (manifest-bound)
    focused_p = _binding_path(root, bindings, "focused_local_xml")
    if focused_p is None:
        xml_ok, xml_summary, xml_meta = False, "UNBOUND (focused_local_xml)", {"status": "MISSING"}
        evidence_failures.append("focused_local_xml unbound in manifest")
    else:
        xml_ok, xml_summary, xml_meta = _check_junit_xml(focused_p)
        if not xml_ok:
            evidence_failures.append(f"{focused_p.name}: {xml_summary}")

    # 4. Full offline regression XML + manifest-bound sequential solver retests
    full_p = _binding_path(root, bindings, "full_offline_xml")
    reg_p = _binding_path(root, bindings, "test_identity_register")
    if full_p is None:
        full_ok, full_summary, full_meta = False, "UNBOUND (full_offline_xml)", {"status": "MISSING"}
        evidence_failures.append("full_offline_xml unbound in manifest")
    else:
        full_ok, full_summary, full_meta = _check_junit_xml(full_p, allow_skips=True)

    seq_paths = _binding_paths(root, bindings, "sequential_retest_xmls")
    seq_closure_ok = False
    if (
        not full_ok
        and full_p is not None
        and full_meta.get("status") != "MISSING"
        and full_meta.get("errors", 0) == 0
        and reg_p is not None
        and reg_p.exists()
        and seq_paths
    ):
        _, full_failed_ids, full_errs = _junit_testcase_outcomes(full_p)
        seq_passed_ids: set[str] = set()
        seq_hashes_ok = True
        for sp in seq_paths:
            rel_sp = str(sp.relative_to(root)).replace("\\", "/")
            if rel_sp not in verified_hashes or not sp.exists():
                seq_hashes_ok = False
                break
            sp_pass, _, sp_errs = _junit_testcase_outcomes(sp)
            if sp_errs > 0:
                seq_hashes_ok = False
                break
            seq_passed_ids.update(sp_pass)
        reg_obj, reg_err = _load_json(reg_p)
        if (
            seq_hashes_ok
            and full_errs == 0
            and full_failed_ids
            and full_failed_ids.issubset(seq_passed_ids)
            and not reg_err
            and reg_obj is not None
        ):
            seq_closure_ok = (
                int(reg_obj.get("unknown_status_count", -1)) == 0
                and int(reg_obj.get("unresolved_failures", -1)) == 0
                and int(reg_obj.get("unresolved_mandatory_skips", -1)) == 0
            )

    # 5. Source drift, 2,470-item reconciliation, route inventory
    src_csv = _binding_path(root, bindings, "source_drift_csv") or (audit_dir / "SOURCE_DRIFT_CONTINUATION.csv")
    src_ok, src_summary = _check_csv_register(src_csv, MIN_SOURCE_DRIFT_ROWS, "scope_status")
    if not src_ok:
        evidence_failures.append(f"{src_csv.name}: {src_summary}")

    rec_csv = _binding_path(root, bindings, "item_reconciliation_csv") or (audit_dir / "ITEM_RECONCILIATION_CONTINUATION.csv")
    rec_ok, rec_summary = _check_csv_register(rec_csv, MIN_RECONCILIATION_ROWS, "source_freshness")
    if not rec_ok:
        evidence_failures.append(f"{rec_csv.name}: {rec_summary}")

    static_closed = 0
    runtime_pending = 0
    if rec_csv.exists():
        with rec_csv.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                nv = row.get("next_verification", "")
                disp = row.get("verification_disposition", "")
                if disp == "VERIFIED_SOURCE_INSPECTED" and nv == "CLOSED":
                    static_closed += 1
                if nv in {"STATIC_INSPECTED_RUNTIME_PENDING", "FAILED", "MISSING", "PARTIAL", "UNVERIFIED"}:
                    runtime_pending += 1
    if static_closed > 0:
        evidence_failures.append(f"{rec_csv.name} marks {static_closed} VERIFIED_SOURCE_INSPECTED row(s) as CLOSED")
    if runtime_pending > 0:
        evidence_failures.append(f"{rec_csv.name} has {runtime_pending} runtime-pending/unresolved mandatory row(s)")

    route_csv = _binding_path(root, bindings, "route_inventory_csv") or (audit_dir / "FULL_FASTAPI_ROUTE_INVENTORY.csv")
    if not route_csv.exists():
        evidence_failures.append(f"{route_csv.name} missing")
    else:
        with route_csv.open(encoding="utf-8", newline="") as f:
            rc = Counter((r.get("method", ""), r.get("path", "")) for r in csv.DictReader(f))
        dupes = {k: v for k, v in rc.items() if v > 1}
        if dupes:
            evidence_failures.append(f"{route_csv.name} has {len(dupes)} duplicate route(s): {dupes}")

    # 6. Browser real E2E summary
    browser_ok, browser_summary, browser_meta = _check_latest_browser_summary(
        root / "logs/p10-real-browser",
        xml_meta.get("mtime"),
    )
    if not browser_ok:
        evidence_failures.append(f"p10-real-browser summary: {browser_summary}")

    # 7. Orchestration checkpoint
    cp_path = _binding_path(root, bindings, "orchestration_checkpoint") or (audit_dir / "ORCHESTRATION_CHECKPOINT.json")
    if cp_path.exists():
        cp_raw, err = _load_json(cp_path)
        if err or cp_raw is None:
            evidence_failures.append(f"{cp_path.name} {err}")
        else:
            if "remaining_local_engineering" in cp_raw or "remaining_executable_verification" in cp_raw:
                open_local = [str(x) for x in (cp_raw.get("remaining_local_engineering") or []) if str(x).strip()]
                open_verif = [str(x) for x in (cp_raw.get("remaining_executable_verification") or []) if str(x).strip()]
                if open_local or open_verif:
                    evidence_failures.append(
                        f"{cp_path.name} has open local/verification item(s) (local={len(open_local)}, verification={len(open_verif)})"
                    )
            else:
                open_cp = [str(x) for x in (cp_raw.get("remaining_open_for_final_release") or []) if str(x).strip()]
                if open_cp:
                    evidence_failures.append(f"{cp_path.name} has {len(open_cp)} open mandatory item(s)")
            cimgs = cp_raw.get("release_candidate_images") or {}
            if not _is_valid_image_digest(cimgs.get("backend_digest")):
                evidence_failures.append(f"{cp_path.name} missing valid sha256 backend_digest")
            if not _is_valid_image_digest(cimgs.get("playwright_digest")):
                evidence_failures.append(f"{cp_path.name} missing valid sha256 playwright_digest")
            exp_be_cp = (images.get("backend") or {}).get("image_id") if isinstance(images, dict) else None
            exp_fe_cp = (images.get("frontend") or {}).get("image_id") if isinstance(images, dict) else None
            if exp_be_cp and cimgs.get("backend_digest") != exp_be_cp:
                evidence_failures.append(
                    f"{cp_path.name} release_candidate_images.backend_digest mismatch (expected={exp_be_cp}, actual={cimgs.get('backend_digest')})"
                )
            if exp_fe_cp and cimgs.get("frontend_digest") and cimgs.get("frontend_digest") != exp_fe_cp:
                evidence_failures.append(
                    f"{cp_path.name} release_candidate_images.frontend_digest mismatch (expected={exp_fe_cp}, actual={cimgs.get('frontend_digest')})"
                )
            if isinstance(cp_raw.get("images"), dict) and cimgs.get("backend_digest"):
                if cp_raw["images"].get("backend") and cp_raw["images"]["backend"] != cimgs.get("backend_digest"):
                    evidence_failures.append(f"{cp_path.name} contradictory backend image fields (images.backend != release_candidate_images.backend_digest)")
            # C03: reject obsolete duplicate metadata keys that can silently drift
            for obs_key, canon_key in (("images", "release_candidate_images"), ("git_head", "head"), ("updated_at", "updated_at_utc")):
                if obs_key in cp_raw and canon_key in cp_raw:
                    evidence_failures.append(f"{cp_path.name} contains contradictory/obsolete parallel field '{obs_key}' alongside '{canon_key}'")
            si_cp = manifest.get("source_identity") or {}
            if cp_raw.get("source_tree_sha256") and si_cp.get("source_tree_sha256") and cp_raw["source_tree_sha256"] != si_cp["source_tree_sha256"]:
                evidence_failures.append(f"{cp_path.name} source_tree_sha256 mismatch against manifest")
            if cp_raw.get("head") and si_cp.get("git_head") and cp_raw["head"] != si_cp["git_head"]:
                evidence_failures.append(f"{cp_path.name} head mismatch against manifest git_head")
            if cp_raw.get("manifest_version") and manifest.get("manifest_version") and cp_raw["manifest_version"] != manifest["manifest_version"]:
                evidence_failures.append(f"{cp_path.name} manifest_version mismatch against manifest")

    # 8. Algorithm evaluation gate
    algo_ok = True
    algo_path = _binding_path(root, bindings, "multiseed_algorithm_eval") or (audit_dir / "MULTISEED_ALGORITHM_EVALUATION.json")
    algo_obj, algo_err = _load_json(algo_path)
    if algo_err or algo_obj is None:
        algo_ok = False
        evidence_failures.append(f"{algo_path.name} {algo_err}")
    else:
        runs = algo_obj.get("runs") or []
        lns_runs = [r for r in runs if r.get("algorithm") == "LNS_LOCAL_REPAIR"]
        if not lns_runs:
            algo_ok = False
            evidence_failures.append(f"{algo_path.name} missing LNS_LOCAL_REPAIR run")
        for lr in lns_runs:
            if not lr.get("repair_accepted") or int(lr.get("post_validation_hard_violations", -1)) != 0:
                algo_ok = False
                evidence_failures.append(
                    f"LNS_LOCAL_REPAIR failed acceptance: status={lr.get('status')} "
                    f"repair_accepted={lr.get('repair_accepted')} "
                    f"post_validation_hard_violations={lr.get('post_validation_hard_violations')}"
                )
        cpsat_runs = [r for r in runs if r.get("algorithm") == "CP-SAT_FLAT"]
        if not cpsat_runs:
            algo_ok = False
            evidence_failures.append(f"{algo_path.name} missing CP-SAT_FLAT runs")
        for cr in cpsat_runs:
            dem = cr.get("demand") or {}
            if not dem.get("exact_match") or int(cr.get("hard_violations", -1)) != 0:
                algo_ok = False
                evidence_failures.append(f"CP-SAT_FLAT seed={cr.get('seed')} failed exact/zero-HV")

    # 9. Baseline k6 gate
    base_k6_ok = False
    k6_path = _binding_path(root, bindings, "baseline_k6") or (audit_dir / "K6_AUTH_MIXED_WORKLOAD_SUMMARY.json")
    k6_obj, k6_err = _load_json(k6_path)
    if k6_err or k6_obj is None:
        evidence_failures.append(f"{k6_path.name} {k6_err}")
    else:
        base_k6_ok, k6_errs = _evaluate_k6_metrics(k6_obj.get("metrics") or {})
        if not base_k6_ok:
            evidence_failures.append(f"{k6_path.name} invalid: {'; '.join(k6_errs)}")

    # 10. Noisy-neighbor k6 gate
    noisy_status = "MISSING"
    noisy_p = _binding_path(root, bindings, "noisy_neighbor_k6")
    if noisy_p is not None and noisy_p.exists():
        nd, err = _load_json(noisy_p)
        if err or nd is None:
            noisy_status = "INVALID"
        else:
            nm = nd.get("noisy") or {}
            solver_ok = bool(nd.get("solver_succeeded", "NOISY_MEDIUM_SOLVE_STATUS=" in str(nd.get("concurrent_solver", ""))))
            noisy_status = (
                "PASS"
                if nm.get("timing_valid") and int(nm.get("checks_failed", -1)) == 0 and int(nm.get("reqs", 0)) >= 100 and solver_ok
                else "FAIL"
            )

    # 11. Accessibility gate (full multi-role light + dark matrix)
    a11y_status = "MISSING"
    a11y_matrix = _binding_path(root, bindings, "accessibility_matrix")
    a11y_closure = _binding_path(root, bindings, "accessibility_closure")
    if a11y_matrix is not None:
        if bindings.get("accessibility_matrix") not in verified_hashes:
            a11y_status = "UNVERIFIED_HASH"
        else:
            md, err = _load_json(a11y_matrix)
            if err or md is None:
                a11y_status = "INVALID"
            else:
                suites = md.get("suites") or {}
                al = suites.get("admin_light") or {}
                adk = suites.get("admin_dark") or {}
                fd = suites.get("faculty_dark") or {}
                rl = suites.get("rm_light") or {}
                matrix_ok = (
                    int(md.get("total_violations", -1)) == 0
                    and int(al.get("auth_content", 0)) >= 17
                    and int(adk.get("auth_content", 0)) >= 17
                    and int(fd.get("auth_content", 0)) >= 6
                    and int(rl.get("auth_content", 0)) >= 6
                )
                closure_ok = True
                if a11y_closure is not None and a11y_closure.exists():
                    cd, cerr = _load_json(a11y_closure)
                    closure_ok = (
                        not cerr
                        and cd is not None
                        and int(cd.get("total_violations", -1)) == 0
                    )
                a11y_status = "PASS" if (matrix_ok and closure_ok) else f"PARTIAL (matrix_violations={md.get('total_violations')})"

    # 12. Security gate (manifest-bound Trivy ImageID check + all scanners + residual-risk approval)
    sec_status, sec_details = _evaluate_security_gate(root, bindings, images, verified_hashes, now_utc)

    # 13. Cross-lane alternate-env XMLs (manifest-bound)
    for bind_key in ("mcp_v2_xml", "hypothesis_xml", "linux_ws_xml"):
        bp = _binding_path(root, bindings, bind_key)
        if bp is None:
            evidence_failures.append(f"{bind_key} unbound in manifest")
        else:
            ok, summary, _ = _check_junit_xml(bp)
            if not ok:
                evidence_failures.append(f"{bind_key} ({bp.name}): {summary}")
            elif bindings[bind_key] not in verified_hashes:
                evidence_failures.append(f"{bind_key} ({bp.name}): hash not verified in manifest")

    # 14. Migration readiness gate
    mig_ev = _binding_path(root, bindings, "clone_migration_evidence") or (audit_dir / "CLONE_MIGRATION_EVIDENCE.json")
    if mig_ev.exists():
        mig_data, err = _load_json(mig_ev)
        mig_status = "INVALID" if (err or mig_data is None) else ("PASS" if mig_data.get("status") == "PASS" else "FAIL")
    else:
        mig_status = "BLOCKED_CLONE_AUTH"

    # 15. Hardcoding Semgrep content validation
    hc_p = _binding_path(root, bindings, "hardcoding_semgrep")
    hc_semgrep_status = "INCOMPLETE"
    if hc_p is not None and bindings.get("hardcoding_semgrep") in verified_hashes:
        hc_data, err = _load_json(hc_p)
        if err or hc_data is None:
            hc_semgrep_status = "INVALID"
        else:
            hc_errors = hc_data.get("errors") or []
            hc_results = hc_data.get("results") or []
            hc_scanned = len((hc_data.get("paths") or {}).get("scanned") or [])
            hc_semgrep_status = (
                "PASS"
                if hc_scanned > 0 and not hc_errors and not hc_results
                else f"FAIL (scanned={hc_scanned}, errors={len(hc_errors)}, findings={len(hc_results)})"
            )

    # 16. Concurrent multi-institution CP-SAT validity gate
    conc_p = _binding_path(root, bindings, "concurrent_multi_inst_solve")
    conc_status = "MISSING"
    if conc_p is not None and bindings.get("concurrent_multi_inst_solve") in verified_hashes:
        cd, err = _load_json(conc_p)
        if err or cd is None:
            conc_status = "INVALID"
        else:
            cruns = cd.get("results") or []
            conc_status = (
                "PASS"
                if len(cruns) >= 2 and all(
                    (r.get("raw_summary") or {}).get("checker_is_valid") is True
                    and int(r.get("hard_violations", -1)) == 0
                    and float((r.get("raw_summary") or {}).get("demand_completion_pct", 0)) == 100.0
                    for r in cruns
                )
                else "FAIL"
            )

    # 17. Normalized test identity register + fresh PG16/Redis7/Celery live verification
    pg_live_status = "MISSING"
    reg_status = "MISSING"
    if reg_p is not None and bindings.get("test_identity_register") in verified_hashes:
        reg_data, err = _load_json(reg_p)
        if err or reg_data is None:
            reg_status = "INVALID"
            pg_live_status = "INVALID"
        else:
            unk = int(reg_data.get("unknown_status_count", -1))
            unres_f = int(reg_data.get("unresolved_failures", -1))
            unres_s = int(reg_data.get("unresolved_mandatory_skips", -1))
            reg_issues: list[str] = []
            pids = reg_data.get("pytest_identities")
            if isinstance(pids, list) and pids:
                seen_nids: set[str] = set()
                dup_nids = 0
                actual_sc: Counter[str] = Counter()
                actual_cc: Counter[str] = Counter()
                missing_sha = 0
                for ent in pids:
                    if not isinstance(ent, dict):
                        continue
                    nid = str(ent.get("canonical_id") or ent.get("node_id") or ent.get("id") or "").strip()
                    if nid:
                        if nid in seen_nids:
                            dup_nids += 1
                        seen_nids.add(nid)
                    actual_sc[str(ent.get("status") or "UNKNOWN")] += 1
                    actual_cc[str(ent.get("classification") or "UNCLASSIFIED")] += 1
                    if ent.get("status") == "PASS" and not (ent.get("evidence_sha256") or ent.get("legacy_metadata_unavailable")):
                        missing_sha += 1
                if dup_nids > 0:
                    reg_issues.append(f"duplicates={dup_nids}")
                # Collision-safe short-alias detection: only flag a short alias when it
                # matches a single fully-qualified module::test identity (never collapse
                # distinct modules sharing a class/function name).
                _fq_ids = {
                    n for n in seen_nids
                    if "::" in n and ("/" in n.split("::", 1)[0] or "." in n.split("::", 1)[0] or n.split("::", 1)[0].startswith("test_"))
                }
                def _tail_of(nid_s: str) -> str:
                    _pts = nid_s.split("::")
                    if len(_pts) >= 3:
                        return f"{_pts[-2]}::{_pts[-1]}"
                    _h, _r = _pts[0], _pts[1]
                    return f"{_h.replace(chr(92), '/').removesuffix('.py').split('/')[-1].split('.')[-1]}::{_r}"
                _fq_by_tail: dict[str, set[str]] = {}
                for _fid in _fq_ids:
                    _fq_by_tail.setdefault(_tail_of(_fid), set()).add(_fid)
                _short_dupes = [
                    n for n in seen_nids
                    if n not in _fq_ids and "::" in n and len(_fq_by_tail.get(_tail_of(n), ())) == 1
                ]
                if _short_dupes:
                    reg_issues.append(f"short_vs_fq_duplicates={len(_short_dupes)}")
                # Check checkpoint test_register_total consistency
                if cp_path.exists():
                    _cp_chk, _ = _load_json(cp_path)
                    if isinstance(_cp_chk, dict) and _cp_chk.get("test_register_total") is not None:
                        if int(_cp_chk["test_register_total"]) != len(pids):
                            evidence_failures.append(
                                f"{cp_path.name} test_register_total mismatch (checkpoint={_cp_chk['test_register_total']}, register={len(pids)})"
                            )
                stored_sc = reg_data.get("status_counts")
                if isinstance(stored_sc, dict) and dict(stored_sc) != dict(actual_sc):
                    reg_issues.append("status_counts_mismatch")
                stored_cc = reg_data.get("classification_counts")
                if isinstance(stored_cc, dict) and sum(stored_cc.values()) != len(pids):
                    reg_issues.append(f"classification_total_mismatch({sum(stored_cc.values())}!={len(pids)})")
                elif isinstance(stored_cc, dict) and dict(stored_cc) != dict(actual_cc):
                    reg_issues.append("classification_counts_mismatch")
                if missing_sha > 0:
                    reg_issues.append(f"missing_evidence_sha256={missing_sha}")
            if reg_issues:
                evidence_failures.append(f"test_identity_register schema/count errors: {','.join(reg_issues)}")
            reg_status = (
                "PASS"
                if unk == 0 and unres_f == 0 and unres_s == 0 and not reg_issues
                else f"FAIL (unknown={unk}, fail={unres_f}, skip={unres_s}{',' + ','.join(reg_issues) if reg_issues else ''})"
            )
            pg_cnt = int(reg_data.get("fresh_v32_pg_redis_celery_live_passes", reg_data.get("fresh_pg_redis_celery_live_passes", 0)))
            pg_live_status = "PASS" if pg_cnt >= 39 else f"PARTIAL ({pg_cnt}/39)"

    # 18. Immutable zero-overlay API/HMAC/RBAC/Celery verification gate
    imm_p = _binding_path(root, bindings, "immutable_api_acceptance")
    imm_ok = False
    if imm_p is not None and bindings.get("immutable_api_acceptance") in verified_hashes:
        id_data, err = _load_json(imm_p)
        if not err and id_data is not None:
            mounts = id_data.get("immutable_mounts") or {}
            cb = id_data.get("consensus_ballots") or {}
            imm_ok = (
                bool(mounts)
                and all(len(v) == 0 for v in mounts.values())
                and cb.get("valid_signed_status") == 200
                and cb.get("missing_key_fail_closed_503") == 503
                and id_data.get("resource_manager_login_ok") is True
                and id_data.get("celery_worker_ping_ok") is True
            )

    # 19. Extended k6 sustained+spike gate
    ext_k6_p = _binding_path(root, bindings, "extended_k6")
    ext_k6_status = "MISSING"
    if ext_k6_p is not None and bindings.get("extended_k6") in verified_hashes:
        ek_obj, err = _load_json(ext_k6_p)
        if err or ek_obj is None:
            ext_k6_status = "INVALID"
        else:
            ek_ok, _ = _evaluate_k6_metrics(ek_obj.get("metrics") or {})
            ext_k6_status = "PASS" if ek_ok else "FAIL"

    # 20. Operational recovery gate (requires explicit multi-capability evidence:
    # worker redelivery, crash recovery, backup/restore, rollback, and publish-lock immutability)
    op_paths = _binding_paths(root, bindings, "operational_recovery_xmls")
    op_missing: list[str] = []
    op_passed_ids: set[str] = set()
    for sp in op_paths:
        rel_sp = str(sp.relative_to(root)).replace("\\", "/")
        if rel_sp not in verified_hashes or not sp.exists():
            op_missing.append(f"unverified:{sp.name}")
            continue
        sp_pass, _, sp_errs = _junit_testcase_outcomes(sp)
        if sp_errs > 0:
            op_missing.append(f"errors:{sp.name}")
        op_passed_ids.update(sp_pass)
    required_recovery_markers = {
        "worker_redelivery": ("test_prefork_child_loss_causes_redis_broker_redelivery", "test_p06_worker_persists_approved_synthetic_candidate_and_redelivery_is_noop"),
        "crash_recovery": ("test_killed_worker_attempt_recovers_to_one_truthful_terminal_outcome", "test_p06_worker_crash_recovery"),
        "backup_restore": ("test_archive_restore_recovers_version_entries_faculty_and_invalidates_disposable_redis", "test_p18_genuine_backup_restore"),
        "rollback_and_headers": ("test_phase10_security_and_config_rollback",),
        "publish_lock_immutability": ("test_output_writes_waiting_behind_publish_abort_and_published_rows_are_immutable",),
    }
    for cap, markers in required_recovery_markers.items():
        if not any(any(m in pid for pid in op_passed_ids) for m in markers):
            op_missing.append(cap)
    op_status = "PASS" if (op_paths and not op_missing) else f"PARTIAL ({','.join(op_missing) or 'unbound'})"

    # 21. Final-image acceptance semantic & exact image-ID validation (rejects stale IDs & incomplete D17!)
    fia_p = _binding_path(root, bindings, "final_image_acceptance")
    fia_ok = True
    if fia_p is not None:
        fia_rel = bindings["final_image_acceptance"]
        if fia_rel not in verified_hashes:
            fia_ok = False
            evidence_failures.append(f"final_image_acceptance ({fia_p.name}): hash not verified in manifest")
        else:
            fd, ferr = _load_json(fia_p)
            if ferr or fd is None:
                fia_ok = False
                evidence_failures.append(f"final_image_acceptance ({fia_p.name}): {ferr}")
            else:
                f_ids = fd.get("image_ids") or {}
                exp_be = (images.get("backend") or {}).get("image_id")
                exp_fe = (images.get("frontend") or {}).get("image_id")
                if exp_be and f_ids.get("backend_local_image_id") != exp_be:
                    fia_ok = False
                    evidence_failures.append(
                        f"final_image_acceptance backend image mismatch (expected={exp_be}, actual={f_ids.get('backend_local_image_id')})"
                    )
                if exp_fe and f_ids.get("frontend_local_image_id") != exp_fe:
                    fia_ok = False
                    evidence_failures.append(
                        f"final_image_acceptance frontend image mismatch (expected={exp_fe}, actual={f_ids.get('frontend_local_image_id')})"
                    )
                f_checks = fd.get("checks") or {}
                required_d17 = (
                    "fresh_schema_and_alembic_head",
                    "read_only_root_filesystems",
                    "non_root_runtime",
                    "zero_bind_mounts",
                    "real_jwt_logins",
                    "tenant_isolation_and_rls",
                    "rbac_enforcement",
                    "celery_timetable_generation",
                    "demand_and_hard_violation_validation",
                    "publication_and_immutability",
                    "generated_timetable_export_validation",
                    "authenticated_browser_acceptance",
                )
                missing_d17 = [k for k in required_d17 if not (isinstance(f_checks.get(k), dict) and f_checks[k].get("ok") is True)]
                if missing_d17 or fd.get("all_checks_passed") is not True:
                    fia_ok = False
                    evidence_failures.append(
                        f"final_image_acceptance incomplete D17 checks: missing_or_failed={missing_d17}"
                    )
                dem_chk = f_checks.get("demand_and_hard_violation_validation") or {}
                comp_dem = dem_chk.get("component_demand_reconciliation")
                if not isinstance(comp_dem, dict):
                    fia_ok = False
                    evidence_failures.append("final_image_acceptance missing mandatory component_demand_reconciliation")
                elif comp_dem.get("exact_match") is not True:
                    fia_ok = False
                    evidence_failures.append("final_image_acceptance component_demand_reconciliation is not exact_match=true")
                hc_mat = dem_chk.get("hard_constraint_matrix")
                if not isinstance(hc_mat, dict):
                    fia_ok = False
                    evidence_failures.append("final_image_acceptance missing mandatory hard_constraint_matrix")
                elif hc_mat.get("failed") or hc_mat.get("not_evaluated"):
                    fia_ok = False
                    evidence_failures.append(
                        f"final_image_acceptance hard_constraint_matrix has failed={hc_mat.get('failed')} not_evaluated={hc_mat.get('not_evaluated')}"
                    )
                bg_exp = f_checks.get("background_export_read_only_safe")
                if not isinstance(bg_exp, dict):
                    fia_ok = False
                    evidence_failures.append("final_image_acceptance missing mandatory background_export_read_only_safe")
                elif bg_exp.get("ok") is not True:
                    fia_ok = False
                    evidence_failures.append("final_image_acceptance background_export_read_only_safe failed")
                pw_chk = f_checks.get("authenticated_browser_acceptance") or {}
                if "actions" in pw_chk and not (isinstance(pw_chk.get("actions"), list) and len(pw_chk["actions"]) > 0 and all(isinstance(a, dict) and a.get("ok") is True for a in pw_chk["actions"])):
                    fia_ok = False
                    evidence_failures.append("final_image_acceptance authenticated_browser_acceptance has empty or failed actions")

    # 22. Production Compose stack acceptance semantic & image-ID validation
    pc_p = _binding_path(root, bindings, "prod_compose_stack_acceptance")
    pc_ok = True
    if pc_p is not None:
        pc_rel = bindings["prod_compose_stack_acceptance"]
        if pc_rel not in verified_hashes:
            pc_ok = False
            evidence_failures.append(f"prod_compose_stack_acceptance ({pc_p.name}): hash not verified in manifest")
        else:
            pcd, pcerr = _load_json(pc_p)
            if pcerr or pcd is None:
                pc_ok = False
                evidence_failures.append(f"prod_compose_stack_acceptance ({pc_p.name}): {pcerr}")
            else:
                p_ids = pcd.get("image_ids") or {}
                exp_be = (images.get("backend") or {}).get("image_id")
                exp_fe = (images.get("frontend") or {}).get("image_id")
                if exp_be and p_ids.get("backend_local_image_id") != exp_be:
                    pc_ok = False
                    evidence_failures.append(
                        f"prod_compose_stack_acceptance backend image mismatch (expected={exp_be}, actual={p_ids.get('backend_local_image_id')})"
                    )
                if exp_fe and p_ids.get("frontend_local_image_id") != exp_fe:
                    pc_ok = False
                    evidence_failures.append(
                        f"prod_compose_stack_acceptance frontend image mismatch (expected={exp_fe}, actual={p_ids.get('frontend_local_image_id')})"
                    )
                pc_checks = pcd.get("checks") or {}
                dedup = (pc_checks.get("nginx_frontend_headers_deduped") or {}).get("duplicate_headers") or {}
                if dedup:
                    pc_ok = False
                    evidence_failures.append(f"prod_compose_stack_acceptance duplicate nginx headers: {list(dedup.keys())}")
                cc_list = (pc_checks.get("nginx_static_asset_headers") or {}).get("cache_control")
                if isinstance(cc_list, list) and len(cc_list) > 1:
                    pc_ok = False
                    evidence_failures.append(f"prod_compose_stack_acceptance duplicate static Cache-Control header ({len(cc_list)})")
                if pcd.get("all_checks_passed") is not True:
                    pc_ok = False
                    evidence_failures.append("prod_compose_stack_acceptance all_checks_passed is not true")

    # 23. Cumulative reconciliation contradiction check
    cr_p = _binding_path(root, bindings, "cumulative_reconciliation_json")
    if cr_p is not None and bindings.get("cumulative_reconciliation_json") in verified_hashes:
        crd, crerr = _load_json(cr_p)
        if not crerr and crd is not None:
            for item in crd.get("v32_r01_r17_corrective_requirements") or []:
                if not isinstance(item, dict):
                    continue
                disp = str(item.get("disposition") or "").strip()
                st = str(item.get("status") or "").strip()
                if disp and st and disp != st:
                    evidence_failures.append(
                        f"cumulative_reconciliation contradictory status on {item.get('id')}: disposition={disp} vs status={st}"
                    )
            cr_md_p = _binding_path(root, bindings, "cumulative_reconciliation_md")
            if cr_md_p is not None and bindings.get("cumulative_reconciliation_md") in verified_hashes:
                md_text = cr_md_p.read_text(encoding="utf-8", errors="ignore")
                gen_at = str(crd.get("generated_at") or "").strip()
                if gen_at and "generated_at:" in md_text and gen_at not in md_text:
                    evidence_failures.append("cumulative_reconciliation JSON/MD generated_at out of sync")
            dm_p = _binding_path(root, bindings, "devsecops_completeness_matrix")
            ds_sum = crd.get("devsecops_completeness_summary") or {}
            if dm_p is not None and bindings.get("devsecops_completeness_matrix") in verified_hashes and isinstance(ds_sum, dict) and "total_controls" in ds_sum:
                dm_data, dm_err = _load_json(dm_p)
                if not dm_err and dm_data is not None:
                    actual_ctrl_cnt = len(dm_data.get("controls") or [])
                    if int(ds_sum["total_controls"]) != actual_ctrl_cnt:
                        evidence_failures.append(
                            f"devsecops_completeness_summary total_controls mismatch ({ds_sum['total_controls']} != {actual_ctrl_cnt})"
                        )

    # 24. Additional semantic checks: license_inventory, backend_runtime_dependencies,
    # source_file_inventory, Trivy DB freshness, authenticated ZAP, and Semgrep timeout recheck.
    exp_be_id = (images.get("backend") or {}).get("image_id")
    exp_fe_id = (images.get("frontend") or {}).get("image_id")
    lic_p = _binding_path(root, bindings, "license_inventory")
    if lic_p is not None and bindings.get("license_inventory") in verified_hashes:
        ld, lerr = _load_json(lic_p)
        if lerr or ld is None:
            evidence_failures.append(f"license_inventory invalid: {lerr}")
        else:
            roles = ld.get("roles") or {}
            for rname, exp_id in (("backend", exp_be_id), ("frontend", exp_fe_id)):
                rinfo = roles.get(rname) or {}
                if int(rinfo.get("component_count") or 0) <= 0:
                    evidence_failures.append(f"license_inventory missing components for {rname}")
                if exp_id and rinfo.get("image_id") and rinfo.get("image_id") != exp_id:
                    evidence_failures.append(
                        f"license_inventory {rname} image mismatch (expected={exp_id}, actual={rinfo.get('image_id')})"
                    )
                if exp_id and not rinfo.get("image_id"):
                    evidence_failures.append(f"license_inventory {rname} missing bound image_id")

    brd_p = _binding_path(root, bindings, "backend_runtime_dependencies")
    if brd_p is not None and bindings.get("backend_runtime_dependencies") in verified_hashes:
        bd, berr = _load_json(brd_p)
        if berr or bd is None:
            evidence_failures.append(f"backend_runtime_dependencies invalid: {berr}")
        else:
            if int(bd.get("package_count") or 0) <= 0:
                evidence_failures.append("backend_runtime_dependencies package_count must be > 0")
            if exp_be_id and bd.get("local_image_id") != exp_be_id:
                evidence_failures.append(
                    f"backend_runtime_dependencies image mismatch (expected={exp_be_id}, actual={bd.get('local_image_id')})"
                )

    sfi_p = _binding_path(root, bindings, "source_file_inventory")
    _inv_files_map: dict[str, dict] = {}
    if sfi_p is not None and bindings.get("source_file_inventory") in verified_hashes:
        sd, serr = _load_json(sfi_p)
        if serr or sd is None:
            evidence_failures.append(f"source_file_inventory invalid: {serr}")
        else:
            si = manifest.get("source_identity") or {}
            if si.get("source_tree_sha256") and sd.get("source_tree_sha256") != si.get("source_tree_sha256"):
                evidence_failures.append("source_file_inventory source_tree_sha256 mismatch against manifest")
            if si.get("total_source_files_hashed") and int(sd.get("total_files") or 0) != int(si.get("total_source_files_hashed")):
                evidence_failures.append("source_file_inventory total_files mismatch against manifest")
            _inv_files_map = sd.get("files") if isinstance(sd.get("files"), dict) else {}
            if _inv_files_map and int(sd.get("total_files") or 0) != len(_inv_files_map):
                evidence_failures.append("source_file_inventory total_files != len(files)")
            _drifted_inv = []
            for _rel_f, _fmeta in _inv_files_map.items():
                if not isinstance(_fmeta, dict) or not _fmeta.get("sha256"):
                    continue
                _fp = root / _rel_f
                if _fp.is_file() and _sha256(_fp) != _fmeta["sha256"]:
                    _drifted_inv.append(_rel_f)
            if _drifted_inv:
                evidence_failures.append(
                    f"source_file_inventory stale vs live disk ({len(_drifted_inv)} file(s), first={_drifted_inv[0]})"
                )

    # C03: 482-row hardcoding reconciliation CSV semantic & source-hash consistency
    hc_csv_p = _binding_path(root, bindings, "hardcoding_reconciliation_v39_csv")
    if hc_csv_p is not None and bindings.get("hardcoding_reconciliation_v39_csv") in verified_hashes:
        import csv as _csv
        with hc_csv_p.open("r", encoding="utf-8", newline="") as _cf:
            _hc_rows = list(_csv.DictReader(_cf))
        if len(_hc_rows) != 482:
            evidence_failures.append(f"hardcoding_reconciliation_v39_csv expected 482 rows, found {len(_hc_rows)}")
        _hc_mismatch = []
        for _hr in _hc_rows:
            _hf = str(_hr.get("file") or "").replace("\\", "/").strip()
            _hsha = str(_hr.get("current_source_sha256") or "").strip()
            if _hf and _inv_files_map and _hf in _inv_files_map and _hsha != _inv_files_map[_hf].get("sha256"):
                _hc_mismatch.append(_hr.get("id") or _hf)
        if _hc_mismatch:
            evidence_failures.append(
                f"hardcoding_reconciliation_v39_csv source hash mismatch vs inventory ({len(_hc_mismatch)} row(s), first={_hc_mismatch[0]})"
            )

    # C03: Workflow scope & file-hash consistency
    ws_p = _binding_path(root, bindings, "workflow_security_v39")
    if ws_p is not None and bindings.get("workflow_security_v39") in verified_hashes:
        wsd, wserr = _load_json(ws_p)
        if wserr or wsd is None:
            evidence_failures.append(f"workflow_security_v39 invalid: {wserr}")
        else:
            _wmap = wsd.get("workflows_sha256") if isinstance(wsd.get("workflows_sha256"), dict) else {}
            _wf_dir = root / ".github" / "workflows"
            if _wf_dir.is_dir():
                _live_wfs = sorted(str(p.relative_to(root)).replace("\\", "/") for p in _wf_dir.glob("*.y*ml"))
                _missing_wfs = [w for w in _live_wfs if w not in _wmap]
                if _missing_wfs:
                    evidence_failures.append(f"workflow_security_v39 missing workflow(s): {_missing_wfs}")
            _bad_wfs = [w for w, sh in _wmap.items() if (root / w).is_file() and _sha256(root / w) != sh]
            if _bad_wfs:
                evidence_failures.append(f"workflow_security_v39 stale workflow hash(es): {_bad_wfs}")

    # C03: Candidate-specific privacy & OTel SDK consistency
    priv_p = _binding_path(root, bindings, "nginx_otel_log_privacy")
    if priv_p is not None and bindings.get("nginx_otel_log_privacy") in verified_hashes:
        pd_obj, perr = _load_json(priv_p)
        if perr or pd_obj is None:
            evidence_failures.append(f"nginx_otel_log_privacy invalid: {perr}")
        else:
            if exp_be_id and pd_obj.get("backend_image_id") and pd_obj["backend_image_id"] != exp_be_id:
                evidence_failures.append(
                    f"nginx_otel_log_privacy backend_image_id mismatch (expected={exp_be_id}, actual={pd_obj['backend_image_id']})"
                )
            _ngx_p = root / "docker" / "nginx" / "nginx.conf"
            if _ngx_p.is_file() and pd_obj.get("nginx_conf_sha256") and pd_obj["nginx_conf_sha256"] != _sha256(_ngx_p):
                evidence_failures.append("nginx_otel_log_privacy nginx_conf_sha256 mismatch vs live nginx.conf")
            _in_img = (pd_obj.get("otel_sanitization_evidence") or {}).get("in_image_sanitization_check") or {}
            _caveat = str(pd_obj.get("otel_enablement_caveat") or "").lower()
            if _in_img.get("otel_sdk_installed_in_lean_image") is True and "sdk is intentionally absent" in _caveat:
                evidence_failures.append("nginx_otel_log_privacy contradicts itself (otel_sdk_installed_in_lean_image=true vs caveat claiming SDK absent)")

    sm = manifest.get("scanner_metadata") or {}
    if sm:
        t_upd = sm.get("trivy_db_updated_at")
        t_next = sm.get("trivy_db_next_update")
        t_scan = sm.get("trivy_backend_scan_created_at")
        t_img = sm.get("trivy_db_image_id")
        if exp_be_id and t_img and t_img != exp_be_id:
            evidence_failures.append(f"trivy_db_image_id mismatch (expected={exp_be_id}, actual={t_img})")
        if "trivy_db_updated_at" in sm and not t_upd:
            evidence_failures.append("scanner_metadata.trivy_db_updated_at is empty")
        if t_upd and t_next and t_scan:
            try:
                dt_next = datetime.fromisoformat(str(t_next).replace("Z", "+00:00"))
                dt_scan = datetime.fromisoformat(str(t_scan).replace("Z", "+00:00"))
                if dt_next < dt_scan:
                    evidence_failures.append(f"trivy_db stale at scan time (next_update={t_next} < scan={t_scan})")
            except ValueError:
                evidence_failures.append("scanner_metadata Trivy DB timestamps not valid ISO-8601")

    zap_auth_p = _binding_path(root, bindings, "owasp_zap_api_auth")
    if zap_auth_p is not None and bindings.get("owasp_zap_api_auth") in verified_hashes:
        zd, zerr = _load_json(zap_auth_p)
        if zerr or zd is None:
            evidence_failures.append(f"owasp_zap_api_auth invalid: {zerr}")
        else:
            sites = zd.get("site")
            if not isinstance(sites, list) or not sites:
                evidence_failures.append("owasp_zap_api_auth report contains no scanned site entries")
            high_alerts = [
                a.get("alert")
                for site in (sites or [])
                for a in (site.get("alerts") or [])
                if str(a.get("riskdesc") or "").startswith("High")
            ]
            if high_alerts:
                evidence_failures.append(f"owasp_zap_api_auth reported High alert(s): {high_alerts}")

    sg_to_p = _binding_path(root, bindings, "semgrep_timeout_recheck")
    if sg_to_p is not None and bindings.get("semgrep_timeout_recheck") in verified_hashes:
        sgd, sgerr = _load_json(sg_to_p)
        if sgerr or sgd is None:
            evidence_failures.append(f"semgrep_timeout_recheck invalid: {sgerr}")
        else:
            if sgd.get("errors"):
                evidence_failures.append(f"semgrep_timeout_recheck has {len(sgd.get('errors'))} error(s)")
            if sgd.get("results"):
                evidence_failures.append(f"semgrep_timeout_recheck has {len(sgd.get('results'))} finding(s)")
            if len((sgd.get("paths") or {}).get("scanned") or []) < 3:
                evidence_failures.append("semgrep_timeout_recheck scanned fewer than 3 previously timed-out files")

    # F07: Enforce zero unresolved /n historical aliases and exact XML->register coverage
    reg_p = _binding_path(root, bindings, "test_identity_register")
    if reg_p is not None and reg_p.is_file():
        reg_obj, reg_err = _load_json(reg_p)
        if reg_err is None and isinstance(reg_obj, dict):
            reg_rows = reg_obj.get("pytest_identities") or []
            reg_cids = {str(r.get("canonical_id") or "") for r in reg_rows}
            residual_slash_n = [c for c in reg_cids if "/n" in c]
            if residual_slash_n:
                evidence_failures.append(
                    f"test_identity_register contains {len(residual_slash_n)} unresolved /n historical alias(es)"
                )
            for xml_key in ("v39_affected_regression", "v39_2_closure_tests", "f08_closure_tests"):
                xp = _binding_path(root, bindings, xml_key)
                if xp is not None and xp.is_file():
                    try:
                        xroot = ET.parse(xp).getroot()
                        missing_tcs = [
                            f"{tc.attrib.get('classname', '')}::{tc.attrib.get('name', '')}"
                            for tc in xroot.iter("testcase")
                            if f"{tc.attrib.get('classname', '')}::{tc.attrib.get('name', '')}" not in reg_cids
                        ]
                        if missing_tcs:
                            evidence_failures.append(
                                f"{xml_key} has {len(missing_tcs)} testcase(s) missing exact canonical register match"
                            )
                    except ET.ParseError as exc:
                        evidence_failures.append(f"{xml_key} XML parse error: {exc}")

    # F07/S13: Candidate-specific F03 & F05 scenario-level verification (never trust overall_status alone)
    required_scenarios = {
        "f03_concurrency_lifecycle": (
            "competing_admin_transfer",
            "concurrent_quota_init_and_update",
            "suspension_session_and_lifecycle",
            "signed_calendar_http_lifecycle",
            "queued_celery_suspend",
            "agent_mutation_after_suspend",
            "concurrent_xlsx_export_bounds",
        ),
        "f05_academic_acceptance": ("institutions", "negative_cases"),
        "universal_config_abcd": (
            "alembic_head",
            "competing_admin_transfer",
            "cross_tenant_concurrent_quotas",
            "lifecycle_suspend_reactivate_and_calendar",
            "effective_config_and_portable_package",
            "solver_a_b_d_a",
        ),
    }
    for extra_key, req_fields in required_scenarios.items():
        ep = _binding_path(root, bindings, extra_key)
        if ep is not None and bindings.get(extra_key) in verified_hashes:
            ed, eerr = _load_json(ep)
            if eerr or ed is None:
                evidence_failures.append(f"{extra_key} invalid: {eerr}")
            else:
                if exp_be_id and ed.get("backend_image_id") and ed["backend_image_id"] != exp_be_id:
                    evidence_failures.append(
                        f"{extra_key} backend_image_id mismatch (expected={exp_be_id}, actual={ed['backend_image_id']})"
                    )
                if ed.get("overall_status") != "PASS":
                    evidence_failures.append(f"{extra_key} overall_status is {ed.get('overall_status')!r}, expected 'PASS'")
                container = ed.get("scenarios") or ed.get("checks") or ed
                for rf in req_fields:
                    if rf not in container:
                        evidence_failures.append(f"{extra_key} missing mandatory scenario/field '{rf}'")
                    elif isinstance(container[rf], dict) and "ok" in container[rf] and container[rf]["ok"] is not True:
                        evidence_failures.append(f"{extra_key} mandatory scenario '{rf}' did not pass (ok={container[rf]['ok']!r})")

    prod_artifacts_ok = (
        browser_ok
        and cp_path.exists()
        and bool(images)
        and imm_ok
        and fia_ok
        and pc_ok
        and not any("manifest" in f or "build input" in f for f in evidence_failures)
    )

    gates = {
        "functional_correctness": "PASS" if (xml_ok and algo_ok and src_ok and rec_ok and unresolved_a == 0) else "FAIL",
        "full_offline_regression": "PASS" if full_ok else "PASS_WITH_SEQUENTIAL_RETESTS" if seq_closure_ok else "FAIL",
        "integration_regression": "PASS" if (browser_ok and unresolved_b == 0) else "FAIL",
        "fresh_pg_redis_celery": pg_live_status,
        "production_artifacts": "PASS" if prod_artifacts_ok else "PARTIAL (manifest_or_immutable_invalid)",
        "accessibility": a11y_status,
        "baseline_performance": "PASS" if base_k6_ok else "FAIL",
        "noisy_neighbor_performance": noisy_status,
        "extended_performance": "PASS" if (ext_k6_status == "PASS" and conc_status == "PASS") else f"PARTIAL (k6={ext_k6_status}, concurrent_solve={conc_status})",
        "security": sec_status,
        "hardcoding_semgrep": hc_semgrep_status,
        "test_identity_register": reg_status,
        "migration_readiness": mig_status,
        "operational_recovery": op_status,
        "live_deployment_authorization": "DEFERRED",
    }
    mandatory_technical_ok = (
        not evidence_failures
        and unresolved_a == 0
        and unresolved_b == 0
        and gates["full_offline_regression"] in {"PASS", "PASS_WITH_SEQUENTIAL_RETESTS"}
        and gates["fresh_pg_redis_celery"] == "PASS"
        and gates["production_artifacts"] == "PASS"
        and gates["noisy_neighbor_performance"] == "PASS"
        and gates["extended_performance"] == "PASS"
        and gates["accessibility"] == "PASS"
        and gates["security"] == "PASS"
        and gates["hardcoding_semgrep"] == "PASS"
        and gates["test_identity_register"] == "PASS"
        and gates["operational_recovery"] == "PASS"
        and gates["migration_readiness"] == "PASS"
    )
    gates["overall_technical_certification"] = "PASS" if mandatory_technical_ok else "INCOMPLETE"

    payload = {
        "manifest": str(manifest_path.relative_to(root)).replace("\\", "/") if manifest_path and manifest_path.is_relative_to(root) else str(manifest_path),
        "verified_artifact_count": len(verified_hashes),
        "gates": gates,
        "security_details": sec_details,
        "evidence_failures": evidence_failures,
        "full_offline_xml": full_meta,
        "browser": browser_meta,
    }
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        print("=== MULTI-INSTITUTION SAAS COMPLETION GATE (MANIFEST-DRIVEN FAIL-CLOSED) ===")
        print(f"Manifest           : {payload['manifest']} ({len(verified_hashes)} SHA-256 verified artifacts)")
        print(f"Plan items tracked : {len(matches)} / 52 (exact PLAN-01..PLAN-52: {exact_ids_ok})")
        print(f"Gate A breakdown   : {dict(ga_counts)}")
        print(f"Gate B/C breakdown : {dict(gb_counts)}")
        print(f"Focused test XML   : {xml_summary}")
        print(f"Full offline XML   : {full_summary}")
        print(f"Source drift CSV   : {src_summary}")
        print(f"Reconciliation CSV : {rec_summary}")
        print(f"Browser summary    : {browser_summary}")
        print("--- Machine-Readable Subordinate Gates ---")
        for gname, gval in gates.items():
            print(f"  {gname:30s}: {gval}")
        print(f"Evidence failures  : {len(evidence_failures)}")
        for failure in evidence_failures:
            print(f"  - {failure}")

    core_ok = not evidence_failures and unresolved_a == 0 and unresolved_b == 0
    if strict:
        return 0 if mandatory_technical_ok else 1
    return 0 if core_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
