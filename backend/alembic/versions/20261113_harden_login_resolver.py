"""Harden resolve_login_user to check parent institution active status and restrict execution privileges.

Revision ID: 20261113_harden_login_resolver
Revises: 20261113_secure_grid_view
"""
from alembic import op

revision = "20261113_harden_login_resolver"
down_revision = "20261113_secure_grid_view"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Update resolve_login_user with exact schema fields and parent institution check
    op.execute("""
    CREATE OR REPLACE FUNCTION public.resolve_login_user(p_email text)
    RETURNS TABLE(
        id integer,
        institution_id integer,
        email character varying,
        password_hash character varying,
        role character varying,
        is_active boolean
    )
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    AS $$
        SELECT u.id, u.institution_id, u.email, u.password_hash, u.role, u.is_active
        FROM public.users AS u
        JOIN public.institutions AS i ON u.institution_id = i.id
        WHERE pg_catalog.lower(u.email) = pg_catalog.lower(p_email)
          AND u.is_active IS TRUE
          AND i.is_active IS TRUE
        ORDER BY u.institution_id, u.id
        LIMIT 2;
    $$;
    """)

    # 2. Enforce explicit security hardening on privileges
    op.execute("REVOKE ALL ON FUNCTION public.resolve_login_user(text) FROM PUBLIC;")
    op.execute("""
    DO $$
    BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'timetable_app') THEN
            GRANT EXECUTE ON FUNCTION public.resolve_login_user(text) TO timetable_app;
        END IF;
    END $$;
    """)


def downgrade() -> None:
    # Revert to previous body (without institution check)
    op.execute("""
    CREATE OR REPLACE FUNCTION public.resolve_login_user(p_email text)
    RETURNS TABLE(
        id integer,
        institution_id integer,
        email character varying,
        password_hash character varying,
        role character varying,
        is_active boolean
    )
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    AS $$
        SELECT u.id, u.institution_id, u.email, u.password_hash, u.role, u.is_active
        FROM public.users AS u
        WHERE pg_catalog.lower(u.email) = pg_catalog.lower(p_email)
          AND u.is_active IS TRUE
        ORDER BY u.institution_id, u.id
        LIMIT 2;
    $$;
    """)
