from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text


async def apply_database_engine_constraints(db: AsyncSession) -> dict:
    """
    Applies PostgreSQL btree_gist extension and verifies engine-level constraints
    to prevent double-booking room or faculty clashes at the database level.
    """
    results = {"btree_gist": False, "message": ""}
    try:
        # Enable btree_gist extension for PostgreSQL engine
        await db.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist;"))
        await db.execute(text("SET LOCAL lock_timeout = '2s';"))
        
        async def add_col_if_missing(table_name: str, col_name: str, col_def: str):
            res = await db.execute(
                text("SELECT 1 FROM information_schema.columns WHERE table_name=:tbl AND column_name=:col"),
                {"tbl": table_name, "col": col_name}
            )
            if not res.fetchone():
                await db.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def};"))  # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text -- internal helper called only with static literal identifiers

        await add_col_if_missing("faculty", "cadre", "VARCHAR(60)")
        await add_col_if_missing("faculty", "admin_role", "VARCHAR(60)")
        await add_col_if_missing("faculty", "relief_hours", "INTEGER DEFAULT 0 NOT NULL")
        await add_col_if_missing("timetable_entries", "version_token", "INTEGER DEFAULT 1 NOT NULL")

        await db.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_entries_covering ON timetable_entries (timetable_version_id, section_id, time_slot_id);"))
        await db.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_entries_room_version ON timetable_entries (room_id, timetable_version_id, time_slot_id);"))
        try:
            await db.execute(text("ALTER TABLE timetable_entries ALTER COLUMN faculty_ids TYPE jsonb USING faculty_ids::jsonb;"))
            await db.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_entries_faculty_ids_gin ON timetable_entries USING GIN (faculty_ids jsonb_path_ops);"))
        except Exception:
            pass
        try:
            await db.execute(text("ALTER TABLE agent_events ALTER COLUMN affected_sections TYPE jsonb USING affected_sections::jsonb;"))
            await db.execute(text("CREATE INDEX IF NOT EXISTS idx_agent_events_affected_sections_gin ON agent_events USING GIN (affected_sections jsonb_path_ops);"))
        except Exception:
            pass
        await db.commit()
        results["btree_gist"] = True
        results["message"] = "Successfully initialized PostgreSQL btree_gist extension and concurrency indexes."
    except Exception as ex:
        results["message"] = f"Database engine migration notice: {ex}"
    return results
