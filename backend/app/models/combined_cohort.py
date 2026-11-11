from sqlalchemy import Column, String, Integer, Boolean, ForeignKey, ForeignKeyConstraint, JSON, UniqueConstraint
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class CombinedCohort(BaseModel):
    __tablename__ = "combined_cohorts"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    code = Column(String(50), index=True, nullable=False)  # e.g. "COMB_01"
    primary_section_id = Column(Integer, nullable=True)
    primary_section_name = Column(String(50), nullable=False)  # e.g. "II CSBS-A"
    secondary_section_names = Column(JSON, nullable=False)  # e.g. ["II DS-A"]
    subject_code = Column(String(30), nullable=False)  # e.g. "PS"
    subject_name = Column(String(100), nullable=True)
    designated_room_id = Column(Integer, nullable=True)
    designated_room_code = Column(String(20), nullable=True)  # e.g. "NB607"
    room_capacity_needed = Column(Integer, default=72, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "code", name="uq_combined_cohorts_tenant_scope"),
        ForeignKeyConstraint(
            ["institution_id", "primary_section_id"],
            ["sections.institution_id", "sections.id"],
            name="fk_combined_cohorts_primary_section_tenant",
        ),
        ForeignKeyConstraint(
            ["institution_id", "designated_room_id"],
            ["rooms.institution_id", "rooms.id"],
            name="fk_combined_cohorts_designated_room_tenant",
        ),
    )

    primary_section = relationship(
        "Section",
        foreign_keys=[primary_section_id],
        primaryjoin="and_(CombinedCohort.institution_id == Section.institution_id, CombinedCohort.primary_section_id == Section.id)",
    )
    designated_room = relationship(
        "Room",
        foreign_keys=[designated_room_id],
        primaryjoin="and_(CombinedCohort.institution_id == Room.institution_id, CombinedCohort.designated_room_id == Room.id)",
    )
