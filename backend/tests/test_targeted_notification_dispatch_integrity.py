import pytest


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_legacy_notification_dispatch_exception_stays_pending(monkeypatch):
    from app.services.notifications.blast_radius_resolver import NotificationTarget
    from app.services.notifications.targeted_notification_agent import (
        TargetedTimetableNotificationAgent,
    )

    target = NotificationTarget(
        stakeholder_type="FACULTY",
        stakeholder_id="faculty-1",
        stakeholder_name="Dr. Synthetic",
        channel="WHATSAPP",
        contact="+919876543210",
        message_body="Synthetic timetable change",
    )
    monkeypatch.setattr(
        "app.services.notifications.targeted_notification_agent.BlastRadiusResolver.resolve_targets",
        classmethod(lambda _cls, **_kwargs: [target]),
    )

    async def fail_dispatch(_targets):
        raise RuntimeError("dispatcher failed after dispatch began")

    monkeypatch.setattr(
        "app.services.notifications.targeted_notification_agent.OmnichannelDispatcher.dispatch_all",
        fail_dispatch,
    )

    result = await TargetedTimetableNotificationAgent.process_timetable_change(
        version_id=1,
        before_entries=[{
            "section": "II AIML-A", "day": "MON", "period": 3,
            "room": "601", "faculty": "Dr. Synthetic", "subject": "DS",
        }],
        after_entries=[{
            "section": "II AIML-A", "day": "MON", "period": 3,
            "room": "602", "faculty": "Dr. Synthetic", "subject": "DS",
        }],
        trigger_source="focused_test",
        faculty_registry=[],
    )

    assert result["status"] == "processing"
    assert result["targets_count"] == 1
    assert result["pending_count"] == 1
    assert result["failed_count"] == 0
    assert result["outcome_unknown"] is True


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_legacy_notification_partial_results_preserve_unreported_recipient(monkeypatch):
    from app.services.notifications.blast_radius_resolver import NotificationTarget
    from app.services.notifications.targeted_notification_agent import (
        TargetedTimetableNotificationAgent,
    )

    targets = [
        NotificationTarget(
            stakeholder_type="FACULTY",
            stakeholder_id=f"faculty-{index}",
            stakeholder_name=f"Dr. Synthetic {index}",
            channel="WHATSAPP",
            contact=f"+91987654321{index}",
            message_body="Synthetic timetable change",
        )
        for index in (1, 2)
    ]
    monkeypatch.setattr(
        "app.services.notifications.targeted_notification_agent.BlastRadiusResolver.resolve_targets",
        classmethod(lambda _cls, **_kwargs: targets),
    )

    async def partial_dispatch(_targets):
        return [{"status": "delivered", "message_id": "msg-1"}]

    monkeypatch.setattr(
        "app.services.notifications.targeted_notification_agent.OmnichannelDispatcher.dispatch_all",
        partial_dispatch,
    )

    result = await TargetedTimetableNotificationAgent.process_timetable_change(
        version_id=1,
        before_entries=[{
            "section": "II AIML-A", "day": "MON", "period": 3,
            "room": "601", "faculty": "Dr. Synthetic", "subject": "DS",
        }],
        after_entries=[{
            "section": "II AIML-A", "day": "MON", "period": 3,
            "room": "602", "faculty": "Dr. Synthetic", "subject": "DS",
        }],
        trigger_source="focused_test",
        faculty_registry=[],
    )

    assert result["status"] == "partial"
    assert result["targets_count"] == 2
    assert result["delivered_count"] == 1
    assert result["pending_count"] == 1
    assert result["failed_count"] == 0
    assert result["outcome_unknown"] is True


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_legacy_notification_persists_unknown_recipient_as_pending(monkeypatch):
    from app.models.notification import NotificationDispatch, NotificationRecipient, NotificationStatus
    from app.services.notifications.blast_radius_resolver import NotificationTarget
    from app.services.notifications.targeted_notification_agent import (
        TargetedTimetableNotificationAgent,
    )

    target = NotificationTarget(
        stakeholder_type="FACULTY",
        stakeholder_id="faculty-1",
        stakeholder_name="Dr. Synthetic",
        channel="WHATSAPP",
        contact="+919876543210",
        message_body="Synthetic timetable change",
    )
    monkeypatch.setattr(
        "app.services.notifications.targeted_notification_agent.BlastRadiusResolver.resolve_targets",
        classmethod(lambda _cls, **_kwargs: [target]),
    )

    async def fail_dispatch(_targets):
        raise RuntimeError("dispatcher failed after dispatch began")

    monkeypatch.setattr(
        "app.services.notifications.targeted_notification_agent.OmnichannelDispatcher.dispatch_all",
        fail_dispatch,
    )

    class FakeResult:
        @staticmethod
        def scalar_one_or_none():
            return None

    class FakeDB:
        def __init__(self):
            self.rows = []
            self.committed = False

        def add(self, row):
            self.rows.append(row)

        async def execute(self, *_args, **_kwargs):
            return FakeResult()

        async def flush(self):
            return None

        async def commit(self):
            self.committed = True

        async def rollback(self):
            return None

    db = FakeDB()
    result = await TargetedTimetableNotificationAgent.process_timetable_change(
        version_id=1,
        before_entries=[{
            "section": "II AIML-A", "day": "MON", "period": 3,
            "room": "601", "faculty": "Dr. Synthetic", "subject": "DS",
        }],
        after_entries=[{
            "section": "II AIML-A", "day": "MON", "period": 3,
            "room": "602", "faculty": "Dr. Synthetic", "subject": "DS",
        }],
        trigger_source="focused_test",
        faculty_registry=[],
        db=db,
    )

    dispatch = next(row for row in db.rows if isinstance(row, NotificationDispatch))
    recipient_rows = [row for row in db.rows if isinstance(row, NotificationRecipient)]
    assert db.committed is True
    assert dispatch.dispatch_completed_at is None
    assert dispatch.metadata_json["pending_count"] == 1
    assert len(recipient_rows) == 1
    assert recipient_rows[0].status == NotificationStatus.PENDING
    assert recipient_rows[0].delivery_proof["outcome_unknown"] is True
    assert recipient_rows[0].sent_at is None
    assert result["status"] == "processing"
