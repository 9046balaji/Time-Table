# Empty schedule validation evidence

Date: 2026-11-15

An absent timetable previously produced PASS for 14 hard and 12 soft checks because no entries could violate them. This made a rejected generation appear compliant in its post-persistence report.

Decision: when no entries are supplied to the satisfaction matrix, all schedule-dependent criteria return NOT_EVALUATED. HC-04 retains its ledger-backed missing-demand failure, or NOT_EVALUATED if no ledger exists. No hard constraint or institutional policy changes. Existing nonempty schedule evaluation is unchanged.

Acceptance: an empty matrix cannot be valid or report any schedule checks passed; missing mandatory demand remains a counted HC-04 failure. Two negative regressions cover both missing and supplied ledgers.

Limit: this correction does not establish complete coverage of every hard constraint on nonempty schedules. The matrix still requires further review for placeholder or incomplete rule implementations.
