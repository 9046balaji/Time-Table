"""Append-only history for supported institution system-setting fields."""

from sqlalchemy import CheckConstraint, Column, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import JSON

from app.models.base import BaseModel


class SystemSettingRevision(BaseModel):
    __tablename__ = "system_setting_revisions"

    institution_id = Column(
        Integer,
        ForeignKey("institutions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    setting_key = Column(String(50), nullable=False)
    revision = Column(Integer, nullable=False)
    action = Column(String(16), nullable=False)
    actor_id = Column(String(100), nullable=False)
    reason = Column(String(500), nullable=False)
    snapshot = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    previous_hash = Column(String(64), nullable=False)
    content_hash = Column(String(64), nullable=False)
    source_revision = Column(Integer, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "institution_id",
            "setting_key",
            "revision",
            name="uq_system_setting_revisions_tenant_key_revision",
        ),
        CheckConstraint("revision >= 0", name="ck_system_setting_revisions_revision"),
        CheckConstraint(
            "action IN ('BASELINE', 'UPDATE', 'ROLLBACK')",
            name="ck_system_setting_revisions_action",
        ),
        CheckConstraint(
            "source_revision IS NULL OR source_revision >= 0",
            name="ck_system_setting_revisions_source_revision",
        ),
    )
