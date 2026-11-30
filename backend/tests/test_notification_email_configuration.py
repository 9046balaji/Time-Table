"""Email configuration must not invent a sender or contact a provider in tests."""

from unittest.mock import patch

import pytest

from app.services.notifications.blast_radius_resolver import NotificationTarget
from app.services.notifications.omnichannel_dispatcher import EmailChannel


pytestmark = pytest.mark.no_db


def _target() -> NotificationTarget:
    return NotificationTarget(
        stakeholder_type="FACULTY",
        stakeholder_id="faculty-1",
        stakeholder_name="Test Faculty",
        channel="EMAIL",
        contact="faculty@example.test",
        message_body="Schedule update",
    )


@pytest.mark.asyncio
async def test_email_without_sendgrid_key_is_simulated(monkeypatch):
    monkeypatch.delenv("SENDGRID_API_KEY", raising=False)
    monkeypatch.delenv("NOTIFICATION_FROM_EMAIL", raising=False)

    result = await EmailChannel.send(_target())

    assert result["status"] == "simulated"
    assert result["channel"] == "EMAIL"


@pytest.mark.asyncio
async def test_email_with_key_and_missing_sender_fails_before_network(monkeypatch):
    monkeypatch.setenv("SENDGRID_API_KEY", "test-only-key")
    monkeypatch.delenv("NOTIFICATION_FROM_EMAIL", raising=False)

    with patch("httpx.AsyncClient") as client:
        result = await EmailChannel.send(_target())

    assert result["status"] == "failed"
    assert result["error"] == "NOTIFICATION_FROM_EMAIL is not configured"
    client.assert_not_called()
