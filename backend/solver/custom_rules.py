"""Supported user-defined rules for department-wide timetable generation."""

from typing import Annotated, Literal, Optional, Union
from dataclasses import dataclass
import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class SlotRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: Literal["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    period: int = Field(strict=True, ge=1, le=8)
    section: Optional[str] = None
    year_level: Optional[int] = Field(default=None, ge=1, le=5)
    subject_code: Optional[str] = None
    faculty_name: Optional[str] = None
    room_code: Optional[str] = None


class BanSlot(SlotRule):
    kind: Literal["ban_slot"]


class PreferSlot(SlotRule):
    kind: Literal["prefer_slot"]


class BanFacultySlot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["ban_faculty_slot"]
    faculty_name: str = Field(min_length=1)
    day: Literal["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    period: int = Field(strict=True, ge=1, le=8)


class RequireRoomType(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["require_room_type"]
    subject_code: str = Field(min_length=1)
    room_type: str = Field(min_length=1)


class MinimumRoomCapacity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["minimum_room_capacity"]
    minimum_capacity: int = Field(strict=True, gt=0)
    section: Optional[str] = None
    year_level: Optional[int] = Field(default=None, ge=1, le=5)
    subject_code: Optional[str] = None


CustomRule = Annotated[
    Union[BanSlot, PreferSlot, BanFacultySlot, RequireRoomType, MinimumRoomCapacity],
    Field(discriminator="kind"),
]
_adapter = TypeAdapter(CustomRule)


def rule_matches_target(
    rule: CustomRule,
    *,
    section: Optional[str] = None,
    year_level: Optional[int] = None,
    subject_code: Optional[str] = None,
    faculty_name: Optional[str] = None,
    room_code: Optional[str] = None,
) -> bool:
    """Return True when a custom rule's optional scope filters match the target."""
    r_sec = getattr(rule, "section", None)
    if r_sec and str(section or "").strip().upper() != str(r_sec).strip().upper():
        return False
    r_yr = getattr(rule, "year_level", None)
    if r_yr is not None and year_level != r_yr:
        return False
    r_sub = getattr(rule, "subject_code", None)
    if r_sub and str(subject_code or "").strip().upper() != str(r_sub).strip().upper():
        return False
    r_fac = getattr(rule, "faculty_name", None)
    if r_fac:
        import re
        norm_rule = re.sub(r"[^A-Z0-9]+", " ", str(r_fac).strip().upper()).strip()
        norm_cand = re.sub(r"[^A-Z0-9]+", " ", str(faculty_name or "").strip().upper()).strip()
        if not norm_cand:
            return False
        if norm_rule != norm_cand and not re.search(rf"(?:^|\s){re.escape(norm_rule)}(?:\s|$)", norm_cand):
            return False
    r_rm = getattr(rule, "room_code", None)
    if r_rm and str(room_code or "").strip().upper() != str(r_rm).strip().upper():
        return False
    return True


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
