from sqlalchemy import CheckConstraint, Column, String, Integer, Boolean, Time, ForeignKey, ForeignKeyConstraint, UniqueConstraint, Index, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from app.models.base import BaseModel
from app.models.constraints import TenantSetNullForeignKeyConstraint


class InstitutionPeriodConfig(BaseModel):
    __tablename__ = "institution_period_config"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    academic_year_id = Column(Integer, nullable=True)
    shift_id = Column(String(20), default="REGULAR", nullable=False)
    shift_profile_id = Column(Integer, nullable=True, index=True)
    day = Column(String(3), nullable=False)
    period = Column(Integer, nullable=False)
    coordinate_span = Column(Integer, nullable=False, default=1, server_default="1")
    slot_label = Column(String(20), nullable=True)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    duration_minutes = Column(Integer, nullable=False)
    is_blocked = Column(Boolean, default=False, nullable=False)
    block_reason = Column(String(50), nullable=True)

    __table_args__ = (
        CheckConstraint("coordinate_span BETWEEN 1 AND 16", name="ck_period_config_coordinate_span"),
        CheckConstraint("NOT is_blocked OR coordinate_span = 1", name="ck_period_config_blocked_span_one"),
        Index("uq_period_config_global", "institution_id", "shift_id", "day", "period", unique=True, postgresql_where=academic_year_id.is_(None), sqlite_where=academic_year_id.is_(None)),
        Index("uq_period_config_year", "institution_id", "academic_year_id", "shift_id", "day", "period", unique=True, postgresql_where=academic_year_id.is_not(None), sqlite_where=academic_year_id.is_not(None)),
        ForeignKeyConstraint(
            ["institution_id", "academic_year_id"],
            ["academic_years.institution_id", "academic_years.id"],
            name="fk_period_config_year_tenant",
            ondelete="RESTRICT",
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "shift_profile_id"],
            ["calendar_shifts.institution_id", "calendar_shifts.id"],
            name="fk_period_config_shift_composite",
            set_null_columns=("shift_profile_id",),
        ),
    )


class InstitutionConstraintConfig(BaseModel):
    __tablename__ = "institution_constraint_config"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    constraint_code = Column(String(50), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    weight = Column(Integer, nullable=True)
    parameters = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "constraint_code", name="uq_institution_constraint"),
        ForeignKeyConstraint(
            ["institution_id", "constraint_code"],
            ["constraint_definitions.institution_id", "constraint_definitions.code"],
            name="fk_institution_constraint_config_tenant_code",
            ondelete="CASCADE",
        ),
    )


class InstitutionalMandatorySession(BaseModel):
    __tablename__ = "institutional_mandatory_sessions"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    session_type = Column(String(30), nullable=False)
    scope_type = Column(String(20), default="GLOBAL", nullable=False)
    scope_value = Column(String(50), nullable=True)
    lock_days = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    lock_periods = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    applies_to_subjects = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)


class ElectiveBasket(BaseModel):
    __tablename__ = "elective_baskets"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    academic_year_id = Column(Integer, ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False)
    code = Column(String(30), nullable=False)
    name = Column(String(100), nullable=False)
    year_level = Column(Integer, nullable=False)
    slots_per_week = Column(Integer, default=3, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "academic_year_id", "code", name="uq_elective_basket"),
        UniqueConstraint("institution_id", "id", name="uq_elective_baskets_inst_id"),
        ForeignKeyConstraint(
            ["institution_id", "academic_year_id"],
            ["academic_years.institution_id", "academic_years.id"],
            name="fk_elec_baskets_ay_composite",
            ondelete="RESTRICT",
        ),
    )


class ElectiveBasketSubject(BaseModel):
    __tablename__ = "elective_basket_subjects"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    basket_id = Column(Integer, ForeignKey("elective_baskets.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "basket_id", "subject_id", name="uq_basket_subject"),
        ForeignKeyConstraint(
            ["institution_id", "basket_id"],
            ["elective_baskets.institution_id", "elective_baskets.id"],
            name="fk_ebs_basket_composite",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["institution_id", "subject_id"],
            ["subjects.institution_id", "subjects.id"],
            name="fk_ebs_subject_composite",
            ondelete="CASCADE",
        ),
    )


class SectionBatch(BaseModel):
    __tablename__ = "section_batches"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    section_id = Column(Integer, ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    batch_name = Column(String(20), nullable=False)
    student_count = Column(Integer, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "section_id", "batch_name", name="uq_section_batch"),
        ForeignKeyConstraint(
            ["institution_id", "section_id"],
            ["sections.institution_id", "sections.id"],
            name="fk_sec_batches_section_composite",
            ondelete="CASCADE",
        ),
    )
