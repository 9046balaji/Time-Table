"""Enable FORCE ROW LEVEL SECURITY on the four college workbook import tables."""

from alembic import op

revision = "20261226_force_rls_college"
down_revision = "20261226_metadata_authority"
branch_labels = None
depends_on = None

_TABLES = (
    "college_source_component_demand",
    "college_source_observed_demand",
    "college_workbook_import_batches",
    "college_workbook_import_records",
)


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in _TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in _TABLES:
        op.execute(f"ALTER TABLE public.{table} NO FORCE ROW LEVEL SECURITY")
