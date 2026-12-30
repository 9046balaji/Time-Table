from sqlalchemy import Column, String, Integer, Time, Boolean, UniqueConstraint, ForeignKey, ForeignKeyConstraint, Index, CheckConstraint
from sqlalchemy.orm import relationship
from app.models.base import BaseModel
from app.models.constraints import TenantSetNullForeignKeyConstraint


class TimeSlot(BaseModel):
    __tablename__ = "time_slots"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    # NULL-year rows are institution-wide calendar defaults. Year-scoped rows
    # bind to the academic period and shift that generated their version.
    academic_year_id = Column(Integer, nullable=True)
    shift_code = Column(String(20), nullable=False, default="REGULAR", server_default="REGULAR")
    shift_profile_id = Column(Integer, nullable=True, index=True)
    day = Column(String(3), nullable=False, index=True)  # "MON".."SUN"
    period = Column(Integer, nullable=True)  # Dynamic teaching period; NULL for break/lunch
    coordinate_span = Column(Integer, nullable=False, default=1, server_default="1")
    slot_label = Column(String(20), nullable=True)  # "P1", "TEA BREAK", "LUNCH"
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    is_blocked = Column(Boolean, default=False, nullable=False)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_time_slots_inst_id"),
        CheckConstraint(
            "academic_year_id IS NULL OR length(trim(shift_code)) > 0",
            name="chk_time_slots_year_shift_code",
        ),
        CheckConstraint("coordinate_span BETWEEN 1 AND 16", name="ck_time_slots_coordinate_span"),
        CheckConstraint("NOT is_blocked OR coordinate_span = 1", name="ck_time_slots_blocked_span_one"),
        Index(
            "uq_time_slots_tenant_scope",
            "institution_id", "shift_code", "day", "period",
            unique=True,
            postgresql_where=academic_year_id.is_(None) & period.is_not(None),
            sqlite_where=academic_year_id.is_(None) & period.is_not(None),
        ),
        Index(
            "uq_time_slots_year_shift_coordinate",
            "institution_id", "academic_year_id", "shift_code", "day", "period",
            unique=True,
            postgresql_where=academic_year_id.is_not(None) & period.is_not(None),
            sqlite_where=academic_year_id.is_not(None) & period.is_not(None),
        ),
        Index(
            "uq_time_slots_year_shift_break_interval",
            "institution_id", "academic_year_id", "shift_code", "day", "start_time", "end_time",
            unique=True,
            postgresql_where=academic_year_id.is_not(None) & period.is_(None),
            sqlite_where=academic_year_id.is_not(None) & period.is_(None),
        ),
        ForeignKeyConstraint(
            ["institution_id", "academic_year_id"],
            ["academic_years.institution_id", "academic_years.id"],
            name="fk_time_slots_year_tenant",
            ondelete="RESTRICT",
        ),
        TenantSetNullForeignKeyConstraint(
            ["institution_id", "shift_profile_id"],
            ["calendar_shifts.institution_id", "calendar_shifts.id"],
            name="fk_time_slots_shift_composite",
            set_null_columns=("shift_profile_id",),
        ),
    )

    timetable_entries = relationship("TimetableEntry", back_populates="time_slot", foreign_keys="TimetableEntry.time_slot_id")
