# ADR P11: Durable substitute offers and provider outbox

- **Status:** Proposed for review; implementation exists behind a new Alembic revision.
- **Date:** 2026-11-18
- **Scope:** Substitute request, response, cascade, and notification lifecycle.

## Context

Substitute requests were held in a process-wide dictionary. A restart lost pending state, the projection could mix tenants, and provider timeouts did not distinguish “not sent” from “sent but acknowledgement lost.” The `/absence` endpoint also returned invented candidates and workload values rather than timetable evidence. Callback handling could mutate the schedule in the request path.

## Decision

Persist each offer in `substitute_offers` and every outbound message intent in `substitute_offer_outbox`. Both tables are institution-scoped, protected by row-level security, and retained as audit history. Composite tenant foreign keys bind versions, sessions, faculty, parent offers, and outbox rows to the offer institution. The offer records an immutable timetable source snapshot, OCC token, expiry, recipient, candidate queue, idempotency key, and decision evidence.

Callback tokens are derived with a dedicated versioned HMAC keyring. A token binds the key ID, opaque offer ID, random nonce, tenant, registered recipient, timetable version, entry, candidate, and expiry. Only the keyed token digest is stored. The raw callback token is passed to the notification provider when it sends the offer; it is not returned by the API, written to the database, or retained in process memory. Old verification keys must remain available until their offers expire. Missing/invalid key configuration fails closed.

Offer and outbox rows commit before any provider call. Celery performs sends using a lease and records provider outcomes. A provider timeout after sending begins is `AMBIGUOUS`, not an automatic retry; only an administrator who confirms non-delivery and records a reason can authorize another attempt. A worker lease that expires before sending can be retried, while a lease expiring after sending begins remains ambiguous.

The public WAHA callback boundary remains public only because it verifies `X-Webhook-Hmac` against the configured secret and exact request body. A callback token and sender are verified, then the callback intent is committed before a Celery task is enqueued. The worker applies accept/reject under a tenant row lock, rechecks the source snapshot/OCC token, and persists the schedule mutation and outcome atomically. Rejection cascades create a child offer linked to its parent with a new outbox row.

Coordinator and admin roles may find candidates, inspect schedules, create offers, or dispatch a schedule. Admin/institution-admin roles control the WhatsApp gateway and run test sends. Active offers and dispatch status come from tenant-scoped tables. The `/absence` endpoint resolves real entries from the selected institution's timetable; it reports unavailable cases rather than fabricating candidate names, workload, scores, or standby staff.

## Consequences

- API responses and the frontend use an offer identifier, never the callback secret.
- Provider credentials and a dedicated HMAC keyring must be configured separately; this migration does not configure or send messages.
- Celery delivery tasks are at-least-once at the queue boundary, but row leases prevent concurrent sends. Ambiguous provider outcomes require human reconciliation to avoid duplicate WhatsApp messages.
- Pending callback work whose broker publish failed remains durable and can be re-enqueued by an administrator. Pending outbox work remains visible and must be re-enqueued if the broker was unavailable.
- Historical offer/outbox rows are not deleted by application code; downgrade refuses when such rows exist.
- Existing legacy in-memory callback handling remains only for pre-migration compatibility and is not used by new offer creation or operational projections.

## Verification boundary

Schema and workflow acceptance must run against a disposable PostgreSQL clone with synthetic tenant data, a mocked notification gateway, and no provider credentials. Do not apply the migration to the live database as part of this ADR. Browser settings code fetches the protected QR image through `authenticatedFetch` and a temporary object URL.
