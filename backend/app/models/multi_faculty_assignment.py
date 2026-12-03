from sqlalchemy import Column, String, Integer, ForeignKey, ForeignKeyConstraint, Index, JSON
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class MultiFacultyAssignment(BaseModel):
    __tablename__ = "multi_faculty_assignments"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    section_subject_id = Column(Integer, ForeignKey("section_subjects.id"), nullable=False)
    primary_faculty_id = Column(Integer, ForeignKey("faculty.id"), nullable=False)
    co_faculty_ids = Column(JSON, nullable=True)  # List of faculty IDs
    role = Column(String(50), default="LAB_CO_INSTRUCTORS", nullable=False)

    __table_args__ = (
        Index("uq_multi_faculty_assignments_inst_id", "institution_id", "id", unique=True),
        ForeignKeyConstraint(
            ["institution_id", "section_subject_id"],
            ["section_subjects.institution_id", "section_subjects.id"],
            name="fk_multi_faculty_section_subject_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["institution_id", "primary_faculty_id"],
            ["faculty.institution_id", "faculty.id"],
            name="fk_multi_faculty_primary_faculty_tenant",
            ondelete="RESTRICT",
        ),
    )

    section_subject = relationship("SectionSubject", foreign_keys=[section_subject_id])
    primary_faculty = relationship("Faculty", foreign_keys=[primary_faculty_id])
