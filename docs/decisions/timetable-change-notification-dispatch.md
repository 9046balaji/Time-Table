# ADR: Targeted notifications for saved timetable changes

- **Status:** Accepted
- **Date:** 2026-11-05
- **Decision owners:** Timetable application maintainers

## Context

Manual slot edits need an explicit follow-up action that sends the updated timetable only to the affected section and instructors. The previous PDF dispatch endpoint accepted client-supplied snapshots, could fabricate a room change when a snapshot was missing, and did not retain a reliable link between a saved edit and its notification.

## Decision

When `/api/v1/timetable/update-slot` saves a real change, it captures the before and after entry snapshots under the timetable version lock and stores them as a `TimetableChangeSet` with `PENDING` status. The schedule UI exposes a separate **Send notification** action and can restore the pending action after navigation. A locked dispatch endpoint diffs the persisted snapshots, creates a current version PDF for each changed section and each faculty member in the old or new assignment, sends through the configured WhatsApp gateway, and records per-recipient delivery evidence in the notification audit tables.

Section WhatsApp destinations are configured as WAHA group chat IDs ending in `@g.us`; faculty destinations use the faculty contact field. Missing contacts are recorded as skipped recipients. Change sets transition through `PENDING`, `PROCESSING`, and a terminal status so repeated clicks do not send the same change twice.

## Consequences

- The database needs the `timetable_change_sets` table and `sections.whatsapp_chat_id`; apply the new Alembic migration before using this flow.
- A timetable edit stores one before/after entry pair rather than two complete timetable copies. The affected section and faculty schedules are generated from the saved current version at send time.
- WhatsApp group IDs must be registered from WAHA; a phone number is not treated as a section group destination.
- The explicit send endpoint currently performs the provider calls within the request. Moving delivery to Celery would reduce request latency and is a follow-up if notification volume grows.
- Existing `notification_dispatches` and `notification_recipients` remain the delivery audit source; no duplicate audit subsystem is introduced.

## Alternatives considered

- **Client-submitted full snapshots:** rejected because callers could supply inaccurate snapshots and payloads scale with the full timetable.
- **Send automatically on save:** rejected because the operator asked for a distinct review/confirmation action after the edit is saved.
- **Store a complete timetable snapshot per edit:** rejected because the dispatcher needs only the edited entry pair for blast-radius calculation; final schedule documents are generated from the selected version.
