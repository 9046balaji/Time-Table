"""Apply authenticated WAHA message acknowledgements to durable recipients."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import (
    NotificationChannel,
    NotificationDispatch,
    NotificationRecipient,
    NotificationStatus,
    TimetableChangeSet,
)


_ACKS: Dict[int, Tuple[str, NotificationStatus]] = {
    -1: ("ERROR", NotificationStatus.FAILED),
    0: ("PENDING", NotificationStatus.PENDING),
    1: ("SERVER", NotificationStatus.PENDING),
    2: ("DEVICE", NotificationStatus.DELIVERED),
    3: ("READ", NotificationStatus.ACKNOWLEDGED),
    4: ("PLAYED", NotificationStatus.ACKNOWLEDGED),
}
_ACK_CODE_BY_NAME = {name: code for code, (name, _status) in _ACKS.items()}
_ACK_PROGRESS_RANK = {code: (5 if code == -1 else code) for code in _ACKS}
_STATUS_RANK = {
    NotificationStatus.PENDING: -2,
    NotificationStatus.FAILED: 5,
    NotificationStatus.DELIVERED: 2,
    NotificationStatus.ACKNOWLEDGED: 3,
}


def _ack_code(payload: Dict[str, Any]) -> Optional[int]:
    code = payload.get("ack")
    name = str(payload.get("ackName") or "").strip().upper()
    if code is not None and (type(code) is not int or code not in _ACKS):
        return None
    named_code = _ACK_CODE_BY_NAME.get(name) if name else None
    if code is not None and named_code is not None and code != named_code:
        return None
    if code is not None:
        return code
    return named_code


def _rank(recipient: NotificationRecipient, proof: Dict[str, Any]) -> int:
    stored = proof.get("provider_ack_rank")
    if type(stored) is int and 0 <= stored <= 5:
        return stored
    return _STATUS_RANK.get(recipient.status, -2)


async def reconcile_waha_message_ack(
    db: AsyncSession,
    envelope: Dict[str, Any],
) -> Dict[str, Any]:
    """Reconcile one `message.ack` event, rejecting ambiguous ID matches.

    WAHA currently uses one shared configured session for all tenant sends. The
    authenticated provider message ID is therefore used as the external lookup
    key, then every write is constrained by the resolved recipient's tenant ID.
    """
    if str(envelope.get("event") or "").strip().lower() != "message.ack":
        return {"status": "IGNORED", "reason": "Not a message.ack event"}
    if str(envelope.get("session") or "").strip() != os.getenv("WAHA_SESSION", "default"):
        return {"status": "IGNORED", "reason": "Unexpected WAHA session"}

    payload = envelope.get("payload")
    if not isinstance(payload, dict) or payload.get("fromMe") is not True:
        return {"status": "IGNORED", "reason": "ACK is not for an outgoing message"}
    message_id = str(payload.get("id") or "").strip()
    if not message_id or len(message_id) > 255:
        return {"status": "IGNORED", "reason": "Missing or invalid provider message ID"}
    code = _ack_code(payload)
    if code is None:
        return {"status": "IGNORED", "reason": "Missing or inconsistent provider ACK status"}

    # The signed webhook has no institution identity. Match the provider's
    # globally unique message ID exactly; refuse to update if data is ambiguous.
    recipient_query = (
        select(NotificationRecipient)
        .where(
            NotificationRecipient.channel == NotificationChannel.WHATSAPP,
            NotificationRecipient.delivery_proof["message_id"].as_string() == message_id,
            NotificationRecipient.status.in_((
                NotificationStatus.PENDING,
                NotificationStatus.DELIVERED,
                NotificationStatus.ACKNOWLEDGED,
            )),
        )
        .limit(2)
        .with_for_update()
    )
    recipients = (await db.execute(recipient_query)).scalars().all()
    if not recipients:
        return {"status": "IGNORED", "reason": "No pending recipient matched provider message ID"}
    if len(recipients) != 1:
        return {"status": "IGNORED", "reason": "Provider message ID matched multiple recipients"}

    recipient = recipients[0]
    proof = dict(recipient.delivery_proof or {})
    # Provider ERROR is terminal for an unconfirmed send and can follow SERVER
    # or PENDING acknowledgements. It must not, however, overwrite delivery/read
    # proof already recorded on the recipient.
    next_rank = _ACK_PROGRESS_RANK[code]
    if next_rank <= _rank(recipient, proof):
        return {"status": "IGNORED", "reason": "Duplicate or stale provider ACK"}
    if code == -1 and (
        recipient.status != NotificationStatus.PENDING
        or _rank(recipient, proof) >= _ACK_PROGRESS_RANK[2]
    ):
        return {"status": "IGNORED", "reason": "Duplicate or stale provider ACK"}

    now = datetime.now(timezone.utc)
    ack_name, new_status = _ACKS[code]
    old_status = recipient.status
    recipient.status = new_status
    proof.update({
        "provider_ack_rank": next_rank,
        "provider_ack_code": code,
        "provider_ack_name": ack_name,
        "provider_ack_received_at": now.isoformat(),
        "provider_ack_session": str(envelope.get("session")),
    })
    recipient.delivery_proof = proof
    if new_status in (NotificationStatus.DELIVERED, NotificationStatus.ACKNOWLEDGED):
        recipient.sent_at = recipient.sent_at or now
        recipient.error_detail = None
    if new_status == NotificationStatus.ACKNOWLEDGED:
        recipient.acknowledged_at = recipient.acknowledged_at or now
    elif new_status == NotificationStatus.FAILED:
        recipient.error_detail = "WAHA reported an error acknowledgement"
    elif ack_name == "SERVER":
        recipient.error_detail = "WAHA accepted the message; recipient delivery is not yet confirmed"

    dispatch = (
        await db.execute(
            select(NotificationDispatch).where(
                NotificationDispatch.institution_id == recipient.institution_id,
                NotificationDispatch.id == recipient.dispatch_id,
            ).with_for_update()
        )
    ).scalar_one_or_none()
    if dispatch is None:
        # Do not commit an ACK whose audit parent is missing or cross-tenant.
        await db.rollback()
        return {"status": "IGNORED", "reason": "Recipient audit parent is missing"}

    recipient_rows = (
        await db.execute(
            select(NotificationRecipient).where(
                NotificationRecipient.institution_id == recipient.institution_id,
                NotificationRecipient.dispatch_id == recipient.dispatch_id,
            )
        )
    ).scalars().all()
    pending = sum(1 for row in recipient_rows if row.status == NotificationStatus.PENDING)
    delivered = sum(
        1 for row in recipient_rows
        if row.status in (NotificationStatus.DELIVERED, NotificationStatus.ACKNOWLEDGED)
    )
    failed = sum(1 for row in recipient_rows if row.status == NotificationStatus.FAILED)
    simulated = sum(1 for row in recipient_rows if row.status == NotificationStatus.SIMULATED)
    dispatch.delivered_count = delivered
    dispatch.failed_count = failed
    dispatch.dispatch_completed_at = None if pending else now
    metadata = dict(dispatch.metadata_json or {})
    metadata.update({
        "pending_count": pending,
        "acknowledged_count": sum(1 for row in recipient_rows if row.status == NotificationStatus.ACKNOWLEDGED),
        "phase": "DELIVERY_UNCONFIRMED" if pending else "COMPLETED",
    })
    dispatch.metadata_json = metadata

    change_sets = (
        await db.execute(
            select(TimetableChangeSet).where(
                TimetableChangeSet.institution_id == recipient.institution_id,
                TimetableChangeSet.dispatch_id == recipient.dispatch_id,
                TimetableChangeSet.status == "PROCESSING",
            ).limit(2)
        )
    ).scalars().all()
    if len(change_sets) == 1:
        change_set = change_sets[0]
        if pending:
            change_set.status = "PROCESSING"
        elif delivered == len(recipient_rows) and recipient_rows:
            change_set.status = "SENT"
        elif simulated == len(recipient_rows) and recipient_rows:
            change_set.status = "SIMULATED"
        elif delivered or simulated:
            change_set.status = "PARTIAL"
        else:
            change_set.status = "FAILED"
        if change_set.status != "FAILED":
            change_set.error_detail = None
    elif len(change_sets) > 1:
        # A dispatch must not complete multiple change sets implicitly.
        await db.rollback()
        return {"status": "IGNORED", "reason": "Dispatch links to multiple processing change sets"}

    await db.commit()
    return {
        "status": "UPDATED",
        "recipient_id": recipient.id,
        "previous_status": old_status.value if hasattr(old_status, "value") else str(old_status),
        "recipient_status": new_status.value,
        "ack_name": ack_name,
        "pending_count": pending,
    }
