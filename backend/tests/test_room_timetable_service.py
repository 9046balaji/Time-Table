import pytest

from app.services.timetable_service import TimetableService

pytestmark = pytest.mark.no_db


def test_room_timetable_counts_occupied_periods_not_session_rows():
    entries = [
        {"room": "NB607", "day": "MON", "period": 3, "span_periods": 3},
        {"room": "NB607", "day": "WED", "period": 2, "span_periods": 1},
    ]

    assert TimetableService.count_occupied_periods(entries) == 4

