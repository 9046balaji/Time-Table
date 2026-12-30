"""Tenant-scoped saved multi-section export profiles (replaces legacy COHORT_GROUPS)."""

from sqlalchemy import (
    Boolean,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    JSON,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.models.base import BaseModel


class ExportProfile(BaseModel):
    __tablename__ = "export_profiles"

    institution_id = Column(
        Integer,
        ForeignKey("institutions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    code = Column(String(40), nullable=False)
    name = Column(String(120), nullable=False)
    description = Column(String(255), nullable=True)
    section_ids = Column(
        JSON().with_variant(JSONB, "postgresql"),
        default=list,
        nullable=False,
    )
    is_active = Column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "code", name="uq_export_profiles_tenant_code"),
        UniqueConstraint("institution_id", "id", name="uq_export_profiles_inst_id"),
    )


class ExportProfileSection(BaseModel):
    """Normalized tenant-aware join table backing ExportProfile.section_ids (UE-09)."""

    __tablename__ = "export_profile_sections"

    institution_id = Column(
        Integer,
        ForeignKey("institutions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    export_profile_id = Column(Integer, nullable=False, index=True)
    section_id = Column(Integer, nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("export_profile_id", "section_id", name="uq_export_profile_sections_pair"),
        ForeignKeyConstraint(
            ["institution_id", "export_profile_id"],
            ["export_profiles.institution_id", "export_profiles.id"],
            name="fk_export_profile_sections_profile_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["institution_id", "section_id"],
            ["sections.institution_id", "sections.id"],
            name="fk_export_profile_sections_section_tenant",
            ondelete="RESTRICT",
        ),
    )
