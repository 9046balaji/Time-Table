"""Durable, tenant-scoped solve job identity and replayable progress events."""
from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, Integer, JSON, String, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import Base


class SolveJob(Base):
    __tablename__ = "solve_jobs"

    id = Column(String(36), primary_key=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False)
    request_kind = Column(String(24), nullable=False)
    idempotency_key = Column(String(128), nullable=False)
    status = Column(String(20), nullable=False, default="queued")
    request_snapshot = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    input_sha256 = Column(String(64), nullable=False)
    policy_snapshot = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    policy_sha256 = Column(String(64), nullable=False)
    source_sha256 = Column(String(64), nullable=False)
    policy_snapshot_status = Column(String(30), nullable=False, default="CAPTURED_NOT_COMPILED")
    event_sequence = Column(Integer, nullable=False, default=0)
    attempt_count = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=3)
    cancel_requested = Column(Boolean, nullable=False, default=False)
    # The job row is also the transactional dispatch intent/outbox. The API
    # commits this intent with the request snapshot before attempting Redis;
    # reconnect/poll/retry requests can safely reclaim it after a crash.
    dispatch_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    dispatch_next_at = Column(DateTime(timezone=True), nullable=True)
    dispatch_lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    dispatch_sent_at = Column(DateTime(timezone=True), nullable=True)
    dispatch_error = Column(String(60), nullable=True)
    celery_task_id = Column(String(36), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    solver_run_id = Column(Integer, nullable=True)
    committed_version_id = Column(Integer, nullable=True)
    outcome_json = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    error_code = Column(String(60), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_solve_jobs_tenant_id"),
        UniqueConstraint("institution_id", "idempotency_key", name="uq_solve_jobs_tenant_idempotency"),
        ForeignKeyConstraint(
            ["institution_id", "solver_run_id"],
            ["solver_runs.institution_id", "solver_runs.id"],
            name="fk_solve_jobs_solver_run_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "committed_version_id"],
            ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_solve_jobs_version_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('queued','running','candidate','validating','draft','published','what_if_complete','failed','cancelled')",
            name="ck_solve_jobs_status",
        ),
        CheckConstraint("attempt_count >= 0 AND max_attempts BETWEEN 1 AND 5", name="ck_solve_jobs_attempts"),
        CheckConstraint("dispatch_attempts >= 0 AND dispatch_attempts <= 5", name="ck_solve_jobs_dispatch_attempts"),
        Index("ix_solve_jobs_tenant_status_created", "institution_id", "status", "created_at"),
        Index("ix_solve_jobs_dispatch_due", "status", "dispatch_next_at", "dispatch_lease_expires_at"),
    )

    events = relationship("SolveJobEvent", back_populates="job", passive_deletes=True)


class SolveJobEvent(Base):
    __tablename__ = "solve_job_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    institution_id = Column(Integer, nullable=False)
    job_id = Column(String(36), nullable=False)
    sequence = Column(Integer, nullable=False)
    event_type = Column(String(40), nullable=False)
    status = Column(String(20), nullable=False)
    payload = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["institution_id", "job_id"],
            ["solve_jobs.institution_id", "solve_jobs.id"],
            name="fk_solve_job_events_job_tenant",
            ondelete="CASCADE",
        ),
        UniqueConstraint("institution_id", "job_id", "sequence", name="uq_solve_job_events_sequence"),
        Index("ix_solve_job_events_cursor", "institution_id", "job_id", "sequence"),
        CheckConstraint("sequence > 0", name="ck_solve_job_event_sequence"),
    )

    job = relationship("SolveJob", back_populates="events")
