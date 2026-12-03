from sqlalchemy import Column, String, Integer, ForeignKey, ForeignKeyConstraint, UniqueConstraint, DateTime, func
from sqlalchemy.orm import relationship
from sqlalchemy.ext.hybrid import hybrid_property
from app.models.base import BaseModel


class TimetableEntryFaculty(BaseModel):
    __tablename__ = "timetable_entry_faculty"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    timetable_entry_id = Column(Integer, ForeignKey("timetable_entries.id", ondelete="CASCADE"), nullable=False, index=True)
    faculty_id = Column(Integer, ForeignKey("faculty.id", ondelete="CASCADE"), nullable=False, index=True)
    role_type = Column(String(20), default="LEAD", nullable=False)  # "LEAD", "CO_INSTRUCTOR", "TA"

    __table_args__ = (
        UniqueConstraint('institution_id', 'timetable_entry_id', 'faculty_id', name='uq_entry_faculty'),
        ForeignKeyConstraint(
            ["institution_id", "timetable_entry_id"],
            ["timetable_entries.institution_id", "timetable_entries.id"],
            name="fk_entry_fac_entry_composite",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["institution_id", "faculty_id"],
            ["faculty.institution_id", "faculty.id"],
            name="fk_entry_fac_faculty_composite",
            ondelete="CASCADE",
        ),
    )

    timetable_entry = relationship("TimetableEntry", back_populates="faculty_assignments", foreign_keys=[timetable_entry_id])
    faculty = relationship("Faculty", foreign_keys=[faculty_id])

    @hybrid_property
    def role(self):
        return self.role_type

    @role.setter
    def role(self, val):
        self.role_type = val

