# Back up and recover PostgreSQL

The database owner runs this rehearsal with approved PostgreSQL client tools, encrypted storage and a separate restore host. Keep outbound jobs disabled on the restore host. Record the recovery point, start time, source revision and acceptable data loss.

## Capture a backup

1. Configure a restricted PostgreSQL service entry named `backup_source`. Confirm the target with `psql service=backup_source -c "select current_database(), current_user"`. Verify that the backup role can read all required rows.
2. Use a new access-controlled directory. Run `pg_dump --dbname=service=backup_source --format=custom --file=academic.dump`. Check exit status and available storage.
3. Run `pg_restore --list academic.dump` and `Get-FileHash academic.dump`. Keep the checksum and manifest with the backup record. Protect roles, keys and configuration separately.

## Verify a restore

1. Provision an empty isolated database with required roles and extensions. Configure `restore_target` and independently confirm it differs from the source.
2. Run `pg_restore --exit-on-error --single-transaction --dbname=service=restore_target academic.dump`. On failure retain the diagnostic and investigate permissions or extensions. Use a fresh target for the next rehearsal.
3. Query `SELECT version_num FROM alembic_version`. Compare the active version and counts per institution at the backup point. Check policy enforcement and a denied cross-tenant read using the application role.
4. Open a known schedule and compare an export with its version. Measure elapsed time and recovery point against approved objectives. Obtain sign-off before reconnecting writers.

## Roll back a release

Pause writes and dispatch through approved controls. Record in-flight jobs. Verify whether the previous application can read the current schema. If compatible, restore the prior image digest in deployment configuration and recreate only the affected service using the [deployment guide](deployment.md).

If the schema is incompatible, keep traffic paused. Have the database owner select a forward repair or verified restore with explicit reconciliation of later writes. Require review before a downgrade. Repeat readiness checks, verify the active version and resume traffic gradually.

## Isolated synthetic rehearsal (2026-12-31)

Executed against a disposable PostgreSQL `16.14` container (2 synthetic institutions, 10 populated tables, `pg_dump --format=custom` and `pg_restore --exit-on-error --single-transaction`):

- Archive size: `687,625` bytes, dump `0.27s`, restore `2.38s`.
- Full row-count parity verified across **all 80 tables** (`0` mismatches; populated: `academic_years=2`, `alembic_version=1`, `branches=2`, `departments=2`, `faculty=1`, `institution_source_revisions=2`, `institutions=2`, `rooms=2`, `subjects=1`, `users=9`).
- Post-restore RLS CRUD check as `timetable_app`: unset GUC returned `0` rows, `901` saw only `ENG`, cross-tenant `UPDATE`/`DELETE` affected `0` rows, and cross-tenant `INSERT` failed closed.
- Redis failure check: stopping Redis caused `GET /api/v1/auth/me` to fail closed with `503`; restarting Redis restored `200`.
- Scope limitation: these timings measure a small synthetic dataset and are **not** production RTO/RPO guarantees. Formalize production objectives separately with the infrastructure owner.
