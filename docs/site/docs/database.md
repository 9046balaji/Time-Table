# Database Architecture & Multi-Tenancy

**Evidence:** `repo://backend/app/core/database.py#L174-L206`, `repo://docs/architecture/evidence/db_schema_summary.json#L1-L40`
**Scope:** Static ORM metadata summary, Alembic revision chain check, and RLS context inspection. Live PostgreSQL was not mutated or queried.

## Schema & Migration Status

- SQLAlchemy model modules: **44** in `backend/app/models/` (excluding `__init__.py`)
- Alembic migration scripts: **66** in `backend/alembic/versions/`
- Verified single Alembic head (`alembic heads`, 2026-12-30): **`20261229_solver_execution`**
- ORM metadata inventory (`docs/architecture/evidence/db_schema_summary.json`, refreshed `2026-12-30`): **78** total tables, **77** tenant-scoped (`institution_id`), **1** root non-tenant table (`institutions`), **342** per-column FK references.
- Live isolated PostgreSQL 16 catalog (bootstrapped via `scripts/bootstrap_fresh_db.py` → `20261229_solver_execution`, `2026-12-30`): **80** public base tables (**78** with `RLS_ENABLED` and `FORCE ROW LEVEL SECURITY`, **82** `pg_policies`, only `alembic_version` and `institutions` non-forced), **226** distinct PG FK constraints (composite FKs count as 1 constraint in PG vs per-column in SQLAlchemy metadata).
- Core ERD (`docs/architecture/source/database_erd_core.mmd`, refreshed `2026-12-30`): **21** core tables, **79** foreign-key relations.

> **Fresh DB bootstrap requirement:** Running `alembic upgrade head` against a completely empty DB fails because early tables precede the Alembic baseline. Always initialize empty databases via `scripts/bootstrap_fresh_db.py` (loads SHA-256-verified baseline `20261111_tenant_fk_integrity`, provisions least-privilege `timetable_auth_lookup` and `timetable_app` roles requiring a >= 32-char ASCII alphanumeric `TIMETABLE_APP_PASSWORD`, stamps baseline, and runs `alembic upgrade head`).

## Tenant Isolation & RLS Context

In `backend/app/core/database.py`:

- Tracks tenant scope using `current_institution_id()`, `set_current_institution_id()`, and `reset_current_institution_id()`.
- Sets transaction-local PostgreSQL GUC via `SELECT set_config('app.current_institution_id', :tenant_id, true)`.
- Uses `SET LOCAL lock_timeout = '5s';` on guarded DDL/setup paths.
- Tenant isolation must be verified with a non-privileged role (`timetable_app`, without `SUPERUSER`/`BYPASSRLS`).

## Core Table Groups

The 21 core ERD tables tracked in `db_schema_summary.json` span:

- **Hierarchy:** `institutions`, `campuses`, `departments`, `programs`, `academic_years`, `branches`, `sections`
- **Curriculum & Resources:** `subjects`, `section_subjects`, `faculty`, `rooms`, `time_slots`
- **Scheduling & Runs:** `timetable_versions`, `timetable_entries`, `timetable_entry_faculty`, `solve_jobs`, `solver_runs`
- **Governance & Users:** `users`, `self_service_submissions`, `substitute_offers`, `audit_logs`

Back to [Overview](index.md).
