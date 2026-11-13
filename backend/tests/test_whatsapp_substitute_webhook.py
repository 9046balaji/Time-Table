import pytest
import datetime
from sqlalchemy import select

from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.room import Room
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.faculty import Faculty
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.agent import AgentSession
from app.services.notification_gateway import (
    NotificationGatewayPort,
    ConsoleNotificationAdapter,
    get_notification_gateway,
    set_notification_gateway
)
from app.services.substitute_dispatcher import SubstituteDispatcher


@pytest.fixture(autouse=True)
def setup_notification_adapter():
    """Ensure clean console adapter for zero-I/O testing."""
    adapter = ConsoleNotificationAdapter()
    set_notification_gateway(adapter)
    SubstituteDispatcher.clear_pending_requests()
    yield adapter
    SubstituteDispatcher.clear_pending_requests()


@pytest.fixture
async def sample_timetable_data(async_db_session):
    """Creates a complete test timetable entry with associated faculty and session."""
    sec = Section(name="II AIML A", label="A", branch_id=1, academic_year_id=1, year_level=2)
    rm = Room(code="601", capacity=60, room_type="classroom")
    subj = Subject(code="DS", full_name="Data Structures", slot_type="L")
    slot = TimeSlot(day="MON", period=3, start_time=datetime.time(10, 10), end_time=datetime.time(11, 0))
    f1 = Faculty(name="Dr. S. Srikantha Reddy", designation="Professor", max_hours_per_week=12)
    f2 = Faculty(name="Dr. P. Kalpana", designation="Associate Professor", max_hours_per_week=14, phone="+19995550102")
    f3 = Faculty(name="Mr. K. V. Suresh", designation="Assistant Professor", max_hours_per_week=16, phone="+19995550103")
    ver = TimetableVersion(academic_year_id=1, version_label="TEST-V5", is_current=True)

    async_db_session.add_all([sec, rm, subj, slot, f1, f2, f3, ver])
    await async_db_session.flush()

    entry = TimetableEntry(
        timetable_version_id=ver.id,
        section_id=sec.id,
        subject_id=subj.id,
        room_id=rm.id,
        time_slot_id=slot.id,
        faculty_ids=[f1.id],
        entry_type="L",
        raw_room_text="601",
        raw_subject_text="DS",
    )
    async_db_session.add(entry)
    await async_db_session.flush()

    async_db_session.add(TimetableEntryFaculty(
        timetable_entry_id=entry.id,
        faculty_id=f1.id,
        role_type="LEAD"
    ))

    async_db_session.add(SectionSubject(section_id=sec.id,subject_id=subj.id,
        lecture_faculty_id=f1.id,tutorial_faculty_id=f2.id,lab_lead_faculty_id=f3.id))
    sess = AgentSession(goal="Test WhatsApp Dispatch", status="active")
    async_db_session.add(sess)
    await async_db_session.commit()

    return {
        "entry": entry,
        "f1": f1,
        "f2": f2,
        "f3": f3,
        "session": sess,
        "version": ver
    }


@pytest.mark.asyncio
async def test_notification_gateway_adapters(setup_notification_adapter):
    adapter = setup_notification_adapter
    slot_info = {
        "day": "MON",
        "period": 3,
        "subject": "AI",
        "section": "III-A",
        "room": "NB601"
    }

    # Test ConsoleNotificationAdapter
    req_res = await adapter.send_substitute_request(
        to_phone="+919876543210",
        faculty_name="Dr. Test Prof",
        slot_info=slot_info,
        callback_token="TEST1234"
    )
    assert req_res["status"] == "DISPATCHED_SIMULATED"
    assert "TEST1234" in req_res["body"]
    assert len(adapter.dispatched_messages) == 1

    conf_res = await adapter.send_dispatch_confirmation(
        to_phone="+919876543210",
        faculty_name="Dr. Test Prof",
        slot_info=slot_info
    )
    assert conf_res["type"] == "DISPATCH_CONFIRMATION"
    assert len(adapter.dispatched_messages) == 2

    # Test send_poll
    poll_res = await adapter.send_poll(
        to_phone="+919876543210",
        question="Can you take class?",
        options=["Yes", "No"],
        multiple_answers=False
    )
    assert poll_res["type"] == "POLL"
    assert poll_res["question"] == "Can you take class?"

    # Test send_reaction
    react_res = await adapter.send_reaction(
        to_phone="+919876543210",
        message_id="msg_12345",
        reaction="👍"
    )
    assert react_res["reaction"] == "👍"

    # Test send_presence
    pres_res = await adapter.send_presence(
        to_phone="+919876543210",
        presence="typing"
    )
    assert pres_res["presence"] == "typing"

@pytest.mark.asyncio
async def test_substitute_whatsapp_request_and_accept_flow(async_db_session, setup_notification_adapter, sample_timetable_data):
    adapter = setup_notification_adapter
    entry = sample_timetable_data["entry"]
    f1 = sample_timetable_data["f1"]
    substitute = sample_timetable_data["f2"]
    sess = sample_timetable_data["session"]
    original_send = adapter.send_substitute_request
    async def send_confirmed(*args, **kwargs):
        result = await original_send(*args, **kwargs)
        result["status"] = "DISPATCHED_WAHA"
        return result
    adapter.send_substitute_request = send_confirmed

    # 1. Dispatch WhatsApp Request
    request_res = await SubstituteDispatcher.request_substitute_via_whatsapp(
        db=async_db_session,
        session_id=sess.id,
        entry_id=entry.id,
        substitute_faculty_id=substitute.id,
        phone_number=substitute.phone,
        original_faculty_name=f1.name,
        reason="Medical emergency test"
    )

    assert request_res["status"] == "REQUEST_SENT"
    token = request_res["token"]
    assert token
    assert request_res["substitute_faculty_id"] == substitute.id
    assert len(adapter.dispatched_messages) == 1

    # Verify pending state registered
    pending = SubstituteDispatcher.get_pending_requests()
    assert len(pending) == 1
    assert pending[0]["token"] == token
    assert pending[0]["status"] == "PENDING"

    # 2. Inbound Webhook: Faculty replies "YES" / "ACCEPT <token>"
    webhook_res = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={
            "From": f"whatsapp:{substitute.phone}",
            "Body": f"YES {token}"
        }
    )

    assert webhook_res["status"] == "CONFIRMED"
    assert webhook_res["action"] == "ACCEPT"
    assert webhook_res["request_token"] == token
    assert webhook_res["substitute_faculty_id"] == substitute.id

    # Verify confirmation notification was dispatched
    confirmations = [m for m in adapter.dispatched_messages if m["type"] == "DISPATCH_CONFIRMATION"]
    assert len(confirmations) == 1

    # Verify pending status updated to ACCEPTED
    pending_after = SubstituteDispatcher.get_pending_requests()
    assert pending_after[0]["status"] == "ACCEPTED"


@pytest.mark.asyncio
async def test_substitute_whatsapp_reject_and_auto_cascade(async_db_session, setup_notification_adapter, sample_timetable_data):
    adapter = setup_notification_adapter
    entry = sample_timetable_data["entry"]
    f1 = sample_timetable_data["f1"]
    cand1 = sample_timetable_data["f2"]
    cand2 = sample_timetable_data["f3"]
    sess = sample_timetable_data["session"]
    original_send = adapter.send_substitute_request
    async def send_confirmed(*args, **kwargs):
        result = await original_send(*args, **kwargs)
        result["status"] = "DISPATCHED_WAHA"
        return result
    adapter.send_substitute_request = send_confirmed

    # Dispatch request to candidate 1
    req_res = await SubstituteDispatcher.request_substitute_via_whatsapp(
        db=async_db_session,
        session_id=sess.id,
        entry_id=entry.id,
        substitute_faculty_id=cand1.id,
        phone_number=cand1.phone,
        original_faculty_name=f1.name,
        reason="Leave coverage"
    )
    token1 = req_res["token"]

    # Attach fallback candidate into candidate_queue to test automatic cascading
    SubstituteDispatcher._pending_requests[token1]["candidate_queue"] = [
        {"id": cand2.id, "name": cand2.name}
    ]

    # Inbound Webhook: Candidate 1 declines with "REJECT"
    decline_res = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={
            "From": f"whatsapp:{cand1.phone}",
            "Body": f"REJECT {token1}"
        }
    )

    assert decline_res["status"] == "CASCADED"
    assert decline_res["action"] == "REJECT"
    assert decline_res["rejected_by"] == cand1.name
    assert decline_res["cascaded_to"] == cand2.name
    token2 = decline_res["next_token"]
    assert token2 != token1

    # Verify Candidate 2 has now received an active PENDING request
    pending = SubstituteDispatcher.get_pending_requests()
    p2 = next(p for p in pending if p["token"] == token2)
    assert p2["status"] == "PENDING"
    assert p2["substitute_name"] == cand2.name

    # Now Candidate 2 accepts via "ACCEPT"
    accept_res = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={
            "From": f"whatsapp:{cand2.phone}",
            "token": token2,
            "action": "ACCEPT"
        }
    )
    assert accept_res["status"] == "CONFIRMED"
    assert accept_res["substitute_name"] == cand2.name


@pytest.mark.asyncio
async def test_whatsapp_webhook_edge_cases(async_db_session, setup_notification_adapter):
    # WAHA forwards regular chats to the configured webhook; acknowledge them
    # without treating the missing reply text as a malformed substitute action.
    unrelated_waha_event = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={
            "event": "message",
            "payload": {"from": "919999999999@c.us", "body": ""},
        },
    )
    assert unrelated_waha_event["status"] == "IGNORED"

    # 1. Unknown token or sender
    nf_res = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={"token": "NONEXIST", "action": "ACCEPT"}
    )
    assert nf_res["status"] == "NOT_FOUND"

    # 2. Already processed request
    SubstituteDispatcher._pending_requests["PROCESSED1"] = {
        "institution_id": 1,
        "status": "ACCEPTED",
        "token": "PROCESSED1",
        "phone_number": "+919999999999",
    }
    ap_res = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={"From": "whatsapp:+919999999999", "token": "PROCESSED1", "action": "ACCEPT"}
    )
    assert ap_res["status"] == "ALREADY_PROCESSED"

    # 3. Exhausted queue on rejection
    SubstituteDispatcher._pending_requests["EXHAUST01"] = {
        "institution_id": 1,
        "status": "PENDING",
        "token": "EXHAUST01",
        "substitute_name": "Dr. Solo",
        "phone_number": "+919999999999",
        "slot_info": {"day": "MON", "period": 1},
        "candidate_queue": []  # No more candidates
    }
    ex_res = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={"From": "whatsapp:+919999999999", "token": "EXHAUST01", "action": "REJECT"}
    )
    assert ex_res["status"] == "REJECTED_EXHAUSTED"
    assert ex_res["rejected_by"] == "Dr. Solo"


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_whatsapp_substitute_rest_api(setup_notification_adapter, sample_timetable_data, async_db_session, monkeypatch):
    import hashlib
    import hmac
    import json

    from httpx import AsyncClient, ASGITransport

    entry = sample_timetable_data["entry"]
    f1 = sample_timetable_data["f1"]
    f2 = sample_timetable_data["f2"]
    sess = sample_timetable_data["session"]

    # Exercise the successful delivery path without contacting a real provider.
    adapter = setup_notification_adapter
    original_send = adapter.send_substitute_request

    async def send_confirmed(*args, **kwargs):
        result = await original_send(*args, **kwargs)
        result["status"] = "DISPATCHED_WAHA"
        return result

    adapter.send_substitute_request = send_confirmed
    webhook_secret = "test-waha-webhook-secret"
    monkeypatch.setenv("WHATSAPP_GATEWAY_MODE", "waha")
    monkeypatch.setenv("WAHA_WEBHOOK_HMAC_KEY", webhook_secret)

    # Configure provider settings before importing the app and its gateway
    # singleton, which captures the provider mode at module import time.
    from main import app

    from app.core.database import get_auth_db, get_db, get_webhook_db
    from app.core.auth import create_access_token
    from app.core.redis_cache import RedisCacheManager
    from app.core.security import hash_password
    from app.models.user import User

    async_db_session.add(User(
        institution_id=1,
        email="coordinator@vfstr.ac.in",
        password_hash=hash_password("RouteFixtureOnly-NotUsedForLogin-2026!"),
        role="DEPT_COORDINATOR",
        is_active=True,
    ))
    await async_db_session.flush()

    auth_token = create_access_token({"sub": "coordinator@vfstr.ac.in", "role": "DEPT_COORDINATOR", "institution_id": 1, "dept_id": 1})
    auth_headers = {"Authorization": f"Bearer {auth_token}"}
    async def fixture_db():
        yield async_db_session

    class SharedTestRedis:
        values = {}

        async def get(self, key):
            return self.values.get(key)

        async def set(self, key, value, ex=None):
            self.values[key] = value
            return True

    monkeypatch.setattr(
        RedisCacheManager, "get_client", staticmethod(lambda: SharedTestRedis())
    )
    app.dependency_overrides[get_db] = fixture_db
    app.dependency_overrides[get_webhook_db] = fixture_db
    app.dependency_overrides[get_auth_db] = fixture_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 1. Request via REST API
            req_resp = await client.post(
                "/api/v1/agent/substitute/request-whatsapp",
                headers=auth_headers,
                json={
                    "session_id": sess.id,
                    "entry_id": entry.id,
                    "substitute_faculty_id": f2.id,
                    "phone_number": f2.phone,
                    "original_faculty_name": f1.name,
                    "reason": "Conference travel"
                }
            )
            assert req_resp.status_code == 200, req_resp.text
            data = req_resp.json()
            assert data["status"] == "REQUEST_SENT"
            token = data["token"]

            # 2. Query pending requests
            list_resp = await client.get("/api/v1/agent/substitute/pending-requests", headers=auth_headers)
            assert list_resp.status_code == 200
            list_data = list_resp.json()
            assert list_data["total_pending"] >= 1
            assert any(r["token"] == token for r in list_data["requests"])

            # 3. Simulate WhatsApp webhook reply
            hook_payload = {"From": f"whatsapp:{f2.phone}", "Body": f"YES {token}"}
            raw_body = json.dumps(hook_payload, separators=(",", ":")).encode("utf-8")
            signature = hmac.new(webhook_secret.encode("utf-8"), raw_body, hashlib.sha512).hexdigest()
            hook_resp = await client.post(
                "/api/v1/agent/substitute/webhook",
                content=raw_body,
                headers={
                    "Content-Type": "application/json",
                    "X-Webhook-Hmac": signature,
                    "X-Webhook-Hmac-Algorithm": "sha512",
                },
            )
            assert hook_resp.status_code == 200, hook_resp.text
            hook_data = hook_resp.json()
            assert hook_data["status"] == "CONFIRMED"
            assert hook_data["action"] == "ACCEPT"
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_webhook_db, None)
        app.dependency_overrides.pop(get_auth_db, None)


@pytest.mark.asyncio
async def test_unqualified_manual_recipient_is_rejected_without_sending(async_db_session, setup_notification_adapter, sample_timetable_data):
    unrelated = Faculty(name="Unrelated instructor", designation="Assistant Professor", phone="+19995550109")
    async_db_session.add(unrelated)
    await async_db_session.commit()
    with pytest.raises(ValueError, match="subject competency"):
        await SubstituteDispatcher.request_substitute_via_whatsapp(async_db_session,
            sample_timetable_data["session"].id, sample_timetable_data["entry"].id,
            unrelated.id, original_faculty_name=sample_timetable_data["f1"].name)
    assert setup_notification_adapter.dispatched_messages == []


@pytest.mark.asyncio
async def test_waha_poll_vote_flow(async_db_session, setup_notification_adapter, sample_timetable_data):
    adapter = setup_notification_adapter
    entry = sample_timetable_data["entry"]
    f1 = sample_timetable_data["f1"]
    substitute = sample_timetable_data["f2"]
    sess = sample_timetable_data["session"]
    original_send = adapter.send_substitute_request

    async def send_confirmed(*args, **kwargs):
        result = await original_send(*args, **kwargs)
        result["status"] = "DISPATCHED_WAHA"
        return result
    adapter.send_substitute_request = send_confirmed

    # 1. Dispatch WhatsApp Request
    request_res = await SubstituteDispatcher.request_substitute_via_whatsapp(
        db=async_db_session,
        session_id=sess.id,
        entry_id=entry.id,
        substitute_faculty_id=substitute.id,
        phone_number=substitute.phone,
        original_faculty_name=f1.name,
        reason="Testing WAHA 1-tap poll vote"
    )
    assert request_res["status"] == "REQUEST_SENT"
    token = request_res["token"]

    # 2. Simulate WAHA poll.vote webhook payload
    poll_webhook_payload = {
        "event": "poll.vote",
        "session": "default",
        "payload": {
            "from": substitute.phone.replace("+", "") + "@c.us",
            "vote": {
                "selectedOptions": [f"✅ Accept ({token})"]
            }
        }
    }

    # 3. Process inbound poll vote
    process_res = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload=poll_webhook_payload
    )

    assert process_res["status"] == "CONFIRMED"
    assert process_res["action"] == "ACCEPT"
    assert process_res["entry_id"] == entry.id
    assert process_res["substitute_faculty_id"] == substitute.id

    # 4. Verify DB was updated
    await async_db_session.refresh(entry)
    assert substitute.id in entry.faculty_ids


@pytest.mark.asyncio
async def test_missing_registered_phone_never_fabricates_a_number(async_db_session, setup_notification_adapter, sample_timetable_data):
    substitute = sample_timetable_data["f2"]
    substitute.phone = "N/A"
    await async_db_session.commit()
    with pytest.raises(ValueError, match="registered phone"):
        await SubstituteDispatcher.request_substitute_via_whatsapp(async_db_session,
            sample_timetable_data["session"].id, sample_timetable_data["entry"].id,
            substitute.id, original_faculty_name=sample_timetable_data["f1"].name)
    assert setup_notification_adapter.dispatched_messages == []
