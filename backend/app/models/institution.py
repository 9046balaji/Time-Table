from sqlalchemy import Column, String, Integer, Boolean, Time, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class Institution(BaseModel):
    __tablename__ = "institutions"

    name = Column(String(200), nullable=False)
    short_name = Column(String(50), nullable=False, unique=True)
    domain = Column(String(100), unique=True, nullable=True)
    country = Column(String(60), default="India", nullable=True)
    timezone = Column(String(50), default="Asia/Kolkata", nullable=True)
    academic_year_start_month = Column(Integer, default=7, nullable=True)
    working_days = Column(JSON().with_variant(JSONB, "postgresql"), default=["MON", "TUE", "WED", "THU", "FRI", "SAT"], nullable=False)
    daily_periods = Column(Integer, default=8, nullable=False)
    period_duration_minutes = Column(Integer, default=50, nullable=False)
    morning_start = Column(Time, nullable=False)
    lunch_start = Column(Time, nullable=True)
    lunch_end = Column(Time, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
