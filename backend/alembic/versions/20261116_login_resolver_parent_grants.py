"""Grant the login lookup's definer only its required parent columns.

Revision ID: 20261116_login_parent_grants
Revises: 20261116_academic_policy
"""
from alembic import op

revision = "20261116_login_parent_grants"
down_revision = "20261116_academic_policy"
branch_labels = None
depends_on = None


def upgrade():
    # The existing resolver was hardened to JOIN institutions but its NOINHERIT
    # definer had only users-column access, making real restricted-role auth 503.
    # No write, password, whole-table or BYPASSRLS privilege is added.
    op.execute("GRANT SELECT (id, is_active) ON public.institutions TO timetable_auth_lookup")


def downgrade():
    # This deliberately restores the old revision's privileges, including its
    # known unavailable lookup path, rather than silently retaining head grants.
    op.execute("REVOKE SELECT (id, is_active) ON public.institutions FROM timetable_auth_lookup")
