"""Celery workers for durable substitute callback and notification intents."""
from __future__ import annotations

from datetime import datetime, timezone
import logging

from backend.tasks.celery_app import celery_app
from backend.tasks.worker_runtime import run_worker_async

logger = logging.getLogger(__name__)


async def _deliver(
    institution_id: int,
    offer_id: int,
    message_kind: str,
    outbox_id: int | None = None,
) -> dict:
    from sqlalchemy import select
    from app.core.database import AsyncSessionLocal
    from app.models.substitute_offer import SubstituteOfferOutbox
    from app.services.substitute_offer_service import deliver_outbox

    async with AsyncSessionLocal() as db:
        db.info["institution_id"] = institution_id
        filters = (
            SubstituteOfferOutbox.institution_id == institution_id,
            SubstituteOfferOutbox.offer_id == offer_id,
            SubstituteOfferOutbox.message_kind == message_kind,
        )
        if outbox_id is not None:
            stmt = select(SubstituteOfferOutbox).where(*filters, SubstituteOfferOutbox.id == outbox_id)
            row = (await db.execute(stmt)).scalar_one_or_none()
        else:
            # Legacy Celery messages do not carry an outbox ID. Require one
            # matching row total before checking eligibility: filtering out a
            # completed old row first could redirect its task to a newer row.
            stmt = select(SubstituteOfferOutbox).where(*filters)
            rows = (await db.execute(stmt)).scalars().all()
            if len(rows) > 1:
                return {
                    "status": "AMBIGUOUS_TARGET",
                    "offer_id": offer_id,
                    "message_kind": message_kind,
                    "candidate_count": len(rows),
                }
            row = rows[0] if rows else None
            if row is not None:
                now = datetime.now(timezone.utc)
                retry_at = row.next_attempt_at
                if retry_at is not None and retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                if row.status not in {"PENDING", "RETRY"} or (retry_at is not None and retry_at > now):
                    return {
                        "status": "NOT_ELIGIBLE",
                        "offer_id": offer_id,
                        "message_kind": message_kind,
                        "outbox_id": int(row.id),
                        "outbox_status": row.status,
                    }
        if row is None:
            return {
                "status": "NOT_FOUND",
                "offer_id": offer_id,
                "message_kind": message_kind,
                "outbox_id": outbox_id,
            }
        return await deliver_outbox(db, institution_id, int(row.id))


async def _process_response(institution_id: int, offer_id: int) -> dict:
    from app.core.database import AsyncSessionLocal
    from app.services.substitute_dispatcher import SubstituteDispatcher

    async with AsyncSessionLocal() as db:
        db.info["institution_id"] = institution_id
        return await SubstituteDispatcher.process_durable_offer_response(db, institution_id, offer_id)


@celery_app.task(name="substitute_offer.deliver_outbox", ignore_result=True, acks_late=True, reject_on_worker_lost=True)
def deliver_substitute_offer_outbox(
    institution_id: int,
    offer_id: int,
    message_kind: str,
    outbox_id: int | None = None,
) -> dict:
    if type(institution_id) is not int or institution_id < 1 or type(offer_id) is not int or offer_id < 1:
        raise ValueError("Tenant and offer IDs must be positive integers")
    if message_kind not in {"OFFER", "CONFIRMATION", "REJECTION"}:
        raise ValueError("Unsupported substitute message kind")
    if outbox_id is not None and (type(outbox_id) is not int or outbox_id < 1):
        raise ValueError("Outbox ID must be a positive integer")
    try:
        return run_worker_async(lambda: _deliver(institution_id, offer_id, message_kind, outbox_id))
    except Exception as exc:
        logger.error("Substitute outbox delivery task failed (error_type=%s)", type(exc).__name__)
        raise


@celery_app.task(
    name="substitute_offer.process_response",
    ignore_result=True,
    max_retries=5,
    default_retry_delay=10,
    acks_late=True,
    reject_on_worker_lost=True,
)
def process_substitute_offer_response(institution_id: int, offer_id: int) -> dict:
    if type(institution_id) is not int or institution_id < 1 or type(offer_id) is not int or offer_id < 1:
        raise ValueError("Tenant and offer IDs must be positive integers")
    try:
        return run_worker_async(lambda: _process_response(institution_id, offer_id))
    except Exception as exc:
        logger.error("Substitute callback task failed (error_type=%s)", type(exc).__name__)
        from app.services.substitute_offer_service import (
            RetryableSubstituteResponseError,
            is_retryable_transaction_error,
        )
        if is_retryable_transaction_error(exc) and not isinstance(exc, RetryableSubstituteResponseError):
            raise RetryableSubstituteResponseError(
                "Transient database conflict while processing substitute callback"
            ) from exc
        if isinstance(exc, RetryableSubstituteResponseError):
            retries = int(getattr(process_substitute_offer_response.request, "retries", 0) or 0)
            raise process_substitute_offer_response.retry(exc=exc, countdown=min(60, 2 ** retries))
        raise
