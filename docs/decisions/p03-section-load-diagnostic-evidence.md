# P03 evidence note: section source-load context for blank faculty references

- **Date:** 2026-11-18
- **Phase:** P03 — Master data and solver inputs
- **Status:** Implemented in the read-only faculty-reference diagnostic.

## Finding

The diagnostic already kept the root cause of blank faculty references undetermined and separated workload, qualification, availability, and section-limit evidence. However, its `section_teaching_limit` finding always reported that section load was missing, even when the selected-year `SectionSubject` rows supplied recorded L/T/P period values for the affected section.

## Change

For a diagnostic row with a valid `section_id`, the preflight now reports the number of selected-year `SectionSubject` records and the stored period totals by L/T/P component and in total. It labels those numbers as raw source values, marks the approved per-section limit as unknown, and marks schedule occupancy as unknown because this data contains curriculum assignments rather than generated timetable coordinates. Invalid source values are reported as partial evidence; missing section IDs or assignment rows remain unknown.

The diagnostic does not compare those totals with a guessed quota and does not conclude that section capacity caused a missing faculty assignment. Workload remains a separate faculty-level signal with unverified hour/period units, and qualification, current availability, and the actual cause remain unresolved without owner-approved data.

## Verification

Synthetic regression: `backend/tests/test_p03_master_data_preflight.py::test_missing_faculty_diagnosis_separates_cap_signals_from_unknown_eligibility`. It verifies a section with 17 raw L, 2 raw T, and 0 raw P periods is described as source-demand evidence while both its approved limit and schedule occupancy remain unknown. Focused test passed, and the P03 preflight file passed **11/11** tests when excluding the temporary-directory owner-queue test. The full 12-test file attempt had 11 passes and one setup error because Windows denied access to pytest's default `%LOCALAPPDATA%\Temp\pytest-of-ggvfj` directory; no assertion failed. Python compilation and diff checks passed. This is synthetic evidence and does not update or validate live academic records.
