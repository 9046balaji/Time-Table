# P04 wizard binding readiness follow-up

Date: 2026-11-18. Status: **deferred; production integration is not safe yet**.
Supersedes neither the original decision in
[`p04-wizard-adapter-persistence.md`](p04-wizard-adapter-persistence.md) nor
the canonical-session contract. Roles: ARCHITECT / SOLVER / VALIDATOR.

## Decision

Keep the regular wizard generation and compact `TimetableEntry` persistence
path unchanged. Do not attach a canonical snapshot or claim P04 session
validation for wizard-generated versions until the solver output carries
complete stable identity bindings and compact-span read/write parity is
implemented end to end. The canonical adapter remains an explicit conversion
boundary and rejects unresolved identities.

This follow-up records the source-path audit and adds a regression proving the
current raw wizard-shaped candidate cannot be passed directly to the adapter.
It does not change solver behavior, persistence, schema, live data, or academic
policy.

## Observed route and row contracts

1. `backend/app/api/v1/wizard_solve.py::execute_wizard_generation` builds
   section inputs with `id` equal to the section display name and constructs
   section-subject inputs for CP-SAT. For selected assignment inputs it creates
   generated per-section subject keys such as
   `{section}_{subject_code}_{section_index}_{assignment_index}`. These are
   solver-local keys, not database `Subject.id` values.
2. `backend/solver/csat_solver.py` emits each candidate with those solver
   section/subject identifiers, a room code/id, time-slot ID and day/period,
   span, a lead `faculty_id`, and faculty display names. It does not emit the
   canonical curriculum `component_id`, a role for each faculty ID, or an
   explicit shared `teaching_session_id` for an authorized joint session.
3. The wizard pre-commit gate checks the candidate with `ConflictChecker`, the
   demand ledger, policy-topic matrix, and agents before persistence. The
   writer resolves names/codes to DB IDs, creates one `TimetableEntry` per
   candidate start row with `span_periods`, and writes ordered faculty links
   as `LEAD`/`ASSISTANT` based on list position. This row shape is compact.
4. The P04 canonical bridge expands occupied periods into one-row-per-period
   projections. `validate_write_entries_against_snapshot` requires exact
   equality with that expanded projection. Directly attaching its snapshot to
   the compact wizard rows fails parity and cannot bind persisted IDs for each
   occupied period.

## Missing bindings that block route integration

- **Section identity:** raw solver candidate `section_id` is the display-name
  key. A stable section ID is available in wizard database context, but the
  candidate must be joined to it by an exact source mapping before canonical
  conversion.
- **Subject and component identity:** candidate `subject_id` is generated and
  can include per-section indexing; it is not `Subject.id`. `SectionSubject`
  stores separate L/T/P demand and faculty columns but the solver candidate
  does not preserve the exact source row/component key. A code/suffix match is
  not a stable component binding.
- **Faculty identity and roles:** candidate output includes a singular lead ID
  plus name lists, while persistence may resolve additional names. It does not
  provide authoritative role bindings for every assigned ID; persistence's
  position-derived `LEAD`/`ASSISTANT` labels do not establish the source role.
- **Joint teaching identity:** co-location or `is_global_sync` is not an
  explicit shared teaching-session identity. Any group must come from the
  exact approved cohort binding and be propagated to the candidate rows.
- **Calendar version and recurrence:** persisted `Institution` and `TimeSlot`
  rows provide the solver grid and slot IDs, but neither model has a calendar
  version. `AcademicYear.start_date/end_date` are nullable, and the wizard does
  not load them as canonical recurrence bounds. A newly invented calendar
  version or date range is not acceptable evidence.
- **Persistence parity:** the existing writer and readback bridge support the
  expanded projection, whereas the wizard writes one compact span row. No
  migration-free end-to-end parity has been demonstrated across conflict
  checks, demand, readback, repair, cloning, and export.

## Smallest safe contract in this slice

The adapter remains fail-closed on missing or ambiguous entity/component,
faculty-role, calendar, policy, and data bindings. A new synthetic regression
uses the current CSAT-shaped fields and confirms that direct conversion rejects
the display-name section ID; after section/subject IDs are explicitly bound,
it still rejects missing per-faculty roles. Existing adapter coverage continues
to pin the compact-versus-expanded persistence mismatch.

No production route call is added. Doing so with incomplete fields would
either invent identity or make a snapshot that cannot pass the writer's exact
parity/readback contract. This decision preserves the existing independent
wizard validation gate and makes no claim that wizard versions have a verified
canonical session snapshot.

## Acceptance needed to resume integration

1. Carry an exact, stable source key for each selected curriculum component
   into the solver candidate, with section and subject database IDs.
2. Carry source faculty IDs and authoritative roles for every assignment, and
   explicit approved shared-session IDs for joint cohorts.
3. Bind the exact tenant calendar content/version and authoritative academic
   year recurrence bounds; fail closed when absent.
4. Select and implement one persistence representation. Preserve compact rows
   only if the canonical snapshot/read/write contract models spans and
   occupied-period references consistently; otherwise reconcile the expanded
   row change across every reader and accounting path.
5. Demonstrate solve → independent validation → persistence → readback → repair
   / clone → export parity on synthetic acceptance fixtures before enabling the
   canonical route hook.

## Verification boundary

The added regression is synthetic and validates only the route/adapter
contract. It creates no real academic approvals, writes no database rows, and
does not certify P04/P05 route parity or production readiness. Run the focused
adapter and P04 contract tests in the local Conda `heart` environment; do not
use the routed pytest environment for this bounded check.
