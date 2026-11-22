# ADR: Durable tenant-scoped timetable solve jobs

Date: 2026-11-16. Status: implemented as an additive P06 backend contract; end-to-end acceptance remains open.

## Context

The former solve service held run identity and status in a process-local dictionary. The ordinary `/solve` path started an `asyncio` task, while the wizard aliases ran optimization inside the request and had a separate persistence path. Celery progress Pub/Sub had no durable replay cursor. A process restart therefore lost useful lifecycle state, and a caller could not safely distinguish a committed version from a worker acknowledgement failure.

## Decision

- Add `solve_jobs` as a tenant-scoped logical request identity, distinct from Celery delivery IDs and conversational sessions. Each request binds an idempotency key to immutable request, policy-reference, and tenant-source hashes.
- Add append-only `solve_job_events`, monotonically sequenced per tenant/job. Polling and WebSocket reconnect read this database log; Redis Pub/Sub is not treated as authoritative.
- Use explicit states `queued → running → candidate → validating → draft|published`, with `failed` and `cancelled` terminal outcomes. Database row locks protect claims, cancellation, retry, and persistence transitions.
- Bind an idempotency key to both the tenant-scoped request kind and canonical payload hash. Replaying the same key with the same kind and payload returns the existing job; changing either is a conflict, including when concurrent inserts race.
- Bound retries to at most five (default three). A worker heartbeat renews a lease. A stale/failed job may be resubmitted with the same logical job ID; a live lease prevents duplicate execution.
- Treat the durable `attempt_count` as the worker fencing generation. Heartbeats, progress/terminal writes, and timetable persistence from a worker must match the claimed attempt under the job row lock. A stale worker from an expired attempt cannot renew or commit during a later retry. This requires no additional schema column.
- Wizard and `/solve` endpoints enqueue jobs and return the durable ID. Wizard aliases use the existing P01/P04/P05 acceptance path in the worker. The logical job's terminal state, solver-run link, and committed version link are written in the same transaction as the timetable version. A crash after commit can therefore be resolved from PostgreSQL.
- Cancellation before execution is terminal immediately. During solve it remains a request and is checked before persistence. Once a committed version has set a terminal state, cancellation reports that state and does not roll back or hide the version.
- Celery remains on its pinned `celery[redis]==5.5.3` configuration. Late acknowledgement and worker-loss redelivery are not enabled by this ADR: execution leases and bounded manual retry are present, but worker-kill/redelivery behavior still needs disposable PostgreSQL/Redis acceptance before changing broker acknowledgement semantics.

## Captured input limitations

The job stores hashes and approved policy ledger references, not a full duplicate of all tenant source rows. A tenant-wide source fingerprint is checked before worker execution and a changed source makes the job fail closed with a new-request requirement. That fingerprint is not a transactionally pinned source snapshot across the complete solve; P07 must test source changes concurrent with generation. `policy_snapshot_status=CAPTURED_NOT_COMPILED` is evidence capture only. It does not certify that a policy was applicable or compiled, and P05's independently checked gate remains mandatory.

The source fingerprint includes the tenant's `CombinedCohort` directives and root `Institution` row as well as the section, curriculum, faculty, room, calendar-slot, configuration, mandatory-session and policy rows. Those two records affect shared section placement and institution calendar defaults, respectively; changing either after enqueue must cause the pre-execution fingerprint check to reject the stale job. The check still happens once before solver execution, so edits concurrent with a solve are not yet pinned by a database snapshot or rechecked at commit.

## Consequences

- Status recovery and event replay survive an API process restart.
- Idempotency prevents duplicate logical runs from repeated HTTP submissions; a locked job claim prevents concurrent task deliveries from executing simultaneously.
- Committed version ownership is explicit in the same database transaction. Failed or cancelled candidates do not acquire a version link.
- Broker dispatch after job commit has a recoverable queued state. If dispatch confirmation is lost, the caller can resubmit with the same key or use the bounded retry endpoint.
- The full API/worker/DB crash matrix, two-institution PostgreSQL isolation, worker termination, and commit-ack-loss acceptance remain P06/P07 verification work. No live deployment or migration was performed.

## P18 synthetic fencing follow-up

On 2026-11-16, the lease/retry path was audited for worker-loss split brain. The worker now carries its claimed attempt count into lease renewal, progress and terminal transitions, and the transactional timetable persistence gates. An in-memory SQLite regression expires attempt 1, claims attempt 2, and proves attempt 1 cannot renew, append progress, transition, or pass the shared persistence guard while attempt 2 can proceed. This is synthetic evidence only; PostgreSQL concurrency, actual process termination/redelivery, and backup/restore acceptance remain open. See `TIMETABLE_P18_OPERATIONAL_RECOVERY_2026-11-16.md`.
