"""Immutable tenant-scoped academic policy approval ledger.

Revision ID: 20261116_academic_policy
Revises: 20261113_harden_login_resolver
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261116_academic_policy"
down_revision = "20261113_harden_login_resolver"
branch_labels = None
depends_on = None


def upgrade():
    op.create_unique_constraint("uq_academic_years_policy_tenant_id", "academic_years", ["institution_id", "id"])
    def common():
        return [sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False)]
    op.create_table("academic_policy_versions", *common(),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("topic", sa.String(30), nullable=False),
        sa.Column("scope", postgresql.JSONB(), nullable=False),
        sa.Column("scope_key", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("rule_version", sa.String(60), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=False),
        sa.Column("parameters", postgresql.JSONB(), nullable=False),
        sa.Column("exceptions", postgresql.JSONB(), nullable=False),
        sa.Column("source_authority", sa.String(2000), nullable=False),
        sa.Column("proposal_reason", sa.String(2000), nullable=False),
        sa.Column("proposer_user_id", sa.Integer(), nullable=False),
        sa.Column("proposer_email", sa.String(150), nullable=False),
        sa.Column("supersedes_id", sa.Integer()),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.UniqueConstraint("institution_id", "id", name="uq_academic_policy_tenant_id"),
        sa.UniqueConstraint("institution_id", "academic_year_id", "topic", "scope_key", "revision", name="uq_academic_policy_revision"),
        sa.ForeignKeyConstraint(["institution_id", "academic_year_id"], ["academic_years.institution_id", "academic_years.id"], name="fk_academic_policy_year_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "supersedes_id"], ["academic_policy_versions.institution_id", "academic_policy_versions.id"], name="fk_academic_policy_predecessor_tenant", ondelete="RESTRICT"),
        sa.CheckConstraint("effective_from <= effective_to", name="ck_academic_policy_dates"),
        sa.CheckConstraint("revision > 0", name="ck_academic_policy_revision"))
    op.create_table("academic_policy_events", *common(),
        sa.Column("policy_version_id", sa.Integer(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=False),
        sa.Column("actor_email", sa.String(150), nullable=False),
        sa.Column("actor_role", sa.String(30), nullable=False),
        sa.Column("reason", sa.String(2000), nullable=False),
        sa.Column("source_evidence", sa.String(2000), nullable=False),
        sa.Column("previous_hash", sa.String(64), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(["institution_id", "policy_version_id"], ["academic_policy_versions.institution_id", "academic_policy_versions.id"], name="fk_academic_policy_event_tenant", ondelete="RESTRICT"),
        sa.UniqueConstraint("institution_id", "policy_version_id", "sequence", name="uq_academic_policy_event_sequence"),
        sa.CheckConstraint("sequence > 0", name="ck_academic_policy_event_sequence"),
        sa.CheckConstraint("action IN ('PROPOSED','REVIEWED','APPROVED','REJECTED','REVOKED','SUPERSEDED')", name="ck_academic_policy_event_action"))
    op.execute("""CREATE FUNCTION public.reject_academic_policy_mutation() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN RAISE EXCEPTION 'Academic policy history is append-only' USING ERRCODE = '55000'; END; $$""")
    for table in ("academic_policy_versions", "academic_policy_events"):
        op.create_index(f"ix_{table}_id", table, ["id"])
        op.create_index(f"ix_{table}_institution_id", table, ["institution_id"])
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {table}_tenant ON public.{table}
            USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
            WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)""")
        op.execute(f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON public.{table} FOR EACH ROW EXECUTE FUNCTION public.reject_academic_policy_mutation()")
        op.execute(f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON public.{table} FOR EACH STATEMENT EXECUTE FUNCTION public.reject_academic_policy_mutation()")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON public.{table} TO timetable_app")
        op.execute(f"REVOKE DELETE, TRUNCATE ON public.{table} FROM timetable_app")
        op.execute(f"GRANT USAGE, SELECT ON SEQUENCE public.{table}_id_seq TO timetable_app")


def downgrade():
    # Policy rows are an append-only approval/audit history. Dropping these
    # tables would silently erase authoritative decisions, so refuse the
    # downgrade before any DDL when either table contains retained history.
    op.execute("""DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM public.academic_policy_versions LIMIT 1)
               OR EXISTS (SELECT 1 FROM public.academic_policy_events LIMIT 1) THEN
                RAISE EXCEPTION 'Refusing to drop academic policy tables with retained history'
                    USING ERRCODE = '55000';
            END IF;
        END;
        $$""")
    op.drop_table("academic_policy_events")
    op.drop_table("academic_policy_versions")
    op.execute("DROP FUNCTION public.reject_academic_policy_mutation()")
    op.drop_constraint("uq_academic_years_policy_tenant_id", "academic_years", type_="unique")
