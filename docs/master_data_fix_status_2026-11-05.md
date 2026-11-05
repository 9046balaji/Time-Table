# Master Data repair status — 2026-11-05

## Scope and result

Implemented repairs across **Student Sections, Curriculum Courses, Venues & Labs,
Faculty Instructors**, curriculum assignments and the six institutional master
categories. The local Docker application was rebuilt/reloaded; PostgreSQL was
queried directly and the tested additive uniqueness migration was applied.
No timetable history or user workbooks were deleted. This is not a claim that
the entire scheduler or all existing academic data is correct.

## Findings addressed

| Audit IDs | Implemented behavior |
|---|---|
| F01, F07 | Hooks precede conditional dialog returns; edit/detail dialogs reopen; percent-containing searches render safely; focus remains stable while typing. |
| F02–F06 | Section selection applies once, stale responses cannot replace current drafts, section changes reset scoped input, mutation/loading guards prevent overlapping operations, individual saves preserve other drafts. |
| F08 | Section/course update bounds and required values validated. Equivalent explicit-null guards added for faculty, venues and all six institutional update DTOs. |
| F09–F11 | Section/course/venue renames synchronize dependent cohort names/codes and section anchors; reference guards prevent unsafe deletion; cohort writes resolve course/member/venue records and validate enrollment and academic period. |
| F12 | Daily time overlap, tea/lunch boundary and referenced-period changes are checked. Period 0 is supported for six existing tea-break rows. |
| F13–F16 | Import and institutional pending/error/navigation states are guarded; reference-load failures are visible and retryable. |
| F17–F18 | Lab grouping override survives edits and supports the live 1/2/3-period values; assignment CSV preview/commit/duplicates/readback have database-backed regression coverage. |
| G01 | Core policy coordinates, scope and active state protected; Saturday year-four P6–P8 supported and the three missing live locks restored through the audited API. |
| G02 | UI updates carry loaded `updated_at`; stale writes return 409. Legacy API callers may omit the precondition for compatibility; this limitation is explicit in the ADR. |
| G03 | Database unique indexes enforce academic period, one current period and normalized branch code. Migration and concurrent writes verified on isolated PostgreSQL before live application. |
| G04 | Master write advisory transaction guard plus ascending section locks protect cohort/quota read-validate-write flows. |
| G05 | Global master scope distinguished from version-dependent metrics; dependency/affected-version review available. Historical master snapshots were not added. |
| G06 | Core and institutional delete flows fetch actual dependency counts and affected versions before confirmation; server rechecks references. |
| G07 | Transactional audit history stores actor, before/after and reason metadata, with a record-history viewer. Individual edits use the default reason; bulk edits require an entered reason. |
| G08 | JSON export accurately labeled a master-data snapshot; automatic restoration is not advertised or implemented. |
| G09 | Persisted-data readiness checks, actionable assignment links, revision-checked bulk availability/activation and guarded undo added. |
| U01–U03 | Grouped workspaces, actual section state/slot metrics, removed fake progress, quieter typography and larger operational text. |
| U04–U08 | Searchable/paginated institutional lists, reference-based cohort editor, course accordions, searchable faculty teams, section/branch/period filters and weekly protection preview. |
| U09–U11 | Shared readable API errors, consistent dependency-aware delete review, improved typing, dirty/pending navigation guards and preserved failed-save drafts. Native browser confirmation remains in use. |

Additional defects found during runtime verification and fixed:

- Existing partially populated databases were at risk of automatic destructive
  reseeding. Startup now preserves existing institutional/master/history data.
- A legacy cohort with no secondary members made the entire list return HTTP
  500. Such rows are readable and reported for repair; new incomplete writes
  remain blocked.
- Existing over-quota curricula blocked faculty-only corrections. Existing
  rows may retain/reduce demand, while new/increased excess demand stays blocked.
  Solver/publication constraints were not relaxed.
- Section anchor venue can be chosen and cleared, with availability/capacity
  validation and canonical ID/code persistence.
- Long version labels and profile toolbars overflowed narrow screens. Version
  selection is constrained, filter strips scroll internally and action groups wrap.
- History/impact panels reject responses belonging to a previous edit target.

## Live data that still requires academic reconciliation

Live counts: 44 sections, 108 courses, 163 faculty, 45 venues, 393 assignment
rows, 26 combined cohorts, 22 protected locks and 54 time-slot rows. The latter
contains 48 teaching periods plus six tea-break markers; lunch is a gap.

| Readiness finding | Count | Required decision/correction |
|---|---:|---|
| Section curriculum above year quota | 17 sections | Reconcile course/component demand against approved curriculum; do not arbitrarily remove hours. |
| Missing valid lead instructor | 84 component issues | Assign approved lecture/tutorial/lab leads; no guessed faculty allocations were written. Self-directed slots use the existing solver classification and are excluded. |
| Combined cohort venue unsuitable | 22 cohorts | Verify true combined enrollment and assign an available venue of sufficient capacity. |
| Combined cohort lacks secondary members | 6 cohorts | Confirm intended membership or deactivate the incomplete cohort. |
| Missing canonical protection | 0 | The three missing Saturday locks were restored. |

The full row-level list is in
[master_data_reconciliation_2026-11-05.csv](master_data_reconciliation_2026-11-05.csv).
These are issue counts, not necessarily distinct records. A cohort can have more
than one finding. Assigning instructors, reducing approved contact hours or
inventing combined membership requires authoritative academic data.

## Validation evidence

- Conda environment: `C:\ProgramData\anaconda3\envs\heart\python.exe`.
- Final focused backend safety/lifecycle/API/PostgreSQL suite: **35 passed**.
  Includes actual Alembic upgrade, concurrent stale-write rejection, one-current-
  period invariant, CSV readback, rename synchronization, anchor clear, bulk undo
  and legacy over-quota repair.
- Frontend TypeScript and scoped ESLint: passed. Focused UI tests: **17 passed**.
- Browser fixture journey: passed dialog reopen/navigation/percent search and
  390px width assertions across core profiles, assignments and institution.
- Live API: all eleven master list endpoints returned successfully after refresh.
- Final production browser journey against `http://localhost`: passed all core
  tabs, course/section dialogs, assignments, institutional calendar, readiness,
  and 390px width assertions across all five entity/assignment screens; no
  JavaScript page errors or configuration HTTP 5xx responses were observed.
- Live PostgreSQL readback confirmed the migration revision, all three indexes,
  and three audit records for the restored protections. The disposable task
  PostgreSQL container was stopped and automatically removed after validation.
- Full repository backend run: **1,067 passed, 12 failed, 7 skipped**, 1,086 total.
  XML evidence: `logs/master-data-full-suite.xml`; final scoped XML:
  `logs/master-data-focused-final.xml`. The full run preceded the last defensive
  schema refinements; those refinements passed the final focused run.

The twelve remaining full-suite failures cover WhatsApp cascade/recipient
contracts, SmartClass and calendar 404s, telemetry API signature, agent rollback/
consensus contracts, unavailable exam-worker behavior, and a legacy partial-
schedule publication expectation. The publication test receives the existing
complete-source-schedule rejection; its safety gate was not weakened. These
failures are not all proven to be test-only problems and require separate
root-cause work before claiming application-wide readiness.

The repository's current V5 parser assertions expect 7 physical room clashes
and 1 faculty clash, conflicting with AGENTS.md's 51/0 baseline requirement.
This pass did not change parser/solver semantics or certify that baseline.

## Remaining product limits and next work

1. Resolve the academic data rows above using approved curriculum, teaching
   allocations and combined-class enrollment. The readiness panel and CSV make
   each issue reviewable; corrections can now be performed safely in the editors.
2. Investigate the twelve broader suite failures without bypassing consensus,
   recipient or publication validation.
3. Restore tooling and immutable master snapshots remain separate architecture
   work. JSON snapshots are exports, and master edits remain global.
4. Unsaved-change guards cover editor close, workspace/resource changes, regular
   same-origin links and reload. Browser-history and keyboard programmatic
   navigation are not fully intercepted.
5. Responsive smoke checks are not a complete WCAG/contrast/keyboard audit.
   Core modal typography was improved, but legacy decorative styling remains.
6. Bulk state changes cover venues, sections and cohorts with actual lifecycle
   flags. Faculty/course archival flags were not invented; their referenced
   deletion remains guarded.
