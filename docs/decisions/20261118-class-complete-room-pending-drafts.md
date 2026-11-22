# ADR: Class-complete drafts with room assignment pending

- **Status:** Implemented behind an explicit request flag; HC-09 section scope is only consumed from an explicit compiled policy parameter
- **Date:** 2026-11-18
- **Decision owner:** Timetable product owner / ACSE academic approver

## Context

The user's timetable acceptance focus is exact class-period demand per section. The current wizard solver models a room choice for every period, so the physical room domain can prevent the solver from returning class placements even where a room-independent diagnostic finds a complete class-time solution. `TimetableEntry.room_id` is nullable, but the solver and pre-commit validation currently require physical-room evidence. Simply clearing `room_id` would make HC-05 unevaluated and HC-06 fail, and could accidentally label a roomless version fully validated.

Current synthetic evidence: a room-independent diagnostic scheduled 1,697/1,697 periods across 43 sections, preserving time, section, faculty, and combined-cohort constraints. The 44th synthetic section remains infeasible under its 45-period demand and current HC-09/Saturday-P8 assumptions. No source data or policy change is authorized by this ADR.

Historical V7 evidence informs an opt-in HC-09 candidate scope. In `data/ACSE_TIMETABLE_V7.xlsx`, sheet `II AIML`, row 93 cell J93 has ordinary `DBMS(T)` at Wednesday P7 and row 94 cell J94 has `DS(T)` at Thursday P7 for `II AIML-E`. The `MINORHONORS` sheet lists Year III and Year IV offerings and no Year II offerings. The workbook contains only 28 filled class cells for this section across rows 91–96, so that count is not treated as a weekly requirement. This supports testing a per-section enrollment interpretation, but V7 is historical evidence and does not approve current-semester policy.

## Decision

Add an explicit **class-complete, room-pending draft** generation profile. It is separate from normal physical-room generation and has these properties:

1. The solver must place every canonical section/subject period exactly once; incomplete demand rejects the draft.
2. Time, section exclusivity, faculty exclusivity, lab continuity, approved schedule locks, and combined-cohort synchronization remain enforced.
3. Internal synthetic room candidates are temporary solver devices only. They are not treated as physical rooms and are not returned or persisted as room assignments.
4. HC-01, HC-05, and HC-06 are explicitly reported as `DEFERRED`/`NOT_EVALUATED`, never `PASS`. Their deferral must not be included in a count of passed hard constraints.
5. The result may persist only as a new non-current draft version with every `room_id` NULL and an explicit stored `CLASS_COMPLETE_ROOM_PENDING` profile marker. It must not overwrite an existing/current version.
6. Publication and operational approval remain blocked until a room assignment pass supplies real rooms and the existing complete physical-room validation succeeds.
7. The request flag defaults off. Existing generation and publication behavior remain unchanged.
8. HC-09 scope is selected only by the compiled, digest-bound `MINORS.parameters.scope_mode` (`global` or `section_enrollment`). Existing policies without the key remain global. A room-pending request never selects or approves a scope by itself. `section_enrollment` keeps Minors/Honors courses in their configured window and permits ordinary courses in sections without Minors/Honors demand to use those cells. Current-semester use requires academic-owner approval.
9. Room-pending requests disable CP-SAT soft-objective optimization so search targets a feasible exact class schedule rather than room or pedagogical preference scores. Hard time, faculty, section, lab and demand checks remain active. Other requests retain the normal objective.

## Acceptance checks

- A feasible synthetic fixture with complete curriculum demand returns every required section/subject period and no missing, excess, unmapped, or duplicate periods.
- Returned and persisted entries have no synthetic or physical room identifiers.
- Response and version metadata say `CLASS_COMPLETE_ROOM_PENDING`; matrix statuses for HC-01/05/06 say `DEFERRED`.
- Faculty, section, time, and combined-cohort conflicts still reject.
- An incomplete-demand fixture rejects and persists nothing.
- `publish_if_complete=true` cannot publish the draft; normal publication continues to reject while any room is missing.
- Default `defer_room_assignment=false` keeps the current full validation path unchanged.
- The explicit synthetic P08 policy selects section-enrollment HC-09 scope; an otherwise identical policy without that parameter stays global. Room-pending requests disable soft-objective optimization; default solver configuration remains global-scope/objective-enabled.
- No migration, live database policy change, or Docker deployment is required for the initial feature.

## Consequences and limits

This profile proves class-period coverage for a draft, not a room-feasible operational timetable. It is a better match for class-period planning and allows room allocation to be handled later. The opt-in scope candidate may make synthetic II SYN-08 schedulable under historical V7 practice, but does not approve any academic rules. A real 44-section acceptance still requires authoritative demand and HC-09 decisions and a complete class schedule under those decisions.

