# ADR-002: Venue master lifecycle and authoritative capabilities

## Status

Accepted for incremental implementation.

## Context

Venue records are consumed by configuration screens, timetable inspection, analytics, exports,
exam scheduling, and CP-SAT constraint context. The existing database already provides canonical
identity, type, capacity, location, GPU capability, availability, and aliases. The frontend had
also displayed hardware certification and per-venue compliance claims that were not backed by
persisted evidence.

The repository does not currently contain an Alembic environment even though `AGENTS.md` requires
Alembic for schema evolution. Adding new facility, maintenance, inspection, or lifecycle columns
through runtime DDL would make deployment history less reliable.

## Decision

1. Treat the existing `rooms` columns as the authoritative contract for this delivery.
2. Expose and validate `aliases` and `is_available` end to end.
3. Interpret `is_available=false` as an operational exclusion, not deletion or historical erasure.
4. Reject hard deletion while timetable, section-anchor, combined-cohort, or clash-report
   references exist.
5. Calculate occupancy from `span_periods`, while separately reporting session count.
6. Remove or label as “not recorded/not evaluated” any equipment, inspection, telemetry, or
   compliance statement without an authoritative source.
7. Invalidate the solver constraint context after every venue mutation.
8. Defer new facility-capability and maintenance-window tables until an Alembic environment is
   introduced in a dedicated migration task.

## Consequences

- Existing deployments require no schema change for this delivery.
- Solver behavior and the configuration UI use the same room identity and availability state.
- Historical references are protected from destructive deletion.
- Fine-grained maintenance windows and equipment inventories remain explicitly unsupported rather
  than being simulated in the UI.

