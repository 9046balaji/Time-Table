# ADR: Canonical calendar and teaching-session contract

- **Status:** Accepted for additive versioned storage and compatibility bridge; solver/checker-policy adoption remains deferred.
- **Date:** 2026-11-16
- **Phase:** P04

## Context

The current schema stores a timetable entry against one `time_slots` row and has a `span_periods` integer. `TimeSlot` identifies a day by a three-character string, an optional integer period, and wall-clock bounds. Current calendar export code also embeds a Monday-through-Saturday, eight-period template. Those structures cannot by themselves express a second institution's calendar, a stable multi-period teaching-session identity, a protected break, or a single session with multiple sections and faculty roles.

The database also has `agent_sessions`, which represent interactive agent work. They must not be reused as teaching-session IDs.

Actual ACSE contact-period policy and some source data remain unresolved. This decision therefore defines a shape and strict validation rules; it does not assert that any disputed institutional schedule is approved or solver-effective.

## Decision

Add `backend.app.schemas.session_contract` as the versioned Pydantic contract (`contract_version=1.0`) for:

- `CalendarDefinition`: stable identity and version, tenant, IANA timezone, validity dates, explicit institution-defined weekday keys mapped to Gregorian ISO weekday numbers, individually identified periods with explicit order indices and local wall-clock bounds, and individually identified break intervals.
- `TeachingSession`: a stable `teaching_session_id` distinct from agent `session_id`; institution, academic year, calendar, policy and data versions; subject/component identity; participating sections; faculty IDs with explicit roles; venue and resource IDs; weekday and all occupied period IDs; concrete timezone-aware occurrence bounds; and explicit recurrence frequency/date bounds/weekday keys.
- `PROTECTED_NON_TEACHING`: a separate activity kind requiring authority and a reason and forbidding subject/component identity. It cannot be used to disguise a curriculum component or teaching demand.
- `PeriodProjection`: explicit per-row mappings from legacy `time_slot_id` values to canonical `period_id` and teaching-session identity. The adapter projects every occupied period of a session and rejects missing, duplicate, or non-positive legacy IDs.

Calendar validation rejects duplicate IDs/order positions, overlapping periods or breaks, breaks that overlap a teaching period, undeclared weekday keys and unknown IANA zones. Session validation rejects missing or out-of-calendar periods, wrong calendar versions/tenants, out-of-order/non-consecutive occupancy, mismatched local bounds/date/day, date-range mismatches, break crossings, duplicate participants/faculty, and missing teaching resources/identity. Practical/lab session spans over two occupied periods are rejected in accordance with the current repository rule; this implementation does not change that rule. Session instant ordering is checked in UTC so DST `fold` cannot reverse an occurrence while local wall times appear ordered.

The legacy candidate adapter parses explicit faculty IDs with the same strict positive-integer identity rule used for section, subject, venue and time-slot IDs. Fractional values are rejected instead of being truncated, and zero-padded strings are not silently normalized to another faculty identity.

The model supports irregular weekday labels and non-contiguous period numbering/order indices. Period identity is stable and not derived from “P1..P8”. Recurrence is expressed as local calendar wall-time identity plus explicit bounds; a concrete occurrence carries timezone-aware instants. A DST repeated wall time must therefore be disambiguated by the concrete offset/fold.

## Compatibility and persistence decision

Add nullable `timetable_versions.session_contract_snapshot` by reversible Alembic revision `20261116_session_contract` (file: `20261116_session_contract_snapshot.py`). Existing versions stay NULL; `period_config_snapshot` retains its separate configuration snapshot lifecycle. The database trigger permits a snapshot to be set once on a non-current version and rejects later changes, including after publication. The SHA-256 digest detects accidental or unauthorized payload drift; it is not a digital signature or proof of approval.

The bridge expands every canonical teaching session into one legacy `TimetableEntry` row per section and occupied period, with one-period spans so the existing row checker evaluates every occupied slot. A separate `row_links` table in the snapshot binds each persisted row ID back to canonical session and period identities. Persistence checks tenant, source/section academic year, entity IDs/names, optional explicit numeric section `year_level`, exact `TimeSlot` day/period/bounds, complete row coverage and digest before writing; after the flush, bound snapshot and legacy rows commit atomically through the existing draft writer. The existing deterministic `ConflictChecker.detect()` and exact-demand ledger still run. The independent acceptance matrix remains fail-closed and is not bypassed by production code.

An authenticated `POST /api/v1/timetable/canonical-draft` accepts the typed envelope only for admin roles and matching JWT tenant; it calls the same gated draft writer. At read time, `TimetableService.get_version_timetable` tenant-scopes the version and rows, checks digest and every persisted identity/resource field, and only then returns `canonical_sessions` with `VERIFIED`. The existing `CalendarSyncService` section, cohort and master exports and the authenticated `ExportService.generate_ical_export` faculty export consume that verified snapshot and use its local wall times, IANA timezone, stable UID and bounded weekly RRULE instead of `PERIOD_TIMES`. Cohort selection uses explicit numeric section `year_level`, not Roman numeral guesses; it fails when those optional bindings are missing. A weekly session's recurrence must name exactly its session weekday, `DTSTART` is the first matching weekday on/after `starts_on`, and `ONCE` must identify one exact date. Export generation is covered by synthetic tests; interoperability with Google/Apple/Outlook is not claimed. The separate `/api/v1/calendar/*.ics` subscription/exception endpoints are intentionally unchanged and remain outside this P04 authorization/export slice.

Legacy row-edit, faculty assignment/substitution, create/delete, bulk-create and agent-repair paths reject snapshot-backed versions because they cannot atomically rewrite canonical identity. The incremental wizard rejects cloning such versions, and archive rejects dropping the sidecar. Legacy seed/cache data never fabricates canonical sessions. Protected non-teaching sessions remain representable in the contract but are rejected by the writer unless future P02 integration resolves a trusted approval reference; user-provided authority/reason text is never treated as approval. Restore from legacy archive reports the canonical snapshot unavailable because the backup schema does not retain it.

## Integration boundary and follow-up

The bridge is integrated through one explicit canonical-draft API path into the existing writer, database snapshot, timetable reader and calendar export. Existing solver routes, solve-service output, wizard generation and existing UI do not produce canonical envelopes and remain legacy-only. Current P05 matrix gaps intentionally prevent production acceptance of schedules with NOT_EVALUATED/partial hard-rule coverage. A synthetic DB storage test may replace only that matrix in-test to isolate storage mechanics; it retains the real deterministic conflict checker and demand ledger and is not acceptance certification.

Next work must: complete P05 hard-rule evaluation before treating this endpoint as a successful timetable-generation path; have solver inputs emit canonical envelopes or a trusted adapter; add P02 re-resolution for protected activities; decide how canonical snapshots are retained/remapped during archive/restore; then test multi-tenant production-scale parity before UI adoption. No ACSE calendar/policy approval is inferred by this ADR.

## Consequences

- **Positive:** A calendar-agnostic, immutable input contract can be tested without changing production schema or guessing institutional approvals. All session resources and period occupancy become explicit at the interface boundary.
- **Positive:** Strict one-to-many mapping failures make silent drops detectable. The weekday-to-ISO mapping supports different calendars while preserving concrete-date checks.
- **Cost:** The current timetable solver, database, API, export and edit paths do not yet consume this type. This decision alone does not fix their existing eight-period/weekday assumptions or provide full round-trip integration.
- **Cost:** The contract currently validates one concrete occurrence and a recurrence envelope; it does not expand every recurrence date, model per-date exceptions, prove DST behavior for every jurisdiction, or implement RFC 5545 export. DST fall-back is tested for one `America/New_York` fixture; broader timezone transitions remain open.
- **Cost:** Policy/data version values are carried as opaque non-empty identifiers; this module does not verify authorization or existence. P02 and P03 own those checks.

## Validation boundary

Focused synthetic tests cover irregular calendars, period/weekday identity, session recurrence bounds, multi-period expansion, joint cohorts, co-teaching roles, protected activity overlap, break crossings, invalid timezone/mapping/order/resource cases, and a DST fall-back occurrence. Disposable-PostgreSQL tests cover migration application, API authentication and tenant rejection, production fail-closed acceptance, actual draft writer-to-database-to-reader parity, calendar export through the existing service, legacy mutation rejection, and atomic rollback after injected sidecar-binding failure. The positive DB storage test replaces only the independent matrix function; the real checker and demand ledger execute. These checks are not a full solver run, P05 acceptance result, production migration, or ACSE policy approval.

The current pure-adapter suite passed **28/28** after adding strict faculty-ID parsing regressions for fractional, zero-padded, zero, negative, boolean, and nonnumeric values. This hardens the adapter only; it does not enable canonical wizard persistence or change the unavailable-legacy route status.

## References

- `backend/app/models/time_slot.py`
- `backend/app/models/timetable.py`
- `backend/app/services/calendar_sync_service.py`
- `backend/app/schemas/session_contract.py`
- RFC 5545 recurrence and timezone model: https://www.rfc-editor.org/rfc/rfc5545
- Python `datetime` aware/naive semantics: https://docs.python.org/3.11/library/datetime.html
