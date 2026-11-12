"""Harden tenant authentication and runtime database role compatibility.

Revision ID: 20261107_phase1d_compatibility
Revises: 20261106_phase1c_rls
"""
import os

from alembic import op

revision = "20261107_phase1d_compatibility"
down_revision = "20261106_phase1c_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    app_password = os.getenv("TIMETABLE_APP_PASSWORD", "")
    if len(app_password) < 32 or not app_password.isascii() or not app_password.isalnum():
        raise RuntimeError(
            "TIMETABLE_APP_PASSWORD must be supplied as a random ASCII alphanumeric secret "
            "of at least 32 characters before applying this revision."
        )
    escaped_password = app_password.replace("'", "''")
    op.execute(
        "ALTER ROLE timetable_app WITH LOGIN PASSWORD '"
        + escaped_password
        + "' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT"
    )
    op.execute(
        """
        DO $$
        DECLARE inherited_role record;
        BEGIN
            FOR inherited_role IN
                SELECT parent.rolname
                  FROM pg_auth_members membership
                  JOIN pg_roles parent ON parent.oid = membership.roleid
                  JOIN pg_roles member ON member.oid = membership.member
                 WHERE member.rolname = 'timetable_app'
            LOOP
                EXECUTE format('REVOKE %I FROM timetable_app', inherited_role.rolname);
            END LOOP;
        END $$
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO timetable_app")
    op.execute("REVOKE CREATE ON SCHEMA public FROM timetable_app")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO timetable_app"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO timetable_app")

    # Ensure operational table multi_faculty_assignments exists before backfilling
    # (safeguards replays on fresh databases initialized from baseline schema.sql).
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.multi_faculty_assignments (
            id serial PRIMARY KEY,
            section_subject_id integer NOT NULL,
            primary_faculty_id integer NOT NULL,
            co_faculty_ids json,
            role varchar(50) NOT NULL DEFAULT 'LAB_CO_INSTRUCTORS',
            created_at timestamp with time zone NOT NULL DEFAULT now(),
            updated_at timestamp with time zone NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.timetable_versions_backup (
            id serial PRIMARY KEY,
            original_version_id integer NOT NULL,
            version_label varchar(50) NOT NULL,
            academic_year_id integer NOT NULL,
            valid_from date,
            source varchar(50) NOT NULL DEFAULT 'MANUAL',
            notes text,
            slots_count integer NOT NULL DEFAULT 0,
            deleted_at timestamp with time zone NOT NULL DEFAULT now(),
            deleted_by varchar(100) NOT NULL DEFAULT 'Coordinator',
            snapshot_data jsonb,
            created_at timestamp with time zone NOT NULL DEFAULT now(),
            updated_at timestamp with time zone NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.timetable_entries_backup (
            id serial PRIMARY KEY,
            backup_version_id integer NOT NULL,
            original_entry_id integer,
            section_id integer NOT NULL,
            subject_id integer,
            room_id integer,
            time_slot_id integer NOT NULL,
            faculty_ids jsonb,
            entry_type varchar(20) NOT NULL DEFAULT 'L',
            is_global_sync boolean NOT NULL DEFAULT false,
            span_periods integer NOT NULL DEFAULT 1,
            raw_subject_text varchar(100),
            raw_room_text varchar(50),
            faculty_mappings jsonb,
            created_at timestamp with time zone NOT NULL DEFAULT now(),
            updated_at timestamp with time zone NOT NULL DEFAULT now()
        )
        """
    )

    # The two operational tables and two historical backup tables were omitted
    # from the earlier tenant table list. Backfill from their owning tenant row
    # and fail the migration if any row cannot be assigned unambiguously.
    tenant_backfills = {
        "multi_faculty_assignments": """
            UPDATE public.multi_faculty_assignments m
               SET institution_id = ss.institution_id
              FROM public.section_subjects ss
             WHERE m.section_subject_id = ss.id AND m.institution_id IS NULL
        """,
        "constraint_definitions": """
            UPDATE public.constraint_definitions
               SET institution_id = 1
             WHERE institution_id IS NULL
        """,
        "timetable_change_sets": """
            UPDATE public.timetable_change_sets c
               SET institution_id = v.institution_id
              FROM public.timetable_versions v
             WHERE c.version_id = v.id AND c.institution_id IS NULL
        """,
        "timetable_versions_backup": """
            UPDATE public.timetable_versions_backup b
               SET institution_id = ay.institution_id
              FROM public.academic_years ay
             WHERE b.academic_year_id = ay.id AND b.institution_id IS NULL
        """,
        "timetable_entries_backup": """
            UPDATE public.timetable_entries_backup b
               SET institution_id = vb.institution_id
              FROM public.timetable_versions_backup vb
             WHERE vb.id = b.backup_version_id AND b.institution_id IS NULL
        """,
    }
    for table, backfill in tenant_backfills.items():
        op.execute(f"ALTER TABLE public.{table} ADD COLUMN IF NOT EXISTS institution_id integer")
        op.execute(backfill)
        op.execute(
            f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM public.{table} WHERE institution_id IS NULL) "
            f"THEN RAISE EXCEPTION 'Cannot assign institution_id for every row in {table}'; END IF; END $$"
        )
        op.execute(f"ALTER TABLE public.{table} ALTER COLUMN institution_id SET NOT NULL")
        op.execute(f"CREATE INDEX IF NOT EXISTS idx_{table}_institution_id ON public.{table} (institution_id)")
        op.execute(
            f"ALTER TABLE public.{table} ADD CONSTRAINT fk_{table}_institution "
            "FOREIGN KEY (institution_id) REFERENCES public.institutions (id) ON DELETE RESTRICT"
        )
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON public.{table}")
        op.execute(
            f"CREATE POLICY tenant_isolation_policy ON public.{table} FOR ALL "
            "USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer) "
            "WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)"
        )

    # Constraint definitions are institution-specific (including custom rules
    # and weights), not a shared writable catalog.
    op.execute(
        "ALTER TABLE public.institution_constraint_config "
        "DROP CONSTRAINT IF EXISTS institution_constraint_config_constraint_code_fkey"
    )
    op.execute(
        "ALTER TABLE public.institution_constraint_config "
        "DROP CONSTRAINT IF EXISTS fk_institution_constraint_config_tenant_code"
    )
    op.execute("ALTER TABLE public.constraint_definitions DROP CONSTRAINT IF EXISTS constraint_definitions_code_key")
    op.execute("DROP INDEX IF EXISTS public.ix_constraint_definitions_code")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_constraint_definitions_tenant_code "
        "ON public.constraint_definitions (institution_id, code)"
    )
    op.execute(
        "ALTER TABLE public.institution_constraint_config "
        "ADD CONSTRAINT fk_institution_constraint_config_tenant_code "
        "FOREIGN KEY (institution_id, constraint_code) "
        "REFERENCES public.constraint_definitions (institution_id, code) ON DELETE CASCADE"
    )

    # Repair phase 1B's stale object names: these four indexes remained global,
    # so they would prevent two institutions using the same natural key.
    # These objects were created as indexes, not constraints, so ALTER TABLE
    # DROP CONSTRAINT (used in 1B) left most of them active. The time-slot
    # object is constraint-backed in the restored current schema, so handle
    # both constraint and standalone-index forms explicitly.
    op.execute("DROP INDEX IF EXISTS public.uq_academic_period")
    op.execute("DROP INDEX IF EXISTS public.uq_branch_code_normalized")
    op.execute("ALTER TABLE public.time_slots DROP CONSTRAINT IF EXISTS uq_timeslot_day_period")
    op.execute("ALTER TABLE public.time_slots DROP CONSTRAINT IF EXISTS uq_time_slots_day_period")
    op.execute("DROP INDEX IF EXISTS public.uq_time_slots_day_period")
    op.execute("DROP INDEX IF EXISTS public.uq_timeslot_day_period")
    op.execute("DROP INDEX IF EXISTS public.ix_combined_cohorts_code")
    op.execute("DROP INDEX IF EXISTS public.ix_system_settings_key")
    op.execute("DROP INDEX IF EXISTS public.uq_current_academic_period")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_time_slots_tenant_scope ON public.time_slots (institution_id, day, period)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_combined_cohorts_tenant_scope ON public.combined_cohorts (institution_id, code)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_system_settings_tenant_scope ON public.system_settings (institution_id, key)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_current_academic_period_tenant_scope ON public.academic_years (institution_id) WHERE is_current IS TRUE")

    # ON DELETE SET NULL on a composite key would also null the mandatory
    # institution_id. PostgreSQL 16 supports naming only the nullable column.
    optional_composite_fks = [
        ("section_subjects", "fk_sec_sub_lecfac_composite", "lecture_faculty_id", "faculty"),
        ("section_subjects", "fk_sec_sub_tutfac_composite", "tutorial_faculty_id", "faculty"),
        ("section_subjects", "fk_sec_sub_labfac_composite", "lab_lead_faculty_id", "faculty"),
        ("timetable_entries", "fk_entries_room_composite", "room_id", "rooms"),
    ]
    for child, name, optional_column, parent in optional_composite_fks:
        op.execute(f"ALTER TABLE public.{child} DROP CONSTRAINT IF EXISTS {name}")
        op.execute(
            f"ALTER TABLE public.{child} ADD CONSTRAINT {name} "
            f"FOREIGN KEY (institution_id, {optional_column}) "
            f"REFERENCES public.{parent} (institution_id, id) "
            f"ON DELETE SET NULL ({optional_column})"
        )

    # These catalogs are intentionally platform-wide, so application tenants
    # may read shared definitions but cannot mutate global records.
    op.execute("REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.institutions FROM timetable_app")

    # Add tenant-composite uniqueness and foreign keys for entities introduced
    # after the original 28-table Phase 1B inventory.
    for table in (
        "section_subjects", "notification_dispatches", "timetable_change_sets",
        "multi_faculty_assignments", "timetable_versions_backup", "timetable_entries_backup",
    ):
        op.execute(
            f"CREATE UNIQUE INDEX IF NOT EXISTS uq_{table}_inst_id "
            f"ON public.{table} (institution_id, id)"
        )
    composite_fks = [
        ("timetable_change_sets", "fk_change_sets_version_tenant", "version_id", "timetable_versions", "RESTRICT"),
        ("timetable_change_sets", "fk_change_sets_dispatch_tenant", "dispatch_id", "notification_dispatches", "SET NULL"),
        ("multi_faculty_assignments", "fk_multi_faculty_section_subject_tenant", "section_subject_id", "section_subjects", "CASCADE"),
        ("multi_faculty_assignments", "fk_multi_faculty_primary_faculty_tenant", "primary_faculty_id", "faculty", "RESTRICT"),
        ("timetable_versions_backup", "fk_versions_backup_academic_year_tenant", "academic_year_id", "academic_years", "RESTRICT"),
        ("timetable_entries_backup", "fk_entries_backup_version_tenant", "backup_version_id", "timetable_versions_backup", "CASCADE"),
        ("timetable_entries_backup", "fk_entries_backup_section_tenant", "section_id", "sections", "RESTRICT"),
        ("timetable_entries_backup", "fk_entries_backup_subject_tenant", "subject_id", "subjects", "SET NULL"),
        ("timetable_entries_backup", "fk_entries_backup_room_tenant", "room_id", "rooms", "SET NULL"),
        ("timetable_entries_backup", "fk_entries_backup_slot_tenant", "time_slot_id", "time_slots", "RESTRICT"),
    ]
    for child, name, parent_id, parent, on_delete in composite_fks:
        nullable_parent_id = parent_id in {"dispatch_id", "subject_id", "room_id"}
        delete_clause = on_delete
        if on_delete == "SET NULL" and nullable_parent_id:
            delete_clause = f"SET NULL ({parent_id})"
        op.execute(f"ALTER TABLE public.{child} DROP CONSTRAINT IF EXISTS {name}")
        op.execute(
            f"ALTER TABLE public.{child} ADD CONSTRAINT {name} "
            f"FOREIGN KEY (institution_id, {parent_id}) "
            f"REFERENCES public.{parent} (institution_id, id) ON DELETE {delete_clause}"
        )

    # A non-login owner can cross the users RLS policy only for account lookup.
    # It has no write access, and the application role cannot SET ROLE to it.
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_auth_lookup') THEN
                CREATE ROLE timetable_auth_lookup NOLOGIN NOSUPERUSER NOCREATEDB
                    NOCREATEROLE NOBYPASSRLS NOINHERIT;
            END IF;
        END $$
        """
    )
    op.execute("ALTER ROLE timetable_auth_lookup NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT")
    op.execute("GRANT USAGE ON SCHEMA public TO timetable_auth_lookup")
    op.execute(
        "GRANT SELECT (id, institution_id, email, password_hash, role, is_active) "
        "ON public.users TO timetable_auth_lookup"
    )
    op.execute("DROP POLICY IF EXISTS user_auth_lookup_policy ON public.users")
    op.execute(
        "CREATE POLICY user_auth_lookup_policy ON public.users FOR SELECT "
        "TO timetable_auth_lookup USING (is_active IS TRUE)"
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.resolve_login_user(p_email text)
        RETURNS TABLE (
            id integer,
            institution_id integer,
            email varchar,
            password_hash varchar,
            role varchar,
            is_active boolean
        )
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
            SELECT u.id, u.institution_id, u.email, u.password_hash, u.role, u.is_active
            FROM public.users AS u
            WHERE pg_catalog.lower(u.email) = pg_catalog.lower(p_email)
              AND u.is_active IS TRUE
            ORDER BY u.institution_id, u.id
            LIMIT 2
        $function$
        """
    )
    op.execute(
        "ALTER FUNCTION public.resolve_login_user(text) OWNER TO timetable_auth_lookup"
    )
    op.execute("REVOKE ALL ON FUNCTION public.resolve_login_user(text) FROM PUBLIC")
    op.execute("REVOKE ALL ON FUNCTION public.resolve_login_user(text) FROM timetable_auth_lookup")
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.resolve_login_user(text) TO timetable_app"
    )


def downgrade() -> None:
    raise RuntimeError(
        "Phase 1D is intentionally irreversible. Restore a verified isolated backup "
        "to a new database and validate it before any separately approved connection switch."
    )
