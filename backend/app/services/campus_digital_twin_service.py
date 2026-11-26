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


import os
import json
import re
from collections import defaultdict

def _build_campus_nodes() -> Dict[str, CampusNode]:
    nodes: Dict[str, CampusNode] = {}
    from app.core.seed_loader import load_physical_venues_seed
    venues_seed = load_physical_venues_seed()

    by_block_floor: Dict[Tuple[str, int], List[str]] = defaultdict(list)
    for vk, vdata in venues_seed.items():
        rcode = str(vdata.get("code") or vk).strip().upper()
        if rcode in nodes:
            continue
        blk = str(vdata.get("block") or "New Block")
        fl_str = str(vdata.get("floor", "6")).upper().replace("AFTF", "3").replace("AFF", "1")
        try:
            fl = int(re.sub(r"[^0-9]", "", fl_str) or 6)
        except Exception:
            fl = 6
        by_block_floor[(blk, fl)].append(rcode)

    for (blk, fl), r_list in by_block_floor.items():
        for i, rcode in enumerate(r_list):
            neighbors = []
            if i > 0:
                neighbors.append(r_list[i - 1])
            if i < len(r_list) - 1:
                neighbors.append(r_list[i + 1])
            vdata = venues_seed.get(rcode, {})
            cap = int(vdata.get("capacity", 60))
            is_lab = "P" in vdata.get("allowed_modalities", []) or "lab" in str(vdata.get("room_type", "")).lower()
            node = CampusNode(
                room_code=rcode,
                block=blk,
                floor=fl,
                capacity=cap,
                is_lab=is_lab,
                connected_neighbors=neighbors,
            )
            nodes[rcode] = node
            for a in vdata.get("aliases", []):
                nodes[a.upper().strip()] = node

    return nodes


class CampusDigitalTwinService:
    """
    Spatio-Temporal Campus Graph Digital Twin Service.
    
    Models campus buildings, inter-room corridors, and pedestrian flow dynamics
    to forecast classroom occupancy 30 minutes in advance and proactively reclaim
    ghost-booked venues.
    """

    # Dynamic Campus Graph Topology from physical_venues.json
    CAMPUS_NODES: Dict[str, CampusNode] = _build_campus_nodes()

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

    @staticmethod
    def kalman_filter_1d(
        measurements: List[float],
        q: float = 0.1,
        r: float = 5.0,
    ) -> Tuple[float, float]:
        """
        1D Discrete Kalman Filter (F=1.0, H=1.0, Q=0.1, R=5.0) for smoothing noisy
        edge-camera headcount telemetry. Returns (final_estimate, final_covariance).
        """
        if not measurements:
            return 0.0, 1.0
        x_est = float(measurements[0])
        p_cov = 1.0
        for z in measurements:
            x_pred = x_est
            p_pred = p_cov + q
            k_gain = p_pred / (p_pred + r)
            x_est = x_pred + k_gain * (float(z) - x_pred)
            p_cov = (1.0 - k_gain) * p_pred
        return round(x_est, 2), round(p_cov, 4)

    @classmethod
    def ingest_telemetry(
        cls,
        raw_sensor_streams: Dict[str, List[float]],
        scheduled_enrollments: Dict[str, int],
        q: float = 0.1,
        r: float = 5.0,
    ) -> Tuple[Dict[str, float], List[PredictiveOccupancyForecast]]:
        """
        Ingests per-room raw sensor headcount time-series, filters optical noise
        with the 1D Discrete Kalman Filter (Q=0.1, R=5.0), and computes forecasts.
        """
        smoothed_headcounts: Dict[str, float] = {}
        for room_code, series in raw_sensor_streams.items():
            est, _ = cls.kalman_filter_1d(series, q=q, r=r)
            smoothed_headcounts[room_code.upper()] = est
        forecasts = cls.forecast_occupancy(smoothed_headcounts, scheduled_enrollments)
        return smoothed_headcounts, forecasts
