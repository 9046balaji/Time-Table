from types import SimpleNamespace

import pytest

from app.core import database

pytestmark = pytest.mark.no_db


class _FailingEngine:
    dialect = SimpleNamespace(name="sqlite")

    def connect(self):
        raise RuntimeError("bootstrap connection failed")


@pytest.mark.asyncio
async def test_ensure_database_propagates_bootstrap_failure(monkeypatch):
    failing_engine = _FailingEngine()
    monkeypatch.setattr(database, "engine", failing_engine)
    assert database.ensure_database.__globals__["engine"] is failing_engine
    assert database.engine.dialect.name == "sqlite"

    with pytest.raises(RuntimeError, match="bootstrap connection failed"):
        await database.ensure_database()
