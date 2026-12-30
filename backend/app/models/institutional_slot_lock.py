from sqlalchemy import Column, String, Integer, Boolean, ForeignKey
from app.models.base import BaseModel


class InstitutionalSlotLock(BaseModel):
    __tablename__ = "institutional_slot_locks"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    lock_type = Column(String(50), nullable=False, index=True)  # "MINORS_HONORS", "SL_EL", "COUNSELLING", "MAINTENANCE"
    day = Column(String(10), nullable=False)  # "MON", "WED", "THU", etc.
    period = Column(Integer, nullable=False)  # 1..8
    target_year_level = Column(Integer, nullable=True)  # Configured level; None applies across all academic years.
    description = Column(String(200), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
