"""Enforce tenant ownership on remaining tenant-to-tenant references.

Revision ID: 20261111_tenant_fk_integrity
Revises: 20261111_schema_parity
"""
from alembic import op


revision = "20261111_tenant_fk_integrity"
down_revision = "20261111_schema_parity"
branch_labels = None
depends_on = None


_REPLACED_FOREIGN_KEYS = (
    ("clash_reports", "clash_reports_timetable_version_id_fkey"),
    ("clash_reports", "clash_reports_room_id_fkey"),
    ("clash_reports", "clash_reports_section_a_id_fkey"),
    ("clash_reports", "clash_reports_section_b_id_fkey"),
    ("combined_cohorts", "combined_cohorts_primary_section_id_fkey"),
    ("combined_cohorts", "combined_cohorts_designated_room_id_fkey"),
    ("departments", "departments_head_faculty_id_fkey"),
    ("notification_recipients", "notification_recipients_dispatch_id_fkey"),
    ("timetable_versions", "timetable_versions_solver_run_id_fkey"),
)


_TENANT_FOREIGN_KEYS = (
    (
        "clash_reports",
        "fk_clash_room_composite",
        ["institution_id", "room_id"],
        "rooms",
        ["institution_id", "id"],
        None,
    ),
    (
        "clash_reports",
        "fk_clash_section_a_composite",
        ["institution_id", "section_a_id"],
        "sections",
        ["institution_id", "id"],
        None,
    ),
    (
        "clash_reports",
        "fk_clash_section_b_composite",
        ["institution_id", "section_b_id"],
        "sections",
        ["institution_id", "id"],
        None,
    ),
    (
        "combined_cohorts",
        "fk_combined_cohorts_primary_section_tenant",
        ["institution_id", "primary_section_id"],
        "sections",
        ["institution_id", "id"],
        None,
    ),
    (
        "combined_cohorts",
        "fk_combined_cohorts_designated_room_tenant",
        ["institution_id", "designated_room_id"],
        "rooms",
        ["institution_id", "id"],
        None,
    ),
    (
        "departments",
        "fk_department_head_faculty_composite",
        ["institution_id", "head_faculty_id"],
        "faculty",
        ["institution_id", "id"],
        None,
    ),
    (
        "notification_recipients",
        "fk_notification_recipients_dispatch_tenant",
        ["institution_id", "dispatch_id"],
        "notification_dispatches",
        ["institution_id", "id"],
        "CASCADE",
    ),
    (
        "timetable_versions",
        "fk_timetable_versions_solver_run_tenant",
        ["institution_id", "solver_run_id"],
        "solver_runs",
        ["institution_id", "id"],
        None,
    ),
)


def upgrade() -> None:
    # solver_runs.id is globally unique, but the composite key is required as a
    # referenced key for timetable_versions' tenant-aware solver_run relation.
    op.create_unique_constraint(
        "uq_solver_runs_inst_id",
        "solver_runs",
        ["institution_id", "id"],
        schema="public",
    )

    # The existing one-column FKs prove only that an object exists. Replacing
    # them with composite FKs makes tenant ownership part of referential integrity.
    for table_name, constraint_name in _REPLACED_FOREIGN_KEYS:
        op.execute(
            f'ALTER TABLE public."{table_name}" '
            f'DROP CONSTRAINT IF EXISTS "{constraint_name}"'
        )

    for table_name, constraint_name, columns, parent_table, parent_columns, ondelete in _TENANT_FOREIGN_KEYS:
        op.create_foreign_key(
            constraint_name,
            table_name,
            parent_table,
            columns,
            parent_columns,
            source_schema="public",
            referent_schema="public",
            ondelete=ondelete,
        )


def downgrade() -> None:
    for table_name, constraint_name, *_ in reversed(_TENANT_FOREIGN_KEYS):
        op.drop_constraint(constraint_name, table_name, type_="foreignkey", schema="public")

    op.drop_constraint("uq_solver_runs_inst_id", "solver_runs", type_="unique", schema="public")

    op.create_foreign_key(
        "clash_reports_timetable_version_id_fkey",
        "clash_reports",
        "timetable_versions",
        ["timetable_version_id"],
        ["id"],
        source_schema="public",
        referent_schema="public",
        ondelete="CASCADE",
    )
    for table_name, constraint_name, column, parent_table, ondelete in (
        ("clash_reports", "clash_reports_room_id_fkey", "room_id", "rooms", None),
        ("clash_reports", "clash_reports_section_a_id_fkey", "section_a_id", "sections", None),
        ("clash_reports", "clash_reports_section_b_id_fkey", "section_b_id", "sections", None),
        ("combined_cohorts", "combined_cohorts_primary_section_id_fkey", "primary_section_id", "sections", None),
        ("combined_cohorts", "combined_cohorts_designated_room_id_fkey", "designated_room_id", "rooms", None),
        ("departments", "departments_head_faculty_id_fkey", "head_faculty_id", "faculty", None),
        (
            "notification_recipients",
            "notification_recipients_dispatch_id_fkey",
            "dispatch_id",
            "notification_dispatches",
            "CASCADE",
        ),
        ("timetable_versions", "timetable_versions_solver_run_id_fkey", "solver_run_id", "solver_runs", None),
    ):
        op.create_foreign_key(
            constraint_name,
            table_name,
            parent_table,
            [column],
            ["id"],
            source_schema="public",
            referent_schema="public",
            ondelete=ondelete,
        )
