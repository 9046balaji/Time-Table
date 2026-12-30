# Independent Architecture-as-Code Audit Report

**Date:** 2026-12-26  
**Scope:** `docs/architecture/`, `scripts/extract_architecture.py`, `scripts/extract_frontend_deps.py`, `scripts/extract_db_erd.py`, `scripts/generate_diagrams.py`, `scripts/validate_diagrams.py`, `scripts/test_architecture_validation.py`, `.github/workflows/architecture-docs.yml`  
**Standards Applied (Guidance Only — No Formal Certification Claimed):** C4 Model review checklist, Structurizr `validate` + `inspect`, ISO/IEC/IEEE 42010 principles, OWASP trust-boundary modeling.

## 1. Defects Found & Remediated

| # | Severity | Finding (Before Audit) | Root Cause / Evidence | Remediation (After Audit) |
|---|---|---|---|---|
| 1 | **High** | `auth_rbac_sequence.puml` incorrectly showed `Auth -> PG : Check user.revoked_at` | `backend/app/core/auth.py` lines `81` and `421` read `user_revoked_at = await redis.get(user_key)` from **Redis 7**, not PostgreSQL | Updated sequence diagram to show **Redis 7** revocation store + re-rendered SVG/PNG |
| 2 | **High** | `structurizr inspect` failed with **18 violations** (`EXIT=1`) | Missing `scope`, missing `!docs`/`!adrs`, 6 component relationships missing `technology`, 9 deployment node descriptions/technologies missing | Fixed `workspace.dsl`, renamed `ADR-001` → `0001-architecture-as-code.md` for Structurizr numeric parser, configured workspace scope → **`VALIDATE_EXIT=0`, `INSPECT_EXIT=0`** |
| 3 | **High** | Frontend TS dependency graph was **empty** (`0 files analyzed`, `114 B` PNG) yet passed validation | Global `madge`/`depcruise` missed local TS resolution and `validate_diagrams.py` only checked `size > 0` | Built `scripts/extract_frontend_deps.py` (resolves relative & `@/*` aliases, fails on 0 files): **25 TS files, 18 internal edges, 0 circular deps** |
| 4 | **High** | No database ERD existed despite 43 model files & 59 migrations | Only prose count was recorded | Built `scripts/extract_db_erd.py` reading `app.models.base.Base.metadata`: **76 tables, 75 tenant-scoped (`institution_id`), 333 FKs** + `database_erd_core.mmd` (21 core tables) |
| 5 | **Medium** | Docker images used mutable `:latest` tags in `generate_diagrams.py` and CI | Reproducibility gap | Pinned `structurizr/structurizr@sha256:8aebde645a7cc8d3b9e1e774cd6d75a84ce45d74ae70eb783876182fe7db31a2` in both script and workflow |
| 6 | **Medium** | Missing Excel import & OOXML security pipeline diagram | Coverage gap | Added `docs/architecture/source/excel_import_pipeline.mmd` covering `workbook_security.py` guards & `SelfServiceService.ensure_not_locked` |
| 7 | **Medium** | Validator lacked negative tests & minimum artifact byte checks | Empty/corrupt artifacts could pass | Hardened `scripts/validate_diagrams.py` (`MIN_ARTIFACT_BYTES = 500`, zero-file/zero-table checks) + added `scripts/test_architecture_validation.py` (**7/7 PASS**) |

## 2. Verified Component & Schema Counts

- **Compose services:** 12 (10 core + 2 profile-gated: `migrator`, `dispatch_reconciler`)
- **Frontend:** Next.js `16.5.3`, React `19.3.1`, 15 App Router routes, 25 core `src/lib` TS files (18 internal edges, **0 circular dependencies**)
- **Backend:** 28 API v1 routers, 23 core modules, 118 service modules, 43 solver modules, 8 task modules, 6 parser modules
- **Database schema (`Base.metadata`):** 76 tables, **75 tenant-scoped** (`institution_id`), **333 foreign keys**, 59 Alembic migration files
- **CI/CD:** 7 workflows (6 existing + `architecture-docs.yml`)
- **Local AI weights:** 1 directory (`models/laya-typed-decisions`)

## 3. Seven Quality Gates Summary

| Gate | Status | Evidence |
|---|---|---|
| **1. Syntax** | **PASS** | `structurizr validate` exit `0`, Draw.io XML parses cleanly, Mermaid/D2/PlantUML render cleanly |
| **2. Semantics** | **PASS** | `structurizr inspect` exit `0` (0 violations); Redis revocation bug fixed; `ensure_not_locked`, `workbook_security.py`, `_SensitiveDataRedactionFilter`, `require_explicit_assignment_for_rm=True` verified in source |
| **3. Completeness** | **PASS (with noted scope)** | Core C4, system, security/RLS, AI governance, solver, Celery/Redis, CI/CD, auth sequence, API lifecycle, deployment, Excel import, core ERD, and frontend `src/lib` dep graph all present |
| **4. Runtime Verification** | **PARTIAL / NOT RUN ON LIVE STACK** | Existing `vfstr_*` containers were stopped (`Exited`); live DB/Redis/worker traces were not executed to preserve protected containers and live data |
| **5. Cross-Diagram Consistency** | **PASS** | Canonical `workspace.dsl` + `architecture.json` + `traceability.json` + `db_schema_summary.json` + `frontend_lib_dependencies.json` aligned |
| **6. Visual Quality** | **PASS** | All Draw.io arrow overlaps fixed & re-inspected; D2 switched to vertical; updated Mermaid/PlantUML diagrams rendered & verified |
| **7. Reproducibility & Drift Detection** | **PASS** | Pinned Structurizr SHA-256 digest in CI + scripts; `scripts/test_architecture_validation.py` **7/7 PASS** |

## 4. Pinned Tool Versions & Digests

- `structurizr/structurizr@sha256:8aebde645a7cc8d3b9e1e774cd6d75a84ce45d74ae70eb783876182fe7db31a2`
- `structurizr/mcp@sha256:fc4ef98b7da925d62b08c71a90eb995a527fae30e2c04b39e3041f253c135539`
- Draw.io Desktop `33.0.9.0` · Mermaid CLI `12.2.0` · D2 `v0.12.0` · PlantUML `1.2026.10` · OpenJDK `25.0.5.1 LTS` · Graphviz `16.1.3`
- Conda `architecture`: Python `3.11.18`, `diagrams 0.25.1`, `eralchemy 1.7.0`, `pylint 4.2.1`, `pydeps 3.0.9`, `graphviz 0.20.3`, `SQLAlchemy 2.1.10`

## 5. Remaining Limitations

- Live PostgreSQL `pg_policies` / Alembic-migrated container ERD was not executed against an active container because all `vfstr_*` containers were stopped and live DBs must remain untouched; the ERD was extracted from live `Base.metadata` (76 tables, 333 FKs).
- Live MCP tool invocation from a running client session requires restarting Gemini/Antigravity and Codex to load the newly registered `drawio` MCP server.
- Full `frontend/src/components` graph was intentionally excluded from the core `src/lib` DOT graph to keep the visualization readable and focused.
