# Time_Table

Intelligent multi-institution academic scheduling powered by Google OR-Tools CP-SAT, tenant-enforced PostgreSQL storage, and independent hard-constraint validation.

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-Frontend-000000?style=flat-square&logo=nextdotjs&logoColor=white)](https://nextjs.org)
[![OR-Tools](https://img.shields.io/badge/OR--Tools-CP--SAT-4285F4?style=flat-square&logo=google&logoColor=white)](https://developers.google.com/optimization)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org)
[![CI](https://github.com/9046balaji/Time-Table/actions/workflows/ci.yml/badge.svg)](https://github.com/9046balaji/Time-Table/actions/workflows/ci.yml)
[![Security](https://github.com/9046balaji/Time-Table/actions/workflows/security-scan.yml/badge.svg)](https://github.com/9046balaji/Time-Table/actions/workflows/security-scan.yml)

[Quick Start](#quick-start) · [Capabilities](#capabilities-and-maturity) · [Architecture](#system-architecture) · [Benchmarks](#scheduling-benchmarks) · [Documentation](#documentation) · [Status](#security-and-release-status)

> **Repository status (`main` @ `e1eb258d`, CI green on `Timetable CI`, `CodeQL Advanced`, `Timetable Security`):** Active engineering platform with isolated acceptance evidence across two distinct synthetic institutions. **Live production rollout and full 44-section timetable certification remain release-gated.**

![Multi-institution onboarding showing two distinct synthetic calendars (6x8x50m and 5x6x60m)](docs/site/docs/generated/roles/role-super-admin.png)

| 12-Section Coverage | Elapsed Time Reduction | Soft-Penalty Reduction |
| :---: | :---: | :---: |
| **100%** (492 / 492 periods, 0 clashes) | **44.4%** (29.48s vs 53.00s, 1.80× speedup) | **71.5%** (2,460 vs 8,640, same objective) |

*Historical 12-section standalone benchmark ([sanitized evidence](docs/architecture/evidence/solver_benchmarks_sanitized.json)). The 44-section snapshot run remains `PARTIAL` (91.73%) and is shown in full below.*

## Why Time_Table

University timetabling coordinates cohorts, instructors, rooms, consecutive laboratories, and institutional rules across shared resources. Time_Table replaces fragile manual spreadsheets with an auditable, multi-institution scheduling workflow:

1. **Configure** working days, shifts, period durations, departments, rooms, and academic policies per tenant.
2. **Import & lock** source `.xlsx` workbooks safely and confirm faculty/room availability before solving.
3. **Generate** schedules asynchronously with Google OR-Tools CP-SAT and durable job tracking.
4. **Validate & publish** independently against overlapping clock intervals, source revisions, and coverage checks.
5. **Repair** disruptions with localized large neighborhood search (LNS) while preserving unaffected classes.

## Product Showcase

| Rules & Constraints Engine | Academic Policy Approvals (Maker-Checker) |
| :---: | :---: |
| ![Rules and Constraints Engine showing HC-01 through HC-05](docs/review1_evidence/screenshots/06_constraints_validation.png) | ![Academic Policy Approvals 13-topic matrix](docs/site/docs/generated/roles/role-institution-admin.png) |
| **Faculty Self-Service Availability Grid** | **Tenant-Isolated Second Institution (5d × 6p × 60m)** |
| ![Faculty Self-Service weekly availability grid](docs/site/docs/generated/roles/role-faculty.png) | ![Second synthetic institution isolated onboarding view](docs/site/docs/generated/roles/institution-b-onboarding.png) |

## Capabilities and Maturity

Classifications: **Implemented** (code present), **Integrated** (wired into runtime), **Verified (isolated)** (tested on disposable synthetic infrastructure), **Experimental** (disabled or non-production), **Release-gated** (formal acceptance pending).

| Engineering Pillar | Capabilities | Maturity | Notes |
| --- | --- | --- | --- |
| **Operations Research** | Hierarchical CP-SAT, conflict validator, durable solve jobs | **Release-gated** | 12-sec `FEASIBLE` (`100%`); 44-sec `PARTIAL` (`91.73%`) |
| **Localized Repair** | Bounded LNS-style CP-SAT disruption repair | **Verified (isolated)** | `0.0095s` local solve, `2/419` sessions moved (`0.48%`) |
| **Adaptive Bandit LNS** | Online multi-armed bandit operator selection (5 destroy, 2 repair) | **Implemented** | Active deterministic-gated adaptation; neural policy not loaded |
| **Neural Warm Start** | Experimental PyTorch GNN warm-start hint generator | **Experimental** | Disabled by default; hardcoded to 48 slots (`MON`–`SAT` × `1`–`8`) |
| **AI Decision Support** | Optional Laya ModernBERT classifier (`intent`, `risk`, `substitute`) | **Integrated** | Profile-gated (`laya`); deterministic rule fallback; calibration pending |
| **Multi-Agent Review** | 7 domain agents + arbiter with unanimous/fail-closed gate | **Implemented** | Cannot bypass deterministic validation |
| **Multi-Tenant Database** | PostgreSQL 16 forced RLS (`78/80` tables, `82` policies), 8 restricted roles | **Verified (isolated)** | `10` `SECURITY DEFINER` audits + CRUD RLS passed; live cutover release-gated |
| **Auth, RBAC & Safety** | JWT, 8 roles, Redis revocation (`503` fail-closed), guarded `.xlsx` uploads | **Verified (isolated)** | Logout revocation & cross-tenant `403` verified; full matrix in [Security](docs/site/docs/security.md) |
| **Master Data & Policies** | Rooms, faculty, subjects, sections, shifts, policy approval UI | **Integrated** | Legacy room types safely readable (`unspecified`); full UI E2E pending |
| **Web Workspace** | Role-aware Next.js interface (desktop/mobile) | **Verified (isolated)** | `9/9` rebuilt-image role smoke sessions (`0` console/5xx/403 errors) |
| **Exports & Messaging** | Excel, PDF, iCalendar (`.ics`), signed feeds, WAHA gateway | **Implemented** | WAHA disabled by default (`whatsapp`); export E2E pending |
| **DevSecOps & Docs** | CodeQL, `pip-audit`, SBOM/Trivy, Zensical, OpenAPI, drift tests | **Integrated** | `verify_docs.py`, `16/16` drift tests, `7/7` architecture tests |

> **Configuration independence:** All supported scheduling, API, and UI paths parameterize working days, shifts, period counts, durations, and policies per institution. The sole fixed-grid exception is the disabled experimental neural warm-start model (48 slots).

## System Architecture

![High-level four-tier system architecture](docs/architecture/generated/png/system_architecture.png)

*Note: Diagram export predates commit `e103cc4d` (default Laya service is now CPU, 17 App Router pages, Axios + Zustand client state). Updated C4, solver, security, AI, and ERD views live in [System Views](docs/site/docs/architecture-diagrams.md).*

| Layer | Core Stack | Reference |
| --- | --- | --- |
| Backend & API | Python 3.11+, FastAPI `0.136.0`, Pydantic | [Backend](docs/site/docs/backend.md) · [API Guide](docs/site/docs/apis.md) |
| Persistence | PostgreSQL 16 (forced RLS), PgBouncer, SQLAlchemy, Alembic | [Database](docs/site/docs/database.md) · [Data Dictionary](docs/site/docs/dictionary.md) |
| Async & Cache | Redis 7, Celery `5.5.3` | [System Views](docs/site/docs/architecture-diagrams.md) |
| Optimization & AI | Google OR-Tools CP-SAT, LNS, optional Laya service | [Scheduling Engine](docs/site/docs/scheduling-engine.md) · [AI & ML](docs/site/docs/ai-ml.md) |
| Frontend | Next.js `16.5.3`, React, TypeScript, Tailwind CSS | [Frontend](docs/site/docs/frontend.md) |
| DevOps & Docs | Docker Compose, Nginx, GitHub Actions, Zensical, Structurizr | [Deployment](docs/site/docs/deployment.md) · [CI Workflows](docs/site/docs/workflows.md) |

## Scheduling Benchmarks

Sanitized aggregate results from [`docs/architecture/evidence/solver_benchmarks_sanitized.json`](docs/architecture/evidence/solver_benchmarks_sanitized.json) (`ortools 9.15.6755`, `workers=4`, `seed=42`, identical objective weights on the 12-section pair). Runs with no incumbent report violations and soft penalty as `N/A`.

| Method | Dataset | Assigned / Expected | Missing | Clashes / Continuity | Soft Penalty | Elapsed | Status / Scope |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| Manual Excel V7 | 44-sec historical | 1,667\* / 1,620 | 0 | 20 room, 4 lab | N/A | N/A | `MANUAL_HISTORICAL` |
| Flat CP-SAT (60s) | 44-sec snapshot | 0 / 1,620 | 1,620 | N/A | N/A | `67.38s` | `UNKNOWN` (8-room/unit cap) |
| Hierarchical CP-SAT (90s) | 44-sec snapshot | 1,486 / 1,620 (`91.73%`) | 134 | 0 on assigned | `16,565` | `88.24s` | `PARTIAL` (release-gated) |
| Flat CP-SAT (45s) | 12-sec cohort | 492 / 492 (`100%`) | 0 | 0 | `8,640` | `53.00s` | `FEASIBLE` |
| **Hierarchical CP-SAT (45s)** | **12-sec cohort** | **492 / 492 (`100%`)** | **0** | **0** | **`2,460`** | **`29.48s`** | **`FEASIBLE`** (`44.4%` less time) |
| Naive Global Re-Solve (30s) | 12-sec lab outage | 0 / 492 | 492 | N/A | N/A | `37.65s` | `UNKNOWN` |
| **Localized LNS Repair (15s)** | **12-sec lab outage** | **492 / 492 (`100%`)** | **0** | **0** | **`2,145`** | **`0.0095s`** | **`OPTIMAL` (local neighborhood)**† |

*\*`1,667` counts occupied grid cells (`1,157` origin cells, including combined/shared slots and 9 lunch-column entries), so `+47` vs `1,620` reflects counting basis rather than verified extra demand. †Local optimality applies strictly to the bounded repair neighborhood (`417/419` sessions locked, `2/419 = 0.48%` moved; `0.0095s` is the CP-SAT repair solve). Repeatability requires fixed seed and single-worker mode.*

## Quick Start

**Prerequisites:** Git, Docker Engine with Compose v2, Python `3.11+` (for CLI helpers/docs), and Node.js `22+` (only for local frontend/docs tooling).

Choose the workflow matching your goal:

- **Isolated acceptance sandbox (empty DB):** use the guarded `scripts/p07_postgres_bootstrap.py --bootstrap` utility on a disposable `p07_fresh_<12 hex>` PostgreSQL 16 DB at `127.0.0.1:15433` — it automatically assigns `TIMETABLE_APP_PASSWORD` on fresh role creation, runs the frozen baseline + Alembic migrations to `head`, and verifies `timetable_app` login.
- **Reference Compose stack (`timetable_db`):** configure `.env`, initialize schema via the frozen baseline or `docker compose --profile migration run --rm --no-deps migrator`, start services, and verify `/health`, `/ready`, and `/ready/jobs`. *(Raw `alembic upgrade head` fails on an empty database because early migrations precede `20261111_tenant_fk_integrity`.)*
- **Production deployment:** follow the authorized DBA procedure in [Deployment & Monitoring](docs/site/docs/deployment.md) and [Production Configuration Contract](docs/PRODUCTION_CONFIGURATION_CONTRACT.md). Do not weaken P07 disposable-target guards.

### 1. Clone, Bootstrap Sandbox, and Provision Admin

Linux / macOS (Bash):

```bash
git clone https://github.com/9046balaji/Time-Table.git
cd Time-Table
cp .env.example .env
# Edit .env and set all required secrets (never commit .env).

# Disposable empty PostgreSQL 16 sandbox (on loopback port 15433)
docker run -d --name tt-sandbox-pg -p 127.0.0.1:15433:5432 \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD="<admin-pw>" \
  -e POSTGRES_DB=p07_fresh_a1b2c3d4e5f6 postgres:16-alpine

P07_BOOTSTRAP_DATABASE_URL="postgresql+asyncpg://postgres:<admin-pw>@127.0.0.1:15433/p07_fresh_a1b2c3d4e5f6" \
TIMETABLE_APP_PASSWORD="<32+-char-ascii-alphanumeric>" \
python3 scripts/p07_postgres_bootstrap.py --bootstrap

# Provision an initial SUPER_ADMIN once an active institution record exists
INITIAL_SUPER_ADMIN_PW="<strong-password>" \
python3 backend/scripts/provision_accounts.py super-admin \
  --institution-short-name "<INSTITUTION_CODE>" \
  --email "<admin@example.edu>" \
  --password-env INITIAL_SUPER_ADMIN_PW
```

Windows (PowerShell):

```powershell
git clone https://github.com/9046balaji/Time-Table.git
Set-Location Time-Table
Copy-Item .env.example .env
# Edit .env and set all required secrets (never commit .env).

# Disposable empty PostgreSQL 16 sandbox (on loopback port 15433)
docker run -d --name tt-sandbox-pg -p 127.0.0.1:15433:5432 `
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD="<admin-pw>" `
  -e POSTGRES_DB=p07_fresh_a1b2c3d4e5f6 postgres:16-alpine

$env:P07_BOOTSTRAP_DATABASE_URL = "postgresql+asyncpg://postgres:<admin-pw>@127.0.0.1:15433/p07_fresh_a1b2c3d4e5f6"
$env:TIMETABLE_APP_PASSWORD = "<32+-char-ascii-alphanumeric>"
python scripts\p07_postgres_bootstrap.py --bootstrap

# Provision an initial SUPER_ADMIN once an active institution record exists
$env:INITIAL_SUPER_ADMIN_PW = "<strong-password>"
python backend\scripts\provision_accounts.py super-admin `
  --institution-short-name "<INSTITUTION_CODE>" `
  --email "<admin@example.edu>" `
  --password-env INITIAL_SUPER_ADMIN_PW
```

### 2. Start the Reference Stack and Verify Readiness

```bash
docker compose up -d
curl -sf http://localhost/health
curl -sf http://localhost/ready
curl -sf http://localhost/ready/jobs
```

*(PowerShell: replace `curl -sf` with `Invoke-RestMethod`.)* Optional Compose profiles (`laya`, `whatsapp`, `docs`, `migration`, `dispatch-reconciler`) stay disabled unless explicitly enabled. Complete local testing and documentation build commands live in [Local Development](docs/site/docs/developer-guide.md).

## Security and Release Status

| Scope | Current Status |
| --- | --- |
| **Isolated PG16 acceptance** | Unattended bootstrap (`6.27s`, `app_role_login_verified: true`), `29/29` bootstrap tests, `10` `SECURITY DEFINER` audits, full RLS CRUD checks, `80/80` table backup/restore parity, Redis `503` fail-closed/recovery, and Celery worker restart `ping` drill passed |
| **Rebuilt container images** | `9/9` zero-error authenticated role smoke sessions (`0` console/5xx/403/overflow) |
| **Remote CI (`main` @ `e1eb258d`)** | `Timetable CI`, `CodeQL Advanced`, `Timetable Security`, and `Timetable GHCR Cleanup` passed |
| **Live production rollout** | **Release-gated** — least-privilege DB cutover, production SLOs/RPO/RTO, and deployment sign-off pending |

**Key remaining gates** (tracked in [Documentation Checklist](docs/documentation-checklist.md) and [Release Checklist](RELEASE_CHECKLIST.md)):

- Full 44-section timetable certification (`PARTIAL` `91.73%`) and continuous two-institution UI solve/publish/export walkthrough.
- Mid-solve interrupted-job recovery test (worker restart `ping` alone does not verify replay semantics).
- Tagged-release OpenAPI baseline, disposition of 3 gitignored workflow drafts, Laya calibration dataset, upstream Pillow advisory fix (`CVE-2026-137940`), and Zensical `0.1.8` `axe-core` defaults (`20` `color-contrast`, `48` `link-name`).

## Repository Layout

```text
Time_Table/
├── backend/          FastAPI API, services, ORM models, Celery tasks, solver & tests
├── frontend/         Next.js web application and Vitest suites
├── config/           Documentation and code-quality configs / lockfiles
├── docs/             Zensical engineering handbook, C4 models, diagrams & checklists
├── scripts/          Bootstrap, reference generation, drift checks & quality runner
├── .github/          Tracked CI/CD, CodeQL, security & documentation workflows
└── docker-compose*.yml
```

## Documentation

| Audience | Guides |
| --- | --- |
| **Start here** | [Engineering Handbook](docs/site/docs/index.md) · [Institution Setup](docs/site/docs/user-guide.md) · [Preparing a Schedule](docs/site/docs/scheduling.md) · [Faculty, Rooms & Students](docs/site/docs/self-service.md) |
| **Architecture & AI** | [System Views](docs/site/docs/architecture-diagrams.md) · [Backend](docs/site/docs/backend.md) · [Frontend](docs/site/docs/frontend.md) · [Data Model](docs/site/docs/database.md) · [Scheduling Engine](docs/site/docs/scheduling-engine.md) · [AI & ML](docs/site/docs/ai-ml.md) · [Security](docs/site/docs/security.md) |
| **Developers & APIs** | [Local Development](docs/site/docs/developer-guide.md) · [API Integration](docs/site/docs/apis.md) · [Configuration Keys](docs/site/docs/configuration.md) · [Data Dictionary](docs/site/docs/dictionary.md) · [Release Review](docs/site/docs/devsecops.md) |
| **Operations** | [Deployment & Monitoring](docs/site/docs/deployment.md) · [Incident Runbooks](docs/site/docs/runbooks.md) · [Backup & Recovery](docs/site/docs/recovery.md) · [Workflow Reference](docs/site/docs/workflows.md) |
| **Checklists & Contracts** | [Acceptance Checklist](docs/documentation-checklist.md) · [Release Checklist](RELEASE_CHECKLIST.md) · [Testing Environments](docs/testing_environments.md) · [DB Migration Runbook](docs/FINAL_DATABASE_MIGRATION_RUNBOOK.md) · [Production Config Contract](docs/PRODUCTION_CONFIGURATION_CONTRACT.md) |

## Contributing and Licensing

- Keep PRs focused, parameterize institutional settings, and never weaken `ConflictChecker`, RBAC, forced RLS, session revocation, or upload security guards.
- Before submitting changes, run `scripts/verify_docs.py`, `scripts/tests/test_verify_docs.py`, and the relevant backend/frontend tests.
- **License:** No repository `LICENSE` file is present yet; licensing and distribution terms require an explicit owner decision.

---

*Built on [Google OR-Tools CP-SAT](https://developers.google.com/optimization), [Laya typed-decisions](https://huggingface.co/convaiinnovations/laya-typed-decisions), [Diátaxis](https://diataxis.fr), [arc42](https://arc42.org), [C4 Model](https://c4model.com), and [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457).*
