"""Administrative recovery path for durable substitute notification intents."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.substitute import (
    SubstituteOutboxRetryRequest,
    retry_substitute_outbox_delivery,
)


class _Result:
    def __init__(self, row):
        self.row = row

    def scalar_one_or_none(self):
        return self.row


class _DB:
    def __init__(self, row):
        self.row = row
        self.statement = None

    async def execute(self, statement):
        self.statement = statement
        return _Result(self.row)


@pytest.mark.asyncio
async def test_ambiguous_retry_requires_operator_confirmation_and_is_tenant_scoped(monkeypatch):
    row = SimpleNamespace(
        institution_id=14,
        offer_id=81,
        id=92,
        message_kind="OFFER",
        status="AMBIGUOUS",
    )
    db = _DB(row)
    authorization = {}
    enqueued = []

    async def authorize_retry(_db, institution_id, outbox_id, *, confirmed_not_delivered, reason):
        authorization.update({
            "institution_id": institution_id,
            "outbox_id": outbox_id,
            "confirmed": confirmed_not_delivered,
            "reason": reason,
        })
        if not confirmed_not_delivered or len(reason.strip()) < 8:
            raise ValueError("Retry requires confirmation that the provider did not deliver and an audit reason.")
        row.status = "RETRY"
        return row

    from app.services import substitute_offer_service
    from backend.tasks import substitute_offer_tasks

    monkeypatch.setattr(substitute_offer_service, "authorize_retry", authorize_retry)
    monkeypatch.setattr(
        substitute_offer_tasks.deliver_substitute_offer_outbox,
        "delay",
        lambda *args: enqueued.append(args),
    )

    result = await retry_substitute_outbox_delivery(
        offer_id=81,
        outbox_id=92,
        payload=SubstituteOutboxRetryRequest(
            confirmed_not_delivered=True,
            reason="Provider confirmed no message was sent",
        ),
        db=db,
        actor={"institution_id": 14, "role": "INSTITUTION_ADMIN"},
    )

    assert result == {
        "status": "RETRY_QUEUED",
        "offer_id": 81,
        "outbox_id": 92,
        "message_kind": "OFFER",
    }
    assert authorization == {
        "institution_id": 14,
        "outbox_id": 92,
        "confirmed": True,
        "reason": "Provider confirmed no message was sent",
    }
    assert enqueued == [(14, 81, "OFFER", 92)]
    assert db.statement is not None
    sql = str(db.statement.compile(compile_kwargs={"literal_binds": True}))
    assert "substitute_offer_outbox.institution_id = 14" in sql
    assert "substitute_offer_outbox.offer_id = 81" in sql
    assert "substitute_offer_outbox.id = 92" in sql


@pytest.mark.asyncio
async def test_retry_queue_failure_leaves_durable_retry_requeueable(monkeypatch):
    row = SimpleNamespace(
        institution_id=14,
        offer_id=81,
        id=92,
        message_kind="CONFIRMATION",
        status="RETRY",
    )
    db = _DB(row)
    calls = []

    from backend.tasks import substitute_offer_tasks

    def fail_once(*args):
        calls.append(args)
        if len(calls) == 1:
            raise ConnectionError("synthetic broker unavailable")
        return object()

    monkeypatch.setattr(
        substitute_offer_tasks.deliver_substitute_offer_outbox,
        "delay",
        fail_once,
    )
    payload = SubstituteOutboxRetryRequest()
    with pytest.raises(HTTPException) as error:
        await retry_substitute_outbox_delivery(
            offer_id=81,
            outbox_id=92,
            payload=payload,
            db=db,
            actor={"institution_id": 14, "role": "ADMIN"},
        )
    assert error.value.status_code == 503
    assert row.status == "RETRY"

    result = await retry_substitute_outbox_delivery(
        offer_id=81,
        outbox_id=92,
        payload=payload,
        db=db,
        actor={"institution_id": 14, "role": "ADMIN"},
    )
    assert result["status"] == "RETRY_QUEUED"
    assert calls == [(14, 81, "CONFIRMATION", 92), (14, 81, "CONFIRMATION", 92)]

