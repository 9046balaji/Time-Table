"""Tenant-scoped durable agent workflow checkpoints and immutable snapshots."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.models.base import BaseModel


class AgentWorkflowCandidateSnapshot(BaseModel):
    __tablename__ = "agent_workflow_candidate_snapshots"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_id = Column(Integer, nullable=False)
    workflow_id = Column(String(36), nullable=False)
    base_timetable_version_id = Column(Integer, nullable=False)
    base_version_sha256 = Column(String(64), nullable=False)
    candidate_entries = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    candidate_sha256 = Column(String(64), nullable=False)
    proposer_user_id = Column(Integer, nullable=False)
    proposer_email = Column(String(150), nullable=False)
    proposer_role = Column(String(30), nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_agent_workflow_candidate_tenant_id"),
        UniqueConstraint("institution_id", "workflow_id", "candidate_sha256", name="uq_agent_workflow_candidate_digest"),
        ForeignKeyConstraint(
            ["institution_id", "session_id"], ["agent_sessions.institution_id", "agent_sessions.id"],
            name="fk_agent_workflow_candidate_session_tenant", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "base_timetable_version_id"], ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_agent_workflow_candidate_version_tenant", ondelete="RESTRICT",
        ),
        CheckConstraint(
            "length(candidate_sha256) = 64 AND length(base_version_sha256) = 64",
            name="ck_agent_workflow_candidate_hash",
        ),
    )


class AgentWorkflowCheckpoint(BaseModel):
    __tablename__ = "agent_workflow_checkpoints"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_id = Column(Integer, nullable=False)
    workflow_id = Column(String(36), nullable=False)
    revision = Column(Integer, nullable=False, default=1)
    status = Column(String(32), nullable=False, default="pending_approval")
    approval_status = Column(String(24), nullable=False, default="pending_approval")
    state_json = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    candidate_snapshot_id = Column(Integer, nullable=False)
    candidate_sha256 = Column(String(64), nullable=False)
    base_timetable_version_id = Column(Integer, nullable=False)
    base_version_sha256 = Column(String(64), nullable=False)
    created_by_user_id = Column(Integer, nullable=False)
    created_by_email = Column(String(150), nullable=False)
    idempotency_key = Column(String(128), nullable=False)

    __table_args__ = (
        Index(
            "ix_agent_workflow_checkpoint_session_status",
            "institution_id", "session_id", "status",
        ),
        UniqueConstraint("institution_id", "id", name="uq_agent_workflow_checkpoint_tenant_id"),
        UniqueConstraint("institution_id", "workflow_id", name="uq_agent_workflow_checkpoint_workflow"),
        UniqueConstraint("institution_id", "idempotency_key", name="uq_agent_workflow_checkpoint_idempotency"),
        ForeignKeyConstraint(
            ["institution_id", "session_id"], ["agent_sessions.institution_id", "agent_sessions.id"],
            name="fk_agent_workflow_checkpoint_session_tenant", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "candidate_snapshot_id"],
            ["agent_workflow_candidate_snapshots.institution_id", "agent_workflow_candidate_snapshots.id"],
            name="fk_agent_workflow_checkpoint_candidate_tenant", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "base_timetable_version_id"], ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_agent_workflow_checkpoint_version_tenant", ondelete="RESTRICT",
        ),
        CheckConstraint("revision > 0", name="ck_agent_workflow_checkpoint_revision"),
        CheckConstraint("status IN ('pending_approval','approved','rejected','validated_not_persisted','validation_failed','applied')", name="ck_agent_workflow_checkpoint_status"),
        CheckConstraint("approval_status IN ('pending_approval','approved','rejected')", name="ck_agent_workflow_checkpoint_approval"),
    )


class AgentWorkflowEvent(BaseModel):
    __tablename__ = "agent_workflow_events"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_id = Column(Integer, nullable=False)
    workflow_id = Column(String(36), nullable=False)
    sequence = Column(Integer, nullable=False)
    event_type = Column(String(32), nullable=False)
    actor_user_id = Column(Integer, nullable=False)
    actor_email = Column(String(150), nullable=False)
    actor_role = Column(String(30), nullable=False)
    rationale = Column(Text, nullable=False)
    candidate_snapshot_id = Column(Integer, nullable=False)
    candidate_sha256 = Column(String(64), nullable=False)
    base_timetable_version_id = Column(Integer, nullable=False)
    base_version_sha256 = Column(String(64), nullable=False)
    idempotency_key = Column(String(128), nullable=False)
    previous_hash = Column(String(64), nullable=False)
    event_hash = Column(String(64), nullable=False)
    payload = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)

    __table_args__ = (
        Index(
            "ix_agent_workflow_events_cursor",
            "institution_id", "workflow_id", "sequence",
        ),
        UniqueConstraint("institution_id", "workflow_id", "sequence", name="uq_agent_workflow_event_sequence"),
        UniqueConstraint("institution_id", "idempotency_key", name="uq_agent_workflow_event_idempotency"),
        ForeignKeyConstraint(
            ["institution_id", "session_id"], ["agent_sessions.institution_id", "agent_sessions.id"],
            name="fk_agent_workflow_event_session_tenant", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "workflow_id"], ["agent_workflow_checkpoints.institution_id", "agent_workflow_checkpoints.workflow_id"],
            name="fk_agent_workflow_event_checkpoint_tenant", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "candidate_snapshot_id"],
            ["agent_workflow_candidate_snapshots.institution_id", "agent_workflow_candidate_snapshots.id"],
            name="fk_agent_workflow_event_candidate_tenant", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "base_timetable_version_id"], ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_agent_workflow_event_version_tenant", ondelete="RESTRICT",
        ),
        CheckConstraint("sequence > 0", name="ck_agent_workflow_event_sequence"),
        CheckConstraint("event_type IN ('CHECKPOINT_CREATED','APPROVED','REJECTED','RESUMED','VALIDATED_NOT_PERSISTED','VALIDATION_FAILED','REPAIR_APPLIED')", name="ck_agent_workflow_event_type"),
        CheckConstraint(
            "length(candidate_sha256) = 64 AND length(base_version_sha256) = 64 "
            "AND length(previous_hash) = 64 AND length(event_hash) = 64",
            name="ck_agent_workflow_event_hashes",
        ),
    )
