# Reversible availability batches

Date: 2026-11-05. Status: implementation in verification.

Bulk changes are limited to existing lifecycle fields: venue availability, section active status and combined-cohort active status. Faculty and courses have no archive flag; do not fake archival by changing workload or deleting them.

Every batch requires a reason and a revision for every record. The service locks IDs in ascending order, verifies every revision before assigning any value, then commits one transaction including audit records. A failed precondition writes nothing. The response contains inverse changes with the post-commit revisions. Undo submits those inverse changes through the same endpoint, so intervening edits cannot be silently overwritten. Undo is available for the last batch retained by the current UI session, not a promise of unrestricted historical rollback.
