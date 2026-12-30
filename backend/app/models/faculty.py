from sqlalchemy import Column, String, Text, Integer, Boolean, ForeignKey, ForeignKeyConstraint, JSON, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class Faculty(BaseModel):
    __tablename__ = "faculty"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    dept_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    employee_id = Column(String(30), index=True, nullable=True)
    name = Column(Text, nullable=False, index=True)
    designation = Column(String(50), default="Assistant Professor", nullable=False)
    cadre = Column(String(60), nullable=True)
    admin_role = Column(String(60), nullable=True)
    relief_hours = Column(Integer, default=0, nullable=False)
    max_hours_per_week = Column(Integer, default=16, nullable=False)
    max_daily_classes = Column(Integer, default=5, nullable=False)
    phone = Column(String(30), default="N/A", nullable=True)
    email = Column(String(100), nullable=True)
    is_external = Column(Boolean, default=False, nullable=False)
    is_lab_only = Column(Boolean, default=False, nullable=False)
    aliases = Column(JSON().with_variant(JSONB, "postgresql"), default=list, nullable=True)
    # Institution-wide allow-list format: {"MON": [1, 2, ..., 16], "TUE": [...]}
    # Only listed weekdays are restricted; an empty array blocks that weekday.
    # NULL/{} and omitted weekdays mean unrestricted availability. Periods are
    # coordinate numbers, so the same rule applies across years and shifts.
    availability = Column(JSON, nullable=True)
    # Ordered subject codes (best to lower preference), stored as advisory
    # evidence; the current CP-SAT path does not apply SC-03 to these codes.
    subject_preferences = Column(JSON, nullable=True, default=list)

    department = relationship("Department", back_populates="faculty_members", foreign_keys=[dept_id])
    section_subjects_lecture = relationship("SectionSubject", back_populates="lecture_faculty", foreign_keys="SectionSubject.lecture_faculty_id")
    section_subjects_tutorial = relationship("SectionSubject", back_populates="tutorial_faculty", foreign_keys="SectionSubject.tutorial_faculty_id")
    section_subjects_lab_lead = relationship("SectionSubject", back_populates="lab_lead_faculty", foreign_keys="SectionSubject.lab_lead_faculty_id")

    __table_args__ = (
        UniqueConstraint("institution_id", "employee_id", name="uq_faculty_tenant_scope"),
        UniqueConstraint("institution_id", "id", name="uq_faculty_inst_id"),
        ForeignKeyConstraint(
            ["institution_id", "dept_id"],
            ["departments.institution_id", "departments.id"],
            name="fk_faculty_dept_composite",
            ondelete="RESTRICT",
        ),
    )
