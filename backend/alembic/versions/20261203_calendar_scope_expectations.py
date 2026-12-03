"""Persist explicit expected weekdays and period coordinates per calendar shift.

Revision ID: 20261203_calendar_scope
Revises: 20261203_notif_retention_intent
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "20261203_calendar_scope"
down_revision: Union[str, Sequence[str], None] = "20261203_notif_retention_intent"
branch_labels = None
depends_on = None


def _json_type():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("calendar_shifts")}
    if "expected_working_days" not in columns:
        op.add_column(
            "calendar_shifts",
            sa.Column("expected_working_days", _json_type(), nullable=True),
        )
    if "expected_periods_by_day" not in columns:
        op.add_column(
            "calendar_shifts",
            sa.Column("expected_periods_by_day", _json_type(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("calendar_shifts")}
    manifest_columns = {
        name for name in ("expected_working_days", "expected_periods_by_day") if name in columns
    }
    if manifest_columns:
        populated = bind.execute(sa.text(
            "SELECT id FROM calendar_shifts WHERE "
            + " OR ".join(f"{name} IS NOT NULL" for name in sorted(manifest_columns))
            + " ORDER BY id LIMIT 10"
        )).scalars().all()
        if populated:
            raise RuntimeError(
                "Cannot downgrade calendar scope expectations while shift rows contain manifests; "
                f"first shift IDs: {populated}"
            )
    if "expected_periods_by_day" in manifest_columns:
        op.drop_column("calendar_shifts", "expected_periods_by_day")
    if "expected_working_days" in manifest_columns:
        op.drop_column("calendar_shifts", "expected_working_days")
