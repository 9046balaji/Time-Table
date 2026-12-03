"""Enforce the API's section-subject slot-demand bounds in the database.

Revision ID: 20261202_section_demand_bounds
Revises: 20261202_faculty_preferences
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "20261202_section_demand_bounds"
down_revision: Union[str, Sequence[str], None] = "20261202_faculty_preferences"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_BOUNDS = (
    ("lecture_slots_needed", "ck_section_subject_lecture_slots_bounds"),
    ("tutorial_slots_needed", "ck_section_subject_tutorial_slots_bounds"),
    ("lab_slots_needed", "ck_section_subject_lab_slots_bounds"),
)


def _bounds_expression(column: str) -> str:
    return f"{column} BETWEEN 0 AND 48 AND {column} = CAST({column} AS INTEGER)"


def upgrade() -> None:
    # Never repair or clamp academic demand implicitly. Fail before DDL and
    # report a bounded set of row IDs so operators can reconcile source data.
    invalid_predicates = " OR ".join(
        f"NOT ({_bounds_expression(column)})" for column, _name in _BOUNDS
    )
    invalid_rows = op.get_bind().execute(sa.text(f"""
        SELECT id, lecture_slots_needed, tutorial_slots_needed, lab_slots_needed
        FROM section_subjects
        WHERE {invalid_predicates}
        ORDER BY id
        LIMIT 10
    """)).mappings().all()
    if invalid_rows:
        sample = [dict(row) for row in invalid_rows]
        raise RuntimeError(
            "Cannot add section-subject demand bounds: existing rows have values "
            "outside 0..48. Reconcile these persisted values from approved source "
            f"data before retrying; first rows: {sample}"
        )

    for column, name in _BOUNDS:
        op.create_check_constraint(name, "section_subjects", _bounds_expression(column))


def downgrade() -> None:
    for _column, name in reversed(_BOUNDS):
        op.drop_constraint(name, "section_subjects", type_="check")
