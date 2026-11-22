"""Request contracts for tenant-scoped one-occurrence calendar decisions."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator, model_validator


class OccurrenceMutationProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    occurrence_start: datetime
    replacement_start: datetime
    replacement_end: datetime
    summary: StrictStr = Field(min_length=1, max_length=255)
    room: StrictStr = Field(min_length=1, max_length=255)
    faculty: StrictStr = Field(min_length=1, max_length=255)
    reason: StrictStr = Field(min_length=1, max_length=2000)

    @field_validator("occurrence_start", "replacement_start", "replacement_end")
    @classmethod
    def require_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("calendar occurrence datetimes must include an explicit timezone")
        return value

    @model_validator(mode="after")
    def validate_replacement_interval(self):
        if self.replacement_end.astimezone(timezone.utc) <= self.replacement_start.astimezone(timezone.utc):
            raise ValueError("replacement_end must be after replacement_start")
        return self


class OccurrenceMutationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["APPROVED", "REJECTED"]
    expected_revision: int = Field(gt=0)
    reference: StrictStr = Field(min_length=1, max_length=128)
    provenance: StrictStr = Field(min_length=1, max_length=2000)
