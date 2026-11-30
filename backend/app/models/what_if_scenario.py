"""Immutable, tenant-scoped evidence for completed what-if solver runs."""
from sqlalchemy import (
    CheckConstraint, Column, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, Integer, JSON, String, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base


class WhatIfScenarioEvidence(Base):
    __tablename__ = "what_if_scenario_evidence"

    id = Column(Integer, primary_key=True, autoincrement=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False)
    job_id = Column(String(36), nullable=False)
    baseline_version_id = Column(Integer, nullable=False)
    scenario_name = Column(String(100), nullable=False)
    status = Column(String(24), nullable=False)
    baseline_sha256 = Column(String(64), nullable=False)
    result_sha256 = Column(String(64), nullable=False)
    result_json = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_what_if_evidence_inst_id"),
        UniqueConstraint("institution_id", "job_id", name="uq_what_if_evidence_job"),
        ForeignKeyConstraint(
            ["institution_id", "job_id"], ["solve_jobs.institution_id", "solve_jobs.id"],
            name="fk_what_if_evidence_job_tenant", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "baseline_version_id"],
            ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_what_if_evidence_version_tenant", ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('validated', 'rejected')", name="ck_what_if_evidence_status"),
        Index("ix_what_if_evidence_version_created", "institution_id", "baseline_version_id", "completed_at"),
    )
