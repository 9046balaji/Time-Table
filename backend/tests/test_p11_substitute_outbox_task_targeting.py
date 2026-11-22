"""No-database checks that queued delivery targets its durable outbox row."""

from __future__ import annotations

from types import SimpleNamespace

import pytest


class _Result:
    def __init__(self, row):
        self.rows = row if isinstance(row, list) else ([row] if row is not None else [])

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None

    def scalars(self):
        return self

    def all(self):
        return self.rows


class _Session:
    def __init__(self, rows):
        self.rows = rows
        self.info = {}
        self.statement = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def execute(self, statement):
        self.statement = statement
        return _Result(self.rows)


@pytest.mark.asyncio
async def test_delivery_task_selects_exact_outbox_id(monkeypatch):
    from app.core import database
    from app.services import substitute_offer_service
    from backend.tasks import substitute_offer_tasks

    row = SimpleNamespace(id=92)
    session = _Session(row)
    delivered = []

    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: session)

    async def deliver_outbox(_db, institution_id, outbox_id):
        delivered.append((institution_id, outbox_id))
        return {"status": "COMPLETED", "outbox_id": outbox_id}

    monkeypatch.setattr(substitute_offer_service, "deliver_outbox", deliver_outbox)
    result = await substitute_offer_tasks._deliver(14, 81, "OFFER", 92)

    assert result == {"status": "COMPLETED", "outbox_id": 92}
    assert delivered == [(14, 92)]
    assert session.statement is not None
    sql = str(session.statement.compile(compile_kwargs={"literal_binds": True}))
    assert "substitute_offer_outbox.institution_id = 14" in sql
    assert "substitute_offer_outbox.offer_id = 81" in sql
    assert "substitute_offer_outbox.message_kind = 'OFFER'" in sql
    assert "substitute_offer_outbox.id = 92" in sql


def test_delivery_task_rejects_invalid_explicit_outbox_id(monkeypatch):
    from backend.tasks import substitute_offer_tasks

    with pytest.raises(ValueError, match="Outbox ID"):
        substitute_offer_offer = substitute_offer_tasks.deliver_substitute_offer_outbox
        substitute_offer_offer(14, 81, "OFFER", 0)


@pytest.mark.asyncio
async def test_legacy_delivery_fails_closed_for_multiple_deliverable_rows(monkeypatch):
    from app.core import database
    from app.services import substitute_offer_service
    from backend.tasks import substitute_offer_tasks

    session = _Session([SimpleNamespace(id=92), SimpleNamespace(id=93)])
    delivered = []
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: session)

    async def deliver_outbox(_db, institution_id, outbox_id):
        delivered.append((institution_id, outbox_id))
        return {"status": "COMPLETED", "outbox_id": outbox_id}

    monkeypatch.setattr(substitute_offer_service, "deliver_outbox", deliver_outbox)
    result = await substitute_offer_tasks._deliver(14, 81, "OFFER")

    assert result == {
        "status": "AMBIGUOUS_TARGET",
        "offer_id": 81,
        "message_kind": "OFFER",
        "candidate_count": 2,
    }
    assert delivered == []
    assert session.statement is not None
    sql = str(session.statement.compile(compile_kwargs={"literal_binds": True}))
    assert "substitute_offer_outbox.institution_id = 14" in sql
    assert "substitute_offer_outbox.offer_id = 81" in sql
    assert "substitute_offer_outbox.message_kind = 'OFFER'" in sql


@pytest.mark.asyncio
async def test_legacy_delivery_keeps_unambiguous_due_row_compatible(monkeypatch):
    from app.core import database
    from app.services import substitute_offer_service
    from backend.tasks import substitute_offer_tasks

    session = _Session([SimpleNamespace(id=92, status="PENDING", next_attempt_at=None)])
    delivered = []
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: session)

    async def deliver_outbox(_db, institution_id, outbox_id):
        delivered.append((institution_id, outbox_id))
        return {"status": "COMPLETED", "outbox_id": outbox_id}

    monkeypatch.setattr(substitute_offer_service, "deliver_outbox", deliver_outbox)
    result = await substitute_offer_tasks._deliver(14, 81, "OFFER")

    assert result == {"status": "COMPLETED", "outbox_id": 92}
    assert delivered == [(14, 92)]


@pytest.mark.asyncio
async def test_legacy_delivery_does_not_redirect_old_sent_task_to_new_pending_row(monkeypatch):
    from app.core import database
    from app.services import substitute_offer_service
    from backend.tasks import substitute_offer_tasks

    session = _Session([
        SimpleNamespace(id=92, status="COMPLETED", next_attempt_at=None),
        SimpleNamespace(id=93, status="PENDING", next_attempt_at=None),
    ])
    delivered = []
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: session)

    async def deliver_outbox(_db, institution_id, outbox_id):
        delivered.append((institution_id, outbox_id))
        return {"status": "COMPLETED", "outbox_id": outbox_id}

    monkeypatch.setattr(substitute_offer_service, "deliver_outbox", deliver_outbox)
    result = await substitute_offer_tasks._deliver(14, 81, "OFFER")

    assert result == {
        "status": "AMBIGUOUS_TARGET",
        "offer_id": 81,
        "message_kind": "OFFER",
        "candidate_count": 2,
    }
    assert delivered == []
