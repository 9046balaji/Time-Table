"""Add tenant-scoped durable solve jobs and replayable event history.

Revision ID: 20261116_solve_jobs
Revises: 20261116_session_contract
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20261116_solve_jobs"
down_revision = "20261116_session_contract"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("solver_runs", sa.Column("solve_job_id", sa.String(length=36), nullable=True))

    op.create_table(
        "solve_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("request_kind", sa.String(length=24), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("request_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("input_sha256", sa.String(length=64), nullable=False),
        sa.Column("policy_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("policy_sha256", sa.String(length=64), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column("policy_snapshot_status", sa.String(length=30), nullable=False),
        sa.Column("event_sequence", sa.Integer(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("celery_task_id", sa.String(length=36), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("solver_run_id", sa.Integer(), nullable=True),
        sa.Column("committed_version_id", sa.Integer(), nullable=True),
        sa.Column("outcome_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["institution_id", "solver_run_id"],
            ["solver_runs.institution_id", "solver_runs.id"],
            name="fk_solve_jobs_solver_run_tenant", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "committed_version_id"],
            ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_solve_jobs_version_tenant", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("institution_id", "id", name="uq_solve_jobs_tenant_id"),
        sa.UniqueConstraint("institution_id", "idempotency_key", name="uq_solve_jobs_tenant_idempotency"),
        sa.CheckConstraint(
            "status IN ('queued','running','candidate','validating','draft','published','failed','cancelled')",
            name="ck_solve_jobs_status",
        ),
        sa.CheckConstraint("attempt_count >= 0 AND max_attempts BETWEEN 1 AND 5", name="ck_solve_jobs_attempts"),
    )
    op.create_index("ix_solve_jobs_tenant_status_created", "solve_jobs", ["institution_id", "status", "created_at"])

    op.create_table(
        "solve_job_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["institution_id", "job_id"], ["solve_jobs.institution_id", "solve_jobs.id"],
            name="fk_solve_job_events_job_tenant", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("institution_id", "job_id", "sequence", name="uq_solve_job_events_sequence"),
        sa.CheckConstraint("sequence > 0", name="ck_solve_job_event_sequence"),
    )
    op.create_index("ix_solve_job_events_cursor", "solve_job_events", ["institution_id", "job_id", "sequence"])

    for table in ("solve_jobs", "solve_job_events"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {table}_tenant ON public.{table}
            USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
            WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)""")

    op.execute("""CREATE FUNCTION public.reject_solve_job_event_mutation() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN RAISE EXCEPTION 'Solve job event history is append-only' USING ERRCODE = '55000'; END; $$""")
    op.execute("""CREATE TRIGGER solve_job_events_immutable BEFORE UPDATE OR DELETE ON public.solve_job_events
        FOR EACH ROW EXECUTE FUNCTION public.reject_solve_job_event_mutation()""")
    op.execute("""CREATE TRIGGER solve_job_events_no_truncate BEFORE TRUNCATE ON public.solve_job_events
        FOR EACH STATEMENT EXECUTE FUNCTION public.reject_solve_job_event_mutation()""")

    # The application may create/update job state and append/read event rows;
    # it cannot erase jobs or rewrite event history.
    op.execute("GRANT SELECT, INSERT, UPDATE ON public.solve_jobs TO timetable_app")
    op.execute("REVOKE DELETE, TRUNCATE ON public.solve_jobs FROM timetable_app")
    op.execute("GRANT SELECT, INSERT ON public.solve_job_events TO timetable_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON public.solve_job_events FROM timetable_app")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE public.solve_job_events_id_seq TO timetable_app")


def downgrade():
    op.drop_index("ix_solve_job_events_cursor", table_name="solve_job_events")
    op.execute("DROP TRIGGER IF EXISTS solve_job_events_no_truncate ON public.solve_job_events")
    op.execute("DROP TRIGGER IF EXISTS solve_job_events_immutable ON public.solve_job_events")
    op.drop_table("solve_job_events")
    op.drop_index("ix_solve_jobs_tenant_status_created", table_name="solve_jobs")
    op.drop_table("solve_jobs")
    op.execute("DROP FUNCTION IF EXISTS public.reject_solve_job_event_mutation()")
    op.drop_column("solver_runs", "solve_job_id")
