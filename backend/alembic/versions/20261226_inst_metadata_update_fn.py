"""Add least-privilege SECURITY DEFINER function for institution metadata updates.

Addresses NEW-100:
- Direct ``INSERT, UPDATE, DELETE, TRUNCATE ON public.institutions`` remains
  strictly revoked from ``timetable_app``.
- Grants column-level ``SELECT``/``UPDATE`` on the five non-lifecycle metadata
  columns (``name``, ``domain``, ``country``, ``timezone``,
  ``academic_year_start_month``) solely to the ``NOLOGIN`` owner role
  ``timetable_institution_lifecycle``.
- Exposes ``public.update_institution_metadata(...)`` (``SECURITY DEFINER``,
  ``SET search_path TO pg_catalog``) that:
  1. Enforces ``app.current_institution_id = p_institution_id`` (fail-closed
     ``42501`` on missing or mismatched tenant context).
  2. Validates allowed field bounds and case-insensitive domain uniqueness
     (raises ``23505`` on duplicate domain).
  3. Never touches ``id``, ``short_name``, ``is_active``, ``logo_url``, or
     calendar configuration columns.
  4. Inserts an atomic ``audit_logs`` row (``INSTITUTION_METADATA_UPDATED``)
     inside the same database transaction with ``old_values`` and ``new_values``.

Revision ID: 20261226_inst_metadata_fn
Revises: 20261226_p04_bindings
"""

from alembic import op


revision = "20261226_inst_metadata_fn"
down_revision = "20261226_p04_bindings"
branch_labels = None
depends_on = None


_UPDATE_METADATA_FN_SQL = """
CREATE OR REPLACE FUNCTION public.update_institution_metadata(
    p_institution_id integer,
    p_set_name boolean DEFAULT false,
    p_name text DEFAULT NULL,
    p_set_domain boolean DEFAULT false,
    p_domain text DEFAULT NULL,
    p_set_country boolean DEFAULT false,
    p_country text DEFAULT NULL,
    p_set_timezone boolean DEFAULT false,
    p_timezone text DEFAULT NULL,
    p_set_ay_start_month boolean DEFAULT false,
    p_ay_start_month integer DEFAULT NULL,
    p_actor_user_id text DEFAULT 'unknown'
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO pg_catalog
AS $$
DECLARE
    v_current_tenant integer;
    v_old record;
    v_new_name text;
    v_new_domain text;
    v_new_country text;
    v_new_timezone text;
    v_new_ay_month integer;
    v_dup_id integer;
    prior_inst_ctx text;
BEGIN
    IF p_institution_id IS NULL OR p_institution_id <= 0 THEN
        RAISE EXCEPTION 'Invalid institution id' USING ERRCODE = '22023';
    END IF;

    v_current_tenant := NULLIF(
        pg_catalog.current_setting('app.current_institution_id', true),
        ''
    )::integer;
    IF v_current_tenant IS NULL OR v_current_tenant <> p_institution_id THEN
        RAISE EXCEPTION 'Tenant context mismatch for update_institution_metadata'
            USING ERRCODE = '42501';
    END IF;

    SELECT id, name, domain, country, timezone, academic_year_start_month
      INTO v_old
      FROM public.institutions
     WHERE id = p_institution_id
       FOR UPDATE;

    IF NOT FOUND THEN
        RETURN false;
    END IF;

    v_new_name := v_old.name;
    IF COALESCE(p_set_name, false) THEN
        IF p_name IS NULL OR pg_catalog.length(pg_catalog.btrim(p_name)) < 2
           OR pg_catalog.length(pg_catalog.btrim(p_name)) > 200 THEN
            RAISE EXCEPTION 'Invalid institution name' USING ERRCODE = '22023';
        END IF;
        v_new_name := pg_catalog.btrim(p_name);
    END IF;

    v_new_domain := v_old.domain;
    IF COALESCE(p_set_domain, false) THEN
        IF p_domain IS NULL OR pg_catalog.btrim(p_domain) = '' THEN
            v_new_domain := NULL;
        ELSE
            IF pg_catalog.length(pg_catalog.btrim(p_domain)) > 100 THEN
                RAISE EXCEPTION 'Invalid institution domain' USING ERRCODE = '22023';
            END IF;
            v_new_domain := pg_catalog.lower(pg_catalog.btrim(p_domain));
            SELECT id INTO v_dup_id
              FROM public.institutions
             WHERE pg_catalog.lower(domain) = v_new_domain
               AND id <> p_institution_id
             LIMIT 1;
            IF FOUND THEN
                RAISE EXCEPTION 'Institution domain already exists: %', v_new_domain
                    USING ERRCODE = '23505';
            END IF;
        END IF;
    END IF;

    v_new_country := v_old.country;
    IF COALESCE(p_set_country, false) THEN
        IF p_country IS NOT NULL AND pg_catalog.length(pg_catalog.btrim(p_country)) > 60 THEN
            RAISE EXCEPTION 'Invalid institution country' USING ERRCODE = '22023';
        END IF;
        v_new_country := CASE WHEN p_country IS NULL THEN NULL ELSE pg_catalog.btrim(p_country) END;
    END IF;

    v_new_timezone := v_old.timezone;
    IF COALESCE(p_set_timezone, false) THEN
        IF p_timezone IS NOT NULL AND pg_catalog.length(pg_catalog.btrim(p_timezone)) > 50 THEN
            RAISE EXCEPTION 'Invalid institution timezone' USING ERRCODE = '22023';
        END IF;
        v_new_timezone := CASE WHEN p_timezone IS NULL THEN NULL ELSE pg_catalog.btrim(p_timezone) END;
    END IF;

    v_new_ay_month := v_old.academic_year_start_month;
    IF COALESCE(p_set_ay_start_month, false) THEN
        IF p_ay_start_month IS NULL OR p_ay_start_month NOT BETWEEN 1 AND 12 THEN
            RAISE EXCEPTION 'Invalid academic_year_start_month' USING ERRCODE = '22023';
        END IF;
        v_new_ay_month := p_ay_start_month;
    END IF;

    UPDATE public.institutions
       SET name = v_new_name,
           domain = v_new_domain,
           country = v_new_country,
           timezone = v_new_timezone,
           academic_year_start_month = v_new_ay_month,
           updated_at = pg_catalog.now()
     WHERE id = p_institution_id;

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
        'INSTITUTION_METADATA_UPDATED',
        'INSTITUTION',
        p_institution_id::text,
        pg_catalog.json_build_object(
            'name', v_old.name,
            'domain', v_old.domain,
            'country', v_old.country,
            'timezone', v_old.timezone,
            'academic_year_start_month', v_old.academic_year_start_month
        ),
        pg_catalog.json_build_object(
            'name', v_new_name,
            'domain', v_new_domain,
            'country', v_new_country,
            'timezone', v_new_timezone,
            'academic_year_start_month', v_new_ay_month
        ),
        pg_catalog.now(),
        pg_catalog.now(),
        pg_catalog.now()
    );
    PERFORM pg_catalog.set_config('app.current_institution_id', COALESCE(prior_inst_ctx, ''), true);

    RETURN true;
END;
$$
"""


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        "GRANT SELECT (name, domain, country, timezone, academic_year_start_month), "
        "UPDATE (name, domain, country, timezone, academic_year_start_month) "
        "ON public.institutions TO timetable_institution_lifecycle"
    )
    op.execute(_UPDATE_METADATA_FN_SQL)
    op.execute(
        "ALTER FUNCTION public.update_institution_metadata("
        "integer, boolean, text, boolean, text, boolean, text, boolean, text, boolean, integer, text"
        ") OWNER TO timetable_institution_lifecycle"
    )
    op.execute(
        "REVOKE ALL PRIVILEGES ON FUNCTION public.update_institution_metadata("
        "integer, boolean, text, boolean, text, boolean, text, boolean, text, boolean, integer, text"
        ") FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.update_institution_metadata("
        "integer, boolean, text, boolean, text, boolean, text, boolean, text, boolean, integer, text"
        ") TO timetable_app"
    )
    # Keep direct table writes strictly revoked from timetable_app.
    op.execute(
        "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.institutions FROM timetable_app"
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        "DROP FUNCTION IF EXISTS public.update_institution_metadata("
        "integer, boolean, text, boolean, text, boolean, text, boolean, text, boolean, integer, text"
        ")"
    )
    op.execute(
        "REVOKE SELECT (name, domain, country, timezone, academic_year_start_month), "
        "UPDATE (name, domain, country, timezone, academic_year_start_month) "
        "ON public.institutions FROM timetable_institution_lifecycle"
    )
