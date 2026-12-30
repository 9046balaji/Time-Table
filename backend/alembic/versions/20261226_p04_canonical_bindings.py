"""Add canonical P04 calendar binding and source component provenance columns.

Addresses NEW-48 / UE-08 without fabricating academic dates or mutating
immutable historical/published/superseded versions:
- Adds nullable ``calendar_id`` and ``calendar_version`` to ``timetable_versions``
  (legacy rows remain NULL until created through the P04 bridge).
- Adds nullable ``source_section_subject_id`` to ``timetable_entries`` (tenant-safe
  FK to ``section_subjects(id)`` ON DELETE SET NULL) and backfills only mutable,
  unapproved MANUAL draft versions where a single ``section_subjects`` row matches
  ``(institution_id, section_id, subject_id)``.

Revision ID: 20261226_p04_bindings
Revises: 20261226_inst_auth_export_fk
"""

from alembic import op
import sqlalchemy as sa


revision = "20261226_p04_bindings"
down_revision = "20261226_inst_auth_export_fk"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("timetable_versions") as batch_op:
        batch_op.add_column(sa.Column("calendar_id", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("calendar_version", sa.Integer(), nullable=True))

    with op.batch_alter_table("timetable_entries") as batch_op:
        batch_op.add_column(sa.Column("source_section_subject_id", sa.Integer(), nullable=True))
        batch_op.create_index(
            "ix_timetable_entries_source_section_subject_id",
            ["source_section_subject_id"],
        )
        batch_op.create_foreign_key(
            "fk_tt_entries_source_ss",
            "section_subjects",
            ["source_section_subject_id"],
            ["id"],
            ondelete="SET NULL",
        )

    bind = op.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")

    # Never fabricate legacy calendar IDs/versions or mutate historical/published/
    # superseded versions (matches TimetableVersion docstring: legacy versions
    # remain NULL until explicitly created through the P04 bridge).
    # For timetable_entries.source_section_subject_id, backfill ONLY mutable
    # unapproved MANUAL draft versions (not current, no solver run, no frozen
    # snapshots) where exactly one section_subjects row matches the tuple.
    if dialect == "postgresql":
        op.execute(
            """
            WITH unique_ss AS (
                SELECT institution_id, section_id, subject_id, MIN(id) AS ss_id
                  FROM section_subjects
                 GROUP BY institution_id, section_id, subject_id
                HAVING COUNT(*) = 1
            )
            UPDATE timetable_entries te
               SET source_section_subject_id = us.ss_id
              FROM unique_ss us, timetable_versions tv
             WHERE te.source_section_subject_id IS NULL
               AND te.subject_id IS NOT NULL
               AND tv.id = te.timetable_version_id
               AND COALESCE(tv.is_current, false) = false
               AND tv.session_contract_snapshot IS NULL
               AND tv.period_config_snapshot IS NULL
               AND tv.constraint_config_snapshot IS NULL
               AND tv.solver_run_id IS NULL
               AND UPPER(COALESCE(tv.source, 'MANUAL')) = 'MANUAL'
               AND us.institution_id = te.institution_id
               AND us.section_id = te.section_id
               AND us.subject_id = te.subject_id
            """
        )


def downgrade() -> None:
    with op.batch_alter_table("timetable_entries") as batch_op:
        batch_op.drop_constraint("fk_tt_entries_source_ss", type_="foreignkey")
        batch_op.drop_index("ix_timetable_entries_source_section_subject_id")
        batch_op.drop_column("source_section_subject_id")

    with op.batch_alter_table("timetable_versions") as batch_op:
        batch_op.drop_column("calendar_version")
        batch_op.drop_column("calendar_id")
