from sqlalchemy import Column, String, Text, Integer, Date, Boolean, ForeignKey, ForeignKeyConstraint, JSON, UniqueConstraint, Index, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.ext.hybrid import hybrid_property
from app.models.base import BaseModel


class TimetableVersion(BaseModel):
    __tablename__ = "timetable_versions"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    academic_year_id = Column(Integer, ForeignKey("academic_years.id"), nullable=False)
    version_label = Column(String(20), nullable=False, index=True)  # "V5", "AUTO-V6"
    valid_from = Column(Date, nullable=True)
    is_current = Column(Boolean, default=False, nullable=False)
    solver_run_id = Column(Integer, nullable=True)
    source = Column(String(20), default="MANUAL", nullable=False)  # "MANUAL", "SOLVER", "IMPORTED"
    notes = Column(Text, nullable=True)
    period_config_snapshot = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    constraint_config_snapshot = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    # Nullable, immutable canonical calendar/session sidecar. Legacy versions
    # remain NULL until explicitly created through the P04 bridge.
    session_contract_snapshot = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)

    __table_args__ = (
        Index('uq_active_version_per_institution_year', 'institution_id', 'academic_year_id', unique=True, postgresql_where=(is_current == True), sqlite_where=(is_current == True)),
        UniqueConstraint("institution_id", "id", name="uq_timetable_versions_inst_id"),
        ForeignKeyConstraint(
            ["institution_id", "solver_run_id"],
            ["solver_runs.institution_id", "solver_runs.id"],
            name="fk_timetable_versions_solver_run_tenant",
        ),
    )

    academic_year = relationship("AcademicYear", back_populates="timetable_versions")
    solver_run = relationship(
        "SolverRun",
        back_populates="timetable_versions",
        foreign_keys=[solver_run_id],
        primaryjoin="and_(TimetableVersion.institution_id == SolverRun.institution_id, TimetableVersion.solver_run_id == SolverRun.id)",
    )
    entries = relationship("TimetableEntry", back_populates="timetable_version")

    @hybrid_property
    def version_number(self):
        return self.version_label

    @version_number.setter
    def version_number(self, val):
        self.version_label = val

    @hybrid_property
    def name(self):
        return self.version_label

    @name.setter
    def name(self, val):
        self.version_label = val


class TimetableEntry(BaseModel):
    __tablename__ = "timetable_entries"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    timetable_version_id = Column(Integer, ForeignKey("timetable_versions.id", ondelete="CASCADE"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=True, index=True)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True, index=True)
    time_slot_id = Column(Integer, ForeignKey("time_slots.id"), nullable=False, index=True)
    faculty_ids = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)  # List[int]: [lead_id, co1_id, co2_id]
    entry_type = Column(String(20), default="L", nullable=False)
    # Values: "L", "T", "P", "LIBRARY", "IIC", "SL_EL", "OE", "CRT", "IDP", "M_H", "PROJECT", "BREAK", "LUNCH"
    is_global_sync = Column(Boolean, default=False, nullable=False)
    span_periods = Column(Integer, default=1, nullable=False)
    raw_subject_text = Column(String(100), nullable=True)
    raw_room_text = Column(String(50), nullable=True)
    version_token = Column(Integer, default=1, nullable=False)  # Optimistic Concurrency Control (OCC) token

    __table_args__ = (
        UniqueConstraint('institution_id', 'timetable_version_id', 'section_id', 'time_slot_id', name='uq_entry_section_slot'),
        Index('idx_tt_entries_room_slot', 'timetable_version_id', 'room_id', 'time_slot_id'),
        Index('idx_tt_entries_section_slot', 'timetable_version_id', 'section_id', 'time_slot_id'),
        Index('idx_tt_entries_covering', 'timetable_version_id', 'section_id', 'time_slot_id'),
        Index('idx_tt_entries_room_version', 'room_id', 'timetable_version_id', 'time_slot_id'),
        Index('idx_tt_entries_faculty_ids_gin', 'faculty_ids', postgresql_using='gin', postgresql_ops={'faculty_ids': 'jsonb_path_ops'}),
        CheckConstraint("span_periods BETWEEN 1 AND 4", name="chk_span_periods_range"),
    )

    timetable_version = relationship("TimetableVersion", back_populates="entries")
    section = relationship("Section", back_populates="timetable_entries")
    subject = relationship("Subject", back_populates="timetable_entries")
    room = relationship("Room", back_populates="timetable_entries")
    time_slot = relationship("TimeSlot", back_populates="timetable_entries")
    faculty_assignments = relationship("TimetableEntryFaculty", back_populates="timetable_entry", cascade="all, delete-orphan")

    @hybrid_property
    def version_id(self):
        return self.timetable_version_id

    @version_id.setter
    def version_id(self, val):
        self.timetable_version_id = val
