import pytest

from app.core.exceptions import ConflictException
from app.schemas.multi_campus import BreakWindowInput
from app.services.multi_campus_timegrid_service import _validate_generated_calendar


def test_calendar_generation_accepts_break_on_shorter_per_day_cap():
    _validate_generated_calendar(
        working_days=["MON", "TUE"],
        daily_periods=7,
        per_day_period_caps={"MON": 4},
        breaks=[BreakWindowInput(label="LUNCH", after_period=4, duration_minutes=45, days=["MON"])],
    )


def test_calendar_generation_rejects_per_day_cap_above_global_period_count():
    with pytest.raises(ConflictException, match=r"daily_periods \(7\)"):
        _validate_generated_calendar(
            working_days=["MON"], daily_periods=7, per_day_period_caps={"MON": 8}, breaks=[]
        )


def test_calendar_generation_rejects_break_after_day_period_cap():
    with pytest.raises(ConflictException, match="MON has only 4 teaching periods"):
        _validate_generated_calendar(
            working_days=["MON", "TUE"],
            daily_periods=7,
            per_day_period_caps={"MON": 4},
            breaks=[BreakWindowInput(label="LUNCH", after_period=5, duration_minutes=45, days=["MON"])],
        )


def test_calendar_generation_rejects_break_on_non_working_day():
    with pytest.raises(ConflictException, match="non-working day.*SUN"):
        _validate_generated_calendar(
            working_days=["MON"],
            daily_periods=7,
            per_day_period_caps={},
            breaks=[BreakWindowInput(label="PRAYER", after_period=4, duration_minutes=20, days=["SUN"])],
        )
