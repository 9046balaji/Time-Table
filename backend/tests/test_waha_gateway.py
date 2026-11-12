import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from app.services.notification_gateway import (
    WAHAWhatsAppAdapter,
    ConsoleNotificationAdapter,
    get_notification_gateway,
    set_gateway_mode,
    set_notification_gateway,
)
from app.services.substitute_dispatcher import SubstituteDispatcher

pytestmark = pytest.mark.no_db


@pytest.fixture(autouse=True)
def console_gateway_for_webhook_tests():
    set_notification_gateway(ConsoleNotificationAdapter())
    SubstituteDispatcher.clear_pending_requests()
    yield
    SubstituteDispatcher.clear_pending_requests()


class TestWAHAGatewayIntegration:
    """Validator test suite verifying self-hosted WAHA WhatsApp gateway adapter, webhook unwrapping, and safety gates."""

    def test_waha_format_chat_id(self):
        """Verifies robust normalization of Indian phone numbers to international WAHA JIDs."""
        adapter = WAHAWhatsAppAdapter()

        # 1. Standard 10-digit without country code
        assert adapter.format_chat_id("9800000001") == "919800000001@c.us"

        # 2. Formatted with +91 and spaces
        assert adapter.format_chat_id("+91 98000 00001") == "919800000001@c.us"

        # 3. Already starts with 91
        assert adapter.format_chat_id("919800000001") == "919800000001@c.us"

        # 4. Formatted with dashes
        assert adapter.format_chat_id("+91-98765-43210") == "919876543210@c.us"

        # Section schedule recipients are WAHA group chat IDs, not phone contacts.
        assert adapter.format_chat_id("120363012345678901@g.us") == "120363012345678901@g.us"

    @pytest.mark.asyncio
    async def test_waha_outbound_dispatch_success(self):
        """Mocks HTTP 201 response from WAHA microservice and validates return payload."""
        adapter = WAHAWhatsAppAdapter(base_url="http://mock_waha:3000")

        mock_response = MagicMock()
        mock_response.status_code = 201
        mock_response.json.return_value = {
            "id": "false_919800000001@c.us_3EB0F1A2B3C4D5",
            "from": "918000000000@c.us",
            "to": "919800000001@c.us",
            "body": "⚡ VFSTR ACSE Emergency Timetable Dispatch",
        }

        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = mock_response
            res = await adapter.send_substitute_request(
                to_phone="+91 98000 00001",
                faculty_name="Dr. Test Prof",
                slot_info={
                    "day": "TUE",
                    "period": 3,
                    "section": "III AIML-A",
                    "subject": "Deep Learning",
                    "room": "NB101",
                },
                callback_token="A1B2C3D4",
            )

            assert res["status"] == "DISPATCHED_WAHA"
            assert res["chat_id"] == "919800000001@c.us"
            assert "3EB0F1A2B3C4D5" in res["message_id"]

    @pytest.mark.asyncio
    async def test_waha_delivery_fails_closed_when_unreachable(self):
        """An unavailable provider must not report a simulated offer as delivered."""
        adapter = WAHAWhatsAppAdapter(base_url="http://unreachable_waha:3000")

        with patch("httpx.AsyncClient.post", side_effect=Exception("Connection refused")):
            res = await adapter.send_substitute_request(
                to_phone="+91 98000 00001",
                faculty_name="Dr. Test Prof",
                slot_info={"day": "MON", "period": 1, "section": "III AIML-A", "subject": "ML", "room": "NB101"},
                callback_token="A1B2C3D4",
            )
            assert res["status"] == "DELIVERY_FAILED"

    def test_waha_webhook_signature_verification(self):
        import hashlib
        import hmac

        body = b'{"event":"message"}'
        secret = "test-secret"
        signature = hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()
        assert SubstituteDispatcher.verify_waha_webhook_signature(body, signature, "sha512", secret)
        assert not SubstituteDispatcher.verify_waha_webhook_signature(body, signature, "sha256", secret)
        assert not SubstituteDispatcher.verify_waha_webhook_signature(body, signature, "sha512", None)

    @pytest.mark.asyncio
    async def test_reply_from_wrong_phone_does_not_process_offer(self):
        token = "A" * 64
        SubstituteDispatcher._pending_requests[token] = {
            "institution_id": 1,
            "status": "PENDING", "phone_number": "+919800000001",
            "substitute_name": "Candidate", "substitute_faculty_id": 999,
            "session_id": 1, "entry_id": 100,
            "slot_info": {"day": "MON", "period": 1}, "candidate_queue": [],
        }
        try:
            result = await SubstituteDispatcher.handle_whatsapp_webhook(
                db=AsyncMock(),
                payload={"From": "whatsapp:+919800000002", "Body": f"YES {token}"},
            )
            assert result["status"] == "NOT_FOUND"
            assert SubstituteDispatcher._pending_requests[token]["status"] == "PENDING"
        finally:
            SubstituteDispatcher._pending_requests.pop(token, None)

    @pytest.mark.asyncio
    async def test_reply_without_offer_match_does_not_consume_other_recipients_offer(self):
        token = "B" * 64
        SubstituteDispatcher._pending_requests[token] = {
            "institution_id": 1,
            "status": "PENDING", "phone_number": "+919800000001",
        }
        try:
            result = await SubstituteDispatcher.handle_whatsapp_webhook(
                db=AsyncMock(), payload={"From": "whatsapp:+919800000002", "Body": "1"},
            )
            assert result["status"] == "NOT_FOUND"
            assert SubstituteDispatcher._pending_requests[token]["status"] == "PENDING"
        finally:
            SubstituteDispatcher._pending_requests.pop(token, None)

    @pytest.mark.asyncio
    async def test_waha_webhook_ignores_self_sent_messages(self):
        """Verifies that outgoing bot messages forwarded by WAHA webhooks (fromMe: true) are discarded."""
        payload = {
            "event": "message",
            "session": "default",
            "payload": {
                "id": "true_918000000000@c.us_12345",
                "from": "918000000000@c.us",
                "fromMe": True,
                "body": "⚡ VFSTR ACSE Emergency Timetable Dispatch...",
            },
        }

        mock_db = AsyncMock()
        res = await SubstituteDispatcher.handle_whatsapp_webhook(db=mock_db, payload=payload)
        assert res["status"] == "IGNORED"
        assert "Self-sent" in res["reason"]

    @pytest.mark.asyncio
    async def test_waha_webhook_numeric_quick_reply_parsing(self):
        """Verifies that numeric quick replies ('1' for ACCEPT, '2' for REJECT) are accurately parsed."""
        # 1. Register a mock pending request
        token = "A" * 64
        SubstituteDispatcher._pending_requests[token] = {
            "institution_id": 1,
            "status": "PENDING",
            "phone_number": "+919800000001",
            "substitute_name": "Dr. Candidate One",
            "substitute_faculty_id": 999,
            "session_id": 1,
            "entry_id": 100,
            "slot_info": {"day": "MON", "period": 1, "section": "III AIML-A", "subject": "ML", "room": "NB101"},
            "candidate_queue": [
                {"id": 888, "name": "Dr. Candidate Two"}
            ]
        }

        mock_db = AsyncMock()

        # Mock dispatch_substitute to avoid DB dependencies in unit test
        with patch.object(SubstituteDispatcher, "dispatch_substitute", new_callable=AsyncMock) as mock_dispatch:
            mock_dispatch.return_value = {"status": "SUCCESS"}

            # Send '1' from candidate phone
            accept_payload = {
                "event": "message",
                "session": "default",
                "payload": {
                    "from": "919800000001@c.us",
                    "fromMe": False,
                    "body": f"1 {token}",
                },
            }

            res = await SubstituteDispatcher.handle_whatsapp_webhook(db=mock_db, payload=accept_payload)
            assert res["status"] == "CONFIRMED"
            assert res["action"] == "ACCEPT"
            assert res["request_token"] == token

        # Clean up
        SubstituteDispatcher._pending_requests.pop(token, None)

    @pytest.mark.asyncio
    async def test_waha_webhook_rejection_auto_cascades(self):
        """Verifies that replying '2' or 'REJECT' marks candidate declined and auto-cascades to candidate #2."""
        token = "TESTTOK2"
        SubstituteDispatcher._pending_requests[token] = {
            "institution_id": 1,
            "status": "PENDING",
            "phone_number": "+919800000002",
            "substitute_name": "Dr. Candidate One",
            "substitute_faculty_id": 999,
            "session_id": 1,
            "entry_id": 100,
            "slot_info": {"day": "MON", "period": 1, "section": "III AIML-A", "subject": "ML", "room": "NB101", "version_id": 1},
            "candidate_queue": [
                {"id": 888, "name": "Dr. Candidate Two", "phone": "+919800000003"}
            ]
        }

        mock_db = AsyncMock()
        mock_faculty = MagicMock()
        mock_faculty.phone = "+919800000003"
        mock_exec = MagicMock()
        mock_exec.scalar_one_or_none.return_value = mock_faculty
        mock_db.execute.return_value = mock_exec

        # Reply '2' (or 'REJECT')
        reject_payload = {
            "event": "message",
            "session": "default",
            "payload": {
                "from": "919800000002@c.us",
                "fromMe": False,
                "body": f"2 {token}",
            },
        }

        with patch.object(SubstituteDispatcher, "find_candidate_substitutes", new_callable=AsyncMock) as mock_find:
            mock_find.return_value = {"candidates": [{"id": 888, "name": "Dr. Candidate Two"}]}
            with patch.object(
                get_notification_gateway(),
                "send_substitute_request",
                new_callable=AsyncMock,
                return_value={"status": "DISPATCHED_WAHA"},
            ):
                res = await SubstituteDispatcher.handle_whatsapp_webhook(db=mock_db, payload=reject_payload)
        assert res["status"] == "CASCADED"
        assert res["next_substitute_faculty_id"] == 888
        assert "Candidate Two" in res["cascaded_to"]

        # Clean up
        SubstituteDispatcher._pending_requests.pop(token, None)

    def test_gateway_mode_switching(self):
        """Verifies the supported runtime gateway modes and rejects retired modes."""
        gw_waha = set_gateway_mode("waha")
        assert isinstance(gw_waha, WAHAWhatsAppAdapter)

        gw_console = set_gateway_mode("console")
        assert isinstance(gw_console, ConsoleNotificationAdapter)

        # Switch back to WAHA
        gw_back = set_gateway_mode("waha")
        assert isinstance(gw_back, WAHAWhatsAppAdapter)

        with pytest.raises(ValueError, match="Only WAHA and console"):
            set_gateway_mode("twilio")

    def test_removed_environment_mode_falls_back_to_console(self, monkeypatch):
        monkeypatch.setenv("WHATSAPP_GATEWAY_MODE", "twilio")
        import app.services.notification_gateway as gateway
        monkeypatch.setattr(gateway, "_global_notification_gateway", None)
        assert isinstance(get_notification_gateway(), ConsoleNotificationAdapter)
