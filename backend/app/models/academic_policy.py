"""Versioned academic proposals and append-only authorization history."""
from sqlalchemy import Column, Integer, String, Date, JSON, ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from app.models.base import BaseModel


class AcademicPolicyVersion(BaseModel):
    __tablename__ = "academic_policy_versions"
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    academic_year_id = Column(Integer, nullable=False)
    topic = Column(String(30), nullable=False)
    scope_key = Column(String(64), nullable=False)
    scope = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    revision = Column(Integer, nullable=False)
    rule_version = Column(String(60), nullable=False)
    effective_from = Column(Date, nullable=False)
    effective_to = Column(Date, nullable=False)
    parameters = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    exceptions = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    source_authority = Column(String(2000), nullable=False)
    proposal_reason = Column(String(2000), nullable=False)
    proposer_user_id = Column(Integer, nullable=False)
    proposer_email = Column(String(150), nullable=False)
    supersedes_id = Column(Integer, nullable=True)
    content_hash = Column(String(64), nullable=False)
    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_academic_policy_tenant_id"),
        UniqueConstraint("institution_id", "academic_year_id", "topic", "scope_key", "revision", name="uq_academic_policy_revision"),
        ForeignKeyConstraint(["institution_id", "academic_year_id"], ["academic_years.institution_id", "academic_years.id"], name="fk_academic_policy_year_tenant", ondelete="RESTRICT"),
        ForeignKeyConstraint(["institution_id", "supersedes_id"], ["academic_policy_versions.institution_id", "academic_policy_versions.id"], name="fk_academic_policy_predecessor_tenant", ondelete="RESTRICT"),
        CheckConstraint("effective_from <= effective_to", name="ck_academic_policy_dates"),
        CheckConstraint("revision > 0", name="ck_academic_policy_revision"),
    )


class AcademicPolicyEvent(BaseModel):
    __tablename__ = "academic_policy_events"
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    policy_version_id = Column(Integer, nullable=False)
    sequence = Column(Integer, nullable=False)
    action = Column(String(20), nullable=False)
    actor_user_id = Column(Integer, nullable=False)
    actor_email = Column(String(150), nullable=False)
    actor_role = Column(String(30), nullable=False)
    reason = Column(String(2000), nullable=False)
    source_evidence = Column(String(2000), nullable=False)
    previous_hash = Column(String(64), nullable=False)
    event_hash = Column(String(64), nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["institution_id", "policy_version_id"], ["academic_policy_versions.institution_id", "academic_policy_versions.id"], name="fk_academic_policy_event_tenant", ondelete="RESTRICT"),
        UniqueConstraint("institution_id", "policy_version_id", "sequence", name="uq_academic_policy_event_sequence"),
        CheckConstraint("sequence > 0", name="ck_academic_policy_event_sequence"),
        CheckConstraint("action IN ('PROPOSED','REVIEWED','APPROVED','REJECTED','REVOKED','SUPERSEDED')", name="ck_academic_policy_event_action"),
    )
