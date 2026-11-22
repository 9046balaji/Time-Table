"""Persist retryable, tenant-scoped solve-job dispatch intent.

Revision ID: 20261116_solve_dispatch
Revises: 20261116_agent_workflow
"""
from alembic import op
import sqlalchemy as sa


revision = "20261116_solve_dispatch"
down_revision = "20261116_agent_workflow"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("solve_jobs", sa.Column(
        "dispatch_attempts", sa.Integer(), nullable=False, server_default="0",
    ))
    op.add_column("solve_jobs", sa.Column("dispatch_next_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("solve_jobs", sa.Column("dispatch_lease_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("solve_jobs", sa.Column("dispatch_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("solve_jobs", sa.Column("dispatch_error", sa.String(length=60), nullable=True))
    op.create_check_constraint(
        "ck_solve_jobs_dispatch_attempts", "solve_jobs",
        "dispatch_attempts >= 0 AND dispatch_attempts <= 5",
    )
    op.create_index(
        "ix_solve_jobs_dispatch_due", "solve_jobs",
        ["status", "dispatch_next_at", "dispatch_lease_expires_at"],
    )
    # Existing queued rows that were never sent become immediately recoverable
    # on their next authenticated read/reconnect/retry request.
    op.execute("""
        UPDATE public.solve_jobs
        SET dispatch_next_at = COALESCE(updated_at, created_at)
        WHERE status = 'queued' AND celery_task_id IS NULL
    """)
    op.execute("""
        UPDATE public.solve_jobs
        SET dispatch_attempts = GREATEST(dispatch_attempts, 1),
            dispatch_sent_at = COALESCE(updated_at, created_at),
            dispatch_next_at = COALESCE(updated_at, created_at) + INTERVAL '60 seconds'
        WHERE status = 'queued' AND celery_task_id IS NOT NULL
    """)


def downgrade():
    op.drop_index("ix_solve_jobs_dispatch_due", table_name="solve_jobs")
    op.drop_constraint("ck_solve_jobs_dispatch_attempts", "solve_jobs", type_="check")
    op.drop_column("solve_jobs", "dispatch_error")
    op.drop_column("solve_jobs", "dispatch_sent_at")
    op.drop_column("solve_jobs", "dispatch_lease_expires_at")
    op.drop_column("solve_jobs", "dispatch_next_at")
    op.drop_column("solve_jobs", "dispatch_attempts")
