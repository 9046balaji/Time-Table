from sqlalchemy import Column, String, Text, Integer, ForeignKey, Index, func
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class Branch(BaseModel):
    __tablename__ = "branches"

    dept_id = Column(Integer, ForeignKey("departments.id"), nullable=False)
    code = Column(String(20), nullable=False, index=True)
    name = Column(Text, nullable=False)

    __table_args__ = (Index("uq_branch_code_normalized", func.upper(code), unique=True),)

    department = relationship("Department", back_populates="branches")
    sections = relationship("Section", back_populates="branch")
