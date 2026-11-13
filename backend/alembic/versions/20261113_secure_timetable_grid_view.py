"""Replace unsafe materialized view with PostgreSQL 16 security_invoker view.

Revision ID: 20261113_secure_grid_view
Revises: 20261111_tenant_fk_integrity
"""
from alembic import op

revision = "20261113_secure_grid_view"
down_revision = "20261111_tenant_fk_integrity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Drop the legacy unpartitioned materialized view that lacked institution_id and RLS
    op.execute("DROP MATERIALIZED VIEW IF EXISTS public.mv_current_timetable_grid CASCADE;")

    # 2. Create ordinary view with security_invoker = true projecting institution_id
    op.execute("""
    CREATE VIEW public.v_current_timetable_grid
    WITH (security_invoker = true) AS
    SELECT 
        te.institution_id,
        te.timetable_version_id,
        s.id AS section_id,
        s.name AS section_name,
        s.academic_year_id,
        ts.id AS time_slot_id,
        ts.day,
        ts.period,
        sub.code AS subject_code,
        sub.full_name AS subject_name,
        r.code AS room_code,
        te.entry_type,
        te.span_periods,
        te.is_global_sync
    FROM public.timetable_entries te
    JOIN public.sections s ON s.id = te.section_id AND s.institution_id = te.institution_id
    JOIN public.subjects sub ON sub.id = te.subject_id AND sub.institution_id = te.institution_id
    LEFT JOIN public.rooms r ON r.id = te.room_id AND r.institution_id = te.institution_id
    JOIN public.time_slots ts ON ts.id = te.time_slot_id
    JOIN public.timetable_versions tv ON tv.id = te.timetable_version_id AND tv.institution_id = te.institution_id
    WHERE tv.is_current = true;
    """)

    # 3. Create backward-compatible alias view for any legacy query expecting mv_current_timetable_grid
    op.execute("""
    CREATE VIEW public.mv_current_timetable_grid
    WITH (security_invoker = true) AS
    SELECT * FROM public.v_current_timetable_grid;
    """)

    op.execute("""
    DO $$
    BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'timetable_app') THEN
            GRANT SELECT ON public.v_current_timetable_grid TO timetable_app;
            GRANT SELECT ON public.mv_current_timetable_grid TO timetable_app;
        END IF;
    END $$;
    """)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS public.mv_current_timetable_grid CASCADE;")
    op.execute("DROP VIEW IF EXISTS public.v_current_timetable_grid CASCADE;")

    # Recreate legacy materialized view if ever rolled back
    op.execute("""
    CREATE MATERIALIZED VIEW public.mv_current_timetable_grid AS
    SELECT te.timetable_version_id,
        s.id AS section_id,
        s.name AS section_name,
        s.academic_year_id,
        ts.id AS time_slot_id,
        ts.day,
        ts.period,
        sub.code AS subject_code,
        sub.full_name AS subject_name,
        r.code AS room_code,
        te.entry_type,
        te.span_periods,
        te.is_global_sync
    FROM (((((public.timetable_entries te
      JOIN public.sections s ON ((s.id = te.section_id)))
      JOIN public.subjects sub ON ((sub.id = te.subject_id)))
      LEFT JOIN public.rooms r ON ((r.id = te.room_id)))
      JOIN public.time_slots ts ON ((ts.id = te.time_slot_id)))
      JOIN public.timetable_versions tv ON ((tv.id = te.timetable_version_id)))
    WHERE (tv.is_current = true)
    WITH NO DATA;
    """)
    op.execute("""
    DO $$
    BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'timetable_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON public.mv_current_timetable_grid TO timetable_app;
        END IF;
    END $$;
    """)
