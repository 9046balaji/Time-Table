# Synthetic 44-section generation scenario

This fixture is verification-only. It retains all 680 canonical component IDs
and reconciles them one-to-one to the 680 source-shaped wizard rows. The 1,618
weekly-unit sum is treated only as a configurable `SYNTHETIC_UNAPPROVED`
candidate conversion to solver periods. The separate test normalization
records 22LB001 remapping (+1 net Library period), 27 added synthetic
counselling rows, and 96 Year-4 SL/EL periods, for 1,742 normalized candidate
periods. These are explicit scenarios, not approved contact-period
interpretations or current-semester ACSE source.

The test database receives synthetic 2099 sections, components, faculty,
availability, rooms, cohort data, and P02 policy lifecycle events. The 22LB001
Library/counselling normalization and 12-period Year-4 SL/EL additions are
recorded as separate configurable assumptions. The solver uses an anonymized
pool of 163 synthetic faculty with explicit all-grid availability and one
synthetic cadre (`ASSISTANT_PROFESSOR`); component lead and practical co-lead
assignments rotate through this pool, while joint groups retain a shared lead.
The test fixture does not contain a verified live cadre distribution, so this
single-cadre pool is clearly test-only. RELIEF binds the exact assignable IDs,
cadres, and zero relief values through a canonical digest and sidecar manifest;
the synthetic 16-period Assistant Professor cap is a configurable
source-derived candidate and remains unapproved.

The 17 exact equal-period source candidates span 7 multi-section directives.
Exact duplicate COMB_05/COMB_16 L/P evidence is canonicalized into 15 executable
groups; both provenance references remain on the canonical group; all other
cohort directives remain unresolved. Each candidate retains both canonical
component keys and its synthetic transformation ID in `source_ref`. All 15
executable groups use `faculty_mode=SHARED_LEAD`: both synthetic member-section
component rows point to the same sole synthetic lead, and the test does not
claim a shared co-instructor contract. No real identities, approvals, or
timetable are created.

The test uses the authenticated durable wizard/Celery path. Before the P06 fix,
the worker demonstrated a 45-to-43 Year-2 demand trim for II AIML-E; the exact
source rows and historical trace remain in scenario.json and the earlier attempt
artifact. After the P06 fix, this same source snapshot expects 45 source periods,
45 synthetic quota periods, and 45 working periods. The typed test profile now
provides exact synthetic Year 3/4 allowed coordinates, one weekly-period
reconciliation record per generated selected component, and an explicit
synthetic limit/zero-relief record for each solver-eligible faculty identity.
The CREDITS policy binds `component_count=722` and a canonical SHA-256 projection
of the exact section/course/component/weekly-period rows; its `source_ref` names
the run-scoped sidecar mapping compact references to canonical source row IDs.
The raw sidecar hash is recorded separately from the canonical projection hash.
CREDITS reconciles periods only; it does not convert academic credits. All these
parameters are marked `SYNTHETIC_UNAPPROVED`. The authenticated route
should clear policy execution coverage and expose the next solver or independent
validation result. Passing the policy gate is not timetable acceptance: solver,
independent hard-rule matrix, exact demand, persistence, readback, and export
must still pass.

Adjust the scenario only for test purposes in `scenario.json`. The test seeds
an isolated `master_test` database and router-owned Redis. Never import this
profile into a live institution or use it to approve policies.
