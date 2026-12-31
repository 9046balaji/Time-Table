# Incident runbooks

Record UTC onset, affected scope, correlation identifiers, recent changes and the last known good revision. Use read-only diagnostics first. Only the authorized service owner performs recovery. Page the incident lead immediately for critical events. Escalate other incidents if the first recovery fails or impact spreads.

See [probe commands](deployment.md#start-and-observe) and [job operations](apis.md). Keep personal data, credentials and raw workbooks out of incident notes.

## Backend unavailable

**Critical** — Requests fail across users. Escalate to the API owner.

1. Compare /health with /ready and inspect the first startup error. If only ingress fails, check upstream routing.
2. Restore the last compatible backend image for a startup regression. Route schema errors to the migration owner.
3. Verify recovery. Readiness and an authenticated read succeed.

## PostgreSQL unavailable

**Critical** — Reads and saves time out. Escalate to the database owner.

1. Check storage, connection limits and pool waits. Compare a direct approved read with a pooled read.
2. Stop write retries. Have the database owner restore connectivity or invoke approved failover after fencing the old writer.
3. Verify recovery. One writer is authoritative and tenant reads return the expected active version.

## Tenant isolation failure

**Critical** — Another institution's data appears. Escalate to the security owner.

1. Stop the affected workflow immediately. Preserve restricted request IDs and identify the first incorrect response without copying records.
2. Contain the route, revoke affected sessions and investigate cache scope and transaction context with security.
3. Verify recovery. Two distinct tenants pass positive and negative reads and writes under restricted roles. Security authorizes reopening.

## Authentication and Redis failure

**Critical** — Valid accounts receive widespread denials or 503 responses. Escalate to the identity owner.

1. Compare one affected membership with broker and revocation store health. Distinguish expiry from dependency failure.
2. Restore approved connectivity. Preserve revocation keys and keep authentication closed until the store is trustworthy.
3. Verify recovery. A fresh login succeeds and a revoked session fails.

## Failed migration

**Critical** — Startup reports missing tables or columns. Escalate to the database owner.

1. Compare the database revision with the planned migration. Identify the last successful transaction and capture the first failing statement privately.
2. Keep writers paused. Reproduce on a restored copy. Apply a reviewed forward fix or recover the backup.
3. Verify recovery. Expected revision, schema probes and tenant checks pass.

## Failed deployment

**Critical** — Errors rise immediately after promotion. Escalate to the release owner.

1. Compare deployed digests, environment keys and schema compatibility with the prior release.
2. Stop rollout and follow the [rollback decision](recovery.md#roll-back-a-release).
3. Verify recovery. Readiness, sign-in and the affected workflow return to baseline.

## Database restoration

**Critical** — Data loss or corruption makes current state unsafe. Escalate to the database owner.

1. Fence writes and determine the last known valid recovery point. Check archive checksum and role availability.
2. Follow the [restore rehearsal](recovery.md) on a separate target. Obtain explicit approval for any data loss.
3. Verify recovery. Reconcile later writes and confirm version, isolation and recovery time before cutover.

## Stuck generation

**High** — Progress stops before a terminal result. Escalate to the scheduler owner.

1. Read the existing job and run status. Compare last progress with worker health and queue age.
2. For `SUBMITTED_WAITING_FOR_WORKER` check queue consumption. For `RETRY_SCHEDULED` check the next dispatch time. For `RETRY_EXHAUSTED` escalate to the dispatch owner. If running beyond the approved budget, request cancellation and await a terminal state before retrying.
3. Verify recovery. Only one intended result exists and status matches the persisted version.

## Incomplete timetable

**High** — Required classes or rooms are missing. Escalate to the academic owner.

1. Compare section demand with assigned periods. Trace the first deficit to locks, eligible rooms and consecutive slots.
2. Keep the draft unpublished. Correct approved inputs with the coordinator and regenerate.
3. Verify recovery. Coverage matches demand and independent validation accepts the version.

## Celery worker failure

**High** — Queued jobs accumulate. Escalate to the worker owner.

1. Check /ready/jobs and confirm worker subscriptions to celery, solver and notifications. Compare broker connectivity with process health.
2. Restore the affected worker under change control. Reconcile active tasks before replay.
3. Verify recovery. Queue age falls and a synthetic task reaches a single terminal result.

## Laya unavailable

**High** — Suggestions fail or use fallback. Escalate to the inference owner.

1. Inspect the recorded fallback reason and selected inference profile. Separate optional inference from core scheduling.
2. Use manual review where supported. Leave both protected services untouched.
3. Verify recovery. The operator confirms safe review or the service owner verifies recovery on an approved sample.

## Frontend data missing

**High** — Pages load without expected records. Escalate to the frontend owner.

1. Compare the network response status, selected version and current membership. Check for a recent account switch.
2. Correct filters or sign in again. Escalate an unexpected foreign response immediately as an isolation incident.
3. Verify recovery. The intended rows appear after reload and prior-session data stays absent.

## Workbook import failure

**High** — Rows are rejected or remain unchanged. Escalate to the data owner.

1. Check the file type, size, reported row, scope and self-service lock. Determine whether any rows persisted.
2. Correct a copy or request an authorized unlock. Reconcile saved rows before retrying.
3. Verify recovery. Reopen affected records and compare accepted and rejected counts with the source.

## Concurrent modification

**Medium** — A save returns a conflict. Escalate to the domain owner.

1. Compare the submitted revision with the current calendar or approved record. Identify intervening edits.
2. Reload and merge changes with the owner. Submit once against the current revision.
3. Verify recovery. Both intended changes survive independent read-back.

## Export failure

**Medium** — A file is missing, empty or out of date. Escalate to the reporting owner.

1. Confirm version, filters, permissions and whether the source schedule contains entries.
2. Regenerate the authorized export. Restrict any incorrectly scoped file and notify security.
3. Verify recovery. Open the result and compare a sample day and room with the released timetable.

## Documentation build failure

**Low** — A page fails to build or a link breaks. Escalate to the documentation owner.

1. Read the first failed gate and compare the source page with navigation and generated files.
2. Run [documentation checks](developer-guide.md#maintain-the-handbook) in the locked environment. Keep the previous site available.
3. Verify recovery. A clean build passes and the page opens from navigation.
