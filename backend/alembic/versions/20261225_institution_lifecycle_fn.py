"""Toggle institution active status through a narrow SECURITY DEFINER function.

Production PostgreSQL runs as least-privilege `timetable_app` with UPDATE revoked
on `public.institutions`. Previously, `suspend_institution` and
`reactivate_institution` crashed with SQLSTATE 42501 (permission denied for table
institutions). This migration mirrors `20261203_institution_provision_function`
by delegating ONLY `is_active` and `updated_at` changes to a dedicated NOLOGIN
role with column-scoped UPDATE privilege.

Revision ID: 20261225_inst_lifecycle_fn
Revises: 20261222_self_service_lifecycle
"""

from alembic import op


revision = "20261225_inst_lifecycle_fn"
down_revision = "20261222_self_service_lifecycle"
branch_labels = None
depends_on = None


_FUNCTION = """
CREATE OR REPLACE FUNCTION public.set_institution_active(
    p_institution_id integer,
    p_is_active boolean
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO pg_catalog
AS $$
DECLARE
    updated_active boolean;
BEGIN
    IF p_institution_id IS NULL OR p_institution_id <= 0 THEN
        RAISE EXCEPTION 'Invalid institution id' USING ERRCODE = '22023';
    END IF;
    IF p_is_active IS NULL THEN
        RAISE EXCEPTION 'is_active must not be null' USING ERRCODE = '22023';
    END IF;

    UPDATE public.institutions
       SET is_active = p_is_active,
           updated_at = pg_catalog.now()
     WHERE id = p_institution_id
    RETURNING is_active INTO updated_active;

    RETURN updated_active;
END;
$$
"""


def upgrade() -> None:
    op.execute(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_institution_lifecycle') THEN "
        "CREATE ROLE timetable_institution_lifecycle "
        "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT; "
        "END IF; "
        "END $$;"
    )
    op.execute("GRANT USAGE ON SCHEMA public TO timetable_institution_lifecycle")
    op.execute(
        "GRANT SELECT (id, is_active), UPDATE (is_active, updated_at) "
        "ON public.institutions TO timetable_institution_lifecycle"
    )
    op.execute(_FUNCTION)
    op.execute(
        "ALTER FUNCTION public.set_institution_active(integer, boolean) "
        "OWNER TO timetable_institution_lifecycle"
    )
    op.execute(
        "REVOKE ALL PRIVILEGES ON FUNCTION public.set_institution_active(integer, boolean) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.set_institution_active(integer, boolean) TO timetable_app"
    )
    # Keep direct table writes revoked from timetable_app.
    op.execute(
        "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.institutions FROM timetable_app"
    )


def downgrade() -> None:
    op.execute(
        "DROP FUNCTION IF EXISTS public.set_institution_active(integer, boolean)"
    )
    op.execute(
        "REVOKE SELECT (id, is_active), UPDATE (is_active, updated_at) "
        "ON public.institutions FROM timetable_institution_lifecycle"
    )
    op.execute("REVOKE USAGE ON SCHEMA public FROM timetable_institution_lifecycle")
    op.execute(
        "DO $$ BEGIN "
        "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_institution_lifecycle') "
        "AND NOT EXISTS ("
        "    SELECT 1 FROM pg_shdepend "
        "    WHERE refclassid = 'pg_authid'::regclass "
        "      AND refobjid = (SELECT oid FROM pg_roles WHERE rolname = 'timetable_institution_lifecycle')"
        ") THEN "
        "DROP ROLE timetable_institution_lifecycle; "
        "END IF; "
        "END $$;"
    )
