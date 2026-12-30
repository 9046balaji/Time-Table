from sqlalchemy import Column, Integer, ForeignKey, ForeignKeyConstraint, JSON, UniqueConstraint, CheckConstraint, Index
from sqlalchemy.orm import relationship
from app.models.base import BaseModel
from app.models.constraints import TenantSetNullForeignKeyConstraint


class SectionSubject(BaseModel):
    __tablename__ = "section_subjects"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    section_id = Column(Integer, ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    
    lecture_slots_needed = Column(Integer, default=3, nullable=False)
    tutorial_slots_needed = Column(Integer, default=0, nullable=False)
    lab_slots_needed = Column(Integer, default=0, nullable=False)
    
    lecture_faculty_id = Column(Integer, ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True, index=True)
    tutorial_faculty_id = Column(Integer, ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True, index=True)
    lab_lead_faculty_id = Column(Integer, ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True, index=True)
    lab_co_faculty_ids = Column(JSON, nullable=True)  # List[int] of co-faculty IDs
    
    lab_consecutive_override = Column(Integer, nullable=True)

    __table_args__ = (
        Index("uq_section_subjects_inst_id", "institution_id", "id", unique=True),
        UniqueConstraint('institution_id', 'section_id', 'subject_id', name='uq_section_subject'),
        ForeignKeyConstraint(
            ["institution_id", "section_id"],
            ["sections.institution_id", "sections.id"],
            name="fk_sec_sub_section_composite",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["institution_id", "subject_id"],
            ["subjects.institution_id", "subjects.id"],
            name="fk_sec_sub_subject_composite",
            ondelete="CASCADE",
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "lecture_faculty_id"],
            ["faculty.institution_id", "faculty.id"],
            name="fk_sec_sub_lecfac_composite",
            set_null_columns=("lecture_faculty_id",),
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "tutorial_faculty_id"],
            ["faculty.institution_id", "faculty.id"],
            name="fk_sec_sub_tutfac_composite",
            set_null_columns=("tutorial_faculty_id",),
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "lab_lead_faculty_id"],
            ["faculty.institution_id", "faculty.id"],
            name="fk_sec_sub_labfac_composite",
            set_null_columns=("lab_lead_faculty_id",),
        ),
        CheckConstraint(
            "lecture_slots_needed BETWEEN 0 AND 168 AND lecture_slots_needed = CAST(lecture_slots_needed AS INTEGER)",
            name="ck_section_subject_lecture_slots_bounds",
        ),
        CheckConstraint(
            "tutorial_slots_needed BETWEEN 0 AND 168 AND tutorial_slots_needed = CAST(tutorial_slots_needed AS INTEGER)",
            name="ck_section_subject_tutorial_slots_bounds",
        ),
        CheckConstraint(
            "lab_slots_needed BETWEEN 0 AND 168 AND lab_slots_needed = CAST(lab_slots_needed AS INTEGER)",
            name="ck_section_subject_lab_slots_bounds",
        ),
    )

    section = relationship("Section", back_populates="section_subjects", foreign_keys=[section_id])
    subject = relationship("Subject", back_populates="section_subjects", foreign_keys=[subject_id])
    lecture_faculty = relationship("Faculty", foreign_keys=[lecture_faculty_id], back_populates="section_subjects_lecture")
    tutorial_faculty = relationship("Faculty", foreign_keys=[tutorial_faculty_id], back_populates="section_subjects_tutorial")
    lab_lead_faculty = relationship("Faculty", foreign_keys=[lab_lead_faculty_id], back_populates="section_subjects_lab_lead")
