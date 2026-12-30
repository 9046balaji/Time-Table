"""Tenant-scoped immutable solver outcomes."""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from alembic import op

revision = "20261229_solver_execution"
down_revision = "20261228_user_mgmt_dept"
branch_labels = depends_on = None
table = "solver_execution_telemetry"


def upgrade():
    op.create_table(table,
        sa.Column("institution_id", sa.Integer, sa.ForeignKey("institutions.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("execution_id", sa.Uuid, primary_key=True),
        sa.Column("attempt", sa.Integer, primary_key=True),
        sa.Column("path", sa.Text, primary_key=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        *(sa.Column(k, sa.Text, nullable=k in {"actual_executed_solver", "fallback_reason"}) for k in (
            "requested_solver", "actual_executed_solver", "selection_reason", "fallback_reason",
            "optimality_scope", "solver_status", "validation_status", "persistence_status")),
        sa.Column("soft_penalty", JSONB, nullable=False),
        sa.Column("elapsed_seconds", sa.Float, nullable=False),
        sa.CheckConstraint("attempt > 0", name="ck_execution_attempt"),
        sa.CheckConstraint("elapsed_seconds >= 0 AND elapsed_seconds < 'Infinity'", name="ck_execution_elapsed"),
        sa.CheckConstraint("""jsonb_typeof(soft_penalty) = 'number' OR soft_penalty = '"NOT_EVALUATED"'::jsonb""",
                           name="ck_execution_penalty"))
    op.create_index("ix_execution_recent", table, ["institution_id", sa.text("recorded_at DESC"), "execution_id", "attempt", "path"])
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    scope = "institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer"
    op.execute(f"CREATE POLICY execution_scope ON {table} USING ({scope}) WITH CHECK ({scope})")
    op.execute(f"REVOKE ALL ON {table} FROM PUBLIC")
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM pg_roles WHERE rolname='timetable_app')")):
        op.execute(f"REVOKE ALL ON {table} FROM timetable_app")
        op.execute(f"GRANT SELECT, INSERT ON {table} TO timetable_app")


def downgrade():
    op.drop_table(table)
