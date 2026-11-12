from sqlalchemy import Column, String, Integer, Boolean, Text, ForeignKey, Index
from app.models.base import BaseModel


class ConstraintDefinition(BaseModel):
    __tablename__ = "constraint_definitions"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    code = Column(String(20), nullable=False)  # Matches the existing PostgreSQL column limit.
    name = Column(String(100), nullable=False)
    type = Column(String(10), nullable=False)  # HARD, SOFT
    category = Column(String(50), nullable=False, default="GENERAL")  # ROOM_EXCLUSIVITY, FACULTY_WORKLOAD, TEMPORAL_LOCK, etc.
    default_weight = Column(Integer, default=1000, nullable=False)
    weight = Column(Integer, default=1000, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    is_locked = Column(Boolean, default=True, nullable=False)  # Lock mechanism flag
    is_custom = Column(Boolean, default=False, nullable=False)
    description = Column(Text, nullable=True)
    parameters = Column(Text, nullable=True)  # JSON string payload for dynamic thresholds

    __table_args__ = (
        Index("uq_constraint_definitions_tenant_code", "institution_id", "code", unique=True),
    )

