"""Track transactional revisions of tenant solver source data.

Revision ID: 20261130_source_revision
Revises: 20261130_phase3_integrity
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261130_source_revision"
down_revision: Union[str, Sequence[str], None] = "20261130_phase3_integrity"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_SOURCE_TABLES = (
    ("academic_years", "institution_id"),
    ("departments", "institution_id"),
    ("branches", "institution_id"),
    ("campuses", "institution_id"),
    ("buildings", "institution_id"),
    ("programs", "institution_id"),
    ("academic_regulations", "institution_id"),
    ("calendar_shifts", "institution_id"),
    ("institution_period_config", "institution_id"),
    ("time_slots", "institution_id"),
    ("sections", "institution_id"),
    ("section_profiles", "institution_id"),
    ("section_subjects", "institution_id"),
    ("subjects", "institution_id"),
    ("subject_profiles", "institution_id"),
    ("faculty", "institution_id"),
    ("rooms", "institution_id"),
    ("room_profiles", "institution_id"),
    ("constraint_definitions", "institution_id"),
    ("institution_constraint_config", "institution_id"),
    ("institutional_mandatory_sessions", "institution_id"),
    ("section_batches", "institution_id"),
    ("elective_baskets", "institution_id"),
    ("elective_basket_subjects", "institution_id"),
    ("multi_faculty_assignments", "institution_id"),
    ("combined_cohorts", "institution_id"),
    ("institutional_slot_locks", "institution_id"),
    ("academic_policy_versions", "institution_id"),
    ("academic_policy_events", "institution_id"),
    ("block_transit_costs", "institution_id"),
    ("system_settings", "institution_id"),
    ("system_setting_revisions", "institution_id"),
)
_ADVISORY_LOCK_NAMESPACE = 82719411


def upgrade() -> None:
    # The trigger function is a narrowly scoped SECURITY DEFINER writer. It
    # must be owned by a migration role that can bypass forced RLS; ordinary
    # application sessions stay tenant-scoped and read-only on the ledger.
    op.execute("""
        DO $$
        DECLARE v_can_bypass boolean;
        BEGIN
            SELECT (rolsuper OR rolbypassrls) INTO v_can_bypass
            FROM pg_catalog.pg_roles
            WHERE rolname = current_user;
            IF COALESCE(v_can_bypass, false) IS NOT TRUE THEN
                RAISE EXCEPTION 'Source revision trigger migration requires an administrative RLS-bypass role';
            END IF;
        END $$
    """)
    op.execute("""
        CREATE TABLE public.institution_source_revisions (
            institution_id integer PRIMARY KEY,
            revision bigint NOT NULL DEFAULT 0,
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_institution_source_revision_nonnegative CHECK (revision >= 0)
        )
    """)
    op.execute("ALTER TABLE public.institution_source_revisions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.institution_source_revisions FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY institution_source_revisions_tenant
        ON public.institution_source_revisions FOR SELECT
        USING (
            institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer
        )
    """)
    op.execute("REVOKE ALL ON public.institution_source_revisions FROM PUBLIC")
    op.execute("""
        INSERT INTO public.institution_source_revisions (institution_id, revision, updated_at)
        SELECT id, 0, clock_timestamp() FROM public.institutions
        ON CONFLICT (institution_id) DO NOTHING
    """)
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'timetable_app') THEN
                EXECUTE 'GRANT SELECT ON public.institution_source_revisions TO timetable_app';
                EXECUTE 'REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.institution_source_revisions FROM timetable_app';
            END IF;
        END $$
    """)

    op.execute("""
        CREATE FUNCTION public.bump_institution_source_revision()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        SET row_security = off
        AS $function$
        DECLARE
            old_institution_id integer;
            new_institution_id integer;
            bump_id integer;
        BEGIN
            IF TG_OP IN ('UPDATE', 'DELETE') THEN
                old_institution_id := NULLIF(to_jsonb(OLD) ->> TG_ARGV[0], '')::integer;
            END IF;
            IF TG_OP IN ('INSERT', 'UPDATE') THEN
                new_institution_id := NULLIF(to_jsonb(NEW) ->> TG_ARGV[0], '')::integer;
            END IF;

            -- Serialize tenant source commits with publish-time validation.
            -- Acquire both keys in sorted order for institution moves to avoid
            -- cross-tenant lock-order deadlocks.
            IF old_institution_id IS NOT NULL
               AND new_institution_id IS NOT NULL
               AND old_institution_id IS DISTINCT FROM new_institution_id THEN
                IF old_institution_id < new_institution_id THEN
                    PERFORM pg_catalog.pg_advisory_xact_lock(82719411, old_institution_id);
                    PERFORM pg_catalog.pg_advisory_xact_lock(82719411, new_institution_id);
                ELSE
                    PERFORM pg_catalog.pg_advisory_xact_lock(82719411, new_institution_id);
                    PERFORM pg_catalog.pg_advisory_xact_lock(82719411, old_institution_id);
                END IF;
            ELSIF old_institution_id IS NOT NULL THEN
                PERFORM pg_catalog.pg_advisory_xact_lock(82719411, old_institution_id);
            ELSIF new_institution_id IS NOT NULL THEN
                PERFORM pg_catalog.pg_advisory_xact_lock(82719411, new_institution_id);
            END IF;

            IF old_institution_id IS NOT NULL THEN
                INSERT INTO public.institution_source_revisions (institution_id, revision, updated_at)
                VALUES (old_institution_id, 1, clock_timestamp())
                ON CONFLICT (institution_id) DO UPDATE
                    SET revision = public.institution_source_revisions.revision + 1,
                        updated_at = clock_timestamp();
            END IF;
            IF new_institution_id IS NOT NULL
               AND new_institution_id IS DISTINCT FROM old_institution_id THEN
                INSERT INTO public.institution_source_revisions (institution_id, revision, updated_at)
                VALUES (new_institution_id, 1, clock_timestamp())
                ON CONFLICT (institution_id) DO UPDATE
                    SET revision = public.institution_source_revisions.revision + 1,
                        updated_at = clock_timestamp();
            END IF;

            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $function$
    """)
    # Existing tenants get a zero baseline above. New institution rows must
    # get their own ledger row before any solver-source rows can be written.
    op.execute(
        "CREATE TRIGGER trg_input_revision_institutions "
        "AFTER INSERT OR UPDATE OR DELETE ON public.institutions "
        "FOR EACH ROW EXECUTE FUNCTION public.bump_institution_source_revision('id')"
    )
    for table, tenant_column in _SOURCE_TABLES:
        op.execute(
            f"CREATE TRIGGER trg_input_revision_{table} "
            f"AFTER INSERT OR UPDATE OR DELETE ON public.{table} "
            f"FOR EACH ROW EXECUTE FUNCTION public.bump_institution_source_revision('{tenant_column}')"
        )
    op.execute("REVOKE ALL ON FUNCTION public.bump_institution_source_revision() FROM PUBLIC")

    # Output-row writes have a separate per-version lock. They are not source
    # revision increments: the rows are the generated artifact being hashed.
    # The shared lock serializes publication and output changes. The AFTER
    # trigger must check publication state after it gets the lock: a writer may
    # already hold its tuple lock while waiting behind a publisher, but it must
    # abort rather than commit an edit to the now-published output.
    op.execute("""
        CREATE FUNCTION public.lock_timetable_output_write()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        SET row_security = off
        AS $function$
        DECLARE
            old_version_id integer;
            new_version_id integer;
            old_entry_id integer;
            new_entry_id integer;
            old_is_current boolean;
            new_is_current boolean;
            entry_tenant_id integer;
        BEGIN
            IF TG_TABLE_NAME = 'timetable_entries' THEN
                IF TG_OP IN ('UPDATE', 'DELETE') THEN
                    old_version_id := NULLIF(to_jsonb(OLD) ->> 'timetable_version_id', '')::integer;
                END IF;
                IF TG_OP IN ('INSERT', 'UPDATE') THEN
                    new_version_id := NULLIF(to_jsonb(NEW) ->> 'timetable_version_id', '')::integer;
                END IF;
            ELSE
                IF TG_OP IN ('UPDATE', 'DELETE') THEN
                    old_entry_id := NULLIF(to_jsonb(OLD) ->> 'timetable_entry_id', '')::integer;
                END IF;
                IF TG_OP IN ('INSERT', 'UPDATE') THEN
                    new_entry_id := NULLIF(to_jsonb(NEW) ->> 'timetable_entry_id', '')::integer;
                END IF;
                entry_tenant_id := COALESCE(
                    NULLIF(to_jsonb(NEW) ->> 'institution_id', '')::integer,
                    NULLIF(to_jsonb(OLD) ->> 'institution_id', '')::integer
                );
                -- A link's parent entry can move between versions concurrently.
                -- Lock both parent rows in stable ID order, then resolve the
                -- current version binding before taking output advisory locks.
                PERFORM id
                FROM public.timetable_entries
                WHERE institution_id = entry_tenant_id
                  AND id = ANY(array_remove(ARRAY[old_entry_id, new_entry_id], NULL))
                ORDER BY id
                FOR SHARE;
                IF old_entry_id IS NOT NULL THEN
                    SELECT timetable_version_id INTO old_version_id
                    FROM public.timetable_entries
                    WHERE institution_id = entry_tenant_id AND id = old_entry_id;
                END IF;
                IF new_entry_id IS NOT NULL THEN
                    SELECT timetable_version_id INTO new_version_id
                    FROM public.timetable_entries
                    WHERE institution_id = entry_tenant_id AND id = new_entry_id;
                END IF;
            END IF;

            IF old_version_id IS NOT NULL
               AND new_version_id IS NOT NULL
               AND old_version_id IS DISTINCT FROM new_version_id THEN
                IF old_version_id < new_version_id THEN
                    PERFORM pg_catalog.pg_advisory_xact_lock(82719412, old_version_id);
                    PERFORM pg_catalog.pg_advisory_xact_lock(82719412, new_version_id);
                ELSE
                    PERFORM pg_catalog.pg_advisory_xact_lock(82719412, new_version_id);
                    PERFORM pg_catalog.pg_advisory_xact_lock(82719412, old_version_id);
                END IF;
            ELSIF old_version_id IS NOT NULL THEN
                PERFORM pg_catalog.pg_advisory_xact_lock(82719412, old_version_id);
            ELSIF new_version_id IS NOT NULL THEN
                PERFORM pg_catalog.pg_advisory_xact_lock(82719412, new_version_id);
            END IF;

            IF old_version_id IS NOT NULL THEN
                SELECT is_current INTO old_is_current
                FROM public.timetable_versions WHERE id = old_version_id FOR SHARE;
                IF COALESCE(old_is_current, false) THEN
                    RAISE EXCEPTION 'PUBLISHED_TIMETABLE_OUTPUT_IMMUTABLE: output rows for published version % cannot be changed', old_version_id
                        USING ERRCODE = '55000';
                END IF;
            END IF;
            IF new_version_id IS NOT NULL THEN
                SELECT is_current INTO new_is_current
                FROM public.timetable_versions WHERE id = new_version_id FOR SHARE;
                IF COALESCE(new_is_current, false) THEN
                    RAISE EXCEPTION 'PUBLISHED_TIMETABLE_OUTPUT_IMMUTABLE: output rows for published version % cannot be changed', new_version_id
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $function$
    """)
    op.execute(
        "CREATE TRIGGER trg_output_lock_timetable_entries "
        "AFTER INSERT OR UPDATE OR DELETE ON public.timetable_entries "
        "FOR EACH ROW EXECUTE FUNCTION public.lock_timetable_output_write()"
    )
    op.execute(
        "CREATE TRIGGER trg_output_lock_timetable_entry_faculty "
        "AFTER INSERT OR UPDATE OR DELETE ON public.timetable_entry_faculty "
        "FOR EACH ROW EXECUTE FUNCTION public.lock_timetable_output_write()"
    )
    op.execute("REVOKE ALL ON FUNCTION public.lock_timetable_output_write() FROM PUBLIC")


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM public.institution_source_revisions WHERE revision > 0 LIMIT 1
            ) THEN
                RAISE EXCEPTION 'Cannot remove source revision tracking after solver-relevant data has changed';
            END IF;
        END $$
    """)
    for table, _tenant_column in reversed(_SOURCE_TABLES):
        op.execute(f"DROP TRIGGER IF EXISTS trg_input_revision_{table} ON public.{table}")
    op.execute("DROP TRIGGER IF EXISTS trg_input_revision_institutions ON public.institutions")
    op.execute("DROP TRIGGER IF EXISTS trg_output_lock_timetable_entry_faculty ON public.timetable_entry_faculty")
    op.execute("DROP TRIGGER IF EXISTS trg_output_lock_timetable_entries ON public.timetable_entries")
    op.execute("DROP FUNCTION IF EXISTS public.lock_timetable_output_write()")
    op.execute("DROP FUNCTION IF EXISTS public.bump_institution_source_revision()")
    op.execute("DROP TABLE IF EXISTS public.institution_source_revisions")
