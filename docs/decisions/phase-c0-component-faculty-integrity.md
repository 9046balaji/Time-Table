# Phase C0: preserve recorded component faculty

Date: 2026-11-18 (follow-up)

The wizard defaults endpoint combined lecture/tutorial demand and reused the lecture teacher for labs. The generation cache also used only section and course family, replacing explicit tutorial/practical teachers with an earlier lecture teacher. The optional allocator admitted unrelated staff when qualification lookup was empty; empty course names also made substring matching vacuously true.

Preserve separate L/T/P requirements and explicit teachers/co-faculty. Cache resolved instructors by component. Missing qualification candidates are a data error, not permission to assign any available teacher. Qualification matching uses nonempty exact family/name identities. Explicit optional LTP bundling requires a qualified intersection rather than a union. Preserve solver UNKNOWN rather than fabricating INFEASIBLE.

No enrolment, capacity, academic rule, credits, institutional override, workload cap, or production record changes. This does not certify that stored assignments are approved qualifications or that source academic policy is consistent. Approval remains with the institution.

Tests exercise the real defaults query and wizard preprocessing against isolated SQLite records with three different component teachers, a missing-mapping error, unqualified/blank/partial qualification cases, and a dictionary-entry second-period section clash.

## Follow-up: no inferred assignments from other components

During 44-section live-data review, the wizard's generation path was found to select a same-subject faculty member from another component/section when the exact L/T/P faculty field was NULL. The selected faculty ID was then included in solver input and persisted, without a proposal or approval marker. Tutorial/practical and lab-only IDP processing also fell back to the lecture faculty field.

The generation path now requires the exact component's recorded faculty mapping. A missing mapping returns HTTP 422 before solver start; same-subject matches may be listed as unapproved review candidates but are never selected or persisted automatically. Tutorial and practical mappings no longer inherit the lecture assignment. This change does not infer why a mapping is missing: workload limits, section limits, eligibility/availability, and an omitted source assignment remain separate owner/data questions. Room-pending class coverage remains available when required staff mappings are explicit.

Regression coverage extends `test_wizard_requires_exact_ltp_component_faculty_mapping` to the fully recorded, all-missing, and lecture-only cases. The isolated P00/C0 integrity file passed 14/14; the isolated synthetic P08 full44 route passed 4/4 after this change and read back 1,742/1,742 periods across all 44 fixture sections. These results do not authorize live faculty assignments.
