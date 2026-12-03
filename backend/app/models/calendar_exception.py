"""Tenant-scoped approval and durable outbox for one-off calendar changes."""

from sqlalchemy import (
    Column, Date, DateTime, ForeignKey, ForeignKeyConstraint, Integer, String,
    Text, UniqueConstraint, CheckConstraint, Index,
)
from app.models.base import BaseModel


class CalendarEventSeries(BaseModel):
    __tablename__ = "calendar_event_series"

    # PostgreSQL already indexes a primary key; avoid BaseModel's redundant
    # standalone id index for this event table.
    id = Column(Integer, primary_key=True, index=False, autoincrement=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    version_id = Column(Integer, nullable=False)
    publication_approval_id = Column(Integer, nullable=False)
    teaching_session_id = Column(String(120), nullable=False)
    uid = Column(String(255), nullable=False)
    timezone_name = Column(String(64), nullable=False)
    weekdays_iso = Column(Text, nullable=False)  # comma-separated canonical ISO weekday numbers
    recurrence_frequency = Column(String(12), nullable=False)
    starts_on = Column(Date, nullable=False)
    ends_on = Column(Date, nullable=False)
    local_start_time = Column(String(8), nullable=False)
    local_end_time = Column(String(8), nullable=False)
    sequence = Column(Integer, nullable=False, default=0)
    publication_status = Column(String(16), nullable=False, default="DRAFT")
    approval_status = Column(String(16), nullable=False, default="PENDING")
    approval_ref = Column(String(128), nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_calendar_series_inst_id"),
        UniqueConstraint("institution_id", "version_id", "teaching_session_id", name="uq_calendar_series_session"),
        ForeignKeyConstraint(["institution_id", "version_id"], ["timetable_versions.institution_id", "timetable_versions.id"], name="fk_calendar_series_version_tenant"),
        ForeignKeyConstraint(["institution_id", "publication_approval_id"], ["calendar_publication_approvals.institution_id", "calendar_publication_approvals.id"], name="fk_calendar_series_approval_tenant"),
        CheckConstraint("sequence >= 0", name="ck_calendar_series_sequence"),
        CheckConstraint("recurrence_frequency IN ('WEEKLY','ONCE')", name="ck_calendar_series_frequency"),
        CheckConstraint("publication_status IN ('DRAFT','PUBLISHED','REVOKED')", name="ck_calendar_series_publication_status"),
        CheckConstraint("approval_status IN ('PENDING','APPROVED','REJECTED')", name="ck_calendar_series_approval_status"),
    )


class CalendarPublicationApproval(BaseModel):
    __tablename__ = "calendar_publication_approvals"

    id = Column(Integer, primary_key=True, index=False, autoincrement=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    version_id = Column(Integer, nullable=False)
    approval_ref = Column(String(128), nullable=False)
    approved_by = Column(Integer, nullable=False)
    approved_at = Column(DateTime(timezone=True), nullable=False)
    provenance = Column(Text, nullable=False)
    snapshot_sha256 = Column(String(64), nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_calendar_publication_approvals_inst_id"),
        UniqueConstraint("institution_id", "version_id", name="uq_calendar_publication_approvals_version"),
        ForeignKeyConstraint(["institution_id", "version_id"], ["timetable_versions.institution_id", "timetable_versions.id"], name="fk_calendar_publication_approval_version_tenant"),
    )


class CalendarOccurrenceMutation(BaseModel):
    __tablename__ = "calendar_occurrence_mutations"

    id = Column(Integer, primary_key=True, index=False, autoincrement=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    series_id = Column(Integer, nullable=False)
    occurrence_start = Column(DateTime(timezone=True), nullable=False)
    replacement_start = Column(DateTime(timezone=True), nullable=False)
    replacement_end = Column(DateTime(timezone=True), nullable=False)
    summary = Column(String(255), nullable=False)
    room = Column(String(255), nullable=False, default="TBD")
    faculty = Column(String(255), nullable=False, default="TBD")
    proposed_by = Column(Integer, nullable=False)
    proposal_reason = Column(Text, nullable=False)
    proposal_sha256 = Column(String(64), nullable=False)
    status = Column(String(16), nullable=False, default="PENDING")
    revision = Column(Integer, nullable=False, default=1)
    decision_by = Column(Integer, nullable=True)
    decision_at = Column(DateTime(timezone=True), nullable=True)
    decision_ref = Column(String(128), nullable=True)
    decision_provenance = Column(Text, nullable=True)
    decision_idempotency_key = Column(String(128), nullable=True)
    decision_sha256 = Column(String(64), nullable=True)
    # Compatibility fields consumed by the immutable exception emitter. Set
    # these only on approval; rejected decisions are represented above.
    approval_ref = Column(String(128), nullable=True)
    approved_by = Column(Integer, nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    idempotency_key = Column(String(128), nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_calendar_mutation_inst_id"),
        UniqueConstraint("institution_id", "idempotency_key", name="uq_calendar_mutation_idempotency"),
        UniqueConstraint("institution_id", "decision_idempotency_key", name="uq_calendar_mutation_decision_idempotency"),
        ForeignKeyConstraint(["institution_id", "series_id"], ["calendar_event_series.institution_id", "calendar_event_series.id"], name="fk_calendar_mutation_series_tenant", ondelete="RESTRICT"),
        CheckConstraint("status IN ('PENDING','APPROVED','REJECTED')", name="ck_calendar_mutation_status"),
        CheckConstraint("replacement_end > replacement_start", name="ck_calendar_mutation_replacement_bounds"),
        CheckConstraint("revision > 0", name="ck_calendar_mutation_revision"),
        CheckConstraint("length(proposal_sha256) = 64", name="ck_calendar_mutation_proposal_digest"),
        CheckConstraint("decision_sha256 IS NULL OR length(decision_sha256) = 64", name="ck_calendar_mutation_decision_digest"),
        CheckConstraint(
            "(status = 'PENDING' AND decision_by IS NULL AND decision_at IS NULL AND decision_ref IS NULL "
            "AND decision_provenance IS NULL AND decision_idempotency_key IS NULL AND decision_sha256 IS NULL) OR "
            "(status IN ('APPROVED','REJECTED') AND decision_by IS NOT NULL AND decision_at IS NOT NULL "
            "AND decision_ref IS NOT NULL AND decision_provenance IS NOT NULL "
            "AND decision_idempotency_key IS NOT NULL AND decision_sha256 IS NOT NULL "
            "AND ((status = 'APPROVED' AND approval_ref = decision_ref AND approved_by = decision_by AND approved_at = decision_at) "
            "OR (status = 'REJECTED' AND approval_ref IS NULL AND approved_by IS NULL AND approved_at IS NULL)))",
            name="ck_calendar_mutation_decision_evidence",
        ),
    )


class CalendarExceptionOutbox(BaseModel):
    __tablename__ = "calendar_exception_outbox"

    id = Column(Integer, primary_key=True, index=False, autoincrement=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    mutation_id = Column(Integer, nullable=False)
    sequence = Column(Integer, nullable=False)
    idempotency_key = Column(String(128), nullable=False)
    ical_payload = Column(Text, nullable=False)
    payload_digest = Column(String(64), nullable=False)
    status = Column(String(16), nullable=False, default="PENDING")
    attempts = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
    next_attempt_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_calendar_outbox_inst_id"),
        UniqueConstraint("institution_id", "mutation_id", name="uq_calendar_outbox_mutation"),
        UniqueConstraint("institution_id", "idempotency_key", name="uq_calendar_outbox_idempotency"),
        ForeignKeyConstraint(["institution_id", "mutation_id"], ["calendar_occurrence_mutations.institution_id", "calendar_occurrence_mutations.id"], name="fk_calendar_outbox_mutation_tenant", ondelete="RESTRICT"),
        CheckConstraint("sequence >= 1", name="ck_calendar_outbox_sequence"),
        CheckConstraint("attempts >= 0", name="ck_calendar_outbox_attempts"),
        CheckConstraint("status IN ('PENDING','RETRY','COMPLETED','DEAD')", name="ck_calendar_outbox_status"),
        Index("ix_calendar_outbox_ready", "status", "next_attempt_at"),
    )
