from sqlalchemy import BigInteger, CheckConstraint, Column, DateTime, Integer, func

from app.core.database import Base


class InstitutionSourceRevision(Base):
    """Monotonic tenant counter bumped by DB triggers on solver-source changes."""

    __tablename__ = "institution_source_revisions"

    institution_id = Column(
        Integer,
        primary_key=True,
        nullable=False,
    )
    revision = Column(BigInteger, nullable=False, default=0, server_default="0")
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("revision >= 0", name="ck_institution_source_revision_nonnegative"),
    )
