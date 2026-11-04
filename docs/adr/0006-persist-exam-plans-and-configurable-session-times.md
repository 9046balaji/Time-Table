# ADR-0006: Persist Examination Plans and Record Configurable Session Times

**Date**: 2026-11-04  
**Status**: Accepted  
**Deciders**: Repository Specification, Implementation Owner

## Context

Examination schedules currently exist only in Celery task results and the browser's component state. The `solver_runs` table records run metadata but does not retain the generated schedule, so coordinators cannot reliably reopen a completed plan. Session labels are emitted with fixed times, and the afternoon time in the UI differs from the documented department window. The repository specification also sets one paper per section per day and 50% physical seating as the governing examination constraints.

## Decision

Persist each generated examination result and its Celery job identifier on its `solver_runs` record. Add validated morning and afternoon start/end settings to the exam request and include those configured windows in each generated paper. Enforce one examination per section per day and 50% room capacity in the planner, following the repository specification.

## Alternatives Considered

### Keep results only in Celery

- **Pros**: No schema changes.
- **Cons**: Results cannot be reliably listed or reopened after Celery result retention expires.
- **Why not**: The planner needs a durable review and audit lifecycle.

### Store results in agent-session context

- **Pros**: Reuses existing JSON storage.
- **Cons**: Examination runs are not necessarily tied to an agent session; large rosters and room seat maps would be hidden in an unrelated workflow record.
- **Why not**: `solver_runs` is the existing run lifecycle record and is the correct owner for its inputs and result.

## Consequences

### Positive

- Completed plans can be listed and retrieved after the original browser view closes.
- Celery status is correlated to a database run record.
- Generated outputs show the exact configured session windows.
- The planner follows the repository's stated one-paper-per-section-per-day and 50% seating rules.

### Negative

- The result JSON can include student names, IDs and seat assignments when a roster is imported, so result APIs require coordinator/admin authorization.
- Existing PostgreSQL deployments need the additive columns and index applied by the startup migration.

### Risks & Mitigations

- **Risk**: Very large imported rosters make result JSON large.  
  **Mitigation**: Keep the existing 5 MB frontend import cap and 30,000 enrolment backend cap; plan a normalized roster table if operational volume requires it.
- **Risk**: Existing callers may rely on two mid-term papers per day or higher seating factors.  
  **Mitigation**: The repository specification is authoritative; reject those values explicitly and surface the policy in the UI.
