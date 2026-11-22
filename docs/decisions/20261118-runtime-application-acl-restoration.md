# ADR: Restore runtime database grants omitted by schema-only baselines

**Status:** Implemented in source; database acceptance pending  
**Date:** 2026-11-18

## Context

The frozen schema-only baseline is stamped at `20261111_tenant_fk_integrity`. It preserves the database objects but omits role ownership and ACL statements. The login resolver repair restored authentication, but retained P08 execution then reached the academic-policy workflow and failed because `timetable_app` lacked `SELECT` on `academic_years` (and the preceding run showed a direct `users` lookup failure).

The repository's P10 isolated browser harness already documents the expected repair: grant the runtime role access to baseline tables and sequences, set corresponding default privileges for schema object owners, and then reapply the append-only and catalogue restrictions that later migrations expect.

## Decision

Add a forward migration, `20261118_runtime_app_acl`, after `20261118_login_resolver_acl`. Do not edit historical revisions or rely on test-only grants.

The migration restores the P10 runtime baseline:

- `USAGE` on `public` and `SELECT, INSERT, UPDATE, DELETE` on existing public tables.
- `USAGE, SELECT` on existing public sequences.
- Matching default privileges for `codex` when present, the migration executor, and owners of existing public relations.
- Revoke `CREATE` on the public schema from `timetable_app`.

It then reapplies every protected-table revoke in the P10 ACL block, including the catalogue restrictions on institutions and the append-only restrictions on solve jobs, workflow records, academic-policy records, substitute offers, and calendar records. It preserves the existing restricted `timetable_app` and `timetable_auth_lookup` role flags, the resolver's owner/security-definer/pinned-search-path contract, and `EXECUTE` only for `timetable_app` plus the function owner. The migration fails if those postconditions do not hold.

The P08 policy actor continues using `resolve_login_user` so it can operate with the retained lane's narrower application membership and consistently revalidate active parent membership. This does not replace the P10 runtime grants for the normal application role.

## Consequences and operation

The migration changes privileges only; it does not create or modify timetable rows. Its executor must be allowed to grant/revoke object privileges and alter default privileges for the listed owners. New protected tables must add their own explicit revoke to this policy before release; broad default grants otherwise apply to future objects created by those owners.

The migration is forward-only because the pre-migration ACL state differs by database history. Downgrade must not guess which prior grants to restore.

## Verification

Pure tests inspect the migration revision chain and exact DDL without opening a database. No database has been upgraded with this migration in this task. The retained P08 synthetic acceptance must be rerun against a new, uniquely marked database after review; previous seeded targets remain preserved and must not be reseeded.
