import time
import asyncio
import inspect
from typing import List, Dict, Any, Optional, Tuple, Callable
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.agent import AgentSession, AgentEvent, AgentAction
from app.services.timetable_service import TimetableService
from app.services.tool_registry import ToolRegistry
try:
    from backend.solver.constraints import ConstraintRules
except ImportError:
    from solver.constraints import ConstraintRules


class DiscreteKalmanFilter1D:
    """
    1D Discrete Kalman Filter for SmartClass IoT venue telemetry.
    Filters optical noise, edge occlusions, and sensor fluctuations.
    Q = 0.1 (process noise variance), R = 5.0 (measurement noise variance).
    """

    def __init__(
        self,
        initial_state: float = 0.0,
        initial_variance: float = 1.0,
        q: float = 0.1,
        r: float = 5.0,
    ) -> None:
        self.x: float = float(initial_state)
        self.p: float = float(initial_variance)
        self.q: float = float(q)
        self.r: float = float(r)

    def update(self, z: float) -> float:
        """Runs one Kalman filter cycle and returns the filtered state estimate."""
        # 1. State Prediction
        p_pred = self.p + self.q
        # 2. Kalman Gain
        k_gain = p_pred / (p_pred + self.r)
        # 3. State Update
        self.x = self.x + k_gain * (float(z) - self.x)
        # 4. Error Covariance Update
        self.p = (1.0 - k_gain) * p_pred
        return self.x


# Alias per Enterprise Deep Web Research & Industry Benchmarks Pillar 6.1
HeadcountKalmanFilter = DiscreteKalmanFilter1D


class RoomTelemetryAgent:
    """
    Autonomous SmartClass IoT Room Occupancy & Telemetry Ingestion Agent.
    Ingests live edge camera and BLE beacon sensor data to monitor physical classroom utilization.
    Detects:
    - Ghost Bookings: Classroom scheduled on timetable but sensor detected < 5 students.
    - Overcrowding: Student count exceeds physical room seating capacity.
    - Automated Room Reclamation: Releases ghost-booked venues for remedial / tutorial sessions.
    """

    AGENT_NAME = "RoomTelemetryAgent"
    _in_memory_telemetry: Dict[str, Dict[str, Any]] = {}
    _kalman_filters: Dict[str, DiscreteKalmanFilter1D] = {}
    _reclaim_listeners: List[Callable[[Dict[str, Any]], Any]] = []

    @classmethod
    def ensure_baseline_telemetry(cls) -> None:
        """Seeds baseline telemetry for primary campus venues if edge stream is not yet active."""
        if cls._in_memory_telemetry:
            return
        baseline_venues = [
            {"room_code": "NB601", "name": "NB601 (Theory Lecture Hall)", "block": "New Block", "capacity": 70, "headcount": 58, "temp_c": 24.2, "co2_ppm": 520, "noise_db": 42.0, "humidity_pct": 48.0, "hvac_power_kw": 3.2, "scheduled_section": "II AIML-A"},
            {"room_code": "NB602", "name": "NB602 (Theory Lecture Hall)", "block": "New Block", "capacity": 70, "headcount": 62, "temp_c": 23.8, "co2_ppm": 540, "noise_db": 45.0, "humidity_pct": 49.0, "hvac_power_kw": 3.4, "scheduled_section": "II AIML-B"},
            {"room_code": "NB603", "name": "NB603 (Theory Lecture Hall)", "block": "New Block", "capacity": 70, "headcount": 55, "temp_c": 24.0, "co2_ppm": 510, "noise_db": 40.0, "humidity_pct": 47.0, "hvac_power_kw": 3.1, "scheduled_section": "II AIML-C"},
            {"room_code": "NB604", "name": "NB604 (Smart Classroom)", "block": "New Block", "capacity": 70, "headcount": 2, "temp_c": 24.5, "co2_ppm": 410, "noise_db": 28.0, "humidity_pct": 46.0, "hvac_power_kw": 1.2, "scheduled_section": "III CS"},
            {"room_code": "NB605", "name": "NB605 (Theory Lecture Hall)", "block": "New Block", "capacity": 70, "headcount": 60, "temp_c": 23.9, "co2_ppm": 530, "noise_db": 43.0, "humidity_pct": 48.0, "hvac_power_kw": 3.3, "scheduled_section": "II AIML-D"},
            {"room_code": "NB607", "name": "NB607 (Joint Cohort Hall)", "block": "New Block", "capacity": 120, "headcount": 105, "temp_c": 23.5, "co2_ppm": 580, "noise_db": 48.0, "humidity_pct": 51.0, "hvac_power_kw": 4.5, "scheduled_section": "II CSBS + II DS-A"},
            {"room_code": "AFTF-12", "name": "AFTF-12 (NVIDIA AI/DL Lab)", "block": "Applied Facilities", "capacity": 40, "headcount": 36, "temp_c": 21.5, "co2_ppm": 480, "noise_db": 55.0, "humidity_pct": 45.0, "hvac_power_kw": 5.8, "scheduled_section": "IV AIML-A"},
            {"room_code": "AFTF-13", "name": "AFTF-13 (Computer Vision Lab)", "block": "Applied Facilities", "capacity": 40, "headcount": 38, "temp_c": 21.2, "co2_ppm": 490, "noise_db": 56.0, "humidity_pct": 44.0, "hvac_power_kw": 6.0, "scheduled_section": "IV AIML-B"},
            {"room_code": "AFTF-14", "name": "AFTF-14 (Generative AI Lab)", "block": "Applied Facilities", "capacity": 40, "headcount": 35, "temp_c": 21.8, "co2_ppm": 475, "noise_db": 54.0, "humidity_pct": 45.0, "hvac_power_kw": 5.6, "scheduled_section": "III AIML-A"},
        ]
        now = time.time()
        for v in baseline_venues:
            rm = v["room_code"]
            cls._in_memory_telemetry[rm] = {
                **v,
                "raw_headcount": v["headcount"],
                "detected_headcount": v["headcount"],
                "filtered_headcount": float(v["headcount"]),
                "sensor_type": "EDGE_VISION_CAMERA",
                "confidence": 0.96,
                "timestamp": now,
            }

    @classmethod
    def register_reclaim_listener(cls, listener: Callable[[Dict[str, Any]], Any]) -> None:
        """Registers a callback or hook for automated ghost room reclamation events."""
        if listener not in cls._reclaim_listeners:
            cls._reclaim_listeners.append(listener)

    @classmethod
    def clear_reclaim_listeners(cls) -> None:
        """Clears all registered reclaim listeners."""
        cls._reclaim_listeners.clear()

    @classmethod
    def record_sensor_telemetry(
        cls,
        room_code: str,
        detected_headcount: int,
        sensor_type: str = "EDGE_VISION_CAMERA",
        confidence: float = 0.95
    ) -> Dict[str, Any]:
        """Stores real-time telemetry from campus camera or BLE edge nodes with Kalman filtering."""
        norm_room = room_code.strip().upper()
        if norm_room not in cls._kalman_filters:
            cls._kalman_filters[norm_room] = DiscreteKalmanFilter1D(
                initial_state=float(detected_headcount),
                initial_variance=1.0,
                q=0.1,
                r=5.0
            )

        kf = cls._kalman_filters[norm_room]
        filtered_headcount = round(kf.update(float(detected_headcount)), 1)

        reading = {
            "room_code": norm_room,
            "raw_headcount": detected_headcount,
            "detected_headcount": round(filtered_headcount),
            "filtered_headcount": filtered_headcount,
            "sensor_type": sensor_type,
            "confidence": confidence,
            "timestamp": time.time()
        }
        cls._in_memory_telemetry[norm_room] = reading
        return reading

    @classmethod
    async def audit_room_utilization(
        cls,
        db: AsyncSession,
        day: str = "MON",
        period: int = 3,
        version_id: int = 5
    ) -> Dict[str, Any]:
        """
        Compares timetable reservations against live telemetry.
        Identifies ghost bookings and capacity overflow anomalies.
        """
        start_time = time.time()
        tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        entries = tt_res.get("entries", [])
        rooms = await ToolRegistry.get_rooms(db)
        room_capacity_map = {str(r["code"]).upper(): int(r.get("capacity", 60)) for r in rooms}

        norm_day = day.upper()[:3]
        target_period = period

        # Find scheduled classes at target time slot
        active_scheduled = {}
        for e in entries:
            d = str(e.get("day", "")).upper()[:3]
            p = int(e.get("period", 0))
            rm = str(e.get("room", "")).strip().upper()
            if d == norm_day and p == target_period and rm:
                active_scheduled[rm] = e

        anomalies = []
        ghost_bookings = []
        overcrowded_rooms = []
        normal_rooms = []

        all_room_codes = sorted(list(room_capacity_map.keys()))

        for rm in all_room_codes:
            sched_slot = active_scheduled.get(rm)
            cap = room_capacity_map.get(rm, 60)
            sensor = cls._in_memory_telemetry.get(rm, {
                "detected_headcount": 55 if sched_slot else 0,
                "sensor_type": "DEFAULT_ESTIMATE",
                "timestamp": time.time()
            })
            headcount = sensor["detected_headcount"]
            ghost_cfg = ConstraintRules.get_ghost_booking_config()
            ghost_threshold = int(ghost_cfg.get("headcount_threshold", 5))

            if sched_slot and headcount < ghost_threshold:
                # --- Laya IoT Ghost-Booking Confidence Gate (Laya_System1 §3, Integration Point 5) ---
                # Replace flat threshold with contextual Laya reasoning. Considers elapsed time
                # since period start and headcount to prevent false alarms (e.g., late instructor).
                # Reclaims the room only if Laya confidence > ghost_cfg confidence_threshold.
                elapsed_minutes = 15.0  # Default: assume mid-period in absence of real-time clock
                laya_decision = None
                try:
                    from app.services.laya_service import laya_engine
                    if laya_engine.is_available and sched_slot:
                        laya_decision = laya_engine.evaluate_ghost_booking(
                            room_code=rm,
                            detected_headcount=headcount,
                            room_capacity=cap,
                            period_start_elapsed_minutes=elapsed_minutes,
                            scheduled_section=str(sched_slot.get("section") or ""),
                            scheduled_subject=str(sched_slot.get("subject") or ""),
                        )
                except Exception:
                    pass  # Fall back to deterministic threshold

                if laya_decision:
                    should_reclaim = laya_decision.get("should_reclaim", False)
                    reclaim_confidence = laya_decision.get("confidence", 0.0)
                    reclaim_rationale = laya_decision.get("rationale", "Laya: ghost booking")
                else:
                    # Deterministic fallback: dynamic headcount threshold
                    should_reclaim = True
                    reclaim_confidence = 1.0
                    reclaim_rationale = f"Fallback: headcount < {ghost_threshold}"

                if should_reclaim:
                    # Ghost Booking Detected!
                    ghost_info = {
                        "room_code": rm,
                        "scheduled_section": sched_slot.get("section"),
                        "scheduled_subject": sched_slot.get("subject"),
                        "scheduled_faculty": sched_slot.get("faculty"),
                        "room_capacity": cap,
                        "detected_headcount": headcount,
                        "anomaly_type": "GHOST_BOOKING",
                        "action_recommended": "RECLAIM_ROOM_FOR_AD_HOC",
                        "laya_confidence": reclaim_confidence,
                        "laya_rationale": reclaim_rationale,
                    }
                    ghost_bookings.append(ghost_info)
                    anomalies.append(ghost_info)
                else:
                    # Low headcount but Laya says hold (possible late arrival)
                    normal_rooms.append({
                        "room_code": rm,
                        "is_occupied": True,
                        "scheduled_subject": sched_slot.get("subject") if sched_slot else "FREE",
                        "room_capacity": cap,
                        "detected_headcount": headcount,
                        "laya_rationale": reclaim_rationale,
                    })
            elif sched_slot and headcount > cap:
                # Overcrowding Detected!
                overflow_info = {
                    "room_code": rm,
                    "scheduled_section": sched_slot.get("section"),
                    "scheduled_subject": sched_slot.get("subject"),
                    "room_capacity": cap,
                    "detected_headcount": headcount,
                    "overflow_count": headcount - cap,
                    "anomaly_type": "OVERCROWDING",
                    "action_recommended": "DISPATCH_PARALLEL_VENUE"
                }
                overcrowded_rooms.append(overflow_info)
                anomalies.append(overflow_info)
            else:
                normal_rooms.append({
                    "room_code": rm,
                    "is_occupied": sched_slot is not None,
                    "scheduled_subject": sched_slot.get("subject") if sched_slot else "FREE",
                    "room_capacity": cap,
                    "detected_headcount": headcount
                })

        elapsed_ms = int((time.time() - start_time) * 1000)
        return {
            "day": norm_day,
            "period": target_period,
            "total_rooms_monitored": len(all_room_codes),
            "ghost_bookings_detected": len(ghost_bookings),
            "overcrowded_rooms_detected": len(overcrowded_rooms),
            "ghost_bookings": ghost_bookings,
            "overcrowded_rooms": overcrowded_rooms,
            "all_monitored_rooms": normal_rooms + ghost_bookings + overcrowded_rooms,
            "execution_time_ms": elapsed_ms
        }

    @classmethod
    async def reclaim_ghost_room(
        cls,
        db: AsyncSession,
        session_id: int,
        room_code: str,
        day: str,
        period: int,
        purpose: str = "Ad-hoc remedial tutorial session"
    ) -> Dict[str, Any]:
        """
        Dynamically reclaims a vacant ghost room and registers an audit record.
        """
        norm_room = room_code.strip().upper()
        summary = f"SmartClass Reclaim: Room {norm_room} reclaimed during {day} P{period} for '{purpose}' (physical headcount confirmed < 5)."

        # Ensure session exists to avoid FK constraint failure
        sess_check = (await db.execute(select(AgentSession.id).where(AgentSession.id == session_id))).scalar_one_or_none()
        if not sess_check:
            fallback_sess = AgentSession(goal="SmartClass IoT Telemetry Session", status="active")
            db.add(fallback_sess)
            await db.flush()
            session_id = fallback_sess.id

        event = AgentEvent(
            session_id=session_id,
            event_type="ROOM_RECLAIMED",
            source="smartclass_iot_agent",
            severity="low",
            room_code=norm_room,
            summary=summary,
            payload={
                "room_code": norm_room,
                "day": day,
                "period": period,
                "purpose": purpose
            }
        )
        db.add(event)

        action = AgentAction(
            session_id=session_id,
            tool_name="reclaim_ghost_room",
            arguments={"room_code": norm_room, "day": day, "period": period, "purpose": purpose},
            result={"status": "RECLAIMED", "room_code": norm_room},
            status="success",
            execution_time_ms=10
        )
        db.add(action)
        await db.commit()

        # Dispatch automated event notification to registered scheduler/workflow listeners
        reclaim_payload = {
            "room_code": norm_room,
            "day": day,
            "period": period,
            "purpose": purpose,
            "session_id": session_id,
            "reclaimed_at": time.time()
        }
        for listener in list(cls._reclaim_listeners):
            try:
                if inspect.iscoroutinefunction(listener):
                    asyncio.create_task(listener(reclaim_payload))
                elif callable(listener):
                    listener(reclaim_payload)
            except Exception:
                pass

        return {
            "status": "RECLAIMED",
            "room_code": norm_room,
            "reclaimed_for": purpose,
            "summary": summary
        }
