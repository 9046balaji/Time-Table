# Developer Guide

**Verified Revision:** `c0a63915` (`main`), `2026-12-30`
**Evidence:** `repo://AGENTS.md`, `repo://backend/requirements.txt`, `repo://frontend/package.json`, `repo://backend/requirements-dev.txt`

## Local Development Setup

### Runtime & Host Environments

- **Application stack:** Run through Docker Compose (`docker-compose.yml`). Do not launch parallel host API servers.
- **Host Python (tests/migrations/scripts):** Python `3.11+` (`heart` Conda environment on Windows; set `PYTHONNOUSERSITE=1` when using Conda Python).
- **Architecture-as-Code Python:** Isolated `architecture` Python `3.11+` environment with `diagrams`, `graphviz`, and `pylint`.
- **Isolated docs tools:** `.doc-tools/py-docs/.venv` (Python `3.12.13`) and `.doc-tools/node-docs` (Node `v22.23.5`).

### Repository Map

- `backend/app/` — FastAPI routes (`api/v1/`), core security/DB (`core/`), ORM models (`models/`), schemas, and services (`services/`).
- `backend/solver/` — Generation, repair, validation, and optimization solvers (`ortools==9.15.6755`).
- `backend/parser/` — Excel import/export modules.
- `backend/tasks/` — Celery background workers and beat schedules (`celery[redis]==5.5.3`).
- `backend/alembic/` — Schema migrations (66 files; single head `20261229_solver_execution`).
- `frontend/src/` — Next.js `16.5.3` / React `19.3.1` App Router (`app/`), components (`components/`), API client & types (`lib/`).
- `docs/` — Architecture-as-code (`architecture/`), ADRs (`adr/`), audits, and testing guides.

## Verification Commands

### Backend (Focused Tests & Alembic)

```bash
pytest backend/tests/<file>.py --local-only -q --tb=short

# Verify single Alembic migration head
(cd backend && alembic heads)
```

### Frontend Static & Unit Checks

```powershell
cd frontend
npx tsc --noEmit
npx eslint --quiet <changed-files>
npx vitest run <affected-tests>
```

### Documentation & Architecture Checks

```bash
# Reproducible clean-checkout install (dev-only isolated envs under .doc-tools/)
uv venv --python 3.12 .doc-tools/py-docs/.venv
uv pip install --python .doc-tools/py-docs/.venv/bin/python -r config/docs/requirements-docs.lock.txt   # Windows: Scripts/python.exe
npm ci --prefix config/docs --no-audit --no-fund

# Architecture & diagram validation (using architecture Python env)
python scripts/validate_diagrams.py
python scripts/test_architecture_validation.py

# Drift, negative tests & static doc checks
python scripts/verify_docs.py
python scripts/tests/test_verify_docs.py
.doc-tools/py-docs/.venv/bin/zensical build --clean -f docs/zensical.toml   # Windows: Scripts/zensical.exe
config/docs/node_modules/.bin/markdownlint-cli2 --config config/docs/.markdownlint-cli2.jsonc "docs/site/docs/*.md" README.md
lychee --offline --no-progress README.md PRODUCT.md RELEASE_CHECKLIST.md docs/architecture/README.md docs/site/docs
config/docs/node_modules/.bin/cspell --no-progress --config config/docs/cspell.json "docs/site/docs/*.md" README.md
```

## Non-Negotiable Engineering Invariants

1. **No institution-specific hardcoding** in production code. Missing/invalid config must fail explicitly.
2. **Fail-closed tenant isolation** using PostgreSQL RLS (`app.current_institution_id`) verified with non-privileged role `timetable_app`.
3. **Never weaken security or validation** — keep `ConflictChecker`, RBAC checks, `ensure_not_locked(..., for_update=True)`, and `_SensitiveDataRedactionFilter` intact.
4. **Never touch protected services** (`vfstr_laya_gpu` and `vfstr_laya_cpu`) without explicit authorization.
5. **Preserve solver status truthfulness** — report `OPTIMAL` only when `objective == bound`.

Back to [Overview](index.md).
