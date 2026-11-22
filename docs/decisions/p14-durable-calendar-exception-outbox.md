# P14: Durable Single-Occurrence Calendar Exceptions

- **Status:** Accepted for implementation; delivery to calendar providers remains disabled.
- **Date:** 2026-11-17
- **Phase:** P14 Integrations

## Context and trace findings

Canonical master-calendar export builds event UIDs from the verified P04
teaching-session snapshot and writes `SEQUENCE:0`. The pure
`calendar_exception_contract.build_single_occurrence_exception` helper emits
an RFC 5545/iTIP exception when given a master UID, original occurrence,
replacement, and sequence. Those values are caller inputs to the helper; the
helper has no persistence or authorization behavior.

The entry-exception HTTP routes reject requests until an approved mutation and
monotonic sequence are durable. The async entry-based service now has the same
fail-closed contract. The normal repair paths write `TimetableChangeSet` rows
with before/after schedule snapshots, but these rows are notification outbox
records (`PENDING`), not an occurrence-level mutation record:

- `write_tools.apply_timetable_change` may update multiple entries in a
  timetable version and stores before/after arrays plus a change-set ID.
- `SubstituteDispatcher.dispatch_substitute` changes the faculty assignment
  for a timetable entry and records the before/after version snapshots. Its
  request has no affected occurrence date or original recurrence start.
- Durable agent repair approval is version-scoped and applies the candidate
  schedule to that version; its approval event sequence is scoped to a workflow,
  not to an iCalendar UID.

The existing change set does not store the original local recurrence start,
replacement occurrence bounds, canonical event UID, approval reference, or a
per-event iTIP sequence. A version-token, change-set ID, or workflow event
sequence is not a valid substitute for an event-series sequence: those counters
have different scope and concurrency semantics. Guessing an occurrence date
would also turn a version-wide schedule mutation into a single-date change.

## Proposed data and transaction contract

Add a tenant-scoped calendar-series state and exception outbox in a future
Alembic migration. The minimal logical fields are:

### `calendar_event_series`

- `institution_id`
- `timetable_version_id`
- `teaching_session_id`
- `master_uid` (copied from the verified canonical snapshot)
- `master_sequence` (initially zero for the published master)
- `last_exception_sequence`
- a unique tenant/version/session key and composite tenant/version foreign key

### `calendar_exception_outbox`

- `institution_id`, `timetable_version_id`, and `change_set_id`
- canonical `teaching_session_id` and the exact `master_uid`
- `recurrence_local_start` plus the master IANA timezone; this is the original
  occurrence identity, not the replacement start
- replacement local start/end, room, faculty assignments, and summary/reason
- allocated `sequence`, immutable payload digest, and an idempotency key
- an explicit approved mutation/workflow reference and approver identity
- delivery state independent of timetable mutation state

The accepted mutation and outbox record must commit in the same transaction.
The service must lock the tenant/version/session series row, increment
`last_exception_sequence` exactly once, and enforce a uniqueness constraint on
the tenant, series, recurrence identity, and mutation idempotency key. A retry
must return the same outbox item and sequence. The persisted master UID must be
verified against the immutable session-contract snapshot before constructing
an exception. Authorization and full independent timetable validation remain
upstream prerequisites.

Only a repair explicitly modeled as a **single occurrence** may create this
outbox record. Whole-term changes continue through a new timetable version and
master-feed publication; they must not be represented as occurrence
exceptions.

## iTIP construction and delivery boundary

Build the ICS delta from the persisted outbox row, not request parameters:

- Keep the exact master `UID`.
- Use the original local recurrence start for `RECURRENCE-ID` in the master's
  timezone, even when the replacement moves to another time or date.
- Use the durably allocated sequence greater than the current master/event
  sequence.
- Derive replacement `DTSTART`, `DTEND`, `LOCATION`, and instructor details
  from the accepted mutation snapshot.
- Make generation idempotent and do not allocate a new sequence on download
  or retry.

P14 tests should use synthetic tenant/version/session rows and local/mocked
delivery only. No provider call is needed to validate construction, retries,
tenant isolation, or concurrent sequence allocation.

## Consequences and required acceptance

This design requires a migration because no existing row has the required
per-series sequence and exact occurrence identity. Until that migration and
the single-occurrence mutation contract exist, entry-exception export remains
disabled at both the route and service layers.

Required tests after implementation:

1. An approved occurrence repair creates a mutation and exactly one outbox row
   atomically; a failed transaction creates neither.
2. An unapproved, stale, cross-tenant, or whole-version mutation cannot create
   an exception.
3. Generated ICS uses the same verified UID, original `RECURRENCE-ID`, correct
   timezone and replacement fields, and a strictly incremented sequence.
4. Duplicate request/retry returns identical ICS and does not increment again.
5. Two PostgreSQL sessions racing on the same series allocate distinct ordered
   sequence numbers and preserve one idempotency result per mutation.
6. Mocked delivery retries do not reapply the schedule mutation or change the
   iTIP identity.

This proposal does not authorize any academic substitution, room move, or
calendar publication, and does not send provider messages.

## Accepted occurrence proposal and decision workflow

The initial outbox implementation exposed only a `mutation_id` emitter. It
could not be used through the product without writing an approved mutation row
outside the application. P14 therefore adds an explicit proposal and
approve/reject workflow:

1. An authenticated tenant member proposes one occurrence change against a
   currently published, approved canonical series. The proposal is pending,
   idempotent, tenant-scoped, and bound to a digest of its series, recurrence
   identity, replacement interval, room, faculty, summary, and reason.
2. An authorized institutional approver approves or rejects the exact pending
   digest. The proposer cannot approve their own request. Actor identity,
   timestamp, approval reference, and provenance are persisted. The mutation
   cannot be edited after proposal or changed after a decision.
3. The exception endpoint accepts only a decision-approved mutation whose
   proposal digest still matches, whose source version remains current, and
   whose single occurrence matches the canonical recurrence. It locks the
   series and atomically increments its sequence with one immutable outbox
   payload. Replays return the same payload.

The master series persists both local start and end times. An occurrence
replacement must preserve the canonical duration; changing duration requires
a new timetable version, not an iTIP exception. `ONCE` series remain
unsupported for exception generation until their recurrence identity contract
is specified.

The API resolves the authenticated email to an active `User` row in the
verified tenant; JWT claims do not carry a user ID. All new tables use tenant
RLS and least-privilege grants. Proposal/decision audit data remains local;
there is no provider dispatcher in this phase.
