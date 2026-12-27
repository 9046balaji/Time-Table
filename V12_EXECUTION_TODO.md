# V12 Execution TODO

- **Started:** 2026-12-26
- **Baseline checkpoint:** `1e1dd8a9` (parent `70b54ab0`, empty marker commit)
- **Fingerprint:** [v12_fingerprint.json](verification_artifacts/remediation_2026-12-26/v12_runs/v12_fingerprint.json) (`diff_sha256=ccc995ef04cbf7e4...`, `124,696` bytes, `3` untracked files; concurrent unrelated edits preserved)
- **Inherited findings:** 130 IDs from [V11_FINDING_MATRIX.md](verification_artifacts/remediation_2026-12-26/V11_FINDING_MATRIX.md) (`OE-01–16`, `UE-01–14`, `NEW-01–100`)
- **Explicitly deferred per user:** Docker image vulnerability remediation, Docker image-specific defects, protected `vfstr_laya_gpu` operations, paid external AI verification, live database migrations and deployment.

## Phase 1 — Stabilize the application (P0)

- [x] Review the latest Git diff (`configure_service.py`, `test_configure_service_safety.py`, checkpoint `1e1dd8a9`, plus concurrent `timetable_service.py` / onboarding edits preserved untouched).
- [x] Identify and eliminate remaining cross-test state leakage (`test_clone_rejects_legacy_invalid_practical_override_without_writing` fixed; zero xdist worker-order flakes in full `-n 4` run).
- [~] Historical V32 register dependency (`NEW-87` / `EXT-5`): confirmed `COMPLETE_TEST_IDENTITY_REGISTER_V32.json` is absent from working tree and `git log --all --full-history`; not fabricated.
- [x] Verify latest auth, capacity, repair, and solver corrections (`V12-T01`: 76/76; `V12-T02`: 56/57; `V12-T03`: 99/99; `V12-T03B`: 83/83).
- [x] Execute the complete backend regression suite (`backend_v12_full.xml`: 3,851 XML / 3,849 collected — 3,734 passed, 2 failed, 115 skips, 0 errors; functional failure fixed & re-verified `42/42`).
- [x] Reconcile every failed and skipped test individually across all 15 exact lane/env groups (`34+69+3+2+2+1+1+1+1+1 = 115`).

## Phase 2 — Complete scheduling correctness (P0)

- [x] Faculty, section, and room conflicts (`p2_core.xml`: 83/83 passed).
- [x] Room capacity and equipment compatibility (`test_v11_capacity_authority.py` + `test_v11_new100_and_capacity_parity.py`: passed in `V12-T01`).
- [x] Overlapping shifts and actual time intervals (`test_conflict_checker_multishift_clocks.py`, `test_multishift_interval_overlap.py`, `test_mixed_shift_solver_core.py`: passed).
- [x] Configurable laboratory durations, including 3–4 periods (fixed `V12-RC-01` & `V12-RC-06` in `csat_solver.py`; verified `test_v12_lab_durations_and_calendar_continuity.py` + `test_solver.py` + `test_constraint_fixes.py`: 99/99 passed).
- [x] Faculty availability and workload limits (verified in `p2_core.xml` + `backend_v12_full.xml`).
- [x] Combined classes, electives, and laboratory batches (`test_combined_cohort_conflict_evidence.py` + `test_v11_capacity_authority.py`: passed).
- [x] Exact curriculum demand and session continuity (`test_v12_lab_durations_and_calendar_continuity.py` + `test_phase1_publication_and_mapping_integrity.py`: passed).
- [x] Academic calendar and institutional policy enforcement (`test_p02_academic_policy_snapshot.py` + `test_v12_lab_durations_and_calendar_continuity.py`: passed).
- [x] Independent validation and database read-back (`independent_reference_validator_v1` verified across P2 & all 5 P3 scale runs).

## Phase 3 — Complete algorithm verification (P1)

- [x] 44 sections (`MEDIUM_MULTI_44`): `FEASIBLE`, **591/591**, `0` violations, `41.92s`, `229.73 MB`.
- [x] 100 sections (`LARGE_DUALSHIFT_100`): `FEASIBLE`, **1,071/1,071**, `0` violations, `33.02s`, `225.92 MB`.
- [x] 250 sections × 20 periods (`UNIV_250_P20`): `FEASIBLE`, **5,000/5,000**, `0` violations, `62.83s`, `244.02 MB`.
- [x] 500 sections × 12 periods (`UNIV_500_P12`): `FEASIBLE`, **6,000/6,000**, `0` violations, `98.86s`, `245.96 MB`.
- [x] 500 sections × 20 periods (`UNIV_500_P20`): `FEASIBLE`, **10,000/10,000**, `0` violations, `181.94s`, `257.17 MB`.
- [x] Compare Flat, Hierarchical, and Hybrid CP-SAT under equal budgets (`v12_comparison.json`: Hierarchical `2/2`, Hybrid `2/2`, Flat `1/2`).
- [x] Verify `LearnedLNS` repairs against deterministic constraints (`test_lns_auto_clash_repair.py`, `test_p11_lns_repair_safety.py`, `test_prm_mcts_production_dispatch.py`: passed).
- [~] Evaluate early stopping and objective quality (recorded `plateau_reached=False` on all 8 comparison runs; forced-plateau test remains open).
- [~] Complete remaining ITC-2019 compatibility (`622/659` = 94.4% in V11; `MaxBlock`/`MaxDayLoad`/`WorkDay` `37` constraints remain open).
- [x] Measure runtime, memory, coverage, and independent violations (`v12_scale.json` + `v12_comparison.json`).

## Phase 4 — Complete multi-institution SaaS verification (P0)

- [x] Dynamic-calendar portability, no-seed export fallback, multishift Excel, P14 export fidelity, and P16 untrained policy gate (`p4_export_ml.xml`: 41/41 passed).
- [ ] Live isolated PG16/Redis/Celery two-institution end-to-end workflow (simultaneous generation, non-privileged `timetable_app` RLS, self-service approvals, persisted PDF/XLSX read-back).

## Phase 5 — Frontend and actual user workflows (P1)

- [x] TypeScript (`tsc --noEmit`: 0 errors) & ESLint (`eslint src`: 0 errors, 156 warnings).
- [x] Vitest unit/component suite (`84/84` files, `442/442` tests passed).
- [x] Next.js 16.5.3 production build (`19/19` static routes compiled & prerendered).
- [ ] Authenticated Playwright + `axe-core` responsive/keyboard browser workflows (after concurrent onboarding edits settle).

## Phase 6 — Reliability and architecture (P1)

- [x] Alembic single-head check (`20261226_force_rls_college (head)` chaining on `20261226_metadata_authority`).
- [x] Environment contract parity (`scripts/check_environment_contract.py`: 105 documented names OK).
- [x] Verify no institutional business rules remain hardcoded (`scripts/quality.py hardcoding`: 7/7 checks passed).
- [ ] Disposable broker/worker cancel-retry-recovery & concurrent `k6` noisy-neighbor re-run on frozen candidate.
- [ ] Dependency-lock reconciliation & remaining architecture findings without breaking consumers.

## Phase 7 — Final certification

- [x] Save current V12 source fingerprint (`v12_fingerprint.json`).
- [ ] Re-freeze after concurrent external edits settle, run detached worktree rollback drill + remaining `master`/`clone`/`linux`/Playwright lanes, and close the 130-finding reconciliation register.
