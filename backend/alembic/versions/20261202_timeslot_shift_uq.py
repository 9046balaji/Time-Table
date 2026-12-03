"""Scope institution-wide teaching-slot uniqueness by shift.

Revision ID: 20261202_timeslot_shift_uq
Revises: 20261201_cal_delete_guard
"""
from typing import Sequence, Union

from alembic import op


revision: str = "20261202_timeslot_shift_uq"
down_revision: Union[str, Sequence[str], None] = "20261201_cal_delete_guard"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A NULL academic_year_id denotes a tenant-wide default calendar, but
    # separate shifts may reuse the same day/period coordinate. Existing rows
    # remain valid because the former index already prevented coordinate
    # duplicates across the whole institution.
    op.execute("DROP INDEX IF EXISTS uq_time_slots_tenant_scope")
    op.execute("""
        CREATE UNIQUE INDEX uq_time_slots_tenant_scope
        ON time_slots (institution_id, shift_code, day, period)
        WHERE academic_year_id IS NULL AND period IS NOT NULL
    """)


def downgrade() -> None:
    # Restore the old tenant-wide uniqueness only when no newly valid
    # cross-shift coordinates depend on the revised behavior.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM time_slots
                WHERE academic_year_id IS NULL AND period IS NOT NULL
                GROUP BY institution_id, day, period
                HAVING COUNT(*) > 1
            ) THEN
                RAISE EXCEPTION 'Cannot downgrade while institution-wide calendars reuse coordinates across shifts';
            END IF;
        END $$
    """)
    op.execute("DROP INDEX IF EXISTS uq_time_slots_tenant_scope")
    op.execute("""
        CREATE UNIQUE INDEX uq_time_slots_tenant_scope
        ON time_slots (institution_id, day, period)
        WHERE academic_year_id IS NULL AND period IS NOT NULL
    """)
