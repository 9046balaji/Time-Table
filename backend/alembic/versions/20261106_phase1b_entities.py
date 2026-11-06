"""Phase 1B: Tenant Scoping Across All 28 Existing Entities.

Revision ID: 20261106_phase1b_entities
Revises: 20261106_phase1a_core
Create Date: 2026-11-06
"""
from alembic import op

revision = "20261106_phase1b_entities"
down_revision = "20261106_phase1a_core"
branch_labels = None
depends_on = None

EXISTING_TABLES = [
    "departments", "branches", "academic_years", "rooms", "faculty", "subjects",
    "sections", "section_subjects", "time_slots", "institutional_slot_locks",
    "combined_cohorts", "timetable_versions", "timetable_entries",
    "timetable_entry_faculty", "venue_staff_assignments",
    "block_transit_costs", "solver_runs", "clash_reports", "audit_logs",
    "system_settings", "agent_actions", "agent_decisions", "agent_events",
    "agent_runs", "agent_sessions", "approval_requests", "notification_dispatches",
    "notification_recipients"
]


def upgrade():
    # 1. Add institution_id and backfill VFSTR (Tenant 1)
    for tbl in EXISTING_TABLES:
        op.execute(f"""
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns 
                    WHERE table_name = '{tbl}' AND column_name = 'institution_id'
                ) THEN
                    ALTER TABLE {tbl} ADD COLUMN institution_id INTEGER REFERENCES institutions(id) ON DELETE RESTRICT;
                    UPDATE {tbl} SET institution_id = 1 WHERE institution_id IS NULL;
                    ALTER TABLE {tbl} ALTER COLUMN institution_id SET NOT NULL;
                    CREATE INDEX IF NOT EXISTS idx_{tbl}_institution_id ON {tbl} (institution_id);
                END IF;
            END $$;
        """)

    # 2. Replace Global Uniques with Composite Tenant-Scoped Uniques
    unique_migrations = [
        ("departments", "uq_departments_code", "ix_departments_code", "(institution_id, upper(code))"),
        ("branches", "uq_branch_code_normalized", None, "(institution_id, upper(code))"),
        ("academic_years", "uq_academic_period", None, "(institution_id, year, semester)"),
        ("rooms", "uq_rooms_code", "ix_rooms_code", "(institution_id, upper(code))"),
        ("faculty", "uq_faculty_employee_id", "ix_faculty_employee_id", "(institution_id, employee_id)"),
        ("subjects", "uq_subjects_code", "ix_subjects_code", "(institution_id, code)"),
        ("time_slots", "uq_time_slots_day_period", None, "(institution_id, day, period)"),
        ("sections", "uq_section_branch_year_label", None, "(institution_id, branch_id, year_level, label, academic_year_id)"),
        ("sections", "uq_sections_label", None, None),  # drop legacy if exists
        ("combined_cohorts", "uq_combined_cohorts_code", None, "(institution_id, code)"),
        ("system_settings", "uq_system_settings_key", None, "(institution_id, key)"),
    ]

    for tbl, constraint_name, idx_name, cols in unique_migrations:
        if constraint_name:
            op.execute(f"ALTER TABLE {tbl} DROP CONSTRAINT IF EXISTS {constraint_name}")
        if idx_name:
            op.execute(f"DROP INDEX IF EXISTS {idx_name}")
        if cols:
            op.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS uq_{tbl}_tenant_scope ON {tbl} {cols}")

    # Partial unique index for active timetable version per institution and academic year
    op.execute("DROP INDEX IF EXISTS uq_active_version_per_year")
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_active_version_per_institution_year 
        ON timetable_versions (institution_id, academic_year_id) 
        WHERE is_current = true
    """)

    # 3. Add (institution_id, id) unique constraints to enable composite foreign keys
    parent_entities = [
        "departments", "branches", "academic_years", "rooms",
        "faculty", "subjects", "sections", "time_slots", 
        "timetable_versions", "timetable_entries", "agent_sessions", "elective_baskets"
    ]
    for parent in parent_entities:
        op.execute(f"""
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint WHERE conname = 'uq_{parent}_inst_id'
                ) THEN
                    ALTER TABLE {parent} ADD CONSTRAINT uq_{parent}_inst_id UNIQUE (institution_id, id);
                END IF;
            END $$;
        """)

    # 4. Comprehensive Composite Foreign Keys preventing cross-tenant child-parent association (P1-07)
    composite_fks = [
        ("branches", "fk_branches_dept_composite", "(institution_id, dept_id)", "departments (institution_id, id)", "RESTRICT"),
        ("faculty", "fk_faculty_dept_composite", "(institution_id, dept_id)", "departments (institution_id, id)", "RESTRICT"),
        ("rooms", "fk_rooms_dept_composite", "(institution_id, dept_id)", "departments (institution_id, id)", "RESTRICT"),
        ("subjects", "fk_subjects_dept_composite", "(institution_id, dept_id)", "departments (institution_id, id)", "RESTRICT"),
        ("sections", "fk_sections_branch_composite", "(institution_id, branch_id)", "branches (institution_id, id)", "RESTRICT"),
        ("sections", "fk_sections_academic_year_composite", "(institution_id, academic_year_id)", "academic_years (institution_id, id)", "RESTRICT"),
        ("section_subjects", "fk_sec_sub_section_composite", "(institution_id, section_id)", "sections (institution_id, id)", "CASCADE"),
        ("section_subjects", "fk_sec_sub_subject_composite", "(institution_id, subject_id)", "subjects (institution_id, id)", "CASCADE"),
        ("section_subjects", "fk_sec_sub_lecfac_composite", "(institution_id, lecture_faculty_id)", "faculty (institution_id, id)", "SET NULL"),
        ("section_subjects", "fk_sec_sub_tutfac_composite", "(institution_id, tutorial_faculty_id)", "faculty (institution_id, id)", "SET NULL"),
        ("section_subjects", "fk_sec_sub_labfac_composite", "(institution_id, lab_lead_faculty_id)", "faculty (institution_id, id)", "SET NULL"),
        ("timetable_versions", "fk_versions_academic_year_composite", "(institution_id, academic_year_id)", "academic_years (institution_id, id)", "RESTRICT"),
        ("timetable_entries", "fk_entries_version_composite", "(institution_id, timetable_version_id)", "timetable_versions (institution_id, id)", "CASCADE"),
        ("timetable_entries", "fk_entries_section_composite", "(institution_id, section_id)", "sections (institution_id, id)", "CASCADE"),
        ("timetable_entries", "fk_entries_room_composite", "(institution_id, room_id)", "rooms (institution_id, id)", "SET NULL"),
        ("timetable_entries", "fk_entries_subject_composite", "(institution_id, subject_id)", "subjects (institution_id, id)", "RESTRICT"),
        ("timetable_entries", "fk_entries_time_slot_composite", "(institution_id, time_slot_id)", "time_slots (institution_id, id)", "RESTRICT"),
        ("timetable_entry_faculty", "fk_entry_fac_entry_composite", "(institution_id, timetable_entry_id)", "timetable_entries (institution_id, id)", "CASCADE"),
        ("timetable_entry_faculty", "fk_entry_fac_faculty_composite", "(institution_id, faculty_id)", "faculty (institution_id, id)", "CASCADE"),
        ("clash_reports", "fk_clash_version_composite", "(institution_id, timetable_version_id)", "timetable_versions (institution_id, id)", "CASCADE"),
        ("section_batches", "fk_sec_batches_section_composite", "(institution_id, section_id)", "sections (institution_id, id)", "CASCADE"),
        ("elective_baskets", "fk_elec_baskets_ay_composite", "(institution_id, academic_year_id)", "academic_years (institution_id, id)", "RESTRICT"),
        ("elective_basket_subjects", "fk_ebs_basket_composite", "(institution_id, basket_id)", "elective_baskets (institution_id, id)", "CASCADE"),
        ("elective_basket_subjects", "fk_ebs_subject_composite", "(institution_id, subject_id)", "subjects (institution_id, id)", "CASCADE"),
        ("agent_actions", "fk_agent_actions_session_composite", "(institution_id, session_id)", "agent_sessions (institution_id, id)", "CASCADE"),
        ("agent_decisions", "fk_agent_decisions_session_composite", "(institution_id, session_id)", "agent_sessions (institution_id, id)", "CASCADE"),
        ("agent_events", "fk_agent_events_session_composite", "(institution_id, session_id)", "agent_sessions (institution_id, id)", "CASCADE"),
        ("agent_runs", "fk_agent_runs_session_composite", "(institution_id, session_id)", "agent_sessions (institution_id, id)", "CASCADE"),
        ("approval_requests", "fk_approval_requests_session_composite", "(institution_id, session_id)", "agent_sessions (institution_id, id)", "CASCADE"),
    ]

    for tbl, fk_name, child_cols, parent_target, ondelete in composite_fks:
        op.execute(f"""
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint WHERE conname = '{fk_name}'
                ) THEN
                    ALTER TABLE {tbl} ADD CONSTRAINT {fk_name}
                        FOREIGN KEY {child_cols} REFERENCES {parent_target} ON DELETE {ondelete};
                END IF;
            END $$;
        """)

    # 5. Snapshot columns on timetable_versions
    op.execute("ALTER TABLE timetable_versions ADD COLUMN IF NOT EXISTS period_config_snapshot JSONB")
    op.execute("ALTER TABLE timetable_versions ADD COLUMN IF NOT EXISTS constraint_config_snapshot JSONB")

    # 6. Database Engine Trigger for Immutability of Published Snapshots (P1-11)
    op.execute("""
        CREATE OR REPLACE FUNCTION protect_published_timetable_snapshots()
        RETURNS TRIGGER AS $$
        BEGIN
            IF (OLD.is_current = true OR (OLD.period_config_snapshot IS NOT NULL AND OLD.constraint_config_snapshot IS NOT NULL)) THEN
                IF (NEW.period_config_snapshot IS DISTINCT FROM OLD.period_config_snapshot) OR
                   (NEW.constraint_config_snapshot IS DISTINCT FROM OLD.constraint_config_snapshot) THEN
                    RAISE EXCEPTION 'CANNOT_MODIFY_IMMUTABLE_SNAPSHOT: Published timetable version configuration snapshots are immutable and tamper-evident.';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_trigger WHERE tgname = 'trg_protect_timetable_snapshots'
            ) THEN
                CREATE TRIGGER trg_protect_timetable_snapshots
                    BEFORE UPDATE ON timetable_versions
                    FOR EACH ROW
                    EXECUTE FUNCTION protect_published_timetable_snapshots();
            END IF;
        END $$;
    """)


def downgrade():
    # Remove snapshot columns
    op.execute("ALTER TABLE timetable_versions DROP COLUMN IF EXISTS period_config_snapshot")
    op.execute("ALTER TABLE timetable_versions DROP COLUMN IF EXISTS constraint_config_snapshot")

    # Drop composite foreign keys
    composite_fks = [
        ("timetable_entry_faculty", "fk_entry_fac_faculty_composite"),
        ("timetable_entry_faculty", "fk_entry_fac_entry_composite"),
        ("timetable_entries", "fk_entries_version_composite"),
        ("timetable_entries", "fk_entries_section_composite"),
        ("sections", "fk_sections_academic_year_composite"),
        ("sections", "fk_sections_branch_composite"),
        ("branches", "fk_branches_dept_composite"),
    ]
    for tbl, fk_name in composite_fks:
        op.execute(f"ALTER TABLE {tbl} DROP CONSTRAINT IF EXISTS {fk_name}")

    # Drop (institution_id, id) unique constraints
    parent_entities = [
        "departments", "branches", "academic_years", "rooms",
        "faculty", "sections", "timetable_versions", "timetable_entries"
    ]
    for parent in parent_entities:
        op.execute(f"ALTER TABLE {parent} DROP CONSTRAINT IF EXISTS uq_{parent}_inst_id")

    # Drop tenant-scoped unique indexes
    tenant_indexes = [
        "departments", "branches", "academic_years", "rooms", "faculty",
        "subjects", "time_slots", "sections", "combined_cohorts", "system_settings"
    ]
    for tbl in tenant_indexes:
        op.execute(f"DROP INDEX IF EXISTS uq_{tbl}_tenant_scope")
    op.execute("DROP INDEX IF EXISTS uq_active_version_per_institution_year")

    # Drop institution_id columns
    for tbl in EXISTING_TABLES:
        op.execute(f"DROP INDEX IF EXISTS idx_{tbl}_institution_id")
        op.execute(f"ALTER TABLE {tbl} DROP COLUMN IF EXISTS institution_id CASCADE")
