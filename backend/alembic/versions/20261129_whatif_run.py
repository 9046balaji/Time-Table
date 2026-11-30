"""Add immutable, tenant/version-linked what-if scenario evidence."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261129_whatif_run"
down_revision = "20261129_report_sched"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_solve_jobs_status", "solve_jobs", type_="check")
    op.create_check_constraint(
        "ck_solve_jobs_status", "solve_jobs",
        "status IN ('queued','running','candidate','validating','draft','published','what_if_complete','failed','cancelled')",
    )
    op.create_table(
        "what_if_scenario_evidence",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("baseline_version_id", sa.Integer(), nullable=False),
        sa.Column("scenario_name", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("baseline_sha256", sa.String(length=64), nullable=False),
        sa.Column("result_sha256", sa.String(length=64), nullable=False),
        sa.Column("result_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["institution_id", "job_id"], ["solve_jobs.institution_id", "solve_jobs.id"],
            name="fk_what_if_evidence_job_tenant", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "baseline_version_id"],
            ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_what_if_evidence_version_tenant", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("institution_id", "id", name="uq_what_if_evidence_inst_id"),
        sa.UniqueConstraint("institution_id", "job_id", name="uq_what_if_evidence_job"),
        sa.CheckConstraint("status IN ('validated', 'rejected')", name="ck_what_if_evidence_status"),
    )
    op.create_index(
        "ix_what_if_evidence_version_created", "what_if_scenario_evidence",
        ["institution_id", "baseline_version_id", "completed_at"],
    )
    op.execute("ALTER TABLE public.what_if_scenario_evidence ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.what_if_scenario_evidence FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY what_if_evidence_tenant ON public.what_if_scenario_evidence
        USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
        WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
    """)
    op.execute("""
        CREATE FUNCTION public.reject_what_if_evidence_mutation() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN RAISE EXCEPTION 'What-if scenario evidence is immutable' USING ERRCODE = '55000'; END; $$
    """)
    op.execute("""
        CREATE TRIGGER what_if_evidence_immutable BEFORE UPDATE OR DELETE ON public.what_if_scenario_evidence
        FOR EACH ROW EXECUTE FUNCTION public.reject_what_if_evidence_mutation()
    """)
    op.execute("""
        CREATE TRIGGER what_if_evidence_no_truncate BEFORE TRUNCATE ON public.what_if_scenario_evidence
        FOR EACH STATEMENT EXECUTE FUNCTION public.reject_what_if_evidence_mutation()
    """)
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_app') THEN
                GRANT SELECT, INSERT ON public.what_if_scenario_evidence TO timetable_app;
                GRANT USAGE, SELECT ON SEQUENCE public.what_if_scenario_evidence_id_seq TO timetable_app;
                REVOKE UPDATE, DELETE, TRUNCATE ON public.what_if_scenario_evidence FROM timetable_app;
            END IF;
        END $$
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM public.solve_jobs WHERE status = 'what_if_complete') THEN
                RAISE EXCEPTION 'Export and explicitly retire completed what-if jobs before downgrade';
            END IF;
        END $$
    """)
    op.execute("DROP TRIGGER IF EXISTS what_if_evidence_no_truncate ON public.what_if_scenario_evidence")
    op.execute("DROP TRIGGER IF EXISTS what_if_evidence_immutable ON public.what_if_scenario_evidence")
    op.execute("DROP FUNCTION IF EXISTS public.reject_what_if_evidence_mutation()")
    op.drop_index("ix_what_if_evidence_version_created", table_name="what_if_scenario_evidence")
    op.drop_table("what_if_scenario_evidence")
    op.drop_constraint("ck_solve_jobs_status", "solve_jobs", type_="check")
    op.create_check_constraint(
        "ck_solve_jobs_status", "solve_jobs",
        "status IN ('queued','running','candidate','validating','draft','published','failed','cancelled')",
    )
