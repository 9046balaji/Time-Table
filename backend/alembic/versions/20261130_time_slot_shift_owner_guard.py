"""Require scoped TimeSlots to retain a tenant/year-owned calendar shift.

Revision ID: 20261130_shift_owner
Revises: 20261130_notify_status
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261130_shift_owner"
down_revision: Union[str, Sequence[str], None] = "20261130_notify_status"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A scoped TimeSlot and mutations to either owner table take the same
    # tenant/year/shift advisory locks. The global key serializes changes to a
    # tenant-wide default with every year-specific use; sorted acquisition
    # avoids deadlocks when identities move between scopes.
    op.execute("""
        CREATE OR REPLACE FUNCTION lock_calendar_shift_owner_scopes(
            old_institution_id integer, old_academic_year_id integer, old_shift_code text,
            new_institution_id integer, new_academic_year_id integer, new_shift_code text
        ) RETURNS void
        LANGUAGE plpgsql
        AS $$
        DECLARE v_lock_key integer;
        BEGIN
            FOR v_lock_key IN
                SELECT DISTINCT lock_key
                FROM unnest(ARRAY[
                    CASE WHEN old_institution_id IS NOT NULL AND old_shift_code IS NOT NULL
                        THEN pg_catalog.hashtext('calendar-shift-owner|' || old_institution_id::text || '|*|' || upper(btrim(old_shift_code))) END,
                    CASE WHEN old_institution_id IS NOT NULL AND old_academic_year_id IS NOT NULL AND old_shift_code IS NOT NULL
                        THEN pg_catalog.hashtext('calendar-shift-owner|' || old_institution_id::text || '|' || old_academic_year_id::text || '|' || upper(btrim(old_shift_code))) END,
                    CASE WHEN new_institution_id IS NOT NULL AND new_shift_code IS NOT NULL
                        THEN pg_catalog.hashtext('calendar-shift-owner|' || new_institution_id::text || '|*|' || upper(btrim(new_shift_code))) END,
                    CASE WHEN new_institution_id IS NOT NULL AND new_academic_year_id IS NOT NULL AND new_shift_code IS NOT NULL
                        THEN pg_catalog.hashtext('calendar-shift-owner|' || new_institution_id::text || '|' || new_academic_year_id::text || '|' || upper(btrim(new_shift_code))) END
                ]) AS lock_keys(lock_key)
                WHERE lock_key IS NOT NULL
                ORDER BY lock_key
            LOOP
                -- Hash collisions only serialize unrelated scopes; they do
                -- not weaken the ownership invariant.
                PERFORM pg_catalog.pg_advisory_xact_lock(82719413, v_lock_key);
            END LOOP;
        END;
        $$
    """)

    op.execute("""
        CREATE OR REPLACE FUNCTION enforce_time_slot_shift_owner()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            old_institution_id integer;
            old_academic_year_id integer;
            old_shift_code text;
            new_institution_id integer;
            new_academic_year_id integer;
            new_shift_code text;
            old_row_id integer;
            parent_year_cascade boolean := false;
        BEGIN
            IF TG_OP IN ('UPDATE', 'DELETE') THEN
                old_institution_id := NULLIF(to_jsonb(OLD) ->> 'institution_id', '')::integer;
                old_academic_year_id := NULLIF(to_jsonb(OLD) ->> 'academic_year_id', '')::integer;
                old_shift_code := upper(btrim(COALESCE(
                    to_jsonb(OLD) ->> CASE WHEN TG_TABLE_NAME = 'calendar_shifts' THEN 'code'
                                           WHEN TG_TABLE_NAME = 'institution_period_config' THEN 'shift_id'
                                           ELSE 'shift_code' END, ''
                )));
                old_row_id := NULLIF(to_jsonb(OLD) ->> 'id', '')::integer;
            END IF;
            IF TG_OP IN ('INSERT', 'UPDATE') THEN
                new_institution_id := NULLIF(to_jsonb(NEW) ->> 'institution_id', '')::integer;
                new_academic_year_id := NULLIF(to_jsonb(NEW) ->> 'academic_year_id', '')::integer;
                new_shift_code := upper(btrim(COALESCE(
                    to_jsonb(NEW) ->> CASE WHEN TG_TABLE_NAME = 'calendar_shifts' THEN 'code'
                                           WHEN TG_TABLE_NAME = 'institution_period_config' THEN 'shift_id'
                                           ELSE 'shift_code' END, ''
                )));
            END IF;

            PERFORM lock_calendar_shift_owner_scopes(
                old_institution_id, old_academic_year_id, old_shift_code,
                new_institution_id, new_academic_year_id, new_shift_code
            );

            IF TG_TABLE_NAME = 'time_slots' THEN
                IF new_academic_year_id IS NOT NULL
                   AND NOT EXISTS (
                       SELECT 1 FROM public.calendar_shifts cs
                       WHERE cs.institution_id = new_institution_id
                         AND cs.code = new_shift_code
                         AND (cs.academic_year_id = new_academic_year_id OR cs.academic_year_id IS NULL)
                   )
                   AND NOT EXISTS (
                       SELECT 1 FROM public.institution_period_config pc
                       WHERE pc.institution_id = new_institution_id
                         AND pc.shift_id = new_shift_code
                         AND (pc.academic_year_id = new_academic_year_id OR pc.academic_year_id IS NULL)
                   ) THEN
                    RAISE EXCEPTION 'time slot shift % is not configured for institution % and academic year %',
                        new_shift_code, new_institution_id, new_academic_year_id
                        USING ERRCODE = '23503';
                END IF;
                RETURN NEW;
            END IF;

            -- On delete or identity change, reject only if a referenced scoped
            -- slot would have no other exact-year or global owner afterward.
            IF TG_OP = 'DELETE'
               OR old_institution_id IS DISTINCT FROM new_institution_id
               OR old_academic_year_id IS DISTINCT FROM new_academic_year_id
               OR old_shift_code IS DISTINCT FROM new_shift_code THEN
                -- FK ON DELETE CASCADE removes year-owned shift/config rows
                -- after the AcademicYear parent has disappeared. Their scoped
                -- TimeSlots are also being cascaded, so do not mistake this
                -- parent deletion for an unsafe direct removal of the last
                -- owner. Direct owner deletes still see the parent and retain
                -- the last-owner protection below.
                IF TG_OP = 'DELETE' AND old_academic_year_id IS NOT NULL THEN
                    SELECT NOT EXISTS (
                        SELECT 1 FROM public.academic_years ay
                        WHERE ay.institution_id = old_institution_id
                          AND ay.id = old_academic_year_id
                    ) INTO parent_year_cascade;
                END IF;

                IF NOT parent_year_cascade AND EXISTS (
                    SELECT 1
                    FROM public.time_slots ts
                    WHERE ts.institution_id = old_institution_id
                      AND ts.shift_code = old_shift_code
                      AND ts.academic_year_id IS NOT NULL
                      AND (old_academic_year_id IS NULL OR ts.academic_year_id = old_academic_year_id)
                      AND NOT EXISTS (
                          SELECT 1 FROM public.calendar_shifts cs
                          WHERE cs.institution_id = ts.institution_id
                            AND cs.code = ts.shift_code
                            AND (cs.academic_year_id = ts.academic_year_id OR cs.academic_year_id IS NULL)
                            AND NOT (TG_TABLE_NAME = 'calendar_shifts' AND cs.id = old_row_id)
                      )
                      AND NOT EXISTS (
                          SELECT 1 FROM public.institution_period_config pc
                          WHERE pc.institution_id = ts.institution_id
                            AND pc.shift_id = ts.shift_code
                            AND (pc.academic_year_id = ts.academic_year_id OR pc.academic_year_id IS NULL)
                            AND NOT (TG_TABLE_NAME = 'institution_period_config' AND pc.id = old_row_id)
                      )
                ) THEN
                    RAISE EXCEPTION 'cannot remove the last owner of shift % for institution % while scoped time slots reference it',
                        old_shift_code, old_institution_id
                        USING ERRCODE = '23503';
                END IF;
            END IF;

            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END;
        $$
    """)

    # Hold write-conflicting locks across validation and trigger creation so a
    # concurrent writer cannot insert an invalid row between the preflight and
    # the point where enforcement becomes active. Alembic runs this revision
    # transactionally on PostgreSQL.
    op.execute("LOCK TABLE public.time_slots, public.calendar_shifts, public.institution_period_config IN SHARE ROW EXCLUSIVE MODE")

    # Existing scoped rows must already have an owner before enforcement is
    # enabled; the migration fails closed instead of silently preserving bad data.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM public.time_slots ts
                WHERE ts.academic_year_id IS NOT NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM public.calendar_shifts cs
                      WHERE cs.institution_id = ts.institution_id AND cs.code = ts.shift_code
                        AND (cs.academic_year_id = ts.academic_year_id OR cs.academic_year_id IS NULL)
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM public.institution_period_config pc
                      WHERE pc.institution_id = ts.institution_id AND pc.shift_id = ts.shift_code
                        AND (pc.academic_year_id = ts.academic_year_id OR pc.academic_year_id IS NULL)
                  )
            ) THEN
                RAISE EXCEPTION 'Cannot enable calendar shift ownership: scoped time slots have no matching owner';
            END IF;
        END $$
    """)

    for table, code_column in (("calendar_shifts", "code"), ("institution_period_config", "shift_id")):
        for suffix, event in (("delete", "DELETE"), ("update", f"UPDATE OF institution_id, academic_year_id, {code_column}")):
            trigger = f"trg_{table}_shift_owner_{suffix}"
            op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON public.{table}")
            op.execute(f"""
                CREATE TRIGGER {trigger}
                BEFORE {event} ON public.{table}
                FOR EACH ROW EXECUTE FUNCTION enforce_time_slot_shift_owner()
            """)

    op.execute("DROP TRIGGER IF EXISTS trg_time_slots_shift_owner ON public.time_slots")
    op.execute("""
        CREATE TRIGGER trg_time_slots_shift_owner
        BEFORE INSERT OR UPDATE OF institution_id, academic_year_id, shift_code
        ON public.time_slots
        FOR EACH ROW EXECUTE FUNCTION enforce_time_slot_shift_owner()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_time_slots_shift_owner ON public.time_slots")
    op.execute("DROP TRIGGER IF EXISTS trg_calendar_shifts_shift_owner_delete ON public.calendar_shifts")
    op.execute("DROP TRIGGER IF EXISTS trg_calendar_shifts_shift_owner_update ON public.calendar_shifts")
    op.execute("DROP TRIGGER IF EXISTS trg_institution_period_config_shift_owner_delete ON public.institution_period_config")
    op.execute("DROP TRIGGER IF EXISTS trg_institution_period_config_shift_owner_update ON public.institution_period_config")
    op.execute("DROP FUNCTION IF EXISTS enforce_time_slot_shift_owner()")
    op.execute("DROP FUNCTION IF EXISTS lock_calendar_shift_owner_scopes(integer, integer, text, integer, integer, text)")
