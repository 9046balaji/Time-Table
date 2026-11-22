"""Allow an atomically applied durable agent repair outcome.

Revision ID: 20261117_agent_workflow_apply
Revises: 20261117_dispatch_reconciler
"""
from alembic import op
import sqlalchemy as sa


revision = "20261117_agent_workflow_apply"
down_revision = "20261117_dispatch_reconciler"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint(
        "ck_agent_workflow_checkpoint_status",
        "agent_workflow_checkpoints",
        type_="check",
    )
    op.create_check_constraint(
        "ck_agent_workflow_checkpoint_status",
        "agent_workflow_checkpoints",
        "status IN ('pending_approval','approved','rejected','validated_not_persisted','validation_failed','applied')",
    )
    op.drop_constraint(
        "ck_agent_workflow_event_type",
        "agent_workflow_events",
        type_="check",
    )
    op.create_check_constraint(
        "ck_agent_workflow_event_type",
        "agent_workflow_events",
        "event_type IN ('CHECKPOINT_CREATED','APPROVED','REJECTED','RESUMED','VALIDATED_NOT_PERSISTED','VALIDATION_FAILED','REPAIR_APPLIED')",
    )


def downgrade():
    bind = op.get_bind()
    applied = bind.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM agent_workflow_checkpoints WHERE status='applied') "
        "OR EXISTS (SELECT 1 FROM agent_workflow_events WHERE event_type='REPAIR_APPLIED')"
    )).scalar_one()
    if applied:
        raise RuntimeError(
            "Cannot downgrade atomic agent repair outcomes while applied workflow history exists."
        )
    op.drop_constraint(
        "ck_agent_workflow_checkpoint_status",
        "agent_workflow_checkpoints",
        type_="check",
    )
    op.create_check_constraint(
        "ck_agent_workflow_checkpoint_status",
        "agent_workflow_checkpoints",
        "status IN ('pending_approval','approved','rejected','validated_not_persisted','validation_failed')",
    )
    op.drop_constraint(
        "ck_agent_workflow_event_type",
        "agent_workflow_events",
        type_="check",
    )
    op.create_check_constraint(
        "ck_agent_workflow_event_type",
        "agent_workflow_events",
        "event_type IN ('CHECKPOINT_CREATED','APPROVED','REJECTED','RESUMED','VALIDATED_NOT_PERSISTED','VALIDATION_FAILED')",
    )
