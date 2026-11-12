"""Phase 1C: PostgreSQL Row-Level Security (RLS) & Least-Privilege Role.

Revision ID: 20261106_phase1c_rls
Revises: 20261106_phase1b_entities
Create Date: 2026-11-06
"""
import os
from alembic import op

revision = "20261106_phase1c_rls"
down_revision = "20261106_phase1b_entities"
branch_labels = None
depends_on = None

ALL_35_TENANT_TABLES = [
    # 28 Existing Tables
    "departments", "branches", "academic_years", "rooms", "faculty", "subjects",
    "sections", "section_subjects", "time_slots", "institutional_slot_locks",
    "combined_cohorts", "timetable_versions", "timetable_entries",
    "timetable_entry_faculty", "venue_staff_assignments",
    "block_transit_costs", "solver_runs", "clash_reports", "audit_logs",
    "system_settings", "agent_actions", "agent_decisions", "agent_events",
    "agent_runs", "agent_sessions", "approval_requests", "notification_dispatches",
    "notification_recipients",
    # 7 New Multi-Tenant Tables
    "users", "institution_period_config", "institution_constraint_config",
    "institutional_mandatory_sessions", "elective_baskets", "elective_basket_subjects",
    "section_batches"
]


def upgrade():
    # 1. Establish least-privilege non-superuser role (NOSUPERUSER, NOBYPASSRLS)
    # Never commit or hardcode credentials in migration files.
    # Password is read from environment if available; otherwise role is provisioned securely.
    app_pwd = os.getenv("TIMETABLE_APP_PASSWORD")
    if app_pwd:
        escaped_pwd = app_pwd.replace("'", "''")
        op.execute(f"""
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'timetable_app') THEN
                    CREATE ROLE timetable_app WITH LOGIN PASSWORD '{escaped_pwd}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
                ELSE
                    ALTER ROLE timetable_app WITH PASSWORD '{escaped_pwd}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
                END IF;
            END $$;
        """)
    else:
        op.execute("""
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'timetable_app') THEN
                    CREATE ROLE timetable_app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
                END IF;
            END $$;
        """)

    op.execute("GRANT USAGE ON SCHEMA public TO timetable_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO timetable_app")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO timetable_app")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO timetable_app")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO timetable_app")

    # 2. Authentication Resolution Security-Definer Function (P1-10)
    # Allows safe credential resolution for unauthenticated logins without RLS bypass
    op.execute("""
        CREATE OR REPLACE FUNCTION resolve_login_user(p_email text)
        RETURNS TABLE (
            id integer,
            institution_id integer,
            email varchar,
            password_hash varchar,
            role varchar,
            is_active boolean
        ) SECURITY DEFINER AS $$
        BEGIN
            RETURN QUERY
            SELECT u.id, u.institution_id, u.email, u.password_hash, u.role, u.is_active
            FROM users u
            WHERE lower(u.email) = lower(p_email) AND u.is_active = true
            LIMIT 1;
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("REVOKE ALL ON FUNCTION resolve_login_user(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION resolve_login_user(text) TO timetable_app")

    # 3. Enforce Row-Level Security & Standardized Tenant Isolation Policy
    for tbl in ALL_35_TENANT_TABLES:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {tbl}")
        op.execute(f"""
            CREATE POLICY tenant_isolation_policy ON {tbl}
                FOR ALL
                USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
                WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
        """)


def downgrade():
    op.execute("DROP FUNCTION IF EXISTS resolve_login_user(text)")
    for tbl in ALL_35_TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {tbl}")
        op.execute(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY")
