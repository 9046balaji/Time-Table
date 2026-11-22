"""Add explicit primary-key indexes required by current calendar metadata.

Revision ID: 20261118_calendar_pk_indexes
Revises: 20261118_substitute_offer_outbox
"""
from alembic import op


revision = "20261118_calendar_pk_indexes"
down_revision = "20261118_substitute_offer_outbox"
branch_labels = None
depends_on = None


_INDEXES = (
    ("ix_calendar_publication_approvals_id", "calendar_publication_approvals"),
    ("ix_calendar_event_series_id", "calendar_event_series"),
    ("ix_calendar_occurrence_mutations_id", "calendar_occurrence_mutations"),
    ("ix_calendar_exception_outbox_id", "calendar_exception_outbox"),
)


def upgrade() -> None:
    for name, table in _INDEXES:
        op.create_index(name, table, ["id"])


def downgrade() -> None:
    for name, table in reversed(_INDEXES):
        op.drop_index(name, table_name=table)
