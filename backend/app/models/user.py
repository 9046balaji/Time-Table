from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class User(BaseModel):
    __tablename__ = "users"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    dept_id = Column(Integer, nullable=True, index=True)
    email = Column(String(150), nullable=False)
    full_name = Column(String(150), nullable=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(30), default="STUDENT", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    must_change_password = Column(Boolean, default=False, server_default="false", nullable=False)
    password_updated_at = Column(DateTime(timezone=True), nullable=True)
    last_login_at = Column(DateTime(timezone=True), nullable=True)

    institution = relationship("Institution", back_populates="users")
    department = relationship("Department", foreign_keys=[dept_id], primaryjoin="and_(User.institution_id==Department.institution_id, User.dept_id==Department.id)", viewonly=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "email", name="uq_users_institution_email"),
        ForeignKeyConstraint(
            ["institution_id", "dept_id"],
            ["departments.institution_id", "departments.id"],
            name="fk_users_dept_composite",
        ),
    )

