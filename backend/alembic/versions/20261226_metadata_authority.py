"""Restrict institution writes to the authenticated API's dedicated writer."""

from alembic import op

revision = "20261226_metadata_authority"
down_revision = "20261226_inst_metadata_fn"
branch_labels = None
depends_on = None

_FUNCTIONS = (
    "public.update_institution_metadata(integer, boolean, text, boolean, text, "
    "boolean, text, boolean, text, boolean, integer, text)",
    "public.set_institution_logo_url(integer, text)",
)


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='timetable_metadata_writer') THEN
                CREATE ROLE timetable_metadata_writer NOLOGIN NOINHERIT;
            END IF;
            IF EXISTS (SELECT FROM pg_roles WHERE rolname='timetable_metadata_writer'
                       AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication))
               OR pg_has_role('timetable_app','timetable_metadata_writer','MEMBER') THEN
                RAISE EXCEPTION 'Unsafe metadata writer role configuration';
            END IF;
        END $$
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO timetable_metadata_writer")
    op.execute("GRANT SELECT ON public.institutions TO timetable_metadata_writer")
    for fn in _FUNCTIONS:
        op.execute(f"REVOKE EXECUTE ON FUNCTION {fn} FROM PUBLIC, timetable_app")
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO timetable_metadata_writer")
    # Also covers concurrent mixed-case provisioning and metadata changes.
    op.execute("CREATE UNIQUE INDEX uq_institutions_normalized_domain "
               "ON public.institutions (lower(btrim(domain))) WHERE domain IS NOT NULL")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP INDEX public.uq_institutions_normalized_domain")
    for fn in _FUNCTIONS:
        op.execute(f"REVOKE EXECUTE ON FUNCTION {fn} FROM timetable_metadata_writer")
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO timetable_app")
    op.execute("REVOKE SELECT ON public.institutions FROM timetable_metadata_writer")
    op.execute("REVOKE USAGE ON SCHEMA public FROM timetable_metadata_writer")
    # Roles are cluster-wide and may be used by other databases.
