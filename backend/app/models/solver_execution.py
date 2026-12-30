"""One immutable dispatch outcome per tenant, execution, attempt and path."""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from app.core.database import Base


class SolverExecution(Base):
    __tablename__ = "solver_execution_telemetry"
    institution_id = sa.Column(sa.Integer, sa.ForeignKey("institutions.id", ondelete="RESTRICT"), primary_key=True)
    execution_id = sa.Column(sa.Uuid, primary_key=True)
    attempt = sa.Column(sa.Integer, primary_key=True)
    path = sa.Column(sa.Text, primary_key=True)
    recorded_at = sa.Column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    requested_solver = sa.Column(sa.Text, nullable=False)
    actual_executed_solver = sa.Column(sa.Text)
    selection_reason = sa.Column(sa.Text, nullable=False)
    fallback_reason = sa.Column(sa.Text)
    optimality_scope = sa.Column(sa.Text, nullable=False)
    soft_penalty = sa.Column(sa.JSON().with_variant(JSONB, "postgresql"), nullable=False)
    elapsed_seconds = sa.Column(sa.Float, nullable=False)
    solver_status = sa.Column(sa.Text, nullable=False)
    validation_status = sa.Column(sa.Text, nullable=False)
    persistence_status = sa.Column(sa.Text, nullable=False)
    __table_args__ = (
        sa.CheckConstraint("attempt > 0", name="ck_execution_attempt"),
        sa.CheckConstraint("elapsed_seconds >= 0 AND elapsed_seconds < 'Infinity'", name="ck_execution_elapsed"),
        sa.CheckConstraint("""jsonb_typeof(soft_penalty) = 'number' OR soft_penalty = '"NOT_EVALUATED"'::jsonb""",
                           name="ck_execution_penalty").ddl_if(dialect="postgresql"),
        sa.Index("ix_execution_recent", institution_id, recorded_at.desc(), execution_id, attempt, path),
    )
