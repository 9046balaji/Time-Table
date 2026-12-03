"""Require period configuration rows to have a calendar shift owner.

Revision ID: 20261202_period_shift_owner
Revises: 20261202_backup_snapshots
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261202_period_shift_owner"
down_revision: Union[str, Sequence[str], None] = "20261202_backup_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Serialize the preflight and trigger installation with calendar writes.
    op.execute(
        "LOCK TABLE public.calendar_shifts, public.institution_period_config "
        "IN SHARE ROW EXCLUSIVE MODE"
    )
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM public.institution_period_config pc
                LEFT JOIN LATERAL (
                    SELECT cs.id
                    FROM public.calendar_shifts cs
                    WHERE cs.institution_id = pc.institution_id
                      AND upper(btrim(cs.code)) = upper(btrim(pc.shift_id))
                      AND (cs.academic_year_id = pc.academic_year_id
                           OR cs.academic_year_id IS NULL)
                    ORDER BY CASE
                        WHEN pc.academic_year_id IS NOT NULL
                         AND cs.academic_year_id = pc.academic_year_id THEN 0
                        ELSE 1
                    END, cs.id
                    LIMIT 1
                ) owner ON true
                WHERE owner.id IS NULL
                LIMIT 1
            ) THEN
                RAISE EXCEPTION
                    'Cannot enable period-config shift ownership: existing rows have no exact-year or inherited CalendarShift owner';
            END IF;
        END $$
    """)

    op.execute("""
        CREATE OR REPLACE FUNCTION enforce_institution_period_config_shift_owner()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            old_institution_id integer;
            old_academic_year_id integer;
            old_shift_code text;
            new_institution_id integer;
            new_academic_year_id integer;
            raw_shift_code text;
            new_shift_code text;
            owner_shift_id integer;
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                old_institution_id := OLD.institution_id;
                old_academic_year_id := OLD.academic_year_id;
                old_shift_code := upper(btrim(OLD.shift_id));
            END IF;
            new_institution_id := NEW.institution_id;
            new_academic_year_id := NEW.academic_year_id;
            raw_shift_code := NEW.shift_id;
            new_shift_code := upper(btrim(raw_shift_code));

            PERFORM lock_calendar_shift_owner_scopes(
                old_institution_id, old_academic_year_id, old_shift_code,
                new_institution_id, new_academic_year_id, new_shift_code
            );

            IF new_shift_code = '' OR raw_shift_code IS DISTINCT FROM new_shift_code THEN
                RAISE EXCEPTION 'period config shift_id must be non-empty uppercase text'
                    USING ERRCODE = '23514';
            END IF;

            owner_shift_id := NULL;
            SELECT cs.id INTO owner_shift_id
            FROM public.calendar_shifts cs
            WHERE cs.institution_id = new_institution_id
              AND cs.code = new_shift_code
              AND (cs.academic_year_id = new_academic_year_id
                   OR cs.academic_year_id IS NULL)
            ORDER BY CASE
                WHEN new_academic_year_id IS NOT NULL
                 AND cs.academic_year_id = new_academic_year_id THEN 0
                ELSE 1
            END, cs.id
            LIMIT 1;

            IF owner_shift_id IS NULL THEN
                RAISE EXCEPTION
                    'period config shift % has no exact-year or inherited owner for institution % and academic year %',
                    new_shift_code, new_institution_id, new_academic_year_id
                    USING ERRCODE = '23503';
            END IF;
            RETURN NEW;
        END;
        $$
    """)

    op.execute("DROP TRIGGER IF EXISTS trg_institution_period_config_shift_owner_insert ON public.institution_period_config")
    op.execute("""
        CREATE TRIGGER trg_institution_period_config_shift_owner_insert
        BEFORE INSERT OR UPDATE OF institution_id, academic_year_id, shift_id
        ON public.institution_period_config
        FOR EACH ROW EXECUTE FUNCTION enforce_institution_period_config_shift_owner()
    """)

    # Period-config rows also depend on their owning shift. The earlier
    # TimeSlot owner guard only checks materialized slots, so guard direct
    # CalendarShift deletion/identity changes here as well.
    op.execute("""
        CREATE OR REPLACE FUNCTION enforce_calendar_shift_period_config_owner()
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
            old_institution_id := OLD.institution_id;
            old_academic_year_id := OLD.academic_year_id;
            old_shift_code := upper(btrim(OLD.code));
            old_row_id := OLD.id;

            IF TG_OP = 'UPDATE' THEN
                new_institution_id := NEW.institution_id;
                new_academic_year_id := NEW.academic_year_id;
                new_shift_code := upper(btrim(NEW.code));
                IF old_institution_id IS NOT DISTINCT FROM new_institution_id
                   AND old_academic_year_id IS NOT DISTINCT FROM new_academic_year_id
                   AND old_shift_code IS NOT DISTINCT FROM new_shift_code THEN
                    RETURN NEW;
                END IF;
            END IF;

            PERFORM lock_calendar_shift_owner_scopes(
                old_institution_id, old_academic_year_id, old_shift_code,
                new_institution_id, new_academic_year_id, new_shift_code
            );

            -- Parent academic-year deletion cascades both the year-owned
            -- shift and its period configs; that is not an orphaning write.
            IF TG_OP = 'DELETE' AND old_academic_year_id IS NOT NULL THEN
                SELECT NOT EXISTS (
                    SELECT 1 FROM public.academic_years ay
                    WHERE ay.institution_id = old_institution_id
                      AND ay.id = old_academic_year_id
                ) INTO parent_year_cascade;
            END IF;

            IF NOT parent_year_cascade AND EXISTS (
                SELECT 1
                FROM public.institution_period_config pc
                WHERE pc.institution_id = old_institution_id
                  AND pc.shift_id = old_shift_code
                  AND (old_academic_year_id IS NULL
                       OR pc.academic_year_id = old_academic_year_id)
                  AND NOT EXISTS (
                      SELECT 1 FROM public.calendar_shifts cs
                      WHERE cs.institution_id = pc.institution_id
                        AND cs.code = pc.shift_id
                        AND (cs.academic_year_id = pc.academic_year_id
                             OR cs.academic_year_id IS NULL)
                        AND cs.id <> old_row_id
                  )
            ) THEN
                RAISE EXCEPTION
                    'cannot remove the last CalendarShift owner of period configurations for shift % in institution %',
                    old_shift_code, old_institution_id
                    USING ERRCODE = '23503';
            END IF;

            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("DROP TRIGGER IF EXISTS trg_calendar_shift_period_config_owner_delete ON public.calendar_shifts")
    op.execute("DROP TRIGGER IF EXISTS trg_calendar_shift_period_config_owner_update ON public.calendar_shifts")
    op.execute("""
        CREATE TRIGGER trg_calendar_shift_period_config_owner_delete
        BEFORE DELETE
        ON public.calendar_shifts
        FOR EACH ROW EXECUTE FUNCTION enforce_calendar_shift_period_config_owner()
    """)
    op.execute("""
        CREATE TRIGGER trg_calendar_shift_period_config_owner_update
        BEFORE UPDATE OF institution_id, academic_year_id, code
        ON public.calendar_shifts
        FOR EACH ROW EXECUTE FUNCTION enforce_calendar_shift_period_config_owner()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_calendar_shift_period_config_owner_delete ON public.calendar_shifts")
    op.execute("DROP TRIGGER IF EXISTS trg_calendar_shift_period_config_owner_update ON public.calendar_shifts")
    op.execute("DROP FUNCTION IF EXISTS enforce_calendar_shift_period_config_owner()")
    op.execute("DROP TRIGGER IF EXISTS trg_institution_period_config_shift_owner_insert ON public.institution_period_config")
    op.execute("DROP FUNCTION IF EXISTS enforce_institution_period_config_shift_owner()")
