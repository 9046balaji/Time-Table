# Institution & Tools redesign

Role: DESIGNER / VALIDATOR. Scope: Institution & Time and Import & Export.

## Observed problems

Before screenshots show a category button wall, repeated headings, a permanent
creation form beside even a one-record list, and unstructured record summaries.
The full calendar precedes everyday management and becomes a horizontally
clipped table on narrow screens. Import/export gives an empty file picker,
disabled commit button, oversized export card and collapsed bulk editor equal
prominence. Repeated global scope/readiness panels add distance to the task.

## Implementation plan

1. Establish shared semantic styles using existing project tokens, readable
   typography, restrained borders and 44px primary controls. Preserve dark mode.
2. Replace institutional category chips with grouped desktop navigation and a
   compact mobile selector. Give each category a contextual title, description,
   count, search, filters, structured records and a named Add action.
3. Open a focus-trapped editor only on Add/Edit. Provide explicit Cancel/Save,
   errors near the form, success feedback and existing dirty/pending protections.
   Replace native cohort multi-select with searchable checkbox membership.
4. Put the weekly preview behind disclosure. Show a full desktop calendar and
   a day-selectable mobile schedule, with readable break and protection labels.
5. Make Import CSV, Export snapshot and Bulk changes separate tasks. Use a
   three-stage import flow, contextual file/template guidance, explicit preview
   errors and a focused export screen with an honest no-restore explanation.
6. Keep the institutional shell compact: two clear subsection tabs, contextual
   global-scope note and optional readiness checks; hide unrelated version metrics.

## Acceptance checks

- All six categories can be searched, opened, cancelled and edited with keyboard
  focus restored. Dirty drafts require an explicit discard choice.
- No page-level horizontal overflow at 390px; calendar mobile view needs no pan.
- Light/dark desktop and mobile screenshots reviewed after implementation.
- Import success/error, previews, downloads, bulk review and undo remain usable.
- TypeScript, scoped lint, meaningful frontend regressions, browser checks and
  repository backend validation run; existing unrelated failures reported honestly.
- Existing academic records and database schema are unchanged by this redesign.

## Design basis

Apple references are applied as web design principles, not native conventions:
`layout.md > Visual hierarchy` recommends grouping and progressive disclosure;
`typography.md > Ensuring legibility` prioritizes readable type;
`modality.md > Best practices` supports a focused task with an obvious exit;
`accessibility.md > Vision` calls for visible information and tested contrast.
UI/UX skill style, form-UX and Next.js queries were consulted. Advice targeting
Next.js 16 server actions is not applicable to this Next.js 14/FastAPI redesign.
The requested awesome-design-md/autoplan skills are unavailable locally; the
concrete review and plan above supply the design/engineering checkpoint.

## Implemented design

- Institution & Time uses grouped category navigation on desktop and a category
  selector on mobile. Contextual record tables include search, day filters,
  statuses, pagination and named Add actions. Creation forms are no longer
  permanently displayed beside the list.
- Add/Edit opens a focus-trapped dialog with persistent actions, contextual
  guidance, inline server errors, success feedback and discard protection.
  Cohort membership uses searchable checkboxes and removable selections,
  including unresolved legacy names. Changing the primary section removes it
  from secondary selections to prevent hidden duplicates.
- Weekly calendar is optional. Desktop shows protected periods and break rows;
  narrow layouts use a day selector and readable period list.
- Import CSV, Export snapshot and Bulk changes are separate tasks. Import shows
  preparation/review/import progress and puts template download before upload.
  Export lists the included record groups and accurately explains its scope.
- Bulk changes use a searchable selection panel alongside state/reason/impact
  controls. Undo is retained when switching data-tool tasks. No bulk data is
  fetched until the task is opened.
- The institutional page shell hides unrelated version metrics, uses compact
  subsection tabs and moves readiness checks into an optional disclosure below
  the working area.
- Shared styles use project color tokens, theme-aware controls, visible focus
  rings and comfortable controls. Operational text colors were checked against
  the 4.5:1 contrast target in both light and dark appearance.
- Production verification exposed a shared delayed-autofocus race. The focus
  timer now leaves focus alone after someone starts working inside a dialog.

## Verification

- Frontend TypeScript and scoped ESLint passed.
- Component regressions: **21 passed**, including failed-save draft retention,
  protected locks, legacy-member removal, duplicate-member prevention, delayed
  autofocus and bulk undo across task changes.
- Browser checks cover all six category editors, focus trapping/restoration,
  dirty-draft cancellation, snapshot download, invalid/valid CSV preview,
  responsive widths at 390/768/1440px and light/dark screenshots.
- Final production build was loaded into the local frontend. All **3 production
  browser checks passed**, including the wider master-data navigation regression.
  The running healthy container was confirmed to use the latest built image.
  No configuration HTTP 5xx or JavaScript page errors were observed in the
  final review, and the production-discovered autofocus race was regression-tested.
- Backend suite executed with Conda heart: **1,075 passed, 12 failed, 7 skipped**
  out of 1,094. The failing test identities match the previously documented
  WhatsApp, calendar/export, telemetry, agent, exam and publication failures.
  Evidence: `logs/institution-tools-backend.xml`.
- Browser writes in the CSV interaction test are intercepted test responses;
  live-data checks open/cancel forms and download a read-only snapshot. Academic
  records and schema are not changed by this redesign.

Screenshot evidence is preserved locally under
`logs/institution-tools-review/`, including before/after desktop comparisons,
the calendar, editor, all three data tools and light/dark mobile views. These
are review artifacts rather than application assets.
