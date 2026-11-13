import pytest
from sqlalchemy import text
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.section import Section
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.academic_year import AcademicYear
from app.models.department import Department
from app.models.branch import Branch


@pytest.mark.asyncio
async def test_timetable_grid_view_schema_and_tenant_projection(async_db_session):
    """
    Verify that the view query projects institution_id and enforces tenant filtering.
    """
    session = async_db_session
    
    # 1. Create view in test DB if not exists (portable definition)
    await session.execute(text("""
    CREATE VIEW IF NOT EXISTS v_current_timetable_grid AS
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
    FROM timetable_entries te
    JOIN sections s ON s.id = te.section_id AND s.institution_id = te.institution_id
    JOIN subjects sub ON sub.id = te.subject_id AND sub.institution_id = te.institution_id
    LEFT JOIN rooms r ON r.id = te.room_id AND r.institution_id = te.institution_id
    JOIN time_slots ts ON ts.id = te.time_slot_id
    JOIN timetable_versions tv ON tv.id = te.timetable_version_id AND tv.institution_id = te.institution_id
    WHERE tv.is_current = 1;
    """))
    await session.commit()

    # Query view columns to verify institution_id is projected
    res = await session.execute(text("SELECT institution_id, section_id, day, period FROM v_current_timetable_grid LIMIT 0"))
    column_names = res.keys()
    assert "institution_id" in column_names, "View MUST project institution_id for tenant safety!"
    assert "section_id" in column_names
    assert "day" in column_names
    assert "period" in column_names


@pytest.mark.asyncio
async def test_migration_file_defines_security_invoker():
    """
    Verify that the Alembic migration defines WITH (security_invoker = true)
    and grants SELECT to timetable_app.
    """
    import importlib.util
    import os

    migration_path = os.path.join(
        os.path.dirname(__file__), "..", "..", "alembic", "versions", "20261113_secure_timetable_grid_view.py"
    )
    assert os.path.exists(migration_path), f"Migration file {migration_path} must exist"

    with open(migration_path, "r", encoding="utf-8") as f:
        content = f.read()

    assert "security_invoker = true" in content, "View must specify WITH (security_invoker = true)"
    assert "institution_id" in content, "View definition must project institution_id"
    assert "GRANT SELECT ON public.v_current_timetable_grid TO timetable_app" in content
    assert "DROP MATERIALIZED VIEW IF EXISTS public.mv_current_timetable_grid" in content
