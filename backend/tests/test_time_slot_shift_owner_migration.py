import sqlite3
from pathlib import Path

import pytest


MIGRATION = Path(__file__).parents[1] / "alembic" / "versions" / "20261130_time_slot_shift_owner_guard.py"


def test_forward_migration_checks_calendar_shift_and_period_config_owners():
    source = MIGRATION.read_text(encoding="utf-8")
    assert 'down_revision: Union[str, Sequence[str], None] = "20261130_notify_status"' in source
    assert "CREATE OR REPLACE FUNCTION enforce_time_slot_shift_owner()" in source
    assert "FROM public.calendar_shifts cs" in source
    assert "FROM public.institution_period_config pc" in source
    assert "cs.academic_year_id = new_academic_year_id OR cs.academic_year_id IS NULL" in source
    assert "pc.academic_year_id = new_academic_year_id OR pc.academic_year_id IS NULL" in source
    assert "BEFORE INSERT OR UPDATE OF institution_id, academic_year_id, shift_code" in source
    assert "IF new_academic_year_id IS NOT NULL" in source


def test_owner_delete_and_identity_change_are_guarded_under_shared_scope_locks():
    source = MIGRATION.read_text(encoding="utf-8")
    assert "CREATE OR REPLACE FUNCTION lock_calendar_shift_owner_scopes" in source
    assert "pg_catalog.pg_advisory_xact_lock(82719413, v_lock_key)" in source
    assert "ORDER BY lock_key" in source
    assert "trg_calendar_shifts_shift_owner_delete" in source
    assert "trg_calendar_shifts_shift_owner_update" in source
    assert "trg_institution_period_config_shift_owner_delete" in source
    assert "trg_institution_period_config_shift_owner_update" in source
    assert "cannot remove the last owner of shift" in source
    assert "ts.academic_year_id IS NOT NULL" in source
    assert "Cannot enable calendar shift ownership" in source
    assert "LOCK TABLE public.time_slots, public.calendar_shifts, public.institution_period_config IN SHARE ROW EXCLUSIVE MODE" in source
    assert "BEFORE INSERT OR UPDATE OF institution_id, academic_year_id, shift_code" in source
    assert "CREATE TRIGGER trg_time_slots_shift_owner" in source


def test_year_cascade_delete_bypasses_last_owner_check_only_after_parent_disappears():
    source = MIGRATION.read_text(encoding="utf-8")
    assert "parent_year_cascade boolean := false" in source
    assert "IF TG_OP = 'DELETE' AND old_academic_year_id IS NOT NULL THEN" in source
    assert "FROM public.academic_years ay" in source
    assert "ay.institution_id = old_institution_id" in source
    assert "ay.id = old_academic_year_id" in source
    assert "IF NOT parent_year_cascade AND EXISTS (" in source
    assert "OR old_academic_year_id IS DISTINCT FROM new_academic_year_id" in source


def _sqlite_owner_guard() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    connection.executescript("""
        CREATE TABLE calendar_shifts (
            institution_id INTEGER NOT NULL, academic_year_id INTEGER NULL, code TEXT NOT NULL
        );
        CREATE TABLE institution_period_config (
            institution_id INTEGER NOT NULL, academic_year_id INTEGER NULL, shift_id TEXT NOT NULL
        );
        CREATE TABLE time_slots (
            institution_id INTEGER NOT NULL, academic_year_id INTEGER NULL, shift_code TEXT NOT NULL
        );
        CREATE TRIGGER enforce_time_slot_shift_owner_insert
        BEFORE INSERT ON time_slots
        WHEN NEW.academic_year_id IS NOT NULL
         AND NOT EXISTS (
             SELECT 1 FROM calendar_shifts cs
             WHERE cs.institution_id = NEW.institution_id AND cs.code = NEW.shift_code
               AND (cs.academic_year_id = NEW.academic_year_id OR cs.academic_year_id IS NULL)
         )
         AND NOT EXISTS (
             SELECT 1 FROM institution_period_config pc
             WHERE pc.institution_id = NEW.institution_id AND pc.shift_id = NEW.shift_code
               AND (pc.academic_year_id = NEW.academic_year_id OR pc.academic_year_id IS NULL)
         )
        BEGIN
            SELECT RAISE(ABORT, 'time slot shift is not configured for institution and academic year');
        END;
    """)
    return connection


def test_sqlite_equivalent_guard_rejects_unowned_scoped_shift_and_accepts_both_owner_tables():
    db = _sqlite_owner_guard()
    db.execute("INSERT INTO calendar_shifts VALUES (1, 2026, 'EVENING')")
    db.execute("INSERT INTO calendar_shifts VALUES (1, NULL, 'REGULAR')")
    db.execute("INSERT INTO institution_period_config VALUES (1, 2026, 'WEEKEND')")
    db.execute("INSERT INTO institution_period_config VALUES (1, NULL, 'MORNING')")

    for code in ("EVENING", "REGULAR", "WEEKEND", "MORNING"):
        db.execute("INSERT INTO time_slots VALUES (1, 2026, ?)", (code,))

    with pytest.raises(sqlite3.IntegrityError, match="not configured"):
        db.execute("INSERT INTO time_slots VALUES (1, 2026, 'UNOWNED')")
    # The guard intentionally preserves legacy global rows.
    db.execute("INSERT INTO time_slots VALUES (1, NULL, 'LEGACY')")
    assert db.execute("SELECT COUNT(*) FROM time_slots").fetchone()[0] == 5

