import pytest
from pydantic import ValidationError

from app.schemas.institutional_configure import TimeSlotUpdate


def test_time_slot_update_accepts_normalized_calendar_scope():
    payload = TimeSlotUpdate(academic_year_id=12, shift_code=" evening ")
    assert payload.academic_year_id == 12
    assert payload.shift_code == "EVENING"
    assert payload.model_dump(exclude_unset=True) == {
        "academic_year_id": 12,
        "shift_code": "EVENING",
    }


def test_time_slot_update_rejects_blank_shift_code():
    with pytest.raises(ValidationError, match="Calendar shift code cannot be blank"):
        TimeSlotUpdate(shift_code="  ")
