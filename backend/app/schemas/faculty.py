from pydantic import BaseModel, Field, ConfigDict, field_validator
from typing import Optional, Dict, Any, List
import re


FACULTY_AVAILABILITY_STATES = {"AVAILABLE", "PREFERRED", "DISCOURAGED", "UNAVAILABLE"}


class FacultyBase(BaseModel):
    name: str = Field(..., json_schema_extra={"example": "Dr. A. Faculty"})
    employee_id: Optional[str] = Field(None, json_schema_extra={"example": "EMP0101"})
    designation: str = Field(..., max_length=50, json_schema_extra={"example": "Associate Professor"})
    cadre: Optional[str] = Field(None, json_schema_extra={"example": "CADRE_REGULAR_ASST_PROF"})
    admin_role: Optional[str] = Field(None, json_schema_extra={"example": "Dean / HoD"})
    relief_hours: int = Field(..., ge=0, le=20)
    max_hours_per_week: int = Field(..., ge=1, le=60)
    max_daily_classes: int = Field(..., ge=1, le=8)
    is_external: bool = False
    is_lab_only: bool = False
    availability: Optional[Dict[str, Any]] = None
    subject_preferences: Optional[List[str]] = Field(
        default_factory=list,
        description="Ordered advisory subject codes, highest preference first (up to five). Saved for reference; currently does not influence generated assignments.",
    )

    @field_validator("designation")
    @classmethod
    def normalize_designation(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Institution-defined faculty designation is required")
        return normalized

    @field_validator("availability")
    @classmethod
    def validate_availability(cls, value: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if value is None:
            return value
        def normalize_calendar(calendar: Dict[str, Any]) -> Dict[str, Any]:
            allowed_days = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
            invalid_days = set(calendar) - allowed_days
            if invalid_days:
                raise ValueError(f"Unsupported availability days: {', '.join(sorted(invalid_days))}")
            normalized: Dict[str, Any] = {}
            for day, periods in calendar.items():
                # Preserve the original allow-list representation. New profiles may
                # instead store only non-default state overrides by period.
                if isinstance(periods, list):
                    if any(not isinstance(period, int) or isinstance(period, bool) for period in periods):
                        raise ValueError(f"Availability for {day} must be a list of integer periods")
                    if len(periods) != len(set(periods)) or any(period < 1 or period > 16 for period in periods):
                        raise ValueError(f"Availability for {day} must contain unique periods from 1 to 16")
                    normalized[day] = sorted(periods)
                    continue
                if not isinstance(periods, dict):
                    raise ValueError(f"Availability for {day} must be a period list or period-state map")
                normalized_states: Dict[str, str] = {}
                for raw_period, raw_state in periods.items():
                    if isinstance(raw_period, bool):
                        raise ValueError(f"Availability period for {day} must be an integer from 1 to 16")
                    try:
                        period = int(raw_period)
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f"Availability period for {day} must be an integer from 1 to 16") from exc
                    if str(raw_period).strip() != str(period) or not 1 <= period <= 16:
                        raise ValueError(f"Availability period for {day} must be an integer from 1 to 16")
                    state = str(raw_state).strip().upper()
                    if state not in FACULTY_AVAILABILITY_STATES:
                        raise ValueError(f"Availability state for {day} P{period} must be one of {', '.join(sorted(FACULTY_AVAILABILITY_STATES))}")
                    if state != "AVAILABLE":
                        normalized_states[str(period)] = state
                normalized[day] = normalized_states
            return normalized

        if "schema_version" not in value and "global" not in value and "scoped" not in value:
            return normalize_calendar(value)
        if set(value) - {"schema_version", "global", "scoped"}:
            raise ValueError("Scoped availability only supports schema_version, global, and scoped fields")
        if value.get("schema_version") != 2:
            raise ValueError("Scoped availability schema_version must be 2")
        raw_global = value.get("global", {})
        raw_scoped = value.get("scoped", {})
        if not isinstance(raw_global, dict) or not isinstance(raw_scoped, dict):
            raise ValueError("Scoped availability global and scoped values must be objects")
        scoped: Dict[str, Any] = {}
        for raw_scope, calendar in raw_scoped.items():
            scope = str(raw_scope).strip()
            if not re.fullmatch(r"[1-9][0-9]*:[A-Za-z0-9_-]{1,32}", scope):
                raise ValueError(f"Invalid faculty availability scope key: {scope}")
            year_id, shift = scope.split(":", 1)
            normalized_scope = f"{int(year_id)}:{shift.upper()}"
            if normalized_scope in scoped:
                raise ValueError(f"Duplicate faculty availability scope key: {normalized_scope}")
            if not isinstance(calendar, dict):
                raise ValueError(f"Availability scope {normalized_scope} must be an object")
            scoped[normalized_scope] = normalize_calendar(calendar)
        return {"schema_version": 2, "global": normalize_calendar(raw_global), "scoped": scoped}

    @field_validator("subject_preferences")
    @classmethod
    def validate_subject_preferences(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        if len(value) > 5:
            raise ValueError("At most five ranked subject preferences are supported by the solver")
        normalized: List[str] = []
        seen: set[str] = set()
        for raw_code in value:
            code = raw_code.strip().upper()
            if not code:
                raise ValueError("Subject preference codes cannot be blank")
            key = code.casefold()
            if key in seen:
                raise ValueError("Subject preference codes must be unique")
            seen.add(key)
            normalized.append(code)
        return normalized


class FacultyCreate(FacultyBase):
    dept_id: Optional[int] = None


class FacultyUpdate(BaseModel):
    name: Optional[str] = None
    employee_id: Optional[str] = None
    designation: Optional[str] = None
    cadre: Optional[str] = None
    admin_role: Optional[str] = None
    relief_hours: Optional[int] = Field(None, ge=0, le=20)
    max_hours_per_week: Optional[int] = Field(None, ge=1, le=60)
    max_daily_classes: Optional[int] = Field(None, ge=1, le=8)
    is_external: Optional[bool] = None
    is_lab_only: Optional[bool] = None
    availability: Optional[Dict[str, Any]] = None
    subject_preferences: Optional[List[str]] = None

    @field_validator("availability")
    @classmethod
    def validate_availability(cls, value: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        return FacultyBase.validate_availability(value)

    @field_validator("subject_preferences")
    @classmethod
    def validate_subject_preferences(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return FacultyBase.validate_subject_preferences(value)


class FacultyResponse(FacultyBase):
    id: int
    dept_id: Optional[int] = None
    hours_this_week: int = 0

    model_config = ConfigDict(from_attributes=True)

