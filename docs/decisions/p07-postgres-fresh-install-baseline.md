# P07 decision: PostgreSQL fresh-install baseline

**Status:** Frozen-baseline bootstrap implemented; disposable current-head replay still requires an isolated PostgreSQL lane
**Reviewed:** 2026-12-01 (original decision: 2026-11-16)
**Scope:** P07 disposable PostgreSQL acceptance and fresh-install migration path

## Decision

Use the schema-only artifact derived from the frozen historical clone as the
fresh-install baseline at its exact revision. `scripts/p07_postgres_bootstrap.py`
refuses non-loopback targets, databases outside `p07_fresh_<12 hex>`,
unexpected schemas/objects, a changed baseline checksum, and data/role/ACL
statements in the artifact. It loads the schema, compares its PostgreSQL
catalog object manifest, records only `20261111_tenant_fk_integrity`, then
upgrades to Alembic head. It never creates or drops a database and never uses
ORM `create_all()` or stamps head directly. The historical Alembic graph is
not a blank-database initializer: its first revision assumes legacy
`academic_years` and `branches` tables, and the following revisions assume
additional legacy tables. A fresh install must load this verified frozen
baseline and then upgrade from `20261111_tenant_fk_integrity`; running
`alembic upgrade head` on a truly empty database is unsupported by this graph.
The bootstrap implementation and focused test exist, but this review did not
run the PostgreSQL rehearsal because the guarded disposable lane
(`MASTER_TEST_POSTGRES_URL` on localhost port 15433) was not available. No
existing project PostgreSQL service was used.

## Evidence

- A schema-only baseline was captured read-only from
  `vfstr_postgres/phase1_staging_clone` after verifying its sole Alembic
  revision is `20261111_tenant_fk_integrity`.
- Artifact: `backend/alembic/bootstrap/phase1_clone_20261111_schema.sql`;
  SHA-256: `6ce703b80db12770f8ffc4cd677db6e688e54ed1f5c388918fecd5c98c8a4fd7`
  (recomputed from the current file on 2026-12-01); size: 157,522 bytes.
- Tool/source: PostgreSQL server 16.14 and `pg_dump` 16.14; options
  `--schema-only --no-owner --no-privileges --no-comments`. The artifact is
  157,522 bytes. It contains no row data, roles, ownership, or ACL statements.
- Object manifest: `backend/alembic/bootstrap/phase1_clone_20261111_manifest.json`,
  captured read-only from that same database/revision. The manifest records
  1 schema, 86 relations, 527 columns, 186 constraints, 227 indexes, 5
  functions, 3 views, 1 trigger, 41 policies, 47 custom types, and 2 extensions.
- Manifest SHA-256:
  `262638e0fe98c03394df21ad79d54f7ff92f16979fc7658d3ebd74036ce599c0`.
- Catalog definitions are captured with an explicit empty `search_path` on
  both source and target. This prevents PostgreSQL's deparser from producing
  misleading differences such as an omitted versus explicit `public.` prefix.
- The manifest captures structural definitions, including policy expressions,
  function-definition hashes, view definitions, and trigger definitions. It
  does not include row contents or secret values.
- `backend/alembic/versions/20261105_master_uniqueness.py` is the sole
  `down_revision=None` revision and only creates indexes on `academic_years`
  and `branches`; it does not create those tables.
- The next migration, `20261106_change_notifications`, inspects and alters
  `sections` and creates a table with a foreign key to `notification_dispatches`.
  These tables are assumed to exist before the migration chain starts.
- `backend/app/core/database.py` intentionally returns early for PostgreSQL
  before metadata `create_all`; the Compose migrator runs Alembic. Therefore
  application startup does not supply the missing initial PostgreSQL schema.
- Existing database acceptance tests target an explicitly prepared historical
  clone. A clone is useful for migration/tenant acceptance but is not by itself
  a distributable, immutable baseline or proof that a clean database can be
  bootstrapped.

## Remaining verification requirements

1. Run the fresh-install test only against a new database in the test router's
   labeled disposable PostgreSQL server. The test creates/drops only a random
   `p07_fresh_<12 hex>` database. The current review environment did not supply
   that lane, so current-head replay remains unverified.
2. Verify Alembic reaches the current expected head and all ORM-declared tables
   and columns exist. Retain the exact command output and compare the baseline
   catalog manifest before later migrations.
3. Verify P06 `solve_jobs` and `solve_job_events` have RLS enabled and forced,
   correct restricted-role grants, and cross-tenant job/event access denied.
4. Run `alembic check` or an equivalent reviewed metadata comparison and
   document any intentional model/database-only differences; do not treat
   current ORM metadata as the complete database object inventory.

## Acceptance once supplied

On a newly created disposable PostgreSQL 16 database, run the guarded baseline
load at R, verify its full catalog manifest, record R, then run
`alembic upgrade head`. Assert the expected current head, ensure ORM-declared
tables and columns are present, compare the tenant isolation rules, and confirm
restricted-role properties. Separately verify that the guard refuses a
non-empty or unrecognized database without changing it. Never target the
application or historical source database.

## Consequence for P07

The two-tenant authenticated HTTP/RLS/FK tests and the fresh-install test can
run only after the shared disposable test database migration source is frozen.
The fresh-install test covers baseline plus migrations; the two-tenant seed
test covers actual restricted-role HTTP and FK behavior. Solver/job/publication
acceptance also remains dependent on P05's real fail-closed acceptance
contract and P06's frozen durable job interfaces.
