from datetime import datetime, timezone

import pytest


class _Result:
    def __init__(self, row):
        self.row = row

    def scalar_one_or_none(self):
        return self.row


class _ClaimRaceSession:
    """Model a second worker taking over after this worker's lease expires."""

    def __init__(self, row):
        self.row = row
        self.statements = []

    async def execute(self, statement):
        sql = str(statement)
        self.statements.append(sql)
        if len(self.statements) == 1:
            return _Result(self.row)
        if len(self.statements) == 2 and "lease_token" in sql:
            # The first worker's token no longer matches after another worker
            # has reclaimed this still-CLAIMED outbox row.
            return _Result(None)
        if len(self.statements) == 2:
            # Without the claim-token predicate, the stale worker would load
            # and send under the newer worker's lease.
            return _Result(self.row)
        raise AssertionError("A stale claim must not load the offer or contact a provider")

    async def commit(self):
        if len(self.statements) == 1:
            assert self.row.status == "CLAIMED"
            assert self.row.lease_token
            self.row.lease_token = "new-owner-token"

    async def rollback(self):
        pass


@pytest.mark.asyncio
async def test_stale_substitute_outbox_claim_cannot_adopt_new_lease():
    from app.services.substitute_offer_service import deliver_outbox

    row = type("Outbox", (), {})()
    row.id = 92
    row.institution_id = 14
    row.offer_id = 81
    row.message_kind = "OFFER"
    row.status = "PENDING"
    row.next_attempt_at = None
    row.attempts = 0
    row.lease_token = None
    row.lease_expires_at = None
    row.provider_message_id = None
    row.last_error = None
    row.completed_at = None

    db = _ClaimRaceSession(row)
    result = await deliver_outbox(db, institution_id=14, outbox_id=92)

    assert result["status"] == "CLAIM_LOST"
    assert len(db.statements) == 2
    assert "lease_token" in db.statements[1]
    assert row.lease_token == "new-owner-token"
