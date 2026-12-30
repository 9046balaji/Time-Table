"""Add canonical tenant-scoped shift_profile_id relational bindings.

Revision ID: 20261214_shift_profile_fk
Revises: 20261203_inst_provision_fn
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "20261214_shift_profile_fk"
down_revision: Union[str, Sequence[str], None] = "20261203_inst_provision_fn"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_calendar_shifts_inst_id",
        "calendar_shifts",
        ["institution_id", "id"],
    )

    is_pg = op.get_bind().dialect.name == "postgresql"
    for table_name, fk_name in (
        ("section_profiles", "fk_section_profiles_shift_composite"),
        ("institution_period_config", "fk_period_config_shift_composite"),
        ("time_slots", "fk_time_slots_shift_composite"),
    ):
        op.add_column(table_name, sa.Column("shift_profile_id", sa.Integer(), nullable=True))
        op.create_index(f"ix_{table_name}_shift_profile_id", table_name, ["shift_profile_id"])
        if is_pg:
            op.execute(
                f"ALTER TABLE {table_name} ADD CONSTRAINT {fk_name} "
                "FOREIGN KEY (institution_id, shift_profile_id) "
                "REFERENCES calendar_shifts (institution_id, id) "
                "ON DELETE SET NULL (shift_profile_id)"
            )
        else:
            op.create_foreign_key(
                fk_name,
                table_name,
                "calendar_shifts",
                ["institution_id", "shift_profile_id"],
                ["institution_id", "id"],
                ondelete="RESTRICT",
            )

    # Best-effort backfill where a unique matching shift exists in the same tenant/year scope.
    # Leave ambiguous matches (COUNT(*) > 1) as NULL for explicit review.
    op.execute(
        """
        UPDATE section_profiles AS sp
        SET shift_profile_id = (
            SELECT CASE WHEN COUNT(*) = 1 THEN MIN(cs.id) END
            FROM sections AS s
            JOIN calendar_shifts AS cs
              ON cs.institution_id = sp.institution_id
             AND UPPER(cs.code) = UPPER(sp.shift_code)
             AND (
                 cs.academic_year_id = s.academic_year_id
                 OR cs.academic_year_id IS NULL
             )
            WHERE s.institution_id = sp.institution_id
              AND s.id = sp.section_id
            GROUP BY (cs.academic_year_id IS NULL)
            ORDER BY (cs.academic_year_id IS NULL) ASC
            LIMIT 1
        )
        WHERE sp.shift_profile_id IS NULL;
        """
    )
    op.execute(
        """
        UPDATE institution_period_config AS ipc
        SET shift_profile_id = matched.id
        FROM (
            SELECT
                cs.institution_id,
                cs.academic_year_id,
                UPPER(cs.code) AS norm_code,
                MIN(cs.id) AS id
            FROM calendar_shifts AS cs
            GROUP BY cs.institution_id, cs.academic_year_id, UPPER(cs.code)
            HAVING COUNT(*) = 1
        ) AS matched
        WHERE ipc.shift_profile_id IS NULL
          AND matched.institution_id = ipc.institution_id
          AND matched.norm_code = UPPER(ipc.shift_id)
          AND matched.academic_year_id IS NOT DISTINCT FROM ipc.academic_year_id;
        """
    )
    op.execute(
        """
        UPDATE time_slots AS ts
        SET shift_profile_id = matched.id
        FROM (
            SELECT
                cs.institution_id,
                cs.academic_year_id,
                UPPER(cs.code) AS norm_code,
                MIN(cs.id) AS id
            FROM calendar_shifts AS cs
            GROUP BY cs.institution_id, cs.academic_year_id, UPPER(cs.code)
            HAVING COUNT(*) = 1
        ) AS matched
        WHERE ts.shift_profile_id IS NULL
          AND matched.institution_id = ts.institution_id
          AND matched.norm_code = UPPER(ts.shift_code)
          AND matched.academic_year_id IS NOT DISTINCT FROM ts.academic_year_id;
        """
    )


def downgrade() -> None:
    for table_name, fk_name in (
        ("time_slots", "fk_time_slots_shift_composite"),
        ("institution_period_config", "fk_period_config_shift_composite"),
        ("section_profiles", "fk_section_profiles_shift_composite"),
    ):
        op.drop_constraint(fk_name, table_name, type_="foreignkey")
        op.drop_index(f"ix_{table_name}_shift_profile_id", table_name=table_name)
        op.drop_column(table_name, "shift_profile_id")

    op.drop_constraint("uq_calendar_shifts_inst_id", "calendar_shifts", type_="unique")
