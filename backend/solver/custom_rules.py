"""Supported user-defined rules for department-wide timetable generation."""

from typing import Annotated, Literal, Optional, Union
from dataclasses import dataclass
import hashlib
import json
import re

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

DayCode = Literal["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
SubjectTypeCode = Literal["L", "T", "P", "IDP"]


from functools import lru_cache

_RE_NON_ALNUM = re.compile(r"[^A-Z0-9]+")
_RE_LEGACY_ROOM_PFX = re.compile(r"^(?:NB|ROOM|HALL|LH)[-_ ]*")


@lru_cache(maxsize=4096)
def normalize_section_token(value: Optional[str]) -> str:
    return _RE_NON_ALNUM.sub("", str(value or "").strip().upper())


@lru_cache(maxsize=4096)
def _normalize_room_token_cached(norm: str, use_legacy: bool) -> str:
    if not use_legacy:
        return _RE_NON_ALNUM.sub("", norm)
    stripped = _RE_LEGACY_ROOM_PFX.sub("", norm).strip()
    return _RE_NON_ALNUM.sub("", stripped or norm)


def normalize_room_token(value: Optional[str], *, allow_legacy_prefixes: Optional[bool] = None) -> str:
    norm = str(value or "").strip().upper()
    if not norm:
        return ""
    try:
        from backend.solver.legacy_compat import is_legacy_room_aliases_enabled
    except ImportError:
        from solver.legacy_compat import is_legacy_room_aliases_enabled
    use_legacy = is_legacy_room_aliases_enabled(explicit=allow_legacy_prefixes)
    return _normalize_room_token_cached(norm, use_legacy)


def normalize_subject_type(value: Optional[str]) -> str:
    tok = str(value or "").strip().upper()
    if tok in {"L", "LECTURE", "THEORY"}:
        return "L"
    if tok in {"T", "TUT", "TUTORIAL"}:
        return "T"
    if tok in {"P", "LAB", "PRACTICAL"}:
        return "P"
    if tok == "IDP":
        return "IDP"
    return tok


def normalize_building_token(
    value: Optional[str],
    room_code: Optional[str] = None,
    *,
    allow_legacy_prefixes: Optional[bool] = None,
) -> str:
    from solver.legacy_compat import is_legacy_room_aliases_enabled
    tok = re.sub(r"[^A-Z0-9]+", "", str(value or "").strip().upper())
    use_legacy = is_legacy_room_aliases_enabled(explicit=allow_legacy_prefixes)
    if tok:
        if use_legacy:
            if tok in {"NB", "NEWBLOCK", "NBLOCK", "NEW"}:
                return "NB"
            if tok in {"AF", "AFTF", "AFF", "APPLIEDFACILITIES", "APPLIED"}:
                return "AF"
        return tok
    if not use_legacy:
        return ""
    rm = str(room_code or "").strip().upper()
    if not rm:
        return ""
    if rm.startswith(("AFTF", "AFF", "AF")):
        return "AF"
    if rm.startswith(("NB", "LH")) or re.match(r"^\d{3}", rm):
        return "NB"
    return ""


def _normalize_str_list(values: list[str], label: str) -> list[str]:
    cleaned = [str(v).strip() for v in values if str(v).strip()]
    if not cleaned:
        raise ValueError(f"{label} must contain at least one non-empty entry")
    return cleaned


class _TargetScopeMixin(BaseModel):
    section: Optional[str] = None
    year_level: Optional[int] = Field(default=None, ge=1)
    subject_code: Optional[str] = None
    subject_type: Optional[SubjectTypeCode] = None
    faculty_name: Optional[str] = None
    room_code: Optional[str] = None
    building: Optional[str] = None


class SlotRule(_TargetScopeMixin):
    model_config = ConfigDict(extra="forbid")

    day: DayCode
    period: int = Field(strict=True, ge=1, le=16)


class BanSlot(SlotRule):
    kind: Literal["ban_slot"]


class PreferSlot(SlotRule):
    kind: Literal["prefer_slot"]


class AvoidSlot(SlotRule):
    kind: Literal["avoid_slot"]


class PinSlot(SlotRule):
    kind: Literal["pin_slot"]

    @model_validator(mode="after")
    def _require_target(self) -> "PinSlot":
        if not any([
            self.section and self.section.strip(),
            self.year_level is not None,
            self.subject_code and self.subject_code.strip(),
            self.subject_type is not None,
            self.faculty_name and self.faculty_name.strip(),
        ]):
            raise ValueError("pin_slot requires at least one non-room target filter")
        return self


class BanDay(_TargetScopeMixin):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["ban_day"]
    day: DayCode

    @model_validator(mode="after")
    def _require_target(self) -> "BanDay":
        if not any([
            self.section and self.section.strip(),
            self.year_level is not None,
            self.subject_code and self.subject_code.strip(),
            self.subject_type is not None,
            self.faculty_name and self.faculty_name.strip(),
            self.room_code and self.room_code.strip(),
            self.building and self.building.strip(),
        ]):
            raise ValueError("ban_day requires at least one target filter")
        return self


class PreferDay(_TargetScopeMixin):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["prefer_day"]
    allowed_days: list[DayCode] = Field(min_length=1)


class TimeWindow(_TargetScopeMixin):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["time_window"]
    allowed_days: Optional[list[DayCode]] = None
    allowed_periods: Optional[list[int]] = None

    @field_validator("allowed_periods")
    @classmethod
    def _validate_periods(cls, value: Optional[list[int]]) -> Optional[list[int]]:
        if value is None:
            return None
        if not value:
            raise ValueError("allowed_periods cannot be empty when specified")
        for p in value:
            if type(p) is not int or not (1 <= p <= 16):
                raise ValueError("allowed_periods entries must be integers between 1 and 16")
        return sorted(set(value))

    @model_validator(mode="after")
    def _require_window_and_target(self) -> "TimeWindow":
        if self.allowed_days is not None and not self.allowed_days:
            raise ValueError("allowed_days cannot be empty when specified")
        if self.allowed_days is None and self.allowed_periods is None:
            raise ValueError("time_window requires allowed_days and/or allowed_periods")
        if not any([
            self.section and self.section.strip(),
            self.year_level is not None,
            self.subject_code and self.subject_code.strip(),
            self.subject_type is not None,
            self.faculty_name and self.faculty_name.strip(),
            self.room_code and self.room_code.strip(),
            self.building and self.building.strip(),
        ]):
            raise ValueError("time_window requires at least one target filter")
        return self


class BanFacultySlot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["ban_faculty_slot"]
    faculty_name: str = Field(min_length=1)
    day: DayCode
    period: int = Field(strict=True, ge=1, le=16)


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
    room_type: str = Field(min_length=1)
    subject_code: Optional[str] = None
    subject_type: Optional[SubjectTypeCode] = None
    section: Optional[str] = None
    year_level: Optional[int] = Field(default=None, ge=1)
    faculty_name: Optional[str] = None

    @model_validator(mode="after")
    def _require_target(self) -> "RequireRoomType":
        if not any([
            self.subject_code and self.subject_code.strip(),
            self.subject_type is not None,
            self.section and self.section.strip(),
            self.year_level is not None,
            self.faculty_name and self.faculty_name.strip(),
        ]):
            raise ValueError("require_room_type requires subject_code or another target filter")
        return self


class _RoomSelectionRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowed_rooms: list[str] = Field(min_length=1)
    section: Optional[str] = None
    year_level: Optional[int] = Field(default=None, ge=1)
    subject_code: Optional[str] = None
    subject_type: Optional[SubjectTypeCode] = None
    faculty_name: Optional[str] = None

    @field_validator("allowed_rooms")
    @classmethod
    def _validate_rooms(cls, value: list[str]) -> list[str]:
        cleaned = _normalize_str_list(value, "allowed_rooms")
        if any(not normalize_room_token(room) for room in cleaned):
            raise ValueError("allowed_rooms must contain valid room codes")
        return cleaned

    @model_validator(mode="after")
    def _require_target(self) -> "_RoomSelectionRule":
        if not any([
            self.section and self.section.strip(),
            self.year_level is not None,
            self.subject_code and self.subject_code.strip(),
            self.subject_type is not None,
            self.faculty_name and self.faculty_name.strip(),
        ]):
            raise ValueError(f"{getattr(self, 'kind', 'room rule')} requires at least one target filter")
        return self


class RequireRoomCode(_RoomSelectionRule):
    kind: Literal["require_room_code"]


class PreferRoomCode(_RoomSelectionRule):
    kind: Literal["prefer_room_code"]


class RequireBuilding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["require_building"]
    allowed_buildings: list[str] = Field(min_length=1)
    section: Optional[str] = None
    year_level: Optional[int] = Field(default=None, ge=1)
    subject_code: Optional[str] = None
    subject_type: Optional[SubjectTypeCode] = None
    faculty_name: Optional[str] = None

    @field_validator("allowed_buildings")
    @classmethod
    def _validate_buildings(cls, value: list[str]) -> list[str]:
        cleaned = [normalize_building_token(v) for v in value if normalize_building_token(v)]
        if not cleaned:
            raise ValueError("allowed_buildings must contain at least one building code")
        return cleaned

    @model_validator(mode="after")
    def _require_target(self) -> "RequireBuilding":
        if not any([
            self.section and self.section.strip(),
            self.year_level is not None,
            self.subject_code and self.subject_code.strip(),
            self.subject_type is not None,
            self.faculty_name and self.faculty_name.strip(),
        ]):
            raise ValueError("require_building requires at least one target filter")
        return self


class MinimumRoomCapacity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["minimum_room_capacity"]
    minimum_capacity: int = Field(strict=True, gt=0)
    section: Optional[str] = None
    year_level: Optional[int] = Field(default=None, ge=1)
    subject_code: Optional[str] = None
    subject_type: Optional[SubjectTypeCode] = None
    faculty_name: Optional[str] = None


class MaxDailyPeriods(_TargetScopeMixin):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["max_daily_periods"]
    max_periods: int = Field(strict=True, ge=0, le=16)
    day: Optional[DayCode] = None

    @model_validator(mode="after")
    def _require_target(self) -> "MaxDailyPeriods":
        if not any([
            self.section and self.section.strip(),
            self.year_level is not None,
            self.subject_code and self.subject_code.strip(),
            self.subject_type is not None,
            self.faculty_name and self.faculty_name.strip(),
            self.room_code and self.room_code.strip(),
        ]):
            raise ValueError("max_daily_periods requires at least one target filter")
        return self


CustomRule = Annotated[
    Union[
        BanSlot,
        PreferSlot,
        AvoidSlot,
        PinSlot,
        BanDay,
        PreferDay,
        TimeWindow,
        BanFacultySlot,
        FacultyAllowedSections,
        RequireRoomType,
        RequireRoomCode,
        PreferRoomCode,
        RequireBuilding,
        MinimumRoomCapacity,
        MaxDailyPeriods,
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
    subject_type: Optional[str] = None,
    faculty_name: Optional[str] = None,
    room_code: Optional[str] = None,
    building: Optional[str] = None,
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
    r_stype = getattr(rule, "subject_type", None)
    if r_stype and normalize_subject_type(subject_type) != normalize_subject_type(r_stype):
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
        r_bld = getattr(rule, "building", None)
        if r_bld:
            cand_bld = normalize_building_token(building, room_code=room_code)
            if cand_bld != normalize_building_token(r_bld):
                return False
    return True


def max_daily_group_key(
    rule: MaxDailyPeriods,
    *,
    section: Optional[str],
    subject_code: Optional[str],
    faculty_name: Optional[str],
    room_code: Optional[str],
    day: str,
) -> tuple[str, str]:
    """Return a stable entity-per-day key shared between CP-SAT and independent audit."""
    if rule.room_code:
        entity = f"ROOM:{normalize_room_token(room_code)}"
    elif rule.faculty_name and not rule.section:
        entity = f"FAC:{re.sub(r'[^A-Z0-9]+', '', str(rule.faculty_name).strip().upper())}"
    elif rule.subject_code and not rule.section:
        entity = f"SECSUB:{normalize_section_token(section)}:{str(subject_code or '').strip().upper()}"
    else:
        entity = f"SEC:{normalize_section_token(section)}"
    return (entity, day)


_SOFT_ONLY_RULES = (PreferSlot, AvoidSlot, PreferDay, PreferRoomCode)
_FLEX_HARD_OR_SOFT_RULES = (MaxDailyPeriods,)


def parse_custom_rule(rule_type: str, weight: int, parameters: dict) -> CustomRule:
    if not isinstance(rule_type, str) or type(weight) is not int:
        raise ValueError("Custom rule type must be HARD/SOFT and weight must be an integer")
    rule = _adapter.validate_python(parameters)
    req_type = rule_type.upper()
    if req_type not in {"HARD", "SOFT"}:
        raise ValueError("Custom rule type must be HARD or SOFT")
    if isinstance(rule, _SOFT_ONLY_RULES):
        if req_type != "SOFT":
            raise ValueError(f"{rule.kind} requires type SOFT")
    elif not isinstance(rule, _FLEX_HARD_OR_SOFT_RULES) and req_type != "HARD":
        raise ValueError(f"{rule.kind} requires type HARD")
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
