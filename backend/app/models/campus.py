"""Phase 3 multi-campus hierarchy, calendar shift, and entity capability profile models."""

from datetime import time
from sqlalchemy import (
    Boolean,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from app.models.base import BaseModel
from app.models.constraints import TenantSetNullForeignKeyConstraint


class Campus(BaseModel):
    __tablename__ = "campuses"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    code = Column(String(30), nullable=False)
    name = Column(String(150), nullable=False)
    timezone = Column(String(50), nullable=True)
    address = Column(String(255), nullable=True)
    is_default = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "code", name="uq_campuses_tenant_code"),
        UniqueConstraint("institution_id", "id", name="uq_campuses_inst_id"),
    )


class Building(BaseModel):
    __tablename__ = "buildings"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    campus_id = Column(Integer, nullable=False, index=True)
    code = Column(String(30), nullable=False)
    name = Column(String(150), nullable=False)
    floors_count = Column(Integer, default=1, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "code", name="uq_buildings_tenant_code"),
        UniqueConstraint("institution_id", "id", name="uq_buildings_inst_id"),
        ForeignKeyConstraint(
            ["institution_id", "campus_id"],
            ["campuses.institution_id", "campuses.id"],
            name="fk_buildings_campus_composite",
            ondelete="CASCADE",
        ),
    )


class Program(BaseModel):
    __tablename__ = "programs"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    dept_id = Column(Integer, nullable=True, index=True)
    code = Column(String(30), nullable=False)
    name = Column(String(150), nullable=False)
    degree_level = Column(String(30), default="UG", nullable=False)  # UG, PG, INTEGRATED, DIPLOMA, DOCTORAL
    duration_years = Column(Integer, default=4, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "code", name="uq_programs_tenant_code"),
        UniqueConstraint("institution_id", "id", name="uq_programs_inst_id"),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "dept_id"],
            ["departments.institution_id", "departments.id"],
            name="fk_programs_department_tenant",
            set_null_columns=("dept_id",),
        ),
    )


class AcademicRegulation(BaseModel):
    __tablename__ = "academic_regulations"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    program_id = Column(Integer, nullable=True, index=True)
    code = Column(String(30), nullable=False)
    name = Column(String(150), nullable=False)
    min_weekly_periods = Column(Integer, default=20, nullable=False)
    max_weekly_periods = Column(Integer, default=48, nullable=False)
    default_lab_block_size = Column(Integer, default=2, nullable=False)
    max_lab_block_size = Column(Integer, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "code", name="uq_academic_regulations_tenant_code"),
        UniqueConstraint("institution_id", "id", name="uq_academic_regulations_inst_id"),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "program_id"],
            ["programs.institution_id", "programs.id"],
            name="fk_regulations_program_composite",
            set_null_columns=("program_id",),
        ),
    )


class CalendarShift(BaseModel):
    __tablename__ = "calendar_shifts"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    academic_year_id = Column(Integer, nullable=True)
    code = Column(String(20), nullable=False)  # REGULAR, MORNING, EVENING, WEEKEND
    name = Column(String(100), nullable=False)
    start_time = Column(Time, default=time(8, 15), nullable=False)
    end_time = Column(Time, default=time(16, 0), nullable=False)
    expected_working_days = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    expected_periods_by_day = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    is_default = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_calendar_shifts_inst_id"),
        Index("uq_calendar_shifts_global_code", "institution_id", "code", unique=True, postgresql_where=academic_year_id.is_(None), sqlite_where=academic_year_id.is_(None)),
        Index("uq_calendar_shifts_year_code", "institution_id", "academic_year_id", "code", unique=True, postgresql_where=academic_year_id.is_not(None), sqlite_where=academic_year_id.is_not(None)),
        ForeignKeyConstraint(
            ["institution_id", "academic_year_id"],
            ["academic_years.institution_id", "academic_years.id"],
            name="fk_calendar_shifts_year_tenant",
            ondelete="RESTRICT",
        ),
    )


class RoomProfile(BaseModel):
    """Normalized zero-downtime extension profile for multi-campus & capability metadata on rooms."""

    __tablename__ = "room_profiles"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    room_id = Column(Integer, nullable=False, index=True)
    campus_id = Column(Integer, nullable=True, index=True)
    building_id = Column(Integer, nullable=True, index=True)
    equipment_tags = Column(JSON().with_variant(JSONB, "postgresql"), default=list, nullable=False)
    is_ada_accessible = Column(Boolean, default=True, nullable=False)
    allowed_shift_codes = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "room_id", name="uq_room_profiles_inst_room"),
        ForeignKeyConstraint(
            ["institution_id", "room_id"],
            ["rooms.institution_id", "rooms.id"],
            name="fk_room_profiles_room_composite",
            ondelete="CASCADE",
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "campus_id"],
            ["campuses.institution_id", "campuses.id"],
            name="fk_room_profiles_campus_composite",
            set_null_columns=("campus_id",),
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "building_id"],
            ["buildings.institution_id", "buildings.id"],
            name="fk_room_profiles_building_composite",
            set_null_columns=("building_id",),
        ),
    )


class SectionProfile(BaseModel):
    """Normalized zero-downtime hierarchy & shift binding for student sections."""

    __tablename__ = "section_profiles"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    section_id = Column(Integer, nullable=False, index=True)
    campus_id = Column(Integer, nullable=True, index=True)
    program_id = Column(Integer, nullable=True, index=True)
    regulation_id = Column(Integer, nullable=True, index=True)
    shift_code = Column(String(20), default="REGULAR", nullable=False)
    shift_profile_id = Column(Integer, nullable=True, index=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "section_id", name="uq_section_profiles_inst_section"),
        ForeignKeyConstraint(
            ["institution_id", "section_id"],
            ["sections.institution_id", "sections.id"],
            name="fk_section_profiles_section_composite",
            ondelete="CASCADE",
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "shift_profile_id"],
            ["calendar_shifts.institution_id", "calendar_shifts.id"],
            name="fk_section_profiles_shift_composite",
            set_null_columns=("shift_profile_id",),
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "campus_id"],
            ["campuses.institution_id", "campuses.id"],
            name="fk_section_profiles_campus_composite",
            set_null_columns=("campus_id",),
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "program_id"],
            ["programs.institution_id", "programs.id"],
            name="fk_section_profiles_program_composite",
            set_null_columns=("program_id",),
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "regulation_id"],
            ["academic_regulations.institution_id", "academic_regulations.id"],
            name="fk_section_profiles_regulation_composite",
            set_null_columns=("regulation_id",),
        ),
    )


class SubjectProfile(BaseModel):
    """Normalized zero-downtime delivery modality & equipment requirements for courses."""

    __tablename__ = "subject_profiles"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = Column(Integer, nullable=False, index=True)
    delivery_modality = Column(String(30), default="THEORY", nullable=False)
    required_equipment_tags = Column(JSON().with_variant(JSONB, "postgresql"), default=list, nullable=False)
    lab_batch_required = Column(Boolean, default=False, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "subject_id", name="uq_subject_profiles_inst_subject"),
        ForeignKeyConstraint(
            ["institution_id", "subject_id"],
            ["subjects.institution_id", "subjects.id"],
            name="fk_subject_profiles_subject_composite",
            ondelete="CASCADE",
        ),
    )
