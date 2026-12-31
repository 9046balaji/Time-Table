# Academic data and tenant boundaries

An institution owns academic and physical resources. Departments and programmes organize teaching. Branches and sections identify cohorts within an academic context. Section subjects describe demand. Faculty and rooms supply resources. A timetable version groups the resulting allocations across time slots.

[Open the core relationship diagram](generated/domain.svg) or look up a key in the [data dictionary](dictionary.md). Boxes represent tables. Crow's feet mark the many side of a relationship. The core view omits repetitive institution links to keep academic relationships readable.

## Scope each transaction

Authenticate through the restricted identity path before opening a tenant session. The application role should have no superuser or row security bypass privileges. Transaction-local context prevents a pooled connection from carrying its previous tenant into another request. A background task must establish its own context.

Use institution-aware foreign keys and uniqueness constraints as well as row policies. A visible parent ID alone does not authorize a relationship. Test a cross-institution reference and a missing context with the unprivileged role. Administrative migration access cannot prove tenant isolation.

## Schema lifecycle

Use the [fresh database procedure](deployment.md) for empty databases. Model creation alone omits migration-defined policies, functions, grants and triggers. For upgrades, compare the current revision with the migration chain on a restored copy first.

The dictionary counts ORM tables and exposes individual column targets. A PostgreSQL catalog also includes migration-managed objects such as the Alembic version table. Count a composite foreign key once in a constraint query. Compare table names and constraint definitions before drawing conclusions from totals.

## PostgreSQL 16 catalogue reconciliation

Verified on an isolated disposable PostgreSQL `16.14` database bootstrapped to Alembic head `20261229_solver_execution` (2026-12-31):

| Catalogue object | Count | Reconciliation notes |
| --- | --- | --- |
| Public tables (PostgreSQL) | 80 | Matches all 78 ORM tables plus 2 migration-only tables. |
| SQLAlchemy ORM tables | 78 | Zero ORM tables missing from PostgreSQL. |
| Migration-only tables | 2 | `alembic_version`, `export_profile_sections_unmigrated`. |
| Tables with `ENABLE` + `FORCE ROW LEVEL SECURITY` | 78 | Only `alembic_version` and `institutions` are non-forced. |
| RLS policies (`pg_policies`) | 82 | Tenant-scoped via `app.current_institution_id`. |
| Foreign-key constraints (PostgreSQL) | 226 | Composite FKs count once (vs 342 column-level FK edges in ORM dict). |
| Non-internal triggers | 70 | Includes immutability, no-truncate, and source-revision triggers. |
| Public functions | 31 | 10 `SECURITY DEFINER` (`resolve_login_user`, `provision_institution`, `claim_due_solve_dispatches`, `finish_solve_dispatch`, `lock_timetable_output_write`, `bump_institution_source_revision`, `poll_due_analytics_report_tenants`, `set_institution_active`, `set_institution_logo_url`, `update_institution_metadata`). |
| Views (public) | 4 | `v_current_timetable_grid`, `mv_current_timetable_grid`, `pg_stat_statements`, `pg_stat_statements_info`. |
| Extensions | 2 | `pg_stat_statements 1.10`, `plpgsql 1.0`. |
| Restricted `timetable_*` roles | 8 | All `NOSUPERUSER`, `NOBYPASSRLS`, `NOINHERIT`, `NOCREATEDB`, `NOCREATEROLE`; only `timetable_app` has `LOGIN` (308 table privileges; `timetable_metadata_writer` has 1). |

**Isolated two-institution RLS & `SECURITY DEFINER` verification (2026-12-31):** With `SYNTH_A` (`901`, 6 days, 8 periods) and `SYNTH_B` (`902`, 5 days, 6 periods) under `timetable_app`: unset `app.current_institution_id` returned `0` rows, `901` saw only `ENG`, cross-tenant `UPDATE`/`DELETE` affected `0` rows, and cross-tenant `INSERT` failed with `InsufficientPrivilegeError`. All `10` `SECURITY DEFINER` functions declare explicit `search_path` (`pg_catalog` or `pg_catalog, public`), restricted owners (`postgres`, `timetable_auth_lookup`, `timetable_dispatch_owner`, `timetable_institution_provision`, `timetable_institution_lifecycle`), and zero `PUBLIC` `EXECUTE` grants.

## Diagnose slow reads

For a slow schedule, capture the tenant, version and filter shape without personal values. On a clone, inspect the query plan for scans across unrelated versions. Compare equality filters with leading index columns. Check lock waits and pool saturation before increasing pool limits. Multiply pool capacity by process count when estimating database connections.

## Retain and recover

Distinguish an archived timetable version from a database backup. Restrict workbooks, version snapshots and exports to their approved audience. Apply the institution's retention policy to each copy and record deletion approval. Verify restore and isolation before switching traffic. See [recovery](recovery.md).
