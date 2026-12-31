# Smart Timetable Management SaaS

**Configurable, multi-institution academic timetabling with constraint programming, fail-closed tenant isolation, and independent hard-constraint validation.**

[![FastAPI](https://img.shields.io/badge/FastAPI-0.136.0-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-16.5.3-000000?style=flat-square&logo=nextdotjs&logoColor=white)](https://nextjs.org)
[![React](https://img.shields.io/badge/React-19.3.1-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev)
[![OR-Tools](https://img.shields.io/badge/OR--Tools-9.15.6755-4285F4?style=flat-square&logo=google&logoColor=white)](https://developers.google.com/optimization)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org)
[![Redis](https://img.shields.io/badge/Redis-7-DC382D?style=flat-square&logo=redis&logoColor=white)](https://redis.io)
[![Celery](https://img.shields.io/badge/Celery-5.5.3-37814A?style=flat-square&logo=celery&logoColor=white)](https://docs.celeryq.dev)
[![OpenAPI](https://img.shields.io/badge/OpenAPI-3.1.0-6BA539?style=flat-square&logo=openapiinitiative&logoColor=white)](docs/site/docs/apis.md)

[![CI](https://github.com/9046balaji/Time-Table/actions/workflows/ci.yml/badge.svg)](https://github.com/9046balaji/Time-Table/actions/workflows/ci.yml)
[![Security](https://github.com/9046balaji/Time-Table/actions/workflows/security-scan.yml/badge.svg)](https://github.com/9046balaji/Time-Table/actions/workflows/security-scan.yml)
[![Docker Publish](https://github.com/9046balaji/Time-Table/actions/workflows/docker-build-and-publish.yml/badge.svg)](https://github.com/9046balaji/Time-Table/actions/workflows/docker-build-and-publish.yml)

[Overview](#overview) ·
[Capabilities](#capabilities--maturity-matrix) ·
[Architecture](#system-architecture) ·
[Scheduling Engine](#scheduling-engine--algorithms) ·
[AI & Multi-Agent](#ai-ml--multi-agent-governance) ·
[Security](#security--multi-tenant-isolation) ·
[Benchmarks](#verified-benchmarks--evidence) ·
[Quick Start](#quick-start) ·
[Documentation](#documentation-map)

> **Verification snapshot (`c0a63915`, 2026-12-30):** All versions, module counts, database metrics, and test outcomes below reflect current source code and executed evidence. Historical institutional baselines and benchmark runs are labeled separately. **Full production readiness and institutional acceptance remain release-gated** — file or class presence does not establish end-to-end certification.

---

## Overview

Higher-education timetable scheduling is an NP-hard combinatorial optimization problem across student cohorts, faculty qualifications, physical rooms, lab continuity, calendar boundaries, and institutional regulations. Historically managed in multi-sheet Excel workbooks, manual revisions routinely produce hidden room collisions, cascading swap regressions, and un-auditable policy overrides.

This platform replaces spreadsheet-only scheduling with a **multi-institution SaaS** system governed by strict operational priorities:

1. **Data safety and hard-constraint correctness** (never traded for speed or score)
2. **Functional correctness and reliability** (authoritative DB state, deterministic validation)
3. **Maintainability and reproducibility** (schema-driven configs, pinned toolchains, drift checks)
4. **Performance and operator usability** (localized repair, async workers, responsive web UI)

### Design Principles

- **Zero institution-specific hardcoding:** Working days, periods, shifts, durations, workloads, room classifications, and academic policies are configuration-driven per tenant. Missing or invalid configuration fails explicitly rather than falling back to another institution's defaults.
- **Database as source of truth:** Imported `.xlsx` workbooks serve as source evidence, not live state. Approved academic policies govern scheduling; conflicts are reported explicitly rather than silently resolved.
- **Authoritative deterministic validation:** CP-SAT constraints, PostgreSQL locks, and independent validation always override heuristics, AI predictions, or agent proposals.

---

## Capabilities & Maturity Matrix

To prevent conflating prototype modules with certified features, capabilities are categorized by implementation status:

| Domain | Capability | Status | Evidence / Entrypoint |
| --- | --- | --- | --- |
| **Multi-Tenancy** | Institution onboarding, tenant-scoped CRUD, PostgreSQL forced RLS (`78/80` tables, `82` policies) | **Implemented** (verified on isolated PG16) | `backend/app/core/database.py`, `backend/app/api/v1/institutions.py` |
| **Auth & RBAC** | JWT auth, 8 institutional roles, Redis 7 session revocation (`issued_at_ms <= int(user_revoked_at)`), department scoping | **Implemented** | `backend/app/core/auth.py` |
| **Master Data & Policies** | Faculty, rooms, subjects, sections, shifts, period grids, academic policy versions, preflight readiness | **Implemented** | `backend/app/api/v1/configure.py`, `backend/app/services/academic_policy_compiler.py` |
| **Imports & Self-Service** | OOXML/ZIP-bomb guarded `.xlsx` import, row-locked self-service lifecycle (`ensure_not_locked(..., for_update=True)`) | **Implemented** | `backend/app/core/workbook_security.py`, `backend/app/services/self_service_service.py` |
| **Scheduling & Repair** | Hierarchical CP-SAT generation, `O(N)` `ConflictChecker`, `O(1)` `ScheduleIndexStore`, localized LNS repair, durable job lifecycle | **Implemented** (full 44-sec candidate remains release-gated) | `backend/solver/csat_solver.py`, `backend/app/services/durable_solve_jobs.py` |
| **Exports & Feeds** | Excel, PDF, iCalendar (`.ics`) exports, `HMAC`-signed calendar feeds, substitution dispatch | **Implemented** | `backend/app/api/v1/export.py`, `backend/app/api/v1/calendar.py` |
| **Frontend Workspace** | 17 Next.js App Router pages (dashboard, schedule grid, AI wizard, constraints, configure, analytics, scenarios, onboarding, self-service, substitute, export, import, telemetry, settings) | **Implemented** (`88/88` Vitest files passing) | `frontend/src/app/` |
| **Laya System 1 Engine** | `convaiinnovations/laya-typed-decisions` (ModernBERT-large, 421M) intent/risk/substitute triage with deterministic fallback | **Implemented (profile-gated; calibration required)** | `backend/app/services/laya_service.py` (`profiles: ["laya"]`) |
| **Alternative Solvers & RL** | Genetic algorithm, beam search, Benders decomposition, adaptive LNS-RL, neural warm start | **Experimental / fallback-guarded** | `backend/solver/{genetic_algorithm,beam_search,benders_decomposer,adaptive_lns_rl,neural_warm_start}.py` |
| **Multi-Agent & Disruption Sim** | Consensus types (`AgentVote`, `AgentCritique`), SHA-256 oscillation detection, disruption scenarios, exam scheduling | **Implemented (deterministic rules authoritative)** | `backend/app/services/{multi_agent_scheduler,mission_simulator,exam_scheduler_agent}.py` |
| **WhatsApp Gateway** | WAHA webhook and substitute confirmation flow | **Profile-gated (`whatsapp`)** | `docker-compose.yml`, `backend/app/api/v1/substitute.py` |
| **Production Cutover** | Live least-privilege DB credential migration, full institutional timetable acceptance & sign-off | **Planned / release-gated** | [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) |

---

## System Architecture

The platform separates edge routing, stateless ASGI request handling, asynchronous Celery job execution, optional isolated AI inference, and tenant-enforced PostgreSQL persistence.

![System Architecture](docs/architecture/generated/png/system_architecture.png)

### Repository Inventory (Verified at `c0a63915`)

| Layer | Count | Source Path |
| --- | ---: | --- |
| Frontend App Router pages | 17 | `frontend/src/app/**/page.tsx` |
| Frontend `src/lib` modules | 29 (20 edges, 0 cycles) | `docs/architecture/evidence/frontend_lib_dependencies.json` |
| Backend API v1 router modules | 29 (excl. `__init__.py` & `router.py`) | `backend/app/api/v1/` |
| Backend core / service / model modules | 24 / 124 / 44 | `backend/app/{core,services,models}/` |
| Solver / task / parser modules | 51 / 8 / 6 | `backend/{solver,tasks,parser}/` |
| Alembic migration files | 66 (single head: `20261229_solver_execution`) | `backend/alembic/versions/` |
| Database tables (PG16 isolated catalog) | 80 total (78 forced RLS, 82 policies, 226 PG FKs) | `scripts/bootstrap_fresh_db.py` |
| OpenAPI 3.1.0 paths / operations / tags | 413 / 552 / 33 | Offline export from `backend/main.py` |
| Docker Compose services | 12 (`10` named containers + `2` profile-gated tasks) | `docker-compose.yml` |
| GitHub Actions workflows | 5 | `.github/workflows/*.yml` |
| Backend pytest files | 436 | `backend/tests/**/test_*.py` |

### Technology Stack (Pinned Manifest Versions)

| Layer | Stack & Verified Versions | Manifest |
| --- | --- | --- |
| **Backend API** | Python 3.11+, FastAPI `0.136.0`, Starlette `1.3.1`, Uvicorn `0.35.0`, Pydantic `2.12.5`, MCP `2.3.0`, SSE-Starlette `3.0.3` | `backend/requirements.txt` |
| **Data & Migrations** | PostgreSQL 16 (forced RLS), PgBouncer, SQLAlchemy `2.0.35` (async), `asyncpg` `0.29.0`, Alembic `1.13.2` | `backend/requirements.txt` |
| **Cache & Async Tasks** | Redis 7, Celery `5.5.3` (`redis<=5.2.1` for `kombu` compatibility) | `backend/requirements.txt` |
| **Optimization & I/O** | Google OR-Tools `9.15.6755`, NumPy `>=1.26.0`, OpenPyXL `3.1.5`, ReportLab `>=4.0.0`, `psutil>=6.0.0` | `backend/requirements.txt` |
| **Frontend UI** | Next.js `16.5.3`, React `19.3.1`, TypeScript `^5.6.2`, Tailwind CSS `^3.4.13`, Zustand `^4.5.5`, Axios `^1.23.0`, Recharts `^2.12.7`, Motion `^14.14.0` | `frontend/package.json` |
| **Testing & Quality** | `pytest` `9.0.3`, `ruff` `0.6.9`, `mypy` `1.11.0`, `bandit` `1.9.4`, Vitest `4.1.12`, Playwright `^1.61.1`, ESLint `9.39.5`, `oxlint`, `knip` | `backend/requirements-dev.txt`, `config/quality/requirements-quality.txt`, `frontend/package.json` |
| **Docs & Diagrams** | Zensical `0.1.8`, `pdoc` `16.0.0`, `griffe` `2.5.0`, Redocly CLI `2.99.0`, Spectral `6.17.1`, `markdownlint-cli2` `0.25.0`, `cspell` `10.7.0`, `lychee` `0.24.2`, Vale `3.33.2`, Structurizr (digest-pinned), Draw.io `33.0.9`, Mermaid CLI `12.2.0`, D2 `v0.12.0`, PlantUML `1.2026.10`, Graphviz `16.1.3` | `config/docs/`, `docs/zensical.toml` |

---

## Scheduling Engine & Algorithms

The scheduling core lives under `backend/solver/` (51 modules) and treats hard-constraint satisfaction and truthful status reporting as non-negotiable invariants.

![Solver Architecture](docs/architecture/generated/png/solver_architecture.png)

- **Hierarchical CP-SAT (`backend/solver/csat_solver.py`):** Formulates timetabling with Google OR-Tools CP-SAT using configured calendar coordinates, exact teaching demand, continuity rules, room compatibility, and soft-penalty objectives.
- **Status truthfulness (`_certify_cp_status`):** Reports `OPTIMAL` **only** when `status == "OPTIMAL"`, both `objective` and `bound` are finite, and `objective == bound`. Gap-tolerance terminations are downgraded to `FEASIBLE` (`WITHIN_GAP_TOLERANCE`).
- **Conflict checking (`backend/solver/conflict_checker.py`):** Independent validator evaluating physical-room, faculty, and section clashes using actual overlapping clock intervals and normalized resource identities.
- **Incremental UI validation (`backend/solver/incremental_validator.py`):** In-memory inverted index (`ScheduleIndexStore`) providing low-latency move/swap feasibility checks for interactive editing.
- **Targeted repair & alternatives:** Localized LNS repair (`lns_repair_solver.py`), hybrid CP-SAT orchestration (`hybrid_cpsat_solver.py`), genetic algorithm (`genetic_algorithm.py`), beam search (`beam_search.py`), and Benders decomposition (`benders_decomposer.py`).
- **Deterministic snapshotting:** `_canonical_snapshot_value()` sorts keys and canonicalizes inputs; `_write_hierarchical_solver_input_snapshot()` stays disabled unless both an explicit path and a synthetic fixture classification are set (prevents accidental export of personal data).

---

## AI, ML & Multi-Agent Governance

All AI/ML components operate strictly behind deterministic constraint gates and preserve zero-downtime rule-based fallbacks.

![AI/ML & Multi-Agent Governance](docs/architecture/generated/png/ai_ml_integration.png)

- **Laya System 1 (`backend/app/services/laya_service.py`):** Wraps local `convaiinnovations/laya-typed-decisions` (ModernBERT-large, 421M parameters, `models/laya-typed-decisions/model.safetensors`, ~842 MB) behind `RemoteLayaRouter` (`follow_redirects=False`, scheme-validated URLs, `LAYA_REQUEST_TIMEOUT_S` default `5.0s`) and `LayaDecisionEngine` (`classify_intent`, `evaluate_repair_risk`, `select_best_substitute`).
  - **Runtime profile:** Commit `e103cc4d` switched the default Compose service to CPU (`vfstr_laya_cpu`, gated under `profiles: ["laya"]`). Both `vfstr_laya_gpu` and `vfstr_laya_cpu` are protected services.
  - **Calibration caveat:** Out-of-the-box `ECE = 0.213` (Brier `0.062`); probability thresholds require local labeled calibration before production gating. Keep `USE_TF=0` before importing `transformers`/`laya`.
- **RL & warm-start modules (experimental):** `adaptive_lns_rl.py` and `neural_warm_start.py` are isolated behind deterministic baselines and cannot bypass validation.
- **Multi-agent consensus (`backend/app/services/multi_agent_scheduler.py`):** Uses typed `AgentCritique` (`HARD_VETO` / `SOFT_PENALTY`), `AgentVote`, and SHA-256 `hash_schedule_state()` fingerprints to detect A–B repair oscillation loops.
- **Campus disruption & exam agents:** `mission_simulator.py` and `exam_scheduler_agent.py` support emergency outage/absence simulations and exam timetabling workflows.

---

## Security & Multi-Tenant Isolation

![Security, Trust Boundaries & RLS](docs/architecture/generated/png/security_trust_boundaries.png)

- **Authentication & RBAC (`backend/app/core/auth.py`):** Enforces `OAuth2PasswordBearer(auto_error=True)` across 8 `VALID_INSTITUTIONAL_ROLES`: `SUPER_ADMIN`, `ADMIN`, `INSTITUTION_ADMIN`, `RESOURCE_MANAGER`, `DEPT_COORDINATOR`, `HOD`, `FACULTY`, `STUDENT`. `ensure_department_scope()` fails closed (`403`) on missing/mismatched `dept_id`; `RESOURCE_MANAGER` writes require explicit assignment (`require_explicit_assignment_for_rm=True`).
- **Redis 7 session revocation:** Stores SHA-256 digests under `auth:session-revocation:v1:{token,user}:<digest>`. Fails closed with `503` when Redis is unavailable, and enforces `issued_at_ms <= int(user_revoked_at)` so same-millisecond tokens are rejected.
- **PostgreSQL forced RLS (`backend/app/core/database.py`):** Binds transaction-local `app.current_institution_id` via `set_config(..., true)`. Verified on an isolated PG16 instance bootstrapped via `scripts/bootstrap_fresh_db.py`: **80** public tables, **78** with `ENABLE` + `FORCE ROW LEVEL SECURITY`, **82** `pg_policies`, only `alembic_version` and `institutions` non-forced. Under non-privileged `timetable_app` (`NOSUPERUSER NOBYPASSRLS`), unset GUC returned `0` rows, tenant `901` saw only `DA:901`, tenant `902` saw only `DB:902`, and cross-tenant `INSERT` was rejected by RLS.
- **Workbook upload defense (`backend/app/core/workbook_security.py`):** `validate_xlsx_bytes` / `validate_xlsx_file` guard all import/parser entrypoints against malformed OOXML, traversal, encryption, and ZIP-bomb payloads.
- **Self-service & edit locking:** Bulk/import update paths enforce `SelfServiceService.ensure_not_locked(..., for_update=True)` and lock parent `Faculty`/`Room` rows before transitioning submissions.
- **Compensating control (`CVE-2026-137940`):** `backend/app/core/security_mitigations.py` disables `PIL.ImageMath.{eval,unsafe_eval,lambda_eval}` idempotently across entrypoints until an upstream patched Pillow release is published.

![Core Multi-Tenant Database ERD](docs/architecture/generated/png/database_erd_core.png)

---

## DevOps, DevSecOps & Observability

### Docker Compose Topology (`docker-compose.yml`)

| Container | Role | Profile |
| --- | --- | --- |
| `vfstr_postgres` | PostgreSQL 16 authoritative database (forced RLS) | default |
| `vfstr_pgbouncer` | Connection pooler | default |
| `vfstr_redis` | Redis 7 broker, cache, and session revocation store | default |
| `vfstr_backend` | FastAPI ASGI backend with startup schema parity probe | default |
| `vfstr_celery_worker` | Asynchronous scheduling, repair, and export workers | default |
| `vfstr_celery_beat` | Periodic background task scheduler | default |
| `vfstr_frontend` | Next.js `16.5.3` web server (`ARG BACKEND_INTERNAL_URL` build-time) | default |
| `vfstr_nginx` | Reverse proxy and WebSocket gateway | default |
| `vfstr_laya_cpu` | Laya CPU inference service (**protected**) | `laya` |
| `vfstr_whatsapp_gateway` | WAHA WhatsApp gateway | `whatsapp` |

Additional profile-gated Compose tasks run under `profiles: ["migration"]` and `profiles: ["dispatch-reconciler"]`. Never rebuild, stop, or recreate `vfstr_laya_gpu` or `vfstr_laya_cpu` without explicit authorization.

### CI/CD & Security Scanners (`.github/workflows/`)

Six tracked workflows automate quality, security, builds, and documentation (actions pinned by commit SHA or immutable digest):

- **`ci.yml`** — `actionlint`, `zizmor --offline`, `hadolint`, `gitleaks`, lockfile audits, `ruff==0.6.9`, `mypy==1.11.0`, `bandit==1.9.4`, sharded offline `pytest`, PG/Redis crash-recovery tests.
- **`codeql.yml`** — `CodeQL Advanced` static security analysis (`actions`, `javascript-typescript`, `python`).
- **`security-scan.yml`** — `trufflehog:3.99.8`, `bandit==1.9.4`, `pip-audit==2.10.1` (blocking on `backend/requirements.txt` with documented `CVE-2026-137940` exception and on `docker/laya/requirements-laya-patched.txt`).
- **`architecture-docs.yml`** — Runs `verify_docs.py` (first, before extraction), `test_verify_docs.py`, `validate_diagrams.py`, `test_architecture_validation.py`, Zensical build, `markdownlint-cli2`, `cspell`, and pinned Structurizr `validate`/`inspect`.
- **`docker-build-and-publish.yml`** — Builds, scans, and publishes container images with SBOM/attestations.
- **`ghcr-cleanup.yml`** — Cleans up old GHCR image tags.

### Health & Observability Endpoints

- `GET /health` & `GET /api/v1/health` — Process liveness
- `GET /ready` — PostgreSQL, Redis, and startup schema-parity readiness
- `GET /ready/jobs` — Background worker/job readiness
- `/telemetry` — Frontend telemetry view

---

## Verified Benchmarks & Evidence

### Solver Benchmark Matrix (`docs/review1_evidence/BASELINE_COMPARISON.csv`)

| Method | Dataset | Coverage | Status | Elapsed | Hard Violations | Soft Penalty | Notes |
| --- | --- | ---: | --- | ---: | ---: | ---: | --- |
| Manual V7 Workbook | 44 sec (1,620 exp.) | 100.0% | `MANUAL_HISTORICAL` | N/A | `24*` (`20` room, `4` lab) | N/A | Historical Excel baseline |
| Flat CP-SAT (60s) | 44 sec (1,620 exp.) | 0.0% | `UNKNOWN` | `67.384s` | `1,620` | `0` | Timeout without incumbent |
| Hierarchical CP-SAT (90s) | 44 sec (1,620 exp.) | **91.73%** | `PARTIAL` | `88.243s` | `134` unassigned (`0` clashes) | `16,565` | `77.8%` morning lectures |
| Flat CP-SAT (45s) | II-AIML (12 sec, 492) | 100.0% | `FEASIBLE` | `53.002s` | `0` | `8,640` | `65.3%` morning lectures |
| **Hierarchical CP-SAT (45s)** | **II-AIML (12 sec, 492)** | **100.0%** | **`FEASIBLE`** | **`29.483s`** | **`0`** | **`2,460`** | **44.4% faster, 71.5% lower penalty, `99.1%` morning** |
| Naive Global Re-Solve (30s) | MON LAB 2 Outage (12 sec) | 0.0% | `UNKNOWN` | `37.648s` | `492` | `0` | Failed to recover within cap |
| **Localized LNS Repair (15s)** | **MON LAB 2 Outage (12 sec)** | **100.0%** | **`OPTIMAL`** | **`0.0095s`** | **`0`** | **`2,145`** | **`0.48%` disruption, `0.0%` optimality gap** |

### Latest Executed Verification Summary (`c0a63915`, 2026-12-30)

| Suite | Result | Notes |
| --- | --- | --- |
| Backend focused `pytest` (`test_devsecops_upload_and_redaction.py`, `test_phase0_security.py`, `test_phase3_dynamic_timegrid_and_hierarchy.py`) | **67 / 67 PASSED** | Offline `--local-only --basetemp` |
| Frontend `tsc --noEmit` & `eslint --quiet src/lib/api.ts` | **PASS (`EXIT=0`)** | After canonical shift-route update |
| Frontend full `vitest run` | **88 / 88 files, 466 / 466 tests PASSED** | `56.75s` |
| Isolated PG16 bootstrap & RLS proof | **PASS** | `80` tables, `78` forced RLS, `82` policies, cross-tenant `INSERT` rejected |
| OpenAPI Redocly `2.99.0` / Spectral `6.17.1` | **`0` err (`8` warn) / `0` err (`1` warn)** | Down from `27` err / `79` warn & `2` err / `869` warn |
| OpenAPI compatibility (`--runtime-routes`) | **`compatible: true`** | `0` breaking removals; `4` retained live aliases |
| HTTP `TestClient` legacy route checks | **8 / 8 PASS** | `200` health; `401` fail-closed (never `404`) |
| `scripts/verify_docs.py` & `test_verify_docs.py` | **PASS / 9 of 9 PASS** | Counts, links, versions, parity, secret & local-path scans |
| `scripts/validate_diagrams.py` & `test_architecture_validation.py` | **PASS / 7 of 7 PASS** | All 6 diagram engines verified |
| Zensical / `markdownlint-cli2` / `cspell` / `lychee` | **PASS (`0` issues / `0` errors)** | `15` HTML pages (`0.54s`), `124` links (`97 OK`) |

---

## Application Screenshots

Captured from the running stack on `2026-12-27` (`1440×900`, `page_errors: []`, `http_4xx_5xx: []` per `docs/review1_evidence/screenshots/_capture_manifest.json`).

| Dashboard Overview | Weekly Section Timetable |
| :---: | :---: |
| ![Dashboard Overview](docs/review1_evidence/screenshots/01_dashboard_overview.png) | ![Weekly Section Timetable](docs/review1_evidence/screenshots/02_section_weekly_timetable.png) |
| **Constraints & Validation Summary** | **Analytics Observatory** |
| ![Constraints Validation](docs/review1_evidence/screenshots/06_constraints_validation.png) | ![Analytics Observatory](docs/review1_evidence/screenshots/08_analytics_observatory.png) |

---

## Quick Start

### Prerequisites

- **Recommended (Docker):** Docker Engine `>= 24.0`, Docker Compose `>= 2.20`
- **Local host tooling (optional):** Python `3.11+` (Conda `heart` env on Windows), Node.js `22+` / npm `10+`, `uv` (for isolated docs env)
- **Optional Laya weights:** Run `python scripts/download_laya_model.py` to populate `models/laya-typed-decisions/` (~842 MB)

### 1. Run with Docker Compose (Recommended)

```bash
cp .env.example .env
# Populate required secrets in .env (never commit .env or use fallback literals)

docker compose up -d
curl -sf http://localhost/health
```

Key URLs (via `vfstr_nginx`):

- Web UI: `http://localhost`
- OpenAPI Swagger UI: `http://localhost/docs`
- OpenAPI ReDoc: `http://localhost/redoc`

### 2. Initialize an Empty PostgreSQL Database

Raw `alembic upgrade head` fails on a completely empty database because early migrations precede the frozen baseline. Use `scripts/bootstrap_fresh_db.py` (refuses non-empty databases and requires a `>= 32`-char ASCII alphanumeric `TIMETABLE_APP_PASSWORD`):

```bash
DATABASE_URL="postgresql+asyncpg://<admin_url>" \
TIMETABLE_APP_PASSWORD="<32+_char_random_alphanumeric>" \
python scripts/bootstrap_fresh_db.py
```

### 3. Run Targeted Tests & Quality Checks

```powershell
# Backend (focused offline tests — activate your Python 3.11+ environment first)
pytest backend/tests/test_phase0_security.py --local-only -q --tb=short

# Frontend (type-check, lint, unit tests)
cd frontend && npx tsc --noEmit && npm run lint && npx vitest run

# Repository quality runner profiles (backend|frontend|security|tests|build|advanced-static|hardcoding|all|fix)
python scripts/quality.py backend
```

### 4. Build & Verify Documentation (Clean Checkout)

```bash
# Isolated Python docs env (Python 3.12 + uv)
uv venv --python 3.12 .doc-tools/py-docs/.venv
uv pip install --python .doc-tools/py-docs/.venv/Scripts/python.exe -r config/docs/requirements-docs.lock.txt  # Linux/macOS: .venv/bin/python
npm ci --prefix config/docs --no-audit --no-fund

python scripts/verify_docs.py
python scripts/tests/test_verify_docs.py
.doc-tools/py-docs/.venv/Scripts/zensical.exe build --clean -f docs/zensical.toml  # Linux/macOS: .venv/bin/zensical
config/docs/node_modules/.bin/markdownlint-cli2 --config config/docs/.markdownlint-cli2.jsonc "docs/site/docs/*.md" README.md
config/docs/node_modules/.bin/cspell --no-progress --config config/docs/cspell.json "docs/site/docs/*.md" README.md
```

---

## Repository Structure

```text
Time_Table/
├── backend/
│   ├── alembic/versions/        # 66 migrations (head: 20261229_solver_execution)
│   ├── app/
│   │   ├── api/v1/              # 29 mounted route modules + router.py
│   │   ├── core/                # Auth, RBAC, RLS context, workbook_security, mitigations
│   │   ├── models/              # 44 SQLAlchemy ORM modules (78 PG tenant tables)
│   │   ├── schemas/             # Pydantic v2 request/response schemas
│   │   └── services/            # 124 business-logic, policy, agent, and Laya services
│   ├── parser/                  # 6 Excel import/export modules
│   ├── solver/                  # 51 CP-SAT, LNS, GA, conflict, and validation modules
│   ├── tasks/                   # 8 Celery worker and beat modules
│   └── tests/                   # 436 pytest modules across offline & isolated lanes
├── frontend/src/
│   ├── app/                     # 17 Next.js 16.5.3 App Router pages
│   ├── components/              # Shared UI components
│   └── lib/                     # 29 typed API/state/helper modules (0 cycles)
├── config/docs/                 # Tracked doc linters, dictionaries, and lockfiles
├── docs/
│   ├── zensical.toml            # Diátaxis + arc42 + C4 documentation site config
│   ├── site/docs/               # 14 source-grounded engineering docs + assets/
│   ├── architecture/            # Structurizr DSL, Draw.io, Mermaid, D2, PlantUML, DOT, ERD
│   └── review1_evidence/        # Benchmarks, screenshots, and audit evidence
├── scripts/                     # Bootstrap, architecture, OpenAPI, drift, quality scripts
├── .github/workflows/           # 5 SHA-pinned CI/CD, security, and docs workflows
├── docker-compose.yml           # Local/self-hosted multi-service topology
├── docker-compose.prod.yml      # Production Compose manifest (explicit secrets required)
└── RELEASE_CHECKLIST.md         # Pre-freeze, SBOM/Trivy, clone, and sign-off gates
```

---

## Documentation Map

| Guide | Audience | Link |
| --- | --- | --- |
| **Engineering Docs Portal (Diátaxis + arc42 + C4)** | All contributors | [`docs/site/docs/index.md`](docs/site/docs/index.md) |
| **Architecture-as-Code & C4 Models** | Architects & reviewers | [`docs/architecture/README.md`](docs/architecture/README.md) |
| **Testing Environments & Lanes** | Developers & QA | [`docs/testing_environments.md`](docs/testing_environments.md) |
| **Database Migration Runbook** | SRE / DBAs | [`docs/FINAL_DATABASE_MIGRATION_RUNBOOK.md`](docs/FINAL_DATABASE_MIGRATION_RUNBOOK.md) |
| **Production Configuration Contract** | Operators & DevSecOps | [`docs/PRODUCTION_CONFIGURATION_CONTRACT.md`](docs/PRODUCTION_CONFIGURATION_CONTRACT.md) |
| **Release Checklist** | Release managers | [`RELEASE_CHECKLIST.md`](RELEASE_CHECKLIST.md) |
| **Product Scope & Principles** *(local/untracked)* | Product & stakeholders | `PRODUCT.md` |
| **Code Quality Reports** *(local/untracked)* | Maintainers | `docs/CODE_QUALITY_IMPLEMENTATION_PLAN.md` · `docs/CODE_QUALITY_PROGRESS.md` · `docs/CODE_QUALITY_AUDIT_REPORT.md` |

---

## Known Limitations & Release Gates

- **Full-scale 44-section candidate:** The 90-second Hierarchical CP-SAT snapshot benchmark returned `PARTIAL` (`1,486/1,620` periods, `91.73%`). Full approved-input scheduling and independent hard-rule certification remain release gates.
- **Live least-privilege DB cutover:** Production credentials must not use `SUPERUSER`/`BYPASSRLS`; migration to `timetable_app` and removal of any Compose fallback literals are tracked in `RELEASE_CHECKLIST.md`.
- **Laya probability calibration:** Local temperature calibration on institution-labeled examples is required before relying on `noul` probability thresholds in production.
- **No repository `LICENSE` file:** Licensing terms are not declared in this repository (Redocly `info-license` warning intentionally remains open).
- **Upstream dev-only advisories:** `config/docs/` carries 4 low transitive math-rendering advisories via `markdownlint-cli2@0.25.0` (latest upstream); zero high/moderate/critical findings and zero runtime exposure.
- **OpenAPI metadata exceptions:** `info-contact` (no published email) and `no-ambiguous-paths` (`/solve/{run_id}/status` vs `/solve/jobs/{job_id}`, valid static-before-param FastAPI route order).

---

## Contributing & Governance

- Keep pull requests narrowly scoped and follow Conventional Commits when committing.
- Never hardcode institution-specific rules, codes, timezones, or policies in production code.
- Never weaken `ConflictChecker`, RBAC, forced RLS, session revocation, or upload security guards.
- Before submitting documentation or API changes, run `python scripts/verify_docs.py`, `python scripts/tests/test_verify_docs.py`, and `python scripts/check_openapi_compat.py` as applicable.

## Academic & Standards References

- **Google OR-Tools CP-SAT:** Perron, L. & Furnon, V. — *OR-Tools*, Google AI (`ortools==9.15.6755`).
- **Laya Typed-Decisions:** Convai Innovations — [`convaiinnovations/laya-typed-decisions`](https://huggingface.co/convaiinnovations/laya-typed-decisions) (ModernBERT-large, 421M).
- **Documentation & Architecture Standards:** [Diátaxis](https://diataxis.fr), [arc42](https://arc42.org), [C4 Model](https://c4model.com), [Standard Readme](https://github.com/RichardLitt/standard-readme), and [RFC 9457 / 7807 Problem Details](https://www.rfc-editor.org/rfc/rfc9457).
