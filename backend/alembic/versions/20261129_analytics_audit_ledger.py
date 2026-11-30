"""Persist tenant-scoped analytics audit evidence."""

from typing import Sequence, Union

from alembic import op


revision: str = "20261129_analytics_audit_ledger"
down_revision: Union[str, Sequence[str], None] = "20261129_campus_timegrid"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE analytics_audit_runs (
            id SERIAL PRIMARY KEY,
            institution_id INTEGER NOT NULL REFERENCES institutions(id) ON DELETE RESTRICT,
            timetable_version_id INTEGER NOT NULL,
            audit_run_key VARCHAR(36) NOT NULL UNIQUE,
            status VARCHAR(16) NOT NULL CHECK (status IN ('complete', 'partial', 'failed')),
            checker_name VARCHAR(80) NOT NULL,
            checker_version VARCHAR(80) NOT NULL,
            policy_sha256 VARCHAR(64) NOT NULL,
            source_sha256 VARCHAR(64) NOT NULL,
            evidence_sha256 VARCHAR(64) NOT NULL,
            rule_coverage JSONB NOT NULL,
            summary JSONB NOT NULL,
            started_at TIMESTAMPTZ NOT NULL,
            completed_at TIMESTAMPTZ NOT NULL,
            failure_reason TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_analytics_audit_runs_inst_id UNIQUE (institution_id, id),
            CONSTRAINT fk_analytics_audit_runs_version_tenant
                FOREIGN KEY (institution_id, timetable_version_id)
                REFERENCES timetable_versions(institution_id, id) ON DELETE RESTRICT
        )
    """)
    op.execute("CREATE INDEX ix_analytics_audit_runs_institution_id ON analytics_audit_runs(institution_id)")
    op.execute("""
        CREATE INDEX ix_analytics_audit_runs_version_created
            ON analytics_audit_runs(institution_id, timetable_version_id, created_at DESC)
    """)
    op.execute("ALTER TABLE analytics_audit_runs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE analytics_audit_runs FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY tenant_isolation_policy ON analytics_audit_runs
            USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
            WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION reject_analytics_audit_run_mutation() RETURNS trigger
            LANGUAGE plpgsql AS $$ BEGIN
                RAISE EXCEPTION 'analytics audit evidence is immutable';
            END $$
    """)
    op.execute("""
        CREATE TRIGGER analytics_audit_runs_immutable
            BEFORE UPDATE OR DELETE ON analytics_audit_runs
            FOR EACH ROW EXECUTE FUNCTION reject_analytics_audit_run_mutation()
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION reject_analytics_audit_run_truncate() RETURNS trigger
            LANGUAGE plpgsql AS $$ BEGIN
                RAISE EXCEPTION 'analytics audit evidence cannot be truncated';
            END $$
    """)
    op.execute("""
        CREATE TRIGGER analytics_audit_runs_no_truncate
            BEFORE TRUNCATE ON analytics_audit_runs
            FOR EACH STATEMENT EXECUTE FUNCTION reject_analytics_audit_run_truncate()
    """)
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_app') THEN
                GRANT SELECT, INSERT ON analytics_audit_runs TO timetable_app;
                GRANT USAGE, SELECT ON SEQUENCE analytics_audit_runs_id_seq TO timetable_app;
            END IF;
        END $$
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE IF EXISTS analytics_audit_runs CASCADE;
        DROP FUNCTION IF EXISTS reject_analytics_audit_run_mutation();
        DROP FUNCTION IF EXISTS reject_analytics_audit_run_truncate();
    """)
