"""Persist manual timetable change sets and section WhatsApp recipients."""
from alembic import op
import sqlalchemy as sa

revision = "20261106_change_notifications"
down_revision = "20261105_master_uniqueness"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    section_columns = {column["name"] for column in inspector.get_columns("sections")}
    if "whatsapp_chat_id" not in section_columns:
        op.add_column("sections", sa.Column("whatsapp_chat_id", sa.String(length=64), nullable=True))

    # Startup metadata.create_all() may have already created this table before
    # Alembic runs. Make the migration safe for either startup order.
    if not inspector.has_table("timetable_change_sets"):
        op.create_table(
            "timetable_change_sets",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("version_id", sa.Integer(), nullable=False),
            sa.Column("trigger_source", sa.String(length=64), nullable=False, server_default="manual_slot_update"),
            sa.Column("before_entries", sa.JSON(), nullable=False),
            sa.Column("after_entries", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="PENDING"),
            sa.Column("dispatch_id", sa.Integer(), sa.ForeignKey("notification_dispatches.id", ondelete="SET NULL"), nullable=True),
            sa.Column("error_detail", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_timetable_change_sets_version_id", "timetable_change_sets", ["version_id"])
        op.create_index("ix_timetable_change_sets_status", "timetable_change_sets", ["status"])


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("timetable_change_sets"):
        op.drop_table("timetable_change_sets")
    if inspector.has_table("sections") and "whatsapp_chat_id" in {
        column["name"] for column in inspector.get_columns("sections")
    }:
        op.drop_column("sections", "whatsapp_chat_id")

