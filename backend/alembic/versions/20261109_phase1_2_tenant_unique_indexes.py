"""Scope remaining tenant-table unique indexes by institution.

Revision ID: 20261109_tenant_uniques
Revises: 20261107_phase1d_compatibility
"""
from alembic import op


revision = "20261109_tenant_uniques"
down_revision = "20261107_phase1d_compatibility"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # These indexes enforce uniqueness on tenant-owned row IDs only. Include
    # institution_id consistently so tenant integrity does not depend on the
    # current implementation detail that primary-key sequences are global.
    op.execute("ALTER TABLE elective_basket_subjects DROP CONSTRAINT IF EXISTS uq_basket_subject")
    op.execute(
        "ALTER TABLE elective_basket_subjects ADD CONSTRAINT uq_basket_subject "
        "UNIQUE (institution_id, basket_id, subject_id)"
    )

    op.execute("ALTER TABLE section_batches DROP CONSTRAINT IF EXISTS uq_section_batch")
    op.execute(
        "ALTER TABLE section_batches ADD CONSTRAINT uq_section_batch "
        "UNIQUE (institution_id, section_id, batch_name)"
    )

    op.execute("ALTER TABLE section_subjects DROP CONSTRAINT IF EXISTS uq_section_subject")
    op.execute(
        "ALTER TABLE section_subjects ADD CONSTRAINT uq_section_subject "
        "UNIQUE (institution_id, section_id, subject_id)"
    )

    op.execute("ALTER TABLE timetable_entries DROP CONSTRAINT IF EXISTS uq_entry_section_slot")
    op.execute("DROP INDEX IF EXISTS uq_section_slot_per_version")
    op.execute(
        "ALTER TABLE timetable_entries ADD CONSTRAINT uq_entry_section_slot "
        "UNIQUE (institution_id, timetable_version_id, section_id, time_slot_id)"
    )
    op.execute("DROP INDEX IF EXISTS uq_physical_room_slot_per_version")
    op.execute(
        "CREATE UNIQUE INDEX uq_physical_room_slot_per_version "
        "ON timetable_entries (institution_id, timetable_version_id, room_id, time_slot_id) "
        "WHERE room_id IS NOT NULL AND room_id <> 477 AND is_global_sync = false "
        "AND timetable_version_id >= 255"
    )

    op.execute("ALTER TABLE timetable_entry_faculty DROP CONSTRAINT IF EXISTS uq_entry_faculty")
    op.execute(
        "ALTER TABLE timetable_entry_faculty ADD CONSTRAINT uq_entry_faculty "
        "UNIQUE (institution_id, timetable_entry_id, faculty_id)"
    )

    op.execute("ALTER TABLE solver_runs ADD COLUMN IF NOT EXISTS celery_job_id VARCHAR(36)")
    op.execute("DROP INDEX IF EXISTS idx_solver_runs_celery_job_id")
    op.execute(
        "CREATE UNIQUE INDEX idx_solver_runs_celery_job_id "
        "ON solver_runs (institution_id, celery_job_id)"
    )


def downgrade() -> None:
    raise RuntimeError(
        "This tenant-scope migration is forward-only. Restore a verified backup into a new database to recover."
    )
