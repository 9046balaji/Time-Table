"""Tenant-scoped self-service submission, locking, unlock-approval, and resource ownership models."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.models.base import BaseModel


class SelfServiceSubmission(BaseModel):
    __tablename__ = "self_service_submissions"

    institution_id = Column(
        Integer,
        ForeignKey("institutions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    entity_type = Column(String(20), nullable=False)  # FACULTY | ROOM
    entity_id = Column(Integer, nullable=False)
    owner_email = Column(String(150), nullable=False, index=True)
    status = Column(
        String(30),
        default="DRAFT",
        nullable=False,
        index=True,
    )  # DRAFT | SUBMITTED | LOCKED | UNLOCK_REQUESTED | APPROVED_FOR_EDIT | REJECTED
    revision = Column(Integer, default=1, nullable=False)
    payload_snapshot = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)

    submitted_at = Column(DateTime(timezone=True), nullable=True)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    locked_at = Column(DateTime(timezone=True), nullable=True)
    locked_by_email = Column(String(150), nullable=True)

    unlock_reason = Column(Text, nullable=True)
    unlock_requested_at = Column(DateTime(timezone=True), nullable=True)
    reviewed_by_email = Column(String(150), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_note = Column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "institution_id",
            "entity_type",
            "entity_id",
            name="uq_self_service_entity",
        ),
        CheckConstraint(
            "entity_type IN ('FACULTY', 'ROOM')",
            name="ck_self_service_entity_type",
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'SUBMITTED', 'LOCKED', 'UNLOCK_REQUESTED', 'APPROVED_FOR_EDIT', 'REJECTED')",
            name="ck_self_service_status",
        ),
        CheckConstraint("revision >= 1", name="ck_self_service_revision_pos"),
    )


class ResourceManagerAssignment(BaseModel):
    __tablename__ = "resource_manager_assignments"

    institution_id = Column(
        Integer,
        ForeignKey("institutions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_email = Column(String(150), nullable=False, index=True)
    room_id = Column(Integer, nullable=False, index=True)
    assigned_by_email = Column(String(150), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "institution_id",
            "user_email",
            "room_id",
            name="uq_rm_assignment_scope",
        ),
        ForeignKeyConstraint(
            ["institution_id", "room_id"],
            ["rooms.institution_id", "rooms.id"],
            name="fk_rm_assignment_room_tenant",
            ondelete="CASCADE",
        ),
    )
