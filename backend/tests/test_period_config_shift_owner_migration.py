from pathlib import Path
import sqlite3

import pytest


MIGRATION = Path(__file__).parents[1] / "alembic" / "versions" / "20261202_period_config_shift_owner.py"
SERVICE = Path(__file__).parents[1] / "app" / "services" / "multi_campus_timegrid_service.py"


def test_migration_guards_period_config_inserts_and_identity_updates():
    source = MIGRATION.read_text(encoding="utf-8")
    assert 'down_revision: Union[str, Sequence[str], None] = "20261202_backup_snapshots"' in source
    assert "CREATE OR REPLACE FUNCTION enforce_institution_period_config_shift_owner()" in source
    assert "PERFORM lock_calendar_shift_owner_scopes(" in source
    assert "BEFORE INSERT OR UPDATE OF institution_id, academic_year_id, shift_id" in source
    assert "cs.academic_year_id = new_academic_year_id" in source
    assert "ORDER BY CASE" in source
    assert "existing rows have no exact-year or inherited CalendarShift owner" in source
    assert "CREATE OR REPLACE FUNCTION enforce_calendar_shift_period_config_owner()" in source
    assert "BEFORE DELETE" in source
    assert "BEFORE UPDATE OF institution_id, academic_year_id, code" in source
    assert "cannot remove the last CalendarShift owner of period configurations" in source
    assert "lock_calendar_shift_owner_scopes(" in source


def test_generator_flushes_a_new_shift_before_inserting_its_period_rows():
    source = SERVICE.read_text(encoding="utf-8")
    start = source.index("async def generate_timegrid_from_preset(")
    end = source.index("async def ", start + 1)
    generator = source[start:end]
    owner_flush = generator.index("await self.db.flush()", generator.index("if shift_row is None:"))
    period_inserts = generator.index("self.db.add_all(rows_to_add)")
    assert owner_flush < period_inserts


def _sqlite_period_config_guard() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    connection.executescript("""
        CREATE TABLE calendar_shifts (
            id INTEGER PRIMARY KEY,
            institution_id INTEGER NOT NULL,
            academic_year_id INTEGER NULL,
            code TEXT NOT NULL
        );
        CREATE TABLE institution_period_config (
            institution_id INTEGER NOT NULL,
            academic_year_id INTEGER NULL,
            shift_id TEXT NOT NULL
        );
        CREATE TRIGGER calendar_shift_period_owner_delete
        BEFORE DELETE ON calendar_shifts
        WHEN EXISTS (
            SELECT 1 FROM institution_period_config pc
            WHERE pc.institution_id = OLD.institution_id
              AND pc.shift_id = UPPER(TRIM(OLD.code))
              AND (OLD.academic_year_id IS NULL OR pc.academic_year_id = OLD.academic_year_id)
              AND NOT EXISTS (
                SELECT 1 FROM calendar_shifts cs
                WHERE cs.institution_id = pc.institution_id
                  AND cs.code = pc.shift_id
                  AND (cs.academic_year_id = pc.academic_year_id OR cs.academic_year_id IS NULL)
                  AND cs.id != OLD.id
              )
        )
        BEGIN
            SELECT RAISE(ABORT, 'cannot remove last calendar shift owner');
        END;
        CREATE TRIGGER calendar_shift_period_owner_update
        BEFORE UPDATE OF institution_id, academic_year_id, code ON calendar_shifts
        WHEN EXISTS (
            SELECT 1 FROM institution_period_config pc
            WHERE pc.institution_id = OLD.institution_id
              AND pc.shift_id = UPPER(TRIM(OLD.code))
              AND (OLD.academic_year_id IS NULL OR pc.academic_year_id = OLD.academic_year_id)
              AND NOT EXISTS (
                SELECT 1 FROM calendar_shifts cs
                WHERE cs.institution_id = pc.institution_id
                  AND cs.code = pc.shift_id
                  AND (cs.academic_year_id = pc.academic_year_id OR cs.academic_year_id IS NULL)
                  AND cs.id != OLD.id
              )
        )
        BEGIN
            SELECT RAISE(ABORT, 'cannot remove last calendar shift owner');
        END;
        CREATE TRIGGER period_config_shift_owner_insert
        BEFORE INSERT ON institution_period_config
        WHEN NEW.shift_id != UPPER(TRIM(NEW.shift_id))
          OR NOT EXISTS (
            SELECT 1 FROM calendar_shifts cs
            WHERE cs.institution_id = NEW.institution_id
              AND cs.code = NEW.shift_id
              AND (cs.academic_year_id = NEW.academic_year_id OR cs.academic_year_id IS NULL)
          )
        BEGIN
            SELECT RAISE(ABORT, 'period config shift has no exact-year or inherited owner');
        END;
    """)
    return connection


def test_sqlite_equivalent_owner_guard_rejects_orphans_and_accepts_exact_or_inherited_owner():
    db = _sqlite_period_config_guard()
    db.execute("INSERT INTO calendar_shifts VALUES (1, 10, NULL, 'REGULAR')")
    db.execute("INSERT INTO calendar_shifts VALUES (2, 10, 2026, 'EVENING')")
    db.execute("INSERT INTO calendar_shifts VALUES (3, 10, NULL, 'EVENING')")
    # Both institution defaults and year-owned shifts can own scoped configs.
    db.execute("INSERT INTO institution_period_config VALUES (10, 2026, 'REGULAR')")
    db.execute("INSERT INTO institution_period_config VALUES (10, 2026, 'EVENING')")
    db.execute("INSERT INTO institution_period_config VALUES (10, NULL, 'REGULAR')")

    with pytest.raises(sqlite3.IntegrityError, match="no exact-year or inherited owner"):
        db.execute("INSERT INTO institution_period_config VALUES (10, 2026, 'UNOWNED')")
    with pytest.raises(sqlite3.IntegrityError, match="no exact-year or inherited owner"):
        db.execute("INSERT INTO institution_period_config VALUES (11, 2026, 'REGULAR')")
    with pytest.raises(sqlite3.IntegrityError, match="no exact-year or inherited owner"):
        db.execute("INSERT INTO institution_period_config VALUES (10, 2026, ' evening ')")

    assert db.execute("SELECT COUNT(*) FROM institution_period_config").fetchone()[0] == 3

    # Removing an exact-year owner is safe while its global owner remains.
    db.execute("DELETE FROM calendar_shifts WHERE id = 2")
    # Removing the only owner must not strand the year-scoped configuration.
    with pytest.raises(sqlite3.IntegrityError, match="last calendar shift owner"):
        db.execute("DELETE FROM calendar_shifts WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="last calendar shift owner"):
        db.execute("UPDATE calendar_shifts SET code = 'MORNING' WHERE id = 1")
