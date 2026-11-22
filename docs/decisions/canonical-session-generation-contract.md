# Proposed ADR: Canonical session identity in timetable generation

**Status:** Proposed; not accepted  
**Date:** 2026-11-16  
**Related phases:** P03, P04, P05, P08, P11, P14

## Context

The canonical P04 session bridge is implemented as a callable side path, but normal wizard generation still emits legacy candidate dictionaries. CP-SAT candidate rows have section/subject/slot data and `span_periods`; the wizard discards candidate identifiers before persistence. The normal writer stores one `TimetableEntry` for a spanning session. The existing bridge instead projects a canonical session into one span-one row per occupied period and requires unique persisted row IDs per period. The two contracts do not currently match.

The bridge also needs exact entity bindings and a bounded recurrence calendar. `AcademicYear.start_date` and `end_date` are nullable today. Inferring canonical identity from adjacent equal rows, display names, or an assumed semester date can merge distinct source components or create false recurrence identity.

## Problem

P04 cannot safely attach a canonical snapshot to ordinary wizard output until the solver, demand ledger, database writer, and calendar exporter agree on:

1. A stable identity for a curriculum component and each scheduled occurrence of that component.
2. Whether a multi-period session persists as one spanning `TimetableEntry` or as one row per occupied period.
3. How co-faculty roles and combined-cohort membership bind to the same session identity.
4. Authoritative recurrence start/end dates, timezone, holidays, and exceptions.
5. How repair, substitution, clone, archive/restore, and publication preserve or intentionally supersede those identities.

## Options

### A. Infer sessions from legacy rows

Group adjacent equal section/subject/faculty/room entries and assign IDs during save.

**Rejected for now:** adjacency and display-field equality are not proof of shared source component identity; grouping can alter meaning and IDs can change after a reschedule.

### B. Use canonical sessions as solver output and preserve a legacy projection

Carry a stable source component key and session identity through task creation, solver variables, validation, persistence, and exports. Bind session rows and occupied periods to persisted legacy entry IDs in one transaction. Keep current legacy entry representation only as an explicit compatibility projection.

**Recommended direction:** it preserves one source of truth and allows exact round-trip checks. The subdecision about one spanning row versus period-expanded rows remains open until persistence and timetable rendering contracts are compared.

### C. Keep P04 disabled until source and schema are ready

Leave current generation on legacy rows and keep canonical export/exception operations unavailable when a version lacks a verified snapshot.

**Safe interim behavior:** this is the current boundary. It avoids fabricating identities and dates, but it does not satisfy full P04 integration.

## Recommendation

Adopt Option B after the owning architecture/data stakeholders approve the identity and persistence contracts. Until then, retain Option C. Do not synthesize IDs from adjacent rows, guess academic-year dates, or claim canonical recurrence export for versions without a digest-verified snapshot.

Before implementation, define:

- A stable tenant/year/component identity in the authoritative curriculum input and database.
- A deterministic occurrence identity derived from that stable component identity and an explicit occurrence ordinal.
- A canonical-to-legacy mapping that preserves `span_periods`, co-faculty roles, joint cohorts, and section/time-slot uniqueness without duplicating teaching demand.
- Non-null, approved recurrence bounds or a versioned calendar object with equivalent bounds and holiday semantics.
- Atomic snapshot binding in the same transaction as the timetable version and row writes, followed by independent validation and readback.
- Mutation, publication, export, clone, and restore rules for identity preservation and version increments.

## Consequences

- The P04 bridge remains a side path until the prerequisites are implemented.
- A version without a verified canonical snapshot must not be exported as a canonical recurring calendar or receive a mutation-backed exception event.
- Existing flat/legacy schedules remain readable under their current compatibility contract.
- A future implementation needs an ADR amendment or acceptance record for the row-span representation and any schema migration.

## Acceptance evidence required

Use synthetic tenant fixtures to prove stable identity, multi-period and co-faculty mapping, combined sections, exact demand preservation, atomic rollback, version readback, and calendar round-trip. Then repeat with approved institutional data before claiming P08/P19 acceptance. No real institutional values are implied by this proposal.
