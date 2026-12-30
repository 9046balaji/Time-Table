"""Provision platform-wide institutions through a narrow database function.

Revision ID: 20261203_inst_provision_fn
Revises: 20261203_college_workbook_import
"""

from alembic import op


revision = "20261203_inst_provision_fn"
down_revision = "20261203_college_workbook_import"
branch_labels = None
depends_on = None


_FUNCTION = """
CREATE FUNCTION public.provision_institution(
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
BEGIN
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


def upgrade() -> None:
    op.execute(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_institution_provision') THEN "
        "CREATE ROLE timetable_institution_provision "
        "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT; "
        "END IF; "
        "END $$;"
    )
    op.execute("GRANT USAGE ON SCHEMA public TO timetable_institution_provision")
    op.execute(
        "GRANT INSERT (name, short_name, domain, country, timezone, academic_year_start_month, "
        "working_days, daily_periods, period_duration_minutes, morning_start, is_active, created_at, updated_at), "
        "SELECT (id) ON public.institutions TO timetable_institution_provision"
    )
    op.execute(
        "GRANT USAGE, SELECT ON SEQUENCE public.institutions_id_seq TO timetable_institution_provision"
    )
    op.execute(_FUNCTION)
    op.execute(
        "ALTER FUNCTION public.provision_institution(text, text, text, text, text, integer, jsonb, integer, integer, time) "
        "OWNER TO timetable_institution_provision"
    )
    op.execute(
        "REVOKE ALL PRIVILEGES ON FUNCTION public.provision_institution(text, text, text, text, text, integer, jsonb, integer, integer, time) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.provision_institution(text, text, text, text, text, integer, jsonb, integer, integer, time) TO timetable_app"
    )
    op.execute(
        "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.institutions FROM timetable_app"
    )


def downgrade() -> None:
    op.execute(
        "REVOKE EXECUTE ON FUNCTION public.provision_institution(text, text, text, text, text, integer, jsonb, integer, integer, time) FROM timetable_app"
    )
    op.execute(
        "REVOKE INSERT (name, short_name, domain, country, timezone, academic_year_start_month, "
        "working_days, daily_periods, period_duration_minutes, morning_start, is_active, created_at, updated_at), "
        "SELECT (id) ON public.institutions FROM timetable_institution_provision"
    )
    op.execute(
        "REVOKE USAGE, SELECT ON SEQUENCE public.institutions_id_seq FROM timetable_institution_provision"
    )
    op.execute(
        "DROP FUNCTION public.provision_institution(text, text, text, text, text, integer, jsonb, integer, integer, time)"
    )
    op.execute("REVOKE USAGE ON SCHEMA public FROM timetable_institution_provision")
    op.execute(
        "DO $$ BEGIN "
        "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_institution_provision') "
        "AND NOT EXISTS ("
        "    SELECT 1 FROM pg_shdepend "
        "    WHERE refclassid = 'pg_authid'::regclass "
        "      AND refobjid = (SELECT oid FROM pg_roles WHERE rolname = 'timetable_institution_provision')"
        ") THEN "
        "DROP ROLE timetable_institution_provision; "
        "END IF; "
        "END $$;"
    )
