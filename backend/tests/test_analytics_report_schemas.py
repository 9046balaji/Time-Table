import pytest
from pydantic import ValidationError

from app.schemas.analytics_reports import ScheduleCreate


def test_monthly_schedule_accepts_first_day_without_coercing_ids():
    payload = ScheduleCreate(
        follow_current_version=True,
        frequency="monthly",
        day_of_month=1,
        local_time="09:00",
        timezone="Asia/Kolkata",
        recipient_user_ids=[7],
        consent_confirmed=True,
    )
    assert payload.day_of_month == 1
    with pytest.raises(ValidationError):
        ScheduleCreate(
            follow_current_version=True,
            frequency="monthly",
            day_of_month=1,
            local_time="09:00",
            timezone="Asia/Kolkata",
            recipient_user_ids=["7"],
            consent_confirmed=True,
        )


def test_schedule_request_rejects_unrecognized_fields():
    with pytest.raises(ValidationError):
        ScheduleCreate.model_validate({
            "follow_current_version": True,
            "frequency": "weekly",
            "day_of_week": 0,
            "local_time": "09:00",
            "timezone": "UTC",
            "recipient_user_ids": [7],
            "consent_confirmed": True,
            "recipient_email": "external@example.com",
        })
