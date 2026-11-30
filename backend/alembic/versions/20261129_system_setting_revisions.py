"""Append-only tenant-scoped revisions for supported system settings."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20261129_settings_hist"
down_revision = "20261129_whatif_run"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "system_setting_revisions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "institution_id",
            sa.Integer(),
            sa.ForeignKey("institutions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("setting_key", sa.String(length=50), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("actor_id", sa.String(length=100), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("previous_hash", sa.String(length=64), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("source_revision", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "institution_id",
            "setting_key",
            "revision",
            name="uq_system_setting_revisions_tenant_key_revision",
        ),
        sa.CheckConstraint("revision >= 0", name="ck_system_setting_revisions_revision"),
        sa.CheckConstraint(
            "action IN ('BASELINE', 'UPDATE', 'ROLLBACK')",
            name="ck_system_setting_revisions_action",
        ),
        sa.CheckConstraint(
            "source_revision IS NULL OR source_revision >= 0",
            name="ck_system_setting_revisions_source_revision",
        ),
        sa.CheckConstraint("setting_key = 'profile'", name="ck_system_setting_revisions_supported_key"),
    )
    op.create_index(
        "ix_system_setting_revisions_institution_id",
        "system_setting_revisions",
        ["institution_id"],
    )
    op.create_index(
        "ix_system_setting_revisions_tenant_key_created",
        "system_setting_revisions",
        ["institution_id", "setting_key", "created_at"],
    )

    op.execute("ALTER TABLE public.system_setting_revisions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.system_setting_revisions FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY system_setting_revisions_tenant
        ON public.system_setting_revisions
        USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
        WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
    """)
    op.execute("""
        CREATE FUNCTION public.reject_system_setting_revision_mutation() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN
            RAISE EXCEPTION 'System-setting revision history is append-only'
                USING ERRCODE = '55000';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER system_setting_revisions_immutable
        BEFORE UPDATE OR DELETE ON public.system_setting_revisions
        FOR EACH ROW EXECUTE FUNCTION public.reject_system_setting_revision_mutation()
    """)
    op.execute("""
        CREATE TRIGGER system_setting_revisions_no_truncate
        BEFORE TRUNCATE ON public.system_setting_revisions
        FOR EACH STATEMENT EXECUTE FUNCTION public.reject_system_setting_revision_mutation()
    """)
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_app') THEN
                GRANT SELECT, INSERT ON public.system_setting_revisions TO timetable_app;
                GRANT USAGE, SELECT ON SEQUENCE public.system_setting_revisions_id_seq TO timetable_app;
                REVOKE UPDATE, DELETE, TRUNCATE ON public.system_setting_revisions FROM timetable_app;
            END IF;
        END $$
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM public.system_setting_revisions LIMIT 1) THEN
                RAISE EXCEPTION 'Refusing to drop retained system-setting revision history'
                    USING ERRCODE = '55000';
            END IF;
        END $$
    """)
    op.execute("DROP TRIGGER IF EXISTS system_setting_revisions_no_truncate ON public.system_setting_revisions")
    op.execute("DROP TRIGGER IF EXISTS system_setting_revisions_immutable ON public.system_setting_revisions")
    op.drop_index("ix_system_setting_revisions_tenant_key_created", table_name="system_setting_revisions")
    op.drop_index("ix_system_setting_revisions_institution_id", table_name="system_setting_revisions")
    op.drop_table("system_setting_revisions")
    op.execute("DROP FUNCTION IF EXISTS public.reject_system_setting_revision_mutation()")
