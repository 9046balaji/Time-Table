from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.wizard_solve import (
    _assert_incremental_calendar_matches_version,
    _assert_incremental_target_is_draft,
)
from app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot


@pytest.mark.no_db
def test_incremental_target_guard_allows_drafts():
    _assert_incremental_target_is_draft(SimpleNamespace(is_current=False))


@pytest.mark.no_db
@pytest.mark.parametrize("target", [None, SimpleNamespace(is_current=True)])
def test_incremental_target_guard_rejects_missing_or_published_targets(target):
    with pytest.raises(HTTPException) as raised:
        _assert_incremental_target_is_draft(target)

    assert raised.value.status_code == 409
    detail = raised.value.detail
    assert isinstance(detail, dict)
    assert detail["code"] in {
        "INCREMENTAL_TARGET_MISSING",
        "INCREMENTAL_TARGET_PUBLISHED",
    }


def _calendar(shift, start):
    teaching = [{
        "shift_id": shift,
        "day": "MON",
        "period": 1,
        "slot_name": "P1",
        "interval_type": "TEACHING",
        "start_time": start,
        "end_time": "08:50:00" if shift == "MORNING" else "16:20:00",
        "duration_minutes": 50,
        "is_blocked": False,
    }]
    blocked = [{
        "shift_id": shift,
        "day": "MON",
        "period": None,
        "slot_name": f"{shift} BREAK",
        "interval_type": "BREAK",
        "start_time": "08:50:00" if shift == "MORNING" else "16:20:00",
        "end_time": "09:05:00" if shift == "MORNING" else "16:35:00",
        "duration_minutes": 15,
        "is_blocked": True,
    }]
    return SimpleNamespace(teaching_slots=teaching, blocked_intervals=blocked)


@pytest.mark.no_db
def test_mixed_shift_incremental_accepts_matching_v2_calendar():
    calendars = {"MORNING": _calendar("MORNING", "08:00:00"), "EVENING": _calendar("EVENING", "15:30:00")}
    snapshot = build_multi_shift_period_config_snapshot(
        institution_id=1,
        academic_year_id=2,
        calendar_status="AVAILABLE",
        shift_calendars={shift: vars(calendar) for shift, calendar in calendars.items()},
    )
    target = SimpleNamespace(academic_year_id=2, period_config_snapshot=snapshot)

    _assert_incremental_calendar_matches_version(
        target,
        institution_id=1,
        academic_year_id=2,
        calendar_status="AVAILABLE",
        calendar_inputs_by_shift=calendars,
    )


@pytest.mark.no_db
def test_mixed_shift_incremental_rejects_calendar_drift_or_new_shift():
    calendars = {"MORNING": _calendar("MORNING", "08:00:00"), "EVENING": _calendar("EVENING", "15:30:00")}
    snapshot = build_multi_shift_period_config_snapshot(
        institution_id=1,
        academic_year_id=2,
        calendar_status="AVAILABLE",
        shift_calendars={shift: vars(calendar) for shift, calendar in calendars.items()},
    )
    target = SimpleNamespace(academic_year_id=2, period_config_snapshot=snapshot)
    with pytest.raises(HTTPException, match="differs from the immutable target version"):
        _assert_incremental_calendar_matches_version(
            target,
            institution_id=1,
            academic_year_id=2,
            calendar_status="AVAILABLE",
            calendar_inputs_by_shift={"MORNING": _calendar("MORNING", "08:10:00")},
        )
    with pytest.raises(HTTPException, match="cannot add shifts"):
        _assert_incremental_calendar_matches_version(
            target,
            institution_id=1,
            academic_year_id=2,
            calendar_status="AVAILABLE",
            calendar_inputs_by_shift={"NIGHT": _calendar("NIGHT", "20:00:00")},
        )
