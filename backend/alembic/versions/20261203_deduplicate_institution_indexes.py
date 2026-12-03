"""Remove redundant tenant indexes and the unused duplicate year key.

Revision ID: 20261203_tenant_idx_dedup
Revises: 20261203_calendar_scope
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261203_tenant_idx_dedup"
down_revision: Union[str, Sequence[str], None] = "20261203_calendar_scope"
branch_labels = None
depends_on = None


_DUPLICATE_TENANT_INDEXES = (
    ("users", "idx_users_institution_id"),
    ("institution_period_config", "idx_period_config_institution_id"),
    ("institution_constraint_config", "idx_inst_constraint_institution_id"),
    ("institutional_mandatory_sessions", "idx_inst_mandatory_institution_id"),
    ("elective_baskets", "idx_elective_baskets_institution_id"),
    ("elective_basket_subjects", "idx_elective_basket_subjects_inst_id"),
    ("section_batches", "idx_section_batches_institution_id"),
)


def upgrade() -> None:
    # Keep the model-backed ix_* index on each table. These explicit idx_*
    # indexes have the identical table, key, method, predicate and options.
    for _table, index_name in _DUPLICATE_TENANT_INDEXES:
        op.execute(f"DROP INDEX IF EXISTS public.{index_name}")

    # Phase 1B's uq_academic_years_inst_id is the referenced composite key for
    # tenant-safe FKs. The policy migration added an identical, unused key.
    # Drop without CASCADE so an unexpected dependency aborts safely.
    op.execute(
        "ALTER TABLE public.academic_years "
        "DROP CONSTRAINT IF EXISTS uq_academic_years_policy_tenant_id"
    )


def downgrade() -> None:
    # Restore the historic duplicate objects so the earlier migration's
    # downgrade contract remains intact.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_catalog.pg_constraint
                 WHERE conrelid = 'public.academic_years'::regclass
                   AND conname = 'uq_academic_years_policy_tenant_id'
            ) THEN
                ALTER TABLE public.academic_years
                    ADD CONSTRAINT uq_academic_years_policy_tenant_id
                    UNIQUE (institution_id, id);
            END IF;
        END $$
    """)
    for table_name, index_name in _DUPLICATE_TENANT_INDEXES:
        op.execute(
            f"CREATE INDEX IF NOT EXISTS {index_name} "
            f"ON public.{table_name} (institution_id)"
        )
