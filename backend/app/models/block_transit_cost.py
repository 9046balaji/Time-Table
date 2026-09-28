from sqlalchemy import Column, String, Integer
from app.models.base import BaseModel


class BlockTransitCost(BaseModel):
    __tablename__ = "block_transit_costs"

    from_block = Column(String(30), nullable=False, index=True)
    to_block = Column(String(30), nullable=False, index=True)
    penalty_cost = Column(Integer, default=0, nullable=False)
    walking_minutes = Column(Integer, default=0, nullable=False)
