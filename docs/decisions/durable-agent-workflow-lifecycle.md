# ADR: durable, tenant-scoped agent workflow approvals

Date: 2026-11-16. Status: implementation subject to disposable PostgreSQL acceptance; no live migration authorized.

## Decision

Persist workflow state in a tenant-scoped checkpoint row with an optimistic revision. Persist the exact candidate and its source timetable version as a separate immutable snapshot. Record checkpoint creation, approval/rejection, and resume/validation as append-only, hash-chained events. Candidate and source-version hashes are repeated in checkpoint and decision records so approval binds to exact bytes and exact base schedule.

The workflow APIs derive tenant identity from the authenticated claim and `db.info`; request payloads cannot choose a tenant. Only an active institutional administrator can create/read/decide/resume these checkpoints. An approver cannot approve the candidate they proposed. Decisions require rationale, expected revision, and an idempotency key. PostgreSQL row locks serialize decision/resume, unique constraints reject replay, and RLS/composite foreign keys prevent cross-tenant association. Candidate snapshots and audit events reject UPDATE/DELETE/TRUNCATE at the database layer.

The existing in-process graph is reconstructed from the JSON checkpoint after process loss. Once final candidate validation succeeds, the resume service calls the timetable mutation tool with `commit=False`; the tool revalidates the full source candidate, OCC tokens, and trusted approval. The service then appends `REPAIR_APPLIED`, updates the checkpoint, and commits the timetable rows, change-set/audit records, checkpoint outcome, and event in one transaction. A failure before commit rolls all of them back. Cache invalidation runs only after commit. The mutation updates the existing timetable version; it does not activate or publish a new timetable version. API results report `COMMITTED` only after that transaction commits.

## Scope and safety boundaries

- New checkpoint endpoints take candidates only from an authenticated, tenant-owned `AgentSession.context`; they do not accept candidate rows from the caller.
- The candidate is independently checked before approval using the existing builder-coverage and seven-agent/validator gates, plus `ConflictChecker`.
- The source version's ordered entry fields are hashed at checkpoint creation and rechecked before approval and resume. A changed source version makes the checkpoint stale.
- The candidate data is stored separately from mutable workflow state. A state/candidate hash mismatch blocks approval and resume.
- Caller-owned mutation mode never commits inside `apply_timetable_change`; a durable workflow ID must resolve to an approved, tenant-scoped checkpoint and exact candidate digest before it can satisfy the mutation risk-approval gate.
- `timetable_app` can update checkpoint state, but cannot delete checkpoints or mutate candidate snapshots/audit events. Forced RLS applies to all three tables.
- The new migration is additive and is tested only in the automatic disposable PostgreSQL master lane. Do not run it against the live Docker database without a separately reviewed release plan.

## Known limits

- This slice applies a repair to existing timetable entries; it does not create/activate a replacement timetable version or run the release/publication workflow.
- The P15 PostgreSQL acceptance test uses a synthetic one-entry dataset and stubs only the canonical demand-coverage preflight plus peer-agent consensus. Production mutation still runs the independent conflict check, row locks/OCC, risk gate, persisted readback, change-set, and mutation audit path. Full real-data timetable acceptance remains governed by P02/P03/P08 evidence.
- The additive status/event check migration is `20261117_agent_workflow_atomic_apply.py`; it must be included in normal reviewed deployment migrations and has only been exercised on the disposable master test database.
