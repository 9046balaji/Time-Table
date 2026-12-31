# Time_Table

**Configurable, multi-institution academic timetabling with Google OR-Tools CP-SAT, tenant-scoped PostgreSQL storage, and independent hard-constraint validation.**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-Frontend-000000?style=flat-square&logo=nextdotjs&logoColor=white)](https://nextjs.org)
[![OR-Tools](https://img.shields.io/badge/OR--Tools-CP--SAT-4285F4?style=flat-square&logo=google&logoColor=white)](https://developers.google.com/optimization)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org)
[![CI](https://github.com/9046balaji/Time-Table/actions/workflows/ci.yml/badge.svg)](https://github.com/9046balaji/Time-Table/actions/workflows/ci.yml)
[![Security](https://github.com/9046balaji/Time-Table/actions/workflows/security-scan.yml/badge.svg)](https://github.com/9046balaji/Time-Table/actions/workflows/security-scan.yml)

[Overview](#overview) · [Capabilities](#capabilities-and-maturity) · [Architecture](#system-architecture) · [Benchmarks](#scheduling-benchmarks) · [Quick Start](#quick-start) · [Security](#security-and-release-status) · [Documentation](#documentation)

> **Status snapshot (`main` @ `07f39973`, 2026-12-31):** Active engineering build with isolated acceptance evidence across two synthetic institutions (`SYNTH_A`, `SYNTH_B`). **Live production rollout and full institutional certification remain release-gated.**

![Multi-institution onboarding view showing two distinct synthetic calendars](docs/site/docs/generated/roles/role-super-admin.png)

## Overview

Higher-education timetabling must coordinate cohorts, instructors, rooms, multi-period labs, and academic policies simultaneously. Spreadsheet-based edits introduce risk of hidden collisions, broken continuity, and un-auditable overrides.

Time_Table models academic scheduling as a configuration-driven, multi-institution web platform:

1. **Configure institution** — define working days, shifts, period durations, departments, rooms, and policies.
2. **Import and approve data** — validate `.xlsx` source evidence and lock confirmed faculty/room availability.
3. **Generate timetable** — run deterministic CP-SAT scheduling asynchronously via durable jobs.
4. **Validate and review** — audit clashes independently against overlapping clock intervals and resource identities.
5. **Publish** — enforce source-revision, snapshot, and coverage checks before activating a version.
6. **Repair disruptions** — apply localized large neighborhood search (LNS) repair while preserving unaffected classes.

### Core Principles

- **Data safety and hard-constraint correctness first** — never traded for speed, heuristic score, or AI suggestions.
- **Database as authoritative state** — imported workbooks serve as source evidence; approved policies govern scheduling.
- **Configuration-driven supported paths** — working days, periods, shifts, durations, and policies are parameterized per tenant. *(Exception: the disabled experimental neural warm-start model currently assumes a fixed 48-slot grid; see [AI and ML](docs/site/docs/ai-ml.md).)*
- **Deterministic authority** — constraints, locks, and independent validation override heuristics, classifiers, or agent votes.

---

## Capabilities and Maturity

Maturity terms are used consistently: **Implemented** (code exists), **Integrated** (wired into runtime execution), **Verified (isolated)** (tested on disposable synthetic infrastructure), **Experimental** (disabled or non-production), and **Release-gated** (formal acceptance pending).

| Area | Capability | Maturity | Details |
| --- | --- | --- | --- |
| Multi-tenancy | Institution onboarding, scoped CRUD, PostgreSQL forced RLS | **Verified (isolated)** | Two synthetic institutions (`6×8×50m`, `5×6×60m`); live least-privilege cutover release-gated |
| Auth & RBAC | JWT login, 8 roles, Redis revocation, department scoping | **Verified (isolated)** | Logout revocation and `503` fail-closed outage tested; full matrix in [Security](docs/site/docs/security.md) |
| Master data & policies | Rooms, faculty, subjects, sections, shifts, policy approval | **Integrated** | Legacy non-canonical room types readable safely (`unspecified`); full UI policy approval flow pending |
| Imports & self-service | Guarded `.xlsx` ingestion and row-locked submission workflow | **Implemented** | OOXML/ZIP-bomb checks and `FOR UPDATE` locks; full UI lock/unlock E2E pending |
| Scheduling & repair | Hierarchical CP-SAT, conflict validator, localized LNS, durable jobs | **Verified (partial)** | 12-section cohort `FEASIBLE` (100%); 44-section benchmark `PARTIAL` (`91.73%`) |
| Exports & feeds | Excel, PDF, iCalendar (`.ics`), signed feeds | **Implemented** | Published export E2E acceptance pending |
| Web workspace | Role-aware Next.js interface with empty/error state handling | **Verified (smoke)** | `9/9` rebuilt-image role sessions (`0` console/5xx/403 errors); full scheduling E2E pending |
| Laya decision support | Intent, repair-risk, and substitute triage with rule fallback | **Integrated (optional)** | Profile-gated (`laya`); probability calibration (`ECE`/`Brier`) required before gating decisions |
| Adaptive LNS & neural hints | Online bandit operator selection; GNN warm-start prototype | **Experimental** | Neural LNS policy not loaded; GNN warm start hardcoded to 48 slots and disabled by default |
| Multi-agent review | 7 domain agents + arbiter with unanimous/fail-closed gate | **Implemented** | Cannot bypass deterministic validation; recommendation effectiveness not benchmarked |
| WhatsApp gateway | WAHA webhook and substitute confirmation | **Implemented (profile-gated)** | Disabled by default (`whatsapp`); operational acceptance pending |

---

## System Architecture

Edge routing, stateless ASGI request handling, asynchronous worker execution, optional local AI inference, and tenant-enforced PostgreSQL persistence run as separate services.

![High-level system architecture](docs/architecture/generated/png/system_architecture.png)

| Layer | Technologies | Authoritative Reference |
| --- | --- | --- |
| Backend API | Python 3.11+, FastAPI `0.136.0`, Pydantic | [Backend](docs/site/docs/backend.md), `backend/requirements.txt` |
| Persistence | PostgreSQL 16, SQLAlchemy, Alembic, PgBouncer | [Database](docs/site/docs/database.md), [Data Dictionary](docs/site/docs/dictionary.md) |
| Async & Cache | Redis 7, Celery `5.5.3` | [System Views](docs/site/docs/architecture-diagrams.md) |
| Optimization | Google OR-Tools CP-SAT, localized LNS | [Scheduling Engine](docs/site/docs/scheduling-engine.md) |
| Frontend UI | Next.js `16.5.3`, React, TypeScript, Tailwind CSS | [Frontend](docs/site/docs/frontend.md), `frontend/package.json` |
| AI / ML | Local Laya ModernBERT classifier, bandit LNS, disabled GNN | [AI and ML](docs/site/docs/ai-ml.md) |
| Operations & CI | Docker Compose, Nginx, GitHub Actions | [Deployment](docs/site/docs/deployment.md), [Workflows](docs/site/docs/workflows.md) |
| Documentation | Zensical, OpenAPI / Redoc, Structurizr | [Handbook](docs/site/docs/index.md), [Architecture](docs/architecture/README.md) |

Detailed C4, solver, security, AI, and ERD diagrams live in the [engineering handbook](docs/site/docs/architecture-diagrams.md) and [architecture inventory](docs/architecture/README.md).

---

## Scheduling Benchmarks

Historical snapshot benchmarks from [`docs/review1_evidence/BASELINE_COMPARISON.csv`](docs/review1_evidence/BASELINE_COMPARISON.csv). Runs without a candidate report violations and soft penalty as `N/A` rather than `0`.

| Method | Dataset | Assigned / Expected | Missing | Violations | Soft Penalty | Elapsed | Status / Scope |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| Manual Excel V7 | 44 sec (historical) | 1,667 / 1,620 | 0 | 24\* | N/A | N/A | `MANUAL_HISTORICAL` |
| Flat CP-SAT (60s cap) | 44 sec snapshot | 0 / 1,620 | 1,620 | N/A | N/A | `67.38s` | `UNKNOWN` (no incumbent) |
| Hierarchical CP-SAT (90s cap) | 44 sec snapshot | 1,486 / 1,620 (`91.73%`) | 134 | 0 clashes | `16,565` | `88.24s` | `PARTIAL` (release-gated) |
| Flat CP-SAT (45s cap) | 12 sec cohort | 492 / 492 (`100%`) | 0 | 0 | `8,640` | `53.00s` | `FEASIBLE` |
| **Hierarchical CP-SAT (45s cap)** | **12 sec cohort** | **492 / 492 (`100%`)** | **0** | **0** | **`2,460`** | **`29.48s`** | **`FEASIBLE`** (`44.4%` less time / `1.80×`; `71.5%` lower penalty) |
| Naive Global Re-Solve (30s cap) | 12 sec room outage | 0 / 492 | 492 | N/A | N/A | `37.65s` | `UNKNOWN` (no incumbent) |
| **Localized LNS Repair (15s cap)** | **12 sec room outage** | **492 / 492 (`100%`)** | **0** | **0** | **`2,145`** | **`0.0095s`** | **`OPTIMAL` (local neighborhood)**, `0.48%` entries moved |

*\*Historical V7 counts 20 room collisions and 4 lab-continuity violations. Local repair optimality applies strictly to the bounded repair neighborhood, not the global problem. Full methodology, hardware notes, and solver classification live in [Scheduling Engine](docs/site/docs/scheduling-engine.md).*

---

## Quick Start

Choose the initialization procedure that matches your environment:

- **Disposable acceptance / testing database:** use the guarded `scripts/p07_postgres_bootstrap.py --bootstrap` helper (requires a `p07_fresh_<12 hex>` database on loopback port `15433`).
- **Existing local / developer stack:** configure `.env`, initialize schema via the frozen baseline or `docker compose --profile migration run --rm --no-deps migrator`, then start services.
- **Production deployment:** follow the authorized DBA procedure in [Deployment](docs/site/docs/deployment.md) and `docs/PRODUCTION_CONFIGURATION_CONTRACT.md` (do **not** weaken P07 guards for production).

### Run with Docker Compose (Local Reference Stack)

1. **Clone and configure secrets** (never commit `.env` or leave placeholder passwords):

   Linux / macOS (Bash):

   ```bash
   git clone https://github.com/9046balaji/Time-Table.git
   cd Time-Table
   cp .env.example .env
   ```

   Windows (PowerShell):

   ```powershell
   git clone https://github.com/9046balaji/Time-Table.git
   Set-Location Time-Table
   Copy-Item .env.example .env
   ```

2. **Bootstrap an empty disposable PostgreSQL 16 database** (assigns `TIMETABLE_APP_PASSWORD` on fresh role creation and verifies `timetable_app` login automatically):

   ```bash
   # Linux / macOS — with a disposable PostgreSQL 16 instance listening on 127.0.0.1:15433
   P07_BOOTSTRAP_DATABASE_URL="postgresql+asyncpg://postgres:<admin-pw>@127.0.0.1:15433/p07_fresh_a1b2c3d4e5f6" \
   TIMETABLE_APP_PASSWORD="<32+-char-ascii-alphanumeric>" \
   python3 scripts/p07_postgres_bootstrap.py --bootstrap
   ```

   *(Note: raw `alembic upgrade head` fails on a completely empty database because early migrations precede the frozen baseline `20261111_tenant_fk_integrity`.)*

3. **Provision the initial platform administrator** against an active institution record:

   ```bash
   INITIAL_SUPER_ADMIN_PW="<strong-password>" \
   python3 backend/scripts/provision_accounts.py super-admin \
     --institution-short-name "<INSTITUTION_CODE>" \
     --email "<admin@example.edu>" \
     --password-env INITIAL_SUPER_ADMIN_PW
   ```

4. **Start services and verify readiness** (not just liveness):

   ```bash
   docker compose up -d
   curl -sf http://localhost/health
   curl -sf http://localhost/ready
   curl -sf http://localhost/ready/jobs
   ```

   Optional Compose profiles (`laya`, `whatsapp`, `docs`, `migration`, `dispatch-reconciler`) stay disabled unless explicitly enabled. Reference container names use the `vfstr_*` prefix for the current deployment; the application itself has no dependency on that name.

### Build and Verify Documentation

Linux / macOS (Bash):

```bash
python3 -m venv .doc-tools/py-docs/.venv
.doc-tools/py-docs/.venv/bin/pip install -r config/docs/requirements-docs.lock.txt
npm ci --prefix config/docs --no-audit --no-fund
python3 scripts/verify_docs.py
python3 scripts/tests/test_verify_docs.py
.doc-tools/py-docs/.venv/bin/zensical build --clean -f docs/zensical.toml
```

Windows (PowerShell):

```powershell
python -m venv .doc-tools\py-docs\.venv
.doc-tools\py-docs\.venv\Scripts\pip install -r config\docs\requirements-docs.lock.txt
npm ci --prefix config\docs --no-audit --no-fund
python scripts\verify_docs.py
python scripts\tests\test_verify_docs.py
.doc-tools\py-docs\.venv\Scripts\zensical.exe build --clean -f docs\zensical.toml
```

See [Local Development](docs/site/docs/developer-guide.md) for backend `pytest` and frontend `vitest` / lint commands.

---

## Security and Release Status

Security controls are evaluated separately across isolated verification and live deployment:

| Environment | Status |
| --- | --- |
| Isolated PG16 acceptance environment | Restricted `timetable_app` RLS CRUD (`SELECT`/`INSERT`/`UPDATE`/`DELETE`), `10` `SECURITY DEFINER` audits (`search_path`, owners, ACLs), and Redis `503` fail-closed outage verified |
| Rebuilt `backend` / `frontend` images | Verified in isolated containers (`9/9` zero-error role smoke sessions, Celery worker restart ping drill) |
| Live deployment | **Release-gated** — least-privilege DB cutover and image rollout require explicit authorization |

### Open Release Gates

- **Full 44-section timetable acceptance:** Current snapshot benchmark is `PARTIAL` (`91.73%`); full approved-input certification pending.
- **End-to-end UI scheduling lifecycle:** Policy approval, self-service locking, generation, publication, student view, and PDF/XLSX export remain to be exercised as one continuous flow across two institutions.
- **Interrupted-job recovery:** Worker kill/restart `ping` is verified; mid-solve crash replay without duplication remains unverified.
- **Remote CI:** PR #18 merged with `18/20` green (docs, CodeQL, security, frontend, PG/Redis, builds); PR #19 fixed the `Shard 4/4` test-signature regression; one `Shard 2/4` genetic-algorithm test flake remains to be investigated.
- **API & docs items:** No Git-tagged release OpenAPI baseline yet; `no-ambiguous-paths` (`/solve/jobs/{job_id}`, `/solve/{run_id}/abort`, `/solve/{run_id}/status` — 2 segments after `/api/v1/solve`) retains runtime verification notes in [API Integration](docs/site/docs/apis.md); 3 gitignored local workflow drafts await disposition; Zensical `0.1.8` reports `20` `color-contrast` and `48` `link-name` `axe-core` nodes; documentation search UI interaction remains unverified in Playwright (`search.json` indexes `186` sections).
- **Laya calibration & Pillow mitigation:** Local calibration dataset/evaluation and upstream Pillow fix tracking are documented in [AI and ML](docs/site/docs/ai-ml.md) and [Security](docs/site/docs/security.md).
- **Operational objectives & licensing:** Production SLOs, RPO/RTO targets, on-call ownership, and repository `LICENSE` terms are pending owner decisions.

---

## Repository Structure

```text
Time_Table/
├── backend/          FastAPI API, domain services, ORM models, and Celery tasks
│   ├── alembic/      Database migrations and frozen bootstrap baseline
│   ├── solver/       CP-SAT, LNS repair, validation, and experimental solvers
│   └── tests/        Offline unit, security, and isolated acceptance suites
├── frontend/         Next.js web application and Vitest suites
├── config/           Documentation and quality tool configurations / lockfiles
├── docs/             Engineering handbook (Zensical), C4/diagram sources, and evidence
├── scripts/          Bootstrap, reference generation, drift, and quality scripts
├── .github/          Tracked CI/CD, CodeQL, security, and docs workflows
└── docker-compose*.yml
```

## Documentation

| Topic | Link |
| --- | --- |
| Engineering handbook (home) | [docs/site/docs/index.md](docs/site/docs/index.md) |
| Institution setup, scheduling & self-service guides | [user-guide.md](docs/site/docs/user-guide.md) · [scheduling.md](docs/site/docs/scheduling.md) · [self-service.md](docs/site/docs/self-service.md) |
| Backend, frontend, database & architecture views | [backend.md](docs/site/docs/backend.md) · [frontend.md](docs/site/docs/frontend.md) · [database.md](docs/site/docs/database.md) · [architecture-diagrams.md](docs/site/docs/architecture-diagrams.md) |
| Scheduling engine, AI/ML & security | [scheduling-engine.md](docs/site/docs/scheduling-engine.md) · [ai-ml.md](docs/site/docs/ai-ml.md) · [security.md](docs/site/docs/security.md) |
| API integration & generated references | [apis.md](docs/site/docs/apis.md) · [configuration.md](docs/site/docs/configuration.md) · [dictionary.md](docs/site/docs/dictionary.md) · [workflows.md](docs/site/docs/workflows.md) |
| Development, deployment, runbooks & recovery | [developer-guide.md](docs/site/docs/developer-guide.md) · [deployment.md](docs/site/docs/deployment.md) · [runbooks.md](docs/site/docs/runbooks.md) · [recovery.md](docs/site/docs/recovery.md) |
| Acceptance checklist & release gates | [docs/documentation-checklist.md](docs/documentation-checklist.md) · [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) |
| Testing environments & DB migration runbook | [docs/testing_environments.md](docs/testing_environments.md) · [docs/FINAL_DATABASE_MIGRATION_RUNBOOK.md](docs/FINAL_DATABASE_MIGRATION_RUNBOOK.md) · [docs/PRODUCTION_CONFIGURATION_CONTRACT.md](docs/PRODUCTION_CONFIGURATION_CONTRACT.md) |

## Contributing and Licensing

- Keep pull requests focused, avoid institution-specific hardcoding, and never weaken `ConflictChecker`, RBAC, forced RLS, session revocation, or upload guards.
- Before opening a PR touching code or docs, run `scripts/verify_docs.py` and `scripts/tests/test_verify_docs.py` along with the relevant backend/frontend tests.
- **License:** No repository `LICENSE` file is currently present; licensing and distribution terms require an explicit owner decision.

## References

- Google OR-Tools CP-SAT — [developers.google.com/optimization](https://developers.google.com/optimization)
- Laya typed-decisions model — [`convaiinnovations/laya-typed-decisions`](https://huggingface.co/convaiinnovations/laya-typed-decisions) (`noul` is Laya's typed binary-probability output primitive)
- Documentation & architecture standards — [Diátaxis](https://diataxis.fr), [arc42](https://arc42.org), [C4 Model](https://c4model.com), [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457)
