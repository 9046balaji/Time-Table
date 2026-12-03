"""Correct phase-3 tenant FK and timestamp schema drift.

Revision ID: 20261130_phase3_integrity
Revises: 20261130_year_calendars
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261130_phase3_integrity"
down_revision: Union[str, Sequence[str], None] = "20261130_year_calendars"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # All phase-3 tables inherit timezone-aware UTC timestamps in BaseModel.
    # The original hand-written DDL used timestamp without time zone; interpret
    # those legacy wall-clock values as UTC when converting them to timestamptz.
    op.execute(
        """
        DO $$
        DECLARE
            v_table_name TEXT;
            v_column_name TEXT;
            v_column_type TEXT;
        BEGIN
            FOREACH v_table_name IN ARRAY ARRAY[
                'campuses', 'buildings', 'programs', 'academic_regulations',
                'calendar_shifts', 'room_profiles', 'section_profiles', 'subject_profiles'
            ] LOOP
                FOREACH v_column_name IN ARRAY ARRAY['created_at', 'updated_at'] LOOP
                    SELECT c.data_type INTO v_column_type
                    FROM information_schema.columns AS c
                    WHERE c.table_schema = 'public'
                      AND c.table_name = v_table_name
                      AND c.column_name = v_column_name;

                    IF v_column_type IS NULL THEN
                        RAISE EXCEPTION 'Expected %.% timestamp column is missing', v_table_name, v_column_name;
                    ELSIF v_column_type = 'timestamp without time zone' THEN
                        EXECUTE format(
                            'ALTER TABLE public.%I ALTER COLUMN %I TYPE TIMESTAMPTZ USING %I AT TIME ZONE %L',
                            v_table_name, v_column_name, v_column_name, 'UTC'
                        );
                    ELSIF v_column_type <> 'timestamp with time zone' THEN
                        RAISE EXCEPTION 'Unexpected type % for %.%', v_column_type, v_table_name, v_column_name;
                    END IF;

                    EXECUTE format(
                        'ALTER TABLE public.%I ALTER COLUMN %I SET DEFAULT NOW()',
                        v_table_name, v_column_name
                    );
                    v_column_type := NULL;
                END LOOP;
            END LOOP;
        END $$;
        """
    )

    # Refuse to silently reassign a legacy cross-tenant reference. The repair
    # only adds the stronger relationship after existing data is verified.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM public.programs AS p
                JOIN public.departments AS d ON d.id = p.dept_id
                WHERE p.dept_id IS NOT NULL
                  AND p.institution_id <> d.institution_id
            ) THEN
                RAISE EXCEPTION
                    'Cannot add tenant-scoped programs.department FK: cross-tenant references exist';
            END IF;
        END $$;
        """
    )
    op.execute("ALTER TABLE public.programs DROP CONSTRAINT IF EXISTS programs_dept_id_fkey")
    op.execute("ALTER TABLE public.programs DROP CONSTRAINT IF EXISTS fk_programs_department_tenant")
    op.execute(
        """
        ALTER TABLE public.programs
        ADD CONSTRAINT fk_programs_department_tenant
        FOREIGN KEY (institution_id, dept_id)
        REFERENCES public.departments (institution_id, id)
        ON DELETE SET NULL (dept_id)
        """
    )
    # The model/runtime schema declared the same lookup index twice under
    # different names. Inspect catalog definitions before dropping anything;
    # a reused name with a different definition must stop the migration.
    op.execute(
        """
        DO $$
        DECLARE
            v_duplicate_oid OID;
            v_covering_oid OID;
            v_duplicate_table OID;
            v_covering_table OID;
            v_duplicate_unique BOOLEAN;
            v_covering_unique BOOLEAN;
            v_duplicate_keys TEXT;
            v_covering_keys TEXT;
            v_duplicate_key_count SMALLINT;
            v_covering_key_count SMALLINT;
            v_duplicate_nkey_count SMALLINT;
            v_covering_nkey_count SMALLINT;
            v_duplicate_predicate TEXT;
            v_covering_predicate TEXT;
            v_duplicate_method TEXT;
            v_covering_method TEXT;
        BEGIN
            SELECT c.oid, i.indrelid, i.indisunique, i.indkey::TEXT,
                   i.indnatts, i.indnkeyatts, pg_get_expr(i.indpred, i.indrelid), am.amname
              INTO v_duplicate_oid, v_duplicate_table, v_duplicate_unique,
                   v_duplicate_keys, v_duplicate_key_count, v_duplicate_nkey_count,
                   v_duplicate_predicate, v_duplicate_method
              FROM pg_class AS c
              JOIN pg_namespace AS n ON n.oid = c.relnamespace
              JOIN pg_index AS i ON i.indexrelid = c.oid
              JOIN pg_class AS t ON t.oid = i.indrelid
              JOIN pg_am AS am ON am.oid = c.relam
             WHERE n.nspname = 'public'
               AND c.relname = 'idx_tt_entries_section_slot';

            SELECT c.oid, i.indrelid, i.indisunique, i.indkey::TEXT,
                   i.indnatts, i.indnkeyatts, pg_get_expr(i.indpred, i.indrelid), am.amname
              INTO v_covering_oid, v_covering_table, v_covering_unique,
                   v_covering_keys, v_covering_key_count, v_covering_nkey_count,
                   v_covering_predicate, v_covering_method
              FROM pg_class AS c
              JOIN pg_namespace AS n ON n.oid = c.relnamespace
              JOIN pg_index AS i ON i.indexrelid = c.oid
              JOIN pg_class AS t ON t.oid = i.indrelid
              JOIN pg_am AS am ON am.oid = c.relam
             WHERE n.nspname = 'public'
               AND c.relname = 'idx_tt_entries_covering'
               AND t.relname = 'timetable_entries';

            IF v_covering_oid IS NULL THEN
                RAISE EXCEPTION
                    'Cannot remove idx_tt_entries_section_slot: retained idx_tt_entries_covering is missing on timetable_entries';
            END IF;

            -- A missing duplicate is a safe retry only after confirming the
            -- retained index exists. If present, require full structural parity.
            IF v_duplicate_oid IS NULL THEN
                RETURN;
            END IF;
            IF v_duplicate_table IS DISTINCT FROM v_covering_table
               OR v_duplicate_unique IS DISTINCT FROM v_covering_unique
               OR v_duplicate_keys IS DISTINCT FROM v_covering_keys
               OR v_duplicate_key_count IS DISTINCT FROM v_covering_key_count
               OR v_duplicate_nkey_count IS DISTINCT FROM v_covering_nkey_count
               OR v_duplicate_predicate IS DISTINCT FROM v_covering_predicate
               OR v_duplicate_method IS DISTINCT FROM v_covering_method THEN
                RAISE EXCEPTION
                    'Cannot remove idx_tt_entries_section_slot: it does not match idx_tt_entries_covering on table, key order, predicate, uniqueness, or access method';
            END IF;

            EXECUTE 'DROP INDEX public.idx_tt_entries_section_slot';
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_tt_entries_section_slot
        ON public.timetable_entries (timetable_version_id, section_id, time_slot_id)
        """
    )
    op.execute("ALTER TABLE public.programs DROP CONSTRAINT IF EXISTS fk_programs_department_tenant")
    op.execute(
        """
        ALTER TABLE public.programs
        ADD CONSTRAINT programs_dept_id_fkey
        FOREIGN KEY (dept_id) REFERENCES public.departments (id)
        ON DELETE SET NULL
        """
    )
    op.execute(
        """
        DO $$
        DECLARE
            v_table_name TEXT;
            v_column_name TEXT;
            v_column_type TEXT;
        BEGIN
            FOREACH v_table_name IN ARRAY ARRAY[
                'campuses', 'buildings', 'programs', 'academic_regulations',
                'calendar_shifts', 'room_profiles', 'section_profiles', 'subject_profiles'
            ] LOOP
                FOREACH v_column_name IN ARRAY ARRAY['created_at', 'updated_at'] LOOP
                    SELECT c.data_type INTO v_column_type
                    FROM information_schema.columns AS c
                    WHERE c.table_schema = 'public'
                      AND c.table_name = v_table_name
                      AND c.column_name = v_column_name;
                    IF v_column_type = 'timestamp with time zone' THEN
                        EXECUTE format(
                            'ALTER TABLE public.%I ALTER COLUMN %I TYPE TIMESTAMP WITHOUT TIME ZONE USING %I AT TIME ZONE %L',
                            v_table_name, v_column_name, v_column_name, 'UTC'
                        );
                    END IF;
                    EXECUTE format(
                        'ALTER TABLE public.%I ALTER COLUMN %I SET DEFAULT NOW()',
                        v_table_name, v_column_name
                    );
                    v_column_type := NULL;
                END LOOP;
            END LOOP;
        END $$;
        """
    )
