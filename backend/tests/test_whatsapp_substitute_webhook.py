import pytest
import datetime
from sqlalchemy import func, select

from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.room import Room
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.faculty import Faculty
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.agent import AgentEvent, AgentSession
from app.services.notification_gateway import (
    NotificationGatewayPort,
    ConsoleNotificationAdapter,
    get_notification_gateway,
    set_notification_gateway
)
from app.services.substitute_dispatcher import SubstituteDispatcher
from app.services import write_tools


@pytest.fixture(autouse=True)
def setup_notification_adapter(monkeypatch):
    """Ensure clean console adapter for zero-I/O testing."""
    from app.core.config import settings
    from backend.tasks.substitute_offer_tasks import deliver_substitute_offer_outbox, process_substitute_offer_response

    monkeypatch.setattr(settings, "SUBSTITUTE_OFFER_HMAC_ACTIVE_KEY_ID", "test-v1")
    monkeypatch.setattr(settings, "SUBSTITUTE_OFFER_HMAC_KEYS", {"test-v1": "synthetic-test-key-material-at-least-32-bytes"})
    # Tests explicitly invoke the worker coroutine against the disposable test
    # database; they never publish to the configured live broker.
    monkeypatch.setattr(deliver_substitute_offer_outbox, "delay", lambda *args, **kwargs: None)
    monkeypatch.setattr(process_substitute_offer_response, "delay", lambda *args, **kwargs: None)
    adapter = ConsoleNotificationAdapter()
    set_notification_gateway(adapter)
    SubstituteDispatcher.clear_pending_requests()
    yield adapter
    SubstituteDispatcher.clear_pending_requests()


async def _deliver_offer(async_db_session, offer_id: int, kind: str = "OFFER"):
    from sqlalchemy import select
    from app.models.substitute_offer import SubstituteOfferOutbox
    from app.services.substitute_offer_service import deliver_outbox

    row = (await async_db_session.execute(select(SubstituteOfferOutbox).where(
        SubstituteOfferOutbox.offer_id == offer_id,
        SubstituteOfferOutbox.message_kind == kind,
    ).order_by(SubstituteOfferOutbox.id.desc()).limit(1))).scalar_one()
    return await deliver_outbox(async_db_session, int(row.institution_id), int(row.id))


async def _process_response(async_db_session, offer_id: int):
    from app.services.substitute_dispatcher import SubstituteDispatcher
    from app.core.tenant_context import current_institution_id
    institution_id = async_db_session.info.get("institution_id") or current_institution_id()
    return await SubstituteDispatcher.process_durable_offer_response(async_db_session, int(institution_id), offer_id)


@pytest.fixture
async def sample_timetable_data(async_db_session):
    """Creates a complete test timetable entry with associated faculty and session."""
    sec = Section(name="II AIML A", label="A", branch_id=1, academic_year_id=1, year_level=2)
    rm = Room(code="601", capacity=60, room_type="classroom")
    subj = Subject(code="DS", full_name="Data Structures", slot_type="L")
    slot = TimeSlot(academic_year_id=1, shift_code="REGULAR", day="MON", period=3, start_time=datetime.time(10, 10), end_time=datetime.time(11, 0))
    f1 = Faculty(name="Dr. S. Srikantha Reddy", designation="Professor", max_hours_per_week=12)
    f2 = Faculty(name="Dr. P. Kalpana", designation="Associate Professor", max_hours_per_week=14, phone="+19995550102")
    f3 = Faculty(name="Mr. K. V. Suresh", designation="Assistant Professor", max_hours_per_week=16, phone="+19995550103")
    ver = TimetableVersion(academic_year_id=1, version_label="TEST-V5", is_current=True)

    async_db_session.add_all([sec, rm, subj, slot, f1, f2, f3, ver])
    await async_db_session.flush()
    from app.services.wizard_generation_provenance import build_period_config_snapshot
    ver.period_config_snapshot = build_period_config_snapshot(
        institution_id=int(getattr(ver, "institution_id", None) or 1),
        academic_year_id=int(ver.academic_year_id or 1),
        shift_code="REGULAR",
        calendar_status="ACTIVE",
        teaching_slots=[
            {
                "id": slot.id,
                "day": slot.day,
                "period": slot.period,
                "start_time": slot.start_time.strftime("%H:%M"),
                "end_time": slot.end_time.strftime("%H:%M"),
                "coordinate_span": 1,
            }
        ],
        blocked_intervals=[],
    )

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

    # This source version intentionally contains one lecture demand and one
    # matching timetable row. The default SectionSubject demand is three; keep
    # the synthetic ledger exact so mutation acceptance exercises a valid
    # source schedule rather than testing a knowingly incomplete curriculum.
    async_db_session.add(SectionSubject(section_id=sec.id,subject_id=subj.id,
        lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0,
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


@pytest.fixture
def synthetic_approved_policy_authority(monkeypatch):
    """Approve policy scope only for notification-flow tests using synthetic data.

    Production acceptance remains fail-closed: the current institutional policy
    matrix deliberately withholds HC-09/12/13/14/15 PASS until approvals exist.
    These tests focus on request/reply transport and mutation wiring, while the
    separate acceptance tests cover rejection when policy evidence is absent.
    """
    async def accept_synthetic_policy(db, version_id, entries):
        return {
            "demand": {"is_complete": True, "synthetic_test_fixture": True},
            "matrix": {"is_valid": True, "synthetic_approved_policy_authority": True},
            "hard_violations": 0,
        }

    monkeypatch.setattr(write_tools, "_validate_repair_acceptance", accept_synthetic_policy)
    # Keep focused substitute workflow tests deterministic and independent of
    # the local decision-model weights/device; candidate ranking remains the
    # deterministic timetable/workload calculation under test.
    from types import SimpleNamespace
    import sys
    monkeypatch.setitem(sys.modules, "app.services.laya_service", SimpleNamespace(laya_engine=SimpleNamespace(is_available=False)))
    return accept_synthetic_policy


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
async def test_substitute_whatsapp_request_and_accept_flow(async_db_session, setup_notification_adapter, sample_timetable_data, synthetic_approved_policy_authority):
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

    assert request_res["status"] == "REQUEST_QUEUED"
    assert request_res["token"] == f"offer-{request_res['offer_id']}"
    assert request_res["substitute_faculty_id"] == substitute.id
    assert adapter.dispatched_messages == []
    sent = await _deliver_offer(async_db_session, request_res["offer_id"])
    assert sent["status"] == "COMPLETED"
    token = adapter.dispatched_messages[-1]["callback_token"]
    assert len(adapter.dispatched_messages) == 1

    # New workflow state is persisted; raw callback material is not retained.
    from app.models.substitute_offer import SubstituteOffer
    offer = (await async_db_session.execute(select(SubstituteOffer).where(SubstituteOffer.id == request_res["offer_id"]))).scalar_one()
    assert offer.status == "PENDING"
    assert token not in str(offer.token_digest)
    assert SubstituteDispatcher.get_pending_requests() == []

    # 2. Inbound Webhook: Faculty replies "YES" / "ACCEPT <token>"
    webhook_res = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={
            "From": f"whatsapp:{substitute.phone}",
            "Body": f"YES {token}"
        }
    )

    assert webhook_res["status"] == "RESPONSE_QUEUED"
    process_res = await _process_response(async_db_session, request_res["offer_id"])
    assert process_res["status"] == "CONFIRMED"
    assert process_res["action"] == "ACCEPT"
    assert process_res["substitute_faculty_id"] == substitute.id
    await _deliver_offer(async_db_session, request_res["offer_id"], "CONFIRMATION")

    # The acceptance is authoritative exactly once. Replaying the same
    # provider callback must not increment the OCC token, add another event,
    # or send a second confirmation.
    await async_db_session.refresh(entry)
    accepted_faculty_ids = list(entry.faculty_ids)
    accepted_version_token = entry.version_token
    dispatched_event_count = (await async_db_session.execute(
        select(func.count()).select_from(AgentEvent).where(
            AgentEvent.event_type == "SUBSTITUTE_DISPATCHED"
        )
    )).scalar_one()
    replay_res = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={"From": f"whatsapp:{substitute.phone}", "Body": f"YES {token}"},
    )
    assert replay_res["status"] == "ALREADY_PROCESSED"
    assert replay_res["current_status"] == "ACCEPTED"
    await async_db_session.refresh(entry)
    assert list(entry.faculty_ids) == accepted_faculty_ids
    assert entry.version_token == accepted_version_token
    assert (await async_db_session.execute(
        select(func.count()).select_from(AgentEvent).where(
            AgentEvent.event_type == "SUBSTITUTE_DISPATCHED"
        )
    )).scalar_one() == dispatched_event_count

    # Verify confirmation notification was dispatched
    confirmations = [m for m in adapter.dispatched_messages if m["type"] == "DISPATCH_CONFIRMATION"]
    assert len(confirmations) == 1

    # Verify pending status updated to ACCEPTED
    await async_db_session.refresh(offer)
    assert offer.status == "ACCEPTED"
    assert len([m for m in adapter.dispatched_messages if m["type"] == "DISPATCH_CONFIRMATION"]) == 1


@pytest.mark.asyncio
async def test_console_gateway_does_not_mark_substitute_offer_delivered(
    async_db_session, sample_timetable_data, setup_notification_adapter,
):
    from app.models.substitute_offer import SubstituteOffer, SubstituteOfferOutbox

    entry = sample_timetable_data["entry"]
    faculty = sample_timetable_data["f1"]
    substitute = sample_timetable_data["f2"]
    session = sample_timetable_data["session"]
    queued = await SubstituteDispatcher.request_substitute_via_whatsapp(
        db=async_db_session,
        session_id=session.id,
        entry_id=entry.id,
        substitute_faculty_id=substitute.id,
        phone_number=substitute.phone,
        original_faculty_name=faculty.name,
        reason="Console simulation must not create a live offer",
    )

    result = await _deliver_offer(async_db_session, queued["offer_id"])
    offer = (await async_db_session.execute(select(SubstituteOffer).where(
        SubstituteOffer.id == queued["offer_id"],
    ))).scalar_one()
    outbox = (await async_db_session.execute(select(SubstituteOfferOutbox).where(
        SubstituteOfferOutbox.offer_id == queued["offer_id"],
    ))).scalar_one()

    assert result["status"] == "DEAD"
    assert result["provider_status"] == "DISPATCHED_SIMULATED"
    assert outbox.status == "DEAD"
    assert "no WhatsApp delivery" in outbox.last_error
    assert offer.status == "CANCELLED"
    assert setup_notification_adapter.dispatched_messages


@pytest.mark.asyncio
async def test_legacy_timetable_notifications_persist_simulation_without_delivery(
    async_db_session, monkeypatch,
):
    from app.models.notification import NotificationDispatch, NotificationRecipient
    from app.services.notifications.blast_radius_resolver import NotificationTarget
    from app.services.notifications.targeted_notification_agent import TargetedTimetableNotificationAgent

    target = NotificationTarget(
        stakeholder_type="FACULTY",
        stakeholder_id="faculty-1",
        stakeholder_name="Dr. Synthetic",
        channel="WHATSAPP",
        contact="+919876543210",
        message_body="Synthetic timetable test",
    )
    monkeypatch.setattr(
        "app.services.notifications.targeted_notification_agent.BlastRadiusResolver.resolve_targets",
        classmethod(lambda _cls, **_kwargs: [target]),
    )

    async def simulated_dispatch(_targets):
        return [{"status": "simulated", "channel": "WHATSAPP"}]

    monkeypatch.setattr(
        "app.services.notifications.targeted_notification_agent.OmnichannelDispatcher.dispatch_all",
        simulated_dispatch,
    )
    before = [{"section": "II AIML A", "day": "MON", "period": 3, "room": "601", "faculty": "Dr. Synthetic", "subject": "DS"}]
    after = [{"section": "II AIML A", "day": "MON", "period": 3, "room": "602", "faculty": "Dr. Synthetic", "subject": "DS"}]

    result = await TargetedTimetableNotificationAgent.process_timetable_change(
        version_id=1,
        before_entries=before,
        after_entries=after,
        trigger_source="focused_test",
        faculty_registry=[],
        db=async_db_session,
    )
    dispatch = (await async_db_session.execute(select(NotificationDispatch))).scalar_one()
    recipient = (await async_db_session.execute(select(NotificationRecipient))).scalar_one()

    assert result["status"] == "simulated"
    assert result["delivered_count"] == 0
    assert result["simulated_count"] == 1
    assert dispatch.delivered_count == 0
    assert dispatch.failed_count == 0
    assert dispatch.metadata_json["simulated_count"] == 1
    assert recipient.status == "SIMULATED"
    assert recipient.sent_at is None


@pytest.mark.asyncio
async def test_change_set_console_notifications_persist_simulation_status(
    async_db_session, sample_timetable_data, setup_notification_adapter, monkeypatch,
):
    from types import SimpleNamespace
    from app.models.notification import NotificationDispatch, NotificationRecipient
    from app.models.section import Section
    from app.services.export_service import ExportService
    from app.services.notifications.targeted_notification_agent import TargetedTimetableNotificationAgent

    entry = sample_timetable_data["entry"]
    faculty = sample_timetable_data["f1"]
    substitute = sample_timetable_data["f2"]
    faculty.phone = "+919876543211"
    section = await async_db_session.get(Section, entry.section_id)
    section.whatsapp_chat_id = "120363000000000000@g.us"
    await async_db_session.commit()

    async def synthetic_export(*_args, **_kwargs):
        return b"synthetic pdf bytes"

    monkeypatch.setattr(ExportService, "generate_single_section_pdf", synthetic_export)
    monkeypatch.setattr(ExportService, "generate_single_faculty_pdf", synthetic_export)
    before = [{
        "section": section.name,
        "section_id": section.id,
        "day": "MON",
        "period": 3,
        "room": "601",
        "subject": "DS",
        "faculty": [faculty.name],
    }]
    after = [{**before[0], "faculty": [substitute.name]}]
    change_set = SimpleNamespace(
        id=909,
        version_id=sample_timetable_data["version"].id,
        trigger_source="focused_test",
        before_entries=before,
        after_entries=after,
        status="PROCESSING",
        dispatch_id=None,
    )

    result = await TargetedTimetableNotificationAgent.dispatch_change_set(async_db_session, change_set)
    dispatch = (await async_db_session.execute(select(NotificationDispatch))).scalar_one()
    recipients = list((await async_db_session.execute(select(NotificationRecipient))).scalars().all())

    assert result["status"] == "SIMULATED"
    assert result["delivered_count"] == 0
    assert result["simulated_count"] == len(recipients) == 3
    assert dispatch.delivered_count == 0
    assert dispatch.failed_count == 0
    assert dispatch.metadata_json["simulated_count"] == 3
    assert change_set.status == "SIMULATED"
    assert all(recipient.status == "SIMULATED" for recipient in recipients)
    assert all(recipient.sent_at is None for recipient in recipients)


@pytest.mark.asyncio
async def test_provider_timeout_is_durable_ambiguous_and_requires_reconciliation(
    async_db_session, setup_notification_adapter, sample_timetable_data
):
    adapter = setup_notification_adapter
    entry = sample_timetable_data["entry"]
    f1 = sample_timetable_data["f1"]
    substitute = sample_timetable_data["f2"]

    async def fail_delivery(**kwargs):
        return {"status": "DELIVERY_FAILED", "error": "synthetic provider timeout"}

    adapter.send_substitute_request = fail_delivery
    event_count_before = (await async_db_session.execute(
        select(func.count()).select_from(AgentEvent).where(
            AgentEvent.event_type == "SUBSTITUTE_OFFER_QUEUED"
        )
    )).scalar_one()

    request = await SubstituteDispatcher.request_substitute_via_whatsapp(
        db=async_db_session,
        session_id=sample_timetable_data["session"].id,
        entry_id=entry.id,
        substitute_faculty_id=substitute.id,
        phone_number=substitute.phone,
        original_faculty_name=f1.name,
        reason="Synthetic timeout replay test",
    )
    delivery = await _deliver_offer(async_db_session, request["offer_id"])
    assert delivery["status"] == "AMBIGUOUS"

    from app.models.substitute_offer import SubstituteOffer
    offer = (await async_db_session.execute(select(SubstituteOffer).where(SubstituteOffer.id == request["offer_id"]))).scalar_one()
    assert offer.status == "SEND_AMBIGUOUS"
    assert SubstituteDispatcher.get_pending_requests() == []
    from app.models.substitute_offer import SubstituteOfferOutbox
    from app.services.substitute_offer_service import authorize_retry
    outbox = (await async_db_session.execute(select(SubstituteOfferOutbox).where(
        SubstituteOfferOutbox.offer_id == request["offer_id"],
        SubstituteOfferOutbox.message_kind == "OFFER",
    ))).scalar_one()
    with pytest.raises(ValueError, match="confirmation that the provider did not deliver"):
        await authorize_retry(
            async_db_session,
            int(outbox.institution_id),
            int(outbox.id),
            confirmed_not_delivered=False,
            reason="Provider delivery remains uncertain",
        )
    retried = await authorize_retry(
        async_db_session,
        int(outbox.institution_id),
        int(outbox.id),
        confirmed_not_delivered=True,
        reason="Provider confirmed no message was delivered",
    )
    assert retried.status == "RETRY"
    event_count_after = (await async_db_session.execute(
        select(func.count()).select_from(AgentEvent).where(
            AgentEvent.event_type == "SUBSTITUTE_OFFER_QUEUED"
        )
    )).scalar_one()
    assert event_count_after == event_count_before + 1
    assert adapter.dispatched_messages == []


@pytest.mark.asyncio
async def test_real_unapproved_policy_authority_rejects_complete_synthetic_source(async_db_session, sample_timetable_data):
    """A complete demand ledger cannot waive institutionally unapproved hard rules."""
    from app.services.timetable_service import TimetableService

    source = await TimetableService.get_version_timetable(
        async_db_session, version_id=sample_timetable_data["version"].id,
        section_name="ALL", bypass_cache=True,
    )
    with pytest.raises(ValueError, match="Repair rejected: (independent hard-rule acceptance failed|verified version calendar or curriculum is unavailable)"):
        await write_tools._validate_repair_acceptance(
            async_db_session, sample_timetable_data["version"].id, source["entries"],
        )


@pytest.mark.asyncio
async def test_substitute_whatsapp_reject_and_auto_cascade(async_db_session, setup_notification_adapter, sample_timetable_data, synthetic_approved_policy_authority):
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
    await _deliver_offer(async_db_session, req_res["offer_id"])
    token1 = adapter.dispatched_messages[-1]["callback_token"]

    # Attach fallback candidate into candidate_queue to test automatic cascading
    from app.models.substitute_offer import SubstituteOffer
    offer1 = (await async_db_session.execute(select(SubstituteOffer).where(SubstituteOffer.id == req_res["offer_id"]))).scalar_one()
    offer1.candidate_queue = [
        {"id": cand2.id, "name": cand2.name}
    ]
    await async_db_session.commit()

    # Inbound Webhook: Candidate 1 declines with "REJECT"
    decline_res = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={
            "From": f"whatsapp:{cand1.phone}",
            "Body": f"REJECT {token1}"
        }
    )

    assert decline_res["status"] == "RESPONSE_QUEUED"
    processed_decline = await _process_response(async_db_session, req_res["offer_id"])
    assert processed_decline["status"] == "CASCADED"
    assert processed_decline["action"] == "REJECT"
    assert processed_decline["rejected_by"] == cand1.name
    assert processed_decline["next_offer"]["candidate_name"] == cand2.name
    child_offer_id = processed_decline["next_offer"]["offer_id"]
    assert child_offer_id != req_res["offer_id"]
    await _deliver_offer(async_db_session, child_offer_id)
    token2 = adapter.dispatched_messages[-1]["callback_token"]
    assert token2 != token1

    # Verify Candidate 2 has now received an active PENDING request
    offer2 = (await async_db_session.execute(select(SubstituteOffer).where(SubstituteOffer.id == child_offer_id))).scalar_one()
    assert offer2.status == "PENDING"
    assert offer2.candidate_name == cand2.name

    # A replay of the first candidate's decline must not cascade again or
    # send another request to the next candidate.
    message_count_after_cascade = len(adapter.dispatched_messages)
    replay_decline = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={"From": f"whatsapp:{cand1.phone}", "Body": f"REJECT {token1}"},
    )
    assert replay_decline["status"] == "ALREADY_PROCESSED"
    assert replay_decline["current_status"] == "CASCADED"
    assert len(adapter.dispatched_messages) == message_count_after_cascade

    # Now Candidate 2 accepts via "ACCEPT"
    accept_res = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={
            "From": f"whatsapp:{cand2.phone}",
            "token": token2,
            "action": "ACCEPT"
        }
    )
    assert accept_res["status"] == "RESPONSE_QUEUED"
    processed_accept = await _process_response(async_db_session, child_offer_id)
    assert processed_accept["status"] == "CONFIRMED"
    assert processed_accept["substitute_name"] == cand2.name
    await _deliver_offer(async_db_session, child_offer_id, "CONFIRMATION")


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
async def test_whatsapp_substitute_rest_api(setup_notification_adapter, sample_timetable_data, async_db_session, monkeypatch, synthetic_approved_policy_authority):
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
    # Inbound callbacks are provider ingress authenticated by HMAC and the
    # durable tenant token; the process-wide default must not disable them.
    monkeypatch.setenv("WHATSAPP_GATEWAY_MODE", "console")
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
            assert data["status"] == "REQUEST_QUEUED"
            assert data["token"] == f"offer-{data['offer_id']}"
            assert "phone" not in data
            await _deliver_offer(async_db_session, data["offer_id"])
            token = adapter.dispatched_messages[-1]["callback_token"]
            assert token.startswith("V1.")

            # 2. Query pending requests
            list_resp = await client.get("/api/v1/agent/substitute/pending-requests", headers=auth_headers)
            assert list_resp.status_code == 200
            list_data = list_resp.json()
            assert list_data["total_pending"] >= 1
            assert any(r["token"] == data["token"] for r in list_data["requests"])

            # 3. Simulate WhatsApp webhook reply
            hook_payload = {"From": f"whatsapp:{f2.phone}", "Body": f"YES {token}"}
            raw_body = json.dumps(hook_payload, separators=(",", ":")).encode("utf-8")
            signature = hmac.new(webhook_secret.encode("utf-8"), raw_body, hashlib.sha512).hexdigest()
            missing_signature = await client.post(
                "/api/v1/agent/substitute/webhook",
                content=raw_body,
                headers={"Content-Type": "application/json"},
            )
            assert missing_signature.status_code == 401
            invalid_signature = await client.post(
                "/api/v1/agent/substitute/confirm-whatsapp",
                content=raw_body,
                headers={"Content-Type": "application/json", "X-Webhook-Hmac": "0" * 128, "X-Webhook-Hmac-Algorithm": "sha512"},
            )
            assert invalid_signature.status_code == 401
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
            assert hook_data["status"] == "RESPONSE_QUEUED"
            processed = await _process_response(async_db_session, data["offer_id"])
            assert processed["status"] == "CONFIRMED"
            await _deliver_offer(async_db_session, data["offer_id"], "CONFIRMATION")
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
async def test_waha_poll_vote_flow(async_db_session, setup_notification_adapter, sample_timetable_data, synthetic_approved_policy_authority):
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
    assert request_res["status"] == "REQUEST_QUEUED"
    await _deliver_offer(async_db_session, request_res["offer_id"])
    token = adapter.dispatched_messages[-1]["callback_token"]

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

    assert process_res["status"] == "RESPONSE_QUEUED"
    processed = await _process_response(async_db_session, request_res["offer_id"])
    assert processed["status"] == "CONFIRMED"
    assert processed["action"] == "ACCEPT"
    assert processed["entry_id"] == entry.id
    assert processed["substitute_faculty_id"] == substitute.id

    # 4. Verify DB was updated
    await async_db_session.refresh(entry)
    assert substitute.id in entry.faculty_ids


@pytest.mark.asyncio
async def test_durable_callback_rejects_tenant_tampering_wrong_sender_and_expiry(
    async_db_session, setup_notification_adapter, sample_timetable_data, synthetic_approved_policy_authority, monkeypatch
):
    class _DeliveredAdapter(ConsoleNotificationAdapter):
        async def send_substitute_request(self, *args, **kwargs):
            res = await super().send_substitute_request(*args, **kwargs)
            return {**res, "status": "DISPATCHED_WAHA", "message_id": "test-waha-msg-1"}

    adapter = _DeliveredAdapter()
    set_notification_gateway(adapter)
    entry = sample_timetable_data["entry"]
    absent = sample_timetable_data["f1"]
    substitute = sample_timetable_data["f2"]
    request = await SubstituteDispatcher.request_substitute_via_whatsapp(
        db=async_db_session,
        session_id=sample_timetable_data["session"].id,
        entry_id=entry.id,
        substitute_faculty_id=substitute.id,
        original_faculty_name=absent.name,
    )
    await _deliver_offer(async_db_session, request["offer_id"])
    token = adapter.dispatched_messages[-1]["callback_token"]
    from app.models.substitute_offer import SubstituteOffer
    offer = (await async_db_session.execute(select(SubstituteOffer).where(
        SubstituteOffer.id == request["offer_id"]
    ))).scalar_one()

    altered = token.split(".")
    altered[2] = "2" if altered[2] != "2" else "3"
    with pytest.raises(ValueError, match="No matching pending substitute offer"):
        await SubstituteDispatcher.handle_whatsapp_webhook(
            db=async_db_session,
            payload={"From": substitute.phone, "token": ".".join(altered), "action": "ACCEPT"},
        )

    wrong_sender = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={"From": "+19995550999", "token": token, "action": "ACCEPT"},
    )
    assert wrong_sender["status"] == "NOT_FOUND"
    await async_db_session.refresh(offer)
    assert offer.status == "PENDING"
    assert offer.response_action is None

    import app.services.substitute_offer_service as offer_service
    real_datetime = offer_service.datetime
    class ExpiredClock(real_datetime):
        @classmethod
        def now(cls, tz=None):
            expiry = offer.expires_at
            future = expiry + datetime.timedelta(seconds=1)
            if future.tzinfo is None:
                future = future.replace(tzinfo=datetime.timezone.utc)
            return future if tz else future.replace(tzinfo=None)
    monkeypatch.setattr(offer_service, "datetime", ExpiredClock)
    expired = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={"From": substitute.phone, "token": token, "action": "ACCEPT"},
    )
    assert expired["status"] == "EXPIRED"
    await async_db_session.refresh(offer)
    assert offer.status == "EXPIRED"
    assert adapter.dispatched_messages[0]["callback_token"] == token


@pytest.mark.asyncio
async def test_durable_callback_source_snapshot_change_fails_closed(
    async_db_session, setup_notification_adapter, sample_timetable_data, synthetic_approved_policy_authority
):
    class _DeliveredAdapter(ConsoleNotificationAdapter):
        async def send_substitute_request(self, *args, **kwargs):
            res = await super().send_substitute_request(*args, **kwargs)
            return {**res, "status": "DISPATCHED_WAHA", "message_id": "test-waha-msg-2"}

    adapter = _DeliveredAdapter()
    set_notification_gateway(adapter)
    entry = sample_timetable_data["entry"]
    absent = sample_timetable_data["f1"]
    substitute = sample_timetable_data["f2"]
    request = await SubstituteDispatcher.request_substitute_via_whatsapp(
        db=async_db_session,
        session_id=sample_timetable_data["session"].id,
        entry_id=entry.id,
        substitute_faculty_id=substitute.id,
        original_faculty_name=absent.name,
    )
    await _deliver_offer(async_db_session, request["offer_id"])
    token = adapter.dispatched_messages[-1]["callback_token"]
    before_faculty_ids = list(entry.faculty_ids)
    entry.version_token = int(entry.version_token or 1) + 1
    await async_db_session.commit()
    queued = await SubstituteDispatcher.handle_whatsapp_webhook(
        db=async_db_session,
        payload={"From": substitute.phone, "token": token, "action": "ACCEPT"},
    )
    assert queued["status"] == "RESPONSE_QUEUED"
    result = await _process_response(async_db_session, request["offer_id"])
    assert result["status"] == "RESPONSE_FAILED"
    assert result["reason"] == "SOURCE_VERSION_CHANGED"
    await async_db_session.refresh(entry)
    assert list(entry.faculty_ids) == before_faculty_ids


@pytest.mark.asyncio
async def test_absence_endpoint_does_not_invent_candidates_without_matching_timetable(
    async_db_session, sample_timetable_data
):
    from fastapi import HTTPException
    from app.api.v1.substitute import AbsenceLogRequest, log_faculty_absence_and_dispatch

    with pytest.raises(HTTPException) as error:
        await log_faculty_absence_and_dispatch(
            AbsenceLogRequest(
                faculty_id=sample_timetable_data["f2"].id,
                absence_date="2026-10-05",  # Monday P3 exists, but this faculty has no matching entry.
                impacted_periods=[3],
            ),
            async_db_session,
            {"institution_id": int(async_db_session.info.get("institution_id") or 1)},
        )
    assert error.value.status_code == 409
    assert "no scheduled timetable entries" in error.value.detail


@pytest.mark.asyncio
async def test_absence_endpoint_accepts_dynamic_calendar_period_and_span_overlap(
    async_db_session, sample_timetable_data, monkeypatch
):
    from app.api.v1.substitute import AbsenceLogRequest, log_faculty_absence_and_dispatch
    from app.models.time_slot import TimeSlot
    from app.services.substitute_dispatcher import SubstituteDispatcher

    entry = sample_timetable_data["entry"]
    version = sample_timetable_data["version"]
    slot = await async_db_session.get(TimeSlot, entry.time_slot_id)
    slot.period = 9
    entry.span_periods = 2
    version.period_config_snapshot = {
        "schema_version": 1,
        "teaching_slots": [
            {"day": "MON", "period": 9, "is_blocked": False},
            {"day": "MON", "period": 10, "is_blocked": False},
        ],
    }
    await async_db_session.flush()

    async def create_offer(**kwargs):
        return {
            "offer_id": 9001,
            "substitute_faculty_id": sample_timetable_data["f2"].id,
            "dispatch_record": {"status": "QUEUED"},
        }

    monkeypatch.setattr(SubstituteDispatcher, "request_substitute_via_whatsapp", create_offer)
    response = await log_faculty_absence_and_dispatch(
        AbsenceLogRequest(
            faculty_id=sample_timetable_data["f1"].id,
            absence_date="2026-10-05",  # Monday
            impacted_periods=[10],  # Overlaps the second period of the P9-P10 class.
        ),
        async_db_session,
        {"institution_id": int(async_db_session.info.get("institution_id") or 1)},
    )

    assert response.impacted_periods == [10]
    assert response.candidates_notified[0].faculty_id == sample_timetable_data["f2"].id


@pytest.mark.asyncio
async def test_gateway_mode_is_persisted_for_independent_worker_sessions(async_db_session):
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from app.api.v1.agent import get_whatsapp_gateway_status, set_whatsapp_gateway_mode
    from app.models.institution import Institution
    from app.services.notification_gateway import WAHAWhatsAppAdapter
    from app.services.whatsapp_gateway_settings import (
        get_tenant_notification_gateway,
        set_tenant_gateway_mode,
    )

    result = await set_whatsapp_gateway_mode(
        {"mode": "console"},
        async_db_session,
        {"institution_id": 1},
    )
    assert result["mode"] == "console"
    assert result["adapter"] == "ConsoleNotificationAdapter"
    status = await get_whatsapp_gateway_status(
        async_db_session,
        {"institution_id": 1},
    )
    assert status["mode"] == "console"

    # A fresh session models a Celery worker process with no shared Python globals.
    worker_session_factory = async_sessionmaker(
        async_db_session.bind,
        expire_on_commit=False,
    )
    async_db_session.add(Institution(id=2, name="Other Test Institution", short_name="TEST2"))
    await async_db_session.commit()
    async with worker_session_factory() as worker_db:
        worker_db.info["institution_id"] = 1
        gateway = await get_tenant_notification_gateway(worker_db, 1)

    assert isinstance(gateway, ConsoleNotificationAdapter)

    async with worker_session_factory() as other_tenant_db:
        other_tenant_db.info["institution_id"] = 2
        other_tenant_gateway = await set_tenant_gateway_mode(other_tenant_db, 2, "waha")
        assert isinstance(other_tenant_gateway, WAHAWhatsAppAdapter)

    async with worker_session_factory() as other_worker_db:
        other_worker_db.info["institution_id"] = 2
        other_tenant_gateway = await get_tenant_notification_gateway(other_worker_db, 2)

    assert isinstance(other_tenant_gateway, WAHAWhatsAppAdapter)


@pytest.mark.asyncio
async def test_invalid_persisted_gateway_mode_fails_closed(async_db_session):
    from app.models.system_setting import SystemSetting
    from app.services.whatsapp_gateway_settings import get_tenant_notification_gateway

    async_db_session.add(SystemSetting(
        institution_id=1,
        key="whatsapp_gateway",
        value={"mode": "unknown"},
    ))
    await async_db_session.commit()

    with pytest.raises(ValueError, match="Persisted WhatsApp gateway mode is invalid"):
        await get_tenant_notification_gateway(async_db_session, 1)


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_substitute_management_routes_deny_student_role(monkeypatch):
    from httpx import ASGITransport, AsyncClient
    from main import app
    from app.core.auth import get_current_user
    from app.core.database import get_db, establish_tenant_context

    async def student():
        return {"sub": "student@vfstr.ac.in", "role": "STUDENT", "institution_id": 1, "dept_id": 1}

    async def tenant_context():
        yield

    async def empty_db():
        yield None

    app.dependency_overrides[get_current_user] = student
    app.dependency_overrides[establish_tenant_context] = tenant_context
    app.dependency_overrides[get_db] = empty_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            probes = [
                ("GET", "/api/v1/agent/substitute/pending-requests", None),
                ("GET", "/api/v1/agent/whatsapp/status", None),
                ("POST", "/api/v1/agent/whatsapp/mode", {"mode": "console"}),
                ("POST", "/api/v1/agent/whatsapp/test-message", {"phone": "+919999999999"}),
                ("POST", "/api/v1/substitute/absence", {"faculty_id": 1, "absence_date": "2026-10-05", "impacted_periods": [1]}),
                ("GET", "/api/v1/substitute/dispatches", None),
            ]
            for method, path, payload in probes:
                response = await client.request(method, path, json=payload)
                assert response.status_code == 403, f"{method} {path}: {response.status_code} {response.text}"
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(establish_tenant_context, None)
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_global_waha_session_controls_deny_institution_admin(monkeypatch):
    from httpx import ASGITransport, AsyncClient
    from main import app
    from app.core.auth import create_access_token, get_current_user
    from app.core.database import establish_tenant_context
    from app.core.redis_cache import RedisCacheManager

    class SharedTestRedis:
        async def get(self, _key):
            return None

    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(lambda: SharedTestRedis()))

    async def institution_admin():
        return {"sub": "admin@example.test", "role": "INSTITUTION_ADMIN", "institution_id": 1}

    async def trusted_test_tenant_context():
        yield

    app.dependency_overrides[get_current_user] = institution_admin
    app.dependency_overrides[establish_tenant_context] = trusted_test_tenant_context
    headers = {"Authorization": f"Bearer {create_access_token({'sub': 'admin@example.test', 'role': 'INSTITUTION_ADMIN', 'institution_id': 1})}"}
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            qr = await client.get("/api/v1/agent/whatsapp/qr", headers=headers)
            restart = await client.post("/api/v1/agent/whatsapp/restart", headers=headers)
        assert qr.status_code == 403
        assert restart.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(establish_tenant_context, None)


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


@pytest.mark.asyncio
async def test_caller_phone_cannot_replace_missing_registered_phone(async_db_session, setup_notification_adapter, sample_timetable_data):
    substitute = sample_timetable_data["f2"]
    substitute.phone = None
    await async_db_session.commit()
    with pytest.raises(ValueError, match="verified registered phone"):
        await SubstituteDispatcher.request_substitute_via_whatsapp(
            async_db_session,
            sample_timetable_data["session"].id,
            sample_timetable_data["entry"].id,
            substitute.id,
            phone_number="+919999999999",
            original_faculty_name=sample_timetable_data["f1"].name,
        )
    assert setup_notification_adapter.dispatched_messages == []


@pytest.mark.asyncio
async def test_expired_queued_offer_is_not_sent(async_db_session, setup_notification_adapter, sample_timetable_data):
    from sqlalchemy import select
    from app.models.substitute_offer import SubstituteOffer, SubstituteOfferOutbox

    request = await SubstituteDispatcher.request_substitute_via_whatsapp(
        async_db_session,
        sample_timetable_data["session"].id,
        sample_timetable_data["entry"].id,
        sample_timetable_data["f2"].id,
        original_faculty_name=sample_timetable_data["f1"].name,
    )
    offer = (await async_db_session.execute(select(SubstituteOffer).where(
        SubstituteOffer.id == request["offer_id"]
    ))).scalar_one()
    offer.expires_at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=1)
    await async_db_session.commit()

    result = await _deliver_offer(async_db_session, request["offer_id"])
    await async_db_session.refresh(offer)
    outbox = (await async_db_session.execute(select(SubstituteOfferOutbox).where(
        SubstituteOfferOutbox.offer_id == request["offer_id"],
        SubstituteOfferOutbox.message_kind == "OFFER",
    ))).scalar_one()
    assert result["status"] == "DEAD"
    assert offer.status == "EXPIRED"
    assert outbox.status == "DEAD"
    assert outbox.completed_at is not None
    assert setup_notification_adapter.dispatched_messages == []


@pytest.mark.asyncio
async def test_expired_ambiguous_offer_retry_closes_outbox_with_terminal_timestamp(
    async_db_session, sample_timetable_data,
):
    from sqlalchemy import select
    from app.models.substitute_offer import SubstituteOffer, SubstituteOfferOutbox
    from app.services.substitute_offer_service import authorize_retry

    request = await SubstituteDispatcher.request_substitute_via_whatsapp(
        async_db_session,
        sample_timetable_data["session"].id,
        sample_timetable_data["entry"].id,
        sample_timetable_data["f2"].id,
        original_faculty_name=sample_timetable_data["f1"].name,
    )
    offer = (await async_db_session.execute(select(SubstituteOffer).where(
        SubstituteOffer.id == request["offer_id"]
    ))).scalar_one()
    outbox = (await async_db_session.execute(select(SubstituteOfferOutbox).where(
        SubstituteOfferOutbox.offer_id == request["offer_id"],
        SubstituteOfferOutbox.message_kind == "OFFER",
    ))).scalar_one()
    offer.expires_at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=1)
    outbox.status = "AMBIGUOUS"
    outbox.last_error = "Provider outcome was unknown."
    await async_db_session.commit()

    with pytest.raises(ValueError, match="Expired substitute offers cannot be retried"):
        await authorize_retry(
            async_db_session,
            int(offer.institution_id),
            int(outbox.id),
            confirmed_not_delivered=True,
            reason="Provider confirmed no message was sent",
        )

    await async_db_session.refresh(offer)
    await async_db_session.refresh(outbox)
    assert offer.status == "EXPIRED"
    assert outbox.status == "DEAD"
    assert outbox.last_error == "Offer expired before operator-authorized retry."
    assert outbox.completed_at is not None


@pytest.mark.asyncio
async def test_accept_deadlock_keeps_callback_queued_for_retry(
    async_db_session, setup_notification_adapter, sample_timetable_data,
    synthetic_approved_policy_authority, monkeypatch,
):
    from sqlalchemy import select
    from app.models.substitute_offer import SubstituteOffer
    from app.services.substitute_offer_service import RetryableSubstituteResponseError

    # This workflow needs a real provider acknowledgement before a candidate
    # can reply. The default console fixture is intentionally non-actionable.
    original_send = setup_notification_adapter.send_substitute_request

    async def send_confirmed(*args, **kwargs):
        result = await original_send(*args, **kwargs)
        result["status"] = "DISPATCHED_WAHA"
        return result

    setup_notification_adapter.send_substitute_request = send_confirmed

    request = await SubstituteDispatcher.request_substitute_via_whatsapp(
        async_db_session,
        sample_timetable_data["session"].id,
        sample_timetable_data["entry"].id,
        sample_timetable_data["f2"].id,
        original_faculty_name=sample_timetable_data["f1"].name,
    )
    await _deliver_offer(async_db_session, request["offer_id"])
    token = setup_notification_adapter.dispatched_messages[-1]["callback_token"]
    queued = await SubstituteDispatcher.handle_whatsapp_webhook(
        async_db_session,
        {"From": sample_timetable_data["f2"].phone, "Body": f"YES {token}"},
    )
    assert queued["status"] == "RESPONSE_QUEUED"

    class DeadlockError(Exception):
        sqlstate = "40P01"

    async def fail_dispatch(**kwargs):
        raise DeadlockError("synthetic PostgreSQL deadlock")

    monkeypatch.setattr(SubstituteDispatcher, "dispatch_substitute", staticmethod(fail_dispatch))
    with pytest.raises(RetryableSubstituteResponseError):
        await _process_response(async_db_session, request["offer_id"])

    offer = (await async_db_session.execute(select(SubstituteOffer).where(
        SubstituteOffer.id == request["offer_id"]
    ))).scalar_one()
    assert offer.status == "RESPONSE_QUEUED"
    assert offer.response_action == "ACCEPT"
