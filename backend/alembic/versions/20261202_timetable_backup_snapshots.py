"""Preserve version snapshots and solver lineage in timetable archives.

Revision ID: 20261202_backup_snapshots
Revises: 20261202_tslot_coord_uq
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "20261202_backup_snapshots"
down_revision: Union[str, Sequence[str], None] = "20261202_tslot_coord_uq"
branch_labels = None
depends_on = None


def _json_type():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("timetable_versions_backup", sa.Column("solver_run_id", sa.Integer(), nullable=True))
    op.add_column("timetable_versions_backup", sa.Column("period_config_snapshot", _json_type(), nullable=True))
    op.add_column("timetable_versions_backup", sa.Column("constraint_config_snapshot", _json_type(), nullable=True))
    op.add_column("timetable_versions_backup", sa.Column("session_contract_snapshot", _json_type(), nullable=True))


def downgrade() -> None:
    # Refuse to discard the newly retained immutable history during downgrade.
    bind = op.get_bind()
    populated = bind.execute(sa.text("""
        SELECT id FROM timetable_versions_backup
        WHERE solver_run_id IS NOT NULL
           OR period_config_snapshot IS NOT NULL
           OR constraint_config_snapshot IS NOT NULL
           OR session_contract_snapshot IS NOT NULL
        ORDER BY id LIMIT 10
    """)).scalars().all()
    if populated:
        raise RuntimeError(
            "Cannot downgrade archive snapshot preservation while backups contain "
            f"solver lineage or immutable snapshots; first backup IDs: {populated}"
        )
    op.drop_column("timetable_versions_backup", "session_contract_snapshot")
    op.drop_column("timetable_versions_backup", "constraint_config_snapshot")
    op.drop_column("timetable_versions_backup", "period_config_snapshot")
    op.drop_column("timetable_versions_backup", "solver_run_id")
