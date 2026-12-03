"""
Notification ORM Models.

3 tables per Targeted_Notification_Agent_Architecture_And_Implementation_Report §3:
  1. notification_dispatches  — audit log for every notification event
  2. notification_recipients  — individual per-stakeholder delivery records
  3. venue_staff_assignments  — tracks physical venue staff responsibilities
"""

import enum
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import relationship

from app.models.base import Base
from app.models.constraints import TenantSetNullForeignKeyConstraint


class NotificationChannel(str, enum.Enum):
    WHATSAPP = "WHATSAPP"
    SMS = "SMS"
    EMAIL = "EMAIL"
    WEBSOCKET = "WEBSOCKET"
    PUSH = "PUSH"


class NotificationStatus(str, enum.Enum):
    PENDING = "PENDING"
    DELIVERED = "DELIVERED"
    SIMULATED = "SIMULATED"
    FAILED = "FAILED"
    ACKNOWLEDGED = "ACKNOWLEDGED"


class NotificationDispatch(Base):
    """
    Audit trail for every timetable-change notification batch.
    One row per change event regardless of number of recipients.
    """
    __tablename__ = "notification_dispatches"

    id = Column(Integer, primary_key=True, index=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    version_id = Column(Integer, nullable=True, index=True)
    version_snapshot = Column(JSON, nullable=True)
    trigger_source = Column(String(64), nullable=False)        # e.g. "apply_timetable_change"
    change_summary = Column(Text, nullable=True)
    diff_json = Column(JSON, nullable=True)                    # State diff output
    affected_sections_json = Column(JSON, nullable=True)       # List of section names
    total_recipients = Column(Integer, default=0)
    delivered_count = Column(Integer, default=0)
    failed_count = Column(Integer, default=0)
    dispatch_started_at = Column(DateTime(timezone=True), server_default=func.now())
    dispatch_completed_at = Column(DateTime(timezone=True), nullable=True)
    metadata_json = Column(JSON, nullable=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_notification_dispatches_inst_id"),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "version_id"],
            ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_notification_dispatches_version_tenant",
            set_null_columns=("version_id",),
        ),
    )

    recipients = relationship(
        "NotificationRecipient",
        back_populates="dispatch",
        lazy="dynamic",
        foreign_keys="NotificationRecipient.dispatch_id",
        primaryjoin="and_(NotificationDispatch.institution_id == NotificationRecipient.institution_id, NotificationDispatch.id == NotificationRecipient.dispatch_id)",
    )

    def __repr__(self) -> str:
        return f"<NotificationDispatch id={self.id} version={self.version_id} recipients={self.total_recipients}>"


class NotificationRecipient(Base):
    """
    Per-stakeholder delivery record with channel-specific delivery proof.
    """
    __tablename__ = "notification_recipients"

    id = Column(Integer, primary_key=True, index=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    dispatch_id = Column(Integer, nullable=False, index=True)
    stakeholder_type = Column(String(32), nullable=False)      # "FACULTY", "STUDENT", "HOD", "ADMIN"
    stakeholder_id = Column(String(128), nullable=False)       # faculty_id, section_name, email, phone
    stakeholder_name = Column(String(255), nullable=True)
    channel = Column(Enum(NotificationChannel), nullable=False, default=NotificationChannel.WHATSAPP)
    status = Column(Enum(NotificationStatus), nullable=False, default=NotificationStatus.PENDING)
    message_body = Column(Text, nullable=True)
    delivery_proof = Column(JSON, nullable=True)               # WhatsApp message ID or provider receipt
    error_detail = Column(Text, nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        ForeignKeyConstraint(
            ["institution_id", "dispatch_id"],
            ["notification_dispatches.institution_id", "notification_dispatches.id"],
            name="fk_notification_recipients_dispatch_tenant",
            ondelete="CASCADE",
        ),
    )

    dispatch = relationship(
        "NotificationDispatch",
        back_populates="recipients",
        foreign_keys=[dispatch_id],
        primaryjoin="and_(NotificationRecipient.institution_id == NotificationDispatch.institution_id, NotificationRecipient.dispatch_id == NotificationDispatch.id)",
    )

    def __repr__(self) -> str:
        return f"<NotificationRecipient id={self.id} {self.stakeholder_type}={self.stakeholder_name} {self.channel}:{self.status}>"


class VenueStaffAssignment(Base):
    """
    Tracks physical venue responsibilities for non-teaching staff (technicians, guards, janitors).
    Required for broadcasting maintenance-related venue notifications to venue-specific staff.
    """
    __tablename__ = "venue_staff_assignments"

    id = Column(Integer, primary_key=True, index=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    room_code = Column(String(32), nullable=False, index=True)
    staff_name = Column(String(255), nullable=False)
    role = Column(String(64), nullable=False)          # "TECHNICIAN", "SECURITY_GUARD", "LAB_ASSISTANT"
    contact_phone = Column(String(20), nullable=True)
    contact_email = Column(String(255), nullable=True)
    whatsapp_number = Column(String(20), nullable=True)
    is_active = Column(Integer, default=1)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    def __repr__(self) -> str:
        return f"<VenueStaffAssignment room={self.room_code} staff={self.staff_name} role={self.role}>"


class TimetableChangeSet(Base):
    """Server-captured before/after data awaiting an explicit notification send."""
    __tablename__ = "timetable_change_sets"

    id = Column(Integer, primary_key=True, index=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    version_id = Column(Integer, nullable=False, index=True)
    trigger_source = Column(String(64), nullable=False, default="manual_slot_update")
    before_entries = Column(JSON, nullable=False, default=list)
    after_entries = Column(JSON, nullable=False, default=list)
    status = Column(String(24), nullable=False, default="PENDING", index=True)
    dispatch_id = Column(Integer, ForeignKey("notification_dispatches.id", ondelete="SET NULL"), nullable=True)
    error_detail = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("uq_timetable_change_sets_inst_id", "institution_id", "id", unique=True),
        ForeignKeyConstraint(
            ["institution_id", "version_id"],
            ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_change_sets_version_tenant",
            ondelete="RESTRICT",
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "dispatch_id"],
            ["notification_dispatches.institution_id", "notification_dispatches.id"],
            name="fk_change_sets_dispatch_tenant",
            set_null_columns=("dispatch_id",),
        ),
    )
