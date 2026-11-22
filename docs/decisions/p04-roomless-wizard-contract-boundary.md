# P04 decision note: roomless wizard placement contract and canonical sessions

- **Date:** 2026-11-18
- **Phase:** P04 — Session/wizard binding
- **Disposition:** A separate roomless class-placement sidecar is implemented for provisional class-coverage drafts. Canonical `TeachingSession` wiring remains unavailable and legacy integration remains fail-closed.

## Inspection

The current P04 adapter requires explicit entity, calendar, component, venue, faculty-role, and recurrence bindings. It expands one teaching session to one legacy row per occupied period and participating section. Readback verifies those expanded rows against the immutable snapshot and links persisted row IDs.

The roomless class-coverage path deliberately removes room assignments from its persisted draft. The current `TeachingSession` contract requires `venue_id`, and its bridge projection requires a legacy `room_id`. Provisional class-coverage candidates also deliberately omit faculty assignment; `TeachingSession` requires one or more faculty IDs with explicit roles. Creating virtual-room IDs or guessed faculty/roles here would write invented bindings into an authoritative-looking canonical snapshot. The route does carry the persisted section-subject source ID, component kind, time-slot ID and exact section/subject identities for source-backed rows, so it can bind class placements without inventing those facts. Recurrence/calendar semantics remain unavailable and are not asserted.

## Change

The P04 wizard-session diagnostic still reports the roomless venue and missing faculty-role blockers for canonical `TeachingSession` integration. Separately, `roomless_class_placement_contract.py` defines a strict `roomless-class-placement/1` typed envelope. It records one placement per persisted row and binds the row ID, tenant, section, subject, source `SectionSubject` ID, L/T/P component kind and legacy time-slot/day/period identity. It explicitly marks physical room assignment `OUT_OF_SCOPE`, staffing `UNVERIFIED`, and `publishable=false`; its schema has no venue or faculty fields. The SHA-256 binds the placement list against accidental drift; it is not a signature or approval.

The wizard builds this sidecar after row flush and stores it under `TimetableVersion.constraint_config_snapshot.roomless_class_placement_snapshot_v1`, an existing JSON field. The read service verifies the digest and exact row count/identity/period parity before returning it as `VERIFIED_ROOMLESS_CLASS_ONLY`. This needs no migration and leaves `session_contract_snapshot` NULL and `session_contract_status=UNAVAILABLE_LEGACY`. Missing source identity, a physical room/faculty binding, or mismatch fails closed. It does not independently establish academic approval, staffing, recurrence dates, or demand completeness; those remain separate gates.

## Verification

`backend/tests/test_p04_wizard_session_contract_diagnostic.py` asserts the canonical-session unavailable status and blockers. `backend/tests/test_roomless_class_placement_contract.py` covers digest/row parity and fail-closed identity, room, staffing, and tampering cases. The existing synthetic wizard persistence test now checks the sidecar after commit and verifies it through `TimetableService` readback. No live database, Docker, Laya, or room assignment is used.

## Requirements before canonical wizard integration

To safely build a complete canonical `TeachingSession`, the project still needs approved faculty identity/roles for staffed generation, an explicit nonphysical resource model, and semester/calendar recurrence bounds. The class-only sidecar is intentionally not a substitute and does not change the canonical read status.
