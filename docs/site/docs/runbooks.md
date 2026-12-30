# Operational Runbooks

**Verified Revision:** `c0a63915` (`main`), `2026-12-30`
**Evidence:** `repo://backend/main.py#L204-L270`, `repo://AGENTS.md`, `repo://scripts/validate_diagrams.py`
**Scope:** Standard read-only diagnostics and isolated verification procedures. No live mutations are authorized by default.

## Quick Incident Triage Matrix

| Symptom | Signal / Probe | Read-Only Check | Safe Next Action |
| --- | --- | --- | --- |
| Backend refuses startup | `"Database schema is behind the backend"` | `(cd backend && alembic heads)` | Verify backup + run migration on isolated clone before authorized live upgrade. |
| Auth returns `503` | `_redis_client_or_unavailable()` | Check Redis container health & logs | Restore Redis connectivity; never bypass revocation fail-closed check. |
| Cross-tenant or dept `403` | `ensure_department_scope()` / RLS | Verify JWT `institution_id` and `dept_id` membership | Fix user membership/scope; never weaken RLS or trust client tenant IDs. |
| Stale calendar edit `409` | Optimistic lock / `expected_updated_at` | Re-fetch current version/shift state | Reload latest master data before resubmitting edits. |
| `mmdc` Chrome launch error | Missing `chrome-headless-shell` | Confirm system Edge/Chrome path | Pass `-p .doc-tools/puppeteer-edge.json` (auto-detected by `scripts/generate_diagrams.py`). |
| Empty DB `alembic upgrade` fails | `relation "academic_years" does not exist` | Confirm DB is genuinely empty | Use `scripts/bootstrap_fresh_db.py` with `>= 32`-char `TIMETABLE_APP_PASSWORD`. |

## Runbook 1: Health & Readiness Triage

Check liveness and schema readiness probes exposed by `backend/main.py`:

- `GET /health` and `GET /api/v1/health` — Process liveness.
- `GET /ready` — Dependency readiness (PostgreSQL, Redis, schema parity).
- `GET /ready/jobs` — Background worker/job readiness.

If `vfstr_backend` refuses startup with `"Database schema is behind the backend"`, check Alembic head first (read-only):

```bash
(cd backend && alembic heads)
```

Never run `alembic upgrade head` against a live database without a verified backup, isolated-clone test, and explicit authorization.

## Runbook 2: Protected Laya Service Safety Check

Before and after any Docker build/restart/network task:

```powershell
docker ps -a --filter name=vfstr_laya --format "{{.ID}} {{.Names}} {{.Status}}"
```

Confirm container ID and status remain unchanged. Never stop, recreate, or replace `vfstr_laya_gpu` or `vfstr_laya_cpu`.

## Runbook 3: Isolated Database / Solver Debugging

1. Reproduce defects on an isolated PostgreSQL 16 + Redis 7 clone using a custom subnet (`--subnet 10.250.<octet>.0/24`).
2. Connect as non-privileged role `timetable_app` (no `SUPERUSER` / `BYPASSRLS`).
3. Verify both positive commit + independent read-back and negative fail-closed rejection (missing context, stale calendar `409`, cross-tenant `403`).
4. Clean up disposable containers and networks in a `finally` block.

## Runbook 4: Offline OpenAPI Export & Breaking-Change Check

```powershell
$env:PYTHONNOUSERSITE = '1'
$env:DATABASE_URL = 'sqlite+aiosqlite:///:memory:'
$env:ENVIRONMENT = 'development'
$env:JWT_SECRET_KEY = 'docs-export-ephemeral-not-a-real-secret-key-0123456789'
python scripts/check_openapi_compat.py <baseline.json> <target.json>
.doc-tools\node-docs\node_modules\.bin\redocly.cmd lint .doc-tools\openapi.generated.json --format=summary
```

## Runbook 5: Documentation & Diagram Refresh

```bash
# 1. Refresh project memory index (local SQLite/FTS5 only)
python .agents/memory/scripts/project_memory.py update

# 2. Extract architecture & validate diagrams (architecture Python env)
python scripts/extract_architecture.py
python scripts/extract_frontend_deps.py
python scripts/validate_diagrams.py

# 3. Rebuild static docs site
zensical build --clean -f docs/zensical.toml
```

Back to [Overview](index.md).
