import time
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.database import ensure_database
from app.models.agent import AgentSession, AgentEvent
from app.models.room import Room
from app.models.faculty import Faculty
from app.models.section import Section
from app.services.tool_registry import ToolRegistry
from app.services.agent_service import AgentService


class MissionSimulator:
    """
    Event-Driven Campus Disruption Simulator Engine.
    Simulates real-world academic disruptions (room failures, GPU lab outages, faculty absences, capacity surges, new class additions, constraint modifications)
    and automatically triggers the Agent's perception-plan-repair loop.
    """

    SCENARIOS = {
        "room_failure": "ROOM_UNAVAILABLE",
        "gpu_lab_failure": "GPU_LAB_UNAVAILABLE",
        "faculty_absence": "FACULTY_UNAVAILABLE",
        "capacity_surge": "CAPACITY_SURGE",
        "new_class_addition": "NEW_CLASS_ADDED",
        "priority_reroute": "PRIORITY_REROUTE",
        "constraint_adjustment": "CONSTRAINT_ADJUSTMENT",
        "constraint_modification": "CONSTRAINT_MODIFICATION",
    }

    @staticmethod
    async def trigger_scenario(
        db: AsyncSession,
        session_id: int,
        scenario_type: str,
        target_code: Optional[str] = None,
        affected_sections: Optional[List[str]] = None,
        payload_extra: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Executes a targeted disruption scenario, logs the incident event,
        invokes local repair recommendation, and updates session context.
        """
        await ensure_database()
        res = await db.execute(select(AgentSession).where(AgentSession.id == session_id))
        session = res.scalar_one_or_none()
        if session is None:
            raise ValueError(f"Session {session_id} not found")

        scenario = (scenario_type or "").strip().lower()
        event_type = MissionSimulator.SCENARIOS.get(scenario, "DISRUPTION_EVENT")
        sections = list(affected_sections or [])
        extra = payload_extra or {}

        # Resolve real dynamic entities from DB if target_code is not supplied
        if not target_code or target_code.strip() in ("", "None", "undefined"):
            if scenario in ("room_failure", "capacity_surge"):
                r_stmt = select(Room.code).where(Room.room_type == "classroom").order_by(Room.id).limit(1)
                db_r = (await db.execute(r_stmt)).scalar_one_or_none()
                if not db_r:
                    db_r = (await db.execute(select(Room.code).order_by(Room.id).limit(1))).scalar_one_or_none()
                code_key = db_r or ""
            elif scenario == "gpu_lab_failure":
                r_stmt = select(Room.code).where(Room.room_type.in_(("gpu_lab", "lab"))).order_by(Room.id).limit(1)
                db_r = (await db.execute(r_stmt)).scalar_one_or_none()
                if not db_r:
                    db_r = (await db.execute(select(Room.code).order_by(Room.id).limit(1))).scalar_one_or_none()
                code_key = db_r or ""
            elif scenario == "faculty_absence":
                f_stmt = select(Faculty.name).order_by(Faculty.id).limit(1)
                db_f = (await db.execute(f_stmt)).scalar_one_or_none()
                code_key = db_f or ""
            elif scenario in ("priority_reroute", "new_class_addition"):
                s_stmt = select(Section.name).order_by(Section.id.desc()).limit(1)
                db_s = (await db.execute(s_stmt)).scalar_one_or_none()
                code_key = db_s or ""
            else:
                code_key = "HC-08"
        else:
            code_key = target_code.strip()

        # Dynamically resolve affected sections from database if not supplied
        if not sections and code_key:
            from app.models.timetable import TimetableEntry
            from app.models.timetable_entry_faculty import TimetableEntryFaculty
            if scenario in ("room_failure", "capacity_surge", "gpu_lab_failure"):
                sec_stmt = (
                    select(Section.name)
                    .join(TimetableEntry, TimetableEntry.section_id == Section.id)
                    .join(Room, TimetableEntry.room_id == Room.id)
                    .where(Room.code == code_key)
                    .distinct()
                    .limit(2)
                )
                sec_rows = (await db.execute(sec_stmt)).scalars().all()
                if sec_rows:
                    sections = list(sec_rows)
                else:
                    first_sec = (await db.execute(select(Section.name).order_by(Section.id).limit(1))).scalar_one_or_none()
                    if first_sec:
                        sections = [first_sec]
            elif scenario == "faculty_absence":
                sec_stmt = (
                    select(Section.name)
                    .join(TimetableEntry, TimetableEntry.section_id == Section.id)
                    .join(TimetableEntryFaculty, TimetableEntryFaculty.timetable_entry_id == TimetableEntry.id)
                    .join(Faculty, TimetableEntryFaculty.faculty_id == Faculty.id)
                    .where(Faculty.name == code_key)
                    .distinct()
                    .limit(2)
                )
                sec_rows = (await db.execute(sec_stmt)).scalars().all()
                if sec_rows:
                    sections = list(sec_rows)
                else:
                    first_sec = (await db.execute(select(Section.name).order_by(Section.id).limit(1))).scalar_one_or_none()
                    if first_sec:
                        sections = [first_sec]
            elif scenario in ("priority_reroute", "new_class_addition"):
                sections = [code_key]

        if scenario == "room_failure":
            summary = f"Emergency maintenance triggered for Room {code_key}. Impacted sections: {', '.join(sections) or 'All assigned'}."
            severity = "high"
        elif scenario == "gpu_lab_failure":
            summary = f"M7 GPU High-Performance Lab {code_key} hardware outage. Re-routing AI/DL lab sessions to alternate GPU block."
            severity = "high"
        elif scenario == "faculty_absence":
            summary = f"Faculty member {code_key} reported unavailable. Re-allocating assigned slots."
            severity = "high"
        elif scenario == "capacity_surge":
            new_capacity = extra.get("new_student_count", 95)
            summary = f"Section enrollment surge detected for Room {code_key} (student count: {new_capacity}). Capacity audit required."
            severity = "medium"
        elif scenario == "new_class_addition":
            summary = f"M6 Mid-semester new class section {code_key} added. Seeking available classroom and faculty slots."
            severity = "medium"
        elif scenario == "priority_reroute":
            summary = f"Priority boost granted for cohort {code_key}. Morning slot preference re-aligned."
            severity = "low"
        elif scenario in ("constraint_adjustment", "constraint_modification"):
            summary = f"Global constraint rule {code_key} modification enforced."
            severity = "medium"
        else:
            summary = f"Custom disruption event triggered: {scenario}"
            severity = "medium"

        # 1. Log Disruption Incident Event
        event = AgentEvent(
            session_id=session.id,
            event_type=event_type,
            source="mission_simulator",
            severity=severity,
            room_code=code_key if "room" in scenario or "lab" in scenario or scenario == "capacity_surge" else None,
            affected_sections=sections,
            summary=summary,
            payload={
                "scenario_type": scenario,
                "target_code": code_key,
                "affected_sections": sections,
                **extra
            }
        )
        db.add(event)

        # 2. Trigger Autonomous Local Repair Recommendation
        repair_res = await ToolRegistry.run_local_repair(
            db,
            session_id=session_id,
            room_code=code_key if ("room" in scenario or "lab" in scenario or scenario == "capacity_surge") else None,
            faculty_name=code_key if scenario == "faculty_absence" else None,
            affected_sections=sections,
            version_id=extra.get("version_id"),
            disruption_options=extra
        )

        source_version_id = repair_res.get("version_id") or extra.get("version_id")
        original_entries = repair_res.get("original_entries") or []
        if source_version_id and original_entries:
            # Keep a version-scoped recovery point before the candidate is accepted.
            await ToolRegistry.save_schedule_snapshot(
                db,
                session_id,
                original_entries,
                label="pre_incident",
                version_id=int(source_version_id),
            )

        session.iteration = (session.iteration or 1) + 1
        session.total_iterations = max(session.total_iterations or 1, session.iteration)
        session.current_step = "plan"
        session.status = "active"
        session.summary = f"{summary} Local repair ready (moved slots: {repair_res['moved_count']}, stability: {repair_res['stability_score']}%)."
        session.context = {
            **(session.context or {}),
            "version_id": int(source_version_id) if source_version_id else None,
            "active_disruption": {
                "scenario": scenario,
                "target": code_key,
                "affected_sections": sections,
                "severity": severity,
                "version_id": int(source_version_id) if source_version_id else None,
            },
            "candidate_entries": repair_res.get("entries", []),
            "repair_metrics": {
                "moved_count": repair_res["moved_count"],
                "displaced_sections": repair_res["displaced_sections"],
                "displaced_faculty": repair_res["displaced_faculty"],
                "stability_score": repair_res["stability_score"],
                "risk_level": repair_res["risk_level"]
            }
        }
        await db.commit()
        await db.refresh(event)

        # Broadcast live event via WebSocket manager
        try:
            from app.services.agent_websocket_manager import agent_ws_manager
            await agent_ws_manager.broadcast_event(session_id, {
                "type": "AGENT_EVENT",
                "event_id": event.id,
                "event_type": event_type,
                "summary": summary,
                "severity": severity,
                "target": code_key,
                "repair": {
                    "moved_count": repair_res["moved_count"],
                    "displaced_sections": repair_res["displaced_sections"],
                    "stability_score": repair_res["stability_score"],
                    "risk_level": repair_res["risk_level"]
                }
            })
        except Exception as ws_err:
            print(f"[WebSocket Broadcast Warning] {ws_err}")

        return {
            "incident_id": event.id,
            "session_id": session_id,
            "iteration": session.iteration,
            "scenario": scenario,
            "event_type": event_type,
            "severity": severity,
            "target": code_key,
            "summary": summary,
            "repair_recommendation": {
                "status": repair_res["status"],
                "moved_count": repair_res["moved_count"],
                "displaced_sections": repair_res["displaced_sections"],
                "stability_score": repair_res["stability_score"],
                "risk_level": repair_res["risk_level"],
                "hard_violations": repair_res.get("hard_violations", 0),
                "entries": repair_res.get("entries", []),
                "original_entries": repair_res.get("original_entries", [])
            }
        }
