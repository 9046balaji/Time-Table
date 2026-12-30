"""Add self_service_submissions and resource_manager_assignments tables with FORCE RLS.

Revision ID: 20261222_self_service_lifecycle
Revises: 20261221_widen_ss_cap
Create Date: 2026-12-22 22:20:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261222_self_service_lifecycle"
down_revision = "20261221_widen_ss_cap"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

    op.create_table(
        "self_service_submissions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("entity_type", sa.String(length=20), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("owner_email", sa.String(length=150), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="DRAFT"),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("payload_snapshot", json_type, nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by_email", sa.String(length=150), nullable=True),
        sa.Column("unlock_reason", sa.Text(), nullable=True),
        sa.Column("unlock_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by_email", sa.String(length=150), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("institution_id", "entity_type", "entity_id", name="uq_self_service_entity"),
        sa.CheckConstraint("entity_type IN ('FACULTY', 'ROOM')", name="ck_self_service_entity_type"),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'SUBMITTED', 'LOCKED', 'UNLOCK_REQUESTED', 'APPROVED_FOR_EDIT', 'REJECTED')",
            name="ck_self_service_status",
        ),
        sa.CheckConstraint("revision >= 1", name="ck_self_service_revision_pos"),
    )
    op.create_index("ix_self_service_submissions_id", "self_service_submissions", ["id"])
    op.create_index("ix_self_service_submissions_institution_id", "self_service_submissions", ["institution_id"])
    op.create_index("ix_self_service_submissions_owner_email", "self_service_submissions", ["owner_email"])
    op.create_index("ix_self_service_submissions_status", "self_service_submissions", ["status"])

    op.create_table(
        "resource_manager_assignments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("user_email", sa.String(length=150), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=False),
        sa.Column("assigned_by_email", sa.String(length=150), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["institution_id", "room_id"],
            ["rooms.institution_id", "rooms.id"],
            name="fk_rm_assignment_room_tenant",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("institution_id", "user_email", "room_id", name="uq_rm_assignment_scope"),
    )
    op.create_index("ix_resource_manager_assignments_id", "resource_manager_assignments", ["id"])
    op.create_index("ix_resource_manager_assignments_institution_id", "resource_manager_assignments", ["institution_id"])
    op.create_index("ix_resource_manager_assignments_user_email", "resource_manager_assignments", ["user_email"])
    op.create_index("ix_resource_manager_assignments_room_id", "resource_manager_assignments", ["room_id"])

    if is_pg:
        for table in ("self_service_submissions", "resource_manager_assignments"):
            op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
            op.execute(
                f"CREATE POLICY tenant_isolation_policy ON public.{table} "
                "USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer) "
                "WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)"
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in ("resource_manager_assignments", "self_service_submissions"):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON public.{table}")
            op.execute(f"ALTER TABLE public.{table} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")
    op.drop_table("resource_manager_assignments")
    op.drop_table("self_service_submissions")
