"""Add immutable nullable canonical calendar/session snapshot to timetable versions.

Revision ID: 20261116_session_contract
Revises: 20261116_login_parent_grants
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20261116_session_contract"
down_revision = "20261116_login_parent_grants"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "timetable_versions",
        sa.Column("session_contract_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    # Preserve existing period/constraint snapshot protections and make the
    # canonical session sidecar write-once, including after a version is active.
    op.execute("""
        CREATE OR REPLACE FUNCTION protect_published_timetable_snapshots()
        RETURNS TRIGGER AS $$
        BEGIN
            IF OLD.is_current = true OR OLD.session_contract_snapshot IS NOT NULL THEN
                IF NEW.session_contract_snapshot IS DISTINCT FROM OLD.session_contract_snapshot THEN
                    RAISE EXCEPTION 'CANNOT_MODIFY_IMMUTABLE_SESSION_SNAPSHOT: Canonical session snapshot is write-once.';
                END IF;
            END IF;
            IF OLD.is_current = true OR
               (OLD.period_config_snapshot IS NOT NULL AND OLD.constraint_config_snapshot IS NOT NULL) THEN
                IF NEW.period_config_snapshot IS DISTINCT FROM OLD.period_config_snapshot OR
                   NEW.constraint_config_snapshot IS DISTINCT FROM OLD.constraint_config_snapshot THEN
                    RAISE EXCEPTION 'CANNOT_MODIFY_IMMUTABLE_SNAPSHOT: Published timetable version configuration snapshots are immutable and tamper-evident.';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)


def downgrade():
    op.drop_column("timetable_versions", "session_contract_snapshot")
    # Restore the prior protection function exactly; no legacy behavior change
    # remains after rolling back the nullable P04 column.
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
