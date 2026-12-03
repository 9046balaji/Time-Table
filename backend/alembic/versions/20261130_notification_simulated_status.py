"""Record simulated notification attempts without claiming delivery.

Revision ID: 20261130_notify_status
Revises: 20261130_time_slot_scope
"""
from typing import Sequence, Union

from alembic import op

revision: str = "20261130_notify_status"
down_revision: Union[str, Sequence[str], None] = "20261130_time_slot_scope"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Some supported installations create the enum from ORM metadata before
    # Alembic, while an empty migration-only schema may not have it yet.
    op.execute("""
        DO $$
        BEGIN
            IF to_regtype('notificationstatus') IS NULL THEN
                CREATE TYPE notificationstatus AS ENUM (
                    'PENDING', 'DELIVERED', 'FAILED', 'ACKNOWLEDGED'
                );
            END IF;
        END $$
    """)
    op.execute("ALTER TYPE notificationstatus ADD VALUE IF NOT EXISTS 'SIMULATED'")


def downgrade() -> None:
    # Removing an enum value safely requires rebuilding the type and rewriting
    # all referencing rows. Retain it during downgrade so audit history stays valid.
    pass
