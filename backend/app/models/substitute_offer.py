"""Durable, tenant-scoped substitute offers and outbound delivery intent."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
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


class SubstituteOffer(BaseModel):
    __tablename__ = "substitute_offers"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    version_id = Column(Integer, nullable=False)
    timetable_entry_id = Column(Integer, ForeignKey("timetable_entries.id", ondelete="RESTRICT"), nullable=False)
    session_id = Column(Integer, nullable=False)
    original_faculty_id = Column(Integer, nullable=True)
    candidate_faculty_id = Column(Integer, nullable=False)
    recipient_phone = Column(String(32), nullable=False)
    original_faculty_name = Column(String(255), nullable=True)
    candidate_name = Column(String(255), nullable=False)
    reason = Column(Text, nullable=False)
    # Keep SQLite/unit-test portability while matching the PostgreSQL JSONB
    # columns declared by the durable-offer migration.
    slot_snapshot = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    candidate_queue = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    parent_offer_id = Column(Integer, nullable=True)
    source_version_token = Column(Integer, nullable=False)
    source_snapshot_sha256 = Column(String(64), nullable=False)
    status = Column(String(24), nullable=False, default="PENDING_SEND")
    token_key_id = Column(String(32), nullable=False)
    token_nonce = Column(String(64), nullable=False)
    token_digest = Column(String(64), nullable=False)
    idempotency_key = Column(String(128), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    response_action = Column(String(8), nullable=True)
    response_sender = Column(String(32), nullable=True)
    response_digest = Column(String(64), nullable=True)
    response_received_at = Column(DateTime(timezone=True), nullable=True)
    response_result = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_substitute_offers_inst_id"),
        UniqueConstraint("institution_id", "idempotency_key", name="uq_substitute_offers_idempotency"),
        UniqueConstraint("institution_id", "token_digest", name="uq_substitute_offers_token_digest"),
        ForeignKeyConstraint(
            ["institution_id", "version_id"],
            ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_substitute_offers_version_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "session_id"],
            ["agent_sessions.institution_id", "agent_sessions.id"],
            name="fk_substitute_offers_session_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "candidate_faculty_id"],
            ["faculty.institution_id", "faculty.id"],
            name="fk_substitute_offers_candidate_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "parent_offer_id"],
            ["substitute_offers.institution_id", "substitute_offers.id"],
            name="fk_substitute_offers_parent_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "original_faculty_id"],
            ["faculty.institution_id", "faculty.id"],
            name="fk_substitute_offers_original_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint("source_version_token > 0", name="ck_substitute_offer_source_token"),
        CheckConstraint("length(source_snapshot_sha256) = 64", name="ck_substitute_offer_source_digest"),
        CheckConstraint("length(token_digest) = 64", name="ck_substitute_offer_token_digest"),
        CheckConstraint(
            "status IN ('PENDING_SEND','PENDING','RESPONSE_QUEUED','PROCESSING','ACCEPTED','REJECTED','CASCADED','EXPIRED','CANCELLED','SEND_AMBIGUOUS','RESPONSE_FAILED')",
            name="ck_substitute_offer_status",
        ),
        CheckConstraint("response_action IS NULL OR response_action IN ('ACCEPT','REJECT')", name="ck_substitute_offer_response_action"),
        CheckConstraint(
            "(response_action IS NULL AND response_sender IS NULL AND response_digest IS NULL AND response_received_at IS NULL) OR "
            "(response_action IS NOT NULL AND response_sender IS NOT NULL AND response_digest IS NOT NULL AND response_received_at IS NOT NULL)",
            name="ck_substitute_offer_response_evidence",
        ),
        Index("ix_substitute_offers_ready", "institution_id", "status", "expires_at"),
        Index("ix_substitute_offers_entry", "institution_id", "timetable_entry_id", "status"),
        Index("ix_substitute_offers_parent", "institution_id", "parent_offer_id"),
    )


class SubstituteOfferOutbox(BaseModel):
    __tablename__ = "substitute_offer_outbox"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    offer_id = Column(Integer, nullable=False)
    message_kind = Column(String(24), nullable=False, default="OFFER")
    status = Column(String(24), nullable=False, default="PENDING")
    attempts = Column(Integer, nullable=False, default=0)
    lease_token = Column(String(64), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    next_attempt_at = Column(DateTime(timezone=True), nullable=True)
    provider_message_id = Column(String(255), nullable=True)
    last_error = Column(Text, nullable=True)
    idempotency_key = Column(String(128), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_substitute_offer_outbox_inst_id"),
        UniqueConstraint("institution_id", "idempotency_key", name="uq_substitute_offer_outbox_idempotency"),
        ForeignKeyConstraint(
            ["institution_id", "offer_id"],
            ["substitute_offers.institution_id", "substitute_offers.id"],
            name="fk_substitute_offer_outbox_offer_tenant",
            ondelete="RESTRICT",
        ),
        CheckConstraint("message_kind IN ('OFFER','CONFIRMATION','REJECTION')", name="ck_substitute_offer_outbox_kind"),
        CheckConstraint("status IN ('PENDING','CLAIMED','SENDING','RETRY','COMPLETED','AMBIGUOUS','DEAD')", name="ck_substitute_offer_outbox_status"),
        CheckConstraint("attempts >= 0", name="ck_substitute_offer_outbox_attempts"),
        Index("ix_substitute_offer_outbox_ready", "status", "next_attempt_at"),
    )
