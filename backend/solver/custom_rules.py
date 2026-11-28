"""Supported user-defined rules for department-wide timetable generation."""

from typing import Annotated, Literal, Optional, Union
from dataclasses import dataclass
import hashlib
import json
import re

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator


def normalize_section_token(value: Optional[str]) -> str:
    return re.sub(r"[^A-Z0-9]+", "", str(value or "").strip().upper())


def normalize_room_token(value: Optional[str]) -> str:
    norm = str(value or "").strip().upper()
    if not norm:
        return ""
    stripped = re.sub(r"^(?:NB|ROOM|HALL|LH)[-_ ]*", "", norm).strip()
    return re.sub(r"[^A-Z0-9]+", "", stripped or norm)


def _normalize_str_list(values: list[str], label: str) -> list[str]:
    cleaned = [str(v).strip() for v in values if str(v).strip()]
    if not cleaned:
        raise ValueError(f"{label} must contain at least one non-empty entry")
    return cleaned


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


class PinSlot(SlotRule):
    kind: Literal["pin_slot"]

    @model_validator(mode="after")
    def _require_target(self) -> "PinSlot":
        if not any([
            self.section and self.section.strip(),
            self.year_level is not None,
            self.subject_code and self.subject_code.strip(),
            self.faculty_name and self.faculty_name.strip(),
        ]):
            raise ValueError("pin_slot requires at least one target filter (section, year_level, subject_code, or faculty_name)")
        return self


class BanDay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["ban_day"]
    day: Literal["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    section: Optional[str] = None
    year_level: Optional[int] = Field(default=None, ge=1, le=5)
    subject_code: Optional[str] = None
    faculty_name: Optional[str] = None
    room_code: Optional[str] = None

    @model_validator(mode="after")
    def _require_target(self) -> "BanDay":
        if not any([
            self.section and self.section.strip(),
            self.year_level is not None,
            self.subject_code and self.subject_code.strip(),
            self.faculty_name and self.faculty_name.strip(),
            self.room_code and self.room_code.strip(),
        ]):
            raise ValueError("ban_day requires at least one target filter (section, year_level, subject_code, faculty_name, or room_code)")
        return self


class BanFacultySlot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["ban_faculty_slot"]
    faculty_name: str = Field(min_length=1)
    day: Literal["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    period: int = Field(strict=True, ge=1, le=8)


class FacultyAllowedSections(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["faculty_allowed_sections"]
    faculty_name: str = Field(min_length=1)
    allowed_sections: list[str] = Field(min_length=1)
    subject_code: Optional[str] = None

    @field_validator("allowed_sections")
    @classmethod
    def _validate_sections(cls, value: list[str]) -> list[str]:
        return _normalize_str_list(value, "allowed_sections")


class RequireRoomType(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["require_room_type"]
    subject_code: str = Field(min_length=1)
    room_type: str = Field(min_length=1)


class RequireRoomCode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["require_room_code"]
    allowed_rooms: list[str] = Field(min_length=1)
    section: Optional[str] = None
    year_level: Optional[int] = Field(default=None, ge=1, le=5)
    subject_code: Optional[str] = None
    faculty_name: Optional[str] = None

    @field_validator("allowed_rooms")
    @classmethod
    def _validate_rooms(cls, value: list[str]) -> list[str]:
        return _normalize_str_list(value, "allowed_rooms")

    @model_validator(mode="after")
    def _require_target(self) -> "RequireRoomCode":
        if not any([
            self.section and self.section.strip(),
            self.year_level is not None,
            self.subject_code and self.subject_code.strip(),
            self.faculty_name and self.faculty_name.strip(),
        ]):
            raise ValueError("require_room_code requires at least one target filter (section, year_level, subject_code, or faculty_name)")
        return self


class MinimumRoomCapacity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["minimum_room_capacity"]
    minimum_capacity: int = Field(strict=True, gt=0)
    section: Optional[str] = None
    year_level: Optional[int] = Field(default=None, ge=1, le=5)
    subject_code: Optional[str] = None


CustomRule = Annotated[
    Union[
        BanSlot,
        PreferSlot,
        PinSlot,
        BanDay,
        BanFacultySlot,
        FacultyAllowedSections,
        RequireRoomType,
        RequireRoomCode,
        MinimumRoomCapacity,
    ],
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
    match_room: bool = True,
) -> bool:
    """Return True when a custom rule's optional scope filters match the target."""
    r_sec = getattr(rule, "section", None)
    if r_sec and normalize_section_token(section) != normalize_section_token(r_sec):
        return False
    r_yr = getattr(rule, "year_level", None)
    if r_yr is not None and year_level != r_yr:
        return False
    r_sub = getattr(rule, "subject_code", None)
    if r_sub and str(subject_code or "").strip().upper() != str(r_sub).strip().upper():
        return False
    r_fac = getattr(rule, "faculty_name", None)
    if r_fac:
        norm_rule = re.sub(r"[^A-Z0-9]+", " ", str(r_fac).strip().upper()).strip()
        norm_cand = re.sub(r"[^A-Z0-9]+", " ", str(faculty_name or "").strip().upper()).strip()
        if not norm_cand:
            return False
        if norm_rule != norm_cand and not re.search(rf"(?:^|\s){re.escape(norm_rule)}(?:\s|$)", norm_cand):
            return False
    if match_room:
        r_rm = getattr(rule, "room_code", None)
        if r_rm and normalize_room_token(room_code) != normalize_room_token(r_rm):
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
