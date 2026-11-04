"""Supported user-defined rules for department-wide timetable generation."""

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class SlotRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: Literal["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    period: int = Field(strict=True, ge=1, le=8)


class BanSlot(SlotRule):
    kind: Literal["ban_slot"]


class PreferSlot(SlotRule):
    kind: Literal["prefer_slot"]


class MinimumRoomCapacity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["minimum_room_capacity"]
    minimum_capacity: int = Field(strict=True, gt=0)


CustomRule = Annotated[Union[BanSlot, PreferSlot, MinimumRoomCapacity], Field(discriminator="kind")]
_adapter = TypeAdapter(CustomRule)


def parse_custom_rule(rule_type: str, weight: int, parameters: dict) -> CustomRule:
    rule = _adapter.validate_python(parameters)
    expected_type = "SOFT" if isinstance(rule, PreferSlot) else "HARD"
    if rule_type.upper() != expected_type:
        raise ValueError(f"{rule.kind} requires type {expected_type}")
    if not 0 <= weight <= 1_000_000:
        raise ValueError("Custom rule weight must be between 0 and 1000000")
    return rule
