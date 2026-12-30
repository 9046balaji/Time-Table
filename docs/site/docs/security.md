# Security Controls & Trust Boundaries

**Evidence:** `repo://backend/app/core/auth.py#L20-L89`, `repo://backend/app/core/security_mitigations.py#L1-L58`, `repo://backend/app/api/v1/import_excel.py#L16`
**Scope:** Static source inspection (no penetration test or live auth probe executed).

## Authentication, RBAC & Session Revocation

In `backend/app/core/auth.py`:

- Enforces `OAuth2PasswordBearer(tokenUrl="api/v1/auth/token", auto_error=True)` so missing bearer headers fail with HTTP `401`.
- Declares 8 `VALID_INSTITUTIONAL_ROLES`: `SUPER_ADMIN`, `ADMIN`, `INSTITUTION_ADMIN`, `RESOURCE_MANAGER`, `DEPT_COORDINATOR`, `HOD`, `FACULTY`, `STUDENT`.
- `assignable_roles_for()` restricts `ADMIN` / `INSTITUTION_ADMIN` from assigning `SUPER_ADMIN`.
- `ensure_department_scope()` fails closed with HTTP `403` when `HOD` or `DEPT_COORDINATOR` lacks a valid `dept_id` or targets another department.
- Revocation keys in **Redis 7** use SHA-256 digests prefixed with `auth:session-revocation:v1:` (`:token:<digest>` and `:user:<digest>`). If Redis is unavailable, `_redis_client_or_unavailable()` fails closed with HTTP `503`.

> **Historical bug fixed in Architecture-as-Code:** Earlier PlantUML sequence diagrams incorrectly showed PostgreSQL checking `user.revoked_at`; actual revocation lives in Redis 7.

## RBAC & Role Assignment Matrix (`backend/app/core/auth.py`)

| Role | Scope | Can Assign Roles (`assignable_roles_for`) | Special Guard |
| --- | --- | --- | --- |
| `SUPER_ADMIN` | Platform-wide | All 8 `VALID_INSTITUTIONAL_ROLES` | — |
| `ADMIN` / `INSTITUTION_ADMIN` | Institution-wide | All except `SUPER_ADMIN` | — |
| `RESOURCE_MANAGER` | Assigned resources | None | `require_explicit_assignment_for_rm=True` |
| `HOD` / `DEPT_COORDINATOR` | Assigned `dept_id` | None | `ensure_department_scope()` fails closed (`403`) |
| `FACULTY` / `STUDENT` | Self / tenant reads | None | Self-service drafts isolated from approved snapshots |

## Isolated PostgreSQL 16 Forced-RLS Proof (`2026-12-30`)

Bootstrapped via `scripts/bootstrap_fresh_db.py` to head `20261229_solver_execution`:

- **Catalog:** `80` public tables, `78` with `ENABLE` + `FORCE ROW LEVEL SECURITY`, `82` `pg_policies` (only `alembic_version` and `institutions` non-forced), `226` PG FK constraints.
- **Role privileges (`timetable_app`):** `NOSUPERUSER`, `NOBYPASSRLS`, `LOGIN`, `NOINHERIT`, `NOCREATEDB`, `NOCREATEROLE`.
- **Cross-tenant checks as `timetable_app`:** unset GUC → `0` rows; tenant `901` → `DA:901` only; tenant `902` → `DB:902` only; cross-tenant `INSERT` (`901` writing `902`) → rejected by RLS policy.

## Workbook Upload Security

`backend/app/core/workbook_security.py` exposes `validate_xlsx_bytes` and `validate_xlsx_file`, wired into `import_excel.py`, `excel_parser.py`, `college_source_report.py`, `college_approval_mapping_report.py`, and `generic_workbook_evidence_service.py` (with regression coverage in `backend/tests/test_devsecops_upload_and_redaction.py`).

## Compensating Runtime Mitigation (`CVE-2026-137940`)

`backend/app/core/security_mitigations.py` disables `PIL.ImageMath.{eval,unsafe_eval,lambda_eval}` idempotently across entrypoints to mitigate Pillow `13.0.0` `INT32_MIN / -1` DoS (transitive via `reportlab>=4.0.0`) until an upstream patched release is available.

Back to [Overview](index.md).
