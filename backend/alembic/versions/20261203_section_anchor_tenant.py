"""Enforce tenant ownership for section anchor rooms.

Revision ID: 20261203_section_anchor_tenant
Revises: 20261203_tenant_idx_dedup
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261203_section_anchor_tenant"
down_revision: Union[str, Sequence[str], None] = "20261203_tenant_idx_dedup"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Do not silently clear or rewrite legacy anchors. Refuse the migration if
    # the current data contains a cross-tenant reference so it can be reviewed.
    op.execute(
        """
        DO $$
        DECLARE invalid_anchor_count BIGINT;
        BEGIN
            SELECT COUNT(*) INTO invalid_anchor_count
            FROM public.sections AS section
            JOIN public.rooms AS room ON room.id = section.anchor_room_id
            WHERE section.anchor_room_id IS NOT NULL
              AND section.institution_id <> room.institution_id;

            IF invalid_anchor_count > 0 THEN
                RAISE EXCEPTION
                    'Refusing section anchor tenant constraint: % cross-tenant anchor(s) require review',
                    invalid_anchor_count;
            END IF;
        END $$;
        """
    )
    op.create_foreign_key(
        "fk_sections_anchor_room_tenant",
        "sections",
        "rooms",
        ["institution_id", "anchor_room_id"],
        ["institution_id", "id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint("fk_sections_anchor_room_tenant", "sections", type_="foreignkey")
