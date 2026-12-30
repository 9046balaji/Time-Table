"""Enforce DB-level platform-admin role, atomic lifecycle audit, and authoritative export_profile_sections.

Addresses:
- NEW-46 / UE-04: Replaces caller-controlled ``app.is_platform_admin`` GUC check
  with non-spoofable PostgreSQL role membership check on ``session_user`` against
  dedicated ``NOLOGIN NOINHERIT`` capability role ``timetable_platform_admin``
  (plus PostgreSQL superuser), revoking ``EXECUTE`` from ``PUBLIC`` and
  ``timetable_app``.
- NEW-47: Applies the identical ``timetable_platform_admin`` authorization guard
  to ``public.provision_institution(...)``.
- NEW-63: Performs atomic ``audit_logs`` insertion inside
  ``public.set_institution_active`` in the same DB transaction as the status flip.
- NEW-54 / UE-09: Creates tenant-isolated ``export_profile_sections`` join table
  (authoritative storage) with composite tenant-aware FKs and FORCE RLS, plus
  ``export_profile_sections_unmigrated`` quarantine table so stale, duplicate,
  malformed, or cross-tenant legacy JSON references are preserved for audit
  rather than silently dropped.

Revision ID: 20261226_inst_auth_export_fk
Revises: 20261225_college_ext_schema
"""

from alembic import op
import sqlalchemy as sa


revision = "20261226_inst_auth_export_fk"
down_revision = "20261225_college_ext_schema"
branch_labels = None
depends_on = None


_SET_INSTITUTION_ACTIVE_SQL = """
CREATE OR REPLACE FUNCTION public.set_institution_active(
    p_institution_id integer,
    p_is_active boolean,
    p_actor_user_id text DEFAULT 'unknown'
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO pg_catalog
AS $$
DECLARE
    previous_active boolean;
    updated_active boolean;
    is_authorized boolean;
    prior_inst_ctx text;
BEGIN
    SELECT (
        pg_catalog.pg_has_role(session_user, 'timetable_platform_admin', 'MEMBER')
        OR COALESCE((SELECT r.rolsuper FROM pg_catalog.pg_roles r WHERE r.rolname = session_user), false)
    ) INTO is_authorized;

    IF NOT COALESCE(is_authorized, false) THEN
        RAISE EXCEPTION 'Database role % is not authorized for institution lifecycle operations', session_user
            USING ERRCODE = '42501';
    END IF;
    IF p_institution_id IS NULL OR p_institution_id <= 0 THEN
        RAISE EXCEPTION 'Invalid institution id' USING ERRCODE = '22023';
    END IF;
    IF p_is_active IS NULL THEN
        RAISE EXCEPTION 'is_active must not be null' USING ERRCODE = '22023';
    END IF;

    SELECT is_active INTO previous_active
      FROM public.institutions
     WHERE id = p_institution_id
       FOR UPDATE;

    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    UPDATE public.institutions
       SET is_active = p_is_active,
           updated_at = pg_catalog.now()
     WHERE id = p_institution_id
    RETURNING is_active INTO updated_active;

    -- Atomic audit record in the exact same transaction as the lifecycle flip (NEW-63).
    -- Temporarily scope transaction-local tenant GUC so FORCE RLS on audit_logs allows
    -- inserting the target institution's audit row without granting BYPASSRLS.
    prior_inst_ctx := pg_catalog.current_setting('app.current_institution_id', true);
    PERFORM pg_catalog.set_config('app.current_institution_id', p_institution_id::text, true);
    INSERT INTO public.audit_logs (
        institution_id,
        user_id,
        action,
        entity_type,
        entity_id,
        old_values,
        new_values,
        timestamp,
        created_at,
        updated_at
    ) VALUES (
        p_institution_id,
        pg_catalog.left(COALESCE(NULLIF(pg_catalog.btrim(p_actor_user_id), ''), 'unknown'), 50),
        CASE WHEN p_is_active THEN 'INSTITUTION_REACTIVATED' ELSE 'INSTITUTION_SUSPENDED' END,
        'INSTITUTION',
        p_institution_id::text,
        pg_catalog.json_build_object('is_active', previous_active),
        pg_catalog.json_build_object('is_active', updated_active),
        pg_catalog.now(),
        pg_catalog.now(),
        pg_catalog.now()
    );
    PERFORM pg_catalog.set_config('app.current_institution_id', COALESCE(prior_inst_ctx, ''), true);

    RETURN updated_active;
END;
$$
"""


_HARDENED_PROVISION_INSTITUTION_SQL = """
CREATE OR REPLACE FUNCTION public.provision_institution(
    p_name text,
    p_short_name text,
    p_domain text,
    p_country text,
    p_timezone text,
    p_academic_year_start_month integer,
    p_working_days jsonb,
    p_daily_periods integer,
    p_period_duration_minutes integer,
    p_morning_start time without time zone
)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO pg_catalog
AS $$
DECLARE
    created_id integer;
    normalized_days jsonb;
    is_authorized boolean;
BEGIN
    SELECT (
        pg_catalog.pg_has_role(session_user, 'timetable_platform_admin', 'MEMBER')
        OR COALESCE((SELECT r.rolsuper FROM pg_catalog.pg_roles r WHERE r.rolname = session_user), false)
    ) INTO is_authorized;

    IF NOT COALESCE(is_authorized, false) THEN
        RAISE EXCEPTION 'Database role % is not authorized to provision institutions', session_user
            USING ERRCODE = '42501';
    END IF;
    IF p_name IS NULL OR pg_catalog.btrim(p_name) = '' OR pg_catalog.length(pg_catalog.btrim(p_name)) > 200 THEN
        RAISE EXCEPTION 'Invalid institution name' USING ERRCODE = '22023';
    END IF;
    IF p_short_name IS NULL OR pg_catalog.btrim(p_short_name) = '' OR pg_catalog.length(pg_catalog.btrim(p_short_name)) > 50 THEN
        RAISE EXCEPTION 'Invalid institution short name' USING ERRCODE = '22023';
    END IF;
    IF p_domain IS NOT NULL AND pg_catalog.length(pg_catalog.btrim(p_domain)) > 100 THEN
        RAISE EXCEPTION 'Invalid institution domain' USING ERRCODE = '22023';
    END IF;
    IF p_country IS NOT NULL AND pg_catalog.length(p_country) > 60 THEN
        RAISE EXCEPTION 'Invalid institution country' USING ERRCODE = '22023';
    END IF;
    IF p_timezone IS NOT NULL AND pg_catalog.length(p_timezone) > 50 THEN
        RAISE EXCEPTION 'Invalid institution timezone' USING ERRCODE = '22023';
    END IF;
    IF p_academic_year_start_month IS NULL OR p_academic_year_start_month NOT BETWEEN 1 AND 12 THEN
        RAISE EXCEPTION 'Invalid academic year start month' USING ERRCODE = '22023';
    END IF;
    IF p_daily_periods IS NULL OR p_daily_periods NOT BETWEEN 1 AND 32 THEN
        RAISE EXCEPTION 'Invalid daily period count' USING ERRCODE = '22023';
    END IF;
    IF p_period_duration_minutes IS NULL OR p_period_duration_minutes NOT BETWEEN 1 AND 1440 THEN
        RAISE EXCEPTION 'Invalid period duration' USING ERRCODE = '22023';
    END IF;
    IF p_morning_start IS NULL THEN
        RAISE EXCEPTION 'Institution start time is required' USING ERRCODE = '22023';
    END IF;
    IF p_working_days IS NULL OR pg_catalog.jsonb_typeof(p_working_days) <> 'array'
       OR pg_catalog.jsonb_array_length(p_working_days) NOT BETWEEN 1 AND 7 THEN
        RAISE EXCEPTION 'Working days must be an array with one to seven entries' USING ERRCODE = '22023';
    END IF;
    IF EXISTS (
        SELECT 1
          FROM pg_catalog.jsonb_array_elements(p_working_days) AS item(value)
         WHERE pg_catalog.jsonb_typeof(item.value) <> 'string'
    ) THEN
        RAISE EXCEPTION 'Working days must contain string values' USING ERRCODE = '22023';
    END IF;

    SELECT pg_catalog.jsonb_agg(pg_catalog.to_jsonb(day_name) ORDER BY day_ord)
      INTO normalized_days
      FROM (
          SELECT DISTINCT pg_catalog.upper(pg_catalog.left(pg_catalog.btrim(value), 3)) AS day_name,
                 min(ordinality) AS day_ord
            FROM pg_catalog.jsonb_array_elements_text(p_working_days) WITH ORDINALITY AS source(value, ordinality)
           GROUP BY pg_catalog.upper(pg_catalog.left(pg_catalog.btrim(value), 3))
      ) AS normalized;

    IF pg_catalog.jsonb_array_length(normalized_days) <> pg_catalog.jsonb_array_length(p_working_days)
       OR EXISTS (
           SELECT 1
             FROM pg_catalog.jsonb_array_elements_text(normalized_days) AS day(value)
            WHERE day.value NOT IN ('MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN')
       ) THEN
        RAISE EXCEPTION 'Working days contain duplicates or unsupported values' USING ERRCODE = '22023';
    END IF;

    INSERT INTO public.institutions (
        name, short_name, domain, country, timezone, academic_year_start_month,
        working_days, daily_periods, period_duration_minutes, morning_start,
        is_active, created_at, updated_at
    ) VALUES (
        pg_catalog.btrim(p_name), pg_catalog.upper(pg_catalog.btrim(p_short_name)),
        NULLIF(pg_catalog.lower(pg_catalog.btrim(p_domain)), ''),
        p_country, p_timezone, p_academic_year_start_month, normalized_days,
        p_daily_periods, p_period_duration_minutes, p_morning_start,
        TRUE, pg_catalog.now(), pg_catalog.now()
    ) RETURNING id INTO created_id;

    RETURN created_id;
END;
$$
"""


_PREVIOUS_SET_INSTITUTION_ACTIVE_SQL = """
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
    bind = op.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")

    if dialect == "postgresql":
        # Non-spoofable database capability role (NOT granted to timetable_app).
        op.execute(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_platform_admin') THEN "
            "CREATE ROLE timetable_platform_admin "
            "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT; "
            "END IF; "
            "END $$;"
        )
        # Allow lifecycle owner role to insert atomic audit_logs records (NEW-63).
        op.execute(
            "GRANT INSERT (institution_id, user_id, action, entity_type, entity_id, old_values, new_values, timestamp, created_at, updated_at) "
            "ON public.audit_logs TO timetable_institution_lifecycle"
        )
        op.execute("GRANT USAGE, SELECT ON SEQUENCE public.audit_logs_id_seq TO timetable_institution_lifecycle")

        # Drop old 2-arg signature so callers cannot bypass atomic audit logging.
        op.execute("DROP FUNCTION IF EXISTS public.set_institution_active(integer, boolean)")
        op.execute(_SET_INSTITUTION_ACTIVE_SQL)
        op.execute(
            "ALTER FUNCTION public.set_institution_active(integer, boolean, text) "
            "OWNER TO timetable_institution_lifecycle"
        )
        op.execute(
            "REVOKE ALL PRIVILEGES ON FUNCTION public.set_institution_active(integer, boolean, text) FROM PUBLIC"
        )
        op.execute(
            "REVOKE ALL PRIVILEGES ON FUNCTION public.set_institution_active(integer, boolean, text) FROM timetable_app"
        )
        op.execute(
            "GRANT EXECUTE ON FUNCTION public.set_institution_active(integer, boolean, text) TO timetable_platform_admin"
        )

        # Harden provision_institution identically (NEW-47).
        op.execute(_HARDENED_PROVISION_INSTITUTION_SQL)
        op.execute(
            "ALTER FUNCTION public.provision_institution(text, text, text, text, text, integer, jsonb, integer, integer, time) "
            "OWNER TO timetable_institution_provision"
        )
        op.execute(
            "REVOKE ALL PRIVILEGES ON FUNCTION public.provision_institution(text, text, text, text, text, integer, jsonb, integer, integer, time) FROM PUBLIC"
        )
        op.execute(
            "REVOKE ALL PRIVILEGES ON FUNCTION public.provision_institution(text, text, text, text, text, integer, jsonb, integer, integer, time) FROM timetable_app"
        )
        op.execute(
            "GRANT EXECUTE ON FUNCTION public.provision_institution(text, text, text, text, text, integer, jsonb, integer, integer, time) TO timetable_platform_admin"
        )

    # Ensure unique (institution_id, id) key on export_profiles for composite FK.
    with op.batch_alter_table("export_profiles") as batch_op:
        batch_op.create_unique_constraint("uq_export_profiles_inst_id", ["institution_id", "id"])

    op.create_table(
        "export_profile_sections",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("export_profile_id", sa.Integer(), nullable=False),
        sa.Column("section_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("export_profile_id", "section_id", name="uq_export_profile_sections_pair"),
        sa.ForeignKeyConstraint(
            ["institution_id", "export_profile_id"],
            ["export_profiles.institution_id", "export_profiles.id"],
            name="fk_export_profile_sections_profile_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "section_id"],
            ["sections.institution_id", "sections.id"],
            name="fk_export_profile_sections_section_tenant",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_export_profile_sections_id", "export_profile_sections", ["id"])
    op.create_index("ix_export_profile_sections_institution_id", "export_profile_sections", ["institution_id"])
    op.create_index("ix_export_profile_sections_export_profile_id", "export_profile_sections", ["export_profile_id"])
    op.create_index("ix_export_profile_sections_section_id", "export_profile_sections", ["section_id"])

    # Quarantine table preserving stale/malformed/cross-tenant legacy references (no silent data loss).
    op.create_table(
        "export_profile_sections_unmigrated",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("export_profile_id", sa.Integer(), nullable=False),
        sa.Column("raw_section_value", sa.Text(), nullable=True),
        sa.Column("reason", sa.String(length=64), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    if dialect == "postgresql":
        # Backfill valid same-tenant references into authoritative join table.
        op.execute(
            """
            INSERT INTO export_profile_sections (institution_id, export_profile_id, section_id)
            SELECT DISTINCT ep.institution_id, ep.id, s.id
              FROM export_profiles ep
              CROSS JOIN LATERAL jsonb_array_elements_text(
                  CASE WHEN jsonb_typeof(ep.section_ids) = 'array' THEN ep.section_ids ELSE '[]'::jsonb END
              ) AS elem(val)
              JOIN sections s
                ON s.institution_id = ep.institution_id
               AND elem.val ~ '^[0-9]+$'
               AND s.id = elem.val::integer
            ON CONFLICT (export_profile_id, section_id) DO NOTHING
            """
        )
        # Preserve every unmigratable legacy reference for administrator reconciliation.
        op.execute(
            """
            INSERT INTO export_profile_sections_unmigrated (institution_id, export_profile_id, raw_section_value, reason)
            SELECT ep.institution_id, ep.id, elem.val,
                   CASE
                       WHEN elem.val !~ '^[0-9]+$' THEN 'MALFORMED_SECTION_ID'
                       WHEN EXISTS (SELECT 1 FROM sections sx WHERE sx.id = elem.val::integer AND sx.institution_id <> ep.institution_id)
                            THEN 'CROSS_TENANT_REFERENCE'
                       ELSE 'MISSING_OR_DELETED_SECTION'
                   END
              FROM export_profiles ep
              CROSS JOIN LATERAL jsonb_array_elements_text(
                  CASE WHEN jsonb_typeof(ep.section_ids) = 'array' THEN ep.section_ids ELSE '[]'::jsonb END
              ) AS elem(val)
             WHERE elem.val !~ '^[0-9]+$'
                OR NOT EXISTS (
                    SELECT 1 FROM sections s
                     WHERE s.institution_id = ep.institution_id
                       AND s.id = elem.val::integer
                )
            """
        )
        for tbl in ("export_profile_sections", "export_profile_sections_unmigrated"):
            op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY")
            op.execute(
                f"""
                CREATE POLICY tenant_isolation_policy ON {tbl}
                USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
                WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
                """
            )
            op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tbl} TO timetable_app")
            op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {tbl}_id_seq TO timetable_app")


def downgrade() -> None:
    bind = op.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")

    if dialect == "postgresql":
        for tbl in ("export_profile_sections_unmigrated", "export_profile_sections"):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {tbl}")

    op.drop_table("export_profile_sections_unmigrated")
    op.drop_index("ix_export_profile_sections_section_id", table_name="export_profile_sections")
    op.drop_index("ix_export_profile_sections_export_profile_id", table_name="export_profile_sections")
    op.drop_index("ix_export_profile_sections_institution_id", table_name="export_profile_sections")
    op.drop_index("ix_export_profile_sections_id", table_name="export_profile_sections")
    op.drop_table("export_profile_sections")

    with op.batch_alter_table("export_profiles") as batch_op:
        batch_op.drop_constraint("uq_export_profiles_inst_id", type_="unique")

    if dialect == "postgresql":
        op.execute("DROP FUNCTION IF EXISTS public.set_institution_active(integer, boolean, text)")
        op.execute(_PREVIOUS_SET_INSTITUTION_ACTIVE_SQL)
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
        op.execute(
            "REVOKE INSERT (institution_id, user_id, action, entity_type, entity_id, old_values, new_values, timestamp, created_at, updated_at) "
            "ON public.audit_logs FROM timetable_institution_lifecycle"
        )
        op.execute("REVOKE USAGE, SELECT ON SEQUENCE public.audit_logs_id_seq FROM timetable_institution_lifecycle")
