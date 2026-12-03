"""Prevent academic-year deletion from cascading into calendar data.

Revision ID: 20261201_cal_delete_guard
Revises: 20261130_shift_owner
"""
from typing import Sequence, Union

from alembic import op


revision: str = "20261201_cal_delete_guard"
down_revision: Union[str, Sequence[str], None] = "20261130_shift_owner"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_REFERENCES = (
    ("calendar_shifts", "fk_calendar_shifts_year_tenant"),
    ("institution_period_config", "fk_period_config_year_tenant"),
    ("time_slots", "fk_time_slots_year_tenant"),
)


def upgrade() -> None:
    # Prior revisions introduced these composite tenant/year foreign keys with
    # CASCADE. Replace them with RESTRICT so an academic-year deletion cannot
    # silently remove calendar shifts, period rules, or persisted time slots.
    for table, constraint in _REFERENCES:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {constraint}")
    op.execute("""
        ALTER TABLE calendar_shifts
        ADD CONSTRAINT fk_calendar_shifts_year_tenant
        FOREIGN KEY (institution_id, academic_year_id)
        REFERENCES academic_years (institution_id, id) ON DELETE RESTRICT
    """)
    op.execute("""
        ALTER TABLE institution_period_config
        ADD CONSTRAINT fk_period_config_year_tenant
        FOREIGN KEY (institution_id, academic_year_id)
        REFERENCES academic_years (institution_id, id) ON DELETE RESTRICT
    """)
    op.execute("""
        ALTER TABLE time_slots
        ADD CONSTRAINT fk_time_slots_year_tenant
        FOREIGN KEY (institution_id, academic_year_id)
        REFERENCES academic_years (institution_id, id) ON DELETE RESTRICT
    """)


def downgrade() -> None:
    # Reinstating CASCADE would reintroduce the data-loss path this revision
    # closes. A downgrade must be designed as a separately reviewed migration.
    op.execute("""
        DO $$
        BEGIN
            RAISE EXCEPTION 'Refusing to restore cascading academic-year calendar deletes';
        END $$
    """)
