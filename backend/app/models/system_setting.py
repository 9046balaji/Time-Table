from sqlalchemy import Column, String, Integer, JSON, ForeignKey, UniqueConstraint
from app.models.base import BaseModel


class SystemSetting(BaseModel):
    __tablename__ = "system_settings"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    key = Column(String(50), index=True, nullable=False)
    value = Column(JSON, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "key", name="uq_system_settings_tenant_scope"),
    )
