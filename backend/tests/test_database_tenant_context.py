from types import SimpleNamespace

import pytest

from app.core import database


def test_flush_rejects_boolean_tenant_id(monkeypatch):
    class TenantRow:
        institution_id = None

    class FakeSession:
        info = {"institution_id": True}
        new = [TenantRow()]

    monkeypatch.setattr(database, "current_institution_id", lambda: None)

    with pytest.raises(RuntimeError, match="valid authenticated institution context"):
        database._scope_new_rows_to_institution(FakeSession(), None, None)


def test_transaction_setup_rejects_boolean_tenant_id():
    class FakeConnection:
        dialect = SimpleNamespace(name="postgresql")

        def execute(self, *_args, **_kwargs):
            pytest.fail("invalid tenant context must not be applied")

    class FakeSession:
        info = {"institution_id": True}

    with pytest.raises(RuntimeError, match="valid authenticated institution context"):
        database._set_transaction_tenant(FakeSession(), None, FakeConnection())
