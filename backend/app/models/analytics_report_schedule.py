"""Tenant-scoped opt-in analytics report schedules and delivery state."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    SmallInteger,
    String,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.models.base import BaseModel


class AnalyticsReportSchedule(BaseModel):
    __tablename__ = "analytics_report_schedules"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False)
    version_id = Column(Integer, nullable=True)
    follow_current_version = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    frequency = Column(String(12), nullable=False)
    day_of_week = Column(SmallInteger, nullable=True)
    day_of_month = Column(SmallInteger, nullable=True)
    local_time = Column(Time, nullable=False)
    timezone = Column(String(64), nullable=False)
    recipient_user_ids = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    channel = Column(String(16), nullable=False, default="EMAIL", server_default="EMAIL")
    status = Column(String(16), nullable=False, default="PAUSED", server_default="PAUSED")
    consent_confirmed_at = Column(DateTime(timezone=True), nullable=True)
    consent_confirmed_by_user_id = Column(Integer, nullable=True)
    created_by_user_id = Column(Integer, nullable=False)
    schedule_revision = Column(Integer, nullable=False, default=1, server_default="1")
    next_run_at = Column(DateTime(timezone=True), nullable=True)
    last_period_key = Column(String(96), nullable=True)
    last_delivery_status = Column(String(24), nullable=True)
    last_failure_code = Column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_analytics_report_schedules_inst_id"),
        ForeignKeyConstraint(
            ["institution_id", "version_id"],
            ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_analytics_report_schedules_version_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint("frequency IN ('weekly','monthly')", name="ck_analytics_report_schedules_frequency"),
        CheckConstraint("channel = 'EMAIL'", name="ck_analytics_report_schedules_channel"),
        CheckConstraint("status IN ('PAUSED','ACTIVE','DELETED')", name="ck_analytics_report_schedules_status"),
        CheckConstraint("schedule_revision > 0", name="analytics_report_schedules_schedule_revision_check"),
        CheckConstraint(
            "((frequency = 'weekly' AND day_of_week BETWEEN 0 AND 6 AND day_of_month IS NULL) "
            "OR (frequency = 'monthly' AND day_of_month BETWEEN 1 AND 28 AND day_of_week IS NULL))",
            name="ck_analytics_report_schedules_recurrence",
        ),
        CheckConstraint(
            "((follow_current_version IS TRUE AND version_id IS NULL) "
            "OR (follow_current_version IS FALSE AND version_id IS NOT NULL))",
            name="ck_analytics_report_schedules_version_scope",
        ),
        Index(
            "ix_analytics_report_schedules_institution",
            "institution_id",
        ),
        Index(
            "ix_analytics_report_schedules_due",
            "status",
            "next_run_at",
            postgresql_where=text("status = 'ACTIVE'"),
            sqlite_where=text("status = 'ACTIVE'"),
        ),
    )


class AnalyticsReportDelivery(BaseModel):
    """Operational lifecycle state for one scheduled report period."""

    __tablename__ = "analytics_report_deliveries"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False)
    schedule_id = Column(Integer, nullable=False)
    timetable_version_id = Column(Integer, nullable=True)
    audit_run_id = Column(Integer, nullable=True)
    period_key = Column(String(96), nullable=False)
    status = Column(String(24), nullable=False, default="PENDING", server_default="PENDING")
    recipient_count = Column(Integer, nullable=False, default=0, server_default="0")
    delivered_count = Column(Integer, nullable=False, default=0, server_default="0")
    failed_count = Column(Integer, nullable=False, default=0, server_default="0")
    attempt_count = Column(Integer, nullable=False, default=0, server_default="0")
    payload_sha256 = Column(String(64), nullable=True)
    failure_code = Column(String(64), nullable=True)
    notification_dispatch_id = Column(Integer, nullable=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "institution_id", "schedule_id", "period_key",
            name="uq_analytics_report_deliveries_period",
        ),
        UniqueConstraint("institution_id", "id", name="uq_analytics_report_deliveries_inst_id"),
        ForeignKeyConstraint(
            ["institution_id", "schedule_id"],
            ["analytics_report_schedules.institution_id", "analytics_report_schedules.id"],
            name="fk_analytics_report_deliveries_schedule_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "timetable_version_id"],
            ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_analytics_report_deliveries_version_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "audit_run_id"],
            ["analytics_audit_runs.institution_id", "analytics_audit_runs.id"],
            name="fk_analytics_report_deliveries_audit_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "notification_dispatch_id"],
            ["notification_dispatches.institution_id", "notification_dispatches.id"],
            name="fk_analytics_report_deliveries_dispatch_tenant",
            # Keep the tenant key intact; nullable composite FK values are already
            # optional, while SET NULL would also attempt to null institution_id.
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('PENDING','SENDING','SENT','PARTIAL','FAILED','SKIPPED','UNKNOWN')",
            name="ck_analytics_report_deliveries_status",
        ),
        CheckConstraint("recipient_count >= 0", name="analytics_report_deliveries_recipient_count_check"),
        CheckConstraint("delivered_count >= 0", name="analytics_report_deliveries_delivered_count_check"),
        CheckConstraint("failed_count >= 0", name="analytics_report_deliveries_failed_count_check"),
        CheckConstraint("attempt_count >= 0", name="analytics_report_deliveries_attempt_count_check"),
        Index("ix_analytics_report_deliveries_schedule", "institution_id", "schedule_id", "created_at"),
        Index(
            "ix_analytics_report_deliveries_due",
            "status",
            "claimed_at",
            postgresql_where=text("status IN ('PENDING', 'SENDING')"),
            sqlite_where=text("status IN ('PENDING', 'SENDING')"),
        ),
    )
