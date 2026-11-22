"""Supported user-defined rules for department-wide timetable generation."""

from typing import Annotated, Literal, Union
from dataclasses import dataclass
import hashlib
import json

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
    if not isinstance(rule_type, str) or type(weight) is not int:
        raise ValueError("Custom rule type must be HARD/SOFT and weight must be an integer")
    rule = _adapter.validate_python(parameters)
    expected_type = "SOFT" if isinstance(rule, PreferSlot) else "HARD"
    if rule_type.upper() != expected_type:
        raise ValueError(f"{rule.kind} requires type {expected_type}")
    if not 0 <= weight <= 1_000_000:
        raise ValueError("Custom rule weight must be between 0 and 1000000")
    return rule


class UnsupportedCustomRuleError(ValueError):
    """A declared active rule cannot be executed; generation must stop."""

    def __init__(self, codes):
        self.codes = sorted(set(codes))
        super().__init__("Unsupported active custom constraint(s): " + ", ".join(self.codes))


@dataclass(frozen=True)
class CompiledCustomRule:
    code: str
    category: str
    weight: int
    rule: CustomRule
    configuration_hash: str
    compiler_version: str = "custom-rules-v1"


def compile_active_custom_rules(records) -> list[CompiledCustomRule]:
    """Compile explicit supported semantics; never discard an active hard rule."""
    compiled, invalid, seen = [], [], set()
    for record in records:
        if not record.get("is_active") or not record.get("is_custom"):
            continue
        code = str(record.get("code") or "<MISSING_CODE>").strip().upper()
        try:
            if code == "<MISSING_CODE>" or code in seen:
                raise ValueError("Missing or duplicate custom rule identity")
            seen.add(code)
            rule = parse_custom_rule(record.get("type"), record.get("weight"), record.get("parameters"))
            category = record["type"].upper()
            content = {"code": code, "category": category, "weight": record["weight"],
                       "parameters": rule.model_dump(mode="json"), "compiler_version": "custom-rules-v1"}
            digest = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            compiled.append(CompiledCustomRule(code, category, record["weight"], rule, digest))
        except (ValueError, TypeError):
            invalid.append(code)
    if invalid:
        raise UnsupportedCustomRuleError(invalid)
    return sorted(compiled, key=lambda item: item.code)
