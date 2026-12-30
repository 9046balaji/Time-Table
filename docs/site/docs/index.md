# Time_Table Engineering Documentation

**Verified Revision:** `c0a63915` (`main`) · **Date:** 2026-12-30 · **Structure:** Diátaxis + arc42 + C4

Configurable, multi-institution SaaS timetable platform built with **FastAPI `0.136.0`**, **Next.js `16.5.3` / React `19.3.1`**, **PostgreSQL 16 (forced RLS)**, **Redis 7**, **Celery `5.5.3`**, and **Google OR-Tools `9.15.6755`**.

> **Status truthfulness:** File or class presence does not establish institutional acceptance or production readiness. Keep hard-constraint correctness, tenant isolation, and release-gate evidence separate from historical descriptions.

## Choose Your Path (Diátaxis)

| Audience / Goal | Documentation Section | Purpose |
| --- | --- | --- |
| **New engineer onboarding** | [Developer Quickstart](developer-guide.md) | Set up local toolchains, run focused tests, and verify docs. |
| **Academic coordinator / admin** | [User & Coordinator Workflows](user-guide.md) | Navigate onboarding, master data, imports, scheduling, and exports. |
| **Platform / SRE operator** | [Deployment Guide](deployment.md) · [Operational Runbooks](runbooks.md) | Container topology, protected services, probes, and safe diagnostics. |
| **API & schema integrator** | [APIs & OpenAPI](apis.md) · [Database & RLS Schema](database.md) | Contracts, auth scheme, migrations, and tenant isolation catalog. |
| **Architect / reviewer** | [Architecture Diagrams (C4)](architecture-diagrams.md) · [DevSecOps & CI/CD](devsecops.md) | Verified diagrams, SHA-pinned workflows, and quality gates. |
| **Deep-dive contributor (arc42)** | [Backend](backend.md) · [Frontend](frontend.md) · [Scheduling Engine](scheduling-engine.md) · [AI/ML](ai-ml.md) · [Security](security.md) | Component invariants, failure boundaries, and governance. |

## Verified Repository Snapshot (2026-12-30)

| Component | Verified Count | Source / Evidence |
| --- | ---: | --- |
| Frontend App Router pages | 17 | `frontend/src/app/**/page.tsx` |
| Frontend `src/lib` TS modules | 29 (20 edges, 0 cycles) | `docs/architecture/evidence/frontend_lib_dependencies.json` |
| Backend API v1 router modules | 29 | `backend/app/api/v1/` (excl. `__init__.py` & `router.py`) |
| Backend core / service / model modules | 24 / 124 / 44 | `backend/app/{core,services,models}/` |
| Solver / task / parser modules | 51 / 8 / 6 | `backend/{solver,tasks,parser}/` |
| Database tables (PG16 isolated catalog) | 80 total (78 forced RLS, 82 policies, 226 PG FKs) | `scripts/bootstrap_fresh_db.py` → `20261229_solver_execution` |
| Alembic migration files | 66 | Single head: `20261229_solver_execution` |
| OpenAPI 3.1.0 paths / ops / tags | 413 / 552 / 33 | Offline export (`Redocly` & `Spectral`: `0` errors) |
| GitHub Actions workflows | 5 | `.github/workflows/*.yml` |
| Backend test files | 436 | `backend/tests/**/test_*.py` |

- **Tracked site config:** `docs/zensical.toml` (`docs/site/docs/` → gitignored `docs/site_build/`)
- **Tracked tooling configs & lockfiles:** `config/docs/` (`requirements-docs.lock.txt`, `package.json`, `package-lock.json`, `cspell.json`, `.markdownlint-cli2.jsonc`, `.vale.ini`, `spectral.yaml`)
- **Automated drift gate:** `python scripts/verify_docs.py` (negative-tested via `scripts/tests/test_verify_docs.py`, `9/9` passing)
