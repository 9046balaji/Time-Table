# P11: Version-Scoped Timetable Mutation Serialization

## Status

Accepted for implementation. This decision reuses the existing PostgreSQL
transaction-scoped advisory lock in `AdvisoryLockManager.acquire_version_lock`.

## Context

Mutation services validate a proposed assignment or entry against the current
version before writing. Row locks on the target entry do not serialize changes
to different entries, and creating an entry has no existing row to lock. Two
transactions can therefore validate against the same schedule snapshot and
commit a room, faculty, or section conflict.

Faculty assignment also needs optimistic concurrency control. A client can
prepare an assignment from an old entry representation while another mutation
changes the entry. The assignment must supply the token it observed, and a
successful change must advance the token.

## Decision

All direct timetable mutations that perform a schedule-wide conflict check
acquire the advisory lock keyed by `timetable_version_id` before reading the
schedule, locking entries, checking conflicts, or writing. The lock remains held
until the transaction commits or rolls back. On PostgreSQL, failure to acquire
the lock is an error and the mutation must fail closed. SQLite remains a
pass-through for local unit tests and is not PostgreSQL concurrency evidence.

Within a version lock, row locks are acquired in ascending entry ID order.
The global ordering is therefore: version advisory lock, then ascending row
locks, then writes, then transaction end. No path may acquire an entry row lock
and subsequently request the version lock.

Faculty assignment requires a positive `expected_version_token`. After taking
the version lock and re-reading the entry under `FOR UPDATE`, the service
compares the token. A missing or stale token rejects the operation. A successful
assignment updates the JSON faculty list, join rows, and token atomically. The
token increments once per committed mutation.

Entry creation takes the same version lock before reading the current schedule
and holds it through conflict validation and insertion. Competing creates for
different entries in one version are serialized and the later transaction sees
the earlier committed row when validating.

Legacy API compatibility is explicit: routes may retain their path, but a
request without the required expected token fails validation. There is no
implicit token default and no unversioned mutation fallback.

## Consequences

- Writes to one timetable version serialize, including writes to distinct rows.
- Independent timetable versions remain concurrent.
- PostgreSQL lock-acquisition failures cannot silently disable the safety gate.
- Long version mutations can delay other writes to that version; keep the
  critical section limited to validation and persistence.
- Tests must use separate PostgreSQL sessions and a disposable database to
  demonstrate concurrency. SQLite tests cover API/service contracts only.
- External audit delivery after commit remains a separate P06/outbox concern;
  it must not make a committed mutation appear rolled back to callers.

## Verification requirements

1. Missing and stale assignment tokens are rejected without changing faculty
   links or tokens.
2. An assignment increments the token and makes a previously prepared repair
   candidate stale.
3. Two concurrent assignments to different entries that claim one faculty
   member result in exactly one commit.
4. Two concurrent creates on different sections that claim one room/faculty
   slot result in exactly one commit.
5. Lock acquisition errors abort the mutation.
6. Existing tenant RLS remains enforced, and the PostgreSQL test is routed via
   the disposable acceptance environment rather than an SQLite override.
