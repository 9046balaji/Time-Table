import json
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field, ConfigDict, field_validator


def _validate_constraint_parameters(value: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if value is None:
        return value
    if not isinstance(value, dict):
        raise ValueError("parameters must be a JSON object")

    def _walk(obj: Any, depth: int) -> int:
        if depth > 4:
            raise ValueError("parameters nesting depth exceeds maximum of 4")
        if isinstance(obj, dict):
            if len(obj) > 64:
                raise ValueError("parameters object exceeds maximum of 64 keys")
            count = len(obj)
            for k, v in obj.items():
                if not isinstance(k, str) or not k or len(k) > 100 or k.startswith("$"):
                    raise ValueError(f"invalid parameter key: {k!r}")
                count += _walk(v, depth + 1)
            return count
        if isinstance(obj, list):
            if len(obj) > 256:
                raise ValueError("parameters list exceeds maximum of 256 items")
            return sum(_walk(item, depth + 1) for item in obj)
        return 0

    _walk(value, 1)
    try:
        encoded = json.dumps(value, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"parameters must be valid JSON without NaN/Infinity: {exc}") from exc
    if len(encoded.encode("utf-8")) > 32768:
        raise ValueError("parameters payload exceeds 32 KB limit")
    return value


class ConstraintBase(BaseModel):
    code: str = Field(..., max_length=20, description="Unique constraint identifier (up to 20 characters)")
    name: str = Field(..., description="Human-readable constraint title")
    type: str = Field("HARD", description="HARD or SOFT constraint")
    category: str = Field("GENERAL", description="Category grouping (ROOM_EXCLUSIVITY, FACULTY_WORKLOAD, TEMPORAL_LOCK, SECTION_QUOTA, BUILDING_TRANSIT, COMBINED_COHORT, CUSTOM)")
    default_weight: int = Field(1000, ge=0, description="Baseline penalty weight")
    weight: int = Field(
        1000,
        ge=0,
        description="Stored penalty weight; runtime paths consume it only for supported rule codes.",
    )
    is_active: bool = Field(
        True,
        description=(
            "Stored enable flag. Runtime effect is rule-specific; not every baseline catalog row is read by a solver path, "
            "and non-relaxable hard invariants remain enforced even when this flag is false."
        ),
    )
    is_locked: bool = Field(True, description="Lock flag preventing unauthorized modifications")
    is_custom: bool = Field(False, description="Flag indicating custom user-defined constraint")
    description: Optional[str] = Field(None, description="Detailed description and institutional regulation reference")
    parameters: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Structured threshold parameters")

    @field_validator("parameters")
    @classmethod
    def validate_parameters_payload(cls, v: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        return _validate_constraint_parameters(v)


class ConstraintCreate(ConstraintBase):
    pass


class ConstraintUpdate(BaseModel):
    name: Optional[str] = None
    type: Optional[str] = None
    category: Optional[str] = None
    weight: Optional[int] = Field(
        None,
        ge=0,
        description="Stored penalty weight; runtime paths consume it only for supported rule codes.",
    )
    is_active: Optional[bool] = Field(
        None,
        description=(
            "Stored enable flag. Runtime effect is rule-specific; not every baseline catalog row is read by a solver path, "
            "and non-relaxable hard invariants remain enforced even when this flag is false."
        ),
    )
    description: Optional[str] = None
    parameters: Optional[Dict[str, Any]] = None
    override_lock: Optional[bool] = Field(False, description="Explicit flag required to modify a locked constraint")

    @field_validator("parameters")
    @classmethod
    def validate_parameters_payload(cls, v: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        return _validate_constraint_parameters(v)


class ConstraintLockToggle(BaseModel):
    is_locked: bool = Field(..., description="New lock status")
    reason: Optional[str] = Field(None, description="Audit reason for lock/unlock action")


class ConstraintResponse(ConstraintBase):
    id: int
    model_config = ConfigDict(from_attributes=True)


class ConstraintSummaryStats(BaseModel):
    total_count: int
    hard_count: int
    soft_count: int
    active_count: int
    locked_count: int
    custom_count: int
