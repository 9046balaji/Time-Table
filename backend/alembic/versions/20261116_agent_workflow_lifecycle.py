"""Persist tenant-scoped agent workflow checkpoints and immutable approval history.

Revision ID: 20261116_agent_workflow
Revises: 20261116_solve_jobs
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20261116_agent_workflow"
down_revision = "20261116_solve_jobs"
branch_labels = None
depends_on = None


def _common():
    return [
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False),
    ]


def upgrade():
    op.create_table(
        "agent_workflow_candidate_snapshots",
        *_common(),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("workflow_id", sa.String(36), nullable=False),
        sa.Column("base_timetable_version_id", sa.Integer(), nullable=False),
        sa.Column("base_version_sha256", sa.String(64), nullable=False),
        sa.Column("candidate_entries", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("candidate_sha256", sa.String(64), nullable=False),
        sa.Column("proposer_user_id", sa.Integer(), nullable=False),
        sa.Column("proposer_email", sa.String(150), nullable=False),
        sa.Column("proposer_role", sa.String(30), nullable=False),
        sa.UniqueConstraint("institution_id", "id", name="uq_agent_workflow_candidate_tenant_id"),
        sa.UniqueConstraint("institution_id", "workflow_id", "candidate_sha256", name="uq_agent_workflow_candidate_digest"),
        sa.ForeignKeyConstraint(["institution_id", "session_id"], ["agent_sessions.institution_id", "agent_sessions.id"], name="fk_agent_workflow_candidate_session_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "base_timetable_version_id"], ["timetable_versions.institution_id", "timetable_versions.id"], name="fk_agent_workflow_candidate_version_tenant", ondelete="RESTRICT"),
        sa.CheckConstraint("length(candidate_sha256) = 64 AND length(base_version_sha256) = 64", name="ck_agent_workflow_candidate_hash"),
    )
    op.create_index("ix_agent_workflow_candidate_snapshots_id", "agent_workflow_candidate_snapshots", ["id"])
    op.create_index("ix_agent_workflow_candidate_snapshots_institution_id", "agent_workflow_candidate_snapshots", ["institution_id"])

    op.create_table(
        "agent_workflow_checkpoints",
        *_common(),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("workflow_id", sa.String(36), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("approval_status", sa.String(24), nullable=False),
        sa.Column("state_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("candidate_snapshot_id", sa.Integer(), nullable=False),
        sa.Column("candidate_sha256", sa.String(64), nullable=False),
        sa.Column("base_timetable_version_id", sa.Integer(), nullable=False),
        sa.Column("base_version_sha256", sa.String(64), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=False),
        sa.Column("created_by_email", sa.String(150), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.UniqueConstraint("institution_id", "id", name="uq_agent_workflow_checkpoint_tenant_id"),
        sa.UniqueConstraint("institution_id", "workflow_id", name="uq_agent_workflow_checkpoint_workflow"),
        sa.UniqueConstraint("institution_id", "idempotency_key", name="uq_agent_workflow_checkpoint_idempotency"),
        sa.ForeignKeyConstraint(["institution_id", "session_id"], ["agent_sessions.institution_id", "agent_sessions.id"], name="fk_agent_workflow_checkpoint_session_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "candidate_snapshot_id"], ["agent_workflow_candidate_snapshots.institution_id", "agent_workflow_candidate_snapshots.id"], name="fk_agent_workflow_checkpoint_candidate_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "base_timetable_version_id"], ["timetable_versions.institution_id", "timetable_versions.id"], name="fk_agent_workflow_checkpoint_version_tenant", ondelete="RESTRICT"),
        sa.CheckConstraint("revision > 0", name="ck_agent_workflow_checkpoint_revision"),
        sa.CheckConstraint("status IN ('pending_approval','approved','rejected','validated_not_persisted','validation_failed')", name="ck_agent_workflow_checkpoint_status"),
        sa.CheckConstraint("approval_status IN ('pending_approval','approved','rejected')", name="ck_agent_workflow_checkpoint_approval"),
    )
    op.create_index("ix_agent_workflow_checkpoints_id", "agent_workflow_checkpoints", ["id"])
    op.create_index("ix_agent_workflow_checkpoints_institution_id", "agent_workflow_checkpoints", ["institution_id"])
    op.create_index("ix_agent_workflow_checkpoint_session_status", "agent_workflow_checkpoints", ["institution_id", "session_id", "status"])

    op.create_table(
        "agent_workflow_events",
        *_common(),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("workflow_id", sa.String(36), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=False),
        sa.Column("actor_email", sa.String(150), nullable=False),
        sa.Column("actor_role", sa.String(30), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("candidate_snapshot_id", sa.Integer(), nullable=False),
        sa.Column("candidate_sha256", sa.String(64), nullable=False),
        sa.Column("base_timetable_version_id", sa.Integer(), nullable=False),
        sa.Column("base_version_sha256", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("previous_hash", sa.String(64), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.UniqueConstraint("institution_id", "workflow_id", "sequence", name="uq_agent_workflow_event_sequence"),
        sa.UniqueConstraint("institution_id", "idempotency_key", name="uq_agent_workflow_event_idempotency"),
        sa.ForeignKeyConstraint(["institution_id", "session_id"], ["agent_sessions.institution_id", "agent_sessions.id"], name="fk_agent_workflow_event_session_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "workflow_id"], ["agent_workflow_checkpoints.institution_id", "agent_workflow_checkpoints.workflow_id"], name="fk_agent_workflow_event_checkpoint_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "candidate_snapshot_id"], ["agent_workflow_candidate_snapshots.institution_id", "agent_workflow_candidate_snapshots.id"], name="fk_agent_workflow_event_candidate_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "base_timetable_version_id"], ["timetable_versions.institution_id", "timetable_versions.id"], name="fk_agent_workflow_event_version_tenant", ondelete="RESTRICT"),
        sa.CheckConstraint("sequence > 0", name="ck_agent_workflow_event_sequence"),
        sa.CheckConstraint("event_type IN ('CHECKPOINT_CREATED','APPROVED','REJECTED','RESUMED','VALIDATED_NOT_PERSISTED','VALIDATION_FAILED')", name="ck_agent_workflow_event_type"),
        sa.CheckConstraint("length(candidate_sha256) = 64 AND length(base_version_sha256) = 64 AND length(previous_hash) = 64 AND length(event_hash) = 64", name="ck_agent_workflow_event_hashes"),
    )
    op.create_index("ix_agent_workflow_events_id", "agent_workflow_events", ["id"])
    op.create_index("ix_agent_workflow_events_institution_id", "agent_workflow_events", ["institution_id"])
    op.create_index("ix_agent_workflow_events_cursor", "agent_workflow_events", ["institution_id", "workflow_id", "sequence"])

    for table in ("agent_workflow_candidate_snapshots", "agent_workflow_checkpoints", "agent_workflow_events"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {table}_tenant ON public.{table}
            USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
            WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)""")

    op.execute("""CREATE FUNCTION public.reject_agent_workflow_immutable_mutation() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN RAISE EXCEPTION 'Agent workflow candidates and events are append-only' USING ERRCODE = '55000'; END; $$""")
    for table in ("agent_workflow_candidate_snapshots", "agent_workflow_events"):
        op.execute(f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON public.{table} FOR EACH ROW EXECUTE FUNCTION public.reject_agent_workflow_immutable_mutation()")
        op.execute(f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON public.{table} FOR EACH STATEMENT EXECUTE FUNCTION public.reject_agent_workflow_immutable_mutation()")

    op.execute("GRANT SELECT, INSERT, UPDATE ON public.agent_workflow_checkpoints TO timetable_app")
    op.execute("REVOKE DELETE, TRUNCATE ON public.agent_workflow_checkpoints FROM timetable_app")
    op.execute("GRANT SELECT, INSERT ON public.agent_workflow_candidate_snapshots TO timetable_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON public.agent_workflow_candidate_snapshots FROM timetable_app")
    op.execute("GRANT SELECT, INSERT ON public.agent_workflow_events TO timetable_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON public.agent_workflow_events FROM timetable_app")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE public.agent_workflow_candidate_snapshots_id_seq TO timetable_app")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE public.agent_workflow_checkpoints_id_seq TO timetable_app")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE public.agent_workflow_events_id_seq TO timetable_app")


def downgrade():
    for table in ("agent_workflow_events", "agent_workflow_candidate_snapshots"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_truncate ON public.{table}")
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON public.{table}")
    for table in ("agent_workflow_events", "agent_workflow_checkpoints", "agent_workflow_candidate_snapshots"):
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant ON public.{table}")
        op.drop_table(table)
    op.execute("DROP FUNCTION IF EXISTS public.reject_agent_workflow_immutable_mutation()")
