"""Add tenant-scoped scheduled analytics reports."""

from typing import Sequence, Union

from alembic import op


revision: str = "20261129_report_sched"
down_revision: Union[str, Sequence[str], None] = "20261129_analytics_audit_ledger"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE analytics_report_schedules (
            id SERIAL PRIMARY KEY,
            institution_id INTEGER NOT NULL REFERENCES institutions(id) ON DELETE RESTRICT,
            version_id INTEGER NULL,
            follow_current_version BOOLEAN NOT NULL DEFAULT FALSE,
            frequency VARCHAR(12) NOT NULL CHECK (frequency IN ('weekly', 'monthly')),
            day_of_week SMALLINT NULL,
            day_of_month SMALLINT NULL,
            local_time TIME WITHOUT TIME ZONE NOT NULL,
            timezone VARCHAR(64) NOT NULL,
            recipient_user_ids JSONB NOT NULL,
            channel VARCHAR(16) NOT NULL DEFAULT 'EMAIL' CHECK (channel = 'EMAIL'),
            status VARCHAR(16) NOT NULL DEFAULT 'PAUSED'
                CHECK (status IN ('PAUSED', 'ACTIVE', 'DELETED')),
            consent_confirmed_at TIMESTAMPTZ NULL,
            consent_confirmed_by_user_id INTEGER NULL,
            created_by_user_id INTEGER NOT NULL,
            schedule_revision INTEGER NOT NULL DEFAULT 1 CHECK (schedule_revision > 0),
            next_run_at TIMESTAMPTZ NULL,
            last_period_key VARCHAR(96) NULL,
            last_delivery_status VARCHAR(24) NULL,
            last_failure_code VARCHAR(64) NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_analytics_report_schedules_inst_id UNIQUE (institution_id, id),
            CONSTRAINT fk_analytics_report_schedules_version_tenant
                FOREIGN KEY (institution_id, version_id)
                REFERENCES timetable_versions(institution_id, id) ON DELETE RESTRICT,
            CONSTRAINT ck_analytics_report_schedules_recurrence CHECK (
                (frequency = 'weekly' AND day_of_week BETWEEN 0 AND 6 AND day_of_month IS NULL)
                OR (frequency = 'monthly' AND day_of_month BETWEEN 1 AND 28 AND day_of_week IS NULL)
            ),
            CONSTRAINT ck_analytics_report_schedules_version_scope CHECK (
                (follow_current_version IS TRUE AND version_id IS NULL)
                OR (follow_current_version IS FALSE AND version_id IS NOT NULL)
            )
        )
    """)
    op.execute("CREATE INDEX ix_analytics_report_schedules_institution ON analytics_report_schedules(institution_id)")
    op.execute("""
        CREATE INDEX ix_analytics_report_schedules_due
            ON analytics_report_schedules(status, next_run_at)
            WHERE status = 'ACTIVE'
    """)
    op.execute("ALTER TABLE analytics_report_schedules ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE analytics_report_schedules FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY tenant_isolation_policy ON analytics_report_schedules
            USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
            WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
    """)

    op.execute("""
        CREATE TABLE analytics_report_deliveries (
            id SERIAL PRIMARY KEY,
            institution_id INTEGER NOT NULL REFERENCES institutions(id) ON DELETE RESTRICT,
            schedule_id INTEGER NOT NULL,
            timetable_version_id INTEGER NULL,
            audit_run_id INTEGER NULL,
            period_key VARCHAR(96) NOT NULL,
            status VARCHAR(24) NOT NULL DEFAULT 'PENDING'
                CHECK (status IN ('PENDING', 'SENDING', 'SENT', 'PARTIAL', 'FAILED', 'SKIPPED', 'UNKNOWN')),
            recipient_count INTEGER NOT NULL DEFAULT 0 CHECK (recipient_count >= 0),
            delivered_count INTEGER NOT NULL DEFAULT 0 CHECK (delivered_count >= 0),
            failed_count INTEGER NOT NULL DEFAULT 0 CHECK (failed_count >= 0),
            attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
            payload_sha256 VARCHAR(64) NULL,
            failure_code VARCHAR(64) NULL,
            notification_dispatch_id INTEGER NULL,
            claimed_at TIMESTAMPTZ NULL,
            completed_at TIMESTAMPTZ NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_analytics_report_deliveries_period
                UNIQUE (institution_id, schedule_id, period_key),
            CONSTRAINT uq_analytics_report_deliveries_inst_id UNIQUE (institution_id, id),
            CONSTRAINT fk_analytics_report_deliveries_schedule_tenant
                FOREIGN KEY (institution_id, schedule_id)
                REFERENCES analytics_report_schedules(institution_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_analytics_report_deliveries_version_tenant
                FOREIGN KEY (institution_id, timetable_version_id)
                REFERENCES timetable_versions(institution_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_analytics_report_deliveries_audit_tenant
                FOREIGN KEY (institution_id, audit_run_id)
                REFERENCES analytics_audit_runs(institution_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_analytics_report_deliveries_dispatch_tenant
                FOREIGN KEY (institution_id, notification_dispatch_id)
                REFERENCES notification_dispatches(institution_id, id) ON DELETE RESTRICT
        )
    """)
    op.execute("CREATE INDEX ix_analytics_report_deliveries_schedule ON analytics_report_deliveries(institution_id, schedule_id, created_at)")
    op.execute("CREATE INDEX ix_analytics_report_deliveries_due ON analytics_report_deliveries(status, claimed_at) WHERE status IN ('PENDING', 'SENDING')")
    op.execute("ALTER TABLE analytics_report_deliveries ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE analytics_report_deliveries FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY tenant_isolation_policy ON analytics_report_deliveries
            USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
            WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
    """)
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_app') THEN
                GRANT SELECT, INSERT, UPDATE ON analytics_report_schedules TO timetable_app;
                GRANT USAGE, SELECT ON SEQUENCE analytics_report_schedules_id_seq TO timetable_app;
                GRANT SELECT, INSERT, UPDATE ON analytics_report_deliveries TO timetable_app;
                GRANT USAGE, SELECT ON SEQUENCE analytics_report_deliveries_id_seq TO timetable_app;
            END IF;
        END $$
    """)
    # Narrow SECURITY DEFINER enumerator: the Beat poller learns only which
    # tenant IDs have due work; schedule and recipient rows remain FORCE-RLS.
    op.execute("""
        CREATE FUNCTION poll_due_analytics_report_tenants()
        RETURNS TABLE(institution_id INTEGER)
        LANGUAGE SQL
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        SET row_security = off
        AS $$
            SELECT DISTINCT due.institution_id FROM (
                SELECT s.institution_id
                FROM public.analytics_report_schedules AS s
                WHERE s.status = 'ACTIVE' AND s.next_run_at <= NOW()
                UNION ALL
                SELECT d.institution_id
                FROM public.analytics_report_deliveries AS d
                WHERE d.status = 'SENDING' AND d.claimed_at < NOW() - INTERVAL '15 minutes'
                UNION ALL
                SELECT d.institution_id
                FROM public.analytics_report_deliveries AS d
                WHERE d.status = 'PENDING' AND (d.claimed_at IS NULL OR d.claimed_at < NOW() - INTERVAL '2 minutes')
            ) AS due
            ORDER BY due.institution_id
            LIMIT 500
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION poll_due_analytics_report_tenants() FROM PUBLIC")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_app') THEN
                GRANT EXECUTE ON FUNCTION poll_due_analytics_report_tenants() TO timetable_app;
            END IF;
        END $$
    """)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS poll_due_analytics_report_tenants()")
    op.execute("DROP TABLE IF EXISTS analytics_report_deliveries")
    op.execute("DROP TABLE IF EXISTS analytics_report_schedules")
