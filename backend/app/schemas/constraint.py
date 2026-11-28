from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field, ConfigDict


class ConstraintBase(BaseModel):
    code: str = Field(..., max_length=20, description="Unique constraint identifier (up to 20 characters)")
    name: str = Field(..., description="Human-readable constraint title")
    type: str = Field("HARD", description="HARD or SOFT constraint")
    category: str = Field("GENERAL", description="Category grouping (ROOM_EXCLUSIVITY, FACULTY_WORKLOAD, TEMPORAL_LOCK, SECTION_QUOTA, BUILDING_TRANSIT, COMBINED_COHORT, CUSTOM)")
    default_weight: int = Field(1000, ge=0, description="Baseline penalty weight")
    weight: int = Field(1000, ge=0, description="Current operational penalty weight")
    is_active: bool = Field(True, description="Whether constraint is active in solver evaluation")
    is_locked: bool = Field(True, description="Lock flag preventing unauthorized modifications")
    is_custom: bool = Field(False, description="Flag indicating custom user-defined constraint")
    description: Optional[str] = Field(None, description="Detailed description and institutional regulation reference")
    parameters: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Structured threshold parameters")


class ConstraintCreate(ConstraintBase):
    pass


class ConstraintUpdate(BaseModel):
    name: Optional[str] = None
    type: Optional[str] = None
    category: Optional[str] = None
    weight: Optional[int] = Field(None, ge=0)
    is_active: Optional[bool] = None
    description: Optional[str] = None
    parameters: Optional[Dict[str, Any]] = None
    override_lock: Optional[bool] = Field(False, description="Explicit flag required to modify a locked constraint")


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
