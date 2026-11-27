"""Add composite/covering indexes for solver hot-path queries.

Revision ID: 20261126_solver_hot_path_indexes
Revises: 20261125_reconciler_hardening
Create Date: 2026-11-26 22:55:00.000000
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261126_solver_hot_path_indexes"
down_revision: Union[str, Sequence[str], None] = "20261125_reconciler_hardening"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_section_subjects_inst_sec_covering
        ON section_subjects (institution_id, section_id)
        INCLUDE (
            subject_id,
            lecture_slots_needed,
            tutorial_slots_needed,
            lab_slots_needed,
            lecture_faculty_id,
            tutorial_faculty_id,
            lab_lead_faculty_id
        );
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_timetable_entries_inst_ver_sec_slot
        ON timetable_entries (institution_id, timetable_version_id, section_id, time_slot_id);
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_constraint_definitions_inst_active
        ON constraint_definitions (institution_id, is_active);
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_constraint_definitions_inst_active;")
    op.execute("DROP INDEX IF EXISTS ix_timetable_entries_inst_ver_sec_slot;")
    op.execute("DROP INDEX IF EXISTS ix_section_subjects_inst_sec_covering;")
