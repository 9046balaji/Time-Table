"""Persist tenant-scoped workbook imports and source-row provenance.

Revision ID: 20261203_college_workbook_import
Revises: 20261203_section_anchor_tenant
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "20261203_college_workbook_import"
down_revision: Union[str, Sequence[str], None] = "20261203_section_anchor_tenant"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "time_slots",
        sa.Column("coordinate_span", sa.Integer(), server_default="1", nullable=False),
    )
    op.create_check_constraint(
        "ck_time_slots_coordinate_span",
        "time_slots",
        "coordinate_span BETWEEN 1 AND 16",
    )
    op.create_check_constraint(
        "ck_time_slots_blocked_span_one",
        "time_slots",
        "NOT is_blocked OR coordinate_span = 1",
    )
    op.add_column(
        "institution_period_config",
        sa.Column("coordinate_span", sa.Integer(), server_default="1", nullable=False),
    )
    op.create_check_constraint(
        "ck_period_config_coordinate_span",
        "institution_period_config",
        "coordinate_span BETWEEN 1 AND 16",
    )
    op.create_check_constraint(
        "ck_period_config_blocked_span_one",
        "institution_period_config",
        "NOT is_blocked OR coordinate_span = 1",
    )

    op.create_table(
        "college_workbook_import_batches",
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("source_filename", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="IMPORTED"),
        sa.Column("scope", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("counts", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("readme_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("diagnostics", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("institution_id", "source_fingerprint", name="uq_college_import_tenant_fingerprint"),
        sa.UniqueConstraint("institution_id", "id", name="uq_college_import_batch_tenant_id"),
        sa.CheckConstraint("status IN ('IMPORTED', 'RECONCILED', 'FAILED')", name="ck_college_import_batch_status"),
    )
    op.create_index("ix_college_workbook_import_batches_institution_id", "college_workbook_import_batches", ["institution_id"])
    op.create_index("ix_college_import_batches_created", "college_workbook_import_batches", ["institution_id", "created_at"])

    op.create_table(
        "college_workbook_import_records",
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("worksheet", sa.String(length=60), nullable=False),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.Column("record_key", sa.String(length=200), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("resolved_entity", sa.String(length=50), nullable=True),
        sa.Column("resolved_record_id", sa.Integer(), nullable=True),
        sa.Column("generated_values", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["institution_id", "batch_id"],
            ["college_workbook_import_batches.institution_id", "college_workbook_import_batches.id"],
            name="fk_college_import_record_tenant_batch",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("batch_id", "worksheet", "source_row", name="uq_college_import_record_source_row"),
        sa.UniqueConstraint("institution_id", "id", name="uq_college_import_record_tenant_id"),
    )
    op.create_index("ix_college_workbook_import_records_institution_id", "college_workbook_import_records", ["institution_id"])
    op.create_index("ix_college_workbook_import_records_batch_id", "college_workbook_import_records", ["batch_id"])
    op.create_index(
        "ix_college_import_records_sheet",
        "college_workbook_import_records",
        ["institution_id", "batch_id", "worksheet"],
    )

    op.create_table(
        "college_source_observed_demand",
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("section_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("source_record_id", sa.Integer(), nullable=False),
        sa.Column("observed_blocks", sa.Integer(), nullable=False),
        sa.Column("observed_grid_positions", sa.Integer(), nullable=False),
        sa.Column("lecture_positions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tutorial_positions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("practical_positions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unmarked_positions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("minor_positions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("observed_minutes_per_week", sa.Integer(), nullable=False),
        sa.Column("approved_sessions_per_week", sa.Integer(), nullable=True),
        sa.Column("approved_minutes_per_week", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="OBSERVED_ONLY"),
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["institution_id", "batch_id"],
            ["college_workbook_import_batches.institution_id", "college_workbook_import_batches.id"],
            name="fk_college_observed_demand_batch",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "section_id"], ["sections.institution_id", "sections.id"],
            name="fk_college_observed_demand_section", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "subject_id"], ["subjects.institution_id", "subjects.id"],
            name="fk_college_observed_demand_subject", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "source_record_id"],
            ["college_workbook_import_records.institution_id", "college_workbook_import_records.id"],
            name="fk_college_observed_demand_source_record", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("institution_id", "batch_id", "section_id", "subject_id", name="uq_college_observed_demand_scope"),
        sa.CheckConstraint(
            "observed_blocks >= 0 AND observed_grid_positions >= 0 AND observed_minutes_per_week >= 0",
            name="ck_college_observed_demand_nonnegative",
        ),
        sa.CheckConstraint("status = 'OBSERVED_ONLY'", name="ck_college_observed_demand_status"),
    )
    op.create_index("ix_college_source_observed_demand_institution_id", "college_source_observed_demand", ["institution_id"])
    op.create_index("ix_college_source_observed_demand_batch_id", "college_source_observed_demand", ["batch_id"])
    op.create_index("ix_college_observed_demand_batch", "college_source_observed_demand", ["institution_id", "batch_id"])

    op.create_table(
        "college_source_component_demand",
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("section_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("source_record_id", sa.Integer(), nullable=False),
        sa.Column("component_label", sa.String(length=100), nullable=False),
        sa.Column("observed_blocks", sa.Integer(), nullable=False),
        sa.Column("observed_positions", sa.Integer(), nullable=False),
        sa.Column("observed_minutes", sa.Integer(), nullable=False),
        sa.Column("approved_blocks", sa.Integer(), nullable=True),
        sa.Column("approved_minutes", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="OBSERVED_ONLY_PENDING_APPROVAL"),
        sa.Column("source_anchors", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["institution_id", "batch_id"],
            ["college_workbook_import_batches.institution_id", "college_workbook_import_batches.id"],
            name="fk_college_component_demand_batch", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "section_id"], ["sections.institution_id", "sections.id"],
            name="fk_college_component_demand_section", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "subject_id"], ["subjects.institution_id", "subjects.id"],
            name="fk_college_component_demand_subject", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "source_record_id"],
            ["college_workbook_import_records.institution_id", "college_workbook_import_records.id"],
            name="fk_college_component_demand_source_record", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "institution_id", "batch_id", "source_record_id",
            name="uq_college_component_demand_source",
        ),
        sa.CheckConstraint("observed_blocks >= 0 AND observed_positions >= 0 AND observed_minutes >= 0", name="ck_college_component_demand_nonnegative"),
        sa.CheckConstraint("status = 'OBSERVED_ONLY_PENDING_APPROVAL'", name="ck_college_component_demand_status"),
    )
    op.create_index("ix_college_source_component_demand_institution_id", "college_source_component_demand", ["institution_id"])
    op.create_index("ix_college_source_component_demand_batch_id", "college_source_component_demand", ["batch_id"])
    op.create_index("ix_college_component_demand_batch", "college_source_component_demand", ["institution_id", "batch_id"])

    for table in (
        "college_workbook_import_batches",
        "college_workbook_import_records",
        "college_source_observed_demand",
        "college_source_component_demand",
    ):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation_{table} ON public.{table} "
            "USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer) "
            "WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)"
        )


def downgrade() -> None:
    for table in ("college_source_component_demand", "college_source_observed_demand"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON public.{table}")
    op.drop_index("ix_college_component_demand_batch", table_name="college_source_component_demand")
    op.drop_index("ix_college_source_component_demand_batch_id", table_name="college_source_component_demand")
    op.drop_index("ix_college_source_component_demand_institution_id", table_name="college_source_component_demand")
    op.drop_table("college_source_component_demand")
    op.drop_index("ix_college_observed_demand_batch", table_name="college_source_observed_demand")
    op.drop_index("ix_college_source_observed_demand_batch_id", table_name="college_source_observed_demand")
    op.drop_index("ix_college_source_observed_demand_institution_id", table_name="college_source_observed_demand")
    op.drop_table("college_source_observed_demand")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_college_workbook_import_records ON public.college_workbook_import_records")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_college_workbook_import_batches ON public.college_workbook_import_batches")
    op.drop_index("ix_college_import_records_sheet", table_name="college_workbook_import_records")
    op.drop_index("ix_college_workbook_import_records_batch_id", table_name="college_workbook_import_records")
    op.drop_index("ix_college_workbook_import_records_institution_id", table_name="college_workbook_import_records")
    op.drop_table("college_workbook_import_records")
    op.drop_index("ix_college_import_batches_created", table_name="college_workbook_import_batches")
    op.drop_index("ix_college_workbook_import_batches_institution_id", table_name="college_workbook_import_batches")
    op.drop_table("college_workbook_import_batches")
    op.drop_constraint("ck_period_config_coordinate_span", "institution_period_config", type_="check")
    op.drop_constraint("ck_period_config_blocked_span_one", "institution_period_config", type_="check")
    op.drop_column("institution_period_config", "coordinate_span")
    op.drop_constraint("ck_time_slots_coordinate_span", "time_slots", type_="check")
    op.drop_constraint("ck_time_slots_blocked_span_one", "time_slots", type_="check")
    op.drop_column("time_slots", "coordinate_span")
