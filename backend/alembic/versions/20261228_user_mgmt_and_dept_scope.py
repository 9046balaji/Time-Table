"""Add user department scoping, account lifecycle metadata, and normalized email uniqueness.

Revision ID: 20261228_user_mgmt_dept
Revises: 20261226_force_rls_college
"""
from alembic import op
import sqlalchemy as sa


revision = "20261228_user_mgmt_dept"
down_revision = "20261226_force_rls_college"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    op.add_column("users", sa.Column("dept_id", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("full_name", sa.String(length=150), nullable=True))
    op.add_column(
        "users",
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "users",
        sa.Column("password_updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_users_dept_id", "users", ["dept_id"], unique=False)

    if dialect == "postgresql":
        # Fail closed if pre-existing case-insensitive duplicates exist inside an institution.
        op.execute("""
            DO $$
            DECLARE
                dup_count integer;
            BEGIN
                SELECT count(*) INTO dup_count FROM (
                    SELECT institution_id, pg_catalog.lower(pg_catalog.btrim(email))
                    FROM public.users
                    GROUP BY institution_id, pg_catalog.lower(pg_catalog.btrim(email))
                    HAVING count(*) > 1
                ) dups;
                IF dup_count > 0 THEN
                    RAISE EXCEPTION 'Found % case-insensitive duplicate user emails within an institution; reconcile before migrating', dup_count;
                END IF;
            END $$;
        """)
        op.execute(
            "CREATE UNIQUE INDEX uq_users_institution_email_lower "
            "ON public.users (institution_id, lower(btrim(email)))"
        )
        # Column-level SET NULL preserves NOT NULL institution_id on department removal.
        op.execute(
            "ALTER TABLE public.users "
            "ADD CONSTRAINT fk_users_dept_composite "
            "FOREIGN KEY (institution_id, dept_id) "
            "REFERENCES public.departments (institution_id, id) "
            "ON DELETE SET NULL (dept_id)"
        )
        # Preserve FORCE RLS and existing policies; verify users table stays protected.
        op.execute("ALTER TABLE public.users ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE public.users FORCE ROW LEVEL SECURITY")
        # Ensure timetable_app has least-privilege grants on the new columns if it exists.
        op.execute("""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_app') THEN
                    GRANT SELECT, INSERT, UPDATE, DELETE ON public.users TO timetable_app;
                END IF;
            END $$;
        """)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE public.users DROP CONSTRAINT IF EXISTS fk_users_dept_composite")
        op.execute("DROP INDEX IF EXISTS public.uq_users_institution_email_lower")

    op.drop_index("ix_users_dept_id", table_name="users")
    op.drop_column("users", "last_login_at")
    op.drop_column("users", "password_updated_at")
    op.drop_column("users", "must_change_password")
    op.drop_column("users", "full_name")
    op.drop_column("users", "dept_id")
