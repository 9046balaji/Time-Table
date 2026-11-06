from sqlalchemy import Column, String, Integer, Boolean, ForeignKey, JSON, UniqueConstraint
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class CombinedCohort(BaseModel):
    __tablename__ = "combined_cohorts"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    code = Column(String(50), index=True, nullable=False)  # e.g. "COMB_01"
    primary_section_id = Column(Integer, ForeignKey("sections.id"), nullable=True)
    primary_section_name = Column(String(50), nullable=False)  # e.g. "II CSBS-A"
    secondary_section_names = Column(JSON, nullable=False)  # e.g. ["II DS-A"]
    subject_code = Column(String(30), nullable=False)  # e.g. "PS"
    subject_name = Column(String(100), nullable=True)
    designated_room_id = Column(Integer, ForeignKey("rooms.id"), nullable=True)
    designated_room_code = Column(String(20), nullable=True)  # e.g. "NB607"
    room_capacity_needed = Column(Integer, default=72, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "code", name="uq_combined_cohorts_tenant_scope"),
    )

    primary_section = relationship("Section", foreign_keys=[primary_section_id])
    designated_room = relationship("Room", foreign_keys=[designated_room_id])
