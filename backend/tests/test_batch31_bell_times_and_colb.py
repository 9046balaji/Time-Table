"""Unit tests for BELL_TIMES explicit coordinate_span tiling (College B P1-P2 merged block)."""
import pytest

from app.services.academic_policy_compiler import IncompleteAcademicPolicy, _validate_bell_calendar


def test_bell_times_accepts_merged_span_tiling_contiguous_grid():
    """COLB-style [1(span=2), 3, 4, 5, 6, 7, 8] tiles P1..P8 with zero gaps/overlaps."""
    days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    periods = []
    for d in days:
        periods.append({"day": d, "period": 1, "coordinate_span": 2})
        for p in (3, 4, 5, 6, 7, 8):
            periods.append({"day": d, "period": p})
    out = _validate_bell_calendar({"working_days": days, "daily_periods": 8, "periods": periods}, label="BELL_TIMES")
    assert out["daily_periods"] == 8
    assert out["periods"][0] == {"day": "MON", "period": 1, "coordinate_span": 2}
    assert out["periods"][1] == {"day": "MON", "period": 3}


def test_bell_times_rejects_true_gap_and_overlap():
    """True gap [1, 3, 4] (span=1) and overlapping span [1(span=2), 2] must fail closed."""
    with pytest.raises(IncompleteAcademicPolicy, match="contiguous P1-based grid"):
        _validate_bell_calendar({
            "working_days": ["MON"],
            "daily_periods": 4,
            "periods": [{"day": "MON", "period": 1}, {"day": "MON", "period": 3}, {"day": "MON", "period": 4}],
        }, label="BELL_TIMES")
    with pytest.raises(IncompleteAcademicPolicy, match="overlapping coordinate spans"):
        _validate_bell_calendar({
            "working_days": ["MON"],
            "daily_periods": 3,
            "periods": [
                {"day": "MON", "period": 1, "coordinate_span": 2},
                {"day": "MON", "period": 2},
                {"day": "MON", "period": 3},
            ],
        }, label="BELL_TIMES")
