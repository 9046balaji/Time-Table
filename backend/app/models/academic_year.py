from sqlalchemy import Column, String, Integer, Date, Boolean, Index, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class AcademicYear(BaseModel):
    __tablename__ = "academic_years"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    year = Column(Integer, nullable=False)
    semester = Column(Integer, nullable=False)
    label = Column(String(30), nullable=True)  # e.g., "2026-27 Sem I"
    is_current = Column(Boolean, default=False, nullable=False)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_academic_years_inst_id"),
        Index("uq_academic_years_tenant_scope", "institution_id", "year", "semester", unique=True),
        Index("uq_current_academic_period", "institution_id", "is_current", unique=True, postgresql_where=is_current.is_(True), sqlite_where=is_current.is_(True)),
    )

    sections = relationship("Section", back_populates="academic_year", foreign_keys="Section.academic_year_id")
    timetable_versions = relationship("TimetableVersion", back_populates="academic_year", foreign_keys="TimetableVersion.academic_year_id")
