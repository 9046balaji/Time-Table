from sqlalchemy import Column, String, Integer, ForeignKey, ForeignKeyConstraint, JSON, Text, Index
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class ClashReport(BaseModel):
    __tablename__ = "clash_reports"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    timetable_version_id = Column(Integer, nullable=False, index=True)
    clash_type = Column(String(50), nullable=False)  # ROOM, FACULTY, STUDENT_GAP, BREAK_VIOLATION
    day = Column(String(10), nullable=False)
    period_id = Column(Integer, nullable=False)
    room_id = Column(Integer, nullable=True, index=True)
    section_a_id = Column(Integer, nullable=True)
    section_b_id = Column(Integer, nullable=True)
    severity = Column(String(20), default="HARD", nullable=False)  # HARD, SOFT
    details = Column(JSON, nullable=True)
    message = Column(Text, nullable=False)

    __table_args__ = (
        Index('idx_clash_reports_version_type', 'timetable_version_id', 'clash_type'),
        ForeignKeyConstraint(
            ["institution_id", "timetable_version_id"],
            ["timetable_versions.institution_id", "timetable_versions.id"],
            name="fk_clash_version_composite",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["institution_id", "room_id"],
            ["rooms.institution_id", "rooms.id"],
            name="fk_clash_room_composite",
        ),
        ForeignKeyConstraint(
            ["institution_id", "section_a_id"],
            ["sections.institution_id", "sections.id"],
            name="fk_clash_section_a_composite",
        ),
        ForeignKeyConstraint(
            ["institution_id", "section_b_id"],
            ["sections.institution_id", "sections.id"],
            name="fk_clash_section_b_composite",
        ),
    )

    timetable_version = relationship(
        "TimetableVersion",
        foreign_keys=[timetable_version_id],
        primaryjoin="and_(ClashReport.institution_id == TimetableVersion.institution_id, ClashReport.timetable_version_id == TimetableVersion.id)",
    )
    room = relationship(
        "Room",
        foreign_keys=[room_id],
        primaryjoin="and_(ClashReport.institution_id == Room.institution_id, ClashReport.room_id == Room.id)",
    )
    section_a = relationship(
        "Section",
        foreign_keys=[section_a_id],
        primaryjoin="and_(ClashReport.institution_id == Section.institution_id, ClashReport.section_a_id == Section.id)",
    )
    section_b = relationship(
        "Section",
        foreign_keys=[section_b_id],
        primaryjoin="and_(ClashReport.institution_id == Section.institution_id, ClashReport.section_b_id == Section.id)",
    )
