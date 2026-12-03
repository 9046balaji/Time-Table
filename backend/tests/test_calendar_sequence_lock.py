from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.calendar_sequence_lock import lock_calendar_uid_sequence


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_calendar_uid_lock_uses_tenant_scoped_postgres_transaction_lock():
    db = SimpleNamespace(
        get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
        execute=AsyncMock(),
    )

    await lock_calendar_uid_sequence(db, 7, "session-a@example.test")

    db.execute.assert_awaited_once()
    statement, params = db.execute.await_args.args
    assert "pg_advisory_xact_lock(hashtextextended(:resource_key, 0))" in str(statement)
    assert params == {"resource_key": "calendar-uid-sequence:7:session-a@example.test"}


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_calendar_uid_lock_is_a_noop_for_sqlite():
    db = SimpleNamespace(
        get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="sqlite")),
        execute=AsyncMock(),
    )

    await lock_calendar_uid_sequence(db, 7, "session-a@example.test")

    db.execute.assert_not_awaited()
