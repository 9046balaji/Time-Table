"""Reconcile column nullability for constraint_definitions and timetable backups.

Revision ID: 20261111_schema_parity
Revises: 20261109_tenant_uniques
"""
from alembic import op


revision = "20261111_schema_parity"
down_revision = "20261109_tenant_uniques"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Enforce non-null constraints on constraint_definitions where all rows are populated
    op.execute(
        "ALTER TABLE public.constraint_definitions "
        "ALTER COLUMN category SET NOT NULL, "
        "ALTER COLUMN weight SET NOT NULL, "
        "ALTER COLUMN is_locked SET NOT NULL, "
        "ALTER COLUMN is_custom SET NOT NULL"
    )

    # 2. Enforce non-null constraints on timetable_entries_backup
    op.execute(
        "ALTER TABLE public.timetable_entries_backup "
        "ALTER COLUMN entry_type SET NOT NULL, "
        "ALTER COLUMN is_global_sync SET NOT NULL, "
        "ALTER COLUMN span_periods SET NOT NULL, "
        "ALTER COLUMN created_at SET NOT NULL, "
        "ALTER COLUMN updated_at SET NOT NULL"
    )

    # 3. Enforce non-null constraints on timetable_versions_backup
    op.execute(
        "ALTER TABLE public.timetable_versions_backup "
        "ALTER COLUMN source SET NOT NULL, "
        "ALTER COLUMN slots_count SET NOT NULL, "
        "ALTER COLUMN deleted_at SET NOT NULL, "
        "ALTER COLUMN deleted_by SET NOT NULL, "
        "ALTER COLUMN created_at SET NOT NULL, "
        "ALTER COLUMN updated_at SET NOT NULL"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE public.constraint_definitions "
        "ALTER COLUMN category DROP NOT NULL, "
        "ALTER COLUMN weight DROP NOT NULL, "
        "ALTER COLUMN is_locked DROP NOT NULL, "
        "ALTER COLUMN is_custom DROP NOT NULL"
    )

    op.execute(
        "ALTER TABLE public.timetable_entries_backup "
        "ALTER COLUMN entry_type DROP NOT NULL, "
        "ALTER COLUMN is_global_sync DROP NOT NULL, "
        "ALTER COLUMN span_periods DROP NOT NULL, "
        "ALTER COLUMN created_at DROP NOT NULL, "
        "ALTER COLUMN updated_at DROP NOT NULL"
    )

    op.execute(
        "ALTER TABLE public.timetable_versions_backup "
        "ALTER COLUMN source DROP NOT NULL, "
        "ALTER COLUMN slots_count DROP NOT NULL, "
        "ALTER COLUMN deleted_at DROP NOT NULL, "
        "ALTER COLUMN deleted_by DROP NOT NULL, "
        "ALTER COLUMN created_at DROP NOT NULL, "
        "ALTER COLUMN updated_at DROP NOT NULL"
    )

