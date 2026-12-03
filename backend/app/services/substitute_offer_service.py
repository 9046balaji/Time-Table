"""Durable tenant-scoped substitute offers, callback tokens and send outbox."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.tenant_context import current_institution_id, reset_current_institution_id, set_current_institution_id
from app.models.substitute_offer import SubstituteOffer, SubstituteOfferOutbox


class RetryableSubstituteResponseError(RuntimeError):
    """The persisted callback can be safely retried after a transient SQL conflict."""


def is_retryable_transaction_error(exc: BaseException) -> bool:
    """Recognize transient transaction failures and version-lock wait timeouts."""
    from app.services.advisory_lock_manager import RetryableVersionLockTimeout

    pending = [exc]
    seen: set[int] = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, RetryableVersionLockTimeout):
            return True
        for name in ("sqlstate", "pgcode"):
            if getattr(current, name, None) in {"40P01", "40001"}:
                return True
        orig = getattr(current, "orig", None)
        cause = getattr(current, "__cause__", None)
        context = getattr(current, "__context__", None)
        pending.extend(item for item in (orig, cause, context) if item is not None)
    return False


def _keyring() -> Tuple[str, Dict[str, bytes]]:
    raw_keys = settings.SUBSTITUTE_OFFER_HMAC_KEYS or {}
    active_id = (settings.SUBSTITUTE_OFFER_HMAC_ACTIVE_KEY_ID or "").strip().upper()
    if not active_id:
        raise RuntimeError("Durable substitute offers are disabled: configure the active HMAC key ID and keyring.")
    keys: Dict[str, bytes] = {}
    for key_id, raw in raw_keys.items():
        raw_id = (key_id if isinstance(key_id, str) else str(key_id)).strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", raw_id):
            raise RuntimeError("Substitute offer key IDs must contain only letters, digits, underscore, or hyphen.")
        canonical_id = raw_id.upper()
        if canonical_id in keys:
            raise RuntimeError("Substitute offer key IDs must be unique regardless of letter case.")
        key = (raw if isinstance(raw, str) else str(raw)).encode("utf-8")
        if len(key) < 32:
            raise RuntimeError(f"Substitute offer HMAC key {canonical_id!r} must be at least 32 bytes.")
        keys[canonical_id] = key
    if active_id not in keys:
        raise RuntimeError("Durable substitute offers are disabled: configure the active HMAC key ID and keyring.")
    return active_id, keys


def _phone_key(value: Optional[str]) -> str:
    digits = re.sub(r"\D", "", value or "")
    return f"91{digits}" if len(digits) == 10 else digits


def _offer_idempotency_key(value: Optional[str], *, institution_id: int, version_id: int,
                           entry_id: int, source_version_token: int, candidate_faculty_id: int,
                           recipient_phone: str) -> str:
    """Resolve a stable key without silently collapsing distinct caller keys."""
    if value is None:
        stable = (f"{institution_id}:{version_id}:{entry_id}:{source_version_token}:"
                  f"{candidate_faculty_id}:{_phone_key(recipient_phone)}")
        return "auto-" + hashlib.sha256(stable.encode("utf-8")).hexdigest()[:59]
    key = value.strip()
    if not key:
        raise ValueError("A supplied substitute offer idempotency key cannot be blank.")
    if len(key) > 128:
        raise ValueError("A supplied substitute offer idempotency key cannot exceed 128 characters.")
    return key


def _signed_claims(offer: SubstituteOffer) -> bytes:
    expires_at = offer.expires_at
    expires_at = expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at.astimezone(timezone.utc)
    claims = {
        "v": 1,
        "kid": offer.token_key_id,
        "tenant": int(offer.institution_id),
        "offer": int(offer.id),
        "nonce": offer.token_nonce,
        "recipient": _phone_key(offer.recipient_phone),
        "version": int(offer.version_id),
        "entry": int(offer.timetable_entry_id),
        "candidate": int(offer.candidate_faculty_id),
        "expires": expires_at.isoformat(),
    }
    return json.dumps(claims, sort_keys=True, separators=(",", ":")).encode("utf-8")


def issue_callback_token(offer: SubstituteOffer) -> str:
    _, keys = _keyring()
    key_id = str(offer.token_key_id).strip().upper()
    key = keys.get(key_id)
    if key is None:
        raise RuntimeError("The HMAC key for this pending offer is unavailable; retain old keys until offers expire.")
    signature = hmac.new(key, b"vfstr-substitute-offer:v1:" + _signed_claims(offer), hashlib.sha256).hexdigest().upper()
    return f"V1.{key_id}.{offer.institution_id}.{offer.id}.{offer.token_nonce.upper()}.{signature}"


def _stored_token_digest(token: str, key: bytes) -> str:
    return hmac.new(key, b"vfstr-substitute-offer-storage:v1:" + token.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_callback_token(token: str, offer: SubstituteOffer) -> bool:
    try:
        parts = token.split(".")
        if len(parts) != 6 or parts[0].lower() != "v1":
            return False
        _, raw_key_id, tenant, offer_id, nonce, signature = parts
        key_id = raw_key_id.upper()
        if (key_id != offer.token_key_id.upper() or int(tenant) != int(offer.institution_id)
                or int(offer_id) != int(offer.id) or not hmac.compare_digest(nonce.upper(), offer.token_nonce.upper())):
            return False
        _, keys = _keyring()
        key = keys.get(key_id)
        if key is None:
            return False
        expected = hmac.new(key, b"vfstr-substitute-offer:v1:" + _signed_claims(offer), hashlib.sha256).hexdigest()
        actual_digest = _stored_token_digest(token.upper(), key)
        return hmac.compare_digest(expected.upper(), signature.upper()) and hmac.compare_digest(actual_digest, offer.token_digest)
    except (RuntimeError, TypeError, ValueError, AttributeError):
        return False


def parse_token_locator(token: str) -> Tuple[int, int]:
    parts = token.split(".")
    if len(parts) != 6 or parts[0].lower() != "v1":
        raise ValueError("No matching pending substitute offer was found.")
    try:
        tenant_id, offer_id = int(parts[2]), int(parts[3])
    except (TypeError, ValueError) as exc:
        raise ValueError("No matching pending substitute offer was found.") from exc
    if tenant_id < 1 or offer_id < 1:
        raise ValueError("No matching pending substitute offer was found.")
    return tenant_id, offer_id


def token_storage_digest(token: str, key_id: str) -> str:
    _, keys = _keyring()
    key = keys.get(key_id.strip().upper())
    if key is None:
        raise RuntimeError("The active substitute offer HMAC key is unavailable.")
    return _stored_token_digest(token, key)


async def create_offer(
    db: AsyncSession,
    *,
    institution_id: int,
    version_id: int,
    entry_id: int,
    session_id: int,
    original_faculty_id: Optional[int],
    candidate_faculty_id: int,
    recipient_phone: str,
    original_faculty_name: Optional[str],
    candidate_name: str,
    reason: str,
    slot_snapshot: Dict[str, Any],
    candidate_queue: list[dict[str, Any]],
    source_version_token: int,
    source_snapshot_sha256: str,
    idempotency_key: Optional[str] = None,
    parent_offer_id: Optional[int] = None,
) -> Tuple[SubstituteOffer, SubstituteOfferOutbox, str]:
    """Persist an immutable offer and its outbound intent before network I/O."""
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("A verified tenant is required to create a substitute offer.")
    if type(source_version_token) is not int or source_version_token < 1:
        raise ValueError("A positive source OCC token is required to create a substitute offer.")
    phone = (recipient_phone or "").strip()
    if len(_phone_key(phone)) < 10:
        raise ValueError("A verified recipient phone is required to create a substitute offer.")
    active_id, keys = _keyring()
    resolved_idempotency = _offer_idempotency_key(
        idempotency_key,
        institution_id=institution_id,
        version_id=version_id,
        entry_id=entry_id,
        source_version_token=source_version_token,
        candidate_faculty_id=candidate_faculty_id,
        recipient_phone=phone,
    )
    existing = (await db.execute(select(SubstituteOffer).where(
        SubstituteOffer.institution_id == institution_id,
        SubstituteOffer.idempotency_key == resolved_idempotency,
    ).with_for_update())).scalar_one_or_none()
    if existing is not None:
        same_request = (
            int(existing.version_id) == version_id
            and int(existing.timetable_entry_id) == entry_id
            and int(existing.candidate_faculty_id) == candidate_faculty_id
            and hmac.compare_digest(_phone_key(existing.recipient_phone), _phone_key(phone))
            and int(existing.source_version_token) == source_version_token
            and hmac.compare_digest(str(existing.source_snapshot_sha256), source_snapshot_sha256)
        )
        if not same_request:
            raise ValueError("Idempotency key was already used for a different substitute offer.")
        outbox = (await db.execute(select(SubstituteOfferOutbox).where(
            SubstituteOfferOutbox.institution_id == institution_id,
            SubstituteOfferOutbox.offer_id == existing.id,
            SubstituteOfferOutbox.message_kind == "OFFER",
        ).order_by(SubstituteOfferOutbox.id.asc()).limit(1))).scalar_one()
        return existing, outbox, issue_callback_token(existing)
    nonce = secrets.token_hex(32).upper()
    offer = SubstituteOffer(
        institution_id=institution_id,
        version_id=version_id,
        timetable_entry_id=entry_id,
        session_id=session_id,
        original_faculty_id=original_faculty_id,
        candidate_faculty_id=candidate_faculty_id,
        recipient_phone=phone,
        original_faculty_name=original_faculty_name,
        candidate_name=candidate_name,
        reason=reason[:2000],
        slot_snapshot=slot_snapshot,
        candidate_queue=candidate_queue,
        parent_offer_id=parent_offer_id,
        source_version_token=source_version_token,
        source_snapshot_sha256=source_snapshot_sha256,
        status="PENDING_SEND",
        token_key_id=active_id,
        token_nonce=nonce,
        token_digest="0" * 64,
        idempotency_key=resolved_idempotency,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=settings.SUBSTITUTE_OFFER_TTL_SECONDS),
    )
    db.add(offer)
    await db.flush()
    token = issue_callback_token(offer)
    offer.token_digest = _stored_token_digest(token, keys[active_id])
    outbox = SubstituteOfferOutbox(
        institution_id=institution_id,
        offer_id=int(offer.id),
        message_kind="OFFER",
        status="PENDING",
        attempts=0,
        idempotency_key=f"offer:{offer.id}:send:1",
    )
    db.add(outbox)
    await db.flush()
    return offer, outbox, token


async def find_offer_for_callback(db: AsyncSession, token: str) -> Tuple[SubstituteOffer, Any]:
    """Resolve a signed token to a row under its verified tenant RLS context."""
    institution_id, offer_id = parse_token_locator(token)
    current = db.info.get("institution_id") or current_institution_id()
    if current not in (None, institution_id):
        raise ValueError("No matching pending substitute offer was found.")
    db.info["institution_id"] = institution_id
    context_token = set_current_institution_id(institution_id)
    try:
        result = await db.execute(
            select(SubstituteOffer).where(
                SubstituteOffer.institution_id == institution_id,
                SubstituteOffer.id == offer_id,
            ).with_for_update()
        )
        offer = result.scalar_one_or_none()
        if offer is None or not verify_callback_token(token, offer):
            raise ValueError("No matching pending substitute offer was found.")
        return offer, context_token
    except Exception:
        reset_current_institution_id(context_token)
        raise


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


async def queue_callback_response(
    db: AsyncSession, *, token: str, sender_phone: str, action: str
) -> Dict[str, Any]:
    """Verify provider reply and persist only its intent/evidence before task enqueue."""
    if action not in {"ACCEPT", "REJECT"}:
        raise ValueError("Unrecognized WhatsApp response action")
    offer, context_token = await find_offer_for_callback(db, token)
    try:
        sender = _phone_key(sender_phone)
        if not sender or not hmac.compare_digest(sender, _phone_key(offer.recipient_phone)):
            return {"status": "NOT_FOUND", "message": "The sender is not the recipient of this offer."}
        _, keyring = _keyring()
        key = keyring.get(str(offer.token_key_id).strip().upper())
        if key is None:
            return {"status": "NOT_FOUND", "message": "No matching pending substitute offer was found."}
        response_digest = hmac.new(
            key,
            b"vfstr-substitute-response:v1:" + f"{token.upper()}|{sender}|{action}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        now = datetime.now(timezone.utc)
        offer_status = str(offer.status)
        if _as_utc(offer.expires_at) <= now and offer_status not in {"ACCEPTED", "REJECTED", "CASCADED"}:
            offer.status = "EXPIRED"
            await db.commit()
            return {"status": "EXPIRED", "offer_id": int(offer.id)}
        resp_action = getattr(offer, "response_action", None)
        if resp_action is not None:
            if resp_action == action and getattr(offer, "response_sender", None) == sender:
                return {"status": "ALREADY_QUEUED" if offer_status == "RESPONSE_QUEUED" else "ALREADY_PROCESSED",
                        "offer_id": int(offer.id), "current_status": offer_status}
            return {"status": "ALREADY_PROCESSED", "offer_id": int(offer.id), "current_status": offer_status}
        if offer_status not in {"PENDING", "PENDING_SEND", "SEND_AMBIGUOUS"}:
            return {"status": "ALREADY_PROCESSED", "offer_id": int(offer.id), "current_status": offer_status}
        offer.response_action = action
        offer.response_sender = sender
        offer.response_digest = response_digest
        offer.response_received_at = now
        offer.status = "RESPONSE_QUEUED"
        institution_id, offer_id = int(offer.institution_id), int(offer.id)
        await db.commit()
        return {"status": "RESPONSE_QUEUED", "offer_id": offer_id, "institution_id": institution_id}
    finally:
        from app.core.tenant_context import reset_current_institution_id
        reset_current_institution_id(context_token)


async def list_offers(db: AsyncSession, institution_id: int, *, active_only: bool = True) -> list[SubstituteOffer]:
    stmt = select(SubstituteOffer).where(SubstituteOffer.institution_id == institution_id)
    if active_only:
        stmt = stmt.where(SubstituteOffer.status.in_(("PENDING_SEND", "PENDING", "RESPONSE_QUEUED", "PROCESSING", "SEND_AMBIGUOUS", "RESPONSE_FAILED")))
    stmt = stmt.order_by(SubstituteOffer.created_at.desc(), SubstituteOffer.id.desc()).limit(200)
    return list((await db.execute(stmt)).scalars().all())


async def create_send_outbox(db: AsyncSession, offer: SubstituteOffer, kind: str, sequence: int) -> SubstituteOfferOutbox:
    row = SubstituteOfferOutbox(
        institution_id=offer.institution_id,
        offer_id=offer.id,
        message_kind=kind,
        status="PENDING",
        attempts=0,
        idempotency_key=f"offer:{offer.id}:{kind.lower()}:{sequence}",
    )
    db.add(row)
    await db.flush()
    return row


async def deliver_outbox(db: AsyncSession, institution_id: int, outbox_id: int) -> Dict[str, Any]:
    """Claim, send and record an outbox row. A send without provider ACK is ambiguous."""
    now = datetime.now(timezone.utc)
    row = (await db.execute(
        select(SubstituteOfferOutbox).where(
            SubstituteOfferOutbox.institution_id == institution_id,
            SubstituteOfferOutbox.id == outbox_id,
        ).with_for_update()
    )).scalar_one_or_none()
    if row is None:
        raise ValueError("Substitute offer delivery intent was not found.")
    row_status = str(row.status)
    if row_status in {"CLAIMED", "SENDING"} and row.lease_expires_at is not None and _as_utc(row.lease_expires_at) <= now:
        if row_status == "SENDING":
            row.status = "AMBIGUOUS"
            row.last_error = "Worker lease expired after provider send began; delivery outcome is unknown."
            if row.message_kind == "OFFER":
                offer = (await db.execute(select(SubstituteOffer).where(
                    SubstituteOffer.institution_id == institution_id,
                    SubstituteOffer.id == row.offer_id,
                ).with_for_update())).scalar_one()
                offer.status = "SEND_AMBIGUOUS"
        else:
            row.status = "RETRY"
            row.next_attempt_at = now
        row.lease_token = None
        row.lease_expires_at = None
        await db.commit()
        row_status = str(row.status)
    if row_status not in {"PENDING", "RETRY"}:
        return {"status": row_status, "outbox_id": row.id, "message_id": row.provider_message_id}
    if row.next_attempt_at and _as_utc(row.next_attempt_at) > now:
        return {"status": row_status, "outbox_id": row.id, "retry_at": row.next_attempt_at.isoformat()}
    row.status = "CLAIMED"
    row.attempts = int(row.attempts or 0) + 1
    claim_token = secrets.token_hex(32)
    row.lease_token = claim_token
    row.lease_expires_at = now + timedelta(seconds=90)
    await db.commit()

    row = (await db.execute(select(SubstituteOfferOutbox).where(
        SubstituteOfferOutbox.institution_id == institution_id,
        SubstituteOfferOutbox.id == outbox_id,
        SubstituteOfferOutbox.status == "CLAIMED",
        SubstituteOfferOutbox.lease_token == claim_token,
    ).with_for_update())).scalar_one_or_none()
    if row is None:
        return {"status": "CLAIM_LOST", "outbox_id": outbox_id}
    offer = (await db.execute(select(SubstituteOffer).where(
        SubstituteOffer.institution_id == institution_id,
        SubstituteOffer.id == row.offer_id,
    ).with_for_update())).scalar_one()
    if str(row.message_kind) == "OFFER" and _as_utc(offer.expires_at) <= datetime.now(timezone.utc):
        # A delayed/retried queue item must never create a fresh offer after
        # the callback window has closed. Persist terminal state before return.
        offer.status = "EXPIRED"
        offer.decided_at = offer.decided_at or datetime.now(timezone.utc)
        row.status = "DEAD"
        row.last_error = "Offer expired before provider delivery."
        row.completed_at = datetime.now(timezone.utc)
        row.lease_token = None
        row.lease_expires_at = None
        await db.commit()
        return {"status": str(row.status), "outbox_id": row.id, "offer_status": str(offer.status)}
    row.status = "SENDING"
    row.started_at = now
    await db.commit()

    try:
        from app.services.whatsapp_gateway_settings import get_tenant_notification_gateway
        gateway = await get_tenant_notification_gateway(db, institution_id)
        if row.message_kind == "OFFER":
            token = issue_callback_token(offer)
            result = await gateway.send_substitute_request(
                to_phone=offer.recipient_phone,
                faculty_name=offer.candidate_name,
                slot_info=dict(offer.slot_snapshot or {}),
                callback_token=token,
            )
        elif row.message_kind == "CONFIRMATION":
            result = await gateway.send_dispatch_confirmation(
                to_phone=offer.recipient_phone,
                faculty_name=offer.candidate_name,
                slot_info=dict(offer.slot_snapshot or {}),
            )
        else:
            result = await gateway.send_rejection_notice(
                to_phone=offer.recipient_phone,
                faculty_name=offer.candidate_name,
                slot_info=dict(offer.slot_snapshot or {}),
            )
    except Exception as exc:
        result = {"status": "DELIVERY_UNCERTAIN", "error": type(exc).__name__}

    row = (await db.execute(select(SubstituteOfferOutbox).where(
        SubstituteOfferOutbox.institution_id == institution_id,
        SubstituteOfferOutbox.id == outbox_id,
        SubstituteOfferOutbox.lease_token == claim_token,
        SubstituteOfferOutbox.status == "SENDING",
    ).with_for_update())).scalar_one_or_none()
    if row is None:
        await db.rollback()
        return {"status": "LEASE_LOST_AFTER_SEND", "outbox_id": outbox_id}
    delivery_status = str(result.get("status") or "")
    simulated = delivery_status in {"DISPATCHED_SIMULATED", "SIMULATED"}
    success = delivery_status in {"DISPATCHED_WAHA", "DELIVERED"}
    if simulated:
        # Console mode records a local preview only. There is no provider
        # delivery and no recipient reply path, so close the outbox as dead
        # and the offer as cancelled rather than exposing it as actionable.
        row.status = "DEAD"
        row.last_error = "Console gateway simulated this message; no WhatsApp delivery occurred."
        row.completed_at = datetime.now(timezone.utc)
        if row.message_kind == "OFFER" and str(offer.status) == "PENDING_SEND":
            offer.status = "CANCELLED"
    elif success:
        row.status = "COMPLETED"
        row.provider_message_id = str(result.get("message_id") or "")[:255] or None
        row.completed_at = datetime.now(timezone.utc)
        row.last_error = None
        if row.message_kind == "OFFER" and str(offer.status) == "PENDING_SEND":
            offer.status = "PENDING"
    else:
        # WAHA timeout/unreachable responses cannot prove that the remote side
        # did not accept the request, so automatic retry could send a duplicate.
        row.status = "AMBIGUOUS"
        row.last_error = str(result.get("error") or result.get("status") or "Provider did not confirm delivery")[:2000]
        if row.message_kind == "OFFER":
            offer.status = "SEND_AMBIGUOUS"
    row.lease_token = None
    row.lease_expires_at = None
    await db.commit()
    return {
        "status": str(row.status),
        "outbox_id": row.id,
        "message_id": row.provider_message_id,
        "attempts": row.attempts,
        "error": row.last_error,
        "provider_status": delivery_status,
    }


async def authorize_retry(db: AsyncSession, institution_id: int, outbox_id: int, *, confirmed_not_delivered: bool, reason: str) -> SubstituteOfferOutbox:
    """Only an explicit operator reconciliation may retry an ambiguous provider send."""
    if not confirmed_not_delivered or len((reason or "").strip()) < 8:
        raise ValueError("Retry requires confirmation that the provider did not deliver and an audit reason.")
    row = (await db.execute(select(SubstituteOfferOutbox).where(
        SubstituteOfferOutbox.institution_id == institution_id,
        SubstituteOfferOutbox.id == outbox_id,
    ).with_for_update())).scalar_one_or_none()
    if row is None:
        raise ValueError("Substitute offer delivery intent was not found.")
    if str(row.status) != "AMBIGUOUS":
        raise ValueError("Only an ambiguous provider delivery can be reconciled for retry.")
    offer = (await db.execute(select(SubstituteOffer).where(
        SubstituteOffer.institution_id == institution_id,
        SubstituteOffer.id == row.offer_id,
    ).with_for_update())).scalar_one()
    if _as_utc(offer.expires_at) <= datetime.now(timezone.utc):
        offer.status = "EXPIRED"
        row.status = "DEAD"
        row.last_error = "Offer expired before operator-authorized retry."
        row.completed_at = datetime.now(timezone.utc)
        row.lease_token = None
        row.lease_expires_at = None
        await db.commit()
        raise ValueError("Expired substitute offers cannot be retried.")
    row.status = "RETRY"
    row.last_error = f"Operator-confirmed not delivered: {reason.strip()[:1800]}"
    row.next_attempt_at = datetime.now(timezone.utc)
    if row.message_kind == "OFFER":
        offer.status = "PENDING_SEND"
    await db.commit()
    return row
