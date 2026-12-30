# Release Checklist

Use this checklist before promoting any immutable release candidate. Detailed runbooks live in [docs/FINAL_DATABASE_MIGRATION_RUNBOOK.md](docs/FINAL_DATABASE_MIGRATION_RUNBOOK.md) and [docs/PRODUCTION_CONFIGURATION_CONTRACT.md](docs/PRODUCTION_CONFIGURATION_CONTRACT.md).

## 1. Pre-Freeze Engineering & Quality Gates
- [ ] Backend: `ruff check`, `mypy`, `pip check`, `bandit` (high/medium), `semgrep` (`p/security-audit` + custom hardcoding rules).
- [ ] Frontend: `npx tsc --noEmit`, `npm run lint`, `npx oxlint src`, `npx vitest run`, `npm run build`, `npm audit --omit=dev --audit-level=high`.
- [ ] Hardcoding & portability: `python scripts/quality.py hardcoding` (7/7 PASS).
- [ ] Environment contract: `python scripts/check_environment_contract.py` PASS.
- [ ] Alembic single head confirmed (`alembic heads`).

## 2. Release Candidate & Evidence Binding
- [ ] Build immutable backend/worker and frontend images without source bind mounts.
- [ ] Record exact local image IDs (and registry manifest digests separately once pushed to a registry).
- [ ] Run Trivy vulnerability scans (`--scanners vuln`, fresh DB) and generate CycloneDX SBOM (`--format cyclonedx`) against exact final images.
- [ ] Run isolated final-image acceptance suite (startup, `/ready`, auth, tenant isolation, worker generation, exact demand check, export, critical browser path).
- [ ] Verify every artifact SHA-256 and binding in `RELEASE_MANIFEST_V32.json` via `python scripts/check_saas_completion.py --manifest <path> --json --strict`.
- [ ] Confirm zero unresolved failures, skips, unknown statuses, or stale build-input hashes.

## 3. Authorization-Gated Sign-Offs (Never Fabricate)
- [ ] Residual-risk decisions reviewed and explicitly signed (owner, expiry, reassessment trigger) for any unfixed advisories.
- [ ] Existing-data clone migration suite authorized and passed against a restricted disposable clone (if schema changed).
- [ ] Gate C live backup, restore verification, maintenance window, and rollback procedure approved before cutover.
- [ ] Protected services (`vfstr_laya_gpu` and current CPU default `vfstr_laya_cpu`) remain untouched unless explicitly authorized.
