"""Persist approved one-occurrence calendar changes and retryable outbox.

Revision ID: 20261117_calendar_exception
Revises: 20261117_agent_workflow_apply
"""
from alembic import op
import sqlalchemy as sa


revision = "20261117_calendar_exception"
down_revision = "20261117_agent_workflow_apply"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "calendar_publication_approvals",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("version_id", sa.Integer(), nullable=False),
        sa.Column("approval_ref", sa.String(128), nullable=False),
        sa.Column("approved_by", sa.Integer(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provenance", sa.Text(), nullable=False),
        sa.Column("snapshot_sha256", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "version_id"], ["timetable_versions.institution_id", "timetable_versions.id"], name="fk_calendar_publication_approval_version_tenant"),
        sa.UniqueConstraint("institution_id", "id", name="uq_calendar_publication_approvals_inst_id"),
        sa.UniqueConstraint("institution_id", "version_id", name="uq_calendar_publication_approvals_version"),
    )
    op.create_index("ix_calendar_publication_approvals_institution_id", "calendar_publication_approvals", ["institution_id"])

    op.create_table(
        "calendar_event_series",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("version_id", sa.Integer(), nullable=False),
        sa.Column("publication_approval_id", sa.Integer(), nullable=False),
        sa.Column("teaching_session_id", sa.String(120), nullable=False),
        sa.Column("uid", sa.String(255), nullable=False),
        sa.Column("timezone_name", sa.String(64), nullable=False),
        sa.Column("weekdays_iso", sa.Text(), nullable=False),
        sa.Column("recurrence_frequency", sa.String(12), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("local_start_time", sa.String(8), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("publication_status", sa.String(16), nullable=False, server_default="DRAFT"),
        sa.Column("approval_status", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("approval_ref", sa.String(128), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "version_id"], ["timetable_versions.institution_id", "timetable_versions.id"], name="fk_calendar_series_version_tenant"),
        sa.ForeignKeyConstraint(["institution_id", "publication_approval_id"], ["calendar_publication_approvals.institution_id", "calendar_publication_approvals.id"], name="fk_calendar_series_approval_tenant"),
        sa.UniqueConstraint("institution_id", "id", name="uq_calendar_series_inst_id"),
        sa.UniqueConstraint("institution_id", "version_id", "teaching_session_id", name="uq_calendar_series_session"),
        sa.CheckConstraint("sequence >= 0", name="ck_calendar_series_sequence"),
        sa.CheckConstraint("recurrence_frequency IN ('WEEKLY','ONCE')", name="ck_calendar_series_frequency"),
        sa.CheckConstraint("publication_status IN ('DRAFT','PUBLISHED','REVOKED')", name="ck_calendar_series_publication_status"),
        sa.CheckConstraint("approval_status IN ('PENDING','APPROVED','REJECTED')", name="ck_calendar_series_approval_status"),
    )
    op.create_index("ix_calendar_event_series_institution_id", "calendar_event_series", ["institution_id"])

    op.create_table(
        "calendar_occurrence_mutations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("series_id", sa.Integer(), nullable=False),
        sa.Column("occurrence_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("replacement_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("replacement_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("summary", sa.String(255), nullable=False),
        sa.Column("room", sa.String(255), nullable=False, server_default="TBD"),
        sa.Column("faculty", sa.String(255), nullable=False, server_default="TBD"),
        sa.Column("status", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("approval_ref", sa.String(128), nullable=True),
        sa.Column("approved_by", sa.Integer(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "series_id"], ["calendar_event_series.institution_id", "calendar_event_series.id"], name="fk_calendar_mutation_series_tenant", ondelete="RESTRICT"),
        sa.UniqueConstraint("institution_id", "id", name="uq_calendar_mutation_inst_id"),
        sa.UniqueConstraint("institution_id", "idempotency_key", name="uq_calendar_mutation_idempotency"),
        sa.CheckConstraint("status IN ('PENDING','APPROVED','REJECTED','CANCELLED')", name="ck_calendar_mutation_status"),
        sa.CheckConstraint("replacement_end > replacement_start", name="ck_calendar_mutation_replacement_bounds"),
    )
    op.create_index("ix_calendar_occurrence_mutations_institution_id", "calendar_occurrence_mutations", ["institution_id"])

    op.create_table(
        "calendar_exception_outbox",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("mutation_id", sa.Integer(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("ical_payload", sa.Text(), nullable=False),
        sa.Column("payload_digest", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "mutation_id"], ["calendar_occurrence_mutations.institution_id", "calendar_occurrence_mutations.id"], name="fk_calendar_outbox_mutation_tenant", ondelete="RESTRICT"),
        sa.UniqueConstraint("institution_id", "id", name="uq_calendar_outbox_inst_id"),
        sa.UniqueConstraint("institution_id", "mutation_id", name="uq_calendar_outbox_mutation"),
        sa.UniqueConstraint("institution_id", "idempotency_key", name="uq_calendar_outbox_idempotency"),
        sa.CheckConstraint("sequence >= 1", name="ck_calendar_outbox_sequence"),
        sa.CheckConstraint("attempts >= 0", name="ck_calendar_outbox_attempts"),
        sa.CheckConstraint("status IN ('PENDING','RETRY','COMPLETED','DEAD')", name="ck_calendar_outbox_status"),
    )
    op.create_index("ix_calendar_exception_outbox_institution_id", "calendar_exception_outbox", ["institution_id"])
    op.create_index("ix_calendar_outbox_ready", "calendar_exception_outbox", ["status", "next_attempt_at"])


def downgrade():
    op.drop_index("ix_calendar_outbox_ready", table_name="calendar_exception_outbox")
    op.drop_index("ix_calendar_exception_outbox_institution_id", table_name="calendar_exception_outbox")
    op.drop_table("calendar_exception_outbox")
    op.drop_index("ix_calendar_occurrence_mutations_institution_id", table_name="calendar_occurrence_mutations")
    op.drop_table("calendar_occurrence_mutations")
    op.drop_index("ix_calendar_event_series_institution_id", table_name="calendar_event_series")
    op.drop_table("calendar_event_series")
    op.drop_index("ix_calendar_publication_approvals_institution_id", table_name="calendar_publication_approvals")
    op.drop_table("calendar_publication_approvals")
