from sqlalchemy import Column, String, Integer, Boolean, ForeignKey, ForeignKeyConstraint, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.ext.hybrid import hybrid_property
from app.models.base import BaseModel


class Section(BaseModel):
    __tablename__ = "sections"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False)
    year_level = Column(Integer, nullable=False, default=2)  # Positive institution-owned academic level; no global duration is assumed.
    label = Column(String(50), nullable=False)  # "A", "B", "C", "II MSC (DS)", etc.
    name = Column(String(50), nullable=False, index=True)  # "II AIML-A"

    strength = Column(Integer, default=60, nullable=False)
    whatsapp_chat_id = Column(String(64), nullable=True)
    academic_year_id = Column(Integer, ForeignKey("academic_years.id"), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint('institution_id', 'branch_id', 'year_level', 'label', 'academic_year_id', name='uq_sections_tenant_scope'),
        UniqueConstraint("institution_id", "id", name="uq_sections_inst_id"),
        ForeignKeyConstraint(
            ["institution_id", "branch_id"],
            ["branches.institution_id", "branches.id"],
            name="fk_sections_branch_composite",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "academic_year_id"],
            ["academic_years.institution_id", "academic_years.id"],
            name="fk_sections_academic_year_composite",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "anchor_room_id"],
            ["rooms.institution_id", "rooms.id"],
            name="fk_sections_anchor_room_tenant",
            ondelete="RESTRICT",
        ),
    )

    anchor_room_id = Column(Integer, ForeignKey("rooms.id"), nullable=True)
    anchor_room_code = Column(String(20), nullable=True)

    branch = relationship("Branch", back_populates="sections", foreign_keys=[branch_id])
    academic_year = relationship("AcademicYear", back_populates="sections", foreign_keys=[academic_year_id])
    section_subjects = relationship("SectionSubject", back_populates="section", cascade="all, delete-orphan", passive_deletes=True, foreign_keys="SectionSubject.section_id")
    timetable_entries = relationship("TimetableEntry", back_populates="section", cascade="all, delete-orphan", passive_deletes=True, foreign_keys="TimetableEntry.section_id")
    anchor_room = relationship("Room", foreign_keys=[anchor_room_id])

    @hybrid_property
    def year(self):
        return self.year_level

    @year.setter
    def year(self, val):
        self.year_level = val

    @hybrid_property
    def student_count(self):
        return self.strength

    @student_count.setter
    def student_count(self, val):
        self.strength = val
