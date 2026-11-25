import pytest

from app.services.timetable_service import TimetableService

pytestmark = pytest.mark.no_db


def test_room_timetable_counts_occupied_periods_not_session_rows():
    entries = [
        {"room": "NB607", "day": "MON", "period": 3, "span_periods": 3},
        {"room": "NB607", "day": "WED", "period": 2, "span_periods": 1},
    ]

    assert TimetableService.count_occupied_periods(entries) == 4


def test_period_projection_counts_each_coordinate_once_without_expanding_span():
    entries = [
        {"day": "MON", "period": 3, "span_periods": 2},
        {"day": "MON", "period": 4, "span_periods": 2},
        {"day": "MON", "period": 3, "span_periods": 2},
    ]
    assert TimetableService.count_occupied_periods(entries, period_rows=True) == 2


def test_invalid_period_projection_is_not_silently_counted():
    with pytest.raises(ValueError, match="explicit day and period"):
        TimetableService.count_occupied_periods([{"day": "MON"}], period_rows=True)

