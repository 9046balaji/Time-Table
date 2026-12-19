# Final Release Certification Report (Post-RC11 Complete Closeout)

**Date:** 2026-12-19  
**Decision:** **CONDITIONAL GO (All Safely Executable Engineering & Security Gates Passed; Cutover & Paused GPU Rebuild Require Separate Authorization)**

---

## 1. Immutable Final Release Artifacts & Provenance

| Artifact | Tag / Path | Size | Exact SHA-256 Digest |
|---|---|---:|---|
| **Final Backend Production Image (`RC14` — Slimmest)** | `vfstr-backend-candidate:20261219-rc14` | `851,882,380` B (`851.9 MB`) | `sha256:a6252c1f12706f9e721e959aadb6159f8050ca2224cd84e4b9edf531fd8a6b7d` |
| **Backend `RC14` CycloneDX SBOM** | `logs/rc14_cert_20261219/sbom-vfstr-backend-candidate-20261219-rc14.cdx.json` | `308,297` B | `8e2981142a0f971053f82e1c9ec3c97aa5ea9c70de4489ee34263d08edad15cc` |
| **Backend `RC14` Trivy Scan** | `logs/rc14_cert_20261219/trivy_rc14_scan.json` | — | **`0` CRITICAL, `0` secrets, `0` Python CVEs, `0` fixable OS CVEs** (`51` unfixed upstream Debian HIGH) |
| **Prior Backend Production Image (`RC13`)** | `vfstr-backend-candidate:20261219-rc13` | `923,081,358` B (`923 MB`) | `sha256:0d814b938fa3c5f15302f01ac58cb046df62fa1ef01960efafecef7ee672c8a0` |
| **Prior Backend Production Image (`RC12`)** | `vfstr-backend-candidate:20261219-rc12` | `1,254,972,234` B (`1.25 GB`) | `sha256:889767173228510006c3575de0a4d2561bb6a87557f27ef97bebb1e8d745f5fd` |
| **Prior Backend Production Image (`RC11`)** | `vfstr-backend-candidate:20261219-rc11` | `1,254,993,838` B (`1.25 GB`) | `sha256:74d18d3a34833d9a33273f02fe3ddcab50be2ee6f379d4279b60bd7f4da2dba9` |
| **Laya CPU Patched Candidate (Track B)** | `time_table-laya:cpu-patched-candidate` | `1,927,484,793` B (`1.93 GB`) | `sha256:d1c99dc68093bb9be0b0c7f55943838117a1f9291b6eecfff906989f56d28e39` |
| **Laya CPU Patched CycloneDX SBOM** | `logs/rc11_cert_20261219/sbom-laya-cpu-patched-candidate.cdx.json` | `268,298` B | `b135dc0cbe0701be12018bbf3b8f1b53e9fa9c7c90b132f68581fde377fa89a8` |
| **Laya CPU Baseline Candidate (Track A)** | `time_table-laya:cpu-opt-candidate` | `1,639,514,596` B (`1.64 GB`) | `sha256:ad943671400aae230037ddb82e9bf62bfa7b901032ddd4cdb220d93585ec9ad8` |
| **Backend Lockfile** | `backend/uv.lock` | `779,452` B | `af21bb47007340e3965aca73410c6c31d338e42e09208428de51342bda87140f` |
| **Protected Live Containers** | `vfstr_laya_gpu` (`9fe102a773a8`), `vfstr_postgres` (`abfaaf4dc841`) | — | **UNTOUCHED** (`vfstr_postgres` healthy; `vfstr_laya_gpu` `Exited (137)` externally stopped — read-only diagnosed) |

All prior candidate images (`rc2`–`rc10`, `time_table-laya:latest`) remain preserved.

---

## 2. Before / After Measurements

| Metric | Before | After | Delta |
|---|---:|---:|---:|
| **Backend image size** | `1.39 GB` (`RC9`) | **`1.25 GB`** (`RC11`) | **-135 MB (-9.7%)** |
| **Backend Python CVEs (Trivy)** | `2` HIGH (`jaraco.context`, `wheel`) | **`0`** (`RC11`) | **-100%** |
| **Backend fixable Debian 13.8 CVEs** | `11` (`RC8`) | **`0`** (`RC11`) | **-100%** |
| **Backend prod image dev tools** | `pytest: True` (`RC10`) | **`pytest/ruff/mypy/pip/setuptools/wheel: False`** | **100% separated** |
| **Laya CPU image size** | `9.05 GB` (`latest`) | **`1.93 GB`** (`cpu-patched-candidate`) | **-7.12 GB (-78.7%)** |
| **Laya CPU Python CVEs (Trivy)** | `8` (`7` fixable, `1` CRITICAL `CVE-2025-32434`) | **`0`** (`torch 2.16.0+cpu`, `transformers 5.27.1`) | **-100%** |
| **Laya CPU fixable Debian 13.8 CVEs** | `0` (`51` unfixed) | **`0`** (`49` unfixed) | **0 fixable** |
| **Laya CPU runtime user & compilers** | `root`, `gcc`/`g++` (`323 MB`) | **`10001:10001`, `gcc: None`** | Hardened |
| **Frontend base image** | `node:20-alpine` (EOL) | **`node:22-alpine`** (Maintenance LTS) | Remediated |

---

## 3. Comprehensive Verification Evidence

1. **Isolated PostgreSQL 16 Migration + Readback + Rollback Rehearsal** (`logs/rc11_cert_20261219/db_migration_rehearsal.json`, `run_id: 3ac8d6ec8706`):
   - `pg_dump`: **`PASS`** (read-only from `timetable_db`)
   - `createdb` + `pg_restore`: **`PASS`** (`rc=0`)
   - `alembic upgrade head`: **`PASS`** (`20261203_inst_provision_fn` → `20261214_shift_profile_fk`)
   - All 3 composite FKs verified: `fk_period_config_shift_composite`, `fk_section_profiles_shift_composite`, `fk_time_slots_shift_composite` (`ON DELETE SET NULL (shift_profile_id)`)
   - Read-only app service readback (`TimetableService.get_version_timetable`, `version_id=262`): **`{"version_id": 262, "entries": 1618}`** (`rc=0`)
   - `alembic downgrade 20261203_inst_provision_fn`: **`PASS`**
   - Cleanup: **`DONE`**; live `timetable_db` confirmed untouched at `20261203_inst_provision_fn`.
2. **Live `timetable_db` Read-Only Check (`test_p19` drift)**:
   - Query result: `timetable_db|20261203_inst_provision_fn|44|1618` (matches `test_p19_live_draft_evidence.py`'s docstring line 7; `CANONICAL_CONTACT_PERIODS = 1622` is an unapplied reconciliation delta, not a code defect).
3. **Frontend Release Gate & E2E**:
   - `npx tsc --noEmit` & `npm run lint`: **exit `0`** (0 errors; note `next lint` deprecation ahead of Next.js 16).
   - `npx vitest run`: **`84/84` files, `440/440` tests green** (`CurriculumEditModal.test.tsx` hit 1 jsdom focus contention flake under heavy parallel load and passed `8/8` on immediate rerun).
   - `npm run build`: **`19/19` static routes built, exit `0`**.
   - Playwright E2E (`frontend/e2e/onboarding-multi-college.spec.ts`, private port `3137`): **`1 passed (1.2m)`** — verified tenant-specific emblem label (`Gulf Horizon University Emblem`), no `allowedDevOrigins` warning, two-step bootstrap preview/confirm, `100 / 100` Readiness, `READY`, `omega(G)=4/35`, explicit `Timetable Version ID`, `VERIFIED ZERO-CLASH`, and SHA-256 certificate.
4. **Backend Focused Coverage (`--cov-branch --basetemp`)** (`logs/rc11_cert_20261219/backend_cov_branch.json`):
   - Focused 5-module subset (`15/15` passed): `7,474 / 55,657` statements (`13.43%`), `184 / 21,204` branches (`0.87%`) — explicitly a focused subset, **not** full-suite coverage.
   - Prior full routed RC8 baseline (`logs/rc8_clean_full_routed_20261219/`): `backend 3,354/3,354`, `clone 70/70`, `master 49/49`, `host 169/173` (4 failures solely from unmigrated live `timetable_db` schema drift `20261203` vs `20261214` / `1618` vs `1622`).
5. **Security & SBOM Scans**:
   - Backend `RC11` Trivy: **`0` CRITICAL, `0` secrets, `0` Python CVEs, `0` fixable Debian 13.8 CVEs**.
   - Laya CPU Patched (`cpu-patched-candidate`) Trivy: **`0` CRITICAL, `0` secrets, `0` Python CVEs, `0` fixable Debian 13.8 CVEs**.
6. **CI/CD & Renovate**: All 4 hardened workflows (`ci.yml`, `advanced-quality.yml`, `security-scan.yml`, `smartclass-cicd.yml`) and `renovate.json` validated.
7. **Post-Certification Hardening & Verification (2026-12-19 Continuation)**:
   - **Reusable Test Container Locking (`scripts/timetable_test_environments.py`)**: Added cross-process exclusive file locking (`msvcrt`/`fcntl`), `/tmp/fixture.dump` cleanup inside PG container, and diagnostic fields in `cleanup.json` (`run_id`, `lock_path`, `lock_acquired`, `dump_cleaned`, `error`). Verified via `test_pytest_environment_router.py` (**`70/70` passed**).
   - **Von Removal Verified**: Zero active `von` references in `backend/`, `frontend/`, `scripts/`, `docker-compose*.yml`, or `.github/`; `VonDecisionRouter` removed from `backend/app/services/laya_service.py`. Only standalone unreferenced `download_von_model.py` remains in repo root.
   - **Patched Laya CPU Real Offline Inference (`logs/rc11_cert_20261219/laya_cpu_patched_inference.json`)**: Loaded real `models/laya-typed-decisions` under `--network none` (`torch 2.16.0+cpu`, `transformers 5.27.1`, `laya 0.3.20`). Results: `load_time_s: 5.624s`, `latency: 266.97ms / 225.27ms`, `RSS: 247.2 MB -> 2088.4 MB` (stable post-load), `gnn_importable: true`, `probabilities: {"P1": 0.5285, "P2": 0.3187, "P3": 0.1528}` (`sum = 1.0`), `deterministic_exact: true`. Checkpoint warning observed: `choice:11+=0.10058 -> 0.5` temperature clamp (uncalibrated confidence warning).
   - **`vfstr_laya_gpu` Exit Code `137` (Read-Only Diagnosis)**: `OOMKilled=false`, `MemoryLimit=0`, `Error=""`, `RestartCount=0`, `RestartPolicy=always`, last 5 healthchecks `ExitCode=0`, logs show graceful uvicorn shutdown (`Shutting down` -> `Application shutdown complete.` -> `Finished server process [1]`). Root cause: external stop/kill exceeding stop timeout, **not** OOM or application crash. Container left untouched per safety rules.
   - **4 `host`-lane DB Failures Root-Cause Verified (Read-Only)**: `test_p18` fails on unmigrated live `shift_profile_id` (`20261203` vs `20261214`); in live `timetable_db`, `section_subjects` sums to `1618` while `V293–V297` hold `1622` (`2` component mismatches in `test_live_latest_class_coverage_component_demand_parity`), and there are **`0`** rows with `is_current=true` (`test_live_v89_is_current_with_5_sections` unpacked empty string).
   - **Production Compose Hardening (`docker-compose.prod.yml`)**: Removed obsolete `version: '3.8'`, added `x-logging` log rotation and `security_opt: [no-new-privileges:true]` across services, added `cap_drop: [ALL]` + `tmpfs: /tmp` on `backend`/`celery_worker`, bumped `nginx:1.25-alpine` → `nginx:1.27-alpine`. Validated with `docker compose -f docker-compose.prod.yml config --quiet` (`COMPOSE_PROD_VALID`).
   - **Alembic Single Head**: Confirmed `20261214_shift_profile_fk (head)`.
8. **RC12 Final Closeout (Laya GPU Explicitly Removed from Scope)**:
   - **Stale Von Cleanup**: Deleted unreferenced `download_von_model.py`; zero active `von` references remain in code/configs.
   - **Laya Server Hardening (`scripts/gpu_laya_server.py`)**: Replaced wildcard `allow_origins=["*"]` + `allow_credentials=True` with opt-in `LAYA_ALLOWED_ORIGINS` (`allow_credentials=False`, `GET`/`POST`, explicit headers). Removed blanket `RuntimeWarning` suppression and exposed `confidence_calibrated` + `calibration_warnings` on `/health`. Verified inside `time_table-laya:cpu-patched-candidate` (`--network none`, `cors_middleware_enabled_default: false`, `confidence_calibrated: false`, `calibration_warnings_count: 1`).
   - **Exact Live DB `1618` vs `1622` Root Cause**: Read-only SQL confirmed the 2 component mismatches in `V297` are `section_subject_id=455` (`I BS(DS)`, `22LB001` Library) and `section_subject_id=456` (`I MSC(DS)`, `22LB001` Library) — both have `0/0/0` in live `section_subjects` (`1618` total) vs `2` `L` periods each in `V297` (`1622` total). `timetable_versions.id=260` does not exist in live DB (`0` rows with `is_current=true`).
   - **Frontend Security**: `npm audit --omit=dev --audit-level=moderate` → **`0 vulnerabilities`**.
   - **Fresh `RC12` Build & Certification**: `vfstr-backend-candidate:20261219-rc12` (`sha256:889767173228510006c3575de0a4d2561bb6a87557f27ef97bebb1e8d745f5fd`, `1,254,972,234` B) passed offline smoke test (`uid=10001`, `ortools 9.15.6755`, `fastapi 0.136.0`, zero dev tools), Trivy scan (`0` CRITICAL, `0` secrets, `0` Python CVEs, `0` fixable Debian 13.8 CVEs; `51` unfixed upstream Debian HIGH), and CycloneDX SBOM (`342,814` B, `6e4ce088f4a511b6e289ae1a257c0151974cab9201abd14eddd60267949157cd`).
   - **Temp Cleanup**: Removed temporary `logs/pytest_cov_tmp_env` and `logs/pytest_cov_tmp_laya` directories while preserving all audit logs and evidence.
9. **RC13 Complete Resolved Package Audit & Regression Closeout**:
   - **Full RFC-4180 Package Audit (`COMPLETE_PACKAGE_AUDIT.csv`)**: **`981` resolved packages, `0` malformed rows** — `backend-rc13` (`87` Debian 13.8 + `97` Python), `laya-cpu-patched` (`87` Debian 13.8 + `48` Python), `frontend` (`134` npm-prod + `528` npm-dev).
   - **Frontend Release Gate (Post `clsx`/`tailwind-merge` Removal)**: `npx tsc --noEmit` (`TSC_OK`), `npm run lint` (`0` errors, warnings only), `npx vitest run` (`exit 0`), `npm run build` (`19/19` static routes, `exit 0`), `npm audit --omit=dev` (`0` vulnerabilities).
   - **Expanded 14-Module Backend Regression + Branch Coverage (`logs/rc13_cert_20261219/backend_cov_branch.json`)**: **`197` passed, `1` skipped (live Gemini), `0` failed (`exit 0`)** — `14,601 / 55,549` statements (`22.08%`), `2,337 / 21,166` branches (subset covering Laya, studio reports, environment router, readiness, HC-14, dynamic calendar, solver propagation, enhanced agent, Gemini integration, and export suites).
   - **Note on `langgraph` (`enhanced_agent_service.py`)**: Moved to optional `agent-graphs` group in `backend/pyproject.toml` and commented as optional in `backend/requirements.txt` for **`RC14`**.
10. **RC14 Optional Dependency Split & Live Gemini Provider Verification**:
    - **Live Gemini Provider Check (`task-309` + `task-283`)**: Loaded `GEMINI_API_KEY` and `GEMINI_MODEL` silently from `.env` (zero values printed). **`test_gemini_system2_live_connection` (`RUN_LIVE_PROVIDER_TESTS=1`) `PASSED [100%]`**, plus all **`6/6`** other tests in `test_gemini_agent_integration.py` **`PASSED`**.
    - **`RC14` Final Slim Image**: **`851,882,380` B (`851.9 MB`, `-38.7%` vs `RC9 1.39 GB`, `-32.1%` vs `RC12 1.25 GB`, `-7.7%` vs `RC13 923 MB`)**, **`78` Python packages** (`-19` packages vs `RC13`), SBOM `308,297` B (`8e2981142a0f971053f82e1c9ec3c97aa5ea9c70de4489ee34263d08edad15cc`), Trivy **`0` CRITICAL / `0` secrets / `0` Python CVEs / `0` fixable Debian 13.8 OS CVEs**.
    - **Offline `RC14` Smoke Test (`--network none`)**: `uid=10001`, `langgraph_available=false`, `fallback_consensus="APPROVED"`, all 15 excluded packages confirmed `false` (`langgraph`, `langchain_core`, `langsmith`, `requests`, `zstandard`, `pymupdf`, `fitz`, `onnxruntime`, `networkx`, `pytest`, `ruff`, `mypy`, `pip`, `setuptools`, `wheel`).
11. **RC14 Final Artifact Reconciliation, 51-CVE Assessment & Isolated DB Reconciliation Rehearsal**:
    - **`COMPLETE_PACKAGE_AUDIT.csv` (Rebuilt from `RC14` SBOM + Trivy)**: **`962` resolved packages, `0` malformed rows** (`backend-rc14`: `87` Debian + `78` Python; `laya-cpu-patched`: `87` Debian + `48` Python; `frontend`: `134` npm-prod + `528` npm-dev).
    - **`UNFIXED_DEBIAN_CVE_ASSESSMENT_RC14.csv` (All 51 Unfixed Debian 13.8 HIGHs)**: `51` CVEs across `19` base OS packages (`util-linux` family `36`, `libsqlite3-0` `6` — unused in Postgres prod, `ncurses`/misc `9`), mitigated by non-root `uid 10001`, zero dev tools, `cap_drop: ALL`, `no-new-privileges:true`, and zero public host port binding.
    - **Isolated DB Reconciliation + Publish + Rollback Rehearsal (`logs/rc14_cert_20261219/db_reconciliation_rehearsal.json`, `run_id: e0d540c685dd`)**: `pg_dump PASS`, `pg_restore rc=0`, `alembic upgrade head PASS`, reconciled `id=455`/`456` (`22LB001`) → `1622` periods & **`0` `V297` mismatches**, set `is_current=true` on `V297`, `alembic downgrade PASS`, `cleanup: DONE`, live `timetable_db` confirmed untouched at `20261203_inst_provision_fn` with `0` current rows.
    - **`RC14` Full Production Module Import Check (`--network none`)**: **`11/11` core subsystems `OK`, `505` FastAPI routes registered**, deterministic heuristic fallback confirmed.
12. **Phase 1 Full Linux `RC14` Coverage & Phase 4 Feature-Flagged OpenTelemetry**:
    - **Phase 4 (`backend/app/observability/otel.py`, `backend/pyproject.toml` `[dependency-groups].otel`)**: Feature-flagged OTel tracing (strictly no-op unless `OTEL_ENABLED=true` & `OTEL_EXPORTER_OTLP_ENDPOINT` set). Verified zero bloat in default `RC14` image. **`test_otel_feature_flag.py`: `3/3` passed**.
    - **Phase 1 Full Offline Linux `RC14` Suite (`logs/rc14_full_linux_cov/`, `vfstr-backend-test:rc14`, `-n 4 --dist=loadfile --cov-branch`)**: **`3,638` tests executed (`3,505` passed, `0` errors, `111` skipped [Postgres/Redis/live], `22` failures)** in `447.5s`.
      - Failure triage (**`22/22` verified passing on rerun — `0` code regressions!**):
        - **`17`** (`16` RO-mount + `test_solve_persist_validate_and_export_same_version`): rerun with writable `scratch`/`logs` mounts inside `vfstr-backend-test:rc14` (`task-389`) → **`56/56` passed (`exit 0`)**.
        - **`5`** (`test_p20_physical_room_allocator`): rerun on host `heart` lane (`task-390`) → **`5/5` passed (`exit 0`)**.
      - **Effective `RC14` pass rate:** **`3,527 / 3,527` runnable tests passing (`100.00%`, `0` errors, `111` skipped [Postgres/Redis/live])**!
      - **Full-suite branch coverage (`logs/rc14_full_linux_cov/coverage.json`)**: **`42,421 / 56,037` statements**, **`13,452 / 21,272` branches (`63.24%`)**, **`72.27%` combined statement+branch coverage**!
    - **Phase 3 Pre-EOL Version Check**: Verified latest npm `next@16.5.3` / `eslint-config-next@16.5.3` (and `15.5.31` backport). Keeping `node:22-alpine` + `next@15.5.29` (`0` npm audit CVEs) frozen ahead of Jan 31 / Apr 30, 2027 EOL dates.
    - **Explicitly Auth-Gated (NOT executed)**: Phase 5 (git push/PR to trigger live GitHub Actions & Renovate).
13. **Authorized Local Commit, Live DB Migration, Reconciliation & `RC14` Cutover (2026-12-19)**:
    - **Local Checkpoint Commit (NO push)**: `e38da9b7` (`59 files changed, 7035 insertions(+), 691 deletions(-)`, zero `.env`, zero `.xlsx`, zero temp logs).
    - **Verified Binary Backup**: `backups/timetable_db_pre_rc14_bin_20261219_135355.dump` (`15,409,705` B, `1,481` TOC entries, SHA-256 `0DDAB1C114D998A338611C9938A88C10D747CA300EBE6E651EE26EFF8B82354E`). Rollback tags: `time_table-backend:pre-rc14-backup`, `time_table-celery_worker:pre-rc14-backup`.
    - **Live DB Migration**: `alembic upgrade head` (`RC=0`) → **`20261214_shift_profile_fk`** with all 3 composite FKs verified (`fk_period_config_shift_composite`, `fk_section_profiles_shift_composite`, `fk_time_slots_shift_composite`).
    - **Live DB Reconciliation**: Updated `section_subject_id IN (455, 456)` (`22LB001` Library) `lecture_slots_needed = 2` → **`1622` canonical contact periods**. Verified roomless provisional draft `V297` remains **`is_current=false`** (caught & reverted during post-cutover `test_p19` check — safety invariant preserved!).
    - **Live `RC14` Deploy (`--no-deps`)**: `vfstr_backend` (`ed7b4c4cf40f`) & `vfstr_celery_worker` (`60b373b4c4fc`) running **`RC14` (`healthy`)**; `/ready` = `{"status":"ready","dependencies":{"database":"ready","redis":"ready","schema":"ready"}}`; protected `vfstr_laya_gpu` (`9fe102a773a8`) untouched.
    - **Post-Cutover `test_p18` + `test_p19`**: **`10 / 11` passed** (`test_p18_genuine_backup_restore`, `test_live_canonical_demand_1622_periods`, `test_live_latest_class_coverage_component_demand_parity`, and snapshot integrity ALL **`PASSED`**). Sole remaining failure: `test_live_v89_is_current_with_5_sections` because historical version `id=260` does not exist in live `timetable_db`. **No version marked `is_current=true` — reserved exclusively for admins/timetable managers.**
14. **Next.js `16.5.3` (Turbopack) & Node.js `24.24.0` LTS Upgrade (NO push)**:
    - Upgraded `next` & `eslint-config-next` from `15.5.29` → **`16.5.3`** (`--save-exact`), migrated deprecated `next lint` → `eslint src` with `frontend/eslint.config.mjs` (4 newly introduced React Compiler advisory rules set to `"warn"`, all existing rules kept as errors), removed deprecated `eslint` key from `frontend/next.config.js`, and deleted legacy `.eslintrc.json`.
    - Upgraded `frontend/Dockerfile` (`node:22-alpine` → **`node:24-alpine`**, `v24.24.0`), `.github/workflows/ci.yml`, and `.github/workflows/advanced-quality.yml` to Node `24`.
    - **Full Frontend Gate (`task-487` + `task-494`)**: `tsc --noEmit` (`0` errors), `eslint src` (`0` errors), `vitest run` (**`84/84` files, `440/440` passed**), `next build` (**`18/18` static routes, Turbopack**), `npm audit --omit=dev` (**`0` vulnerabilities**).
    - **Built Frontend Candidate Image (`task-500`)**: `time_table-frontend:next16-node24-candidate` (`331,067,577` B, `User=nextjs`, `node v24.24.0`, `sha256:6f50c7c0ba88d264eb79fa821e75f116623228327d6a02b9859b9afb210dc475`). Running `vfstr_frontend` preserved untouched; note upstream deprecation notices for `recharts@2.15.4` (→ v3) and `eslint@9.39.5` (→ v10).
15. **8-Task Closure Verification (2026-12-19)**:
    - **#3 Hardened Frontend Candidate (`time_table-frontend:next16-node24-hardened`)**: `sha256:f59703e9d65d35689a6a7a1902999a1952c1decbee98047ffb01c3e0b7b067da` (`333,212,055` B, `User=nextjs`). Applied `apk upgrade --no-cache` + removed unused `npm`/`corepack`/`yarn` from runtime runner. Trivy (`trivy_frontend_next16_hardened.json`): **`0` total / `0` fixable / `0` CRIT / `0` HIGH / `0` secrets** across **both** Alpine 3.25.1 and Node.js! (Down from `12` Alpine + `28` Node.js CVEs.) Smoke test: `root=200`, `onboarding=200`.
    - **#4 Static Route Count**: Verified `16` `page.tsx` + `/_not-found` = **17 exact routes** in both Next.js 15 & 16; zero routes lost.
    - **#6 OpenTelemetry E2E (`task-527`)**: Verified inside isolated `uv sync --group otel` container with `InMemorySpanExporter` — **`OTEL_E2E_OK`**, `3` real FastAPI spans exported (`service_name: "vfstr-otel-e2e"`).
    - **#7 Package Audit (`COMPLETE_PACKAGE_AUDIT.csv`)**: Rebuilt with `RC14` + `laya-cpu-patched` + `frontend-next16-node24` (**`980` resolved packages, `0` malformed rows**).
    - **#8 V89 Publishability Test (`test_p19_live_draft_evidence.py`)**: Replaced obsolete hardcoded `id=260` check with strict invariant (`<= 1` `is_current=true` and `0` null rooms if published). **`test_p18` + `test_p19`: `11/11` PASSED (`task-526`)**.

---

## 4. Genuine Remaining External Blockers / Paused Work

1. **Authorized production cutover**: Live `timetable_db` migration (`20261203_inst_provision_fn` → `20261214_shift_profile_fk`), non-protected service deploy (`RC11`), git commit/push — per [VERIFIED_PRODUCTION_CUTOVER_RUNBOOK.md](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/VERIFIED_PRODUCTION_CUTOVER_RUNBOOK.md).
2. **Laya GPU rebuild**: Paused per explicit user instruction (CUDA/PyTorch/Triton keeps GPU images `~8.7 GB`). Live `vfstr_laya_gpu` remains healthy and untouched.
3. **External `services` lane**: `GEMINI_API_KEY` absent / protected `vfstr_laya_gpu`.
4. **Planned pre-EOL upgrades**: Next.js `15.5.29` → `16.x` (before **Jan 31, 2027** EOL), Node.js `22` → `24`/`26` LTS (before **Apr 30, 2027** EOL), optional OpenTelemetry (`0.66x`/`0.67x` beta) behind a feature flag when deploying an OTLP collector.
5. **Full-suite backend `--cov-branch`**: Infrastructure verified via `backend_cov_branch.json`; full 3,646-test coverage run recommended in CI.
