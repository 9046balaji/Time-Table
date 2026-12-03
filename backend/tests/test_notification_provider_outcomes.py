"""Provider failures must not be called definite when acceptance is ambiguous."""

from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.services.notifications.blast_radius_resolver import NotificationTarget
from app.services.notifications.omnichannel_dispatcher import EmailChannel, WhatsAppChannel


pytestmark = pytest.mark.no_db


def _target(channel: str) -> NotificationTarget:
    return NotificationTarget(
        stakeholder_type="FACULTY",
        stakeholder_id="faculty-1",
        stakeholder_name="Synthetic Faculty",
        channel=channel,
        contact="faculty@example.test" if channel == "EMAIL" else "+919876543210",
        message_body="Synthetic schedule update",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("channel", "status_code", "expected"),
    [
        ("WHATSAPP", 400, "failed"),
        ("WHATSAPP", 408, "outcome_unknown"),
        ("WHATSAPP", 503, "outcome_unknown"),
        ("EMAIL", 400, "failed"),
        ("EMAIL", 408, "outcome_unknown"),
        ("EMAIL", 503, "outcome_unknown"),
    ],
)
async def test_provider_http_status_classifies_rejection_vs_ambiguity(
    monkeypatch, channel, status_code, expected
):
    monkeypatch.setenv("META_WHATSAPP_TOKEN", "test-only-token")
    monkeypatch.setenv("META_WHATSAPP_PHONE_ID", "test-only-phone-id")
    monkeypatch.setenv("SENDGRID_API_KEY", "test-only-key")
    monkeypatch.setenv("NOTIFICATION_FROM_EMAIL", "noreply@example.test")
    request = httpx.Request("POST", "https://provider.example.test/send")
    response = httpx.Response(status_code, request=request)

    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=response)):
        sender = WhatsAppChannel if channel == "WHATSAPP" else EmailChannel
        result = await sender.send(_target(channel))

    assert result["status"] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["WHATSAPP", "EMAIL"])
async def test_provider_transport_failure_is_ambiguous(monkeypatch, channel):
    monkeypatch.setenv("META_WHATSAPP_TOKEN", "test-only-token")
    monkeypatch.setenv("META_WHATSAPP_PHONE_ID", "test-only-phone-id")
    monkeypatch.setenv("SENDGRID_API_KEY", "test-only-key")
    monkeypatch.setenv("NOTIFICATION_FROM_EMAIL", "noreply@example.test")

    with patch(
        "httpx.AsyncClient.post",
        new=AsyncMock(side_effect=httpx.ConnectError("synthetic transport failure")),
    ):
        sender = WhatsAppChannel if channel == "WHATSAPP" else EmailChannel
        result = await sender.send(_target(channel))

    assert result["status"] == "outcome_unknown"
