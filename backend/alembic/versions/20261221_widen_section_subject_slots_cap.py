"""Widen SectionSubject weekly component slot check constraints from 48 to 168.

Removes the legacy 6x8=48 institutional assumption in favor of the universal
physical weekly upper bound (7 days x 24 hours = 168 slots).
"""

from alembic import op

revision = "20261221_widen_ss_cap"
down_revision = "20261214_shift_profile_fk"
branch_labels = None
depends_on = None

_CONSTRAINTS = (
    ("ck_section_subject_lecture_slots_bounds", "lecture_slots_needed"),
    ("ck_section_subject_tutorial_slots_bounds", "tutorial_slots_needed"),
    ("ck_section_subject_lab_slots_bounds", "lab_slots_needed"),
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for cname, col in _CONSTRAINTS:
            op.drop_constraint(cname, "section_subjects", type_="check")
            op.create_check_constraint(
                cname,
                "section_subjects",
                f"{col} BETWEEN 0 AND 168 AND {col} = CAST({col} AS INTEGER)",
            )
    else:
        with op.batch_alter_table("section_subjects") as batch_op:
            for cname, col in _CONSTRAINTS:
                batch_op.drop_constraint(cname, type_="check")
                batch_op.create_check_constraint(
                    cname,
                    f"{col} BETWEEN 0 AND 168 AND {col} = CAST({col} AS INTEGER)",
                )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for cname, col in _CONSTRAINTS:
            op.drop_constraint(cname, "section_subjects", type_="check")
            op.create_check_constraint(
                cname,
                "section_subjects",
                f"{col} BETWEEN 0 AND 48 AND {col} = CAST({col} AS INTEGER)",
            )
    else:
        with op.batch_alter_table("section_subjects") as batch_op:
            for cname, col in _CONSTRAINTS:
                batch_op.drop_constraint(cname, type_="check")
                batch_op.create_check_constraint(
                    cname,
                    f"{col} BETWEEN 0 AND 48 AND {col} = CAST({col} AS INTEGER)",
                )
