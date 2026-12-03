"""Enforce one teaching slot per year, shift, day and period coordinate.

Revision ID: 20261202_tslot_coord_uq
Revises: 20261202_faculty_competencies
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261202_tslot_coord_uq"
down_revision: Union[str, Sequence[str], None] = "20261202_faculty_competencies"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    duplicate_coordinates = op.get_bind().execute(sa.text("""
        SELECT institution_id, academic_year_id, shift_code, day, period,
               array_agg(id ORDER BY id) AS row_ids
        FROM time_slots
        WHERE academic_year_id IS NOT NULL AND period IS NOT NULL
        GROUP BY institution_id, academic_year_id, shift_code, day, period
        HAVING count(*) > 1
        ORDER BY institution_id, academic_year_id, shift_code, day, period
        LIMIT 10
    """)).mappings().all()
    if duplicate_coordinates:
        raise RuntimeError(
            "Cannot enforce unique academic-year timetable coordinates: existing "
            "time slots share institution/year/shift/day/period. Reconcile these "
            "rows against the approved calendar before retrying; first groups: "
            f"{[dict(row) for row in duplicate_coordinates]}"
        )

    op.drop_index("uq_time_slots_year_shift_coordinate", table_name="time_slots")
    op.create_index(
        "uq_time_slots_year_shift_coordinate",
        "time_slots",
        ["institution_id", "academic_year_id", "shift_code", "day", "period"],
        unique=True,
        postgresql_where=sa.text("academic_year_id IS NOT NULL AND period IS NOT NULL"),
        sqlite_where=sa.text("academic_year_id IS NOT NULL AND period IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_time_slots_year_shift_coordinate", table_name="time_slots")
    op.create_index(
        "uq_time_slots_year_shift_coordinate",
        "time_slots",
        ["institution_id", "academic_year_id", "shift_code", "day", "period", "start_time", "end_time"],
        unique=True,
        postgresql_where=sa.text("academic_year_id IS NOT NULL AND period IS NOT NULL"),
        sqlite_where=sa.text("academic_year_id IS NOT NULL AND period IS NOT NULL"),
    )
