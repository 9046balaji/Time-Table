import time
import uuid
import logging
from typing import Dict, List, Any, Optional, Tuple
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class A2AMessageEnvelope(BaseModel):
    protocol: str = "A2A/1.0"
    message_id: str = Field(default_factory=lambda: f"a2a_{uuid.uuid4().hex[:12]}")
    sender: str
    receiver: str
    performative: str  # "CFP", "PROPOSE", "ACCEPT", "REJECT", "INFORM"
    timestamp: float = Field(default_factory=time.time)
    resource_id: str
    payload: Dict[str, Any] = Field(default_factory=dict)


class DualPriceBid(BaseModel):
    agent_name: str
    resource_id: str
    base_cost: float
    scarcity_index: float
    dual_shadow_price: float
    effective_bid: float
    rationale: str
    iot_telemetry_adjusted: bool = False


class A2AProtocolEngine:
    """
    Standardized Agent-to-Agent (A2A) Protocol & Dual Shadow Price Clearing Engine.
    
    Standardizes inter-agent messaging according to FIPA/A2A communication envelopes
    and clears contested university venue auctions using LP Relaxation Shadow Prices
    based on capacity and demand.
    """

    WEEKLY_CAPACITY_HOURS = 48.0  # 6 days * 8 periods

    @classmethod
    def calculate_shadow_price(
        cls,
        demand_hours: float,
        base_cost: float = 10.0,
        iot_telemetry: Optional[Dict[str, Any]] = None,
    ) -> Tuple[float, float]:
        """
        Calculates the LP dual shadow price representing the marginal scarcity cost of a venue,
        dynamically coupled to live IoT edge camera and sensor telemetry.
        
        Args:
            demand_hours: Total scheduled or requested hours for this resource across the semester
            base_cost: Nominal base cost of the venue
            iot_telemetry: Optional sensor telemetry dict containing:
                - 'is_ghost_booking': bool (room reserved on paper but sensor detected < 5 students)
                - 'headcount': float (Kalman-filtered real headcount)
                - 'capacity': int (physical seating limit)
                - 'occupancy_ratio': float (headcount / capacity)
            
        Returns:
            Tuple of (scarcity_index, dual_shadow_price)
        """
        scarcity = round(demand_hours / cls.WEEKLY_CAPACITY_HOURS, 3)
        # Convex escalation when demand exceeds 70% of weekly capacity
        if scarcity > 0.70:
            multiplier = 1.0 + (scarcity - 0.70) * 3.5
        else:
            multiplier = 1.0

        if iot_telemetry:
            if iot_telemetry.get("is_ghost_booking") is True:
                multiplier *= 0.5
            else:
                try:
                    occupancy_ratio = float(iot_telemetry.get("occupancy_ratio", 0.0))
                except (TypeError, ValueError):
                    occupancy_ratio = 0.0
                if occupancy_ratio <= 0:
                    try:
                        capacity = float(iot_telemetry.get("capacity", 0.0))
                        headcount = float(iot_telemetry.get("headcount", 0.0))
                        occupancy_ratio = headcount / capacity if capacity > 0 else 0.0
                    except (TypeError, ValueError):
                        occupancy_ratio = 0.0
                if occupancy_ratio >= 0.9:
                    multiplier *= 1.8

        shadow_price = round(base_cost * multiplier, 2)
        return scarcity, shadow_price

    @classmethod
    def create_cfp_envelope(cls, sender: str, resource_id: str, context: Dict[str, Any]) -> A2AMessageEnvelope:
        """Issues an A2A Call For Proposals (CFP) for a scarce time/venue slot."""
        return A2AMessageEnvelope(
            sender=sender,
            receiver="BROADCAST",
            performative="CFP",
            resource_id=resource_id,
            payload={"action": "REQUEST_BIDS", "context": context}
        )

    @classmethod
    def submit_dual_bid(
        cls,
        agent_name: str,
        resource_id: str,
        proposed_cost: float,
        demand_hours: float,
        rationale: str,
        iot_telemetry: Optional[Dict[str, Any]] = None,
    ) -> A2AMessageEnvelope:
        """Constructs an A2A PROPOSE message containing the dual shadow price bid coupled to IoT telemetry."""
        scarcity, shadow_price = cls.calculate_shadow_price(
            demand_hours, base_cost=proposed_cost, iot_telemetry=iot_telemetry
        )
        effective_bid = round(proposed_cost + shadow_price, 2)

        bid_data = DualPriceBid(
            agent_name=agent_name,
            resource_id=resource_id,
            base_cost=proposed_cost,
            scarcity_index=scarcity,
            dual_shadow_price=shadow_price,
            effective_bid=effective_bid,
            rationale=rationale,
            iot_telemetry_adjusted=iot_telemetry is not None,
        )

        return A2AMessageEnvelope(
            sender=agent_name,
            receiver="MasterArbiter",
            performative="PROPOSE",
            resource_id=resource_id,
            payload=bid_data.model_dump()
        )

    @classmethod
    def clear_a2a_auction(
        cls,
        resource_id: str,
        bids: List[A2AMessageEnvelope]
    ) -> Dict[str, Any]:
        """
        Clears the A2A auction by selecting the bid that minimizes net institutional penalty.
        """
        valid_bids = [b for b in bids if b.performative == "PROPOSE" and b.resource_id == resource_id]
        if not valid_bids:
            return {
                "status": "AUCTION_FAILED",
                "resource_id": resource_id,
                "winner": None,
                "message": "No valid proposals received."
            }

        # Lowest effective bid (cost + shadow penalty) wins the resource
        sorted_proposals = sorted(
            valid_bids,
            key=lambda b: float(b.payload.get("effective_bid", 9999.0))
        )
        winning_msg = sorted_proposals[0]

        return {
            "status": "AUCTION_CLEARED",
            "resource_id": resource_id,
            "winner": winning_msg.sender,
            "winning_effective_bid": winning_msg.payload.get("effective_bid"),
            "winning_shadow_price": winning_msg.payload.get("dual_shadow_price"),
            "winning_rationale": winning_msg.payload.get("rationale"),
            "total_participants": len(valid_bids),
            "all_proposals": [
                {
                    "agent": b.sender,
                    "effective_bid": b.payload.get("effective_bid"),
                    "dual_shadow_price": b.payload.get("dual_shadow_price")
                }
                for b in sorted_proposals
            ]
        }
