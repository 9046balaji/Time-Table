# Documentation and acceptance closure checklist

Updated: 2026-12-31. Every item reflects executed evidence rather than file presence alone.

## Passed (isolated verification)

- [x] **P0 Bootstrap password defect FIXED:** `scripts/p07_postgres_bootstrap.py` now assigns `TIMETABLE_APP_PASSWORD` on fresh role creation only (never rotating existing credentials) and verifies separate `timetable_app` login (`app_role_login_verified: true`, single head `20261229_solver_execution` in `6.27s`). Regression tests: `scripts/tests/test_p07_postgres_bootstrap.py` (`5/5` passed).
- [x] **P1 Rooms API 500 FIXED:** `ConfigureService._room_response()` now maps non-canonical legacy DB `room_type` values to `unspecified` with a warning log while keeping `RoomCreate`/`RoomUpdate` writes strictly validated. Verified live: `SYNTH_A` (`classroom` + legacy `lab`) returned `200` (`[["CR-101","classroom"],["LEG-LAB","unspecified"]]`), `SYNTH_B` (empty) returned `200` (`[]`).
- [x] **P1 `STUDENT` `/schedule` 403s & spinner FIXED (source + typecheck/lint):** `frontend/src/app/schedule/page.tsx` gates `/configure/*` calls behind `canReadConfigureMaster` and calls `setLoading(false)` on empty versions. Verified `tsc --noEmit` & `eslint --quiet` exit `0`.
- [x] **P2 Role badge FIXED (source + typecheck/lint):** `frontend/src/components/layout/TopBar.tsx` now derives badge/label/subtitle from `/auth/me` `role` across all 8 roles; persona preview dropdown restricted to admin roles only.
- [x] **SECURITY DEFINER audit PASSED:** All `10` `SECURITY DEFINER` functions declare explicit `search_path`, restricted owners, and zero `PUBLIC` `EXECUTE` grants.
- [x] **Full RLS CRUD isolation PASSED:** Under `timetable_app` (`NOSUPERUSER NOBYPASSRLS`), unset GUC returned `0` rows, `SYNTH_A` saw only `ENG`, cross-tenant `UPDATE`/`DELETE` affected `0` rows, cross-tenant `INSERT` failed closed.
- [x] **Ambiguous solve route check PASSED & rationale corrected:** All three routes (`/solve/jobs/{job_id}`, `/solve/{run_id}/abort`, `/solve/{run_id}/status`) have 3 segments; live runtime checks returned `404` for nonexistent IDs and `403` for `STUDENT` on `/configure/rooms`.
- [x] **Redis fail-closed revocation PASSED:** Stopping Redis returned `503` on `/api/v1/auth/me`; restarting Redis restored `200`.
- [x] **Populated backup & restore PASSED:** `pg_dump -Fc` (`687,625` bytes, `0.27s`) + `pg_restore --single-transaction` (`2.38s`) matched **all 80 tables** (`0` row-count mismatches across 10 populated tables) and passed post-restore RLS CRUD checks.
- [x] **Duplicate API assets removed:** Removed `docs/site/docs/assets/api.html` and `docs/site/docs/assets/contract.json` (canonical: `docs/site/docs/generated/`).
- [x] **Neural warm-start grid audit complete:** Confirmed `neural_warm_start.py` hardcodes `SLOT_COUNT=48` (`MON`–`SAT` × `1`–`8`); documented clearly in `ai-ml.md`.
- [x] **Rebuilt Docker images & 9/9 zero-error screenshots PASSED:** Built `time_table-backend:latest` and `time_table-frontend:latest` cleanly; verified ALL 9 authenticated sessions (`SUPER_ADMIN`, `ADMIN`, `INSTITUTION_ADMIN`, `HOD`, `DEPT_COORDINATOR`, `RESOURCE_MANAGER`, `FACULTY`, `STUDENT`, and `SYNTH_B`) with **`0` console errors, `0` page errors, `0` HTTP 5xx, `0` HTTP 403s, and `0` overflows**. Fresh screenshots confirm accurate `TopBar` role badges (`SA Platform Super Admin`, `AD Institution Admin`, `ST Student`) and `Venues 2` loaded cleanly.
- [x] **Celery worker kill/recovery drill PASSED:** Verified `inspect ping` → `pong`, killed worker (`docker kill`), confirmed Redis stayed `PONG`, restarted worker, verified `inspect ping` → `pong` recovered.
- [x] **Configuration reference enriched:** `docs/site/docs/configuration.md` now includes `Key`, `Backend type`, `Default` (secret-redacted), `Sensitive`, and `In template`. Zensical `search.json` confirmed indexing `186` sections.
- [x] **Drift & Git-manifest tests PASSED:** `scripts/verify_docs.py` passed; `scripts/tests/test_verify_docs.py` passed **`16/16`** (including 4 new Git-aware manifest tests verifying exact diagnostic messages).
- [x] **CI workflow triggers expanded:** `.github/workflows/architecture-docs.yml` now triggers on `backend/main.py`, `.env.example`, `scripts/build_doc_references.py`, `scripts/p07_postgres_bootstrap.py`, and itself.
- [x] **Site lint/build & blocked URL classification PASSED:** `markdownlint-cli2` `0` issues, `cspell` `0` issues, `zensical build --clean` `0.68s` (`0` issues), `abortedExternalUrlCount` (`47`) === `consoleErrorsCount` (`47` — all `https://fonts.googleapis.com/css`), `0` broken images, `0` missing anchors, `0` desktop/mobile overflows, `0` page errors.

## Remaining / Blocked (require separate release cut, live rollout, or authorization)

- [ ] **Roll out rebuilt `backend`/`frontend` images to live containers** (intentionally NOT restarted here to preserve live institutional state; verified in isolated `doc-e2e-net`).
- [ ] **Full E2E UI scheduling-solve walkthrough** (UI create → maker-checker policy approval → self-service lock/unlock → CP-SAT solve → independent validation → publish → student view → PDF/XLSX export).
- [ ] **Zensical shadow-DOM search UI assertion & upstream theme a11y** (`search.json` verified at `186` items; `axe-core` reports `20` `color-contrast` and `48` `link-name` nodes from Zensical `0.1.8` defaults).
- [ ] **Git-tagged release OpenAPI baseline**, disposition of the 3 gitignored workflow drafts, **production SLO/RPO/RTO sign-off**, and remote GitHub Actions execution (requires explicit authorization).
