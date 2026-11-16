"""Proposal data cannot carry authorization or a claimed lifecycle state."""
from datetime import date
import json
from enum import Enum
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator


class PolicyTopic(str, Enum):
    COUNSELLING = "COUNSELLING"
    YEAR3_SL = "YEAR3_SL"
    YEAR4_SL = "YEAR4_SL"
    CREDITS = "CREDITS"
    LIBRARY = "LIBRARY"
    SAT_P8 = "SAT_P8"
    LAB_SPAN = "LAB_SPAN"
    WEEKLY_QUOTAS = "WEEKLY_QUOTAS"
    MINORS = "MINORS"
    GPU_ROOMS = "GPU_ROOMS"
    TAS = "TAS"
    RELIEF = "RELIEF"
    BELL_TIMES = "BELL_TIMES"


class PolicyScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    program_codes: list[str] = Field(default_factory=list, max_length=50)
    cohort_years: list[int] = Field(default_factory=list, max_length=10)
    section_ids: list[int] = Field(default_factory=list, max_length=500)
    components: list[Literal["L", "T", "P", "ACTIVITY"]] = Field(default_factory=list, max_length=4)

    @field_validator("program_codes", "cohort_years", "section_ids", "components")
    @classmethod
    def normalize(cls, values):
        if any(isinstance(v, str) and not v.strip() for v in values):
            raise ValueError("Scope values must not be blank")
        if any(isinstance(v, int) and v <= 0 for v in values):
            raise ValueError("Scope IDs/years must be positive")
        return sorted(set(v.strip() if isinstance(v, str) else v for v in values))


class PolicyException(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    exception_id: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=1000)
    source_authority: str = Field(min_length=1, max_length=1000)
    scope: PolicyScope


class PolicyProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    academic_year_id: int = Field(gt=0)
    topic: PolicyTopic
    scope: PolicyScope = Field(default_factory=PolicyScope)
    rule_version: str = Field(min_length=1, max_length=60)
    effective_from: date
    effective_to: date
    parameters: dict[str, JsonValue]
    exceptions: list[PolicyException] = Field(default_factory=list, max_length=100)
    source_authority: str = Field(min_length=1, max_length=2000)
    reason: str = Field(min_length=1, max_length=2000)
    supersedes_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def valid_dates_and_exceptions(self):
        if self.effective_to < self.effective_from:
            raise ValueError("effective_to precedes effective_from")
        ids = [x.exception_id for x in self.exceptions]
        if len(set(ids)) != len(ids):
            raise ValueError("Exception IDs must be unique")
        try:
            if len(json.dumps(self.parameters, allow_nan=False).encode("utf-8")) > 65536:
                raise ValueError("Policy parameters exceed 64 KiB")
        except (ValueError, TypeError) as exc:
            raise ValueError("Policy parameters must be finite JSON within 64 KiB") from exc
        return self


class PolicyDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["REVIEWED", "APPROVED", "REJECTED", "REVOKED"]
    expected_sequence: int = Field(gt=0)
    reason: str = Field(min_length=1, max_length=2000)
    source_evidence: str = Field(min_length=1, max_length=2000)
