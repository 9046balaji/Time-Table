"""Shared validation for persisted section-subject slot demand."""

DEMAND_COMPONENT_FIELDS = (
    "lecture_slots_needed",
    "tutorial_slots_needed",
    "lab_slots_needed",
)
MAX_COMPONENT_SLOTS = 48


def invalid_assignment_demand_components(record) -> dict[str, object]:
    """Return persisted demand components outside the API/model contract."""
    invalid = {}
    for field in DEMAND_COMPONENT_FIELDS:
        value = record.get(field) if isinstance(record, dict) else getattr(record, field, None)
        if type(value) is not int or not 0 <= value <= MAX_COMPONENT_SLOTS:
            invalid[field] = value
    return invalid


class InvalidAssignmentDemand(ValueError):
    """Signals corrupt persisted curriculum demand before solver construction."""

    def __init__(self, assignment_id, invalid_components):
        self.assignment_id = assignment_id
        self.invalid_components = dict(invalid_components)
        super().__init__(
            f"Section-subject assignment {assignment_id!r} has invalid slot demand"
        )
