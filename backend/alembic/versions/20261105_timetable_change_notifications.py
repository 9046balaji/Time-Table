"""Persist manual timetable change sets and section WhatsApp recipients."""
from alembic import op
import sqlalchemy as sa

revision = "20261106_timetable_change_notifications"
down_revision = "20261105_master_uniqueness"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sections", sa.Column("whatsapp_chat_id", sa.String(length=64), nullable=True))
    op.create_table(
        "timetable_change_sets",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("version_id", sa.Integer(), nullable=False, index=True),
        sa.Column("trigger_source", sa.String(length=64), nullable=False, server_default="manual_slot_update"),
        sa.Column("before_entries", sa.JSON(), nullable=False),
        sa.Column("after_entries", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="PENDING", index=True),
        sa.Column("dispatch_id", sa.Integer(), sa.ForeignKey("notification_dispatches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table("timetable_change_sets")
    op.drop_column("sections", "whatsapp_chat_id")
