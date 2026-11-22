# ADR: Tenant-safe background reconciliation for solve dispatch

Date: 2026-11-17. Status: implemented, opt-in, not enabled in the running deployment.

## Context

P06 persists each solve job and its dispatch intent before Celery publication. The API can recover intents on authenticated enqueue/idempotent replay, status reads, WebSocket reconnect, and explicit retry. Without periodic reconciliation, an unpolled intent can remain queued indefinitely. The application role is `NOBYPASSRLS`, and a global due-job scan under that role has no tenant context.

## Decision

Implement a separate, supervised Python process behind an explicit opt-in flag. Keep it disabled by default and absent from the API, ordinary Celery worker, and Celery Beat schedule. Package it in Docker Compose only under the explicitly selected `dispatch-reconciler` profile; normal application startup must not create it.

Migration `20261117_dispatch_reconciler` creates `timetable_dispatch_owner` and `timetable_dispatcher` as `NOLOGIN`, `NOSUPERUSER`, `NOBYPASSRLS`, `NOINHERIT` roles. The function owner receives only needed column privileges and narrow RLS policies for solve dispatch fields and audit events. The two `SECURITY DEFINER` functions use fixed `search_path = pg_catalog, public`; their owner is not a table owner and does not bypass RLS. `claim_due_solve_dispatches` claims bounded rows in stable order with `FOR UPDATE SKIP LOCKED`, increments a fenced attempt, records an event, and returns only institution ID, job ID, and attempt. `finish_solve_dispatch` accepts only those identifiers, the matching attempt, and a fixed broker error code; stale attempts cannot finalize. The dispatcher role has `EXECUTE` only and no direct table access. The application role is not a member.

To enable in a future deployment, deployment operations must provision a separate `LOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT` account with an externally managed secret, grant it membership in `timetable_dispatcher`, provide `TIMETABLE_DISPATCH_RECONCILER_DATABASE_URL` and `TIMETABLE_DISPATCH_RECONCILER_ENABLED=true` only to the separate process, and explicitly select the `dispatch-reconciler` Compose profile. The Compose service has no application/admin credential fallback. On startup, it verifies that its configured `session_user` is a login, is neither superuser nor `BYPASSRLS`, and is a member of `timetable_dispatcher`. The migration creates no login, password, membership, service activation, schedule, or enabled setting. The process publishes only IDs to the existing Celery task. Stop it to roll back operation; in-flight leases recover after expiry. Before downgrading, stop the process and revoke any deployment login membership. Downgrade removes functions/policies and retains the dispatcher role because an external login may still reference it; the retained role has no function grants.

## Current evidence

- Routed disposable PostgreSQL test `test_dispatch_reconciler_least_privilege_claim_fencing_and_backoff` passed. It verifies two-tenant claims, minimal result columns, no direct table access, `NOBYPASSRLS` role flags, application-role separation, due-time filtering, exhausted-attempt events, lease expiry recovery, attempt fencing, broker failure backoff, success finalization, and duplicate finalization.
- Unit tests cover default-disabled configuration, required dedicated URL at startup, PostgreSQL URL validation, non-privileged dispatcher-login checks, shutdown/pool close, and DSN normalization.
- The reconciler is packaged in a disabled-by-default `dispatch-reconciler` Compose profile. The running deployment has not selected that profile and no deployment login has been provisioned, so delivery remains request-triggered until separately provisioned and opted in.
- The running application and its database were not restarted or modified.
