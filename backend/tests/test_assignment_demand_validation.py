import pytest

from app.services.assignment_demand_validation import (
    DEMAND_COMPONENT_FIELDS,
    MAX_COMPONENT_SLOTS,
    InvalidAssignmentDemand,
    invalid_assignment_demand_components,
)


@pytest.mark.parametrize("value", [0, 1, MAX_COMPONENT_SLOTS])
def test_assignment_demand_accepts_integer_values_in_contract(value):
    record = {field: value for field in DEMAND_COMPONENT_FIELDS}

    assert invalid_assignment_demand_components(record) == {}


@pytest.mark.parametrize("value", [-1, MAX_COMPONENT_SLOTS + 1, None, True, 1.5, "2"])
def test_assignment_demand_rejects_values_outside_integer_contract(value):
    record = {field: 0 for field in DEMAND_COMPONENT_FIELDS}
    record["lecture_slots_needed"] = value

    assert invalid_assignment_demand_components(record) == {"lecture_slots_needed": value}


def test_invalid_assignment_demand_preserves_record_identity_and_values():
    error = InvalidAssignmentDemand(17, {"lab_slots_needed": -2})

    assert error.assignment_id == 17
    assert error.invalid_components == {"lab_slots_needed": -2}
    assert "17" in str(error)
