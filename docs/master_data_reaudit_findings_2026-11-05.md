# Master Data re-audit: findings and repair plan

> Implementation follow-up: see [current repair status and live evidence](master_data_fix_status_2026-11-05.md). The findings below preserve the original audit; its runtime-unverified statements describe that earlier checkpoint.

Date: 2026-11-05. Roles: ARCHITECT / DESIGNER / VALIDATOR.

## Assessment and evidence limits

The current implementation is incomplete and contains defects introduced or left unresolved by the implementation work. A passing TypeScript check and isolated mocked tests do not establish that the administration workflows work end to end. This report supersedes completion implications in the earlier checkpoint.

This review inspected the current source for the four core entity areas, assignments, institutional masters, bulk import/export, schemas and persistence services. The prior database export contains 163 faculty, 58 rooms, 110 courses, 44 sections, 424 assignment rows, 26 combined cohorts and 18 locks. Its 54 time-slot rows consist of 48 teaching periods and six blocked period-0 tea-break markers. These are historical snapshot facts, not live counts.

No live browser or live PostgreSQL session has been verified in this review. Rendered contrast, responsive layouts and actual deployment behavior therefore remain unverified. Findings below distinguish source-confirmed defects from missing product features and risks requiring runtime reproduction. No application fixes are included in this audit-only pass.

## Confirmed functional defects

| ID | Priority | Evidence | Impact and proposed repair |
|---|---|---|---|
| F01 | P0 | `SectionEditModal.tsx:111,166`; `CurriculumEditModal.tsx:94,177`: early return precedes `useFocusTrap` | Opening/closing an already mounted dialog changes hook count. Move every hook before conditional returns and exercise closed → open → close → reopen. Existing tests mounting only an open dialog miss this. |
| F02 | P0 | `SectionSubjectAssignmentManager.tsx:71-77`: effect depends on selected section and resets it to `initialSectionId` | After creating a section, selecting another section can snap back. Apply the initial selection once, then let the user control it. |
| F03 | P1 | Assignment fetch callback has no request identity/cancellation guard | Rapid section changes can let an older response replace the selected section's rows and drafts. Guard responses by selected section/request generation and cancel stale requests. |
| F04 | P1 | Assignment selector changes only the selected ID; new-course draft, template selection and mutation messages are retained | Input prepared for one section can carry into another. Reset section-scoped state and confirm before discarding unsaved drafts. |
| F05 | P1 | Assignment save/add/clone actions have separate busy guards; add/save buttons do not consistently include cloning/loading/error state | Mutations can overlap or remain available after failed reads. Use one mutation state and disable dependent actions until a successful read. |
| F06 | P1 | Assignment quota uses the total of all unsaved drafts while each save submits one row | A valid correction may be blocked by another unsaved draft; the server validates a different proposed state. Calculate each operation against persisted rows, or submit the whole draft atomically. |
| F07 | P1 | `page.tsx` decodes `useSearchParams().get('search')` again with `decodeURIComponent` | A legitimate search containing `%` can throw during render. Use the already decoded value directly. |
| F08 | P1 | `SectionUpdate` and `SubjectUpdate` lack equivalent create-field bounds and required-value protections | Updates can admit negative hours, invalid section years/strength or explicit nulls that violate database requirements. Validate the merged record and return field-specific 422/409 responses. |
| F09 | P1 | `update_section`, `update_subject`, `update_room` update canonical names/codes without synchronizing cohort string references | Cohort primary/secondary names, course codes and designated venue codes can become stale after normal edits. Use stable relationship IDs or synchronize dependent aliases transactionally. |
| F10 | P1 | `delete_subject` checks assignments and timetable rows but not `CombinedCohort.subject_code` | A course can be deleted while a cohort still names it. Add a cohort dependency guard and preflight impact response. |
| F11 | P1 | `_validate_cohort` checks section names and configured room capacity but never verifies the course code or actual member enrollment | Invalid courses and understated capacity requirements can be saved. Resolve course references, verify member compatibility, calculate enrollment and reject unavailable/undersized venues. |
| F12 | P1 | `_validate_time_slot` checks interval direction and duplicate period keys, but not interval overlap or institutional break/lunch boundaries | A new unused teaching row can overlap another period or lunch. Validate the complete daily calendar and protected intervals before committing. |
| F13 | P1 | Bulk import entity/file controls remain enabled during preview/commit; async result is not tied to its input identity | A response for an earlier file/entity can appear under a later selection. Freeze inputs while busy or reject stale responses using file/entity request keys. |
| F14 | P1 | Institutional resource/category and record controls remain usable during a save; completion calls `resetEditor`/reload using captured state | Switching categories/edit targets during a pending request can clear a different draft or show errors in the wrong resource. Preserve operation context and prevent conflicting navigation or draft resets. |
| F15 | P1 | Institutional `remove` has no deleting state or repeated-click guard | Multiple deletes can run concurrently, with ambiguous feedback. Track pending record IDs and provide stable inline results. |
| F16 | P1 | Institution tab mounts with empty faculty/venue/section props even when their parent requests failed | Reference selectors appear empty without explaining missing prerequisite data. Gate dependent forms on reference load status and offer retry. |
| F17 | P1 | Lab consecutive override exists in backend DTOs and persistence, but is absent from the assignment editor's read-to-draft mapping and controls | The advertised lab override flow is incomplete; saving a row can send the default null and clear an existing override. Preserve omitted fields and expose a validated control. |
| F18 | P1 | Assignment CSV importer was recently added without a completed regression pass | Its reference checks, aggregate quotas, duplicate behavior, rollback and concurrency are not proven. Treat as unfinished until preview → commit → DB readback tests pass. |

## Data integrity and governance gaps

| ID | Priority | Finding | Required repair |
|---|---|---|---|
| G01 | P1 | Core hard-lock protection is incomplete: policy validation alone does not preserve the full required set; some allowed changes can remove an original required slot, and Saturday afternoon fourth-year protection is not represented by the morning-only rule | Define the complete canonical policy set from the repository specification, validate the resulting set, and distinguish mandatory rules from editable maintenance locks. |
| G02 | P1 | Master records have no optimistic concurrency contract | Two administrators can overwrite each other's changes despite row locks during the individual write. Add expected revision/updated-at checks and a reload/compare conflict experience. |
| G03 | P1 | Academic-year current selection and application-level uniqueness checks are not sufficient evidence of safety under concurrent creation/update | Define database-backed uniqueness/current-period invariants with migration/ADR and concurrency tests. |
| G04 | P1 | Cohort overlap checks and CSV assignment quota checks are read-then-write validations without a shared locking protocol | Concurrent valid-looking operations can violate overlap or aggregate limits. Lock relevant section IDs in ascending order, revalidate within the transaction and handle database conflicts. |
| G05 | P1 | Published-version metrics are mixed with globally editable master records; no implemented master snapshot or affected-version review | Users cannot tell which edits alter historical rendering versus future solver input. Define version semantics, display scope and provide affected-version impact review. |
| G06 | P2 | Delete dependency counts are generally shown after a failed attempt, not before confirmation | Add read-only impact endpoints and confirmations showing actual references and a usable reassignment/deactivation path. |
| G07 | P2 | No complete master mutation audit history with actor, before/after and reason | Reuse the existing audit mechanism transactionally and expose history from record details. |
| G08 | P2 | JSON export is called a recovery backup, but restore contract/order/version and round-trip verification are absent | Specify export format metadata and restoration tooling; until then label it an export snapshot. |
| G09 | P2 | No implemented readiness dashboard, controlled bulk correction/archive or undo workflow | Add actionable checks for missing curriculum/faculty, invalid relationships and room/lock issues, followed by safe bulk operations. |

## UI/UX findings

These are source-based design findings; rendered contrast and measured layout results require browser inspection.

| ID | Priority | Finding | Design direction |
|---|---|---|---|
| U01 | P1 | Seven first-level tabs plus six institutional subcategories create a flat, crowded information hierarchy | Use People & Places, Curriculum & Cohorts, and Institution & Time workspaces with clear subnavigation. Keep import/export contextual. |
| U02 | P1 | Section cards show an unconditional green Active label and a constant `72%` progress bar (`SectionMasterProfile.tsx:400-413`) | Render real active status and measured demand/target values; remove decorative fake progress. |
| U03 | P1 | Core entity forms use large decorative gradient avatars, heavy font weights, repeated badges and very small 9–11px operational text | Use quieter semantic surfaces, readable body text, clearer field groups and fewer decorative status elements. |
| U04 | P1 | New generic institutional forms feel separate from the original profile/modal flows | Establish one consistent list/detail/editor pattern, toolbar, field spacing, validation placement and save feedback. |
| U05 | P1 | Cohort members/course are entered as comma-separated names and free-text course codes | Use searchable reference pickers with selected member chips, enrollment totals and a real course selector. |
| U06 | P1 | Assignment editor renders every course as a full expanded form and uses an opaque native multi-select for lab teams | Use a compact curriculum matrix with component rows, explicit teaching roles and a searchable multi-person picker. Preserve an accessible narrow-screen editor. |
| U07 | P1 | Institutional lists have no search/filter/pagination; assignment selection has no academic-period/branch filter | Add domain filters and a searchable section picker suited to the existing dataset size. |
| U08 | P1 | No weekly calendar preview shows protected locks, period boundaries and lunch together | Provide an accessible weekly preview with scope filtering and clear distinction between teaching slots, mandatory locks and maintenance. |
| U09 | P2 | Generic browser confirms, icon-only actions and raw serialized server details produce inconsistent error/destructive-action experiences | Standardize accessible confirmations, field error summaries, corrective messages and focus movement. |
| U10 | P2 | Detail/profile code contains `any` casts, fallback aliases and search fields absent from the canonical DTO | Define shared DTOs and search/sort semantics; remove misleading credit/hour labels and untyped fallback fields. |
| U11 | P2 | Unsaved changes can be lost when changing resource, selecting another record or leaving a tab | Add explicit dirty-state handling and preserve drafts on failed writes. |

## Verification weaknesses

- Existing modal tests do not cover mounted closed/open transitions, which allowed F01 to survive.
- Mocked API responses do not verify committed database readback, relationship synchronization or actual response serialization for all entities.
- The full backend suite and SQLite-backed integration tests stalled in the current Windows sandbox. A special event-loop workaround was used for focused tests; that is not equivalent to a normal production-like test run.
- Prior UI tests passed 12 cases, but subsequent assignment CSV/schema edits were not fully revalidated. A route-presence test also needed a corrected dynamic cohort path and has not been rerun since that correction.
- All six institutional response schemas were checked against the historical export, including all 54 time slots. This establishes snapshot compatibility only.
- Browser journeys, keyboard-only use, focus retention, narrow widths, dark mode, contrast measurement and deployed frontend/API alignment remain unverified.

## Repair sequence and acceptance gates

1. **Restore reliable basic interaction.** Fix F01–F07 and request/state races. Add meaningful dialog lifecycle, rapid selection, delayed response and failed-write cases. Gate: dialogs reopen reliably; the selected section stays selected; stale data never replaces current drafts.
2. **Repair data contracts and dependencies.** Fix F08–F12 and F17–F18. Inventory every editable field against DTO/model/readback. Synchronize cohort aliases or replace name references with stable IDs. Gate: every entity and assignment completes create → read → update → readback; invalid/null/negative/reference mutations fail with useful errors; protected delete attempts preserve data.
3. **Complete integrity boundaries.** Implement G01–G05 with an ADR and migrations where needed. Gate: mandatory policy set survives all mutations; concurrent changes cannot lose updates or bypass quota/cohort checks; affected published versions are visible before commit.
4. **Redesign the workflow coherently.** Resolve U01–U11 using project design tokens, readable typography and one shared editor system. Review a concrete layout before implementation. Gate: real data/status only; searchable references; accessible desktop and narrow-screen journeys; clear save/error/dirty states.
5. **Finish operational tools.** Complete impact review, audit history, readiness, bulk corrections and a documented export/restore contract. Gate: every reported issue links to a corrective action and mutations leave reviewable history.
6. **Verify the actual running stack.** Run the required backend suite and frontend type check in the `heart` environment, then API/database integration and browser journeys against seeded PostgreSQL. Include all four original entity areas and every new configuration category. Gate: committed DB readback plus browser evidence, not route registration or mocked component tests alone.

## Scope of the next implementation pass

Begin with steps 1 and 2. The current worktree should be treated as an unfinished implementation. Do not expand features until the existing dialogs, selection state, persistence contracts and relationship safety pass their acceptance gates. Preserve user workbook files and historical timetable data throughout.
