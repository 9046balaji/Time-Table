"""Phase 12 unit tests for 4-state faculty availability, competency scoring, and ICS holiday EXDATEs."""

from datetime import date
import pytest

from backend.solver.faculty_availability_and_holidays import (
    format_ics_exdates,
    parse_faculty_availability,
    score_faculty_competency,
)


@pytest.mark.no_db
def test_parse_legacy_allowlist_and_four_state_availability():
    legacy = parse_faculty_availability({"MON": [1, 2]}, max_period=4)
    assert legacy.unavailable_slots == {("MON", 3), ("MON", 4)}
    assert legacy.preferred_slots == set()

    four_state = parse_faculty_availability(
        {
            "SUN": {
                "1": "PREFERRED",
                "2": "AVAILABLE",
                "3": "DISCOURAGED",
                "4": "UNAVAILABLE",
            }
        },
        max_period=4,
    )
    assert four_state.preferred_slots == {("SUN", 1)}
    assert four_state.discouraged_slots == {("SUN", 3)}
    assert four_state.unavailable_slots == {("SUN", 4)}


@pytest.mark.no_db
def test_competency_scoring_and_ics_exdates():
    assert score_faculty_competency(0.0, "PREFERRED") is None
    assert score_faculty_competency(1.0, "UNAVAILABLE") is None
    pref_high = score_faculty_competency(1.0, "PREFERRED")
    pref_low = score_faculty_competency(0.7, "PREFERRED")
    avail = score_faculty_competency(1.0, "AVAILABLE")
    discouraged = score_faculty_competency(1.0, "DISCOURAGED")
    assert pref_high is not None and pref_low is not None and pref_high > pref_low
    assert avail is not None and discouraged is not None and avail > discouraged

    exdates = format_ics_exdates([date(2026, 10, 2), date(2026, 8, 15)], "09:05", tzid="Asia/Kolkata")
    assert exdates == [
        "EXDATE;TZID=Asia/Kolkata:20260815T090500",
        "EXDATE;TZID=Asia/Kolkata:20261002T090500",
    ]
