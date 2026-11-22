# ADR: P04 canonical sessions in wizard persistence

Date: 2026-11-17. Status: Deferred pending compatible persistence/readback contract.

## Context

The P04 `legacy_candidate_session_adapter` is a pure conversion boundary. It only builds a canonical snapshot when callers supply exact calendar, entity, curriculum-component, faculty-role, policy-version, and data-version bindings. The standard wizard solve route does not call it.

The route and adapter currently use different row representations. CP-SAT returns one row per session start and stores the duration in `span_periods`; wizard persistence writes that same compact row shape to `TimetableEntry`. The P04 bridge expands every occupied period into a separate `LegacySessionRow` with `span_periods=1`, and `validate_write_entries_against_snapshot` requires exact equality with that expanded set. `restore_sessions_from_legacy_read` also expects row links for each occupied period. Attaching the adapter output to the wizard's current compact write would therefore fail candidate parity and would not round-trip persisted entry IDs.

There are additional identity requirements to resolve before route integration:

- Wizard solver rows identify sections by display name and use generated per-section subject IDs. P04 needs stable database section and subject IDs plus an exact component identity.
- Combined-cohort members need one explicit shared `teaching_session_id` derived from an approved cohort binding. Coincident room/time/course values are not enough to infer a joint session.
- Candidate faculty IDs and their exact roles must be preserved from source assignments. The current output's ordered faculty names do not prove every role.
- Weekly recurrence needs valid academic-year date bounds. The route must reject canonical conversion if these dates or the tenant calendar version are unavailable; it must not invent them.

## Decision

Leave the normal wizard persistence route unchanged. Do not attach a canonical snapshot to its compact `span_periods` writes until the writer and read path support that representation end to end. Do not infer joint identity, faculty roles, curriculum component IDs, or recurrence dates from display text or schedule coincidence.

The focused adapter test records the current mismatch: a two-section, two-period joint session produces four canonical period rows, while the equivalent wizard candidate contains two compact start rows; the exact P04 writer validator rejects the compact candidate against the expanded snapshot.

## Compatible implementation paths

1. Preserve today's compact database representation and revise P04 snapshots/read/write validation to model one start row with an explicit span and canonical occupied-period references. Verify conflict checks, demand accounting, calendars, readback, ICS export, repair, and incremental cloning against this shape.
2. Keep P04's expanded representation and change wizard persistence to write one `TimetableEntry` per participating section and occupied period. Reconcile uniqueness, entry counts, workload accounting, demand accounting, multi-period repair, and legacy API behavior before enabling it.

Either path must add stable source IDs for section/subject/component/faculty roles, exact approved combined-cohort bindings, and scoped academic-year/calendar/policy/data versions. Both paths require round-trip acceptance from solve through persistence, readback, repair, export, and publication checks before becoming the default.

No schema migration or live timetable/database change was made for this decision.
