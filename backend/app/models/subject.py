from sqlalchemy import Column, String, Text, Integer, Boolean, ForeignKey, ForeignKeyConstraint, JSON, UniqueConstraint
from sqlalchemy.orm import relationship, synonym
from app.models.base import BaseModel


class Subject(BaseModel):
    __tablename__ = "subjects"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    dept_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    code = Column(String(30), nullable=False, index=True)
    full_name = Column(Text, nullable=False)
    lecture_hours = Column(Integer, default=3, nullable=False)
    tutorial_hours = Column(Integer, default=0, nullable=False)
    lab_hours = Column(Integer, default=0, nullable=False)
    is_lab = Column(Boolean, default=False, nullable=False)
    gpu_required = Column(Boolean, default=False, nullable=False)
    slot_type = Column(String(20), default="L", nullable=False)
    # Values: "L", "T", "P", "LIBRARY", "IIC", "SL_EL", "OE", "CRT", "IDP", "M_H"
    requires_consecutive = Column(Integer, nullable=True)
    title_aliases = Column(JSON, nullable=True)

    department = relationship("Department", back_populates="subjects", foreign_keys=[dept_id])
    section_subjects = relationship("SectionSubject", back_populates="subject", foreign_keys="SectionSubject.subject_id")
    timetable_entries = relationship("TimetableEntry", back_populates="subject", foreign_keys="TimetableEntry.subject_id")

    # Synonyms for backwards compatibility with legacy services and tests
    name = synonym("full_name")
    subject_type = synonym("slot_type")

    __table_args__ = (
        UniqueConstraint("institution_id", "code", name="uq_subjects_tenant_scope"),
        # Matches the tenant-scoped candidate key already created by the
        # Phase 1B migration and permits composite tenant-safe foreign keys.
        UniqueConstraint("institution_id", "id", name="uq_subjects_inst_id"),
        ForeignKeyConstraint(
            ["institution_id", "dept_id"],
            ["departments.institution_id", "departments.id"],
            name="fk_subjects_dept_composite",
            ondelete="RESTRICT",
        ),
    )

