from sqlalchemy import Column, String, Text, Integer, ForeignKey, ForeignKeyConstraint, Index, UniqueConstraint, func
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
        UniqueConstraint("institution_id", "id", name="uq_branches_inst_id"),
        ForeignKeyConstraint(
            ["institution_id", "dept_id"],
            ["departments.institution_id", "departments.id"],
            name="fk_branches_dept_composite",
            ondelete="RESTRICT",
        ),
    )

    department = relationship("Department", back_populates="branches", foreign_keys=[dept_id])
    sections = relationship("Section", back_populates="branch", foreign_keys="Section.branch_id")
