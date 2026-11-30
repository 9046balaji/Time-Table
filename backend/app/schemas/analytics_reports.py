from datetime import time
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator

class ScheduleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: StrictInt | None = Field(default=None, gt=0)
    follow_current_version: bool = False
    frequency: str
    day_of_week: StrictInt | None = None
    day_of_month: StrictInt | None = None
    local_time: time
    timezone: str = Field(min_length=1, max_length=64)
    recipient_user_ids: list[StrictInt] = Field(min_length=1, max_length=100)
    consent_confirmed: StrictBool

    @field_validator("frequency")
    @classmethod
    def valid_frequency(cls, value):
        if value not in {"weekly", "monthly"}:
            raise ValueError("frequency must be weekly or monthly")
        return value

class SchedulePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str

    @field_validator("status")
    @classmethod
    def valid_status(cls, value):
        if value not in {"ACTIVE", "PAUSED", "DELETED"}:
            raise ValueError("status must be ACTIVE, PAUSED, or DELETED")
        return value
