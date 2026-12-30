"""Regression coverage for bootstrap fields whose values must be supplied."""

import pytest
from pydantic import ValidationError

from app.schemas.institution import (
    BootstrapElectiveBasketItem,
    BootstrapFacultyItem,
    BootstrapRoomItem,
    BootstrapSubjectItem,
)


def _missing_fields(error: ValidationError) -> set[str]:
    return {str(item["loc"][0]) for item in error.errors() if item["type"] == "missing"}


def test_room_type_capacity_block_and_capabilities_must_be_explicit() -> None:
    with pytest.raises(ValidationError) as error:
        BootstrapRoomItem.model_validate({"code": "R101"})

    assert {
        "room_type", "capacity", "block", "gpu_capable", "is_ada_accessible",
    } <= _missing_fields(error.value)


def test_room_shift_allow_list_remains_optional_and_empty_means_unrestricted() -> None:
    required = {
        "code": "R101",
        "room_type": "classroom",
        "capacity": 45,
        "block": "NORTH",
        "gpu_capable": False,
        "is_ada_accessible": True,
    }

    assert BootstrapRoomItem(**required).allowed_shift_codes is None
    assert BootstrapRoomItem(**required, allowed_shift_codes=[]).allowed_shift_codes == []


def test_room_whitespace_type_or_block_is_rejected() -> None:
    required = {
        "code": "R101",
        "room_type": "classroom",
        "capacity": 45,
        "block": "NORTH",
        "gpu_capable": False,
        "is_ada_accessible": True,
    }

    with pytest.raises(ValidationError):
        BootstrapRoomItem(**{**required, "room_type": "   "})
    with pytest.raises(ValidationError):
        BootstrapRoomItem(**{**required, "block": "   "})


def test_faculty_designation_and_workload_caps_must_be_explicit() -> None:
    with pytest.raises(ValidationError) as error:
        BootstrapFacultyItem.model_validate({"employee_id": "F1", "name": "Faculty One"})

    assert {
        "designation", "max_hours_per_week", "max_daily_classes",
    } <= _missing_fields(error.value)


def test_subject_hours_classification_and_delivery_must_be_explicit() -> None:
    with pytest.raises(ValidationError) as error:
        BootstrapSubjectItem.model_validate({"code": "CS101", "full_name": "Course"})

    assert {
        "lecture_hours", "tutorial_hours", "lab_hours", "is_lab", "gpu_required",
        "slot_type", "delivery_modality", "lab_batch_required",
    } <= _missing_fields(error.value)


def test_elective_basket_year_and_weekly_slots_must_be_explicit() -> None:
    with pytest.raises(ValidationError) as error:
        BootstrapElectiveBasketItem.model_validate({"code": "PE1", "name": "Professional Elective"})

    assert {"year_level", "slots_per_week"} <= _missing_fields(error.value)


def test_elective_basket_subject_links_remain_optional() -> None:
    basket = BootstrapElectiveBasketItem(
        code="PE1",
        name="Professional Elective",
        year_level=4,
        slots_per_week=2,
    )

    assert basket.subject_codes == []
