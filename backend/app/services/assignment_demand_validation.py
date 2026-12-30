"""Shared validation for persisted section-subject slot demand."""

from typing import Optional

DEMAND_COMPONENT_FIELDS = (
    "lecture_slots_needed",
    "tutorial_slots_needed",
    "lab_slots_needed",
)
# Physical week technical ceiling (24h * 7d); per-institution calendar limits
# should be passed explicitly via `max_slots` when known.
MAX_COMPONENT_SLOTS = 168


def invalid_assignment_demand_components(
    record,
    *,
    max_slots: Optional[int] = None,
) -> dict[str, object]:
    """Return persisted demand components outside the contract or calendar bound."""
    upper_bound = max_slots if (isinstance(max_slots, int) and not isinstance(max_slots, bool) and max_slots >= 0) else MAX_COMPONENT_SLOTS
    invalid = {}
    for field in DEMAND_COMPONENT_FIELDS:
        value = record.get(field) if isinstance(record, dict) else getattr(record, field, None)
        if type(value) is not int or not 0 <= value <= upper_bound:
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
