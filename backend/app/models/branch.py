from sqlalchemy import Column, String, Text, Integer, ForeignKey, Index, func
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class Branch(BaseModel):
    __tablename__ = "branches"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    dept_id = Column(Integer, ForeignKey("departments.id"), nullable=False)
    code = Column(String(20), nullable=False, index=True)
    name = Column(Text, nullable=False)

    __table_args__ = (
        Index("uq_branches_tenant_scope", institution_id, func.upper(code), unique=True),
    )

    department = relationship("Department", back_populates="branches")
    sections = relationship("Section", back_populates="branch")
