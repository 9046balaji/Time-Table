from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api.v1 import timetable
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.constraints import TenantSetNullForeignKeyConstraint
from app.models.department import Department
from app.models.notification import (
    NotificationDispatch,
    NotificationRecipient,
    NotificationStatus,
    TimetableChangeSet,
)
from app.models.section import Section
from app.models.timetable import TimetableVersion
from app.services.export_service import ExportService
from app.services.notifications.targeted_notification_agent import TargetedTimetableNotificationAgent


async def _seed_version(async_db_session):
    dept = Department(institution_id=1, code="NTD", name="Notif Test Dept")
    year = AcademicYear(institution_id=1, year=2039, semester=1, label="Notif Test AY")
    async_db_session.add_all([dept, year])
    await async_db_session.flush()

    branch = Branch(institution_id=1, code="NTB", name="Notif Test Branch", dept_id=dept.id)
    async_db_session.add(branch)
    await async_db_session.flush()

    section = Section(
        institution_id=1,
        name="NT-SEC-A",
        label="A",
        year_level=2,
        branch_id=branch.id,
        academic_year_id=year.id,
        strength=50,
        is_active=True,
        whatsapp_chat_id="120363000000000001@g.us",
    )
    version = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label="V7",
        source="MANUAL",
        is_current=False,
    )
    async_db_session.add_all([section, version])
    await async_db_session.commit()
    await async_db_session.refresh(section)
    await async_db_session.refresh(version)
    return section, version


@pytest.mark.no_db
def test_notification_dispatch_version_fk_is_tenant_set_null_with_snapshot():
    version_col = NotificationDispatch.__table__.c.version_id
    snapshot_col = NotificationDispatch.__table__.c.version_snapshot
    assert version_col.nullable is True
    assert snapshot_col.nullable is True

    constraints = {c.name: c for c in NotificationDispatch.__table__.foreign_key_constraints}
    fk = constraints["fk_notification_dispatches_version_tenant"]
    assert isinstance(fk, TenantSetNullForeignKeyConstraint)
    assert fk.set_null_columns == ("version_id",)
    assert fk.ondelete == "SET NULL"
    assert tuple(col.name for col in fk.columns) == ("institution_id", "version_id")


@pytest.mark.asyncio
@pytest.mark.parametrize("gateway_behavior", ["raises", "returns_unknown", "provider_accepts"])
async def test_dispatch_change_set_keeps_unconfirmed_gateway_outcome_reconcilable(
    async_db_session, monkeypatch, gateway_behavior
):
    section, version = await _seed_version(async_db_session)
    change_set = TimetableChangeSet(
        institution_id=version.institution_id,
        version_id=version.id,
        trigger_source="apply_timetable_change",
        before_entries=[{
            "section_id": section.id,
            "section": section.name,
            "day": "MON",
            "period": 1,
            "subject": "CS101",
            "faculty": "",
            "room": "R101",
        }],
        after_entries=[{
            "section_id": section.id,
            "section": section.name,
            "day": "MON",
            "period": 2,
            "subject": "CS101",
            "faculty": "",
            "room": "R101",
        }],
        status="PROCESSING",
    )
    async_db_session.add(change_set)
    await async_db_session.commit()
    await async_db_session.refresh(change_set)

    async def fake_pdf(*_args, **_kwargs):
        return b"%PDF-1.4\n%test\n"

    observed_pre_send_status = []

    class CrashingGateway:
        async def send_document(self, **_kwargs):
            # Verify PENDING intent row is already committed before gateway call
            rec = (await async_db_session.execute(select(NotificationRecipient))).scalar_one()
            observed_pre_send_status.append(rec.status)
            if gateway_behavior == "raises":
                raise RuntimeError("synthetic gateway crash mid-send")
            if gateway_behavior == "provider_accepts":
                return {"status": "DISPATCHED_WAHA", "message_id": "provider-accepted-1"}
            return {
                "status": "OUTCOME_UNKNOWN",
                "error": "synthetic provider timeout after acceptance",
            }

    async def fake_get_gateway(_db):
        return CrashingGateway()

    monkeypatch.setattr(ExportService, "generate_single_section_pdf", fake_pdf)
    monkeypatch.setattr(
        "app.services.whatsapp_gateway_settings.get_session_notification_gateway",
        fake_get_gateway,
    )

    change_set._persist_dispatch_link = True
    result = await TargetedTimetableNotificationAgent.dispatch_change_set(async_db_session, change_set)
    assert result["status"] == "PROCESSING"
    assert result["pending_count"] == 1
    assert result["failed_count"] == 0
    assert result["outcome_unknown"] is (gateway_behavior != "provider_accepts")
    assert result["delivery_confirmation_pending"] is (gateway_behavior == "provider_accepts")
    assert result["accepted_count"] == int(gateway_behavior == "provider_accepts")
    assert observed_pre_send_status == [NotificationStatus.PENDING]

    dispatch = (await async_db_session.execute(select(NotificationDispatch))).scalar_one()
    assert dispatch.version_id == version.id
    assert dispatch.version_snapshot is not None
    assert dispatch.version_snapshot["version_id"] == version.id
    assert dispatch.version_snapshot["version_label"] == "V7"

    recipients = (
        await async_db_session.execute(
            select(NotificationRecipient).where(NotificationRecipient.dispatch_id == dispatch.id)
        )
    ).scalars().all()
    assert len(recipients) == 1
    assert recipients[0].status == NotificationStatus.PENDING
    if gateway_behavior == "provider_accepts":
        assert recipients[0].delivery_proof["provider_accepted"] is True
        assert recipients[0].delivery_proof["delivery_confirmed"] is False
        assert dispatch.metadata_json["phase"] == "DELIVERY_UNCONFIRMED"
    else:
        assert recipients[0].delivery_proof["outcome_unknown"] is True
        assert dispatch.metadata_json["phase"] == "OUTCOME_UNKNOWN"
    assert dispatch.dispatch_completed_at is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("include_prior_failure", "expected_status"),
    [(False, "SENT"), (True, "PARTIAL")],
)
async def test_reconcile_processing_change_set_updates_recipients_and_blocks_duplicate(
    async_db_session, include_prior_failure, expected_status
):
    _section, version = await _seed_version(async_db_session)
    dispatch = NotificationDispatch(
        institution_id=version.institution_id,
        version_id=version.id,
        version_snapshot={"version_id": version.id, "version_label": version.version_label},
        trigger_source="apply_timetable_change",
        total_recipients=2 if include_prior_failure else 1,
        delivered_count=0,
        failed_count=0,
        metadata_json={"phase": "INTENT_RECORDED"},
    )
    async_db_session.add(dispatch)
    await async_db_session.flush()

    recipient = NotificationRecipient(
        institution_id=version.institution_id,
        dispatch_id=dispatch.id,
        stakeholder_type="SECTION",
        stakeholder_id="NT-SEC-A",
        stakeholder_name="NT-SEC-A",
        status=NotificationStatus.PENDING,
        delivery_proof={"intent_recorded_at": datetime.now(timezone.utc).isoformat()},
    )
    async_db_session.add(recipient)
    await async_db_session.flush()
    prior_failed_recipient = None
    if include_prior_failure:
        prior_failed_recipient = NotificationRecipient(
            institution_id=version.institution_id,
            dispatch_id=dispatch.id,
            stakeholder_type="FACULTY",
            stakeholder_id="prior-failure-faculty",
            stakeholder_name="Prior failure",
            status=NotificationStatus.FAILED,
            error_detail="No valid destination before dispatch",
        )
        async_db_session.add(prior_failed_recipient)
        await async_db_session.flush()

    change_set = TimetableChangeSet(
        institution_id=version.institution_id,
        version_id=version.id,
        trigger_source="apply_timetable_change",
        before_entries=[],
        after_entries=[],
        status="PROCESSING",
        dispatch_id=dispatch.id,
    )
    async_db_session.add(change_set)
    await async_db_session.commit()

    response = await timetable.reconcile_timetable_change_notification(
        change_set.id,
        payload={
            "resolution": "MARK_SENT",
            "operator_note": "Confirmed delivered in provider dashboard",
            "recipient_outcomes": [
                {
                    "recipient_id": recipient.id,
                    "status": "DELIVERED",
                    "provider_message_id": "wamid.12345",
                }
            ],
        },
        db=async_db_session,
        current_user={"email": "admin@vfstr.ac.in", "role": "ADMIN"},
    )
    assert response["status"] == expected_status
    assert response["outcome_unknown"] is False
    assert response["updated_recipients"] == 1

    await async_db_session.refresh(recipient)
    await async_db_session.refresh(dispatch)
    assert recipient.status == NotificationStatus.DELIVERED
    assert recipient.delivery_proof["message_id"] == "wamid.12345"
    assert recipient.delivery_proof["reconciled_by"] == "admin@vfstr.ac.in"
    assert dispatch.delivered_count == 1
    assert dispatch.failed_count == int(include_prior_failure)
    if prior_failed_recipient is not None:
        await async_db_session.refresh(prior_failed_recipient)
        assert prior_failed_recipient.status == NotificationStatus.FAILED

    with pytest.raises(HTTPException) as duplicate_exc:
        await timetable.reconcile_timetable_change_notification(
            change_set.id,
            payload={"resolution": "MARK_FAILED"},
            db=async_db_session,
            current_user={"email": "admin@vfstr.ac.in", "role": "ADMIN"},
        )
    assert duplicate_exc.value.status_code == 409


async def _seed_waha_ack_recipient(async_db_session, message_id="true_919876543210@c.us_TEST_ACK"):
    section, version = await _seed_version(async_db_session)
    dispatch = NotificationDispatch(
        institution_id=version.institution_id,
        version_id=version.id,
        version_snapshot={"version_id": version.id},
        trigger_source="apply_timetable_change",
        total_recipients=1,
        metadata_json={"phase": "DELIVERY_UNCONFIRMED", "pending_count": 1},
    )
    async_db_session.add(dispatch)
    await async_db_session.flush()
    recipient = NotificationRecipient(
        institution_id=version.institution_id,
        dispatch_id=dispatch.id,
        stakeholder_type="SECTION",
        stakeholder_id=section.name,
        stakeholder_name=section.name,
        channel="WHATSAPP",
        status=NotificationStatus.PENDING,
        delivery_proof={"message_id": message_id, "provider_accepted": True},
    )
    change_set = TimetableChangeSet(
        institution_id=version.institution_id,
        version_id=version.id,
        trigger_source="apply_timetable_change",
        before_entries=[],
        after_entries=[],
        status="PROCESSING",
        dispatch_id=dispatch.id,
    )
    async_db_session.add_all([recipient, change_set])
    await async_db_session.commit()
    return recipient, dispatch, change_set


@pytest.mark.asyncio
async def test_signed_waha_device_ack_marks_matching_recipient_delivered(
    async_db_session, monkeypatch
):
    import hashlib
    import hmac
    import json
    from starlette.requests import Request
    from app.api.v1.agent import handle_substitute_whatsapp_webhook

    message_id = "true_919876543210@c.us_TEST_DEVICE_ACK"
    recipient, dispatch, change_set = await _seed_waha_ack_recipient(
        async_db_session, message_id
    )
    secret = "focused-test-webhook-secret"
    monkeypatch.setenv("WAHA_WEBHOOK_HMAC_KEY", secret)
    payload = {
        "event": "message.ack",
        "session": "default",
        "engine": "NOWEB",
        "payload": {
            "id": message_id,
            "fromMe": True,
            "ack": 2,
            "ackName": "DEVICE",
        },
    }
    body = json.dumps(payload).encode("utf-8")
    signature = hmac.new(secret.encode("utf-8"), body, hashlib.sha512).hexdigest()
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/v1/agent/substitute/webhook",
        "raw_path": b"/api/v1/agent/substitute/webhook",
        "query_string": b"",
        "headers": [
            (b"x-webhook-hmac", signature.encode("ascii")),
            (b"x-webhook-hmac-algorithm", b"sha512"),
        ],
        "client": ("127.0.0.1", 12345),
        "server": ("test", 80),
    }

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    response = await handle_substitute_whatsapp_webhook(
        request=Request(scope, receive), db=async_db_session
    )

    assert response["status"] == "UPDATED"
    assert response["recipient_status"] == "DELIVERED"
    await async_db_session.refresh(recipient)
    await async_db_session.refresh(dispatch)
    await async_db_session.refresh(change_set)
    assert recipient.status == NotificationStatus.DELIVERED
    assert recipient.delivery_proof["provider_ack_name"] == "DEVICE"
    assert recipient.sent_at is not None
    assert dispatch.delivered_count == 1
    assert dispatch.dispatch_completed_at is not None
    assert change_set.status == "SENT"


@pytest.mark.asyncio
async def test_waha_ack_progress_is_monotonic_and_duplicate_is_ignored(async_db_session):
    from app.services.notifications.waha_ack_reconciliation import reconcile_waha_message_ack

    message_id = "true_919876543210@c.us_TEST_READ_ACK"
    recipient, _dispatch, _change_set = await _seed_waha_ack_recipient(
        async_db_session, message_id
    )
    envelope = {
        "event": "message.ack",
        "session": "default",
        "payload": {"id": message_id, "fromMe": True, "ack": 3, "ackName": "READ"},
    }

    read_result = await reconcile_waha_message_ack(async_db_session, envelope)
    stale_result = await reconcile_waha_message_ack(
        async_db_session,
        {**envelope, "payload": {**envelope["payload"], "ack": 2, "ackName": "DEVICE"}},
    )
    stale_error = await reconcile_waha_message_ack(
        async_db_session,
        {**envelope, "payload": {**envelope["payload"], "ack": -1, "ackName": "ERROR"}},
    )

    await async_db_session.refresh(recipient)
    assert read_result["recipient_status"] == "ACKNOWLEDGED"
    assert stale_result["status"] == "IGNORED"
    assert stale_error["status"] == "IGNORED"
    assert recipient.status == NotificationStatus.ACKNOWLEDGED
    assert recipient.delivery_proof["provider_ack_name"] == "READ"
    assert recipient.acknowledged_at is not None


@pytest.mark.asyncio
async def test_waha_error_ack_marks_pending_recipient_failed(async_db_session):
    from app.services.notifications.waha_ack_reconciliation import reconcile_waha_message_ack

    message_id = "true_919876543210@c.us_TEST_ERROR_ACK"
    recipient, _dispatch, change_set = await _seed_waha_ack_recipient(
        async_db_session, message_id
    )
    server_ack = {
        "event": "message.ack",
        "session": "default",
        "payload": {"id": message_id, "fromMe": True, "ack": 1, "ackName": "SERVER"},
    }
    await reconcile_waha_message_ack(async_db_session, server_ack)
    result = await reconcile_waha_message_ack(
        async_db_session,
        {**server_ack, "payload": {**server_ack["payload"], "ack": -1, "ackName": "ERROR"}},
    )

    await async_db_session.refresh(recipient)
    await async_db_session.refresh(change_set)
    assert result["recipient_status"] == "FAILED"
    assert recipient.status == NotificationStatus.FAILED
    assert change_set.status == "FAILED"


@pytest.mark.asyncio
async def test_waha_ack_refuses_ambiguous_message_id_and_inbound_event(async_db_session):
    from app.services.notifications.waha_ack_reconciliation import reconcile_waha_message_ack

    message_id = "true_919876543210@c.us_TEST_DUPLICATE_ACK"
    recipient, dispatch, _change_set = await _seed_waha_ack_recipient(
        async_db_session, message_id
    )
    duplicate = NotificationRecipient(
        institution_id=recipient.institution_id,
        dispatch_id=dispatch.id,
        stakeholder_type="FACULTY",
        stakeholder_id="faculty-duplicate",
        stakeholder_name="Duplicate synthetic recipient",
        channel="WHATSAPP",
        status=NotificationStatus.PENDING,
        delivery_proof={"message_id": message_id, "provider_accepted": True},
    )
    async_db_session.add(duplicate)
    await async_db_session.commit()

    ambiguous = await reconcile_waha_message_ack(
        async_db_session,
        {
            "event": "message.ack",
            "session": "default",
            "payload": {"id": message_id, "fromMe": True, "ack": 2, "ackName": "DEVICE"},
        },
    )
    inconsistent = await reconcile_waha_message_ack(
        async_db_session,
        {
            "event": "message.ack",
            "session": "default",
            "payload": {"id": message_id, "fromMe": False, "ack": 2, "ackName": "READ"},
        },
    )

    await async_db_session.refresh(recipient)
    await async_db_session.refresh(duplicate)
    assert ambiguous["status"] == "IGNORED"
    assert "multiple recipients" in ambiguous["reason"]
    assert inconsistent["status"] == "IGNORED"
    assert recipient.status == NotificationStatus.PENDING
    assert duplicate.status == NotificationStatus.PENDING
