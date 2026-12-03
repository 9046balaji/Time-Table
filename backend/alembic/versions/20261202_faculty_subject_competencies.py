"""Persist tenant-scoped faculty L/T/P subject competence ratings.

Revision ID: 20261202_faculty_competencies
Revises: 20261202_section_demand_bounds
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "20261202_faculty_competencies"
down_revision: Union[str, Sequence[str], None] = "20261202_section_demand_bounds"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "faculty_subject_competencies",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("institution_id", sa.Integer(), nullable=False),
        sa.Column("faculty_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("component", sa.String(length=1), nullable=False),
        sa.Column("rating", sa.Float(), nullable=False),
        sa.CheckConstraint("component IN ('L', 'T', 'P')", name="ck_faculty_subject_competency_component"),
        sa.CheckConstraint("rating IN (0.0, 0.7, 1.0)", name="ck_faculty_subject_competency_rating"),
        sa.ForeignKeyConstraint(
            ["institution_id"], ["institutions.id"],
            name="fk_faculty_subject_competencies_institution",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "faculty_id"], ["faculty.institution_id", "faculty.id"],
            name="fk_faculty_subject_competency_faculty_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "subject_id"], ["subjects.institution_id", "subjects.id"],
            name="fk_faculty_subject_competency_subject_tenant",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "institution_id", "faculty_id", "subject_id", "component",
            name="uq_faculty_subject_competency_key",
        ),
    )
    op.create_index(
        "ix_faculty_subject_competencies_institution_id",
        "faculty_subject_competencies",
        ["institution_id"],
    )
    op.execute("ALTER TABLE public.faculty_subject_competencies ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.faculty_subject_competencies FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY tenant_isolation_policy ON public.faculty_subject_competencies
        FOR ALL
        USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
        WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
    """)
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'timetable_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON public.faculty_subject_competencies TO timetable_app;
                GRANT USAGE, SELECT ON SEQUENCE public.faculty_subject_competencies_id_seq TO timetable_app;
            END IF;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER trg_input_revision_faculty_subject_competencies
        AFTER INSERT OR UPDATE OR DELETE ON public.faculty_subject_competencies
        FOR EACH ROW
        EXECUTE FUNCTION public.bump_institution_source_revision('institution_id')
    """)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_input_revision_faculty_subject_competencies "
        "ON public.faculty_subject_competencies"
    )
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON public.faculty_subject_competencies")
    op.execute("ALTER TABLE public.faculty_subject_competencies NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.faculty_subject_competencies DISABLE ROW LEVEL SECURITY")
    op.drop_index(
        "ix_faculty_subject_competencies_institution_id",
        table_name="faculty_subject_competencies",
    )
    op.drop_table("faculty_subject_competencies")
