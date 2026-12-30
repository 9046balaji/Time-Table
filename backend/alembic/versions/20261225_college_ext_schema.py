"""Add faculty.is_lab_only, institutions.logo_url, and export_profiles table.

- `faculty.is_lab_only` (Boolean, server_default false): replaces legacy
  `lab_only_faculty.json` name lists with an explicit per-faculty DB flag.
- `institutions.logo_url` (String(500), nullable): tenant branding image URL,
  mutable under least-privilege `timetable_app` via narrow SECURITY DEFINER
  routine `public.set_institution_logo_url(integer, text)`.
- `export_profiles` table: tenant-scoped saved multi-section export bundles
  (replaces legacy `COHORT_GROUPS`), protected by FORCE ROW LEVEL SECURITY.

Revision ID: 20261225_college_ext_schema
Revises: 20261225_max_lab_block_size
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "20261225_college_ext_schema"
down_revision = "20261225_max_lab_block_size"
branch_labels = None
depends_on = None


_LOGO_FN = """
CREATE OR REPLACE FUNCTION public.set_institution_logo_url(
    p_institution_id integer,
    p_logo_url text
)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO pg_catalog
AS $$
DECLARE
    v_current_tenant integer;
    updated_url text;
BEGIN
    IF p_institution_id IS NULL OR p_institution_id <= 0 THEN
        RAISE EXCEPTION 'Invalid institution id' USING ERRCODE = '22023';
    END IF;
    v_current_tenant := NULLIF(
        pg_catalog.current_setting('app.current_institution_id', true),
        ''
    )::integer;
    IF v_current_tenant IS NULL OR v_current_tenant <> p_institution_id THEN
        RAISE EXCEPTION 'Tenant context mismatch for set_institution_logo_url'
            USING ERRCODE = '42501';
    END IF;
    IF p_logo_url IS NOT NULL AND char_length(p_logo_url) > 500 THEN
        RAISE EXCEPTION 'logo_url exceeds 500 characters' USING ERRCODE = '22023';
    END IF;
    IF p_logo_url IS NOT NULL AND p_logo_url ~ '[[:cntrl:]]' THEN
        RAISE EXCEPTION 'logo_url must not contain control characters' USING ERRCODE = '22023';
    END IF;
    IF p_logo_url IS NOT NULL AND p_logo_url ~ '^//' THEN
        RAISE EXCEPTION 'logo_url must not be protocol-relative' USING ERRCODE = '22023';
    END IF;
    IF p_logo_url IS NOT NULL AND p_logo_url !~ '^(https?://[^/[:space:]]+|/)' THEN
        RAISE EXCEPTION 'logo_url must start with http://, https://, or a single /' USING ERRCODE = '22023';
    END IF;

    UPDATE public.institutions
       SET logo_url = p_logo_url,
           updated_at = pg_catalog.now()
     WHERE id = p_institution_id
    RETURNING logo_url INTO updated_url;

    RETURN updated_url;
END;
$$
"""


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

    op.add_column(
        "faculty",
        sa.Column("is_lab_only", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "institutions",
        sa.Column("logo_url", sa.String(length=500), nullable=True),
    )

    op.create_table(
        "export_profiles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("section_ids", json_type, nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("institution_id", "code", name="uq_export_profiles_tenant_code"),
    )
    op.create_index("ix_export_profiles_id", "export_profiles", ["id"])
    op.create_index("ix_export_profiles_institution_id", "export_profiles", ["institution_id"])

    if is_pg:
        op.execute("ALTER TABLE public.export_profiles ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE public.export_profiles FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY tenant_isolation_policy ON public.export_profiles "
            "USING (institution_id = NULLIF("
            "current_setting('app.current_institution_id', true), '')::integer) "
            "WITH CHECK (institution_id = NULLIF("
            "current_setting('app.current_institution_id', true), '')::integer)"
        )
        op.execute(
            "GRANT SELECT, INSERT, UPDATE, DELETE "
            "ON public.export_profiles TO timetable_app"
        )
        op.execute(
            "GRANT USAGE, SELECT ON SEQUENCE public.export_profiles_id_seq TO timetable_app"
        )
        op.execute(
            "GRANT SELECT (logo_url), UPDATE (logo_url) ON public.institutions TO timetable_institution_lifecycle"
        )
        op.execute(_LOGO_FN)
        op.execute(
            "ALTER FUNCTION public.set_institution_logo_url(integer, text) "
            "OWNER TO timetable_institution_lifecycle"
        )
        op.execute(
            "REVOKE ALL PRIVILEGES ON FUNCTION "
            "public.set_institution_logo_url(integer, text) FROM PUBLIC"
        )
        op.execute(
            "GRANT EXECUTE ON FUNCTION "
            "public.set_institution_logo_url(integer, text) TO timetable_app"
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        op.execute("DROP FUNCTION IF EXISTS public.set_institution_logo_url(integer, text)")
        op.execute(
            "REVOKE SELECT (logo_url), UPDATE (logo_url) ON public.institutions FROM timetable_institution_lifecycle"
        )
        op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON public.export_profiles")

    op.drop_index("ix_export_profiles_institution_id", table_name="export_profiles")
    op.drop_index("ix_export_profiles_id", table_name="export_profiles")
    op.drop_table("export_profiles")
    op.drop_column("institutions", "logo_url")
    op.drop_column("faculty", "is_lab_only")
