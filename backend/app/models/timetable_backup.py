from sqlalchemy import Column, String, Text, Integer, Date, Boolean, ForeignKey, Index, DateTime, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func
from app.models.base import BaseModel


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
