"""Enforce the institutional master uniqueness contract without changing data."""
from alembic import op

revision = "20261105_master_uniqueness"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_academic_period ON academic_years (year, semester)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_current_academic_period ON academic_years (is_current) WHERE is_current = true")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_branch_code_normalized ON branches (upper(code))")


def downgrade():
    op.execute("DROP INDEX IF EXISTS uq_branch_code_normalized")
    op.execute("DROP INDEX IF EXISTS uq_current_academic_period")
    op.execute("DROP INDEX IF EXISTS uq_academic_period")
