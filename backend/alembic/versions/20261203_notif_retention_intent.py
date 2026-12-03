"""NotificationDispatch version_id SET NULL + immutable version_snapshot.

Revision ID: 20261203_notif_retention_intent
Revises: 20261202_period_shift_owner
Create Date: 2026-12-03 12:31:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "20261203_notif_retention_intent"
down_revision = "20261202_period_shift_owner"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {col["name"] for col in inspector.get_columns("notification_dispatches")}

    if "version_snapshot" not in columns:
        op.add_column(
            "notification_dispatches",
            sa.Column("version_snapshot", sa.JSON(), nullable=True),
        )

    op.alter_column(
        "notification_dispatches",
        "version_id",
        existing_type=sa.Integer(),
        nullable=True,
    )

    if bind.dialect.name == "postgresql":
        op.execute(
            """
            UPDATE public.notification_dispatches nd
            SET version_snapshot = json_build_object(
                'version_id', tv.id,
                'version_label', tv.version_label,
                'source', tv.source,
                'is_current', tv.is_current,
                'academic_year_id', tv.academic_year_id
            )
            FROM public.timetable_versions tv
            WHERE nd.version_snapshot IS NULL
              AND nd.version_id IS NOT NULL
              AND nd.institution_id = tv.institution_id
              AND nd.version_id = tv.id
            """
        )
        op.execute(
            """
            UPDATE public.notification_dispatches nd
            SET version_snapshot = json_build_object(
                    'version_id', nd.version_id,
                    'orphaned_before_fk', true
                ),
                version_id = NULL
            WHERE nd.version_id IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1
                  FROM public.timetable_versions tv
                  WHERE tv.institution_id = nd.institution_id
                    AND tv.id = nd.version_id
              )
            """
        )
        op.execute(
            "ALTER TABLE public.notification_dispatches "
            "DROP CONSTRAINT IF EXISTS fk_notification_dispatches_version_tenant"
        )
        op.execute(
            "ALTER TABLE public.notification_dispatches "
            "ADD CONSTRAINT fk_notification_dispatches_version_tenant "
            "FOREIGN KEY (institution_id, version_id) "
            "REFERENCES public.timetable_versions (institution_id, id) "
            "ON DELETE SET NULL (version_id)"
        )


def downgrade() -> None:
    bind = op.get_bind()
    null_count = bind.execute(
        sa.text("SELECT COUNT(*) FROM notification_dispatches WHERE version_id IS NULL")
    ).scalar_one()
    if int(null_count) > 0:
        raise RuntimeError(
            "Refusing to downgrade notification retention: notification dispatches with "
            "NULL version_id rely on version_snapshot to preserve archived-version evidence."
        )

    if bind.dialect.name == "postgresql":
        op.execute(
            "ALTER TABLE public.notification_dispatches "
            "DROP CONSTRAINT IF EXISTS fk_notification_dispatches_version_tenant"
        )
    op.alter_column(
        "notification_dispatches",
        "version_id",
        existing_type=sa.Integer(),
        nullable=False,
    )

    inspector = sa.inspect(bind)
    columns = {col["name"] for col in inspector.get_columns("notification_dispatches")}
    if "version_snapshot" in columns:
        op.drop_column("notification_dispatches", "version_snapshot")
