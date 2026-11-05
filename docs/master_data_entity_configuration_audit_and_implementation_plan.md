# Master Data & Entity Configuration: Audit and Implementation Plan

> Superseding checkpoint: [repair status, live counts, verification and remaining work](master_data_fix_status_2026-11-05.md). Historical test and runtime limits below should not be read as the current status.

**Audit date:** 2026-11-05  
**Active role:** ARCHITECT  
**Scope:** `/configure` frontend, its FastAPI configuration routes and services, related database models, and the local database export in `database/tables_json/`.

## Executive finding

The repository does **not** implement a Curriculum Courses-only Master Data page. The current `/configure` source renders four entity tabs: Faculty Instructors, Venues & Labs, Curriculum Courses, and Student Sections. The default tab is Faculty; a URL parameter or saved browser state can select another tab, including Curriculum Courses. I could not inspect a live browser session because no page was attached and no local app service was available, so a deployment/build mismatch remains possible if the running application shows only one tab.

The concern is partly right: the backend and database contain substantially more configuration capability and relationship data than the `/configure` frontend exposes. Some entity CRUD is wired, but the Curriculum and Section save/delete paths are not reliable end to end, the frontend’s assignment helper points to an unimplemented route, and destructive record deletion can cascade into timetable data. The local database export provides a solid snapshot for sizing the work; it is from October 8–10, 2026, and is not a live query of today’s database.

### Implementation checkpoint — 2026-11-05

- Implemented the reliability slice: assignment API path/type alignment, explicit section branch/year references, cache invalidation, dependency checks for course/section deletion, settings persistence error propagation, and async form save/delete states with retained errors.
- Added reachable assignment management with cloning, L/T/P demand, lead/co-instructor selection, quota projections, and faculty workload warnings. Added CRUD surfaces and APIs for departments, branches, academic years, combined cohorts, protected slot locks, and time slots, plus links to Settings and Constraints.
- Added CSV templates, validation preview, all-or-nothing CSV import for faculty/venues/courses/sections, and JSON export for the related master and assignment records. Section forms now use live branch and academic-year references.
- Validation so far: `npm run type-check` passes. Targeted service tests pass (11 tests) in the Conda `heart` environment using a Windows event-loop workaround for this sandbox. The focused UI suite has 9 passing tests and 1 failing assertion caused by querying a non-unique accessible `status` role; the assertion has been corrected, and the suite needs a rerun. Backend route registration was checked, but live HTTP/database behavior was not.
- Remaining verification limits: the live database and running app were unavailable, so the snapshot counts remain historical and end-to-end browser/API behavior is unconfirmed. A bounded full-suite attempt (`pytest backend/tests/ -n 0 -q --tb=short`) stalled before producing test output in this environment and was stopped; the focused service suite above passes. Frontend browser journeys and the 54-versus-48 time-slot policy reconciliation remain outstanding. This checkpoint describes implemented source, not production readiness.

## Evidence and confidence

- **Frontend source:** `frontend/src/app/configure/page.tsx` defines four tabs, defaults to `faculty`, restores `vfstr_configure_tab` from browser storage, and accepts `?tab=`. It loads Faculty, Rooms, Subjects, and Sections independently.
- **Backend source:** `backend/app/api/v1/configure.py` exposes CRUD for those four record types, CSV import, section-course/faculty assignment, and settings endpoints.
- **Local database snapshot:** JSON exports in `database/tables_json/` were parsed with the project’s Conda `heart` Python environment. The files’ modification dates are October 8–10, 2026.
- **Live database:** Docker access was denied and the configured database connection did not complete during a bounded read-only probe. Live counts and current service behavior are therefore unverified.
- **Runtime UI:** No page was attached and there was no local listener on the expected web/API/database ports. Visual and deployed-build behavior were not confirmed.
- **Review guidance:** The repository’s `apple-design` and `ui-ux-pro-max` skills were consulted. The visual assessment below is limited to source; rendered contrast, keyboard behavior, and responsive details still need browser QA.

## What exists today

### Frontend sections on `/configure`

| Area | Current frontend surface | Current API-backed flow | Audit status |
|---|---|---|---|
| Faculty Instructors | Search, filters/sorting, grid/table and pagination, profile detail/edit, create/update/delete | List/create/update/delete; list can aggregate selected-version workload and assignments | CRUD is wired. UI waits for mutation responses. Deletion has backend dependency checks, but impact feedback should be surfaced before the user acts. |
| Venues & Labs | Search, filters/sorting, grid/table and pagination, detail/edit, create/update/delete, CSV import, utilization export | CRUD; room CSV import; utilization export | Most complete entity flow. Import is exposed only here. Import validation and failure reporting need hardening. |
| Curriculum Courses | Search/filter/sort, detail/edit, create/update/delete | CRUD for the global `subjects` catalog | CRUD is present but save/delete callbacks are not awaited by the component. Subject deletion has no service-level dependency guard and the schema allows cascades. |
| Student Sections | Search/filter/sort, detail/edit, create/update/delete | CRUD for sections; version-specific scheduled-slot count on list | CRUD is present but callbacks are not awaited. Create applies name-based branch/year inference in the service, which can override submitted fields. Delete cascades to section curriculum and timetable entries. |

The page is a **record profiler**, not a complete master-data workflow: the four tabs do not provide a place to maintain curriculum assignment rows, branch/program masters, combined-cohort definitions, institutional slot-lock records, or time-slot definitions.

### Backend and wider-app features beyond the four tabs

| Capability | Exists in code/data | Frontend status |
|---|---|---|
| Section ↔ course ↔ faculty assignment matrix (`section_subjects`) | `/configure/assignments` GET/POST routes and `batch_assign_section_subject`; records include lecture/tutorial/lab faculty, slot quotas, co-instructors, and lab overrides | No working end-to-end assignment editor found on `/configure`. A frontend helper exists but targets `/configure/section-subjects/batch-assign`, which is not a registered route. |
| System settings | `/configure/settings` GET/POST; `/settings` frontend page; settings are relevant to workload policy, solver, integrations, exams, and maintenance | Settings have a separate page, not an entity tab. Backend currently returns in-memory settings after swallowing persistence errors, so a successful response does not prove persistence. |
| Constraint definitions | 64 exported records and a separate `/constraints` UI/API | Separate product area; not linked from the Master Data workflow as a completeness or policy relationship. |
| Departments and branches | Models and database exports | No CRUD route or Master Data editor found. |
| Academic years/semesters | Model and database export | No CRUD route or Master Data editor found. |
| Combined cohorts | Model and database export | No dedicated Master Data editor/API found. This is operationally important because the snapshot contains 26 cohort bundles. |
| Institutional slot locks and time slots | Models and database exports | No direct configuration surface found in `/configure`. Current constraints can describe some protected rules, but that is not equivalent to maintaining these entity records. |
| CSV import | Backend supports `faculty`, `rooms`, `subjects`, and `sections` | Only venue import is wired into `/configure`. No import preview, templates, export/backup, or safe bulk correction flow found for the other types. |

## Database snapshot used for planning

Counts parsed from the checked-in export files (not live Postgres):

| Entity/table | Snapshot count | Planning implication |
|---|---:|---|
| Departments | 1 | A single department currently has no editor. |
| Branches | 16 | Branch/program selection should be a reference list, not hard-coded name parsing. |
| Academic years | 1 | Semester/year lifecycle needs an explicit master workflow before multi-year rollover. |
| Faculty | 163 | Search, filters, batch edits, and bulk import will matter at this scale. |
| Rooms/venues | 58 | Includes non-classroom and specialized venue types; keep availability and suitability visible. |
| Subjects/courses | 110 | Catalog entries are shared by section assignments; deletion needs referential protection. |
| Sections | 44 | Matches the operational cohort scale described by the project. |
| Section-subject assignments | 424 | 44 sections are represented, with no section or subject ID orphans in this snapshot. |
| Combined cohorts | 26 | Needs explicit cross-section bundle management and validation. |
| Institutional slot locks | 18 | Protected-time rules need a discoverable editor and preview. |
| Time slots | 54 | More rows than the “48 slots/week” specification; clarify whether blocked/extra slots account for the difference before exposing edits. |
| Constraint definitions | 64 | Existing constraint editor should link to policy effects and protected locks. |
| Timetable versions | 38 | The current export marks version ID 113, label `V48-FINAL`, current, with 1,638 entries in the version-labelled active export. |
| Timetable entries | 3,305 | Main table dump spans versions; do not equate this with the current schedule size. |
| System settings rows | 0 | The settings service can appear populated from defaults while the snapshot has no persisted global settings row. |

The snapshot supports a strong conclusion that assignment and institutional records exist beyond the visible four-tab editor. It does **not** establish that the current live database still has these counts.

## Confirmed gaps and risks

### P0 — Resolve before expanding the editor

1. **Curriculum and Section mutations can report failure after the form has already closed.** `CurriculumMasterProfile` and `SectionMasterProfile` invoke callback props without awaiting them, then close their modal. The page provides async callbacks that toast and rethrow on errors, leaving those rejections unhandled by the child. Delete callbacks also close the modal before the parent confirmation finishes, so cancelling a delete can still dismiss the editor. Venue and Faculty flows already await operations and retain inline error state; use that behavior as the consistent pattern.
2. **Section-course assignment endpoint mismatch.** `frontend/src/lib/api.ts` posts assignment data to `/api/v1/configure/section-subjects/batch-assign`; the registered backend endpoint is `/api/v1/configure/assignments`. The helper cannot complete successfully unless another unobserved route exists in a different deployed build. Align on one canonical path and add a contract test.
3. **Hard deletes can erase schedule history or curriculum links.** `sections` declare delete cascades for `section_subjects` and `timetable_entries`; `subjects` are referenced by `section_subjects` and timetable entries with database `ON DELETE CASCADE`. The section and subject service delete methods do not perform impact checks. Replace hard delete with archive/deactivate or block deletion when referenced, and show an impact summary before a permitted destructive action.
4. **Settings persistence failure is hidden.** `save_system_settings()` catches database errors, rolls back, and returns the in-memory cache. The frontend can treat that response as success even when the value was not saved. Make persistence errors visible and return success only after commit.
5. **Subject and Section load failures are silently represented as empty lists.** The page displays dedicated load errors for Faculty and Rooms, but failed Subjects and Sections requests become empty arrays. Track request state and errors for all four types, and distinguish “no records” from “could not load”.

### P1 — Complete the core data workflow

1. Build the missing **Curriculum Assignment Matrix** over the existing 424 `section_subjects` rows: select academic year/cohort, assign a course, edit L/T/P demand, assign lecture/tutorial/lab faculty and lab co-instructors, and surface quota/faculty-load conflicts before save.
2. Add a guided **new section setup** flow that creates a section, chooses a branch/year/academic year from reference data, optionally clones a validated cohort curriculum template, then assigns faculty. Today section creation and curriculum assignment are disconnected.
3. Remove name-parsing as the source of truth for section branch/year. Use submitted reference IDs and return field-level validation; if name suggestions remain, treat them as suggestions and never override explicit choices.
4. Bring the existing generic CSV importer into the UI for all supported entities with downloadable templates, preview, duplicate detection, field validation, per-row error report, dry-run, and commit summary. Make import behavior transactionally explicit (all-or-nothing or accepted-row partial import) and invalidate relevant caches on every successful entity import.
5. Add bulk export/backup for core entities and assignment links. Preserve stable IDs/codes and document foreign-key order so the export can be used for recovery and review.

### P2 — Expose institutional configuration that already exists

1. Add reference-master management for Branches, Academic Years/Semesters, and Departments, with validation preventing deletion while referenced by sections, faculty, or timetables.
2. Add a Combined Cohorts editor for the 26 known bundles: member sections, subject, designated room, capacity, active status, and duplicate/overlap checks.
3. Add an Institutional Calendar & Protected Time surface for the 18 slot locks and 54 time-slot records. Provide a weekly visual preview and hard validation that prevents invalid break/lunch and curriculum locks. First reconcile the apparent 54-versus-48 slot model with the timetable specification.
4. Link system settings, constraints, protected locks, and entity assignments through contextual navigation; do not duplicate the existing `/settings` or `/constraints` editors.
5. Define master-data lifecycle/version semantics. The current version selector supplies version-specific Faculty/Room/Section metrics, while Subjects are global and edits are not version-scoped. Label that distinction clearly and decide whether published schedules need immutable master-data snapshots before enabling semester rollover.

### P3 — Operational improvements

- Add an entity readiness dashboard: missing course assignments, unassigned teaching components, invalid faculty references, undersized or unavailable rooms, missing cohort anchors, and locked-slot conflicts.
- Add audit history for who changed a master record, before/after values, reason, timestamp, and affected timetable versions. Confirm the existing `audit_logs` table can support the required fields before creating a second audit mechanism.
- Add optimistic concurrency/version tokens to master-data updates and clear stale-data conflicts; the current OCC requirement is documented for timetable entries but not visibly implemented for these master entities.
- Add multi-select/bulk update for safe repetitive fields, with an impact preview and undo/archive path.
- Add responsive small-screen entity navigation and tables that become cards/accordions; retain keyboard navigation, visible focus, text labels for icon-only actions, and non-color-only status indicators.

## Recommended target experience and flow

Keep the four high-frequency record lists as the first-level entity navigation, but organize the broader area into three related workspaces rather than adding many undifferentiated tabs:

1. **People & Places:** Faculty, Venues.
2. **Curriculum & Cohorts:** Courses, Sections, Curriculum Assignments, Combined Cohorts.
3. **Institution & Time:** Branches/Departments, Academic Years, Time Slots/Protected Locks; link out to existing Settings and Constraints pages.

Every editor should follow one consistent flow:

1. Load data with explicit loading, empty, partial-error, and retry states.
2. Filter by the user’s domain terms (year, branch, cohort, course type, faculty rank, venue type/block) and retain query state in the URL.
3. Show the record and relationship impact before mutation (for example: “used by 12 section curricula and 8 timetable entries”).
4. Validate the form inline and server-side; keep the form open on error and preserve entered values.
5. Save, confirm only after the server commit, then refresh dependent lists and invalidate API caches.
6. Record an audit event and offer archive/undo for routine corrections.

The UI should remain a working administrative tool: clear tables on desktop, compact but readable cards on narrow widths, legible type, consistent focus/keyboard support, and visible loading and error states. Use the project’s semantic design tokens and WCAG AA checks; avoid adding more decorative metrics cards where a useful filter or relationship warning would be more valuable. These recommendations follow the repository’s Designer rules and the consulted design guidance (`accessibility.md`, `layout.md`, `lists-and-tables.md`, `entering-data.md`, and `loading.md` in `.agents/skills/apple-design/references/hig/`).

## Delivery sequence and definition of done

### Phase 0 — Baseline and contracts

- Confirm the exact running frontend build, deployed API base URL, browser local-storage state, and live DB counts when services are available.
- Write API contract coverage for all four CRUD entities, assignment listing/mutation, CSV import, and settings persistence.
- Reproduce failed save/delete behavior with controlled API errors before changing UI code.
- Decide archive versus delete policy and clarify 48/54 time-slot semantics.

### Phase 1 — Reliability and data safety

- Await all mutation callbacks; add per-form saving/deleting states, inline errors, disabled duplicate submission, and success feedback only after commit.
- Align assignment frontend/backend paths and typing; add list-assignment client method and cache invalidation.
- Protect course/section deletion with reference checks and impact reporting; prefer deactivation/archival and retain timetable history.
- Make settings writes fail visibly when storage fails.
- Show load/error/retry states consistently for every master list and verify cache freshness after mutations.

### Phase 2 — Complete curriculum relationships

- Implement assignment matrix APIs/DTOs and UI with L/T/P demand, faculty roles, co-instructors, lab consecutiveness, and section quota validation.
- Create section setup flow using Branch and Academic Year references; allow cloning from a validated curriculum template.
- Add preview/validation for every curriculum change, including which schedules become stale and need regeneration/review.

### Phase 3 — Complete institutional masters and bulk operations

- Add branch, academic-year, department, combined-cohort, protected-lock, and time-slot management with referential safeguards.
- Add import preview and entity templates for faculty, courses, sections, venues, and assignment mappings; add exports and downloadable row errors.
- Add a readiness/quality dashboard backed by the real database rather than seed fallbacks.

### Phase 4 — Governance and polish

- Add master-data audit trail, optimistic concurrency, role-based permissions, bulk edit/archive, and change-impact review.
- Run responsive, accessibility, keyboard-only, and screen-reader QA across desktop and narrow widths.
- Review deployment/API configuration so the source and the visible running page cannot drift unnoticed.

### Acceptance criteria for the completed implementation

- The visible Master Data navigation matches the documented feature inventory and deep links restore the selected workspace reliably.
- All forms wait for their server operation; a failed request leaves the form open, preserves values, and displays a useful corrective error.
- Assignment reads and writes use one tested API contract and update the relevant entities without stale counts.
- Hard deletes cannot silently cascade into live or historical timetable data; the UI explains affected references and offers a safe alternative.
- Settings are reported as saved only after durable commit; a restart/readback returns the saved values.
- Import preview identifies invalid, duplicate, and accepted rows before mutation; results reconcile with the database afterward.
- Section/course/faculty/venue/branch/academic-year relationships validate against database references and documented timetable invariants.
- End-to-end tests cover create → read → edit → failed edit → archive/delete protection → readback for each entity and assignment workflow.
- Required verification before implementation is declared complete: targeted API/UI integration tests, full backend suite `pytest backend/tests/ -v --tb=short`, and frontend `npm run type-check`; add browser E2E coverage for the primary workflows.

## Source map

- Frontend hub, tab state, loading, and entity wiring: [`frontend/src/app/configure/page.tsx`](../frontend/src/app/configure/page.tsx)
- Frontend API client and mismatched assignment helper: [`frontend/src/lib/api.ts`](../frontend/src/lib/api.ts)
- Entity editors: [`frontend/src/components/faculty/FacultyMasterProfile.tsx`](../frontend/src/components/faculty/FacultyMasterProfile.tsx), [`frontend/src/components/rooms/VenueMasterProfile.tsx`](../frontend/src/components/rooms/VenueMasterProfile.tsx), [`frontend/src/components/subjects/CurriculumMasterProfile.tsx`](../frontend/src/components/subjects/CurriculumMasterProfile.tsx), [`frontend/src/components/sections/SectionMasterProfile.tsx`](../frontend/src/components/sections/SectionMasterProfile.tsx)
- Configuration API: [`backend/app/api/v1/configure.py`](../backend/app/api/v1/configure.py)
- Configuration persistence and import logic: [`backend/app/services/configure_service.py`](../backend/app/services/configure_service.py)
- Related models: [`backend/app/models/section_subject.py`](../backend/app/models/section_subject.py), [`backend/app/models/section.py`](../backend/app/models/section.py), [`backend/app/models/subject.py`](../backend/app/models/subject.py), [`backend/app/models/combined_cohort.py`](../backend/app/models/combined_cohort.py), [`backend/app/models/institutional_slot_lock.py`](../backend/app/models/institutional_slot_lock.py)
- Snapshot used for counts: `database/tables_json/*.json` (export timestamps October 8–10, 2026).
- Existing test references for later verification: [`backend/tests/test_configure_api.py`](../backend/tests/test_configure_api.py), [`backend/tests/test_master_data_end_to_end_fixes.py`](../backend/tests/test_master_data_end_to_end_fixes.py).
