from sqlalchemy import Column, String, Integer, Boolean, ForeignKey, ForeignKeyConstraint, JSON, Index, UniqueConstraint, func
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class Room(BaseModel):
    __tablename__ = "rooms"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    dept_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    code = Column(String(20), index=True, nullable=False)
    room_type = Column(String(30), default="classroom", nullable=False)
    # Values: "classroom", "computer_lab", "gpu_lab", "project_room", "seminar_hall", "external"
    capacity = Column(Integer, default=60, nullable=False)
    floor = Column(String(10), nullable=True)  # "6", "5", "AFTF", "AFF", "NB"
    block = Column(String(30), default="U-Block", nullable=False)
    gpu_capable = Column(Boolean, default=False, nullable=False)
    is_available = Column(Boolean, default=True, nullable=False)
    aliases = Column(JSON, nullable=True)  # e.g. ["607", "NB607"]

    department = relationship("Department", back_populates="rooms", foreign_keys=[dept_id])
    timetable_entries = relationship("TimetableEntry", back_populates="room", foreign_keys="TimetableEntry.room_id")

    __table_args__ = (
        Index("uq_rooms_tenant_scope", institution_id, func.upper(code), unique=True),
        UniqueConstraint("institution_id", "id", name="uq_rooms_inst_id"),
        ForeignKeyConstraint(
            ["institution_id", "dept_id"],
            ["departments.institution_id", "departments.id"],
            name="fk_rooms_dept_composite",
            ondelete="RESTRICT",
        ),
    )
