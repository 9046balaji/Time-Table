"""Immutable, tenant-scoped evidence produced by an analytics audit run."""

from sqlalchemy import (
    CheckConstraint, Column, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, Integer, JSON, String, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.models.base import BaseModel


class AnalyticsAuditRun(BaseModel):
    __tablename__ = "analytics_audit_runs"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    timetable_version_id = Column(Integer, nullable=False)
    audit_run_key = Column(String(36), nullable=False, unique=True)
    status = Column(String(16), nullable=False)
    checker_name = Column(String(80), nullable=False)
    checker_version = Column(String(80), nullable=False)
    policy_sha256 = Column(String(64), nullable=False)
    source_sha256 = Column(String(64), nullable=False)
    evidence_sha256 = Column(String(64), nullable=False)
    rule_coverage = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    summary = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=False)
    failure_reason = Column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_analytics_audit_runs_inst_id"),
        ForeignKeyConstraint(
            ["institution_id", "timetable_version_id"],
            ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_analytics_audit_runs_version_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('complete','partial','failed')", name="ck_analytics_audit_runs_status"),
        Index(
            "ix_analytics_audit_runs_version_created",
            "institution_id", "timetable_version_id", text("created_at DESC"),
        ),
    )
