from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.models.base import BaseModel


_JSON = JSON().with_variant(JSONB, "postgresql")


class CollegeWorkbookImportBatch(BaseModel):
    """Tenant-scoped, idempotent source workbook import and reconciliation record."""

    __tablename__ = "college_workbook_import_batches"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    source_fingerprint = Column(String(64), nullable=False)
    source_filename = Column(String(200), nullable=False)
    status = Column(String(20), nullable=False, default="IMPORTED")
    scope = Column(_JSON, nullable=False, default=dict)
    counts = Column(_JSON, nullable=False, default=dict)
    readme_metadata = Column(_JSON, nullable=False, default=list)
    diagnostics = Column(_JSON, nullable=False, default=list)

    records = relationship(
        "CollegeWorkbookImportRecord",
        back_populates="batch",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint("institution_id", "source_fingerprint", name="uq_college_import_tenant_fingerprint"),
        UniqueConstraint("institution_id", "id", name="uq_college_import_batch_tenant_id"),
        CheckConstraint(
            "status IN ('IMPORTED', 'RECONCILED', 'FAILED')",
            name="ck_college_import_batch_status",
        ),
        Index("ix_college_import_batches_created", "institution_id", "created_at"),
    )


class CollegeWorkbookImportRecord(BaseModel):
    """One traceable source row, retained independently from normalized master data."""

    __tablename__ = "college_workbook_import_records"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id = Column(Integer, nullable=False, index=True)
    worksheet = Column(String(60), nullable=False)
    source_row = Column(Integer, nullable=False)
    record_key = Column(String(200), nullable=True)
    payload = Column(_JSON, nullable=False)
    resolved_entity = Column(String(50), nullable=True)
    resolved_record_id = Column(Integer, nullable=True)
    generated_values = Column(_JSON, nullable=False, default=dict)

    batch = relationship("CollegeWorkbookImportBatch", back_populates="records", foreign_keys=[batch_id])

    __table_args__ = (
        UniqueConstraint("batch_id", "worksheet", "source_row", name="uq_college_import_record_source_row"),
        UniqueConstraint("institution_id", "id", name="uq_college_import_record_tenant_id"),
        ForeignKeyConstraint(
            ["institution_id", "batch_id"],
            ["college_workbook_import_batches.institution_id", "college_workbook_import_batches.id"],
            name="fk_college_import_record_tenant_batch",
            ondelete="CASCADE",
        ),
        Index("ix_college_import_records_sheet", "institution_id", "batch_id", "worksheet"),
    )


class CollegeSourceObservedDemand(BaseModel):
    """Observed section/subject requirements retained separately from approved curriculum."""

    __tablename__ = "college_source_observed_demand"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id = Column(Integer, nullable=False, index=True)
    section_id = Column(Integer, nullable=False)
    subject_id = Column(Integer, nullable=False)
    source_record_id = Column(Integer, nullable=False)
    observed_blocks = Column(Integer, nullable=False)
    observed_grid_positions = Column(Integer, nullable=False)
    lecture_positions = Column(Integer, nullable=False, default=0)
    tutorial_positions = Column(Integer, nullable=False, default=0)
    practical_positions = Column(Integer, nullable=False, default=0)
    unmarked_positions = Column(Integer, nullable=False, default=0)
    minor_positions = Column(Integer, nullable=False, default=0)
    observed_minutes_per_week = Column(Integer, nullable=False)
    approved_sessions_per_week = Column(Integer, nullable=True)
    approved_minutes_per_week = Column(Integer, nullable=True)
    status = Column(String(30), nullable=False, default="OBSERVED_ONLY")

    __table_args__ = (
        UniqueConstraint("institution_id", "batch_id", "section_id", "subject_id", name="uq_college_observed_demand_scope"),
        CheckConstraint("observed_blocks >= 0 AND observed_grid_positions >= 0 AND observed_minutes_per_week >= 0", name="ck_college_observed_demand_nonnegative"),
        CheckConstraint("status = 'OBSERVED_ONLY'", name="ck_college_observed_demand_status"),
        ForeignKeyConstraint(
            ["institution_id", "batch_id"],
            ["college_workbook_import_batches.institution_id", "college_workbook_import_batches.id"],
            name="fk_college_observed_demand_batch",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["institution_id", "section_id"],
            ["sections.institution_id", "sections.id"],
            name="fk_college_observed_demand_section",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "subject_id"],
            ["subjects.institution_id", "subjects.id"],
            name="fk_college_observed_demand_subject",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "source_record_id"],
            ["college_workbook_import_records.institution_id", "college_workbook_import_records.id"],
            name="fk_college_observed_demand_source_record",
            ondelete="RESTRICT",
        ),
        Index("ix_college_observed_demand_batch", "institution_id", "batch_id"),
    )


class CollegeSourceComponentDemand(BaseModel):
    """Component-level observed requirements with unapproved target fields left NULL."""

    __tablename__ = "college_source_component_demand"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id = Column(Integer, nullable=False, index=True)
    section_id = Column(Integer, nullable=False)
    subject_id = Column(Integer, nullable=False)
    source_record_id = Column(Integer, nullable=False)
    component_label = Column(String(100), nullable=False)
    observed_blocks = Column(Integer, nullable=False)
    observed_positions = Column(Integer, nullable=False)
    observed_minutes = Column(Integer, nullable=False)
    approved_blocks = Column(Integer, nullable=True)
    approved_minutes = Column(Integer, nullable=True)
    status = Column(String(40), nullable=False, default="OBSERVED_ONLY_PENDING_APPROVAL")
    source_anchors = Column(_JSON, nullable=False, default=list)

    __table_args__ = (
        UniqueConstraint("institution_id", "batch_id", "source_record_id", name="uq_college_component_demand_source"),
        CheckConstraint("observed_blocks >= 0 AND observed_positions >= 0 AND observed_minutes >= 0", name="ck_college_component_demand_nonnegative"),
        CheckConstraint("status = 'OBSERVED_ONLY_PENDING_APPROVAL'", name="ck_college_component_demand_status"),
        ForeignKeyConstraint(
            ["institution_id", "batch_id"],
            ["college_workbook_import_batches.institution_id", "college_workbook_import_batches.id"],
            name="fk_college_component_demand_batch",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["institution_id", "section_id"],
            ["sections.institution_id", "sections.id"],
            name="fk_college_component_demand_section",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "subject_id"],
            ["subjects.institution_id", "subjects.id"],
            name="fk_college_component_demand_subject",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "source_record_id"],
            ["college_workbook_import_records.institution_id", "college_workbook_import_records.id"],
            name="fk_college_component_demand_source_record",
            ondelete="RESTRICT",
        ),
        Index("ix_college_component_demand_batch", "institution_id", "batch_id"),
    )
