"""Bind persisted time slots to academic-year calendar shifts.

Revision ID: 20261130_time_slot_scope
Revises: 20261130_source_revision
"""
from typing import Sequence, Union

from alembic import op

revision: str = "20261130_time_slot_scope"
down_revision: Union[str, Sequence[str], None] = "20261130_source_revision"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE time_slots ADD COLUMN IF NOT EXISTS academic_year_id INTEGER NULL")
    op.execute("ALTER TABLE time_slots ADD COLUMN IF NOT EXISTS shift_code VARCHAR(20) NOT NULL DEFAULT 'REGULAR'")
    op.execute("ALTER TABLE time_slots DROP CONSTRAINT IF EXISTS uq_time_slots_tenant_scope")
    op.execute("ALTER TABLE time_slots DROP CONSTRAINT IF EXISTS chk_time_slots_year_shift_code")
    op.execute("ALTER TABLE time_slots ADD CONSTRAINT chk_time_slots_year_shift_code CHECK (academic_year_id IS NULL OR length(trim(shift_code)) > 0)")
    # The legacy uniqueness object was created as an index in some deployed
    # schemas, not a table constraint; drop either form before creating the
    # global-row partial index with the same name.
    op.execute("DROP INDEX IF EXISTS uq_time_slots_tenant_scope")
    op.execute("""
        ALTER TABLE time_slots
        ADD CONSTRAINT fk_time_slots_year_tenant
        FOREIGN KEY (institution_id, academic_year_id)
        REFERENCES academic_years (institution_id, id) ON DELETE CASCADE
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_time_slots_tenant_scope
        ON time_slots (institution_id, day, period)
        WHERE academic_year_id IS NULL AND period IS NOT NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_time_slots_year_shift_coordinate
        ON time_slots (institution_id, academic_year_id, shift_code, day, period, start_time, end_time)
        WHERE academic_year_id IS NOT NULL AND period IS NOT NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_time_slots_year_shift_break_interval
        ON time_slots (institution_id, academic_year_id, shift_code, day, start_time, end_time)
        WHERE academic_year_id IS NOT NULL AND period IS NULL
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_time_slots_tenant_year_shift ON time_slots (institution_id, academic_year_id, shift_code)")


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM time_slots WHERE academic_year_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot downgrade year/shift-scoped timetable slots while scoped rows exist';
            END IF;
        END $$
    """)
    op.execute("DROP INDEX IF EXISTS ix_time_slots_tenant_year_shift")
    op.execute("DROP INDEX IF EXISTS uq_time_slots_year_shift_break_interval")
    op.execute("DROP INDEX IF EXISTS uq_time_slots_year_shift_coordinate")
    op.execute("DROP INDEX IF EXISTS uq_time_slots_tenant_scope")
    op.execute("ALTER TABLE time_slots DROP CONSTRAINT IF EXISTS fk_time_slots_year_tenant")
    op.execute("ALTER TABLE time_slots DROP CONSTRAINT IF EXISTS chk_time_slots_year_shift_code")
    op.execute("ALTER TABLE time_slots DROP COLUMN IF EXISTS shift_code")
    op.execute("ALTER TABLE time_slots DROP COLUMN IF EXISTS academic_year_id")
    op.execute("ALTER TABLE time_slots ADD CONSTRAINT uq_time_slots_tenant_scope UNIQUE (institution_id, day, period)")
