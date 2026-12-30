"""Strict Pydantic v2 schemas for institution-scoped user management."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator


class UserCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=150)
    full_name: Optional[str] = Field(default=None, max_length=150)
    role: str = Field(..., min_length=2, max_length=30)
    dept_id: Optional[StrictInt] = Field(default=None, gt=0)
    password: Optional[str] = Field(default=None, min_length=12, max_length=128)
    generate_temporary_password: StrictBool = Field(default=False)
    must_change_password: StrictBool = Field(default=True)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        norm = value.strip().lower()
        if "@" not in norm or "." not in norm.split("@")[-1] or any(c.isspace() for c in norm):
            raise ValueError("Enter a valid email address.")
        return norm

    @field_validator("role")
    @classmethod
    def normalize_role(cls, value: str) -> str:
        return value.strip().upper()


class UserUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: Optional[str] = Field(default=None, max_length=150)
    role: Optional[str] = Field(default=None, min_length=2, max_length=30)
    dept_id: Optional[StrictInt] = Field(default=None, gt=0)
    clear_dept: StrictBool = Field(default=False)

    @field_validator("role")
    @classmethod
    def normalize_role(cls, value: Optional[str]) -> Optional[str]:
        return value.strip().upper() if value is not None else None


class UserPasswordResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_password: Optional[str] = Field(default=None, min_length=12, max_length=128)
    generate_temporary_password: StrictBool = Field(default=False)
    must_change_password: StrictBool = Field(default=True)


class UserSummary(BaseModel):
    id: int
    institution_id: int
    email: str
    full_name: Optional[str] = None
    role: str
    dept_id: Optional[int] = None
    dept_code: Optional[str] = None
    dept_name: Optional[str] = None
    is_active: bool
    must_change_password: bool = False
    password_updated_at: Optional[datetime] = None
    last_login_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class UserCreateResponse(BaseModel):
    user: UserSummary
    temporary_password: Optional[str] = None


class UserPasswordResetResponse(BaseModel):
    user_id: int
    email: str
    must_change_password: bool
    sessions_revoked: bool
    temporary_password: Optional[str] = None


class UserListResponse(BaseModel):
    items: List[UserSummary]
    total: int
    limit: int
    offset: int


class UserAuditLogEntry(BaseModel):
    id: int
    institution_id: int
    user_id: Optional[str] = None
    action: str
    entity_type: str
    entity_id: Optional[str] = None
    old_values: Optional[Dict[str, Any]] = None
    new_values: Optional[Dict[str, Any]] = None
    timestamp: Optional[datetime] = None
