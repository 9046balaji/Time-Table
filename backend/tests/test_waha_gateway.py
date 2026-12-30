import pytest
import httpx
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
    async def test_waha_document_transport_timeout_is_unknown_not_definite_failure(self):
        adapter = WAHAWhatsAppAdapter(base_url="http://mock_waha:3000", rate_limit_seconds=0)

        with patch("httpx.AsyncClient.post", side_effect=TimeoutError("response lost after send")):
            result = await adapter.send_document(
                to_phone="+919800000001",
                file_bytes=b"synthetic",
                filename="synthetic.pdf",
                caption="synthetic test",
            )

        assert result["status"] == "OUTCOME_UNKNOWN"
        assert "reconcile before retrying" in result["error"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("status_code", "expected_status"),
        [(429, "DELIVERY_FAILED"), (408, "OUTCOME_UNKNOWN"), (503, "OUTCOME_UNKNOWN")],
    )
    async def test_waha_document_http_response_classifies_definite_vs_ambiguous(
        self, status_code, expected_status
    ):
        adapter = WAHAWhatsAppAdapter(base_url="http://mock_waha:3000", rate_limit_seconds=0)
        response = MagicMock(status_code=status_code, text="synthetic response")

        with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=response)):
            result = await adapter.send_document(
                to_phone="+919800000001",
                file_bytes=b"synthetic",
                filename="synthetic.pdf",
                caption="synthetic test",
            )

        assert result["status"] == expected_status

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("status_code", "expected_status"),
        [(400, "DELIVERY_FAILED"), (408, "OUTCOME_UNKNOWN"), (503, "OUTCOME_UNKNOWN")],
    )
    async def test_waha_text_http_response_classifies_definite_vs_ambiguous(
        self, status_code, expected_status
    ):
        adapter = WAHAWhatsAppAdapter(base_url="http://mock_waha:3000", rate_limit_seconds=0)
        response = MagicMock(status_code=status_code, text="synthetic response")

        with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=response)):
            result = await adapter.send_message("+919800000001", "synthetic test")

        assert result["status"] == expected_status
        if expected_status == "OUTCOME_UNKNOWN":
            assert "acceptance is unknown" in result["error"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "failure",
        [httpx.TimeoutException("synthetic timeout"), httpx.ConnectError("synthetic connection error")],
    )
    async def test_waha_text_transport_failures_are_ambiguous(self, failure):
        adapter = WAHAWhatsAppAdapter(base_url="http://mock_waha:3000", rate_limit_seconds=0)

        with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=failure)):
            result = await adapter.send_message("+919800000001", "synthetic test")

        assert result["status"] == "OUTCOME_UNKNOWN"
        assert "reconcile before retrying" in result["error"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("status_code", "expected_status"),
        [(400, "DELIVERY_FAILED"), (408, "OUTCOME_UNKNOWN"), (503, "OUTCOME_UNKNOWN")],
    )
    async def test_waha_poll_http_response_classifies_definite_vs_ambiguous(
        self, status_code, expected_status
    ):
        adapter = WAHAWhatsAppAdapter(base_url="http://mock_waha:3000", rate_limit_seconds=0)
        response = MagicMock(status_code=status_code, text="synthetic response")

        with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=response)):
            result = await adapter.send_poll("+919800000001", "Question?", ["Yes", "No"])

        assert result["status"] == expected_status

    @pytest.mark.asyncio
    async def test_substitute_request_does_not_send_text_after_ambiguous_poll(self):
        adapter = WAHAWhatsAppAdapter(base_url="http://mock_waha:3000", rate_limit_seconds=0)
        post = AsyncMock(side_effect=httpx.TimeoutException("synthetic timeout"))

        with patch("httpx.AsyncClient.post", new=post):
            result = await adapter.send_substitute_request(
                to_phone="+919800000001",
                faculty_name="Synthetic Faculty",
                slot_info={"day": "MON", "period": 1, "section": "SYN-1", "subject": "Synthetic", "room": "R1"},
                callback_token="synthetic-token",
            )

        assert result["status"] == "OUTCOME_UNKNOWN"
        assert post.await_count == 1

    @pytest.mark.asyncio
    async def test_substitute_request_uses_text_fallback_after_definite_poll_rejection(self):
        adapter = WAHAWhatsAppAdapter(base_url="http://mock_waha:3000", rate_limit_seconds=0)
        poll_rejected = MagicMock(status_code=400, text="unsupported poll")
        text_accepted = MagicMock(status_code=201)
        text_accepted.json.return_value = {"id": "synthetic-message-id"}
        post = AsyncMock(side_effect=[poll_rejected, text_accepted])

        with patch("httpx.AsyncClient.post", new=post):
            result = await adapter.send_substitute_request(
                to_phone="+919800000001",
                faculty_name="Synthetic Faculty",
                slot_info={"day": "MON", "period": 1, "section": "SYN-1", "subject": "Synthetic", "room": "R1"},
                callback_token="synthetic-token",
            )

        assert result["status"] == "DISPATCHED_WAHA"
        assert post.await_count == 2
        assert post.await_args_list[0].args[0].endswith("/api/sendPoll")
        assert post.await_args_list[1].args[0].endswith("/api/sendText")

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
            assert res["status"] == "OUTCOME_UNKNOWN"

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
        mock_db.info = {"institution_id": 1}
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
        mock_db.info = {"institution_id": 1}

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
        mock_db.info = {"institution_id": 1}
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


@pytest.mark.asyncio
async def test_restart_endpoint_reports_provider_acceptance_only(monkeypatch):
    from app.api.v1 import agent

    class FakeResponse:
        status_code = 202
        is_success = True

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr(agent.httpx, "AsyncClient", FakeClient)
    result = await agent.restart_whatsapp_session(_actor={"institution_id": 1})

    assert result == {"status": "ACCEPTED", "confirmed": False, "code": 202}


@pytest.mark.asyncio
async def test_restart_endpoint_does_not_report_upstream_failure_as_success(monkeypatch):
    from fastapi import HTTPException
    from app.api.v1 import agent

    class FakeResponse:
        status_code = 503
        is_success = False

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr(agent.httpx, "AsyncClient", FakeClient)
    with pytest.raises(HTTPException) as error:
        await agent.restart_whatsapp_session(_actor={"institution_id": 1})

    assert error.value.status_code == 502
    assert error.value.detail == "WhatsApp gateway rejected the restart request."


@pytest.mark.asyncio
async def test_test_file_requires_explicit_international_destination():
    from fastapi import HTTPException
    from app.api.v1.agent import send_whatsapp_test_file

    with pytest.raises(HTTPException) as error:
        await send_whatsapp_test_file(
            {"file_type": "pdf"},
            db=None,
            _actor={"institution_id": 1},
        )

    assert error.value.status_code == 422
    assert "destination phone" in error.value.detail


@pytest.mark.asyncio
@pytest.mark.parametrize("file_type", ["pdf", "xlsx", "image"])
async def test_test_file_uses_synthetic_artifacts_without_timetable_targets(monkeypatch, file_type):
    from io import BytesIO
    import zipfile
    from app.api.v1 import agent
    from app.services import whatsapp_gateway_settings

    delivered = {}

    class FakeGateway:
        async def send_document(self, **kwargs):
            delivered.update(kwargs)
            return {"status": "DISPATCHED_SIMULATED"}

    async def fake_gateway(_db, _institution_id):
        return FakeGateway()

    monkeypatch.setattr(whatsapp_gateway_settings, "get_tenant_notification_gateway", fake_gateway)
    result = await agent.send_whatsapp_test_file(
        {"to_phone": "+1 (212) 555-0100", "file_type": file_type},
        db=object(),
        _actor={"institution_id": 7},
    )

    assert result["status"] == "SIMULATED"
    assert result["confirmed"] is False
    assert delivered["to_phone"] == "+12125550100"
    if file_type == "pdf":
        assert delivered["file_bytes"].startswith(b"%PDF-")
        assert b"Timetable WhatsApp Delivery Test" in delivered["file_bytes"]
    elif file_type == "xlsx":
        assert zipfile.is_zipfile(BytesIO(delivered["file_bytes"]))
        from openpyxl import load_workbook
        workbook = load_workbook(BytesIO(delivered["file_bytes"]))
        ws = workbook.active
        assert ws is not None
        assert ws["A1"].value == "Timetable WhatsApp Delivery Test"
        a2_val = ws["A2"].value
        assert isinstance(a2_val, str) and "Synthetic artifact only" in a2_val
    else:
        assert delivered["file_bytes"].startswith(b"\x89PNG")


@pytest.mark.asyncio
async def test_test_message_reports_console_simulation(monkeypatch):
    from app.api.v1 import agent
    from app.services.notification_gateway import ConsoleNotificationAdapter
    from app.services import whatsapp_gateway_settings

    async def console_gateway(_db, _institution_id):
        return ConsoleNotificationAdapter()

    monkeypatch.setattr(whatsapp_gateway_settings, "get_tenant_notification_gateway", console_gateway)
    result = await agent.send_test_whatsapp_message(
        {"phone": "+919876543210"},
        db=object(),
        _actor={"institution_id": 7},
    )

    assert result["status"] == "SIMULATED"
    assert result["confirmed"] is False
    assert "no WhatsApp message was sent" in result["message"]


def test_test_send_result_distinguishes_gateway_acceptance_from_delivery():
    from app.api.v1.agent import _whatsapp_test_delivery_response

    accepted = _whatsapp_test_delivery_response({"status": "DISPATCHED_WAHA", "message_id": "provider-1"})
    delivered = _whatsapp_test_delivery_response({"status": "DELIVERED", "message_id": "provider-2"})

    assert accepted["status"] == "ACCEPTED"
    assert accepted["confirmed"] is False
    assert delivered["status"] == "DELIVERED"
    assert delivered["confirmed"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["message", "file"])
async def test_test_sends_reject_provider_failures(monkeypatch, route):
    from fastapi import HTTPException
    from app.api.v1 import agent
    from app.services import whatsapp_gateway_settings

    class FailedGateway:
        async def send_substitute_request(self, **_kwargs):
            return {"status": "DELIVERY_FAILED", "error": "provider unavailable"}

        async def send_document(self, **_kwargs):
            return {"status": "DELIVERY_FAILED", "error": "provider unavailable"}

    async def failed_gateway(_db, _institution_id):
        return FailedGateway()

    monkeypatch.setattr(whatsapp_gateway_settings, "get_tenant_notification_gateway", failed_gateway)
    with pytest.raises(HTTPException) as error:
        if route == "message":
            await agent.send_test_whatsapp_message(
                {"phone": "+919876543210"}, db=object(), _actor={"institution_id": 7},
            )
        else:
            await agent.send_whatsapp_test_file(
                {"to_phone": "+919876543210", "file_type": "image"},
                db=object(), _actor={"institution_id": 7},
            )

    assert error.value.status_code == 502
    assert "did not accept" in error.value.detail
