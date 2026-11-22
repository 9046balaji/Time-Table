# ADR: Restore the login resolver's least-privilege role contract

**Status:** Implemented; focused no-network contract verified  
**Date:** 2026-11-18

## Context

The frozen schema-only baseline is stamped at `20261111_tenant_fk_integrity`, after the original Phase 1D login-resolver setup. The loader intentionally omits role ownership and ACL statements. Later revisions harden `resolve_login_user` and grant the parent-institution columns, but they do not restore the resolver owner or the six `users` column grants from Phase 1D.

The synthetic retained P08 run reproduced the resulting login failure. `users` has forced row-level security, and the lookup policy applies to `timetable_auth_lookup`. A security-definer resolver owned by the schema loader's role does not satisfy that policy and returns no matching memberships, so valid synthetic credentials receive HTTP 401.

## Decision

Add a new head migration after `20261118_calendar_pk_indexes`. Do not edit historical migrations. The migration restores the original restricted lookup contract idempotently:

- Set `timetable_auth_lookup` to `NOLOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOBYPASSRLS`, and `NOINHERIT`; fail if it has role memberships.
- Keep `timetable_app` as `LOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOBYPASSRLS`, and `NOINHERIT`. The migration does not create role memberships.
- Grant `USAGE` on `public` and `SELECT` only on `users(id, institution_id, email, password_hash, role, is_active)` and `institutions(id, is_active)`.
- Set `resolve_login_user(text)` to `SECURITY DEFINER`, pin `search_path` to `pg_catalog`, and make `timetable_auth_lookup` its owner.
- Revoke explicit function execution from `PUBLIC` and `timetable_auth_lookup`, then grant it to `timetable_app` only.

The retained-target verifier checks those eight column grants, the role flags and membership graph, the function owner/security/search-path contract, and the explicit `EXECUTE` ACL. Runtime access is checked through the app role's inherited `timetable_app` membership.

The migration is forward-only. Downgrading it could reintroduce the login outage or expose the resolver. It intentionally refuses downgrade rather than guessing an environment-specific prior owner or ACL set.

## Operational prerequisites and risks

The migration requires the Phase 1D roles, `users`, `institutions`, and `resolve_login_user(text)` to exist. Its migration executor must be allowed to alter the two roles, change function ownership, and grant the listed privileges. This matches the privileged executor requirement of the existing Phase 1D `CREATE ROLE`/`ALTER ROLE` migration. It must never run using the restricted runtime app role.

The existing `20261116_login_resolver_parent_grants` downgrade revokes `institutions(id, is_active)` from `timetable_auth_lookup`; downgrading that revision can break login after this repair. Do not downgrade it without a reviewed forward repair or a verified restore plan.

The retained P08 database that exposed this issue contains synthetic fixture rows and must not be reused for another end-to-end run. A new uniquely named isolated target is required after this migration is reviewed and applied there.

## Verification

Code review and no-network unit tests verify the migration's exact DDL and retained-target ACL contract. Subsequent isolated retained runs reached login and profile authentication after this repair, then exposed a separate schema-only baseline gap: `timetable_app` lacked the normal table and sequence grants. That follow-up is documented in [the runtime ACL restoration ADR](20261118-runtime-application-acl-restoration.md). The full P08 solve acceptance has not passed.
