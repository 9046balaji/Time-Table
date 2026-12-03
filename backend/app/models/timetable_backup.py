from sqlalchemy import Column, String, Text, Integer, Date, Boolean, ForeignKey, ForeignKeyConstraint, Index, DateTime, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func
from app.models.base import BaseModel
from app.models.constraints import TenantSetNullForeignKeyConstraint


class TimetableVersionBackup(BaseModel):
    __tablename__ = "timetable_versions_backup"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    original_version_id = Column(Integer, nullable=False, index=True)
    version_label = Column(String(50), nullable=False)
    academic_year_id = Column(Integer, nullable=False)
    valid_from = Column(Date, nullable=True)
    source = Column(String(50), default="MANUAL", nullable=False)
    notes = Column(Text, nullable=True)
    slots_count = Column(Integer, default=0, nullable=False)
    deleted_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    deleted_by = Column(String(100), default="Coordinator", nullable=False)
    snapshot_data = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Preserve the immutable provenance/configuration contract of the original
    # timetable version when it is archived. solver_run_id is deliberately a
    # scalar historical reference rather than a foreign key: the backup must
    # remain readable if operational solver-run retention changes later.
    solver_run_id = Column(Integer, nullable=True)
    period_config_snapshot = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    constraint_config_snapshot = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    session_contract_snapshot = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)

    __table_args__ = (
        Index("uq_timetable_versions_backup_inst_id", "institution_id", "id", unique=True),
        ForeignKeyConstraint(
            ["institution_id", "academic_year_id"],
            ["academic_years.institution_id", "academic_years.id"],
            name="fk_versions_backup_academic_year_tenant",
            ondelete="RESTRICT",
        ),
    )


class TimetableEntryBackup(BaseModel):
    __tablename__ = "timetable_entries_backup"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    backup_version_id = Column(Integer, ForeignKey("timetable_versions_backup.id", ondelete="CASCADE"), nullable=False, index=True)
    original_entry_id = Column(Integer, nullable=True)
    section_id = Column(Integer, nullable=False)
    subject_id = Column(Integer, nullable=True)
    room_id = Column(Integer, nullable=True)
    time_slot_id = Column(Integer, nullable=False)
    faculty_ids = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    entry_type = Column(String(20), default="L", nullable=False)
    is_global_sync = Column(Boolean, default=False, nullable=False)
    span_periods = Column(Integer, default=1, nullable=False)
    raw_subject_text = Column(String(100), nullable=True)
    raw_room_text = Column(String(50), nullable=True)
    faculty_mappings = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)

    __table_args__ = (
        Index("uq_timetable_entries_backup_inst_id", "institution_id", "id", unique=True),
        ForeignKeyConstraint(
            ["institution_id", "backup_version_id"],
            ["timetable_versions_backup.institution_id", "timetable_versions_backup.id"],
            name="fk_entries_backup_version_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["institution_id", "section_id"],
            ["sections.institution_id", "sections.id"],
            name="fk_entries_backup_section_tenant",
            ondelete="RESTRICT",
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "subject_id"],
            ["subjects.institution_id", "subjects.id"],
            name="fk_entries_backup_subject_tenant",
            set_null_columns=("subject_id",),
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "room_id"],
            ["rooms.institution_id", "rooms.id"],
            name="fk_entries_backup_room_tenant",
            set_null_columns=("room_id",),
        ),
        ForeignKeyConstraint(
            ["institution_id", "time_slot_id"],
            ["time_slots.institution_id", "time_slots.id"],
            name="fk_entries_backup_slot_tenant",
            ondelete="RESTRICT",
        ),
    )
