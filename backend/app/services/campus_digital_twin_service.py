import time
import math
import logging
from typing import Dict, List, Any, Optional, Set, Tuple
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class CampusNode(BaseModel):
    room_code: str
    block: str  # "New Block" or "Applied Facilities"
    floor: int
    capacity: int
    is_lab: bool = False
    connected_neighbors: List[str] = Field(default_factory=list)


class PredictiveOccupancyForecast(BaseModel):
    room_code: str
    current_headcount: float
    forecasted_headcount_30m: float
    capacity: int
    utilization_pct: float
    status: str  # "OPTIMAL", "UNDERUTILIZED", "OVERCROWDED", "GHOST_PREDICTED"
    recommendation: str


class CampusDigitalTwinService:
    """
    Spatio-Temporal Campus Graph Digital Twin Service.
    
    Models campus buildings, inter-room corridors, and pedestrian flow dynamics
    to forecast classroom occupancy 30 minutes in advance and proactively reclaim
    ghost-booked venues.
    """

    # Static Campus Graph Topology
    CAMPUS_NODES: Dict[str, CampusNode] = {
        # New Block (Classrooms & Labs)
        "601": CampusNode(room_code="601", block="New Block", floor=6, capacity=60, connected_neighbors=["602", "604"]),
        "602": CampusNode(room_code="602", block="New Block", floor=6, capacity=60, connected_neighbors=["601", "604"]),
        "604": CampusNode(room_code="604", block="New Block", floor=6, capacity=60, connected_neighbors=["601", "602", "607"]),
        "607": CampusNode(room_code="607", block="New Block", floor=6, capacity=70, connected_neighbors=["604", "611"]),
        "611": CampusNode(room_code="611", block="New Block", floor=6, capacity=60, connected_neighbors=["607", "615"]),
        "615": CampusNode(room_code="615", block="New Block", floor=6, capacity=60, connected_neighbors=["611", "619"]),
        "619": CampusNode(room_code="619", block="New Block", floor=6, capacity=60, connected_neighbors=["615"]),
        # Applied Facilities (Labs & Specialized Centers)
        "AFTF-12": CampusNode(room_code="AFTF-12", block="Applied Facilities", floor=2, capacity=40, is_lab=True, connected_neighbors=["AFTF-13"]),
        "AFTF-13": CampusNode(room_code="AFTF-13", block="Applied Facilities", floor=2, capacity=40, is_lab=True, connected_neighbors=["AFTF-12", "AFTF-14"]),
        "AFTF-14": CampusNode(room_code="AFTF-14", block="Applied Facilities", floor=2, capacity=40, is_lab=True, connected_neighbors=["AFTF-13"]),
    }

    @classmethod
    def get_spatial_distance(cls, room1: str, room2: str) -> float:
        """Computes Euclidean transit distance (meters) between two campus venues."""
        n1 = cls.CAMPUS_NODES.get(room1.upper())
        n2 = cls.CAMPUS_NODES.get(room2.upper())
        if not n1 or not n2:
            return 100.0  # Default nominal campus distance

        if n1.room_code == n2.room_code:
            return 0.0

        # Base horizontal walk
        dist = 0.0
        if n1.block != n2.block:
            dist += 350.0  # 350 meters inter-block campus walk
        else:
            dist += 25.0  # Intra-floor corridor average

        # Vertical stairs/elevator elevation (approx 4 meters per floor)
        floor_diff = abs(n1.floor - n2.floor)
        dist += floor_diff * 20.0
        return dist

    @classmethod
    def forecast_occupancy(
        cls,
        current_headcounts: Dict[str, float],
        scheduled_enrollments: Dict[str, int],
        forecast_horizon_minutes: int = 30
    ) -> List[PredictiveOccupancyForecast]:
        """
        Runs spatio-temporal diffusion to forecast classroom headcounts.
        """
        forecasts = []

        for code, node in cls.CAMPUS_NODES.items():
            curr_val = float(current_headcounts.get(code, 0.0))
            sched_val = scheduled_enrollments.get(code, 0)

            # Spatio-temporal spatial smoothing across adjacent rooms
            neighbor_sum = sum(float(current_headcounts.get(nbr, 0.0)) for nbr in node.connected_neighbors)
            neighbor_avg = neighbor_sum / max(len(node.connected_neighbors), 1)

            # Weight current reading (60%), scheduled expectation (30%), and spatial neighbor flow (10%)
            # If current headcount is near zero despite a scheduled class (curr_val < 5.0), the sensor confirms
            # near-absence, so we do not artificially inflate forecasted attendance with scheduled expectation
            if sched_val > 0 and curr_val < 5.0:
                forecasted = round((0.80 * curr_val) + (0.20 * neighbor_avg), 1)
            elif sched_val > 0:
                forecasted = round((0.60 * curr_val) + (0.30 * sched_val) + (0.10 * neighbor_avg), 1)
            else:
                forecasted = round((0.80 * curr_val) + (0.20 * neighbor_avg), 1)

            util_pct = round((forecasted / max(node.capacity, 1)) * 100, 1)

            # Status classification
            if sched_val > 0 and (curr_val < 5.0 or forecasted < 5.0):
                status = "GHOST_PREDICTED"
                rec = f"Predicted ghost booking in {code}: Scheduled for {sched_val} students, but only {curr_val} observed (forecasted {forecasted}). Flagged for automatic venue reclamation."
            elif forecasted > node.capacity:
                status = "OVERCROWDED"
                rec = f"Overcrowding hazard in {code}: Projected {forecasted} students exceeds physical capacity of {node.capacity}."
            elif util_pct < 30.0 and sched_val == 0:
                status = "UNDERUTILIZED"
                rec = f"Room {code} is vacant and ready for immediate ad-hoc allocation or tutorial sessions."
            else:
                status = "OPTIMAL"
                rec = f"Normal operational utilization ({util_pct}%) in {code}."

            forecasts.append(PredictiveOccupancyForecast(
                room_code=code,
                current_headcount=curr_val,
                forecasted_headcount_30m=forecasted,
                capacity=node.capacity,
                utilization_pct=util_pct,
                status=status,
                recommendation=rec
            ))

        return forecasts
