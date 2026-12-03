"""Tenant-scoped faculty competence ratings for subject components."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
)

from app.models.base import BaseModel


class FacultySubjectCompetency(BaseModel):
    __tablename__ = "faculty_subject_competencies"

    institution_id = Column(
        Integer,
        ForeignKey("institutions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    faculty_id = Column(Integer, nullable=False)
    subject_id = Column(Integer, nullable=False)
    component = Column(String(1), nullable=False)
    rating = Column(Float, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "institution_id",
            "faculty_id",
            "subject_id",
            "component",
            name="uq_faculty_subject_competency_key",
        ),
        ForeignKeyConstraint(
            ["institution_id", "faculty_id"],
            ["faculty.institution_id", "faculty.id"],
            name="fk_faculty_subject_competency_faculty_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["institution_id", "subject_id"],
            ["subjects.institution_id", "subjects.id"],
            name="fk_faculty_subject_competency_subject_tenant",
            ondelete="CASCADE",
        ),
        CheckConstraint("component IN ('L', 'T', 'P')", name="ck_faculty_subject_competency_component"),
        CheckConstraint("rating IN (0.0, 0.7, 1.0)", name="ck_faculty_subject_competency_rating"),
    )
