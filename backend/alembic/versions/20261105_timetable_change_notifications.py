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

    # Base.metadata.create_all() may have created this table before Alembic ran.
    # Add the missing model column only when it is actually absent.
    section_columns = {column["name"] for column in inspector.get_columns("sections")}
    if "whatsapp_chat_id" not in section_columns:
        op.add_column("sections", sa.Column("whatsapp_chat_id", sa.String(length=64), nullable=True))

    inspector = sa.inspect(op.get_bind())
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
    else:
        existing_columns = {column["name"] for column in inspector.get_columns("timetable_change_sets")}
        required_columns = {
            "id", "version_id", "trigger_source", "before_entries", "after_entries",
            "status", "dispatch_id", "error_detail", "created_at", "updated_at",
        }
        missing_columns = sorted(required_columns - existing_columns)
        if missing_columns:
            raise RuntimeError(
                "Existing timetable_change_sets table is incomplete; missing columns: "
                + ", ".join(missing_columns)
            )
        # ORM-created tables use client defaults; align database defaults with this revision.
        op.alter_column(
            "timetable_change_sets", "trigger_source",
            existing_type=sa.String(length=64), existing_nullable=False,
            server_default=sa.text("'manual_slot_update'"),
        )
        op.alter_column(
            "timetable_change_sets", "status",
            existing_type=sa.String(length=24), existing_nullable=False,
            server_default=sa.text("'PENDING'"),
        )

    inspector = sa.inspect(op.get_bind())
    existing_indexes = {index["name"] for index in inspector.get_indexes("timetable_change_sets")}
    if "ix_timetable_change_sets_version_id" not in existing_indexes:
        op.create_index("ix_timetable_change_sets_version_id", "timetable_change_sets", ["version_id"])
    if "ix_timetable_change_sets_status" not in existing_indexes:
        op.create_index("ix_timetable_change_sets_status", "timetable_change_sets", ["status"])


def downgrade():
    op.drop_table("timetable_change_sets")
    op.drop_column("sections", "whatsapp_chat_id")
