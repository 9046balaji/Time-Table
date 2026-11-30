from datetime import datetime, time, timezone
import pytest
from app.services.analytics_report_schedule import (
    delivery_skip_reason,
    dispatch_report_targets,
    next_occurrence,
    recipient_ids_are_eligible,
    schedule_validation_error,
)


def test_weekly_next_run_uses_local_weekday_and_future():
    now = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)  # Sunday, after local Sunday time
    result = next_occurrence(now, "weekly", 0, None, time(9), "Asia/Kolkata")
    local = result.astimezone(__import__("zoneinfo").ZoneInfo("Asia/Kolkata"))
    assert local.weekday() == 0 and local.hour == 9 and local > now.astimezone(local.tzinfo)


def test_monthly_rejects_month_end_clamping():
    with pytest.raises(ValueError):
        next_occurrence(datetime.now(timezone.utc), "monthly", None, 31, time(9), "UTC")


def test_invalid_zone_is_rejected():
    with pytest.raises(ValueError):
        next_occurrence(datetime.now(timezone.utc), "weekly", 1, None, time(9), "Mars/Olympus")


def test_monthly_next_occurrence_skips_past_date():
    now = datetime(2026, 11, 20, 4, tzinfo=timezone.utc)
    result = next_occurrence(now, "monthly", None, 1, time(9), "UTC")
    assert result == datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo
import pytest
from app.services.analytics_report_schedule import next_occurrence


def test_dst_nonexistent_wall_time_moves_forward_by_gap():
    now = datetime(2026, 3, 2, tzinfo=timezone.utc)
    result = next_occurrence(now, "weekly", 6, None, time(2, 30), "America/New_York")
    local = result.astimezone(ZoneInfo("America/New_York"))
    assert local.date().isoformat() == "2026-03-08"
    assert (local.hour, local.minute) == (3, 30)


def test_dst_ambiguous_wall_time_uses_first_fold():
    now = datetime(2026, 10, 1, tzinfo=timezone.utc)
    result = next_occurrence(now, "weekly", 6, None, time(1, 30), "America/New_York")
    local = result.astimezone(ZoneInfo("America/New_York"))
    assert local.fold == 0


def test_schedule_api_validation_checks_consent_version_scope_and_tenant_recipient_ids():
    assert schedule_validation_error("weekly", 0, None, True, None, [1], True) is None
    assert schedule_validation_error("weekly", 0, None, True, None, [1], False) == "Explicit consent is required"
    assert schedule_validation_error("weekly", 0, None, True, None, [1, 1], True) == "Recipient list contains duplicates"
    assert schedule_validation_error("monthly", None, 1, False, 4, [1], True) is None
    assert schedule_validation_error("monthly", None, 0, False, 4, [1], True) is not None
    assert schedule_validation_error("weekly", 7, None, True, None, [1], True) is not None
    assert recipient_ids_are_eligible([11], [11])
    assert not recipient_ids_are_eligible([11], [12])


def test_api_tenant_scope_uses_verified_actor_tenant_over_request_session_metadata():
    from types import SimpleNamespace
    from app.api.v1.analytics_reports import _tenant

    assert _tenant({"institution_id": 7}, SimpleNamespace(info={"institution_id": 8})) == 7


def test_delivery_gate_requires_active_schedule_current_version_complete_audit_and_active_recipients():
    assert delivery_skip_reason(schedule_active=False, version_available=True, audit_status="complete", recipients_eligible=True) == "SCHEDULE_INACTIVE"
    assert delivery_skip_reason(schedule_active=True, version_available=False, audit_status="complete", recipients_eligible=True) == "NO_CURRENT_VERSION"
    assert delivery_skip_reason(schedule_active=True, version_available=True, audit_status="partial", recipients_eligible=True) == "COMPLETE_AUDIT_REQUIRED"
    assert delivery_skip_reason(schedule_active=True, version_available=True, audit_status="complete", recipients_eligible=False) == "RECIPIENTS_NO_LONGER_ELIGIBLE"
    assert delivery_skip_reason(schedule_active=True, version_available=True, audit_status="complete", recipients_eligible=True) is None


def test_delivery_period_has_tenant_schedule_unique_constraint():
    from app.models.analytics_report_schedule import AnalyticsReportDelivery

    constraints = [constraint for constraint in AnalyticsReportDelivery.__table__.constraints if constraint.name == "uq_analytics_report_deliveries_period"]
    assert len(constraints) == 1
    assert tuple(column.name for column in constraints[0].columns) == ("institution_id", "schedule_id", "period_key")


@pytest.mark.asyncio
async def test_provider_unavailable_never_calls_dispatcher():
    class NoNetworkDispatcher:
        called = False

        @classmethod
        async def dispatch_all(cls, _targets):
            cls.called = True
            raise AssertionError("provider-unavailable path must not dispatch")

    assert await dispatch_report_targets(NoNetworkDispatcher, [object()], None) is None
    assert NoNetworkDispatcher.called is False
