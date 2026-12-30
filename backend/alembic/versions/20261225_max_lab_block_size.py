"""Add optional max_lab_block_size column to academic_regulations.

Distinguishes approved default practical duration (`default_lab_block_size`)
from approved maximum practical duration (`max_lab_block_size`). Nullable for
backward compatibility with historical regulations (NULL means max equals default).

Revision ID: 20261225_max_lab_block_size
Revises: 20261225_inst_lifecycle_fn
"""

import sqlalchemy as sa
from alembic import op


revision = "20261225_max_lab_block_size"
down_revision = "20261225_inst_lifecycle_fn"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "academic_regulations",
        sa.Column("max_lab_block_size", sa.Integer(), nullable=True),
    )
    op.create_check_constraint(
        "ck_academic_regulations_max_lab_block_size_range",
        "academic_regulations",
        "max_lab_block_size IS NULL OR (max_lab_block_size >= 1 AND max_lab_block_size <= 12)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_academic_regulations_max_lab_block_size_range",
        "academic_regulations",
        type_="check",
    )
    op.drop_column("academic_regulations", "max_lab_block_size")
