"""Allow each academic period to define its own shifts and breaks.

Revision ID: 20261130_year_calendars
    Revises: 20261129_settings_hist
Create Date: 2026-11-30 12:00:00.000000
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261130_year_calendars"
down_revision: Union[str, Sequence[str], None] = "20261129_settings_hist"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE calendar_shifts ADD COLUMN IF NOT EXISTS academic_year_id INTEGER NULL")
    op.execute("ALTER TABLE institution_period_config ADD COLUMN IF NOT EXISTS academic_year_id INTEGER NULL")
    op.execute("ALTER TABLE calendar_shifts DROP CONSTRAINT IF EXISTS uq_calendar_shifts_tenant_code")
    op.execute("ALTER TABLE institution_period_config DROP CONSTRAINT IF EXISTS uq_period_config")
    op.execute("""
        ALTER TABLE calendar_shifts
        ADD CONSTRAINT fk_calendar_shifts_year_tenant
        FOREIGN KEY (institution_id, academic_year_id)
        REFERENCES academic_years (institution_id, id) ON DELETE CASCADE
    """)
    op.execute("""
        ALTER TABLE institution_period_config
        ADD CONSTRAINT fk_period_config_year_tenant
        FOREIGN KEY (institution_id, academic_year_id)
        REFERENCES academic_years (institution_id, id) ON DELETE CASCADE
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_calendar_shifts_global_code
        ON calendar_shifts (institution_id, code) WHERE academic_year_id IS NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_calendar_shifts_year_code
        ON calendar_shifts (institution_id, academic_year_id, code) WHERE academic_year_id IS NOT NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_period_config_global
        ON institution_period_config (institution_id, shift_id, day, period) WHERE academic_year_id IS NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_period_config_year
        ON institution_period_config (institution_id, academic_year_id, shift_id, day, period) WHERE academic_year_id IS NOT NULL
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_calendar_shifts_tenant_year ON calendar_shifts (institution_id, academic_year_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_period_config_tenant_year ON institution_period_config (institution_id, academic_year_id)")


def downgrade() -> None:
    # A downgrade would erase the academic-year dimension and can also make
    # otherwise valid year-scoped shift/period rows collide with the legacy
    # institution-wide unique keys. Refuse before changing anything so a
    # rollback cannot silently destroy timetable configuration.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM calendar_shifts WHERE academic_year_id IS NOT NULL)
               OR EXISTS (SELECT 1 FROM institution_period_config WHERE academic_year_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot downgrade year-scoped timetable calendars while academic-year calendar rows exist';
            END IF;
        END $$
    """)
    op.execute("DROP INDEX IF EXISTS uq_period_config_year")
    op.execute("DROP INDEX IF EXISTS uq_period_config_global")
    op.execute("DROP INDEX IF EXISTS uq_calendar_shifts_year_code")
    op.execute("DROP INDEX IF EXISTS uq_calendar_shifts_global_code")
    op.execute("DROP INDEX IF EXISTS ix_period_config_tenant_year")
    op.execute("DROP INDEX IF EXISTS ix_calendar_shifts_tenant_year")
    op.execute("ALTER TABLE institution_period_config DROP CONSTRAINT IF EXISTS fk_period_config_year_tenant")
    op.execute("ALTER TABLE calendar_shifts DROP CONSTRAINT IF EXISTS fk_calendar_shifts_year_tenant")
    op.execute("ALTER TABLE institution_period_config DROP COLUMN IF EXISTS academic_year_id")
    op.execute("ALTER TABLE calendar_shifts DROP COLUMN IF EXISTS academic_year_id")
    op.execute("ALTER TABLE institution_period_config ADD CONSTRAINT uq_period_config UNIQUE (institution_id, shift_id, day, period)")
    op.execute("ALTER TABLE calendar_shifts ADD CONSTRAINT uq_calendar_shifts_tenant_code UNIQUE (institution_id, code)")
