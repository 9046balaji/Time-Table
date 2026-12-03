"""Persist each faculty member's ordered timetable subject preferences.

Revision ID: 20261202_faculty_preferences
Revises: 20261202_calendar_pk_dedup
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "20261202_faculty_preferences"
down_revision: Union[str, Sequence[str], None] = "20261202_calendar_pk_dedup"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("faculty", sa.Column("subject_preferences", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("faculty", "subject_preferences")
