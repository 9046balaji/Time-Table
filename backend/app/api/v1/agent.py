import asyncio
import os
import logging
from collections import Counter
from typing import Any, Dict, List, Optional
import httpx

from fastapi import APIRouter, Body, Depends, HTTPException, WebSocket, WebSocketDisconnect, Query, Response, Request, Header
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel, Field, StrictInt

from app.core.database import get_db, get_webhook_db, tenant_session
from app.core.auth import require_roles
from app.api.route_utils import api_route_by_method
from app.services.agent_service import AgentService

router = APIRouter()
logger = logging.getLogger(__name__)


def _require_tenant_scope(db: AsyncSession) -> int:
    try:
        return AgentService._tenant_id(db)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Institution scope is required") from exc


async def _require_timetable_version(db: AsyncSession, requested_version_id: Any) -> int:
    """Resolve an optional version to this tenant's current version, failing closed."""
    if requested_version_id is not None and (
        type(requested_version_id) is not int or requested_version_id < 1
    ):
        raise HTTPException(status_code=422, detail="version_id must be a positive integer")
    from app.services.timetable_service import TimetableService

    version_id = await TimetableService._resolve_version_id(db, requested_version_id)
    if type(version_id) is not int or version_id < 1:
        raise HTTPException(status_code=404, detail="No timetable version is available for this institution")
    return version_id


class SubstituteDispatchRequest(BaseModel):
    entry_id: StrictInt = Field(gt=0)
    substitute_faculty_id: StrictInt = Field(gt=0)
    session_id: StrictInt = Field(gt=0)
    expected_version_token: StrictInt = Field(gt=0)
    expected_version_id: Optional[StrictInt] = Field(default=None, gt=0)
    original_faculty_name: Optional[str] = None
    reason: str = "Emergency absence reassignment"


class AssignFacultyRequest(BaseModel):
    entry_id: StrictInt = Field(gt=0)
    faculty_ids: List[StrictInt] = Field(min_length=1)
    expected_version_token: StrictInt = Field(gt=0)


class DurableWorkflowDecisionRequest(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    rationale: str = Field(min_length=1, max_length=2000)
    expected_revision: StrictInt = Field(gt=0)


class DurableWorkflowResumeRequest(BaseModel):
    expected_revision: StrictInt = Field(gt=0)


class SubstituteOutboxRetryRequest(BaseModel):
    confirmed_not_delivered: bool
    reason: str = Field(min_length=8, max_length=2000)


@router.post("/sessions", response_model=Dict[str, Any])
async def create_agent_session(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
):
    goal = str(payload.get("goal") or "Repair timetable automatically").strip()
    if not goal:
        raise HTTPException(status_code=400, detail="goal is required")
    priority = payload.get("priority") or []
    if not isinstance(priority, list):
        raise HTTPException(status_code=400, detail="priority must be a list")
    return await AgentService.create_session(db, goal=goal, priority=[str(p) for p in priority])


@router.get("/sessions/{session_id}", response_model=Dict[str, Any])
async def get_agent_session(session_id: int, db: AsyncSession = Depends(get_db)):
    try:
        return await AgentService.get_session(db, session_id)
    except ValueError as exc:
        message = str(exc)
        status = 404 if "not found" in message.lower() else 409 if "validation" in message.lower() or "source timetable version" in message.lower() else 400
        raise HTTPException(status_code=status, detail=message) from exc


@router.post("/sessions/{session_id}/workflow-checkpoints", response_model=Dict[str, Any], status_code=201)
async def create_durable_workflow_checkpoint(
    session_id: int,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    """Snapshot the tenant's pending repair candidate for restart-safe approval."""
    from app.services.agent_workflow_store import create_checkpoint
    return await create_checkpoint(db, session_id=session_id, actor=actor, idempotency_key=idempotency_key)


@router.get("/sessions/{session_id}/workflow-checkpoints/{workflow_id}", response_model=Dict[str, Any])
async def read_durable_workflow_checkpoint(
    session_id: int,
    workflow_id: str,
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    """Read a tenant-scoped checkpoint and its append-only decision history."""
    from app.services.agent_workflow_store import get_checkpoint
    return await get_checkpoint(db, session_id=session_id, workflow_id=workflow_id)


@router.post("/sessions/{session_id}/workflow-checkpoints/{workflow_id}/decision", response_model=Dict[str, Any])
async def decide_durable_workflow_checkpoint(
    session_id: int,
    workflow_id: str,
    payload: DurableWorkflowDecisionRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    """Approve/reject the exact immutable candidate under revision and tenant guards."""
    from app.services.agent_workflow_store import decide_checkpoint
    return await decide_checkpoint(
        db,
        session_id=session_id,
        workflow_id=workflow_id,
        actor=actor,
        decision=payload.decision,
        rationale=payload.rationale,
        expected_revision=payload.expected_revision,
        idempotency_key=idempotency_key,
    )


@router.post("/sessions/{session_id}/workflow-checkpoints/{workflow_id}/resume", response_model=Dict[str, Any])
async def resume_durable_workflow_checkpoint(
    session_id: int,
    workflow_id: str,
    payload: DurableWorkflowResumeRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    """Resume an approved checkpoint and atomically apply its validated repair."""
    from app.services.agent_workflow_store import resume_checkpoint
    return await resume_checkpoint(
        db,
        session_id=session_id,
        workflow_id=workflow_id,
        actor=actor,
        expected_revision=payload.expected_revision,
        idempotency_key=idempotency_key,
    )


_last_simulation_times: Dict[int, float] = {}
_in_progress_simulations: set = set()

@router.get("/health/data-integrity", response_model=Dict[str, Any])
async def get_data_integrity_health(
    version_id: Optional[int] = Query(None, ge=1, le=2_147_483_647, description="Optional version ID to inspect"),
    db: AsyncSession = Depends(get_db)
):
    """Health check endpoint auditing raw text fields vs FK database relations."""
    from app.services.timetable_service import TimetableService
    return await TimetableService.check_data_integrity(db, version_id=version_id)

@router.post("/simulate-room-failure", response_model=Dict[str, Any])
async def simulate_room_failure(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
):
    session_id = payload.get("session_id")
    room_code = str(payload.get("room_code") or "").strip()
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required")
    if not room_code:
        raise HTTPException(status_code=400, detail="room_code is required")

    import time
    s_id = int(session_id)
    now = time.time()
    if s_id in _in_progress_simulations or (
        s_id in _last_simulation_times and (now - _last_simulation_times[s_id]) < 1.0
    ):
        raise HTTPException(status_code=429, detail="Simulation cooldown active. Please wait 1 second before triggering consecutive disruptions.")
    _in_progress_simulations.add(s_id)

    try:
        return await AgentService.simulate_room_failure(
            db,
            session_id=s_id,
            room_code=room_code,
            severity=str(payload.get("severity") or "high"),
            affected_sections=payload.get("affected_sections") or [],
        )
    except ValueError as exc:
        message = str(exc)
        status = 404 if "not found" in message.lower() else 409 if "validation" in message.lower() or "source timetable version" in message.lower() else 400
        raise HTTPException(status_code=status, detail=message) from exc
    finally:
        _last_simulation_times[s_id] = time.time()
        _in_progress_simulations.discard(s_id)


@router.post("/sessions/{session_id}/repair-suggestion", response_model=Dict[str, Any])
async def create_repair_suggestion(
    session_id: int,
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
):
    room_code = str(payload.get("room_code") or "").strip()
    if not room_code:
        raise HTTPException(status_code=400, detail="room_code is required")

    try:
        return await AgentService.create_repair_suggestion(
            db,
            session_id=session_id,
            room_code=room_code,
            affected_sections=payload.get("affected_sections") or [],
            proposed_room=str(payload.get("proposed_room") or "nearest_available_lab").strip(),
            risk_level=str(payload.get("risk_level") or "medium"),
            reason=str(payload.get("reason") or "Local repair recommended"),
        )
    except ValueError as exc:
        message = str(exc)
        status = 404 if "not found" in message.lower() else 409 if "validation" in message.lower() or "source timetable version" in message.lower() else 400
        raise HTTPException(status_code=status, detail=message) from exc


@router.post("/sessions/{session_id}/repair-decision", response_model=Dict[str, Any])
async def resolve_repair_decision(
    session_id: int,
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
):
    decision = str(payload.get("decision") or "").strip()
    rationale = payload.get("rationale")
    if not decision:
        raise HTTPException(status_code=400, detail="decision is required")

    try:
        return await AgentService.resolve_repair_decision(
            db,
            session_id=session_id,
            decision=decision,
            rationale=str(rationale) if rationale is not None else None,
        )
    except ValueError as exc:
        message = str(exc)
        status = 404 if "not found" in message.lower() else 409 if "validation" in message.lower() or "source timetable version" in message.lower() else 400
        raise HTTPException(status_code=status, detail=message) from exc


@router.post("/sessions/{session_id}/discard-repair", response_model=Dict[str, Any])
async def discard_repair_preview(session_id: int, db: AsyncSession = Depends(get_db)):
    """Discard a pending repair preview without writing timetable rows."""
    try:
        return await AgentService.discard_repair(db, session_id=session_id)
    except ValueError as exc:
        message = str(exc)
        status = 404 if "not found" in message.lower() else 400
        raise HTTPException(status_code=status, detail=message) from exc


@router.post("/sessions/{session_id}/approve", response_model=Dict[str, Any])
async def approve_repair_request(
    session_id: int,
    payload: Optional[Dict[str, Any]] = None,
    db: AsyncSession = Depends(get_db),
):
    rationale = (payload or {}).get("rationale") or "Human administrator approved local repair plan."
    try:
        return await AgentService.resolve_repair_decision(
            db,
            session_id=session_id,
            decision="approved",
            rationale=rationale,
        )
    except ValueError as exc:
        message = str(exc)
        status = 404 if "not found" in message.lower() else 409 if "validation" in message.lower() or "source timetable version" in message.lower() else 400
        raise HTTPException(status_code=status, detail=message) from exc


@router.post("/sessions/{session_id}/reject", response_model=Dict[str, Any])
async def reject_repair_request(
    session_id: int,
    payload: Optional[Dict[str, Any]] = None,
    db: AsyncSession = Depends(get_db),
):
    rationale = (payload or {}).get("rationale") or "Human administrator rejected local repair plan."
    try:
        return await AgentService.resolve_repair_decision(
            db,
            session_id=session_id,
            decision="rejected",
            rationale=rationale,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/parse-command", response_model=Dict[str, Any])
async def parse_natural_command(
    session_id: int,
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
):
    command_text = str(payload.get("command") or payload.get("text") or "").strip()
    if not command_text:
        raise HTTPException(status_code=400, detail="command or text is required")
    try:
        return await AgentService.parse_natural_command(db, session_id=session_id, command_text=command_text)
    except ValueError as exc:
        # An uninterpretable directive is a bad request, not a missing session.
        message = str(exc)
        status = 404 if "not found" in message.lower() else 400
        raise HTTPException(status_code=status, detail=message) from exc


@router.post("/sessions/{session_id}/repair-validation", response_model=Dict[str, Any])
async def validate_repair(
    session_id: int,
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
):
    room_code = str(payload.get("room_code") or "").strip()
    if not room_code:
        raise HTTPException(status_code=400, detail="room_code is required")

    try:
        return await AgentService.validate_repair(
            db,
            session_id=session_id,
            room_code=room_code,
            affected_sections=payload.get("affected_sections") or [],
            check_type=str(payload.get("check_type") or "room_capacity_and_conflict"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/observe", response_model=Dict[str, Any])
async def observe_agent_state(
    session_id: int,
    db: AsyncSession = Depends(get_db),
):
    try:
        return await AgentService.observe_state(db, session_id=session_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/rollback", response_model=Dict[str, Any])
async def rollback_agent_schedule(
    session_id: int,
    db: AsyncSession = Depends(get_db),
):
    try:
        return await AgentService.rollback(db, session_id=session_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/publish", response_model=Dict[str, Any])
async def publish_agent_schedule(
    session_id: int,
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    _publisher: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "TIMETABLE_COMMITTEE"])),
):
    """Publish the session's validated candidate as a new timetable version."""
    version_label = str(payload.get("version_label") or "").strip()
    if not version_label:
        raise HTTPException(status_code=400, detail="version_label is required")

    from app.services.tool_registry import ToolRegistry
    from app.models.agent import AgentSession
    from sqlalchemy import select as _select

    inst_id = _require_tenant_scope(db)
    sess_stmt = _select(AgentSession).where(
        AgentSession.id == session_id,
        AgentSession.institution_id == inst_id,
    )
    session = (await db.execute(sess_stmt)).scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")

    entries = payload.get("entries") or (session.context or {}).get("candidate_entries") or []
    if not entries:
        raise HTTPException(
            status_code=400,
            detail="No candidate schedule to publish. Run a repair first.",
        )
    try:
        return await ToolRegistry.publish_schedule(
            db,
            session_id=session_id,
            entries=entries,
            version_label=version_label,
            notes=str(payload.get("notes") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/assign-faculty", response_model=Dict[str, Any])
async def assign_faculty(
    session_id: int,
    payload: AssignFacultyRequest,
    db: AsyncSession = Depends(get_db),
):
    """Assign instructors to one timetable entry, refusing double-bookings."""
    from app.services.tool_registry import ToolRegistry
    try:
        return await ToolRegistry.assign_faculty_to_entry(
            db, session_id=session_id, entry_id=payload.entry_id,
            faculty_ids=payload.faculty_ids,
            expected_version_token=payload.expected_version_token,
        )
    except ValueError as exc:
        message = str(exc)
        status = 404 if "not found" in message.lower() else 400
        raise HTTPException(status_code=status, detail=message) from exc


@router.post("/sessions/{session_id}/create-entry", response_model=Dict[str, Any])
async def create_entry(
    session_id: int,
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
):
    """Create a new class slot, refusing any placement that clashes."""
    required = ["section", "subject", "day", "period", "room"]
    missing = [k for k in required if not payload.get(k)]
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing required field(s): {missing}")
    version_id = payload.get("version_id")
    if type(version_id) is not int or version_id < 1:
        raise HTTPException(status_code=422, detail="version_id must be a positive integer")

    from app.services.tool_registry import ToolRegistry
    try:
        return await ToolRegistry.create_timetable_entry(
            db,
            session_id=session_id,
            section=str(payload["section"]),
            subject=str(payload["subject"]),
            day=str(payload["day"]),
            period=int(payload["period"]),
            room=str(payload["room"]),
            entry_type=str(payload.get("entry_type") or "L"),
            faculty_ids=[int(f) for f in (payload.get("faculty_ids") or [])],
            version_id=version_id,
            shift_code=str(payload["shift_code"]) if payload.get("shift_code") is not None else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/delete-entry", response_model=Dict[str, Any])
async def delete_entry(
    session_id: int,
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
):
    """Delete a timetable entry, safely releasing the slot with audit trace."""
    entry_id = payload.get("entry_id")
    if not entry_id:
        raise HTTPException(status_code=400, detail="entry_id is required")

    from app.services.tool_registry import ToolRegistry
    try:
        return await ToolRegistry.delete_timetable_entry(
            db,
            session_id=session_id,
            entry_id=int(entry_id),
            reason=str(payload.get("reason") or "agent_cancel_slot"),
        )
    except ValueError as exc:
        message = str(exc)
        status = 404 if "not found" in message.lower() else 400
        raise HTTPException(status_code=status, detail=message) from exc


@router.post("/simulate/{scenario_type}", response_model=Dict[str, Any])
async def simulate_disruption_scenario(
    scenario_type: str,
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
):
    session_id = payload.get("session_id")
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required")

    import time
    s_id = int(session_id)
    now = time.time()
    if (
        s_id in _in_progress_simulations or (
            s_id in _last_simulation_times and (now - _last_simulation_times[s_id]) < 1.0
        )
    ):
        raise HTTPException(status_code=429, detail="Simulation cooldown active. Please wait 1 second before triggering consecutive disruptions.")
    _in_progress_simulations.add(s_id)

    from app.services.mission_simulator import MissionSimulator
    try:
        return await MissionSimulator.trigger_scenario(
            db,
            session_id=int(session_id),
            scenario_type=scenario_type,
            target_code=payload.get("target_code") or payload.get("room_code") or payload.get("faculty_name"),
            affected_sections=payload.get("affected_sections") or [],
            payload_extra=payload.get("extra") or {}
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        _last_simulation_times[s_id] = time.time()
        _in_progress_simulations.discard(s_id)


@router.get("/stream/{session_id}", response_model=Dict[str, Any])
async def get_agent_stream_status(session_id: int, db: AsyncSession = Depends(get_db)):
    """HTTP fallback for agent stream status and polling clients."""
    from app.services.agent_service import AgentService
    try:
        session = await AgentService.get_session(db, session_id)
        if not session:
            return {"session_id": session_id, "status": "idle", "active_phase": "idle", "connected": False}
        return {
            "session_id": session_id,
            "status": session.get("status", "idle"),
            "active_phase": session.get("active_phase", "idle"),
            "connected": True
        }
    except Exception:
        return {"session_id": session_id, "status": "idle", "active_phase": "idle", "connected": False}


@router.websocket("/stream/{session_id}")
async def stream_agent_events(websocket: WebSocket, session_id: int):
    from app.core.database import ensure_websocket_auth
    from starlette.websockets import WebSocketState
    if websocket.client_state == WebSocketState.DISCONNECTED:
        return
    current_user = getattr(websocket.state, "authenticated_user", None)
    if not isinstance(current_user, dict):
        await websocket.close(code=4401, reason="Authentication required")
        return
    from app.models.agent import AgentSession
    async with tenant_session(current_user["institution_id"]) as db:
        row = await db.execute(
            select(AgentSession.id).where(
                AgentSession.id == session_id,
                AgentSession.institution_id == current_user["institution_id"],
            )
        )
        if row.scalar_one_or_none() is None:
            await websocket.close(code=4404)
            return
    from app.services.agent_websocket_manager import agent_ws_manager
    await agent_ws_manager.connect(session_id, websocket, subprotocol="vfstr-auth")
    try:
        while True:
            # Keep connection alive & listen for client messages
            data = await websocket.receive_text()
            if data == "ping":
                await ensure_websocket_auth(websocket)
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        agent_ws_manager.disconnect(session_id, websocket)
    except Exception:
        agent_ws_manager.disconnect(session_id, websocket)


@router.post("/sessions/{session_id}/consensus", response_model=Dict[str, Any])
async def evaluate_multi_agent_consensus(
    session_id: int,
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
):
    entries = payload.get("entries") or []
    from app.services.multi_agent_consensus import MultiAgentConsensusEngine
    try:
        return await MultiAgentConsensusEngine.evaluate_consensus(
            db,
            session_id=session_id,
            timetable_entries=entries
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/multi-agent/synthesize", response_model=Dict[str, Any])
async def run_multi_agent_synthesis(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db)
):
    """Trigger collaborative multi-agent timetable synthesis across all 7 specialized agents."""
    version_id = int(payload.get("version_id", 12))
    rounds = int(payload.get("max_rounds", 5))
    scope = str(payload.get("scope", "ALL"))
    target_sections = payload.get("target_sections") or []
    user_directive = payload.get("user_directive")
    session_id = payload.get("session_id")

    from app.services.multi_agent_scheduler import MasterArbiterAgent
    arbiter = MasterArbiterAgent(db=db, session_id=session_id)

    async def broadcast_progress(update: Dict[str, Any]) -> None:
        if not session_id:
            return
        try:
            from app.services.agent_websocket_manager import agent_ws_manager
            await agent_ws_manager.broadcast_event(
                int(session_id),
                {"type": "SYNTHESIS_PROGRESS", **update},
            )
        except Exception:
            # Progress delivery is best-effort; synthesis remains authoritative.
            return

    return await arbiter.execute_collaborative_synthesis(
        target_version_id=version_id,
        max_negotiation_rounds=rounds,
        scope=scope,
        target_sections=target_sections,
        user_directive=user_directive,
        progress_callback=broadcast_progress if session_id else None,
    )


@router.get("/multi-agent/sections", response_model=Dict[str, Any])
async def get_multi_agent_sections(
    version_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    """Returns unique academic sections and branches for targeted agent scheduling."""
    from sqlalchemy import distinct
    from app.models.section import Section
    from app.models.timetable import TimetableEntry
    from app.services.timetable_service import TimetableService
    vid = await TimetableService._resolve_version_id(db, version_id)
    sorted_secs: List[str] = []
    if vid is not None:
        from app.core.tenant_context import current_institution_id
        tenant_id = db.info.get("institution_id") or current_institution_id()
        stmt = (
            select(distinct(Section.name))
            .join(TimetableEntry, TimetableEntry.section_id == Section.id)
            .where(TimetableEntry.timetable_version_id == vid)
        )
        if tenant_id is not None:
            stmt = stmt.where(TimetableEntry.institution_id == tenant_id)
        rows = (await db.execute(stmt.order_by(Section.name))).scalars().all()
        sorted_secs = sorted({str(name).strip() for name in rows if name and str(name).strip()})
    y2 = [s for s in sorted_secs if "II " in s]
    y3 = [s for s in sorted_secs if "III " in s]
    y4 = [s for s in sorted_secs if "IV " in s]
    others = [s for s in sorted_secs if s not in y2 and s not in y3 and s not in y4]

    return {
        "version_id": vid,
        "total_sections": len(sorted_secs),
        "all_sections": sorted_secs,
        "by_year": {
            "II_YEAR": y2,
            "III_YEAR": y3,
            "IV_YEAR": y4,
            "OTHER": others
        }
    }


def _evaluate_multi_agent_entries(slots: List[Dict[str, Any]], *, context=None) -> Dict[str, Any]:
    """Run the same seven-vote gate for source audits, draft audits, and publishing."""
    from app.services.multi_agent_scheduler import (
        SectionCurriculumAgent, FacultyWorkloadAgent, VenueBlockAgent, TemporalFlowAgent,
        StudentWelfareAgent, LabTechInfraAgent
    )
    from backend.solver.conflict_checker import ConflictChecker

    ctx = context or {}
    curriculum = {}
    if context is not None:
        policy = ctx["approved_policy_snapshot"]
        participants = set(ctx["minors_honors_participating_sections"])
        curriculum = dict(
            year4_sl_parameters=policy.get("YEAR4_SL")["parameters"],
            minors_honors_scope_mode=ctx["minors_honors_scope_mode"],
            minors_honors_participating_sections=[
                s["name"] for s in ctx["sections"] if str(s["id"]) in participants
            ],
            section_years_by_id=ctx["section_years_by_id"],
        )
    vote_c = SectionCurriculumAgent.cast_vote(slots, **curriculum)
    vote_f = FacultyWorkloadAgent.cast_vote(slots, approved_hard_daily_caps=ctx.get("faculty_daily_caps"))
    vote_v = VenueBlockAgent.cast_vote(slots)
    vote_t = TemporalFlowAgent.cast_vote(slots)
    vote_w = StudentWelfareAgent.cast_vote(slots)
    vote_i = LabTechInfraAgent.cast_vote(slots)

    report = (ConflictChecker(time_slots=ctx["time_slots"], allow_dynamic_calendar=True).detect(
        slots, context=ctx, check_extended_rules=True) if context is not None else ConflictChecker().detect(slots))
    validator_vote = {
        "agent": "ValidatorAgent",
        "vote": "APPROVE" if report.total_hard_violations == 0 else "REJECT",
        "violations": report.total_hard_violations,
        "has_veto_power": True,
        "rationale": "Ground truth verified: 0 hard clashes." if report.total_hard_violations == 0 else f"VETO: {report.total_hard_violations} hard clashes detected.",
        "metrics": {
            "room_clashes": report.room_clashes,
            "faculty_clashes": report.faculty_clashes,
            "student_clashes": report.student_clashes,
        },
    }
    votes = [
        {"agent": vote.agent_name, "vote": vote.vote, "violations": vote.violations_detected, "has_veto_power": getattr(vote, "has_veto_power", True), "rationale": vote.rationale, "metrics": vote.metrics}
        for vote in (vote_c, vote_f, vote_v, vote_t, vote_w, vote_i)
    ] + [validator_vote]
    unanimous = all(vote["vote"] == "APPROVE" for vote in votes)
    return {
        "total_slots": len(slots),
        "unanimous": unanimous,
        "status": "APPROVED" if unanimous else "REJECTED",
        "votes": votes,
        "hard_violations": report.total_hard_violations,
    }


async def _validate_builder_candidate_coverage(
    db: AsyncSession,
    source_version_id: int,
    candidate_entries: List[Dict[str, Any]],
) -> None:
    """Refuse to publish a partial Builder candidate against its chosen source."""
    from app.services.timetable_service import TimetableService

    source = await TimetableService.get_version_timetable(
        db, version_id=source_version_id, section_name="ALL"
    )
    source_entries = source.get("entries", [])

    def counts(entries: List[Dict[str, Any]]) -> Counter[str]:
        return Counter(
            str(entry.get("section") or "").strip().upper()
            for entry in entries
            if str(entry.get("section") or "").strip()
        )

    expected = counts(source_entries)
    actual = counts(candidate_entries)
    if not expected:
        raise HTTPException(status_code=404, detail=f"Source timetable version {source_version_id} is empty or unavailable.")
    if actual != expected:
        missing = {
            section: expected[section] - actual[section]
            for section in expected
            if expected[section] > actual[section]
        }
        extra = {
            section: actual[section] - expected[section]
            for section in actual
            if actual[section] > expected[section]
        }
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Publishing requires the complete schedule from the selected source version.",
                "missing_slots_by_section": missing,
                "extra_slots_by_section": extra,
            },
        )


@api_route_by_method(router, "/multi-agent/audit", methods=("GET", "POST"), response_model=Dict[str, Any])
async def run_multi_agent_audit(
    version_id: Optional[int] = Query(None),
    payload: Optional[Dict[str, Any]] = None,
    db: AsyncSession = Depends(get_db)
):
    """Instant 7-agent audit across curriculum, faculty, venue/blocks, temporal flow, student welfare, lab infra, and validator."""
    from app.services.timetable_service import TimetableService
    resolved_vid = await TimetableService._resolve_version_id(db, version_id)
    vid = resolved_vid
    tt = await TimetableService.get_version_timetable(db, version_id=vid, section_name="ALL") if vid is not None else {"entries": []}
    # POST can audit an unsaved UI draft with the same seven integrity checks.
    # GET retains the existing saved-version behavior; this never persists entries.
    slots = payload["entries"] if payload is not None and "entries" in payload else tt.get("entries", [])
    if not isinstance(slots, list) or not slots:
        raise HTTPException(status_code=400, detail="No timetable entries available to validate")

    audit = await asyncio.to_thread(_evaluate_multi_agent_entries, slots)
    return {
        "version_id": vid,
        **audit,
    }


@router.post("/multi-agent/publish", response_model=Dict[str, Any])
async def publish_multi_agent_timetable(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    _publisher: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "TIMETABLE_COMMITTEE"])),
):
    """Commit approved multi-agent schedule as a new official TimetableVersion."""
    from app.services.write_tools import publish_schedule
    label = str(payload.get("version_label") or "AUTO-V6")
    entries = payload.get("entries") or []
    if not entries:
        raise HTTPException(status_code=400, detail="No entries provided to publish")
    source_version_id = await _require_timetable_version(
        db,
        payload.get("source_version_id", payload.get("version_id")),
    )
    await _validate_builder_candidate_coverage(db, source_version_id, entries)
    validation = _evaluate_multi_agent_entries(entries)
    if not validation["unanimous"]:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Publishing is blocked until all seven agents approve the complete candidate.",
                "validation": validation,
            },
        )
    try:
        return await publish_schedule(
            db=db,
            session_id=payload.get("session_id", 1),
            entries=entries,
            version_label=label,
            source_version_id=source_version_id,
            notes=payload.get("notes", "Published by Autonomous 7-Agent Society")
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =====================================================================
# NEXT-GEN AGENT EXTENSIONS: SUBSTITUTE, EXAMS, PARETO, TELEMETRY, V2
# =====================================================================

@router.post("/substitute/find-candidates", response_model=Dict[str, Any])
@router.get("/substitute/find-candidates", response_model=Dict[str, Any])
@router.get("/substitutes", response_model=Dict[str, Any])
async def find_substitute_candidates(
    payload: Optional[Dict[str, Any]] = None,
    faculty_name: Optional[str] = Query(None),
    day: Optional[str] = Query(None),
    period: Optional[int] = Query(None),
    subject: Optional[str] = Query(None),
    version_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    """Identifies and ranks eligible substitute faculty adhering to AICTE hours and daily fatigue limits."""
    pl = payload or {}
    fn = str(pl.get("faculty_name") or faculty_name or "").strip()
    if not fn:
        raise HTTPException(status_code=400, detail="faculty_name is required")

    from app.services.substitute_dispatcher import SubstituteDispatcher
    from app.services.timetable_service import TimetableService
    resolved_v = await TimetableService._resolve_version_id(db, pl.get("version_id") or version_id)
    return await SubstituteDispatcher.find_candidate_substitutes(
        db=db,
        faculty_name=fn,
        day=pl.get("day") or day,
        period=pl.get("period") or period,
        subject_code=pl.get("subject") or subject,
        version_id=resolved_v
    )


@router.get("/substitute/faculty-slots", response_model=Dict[str, Any])
@router.get("/substitute/teacher-schedule", response_model=Dict[str, Any])
async def get_faculty_scheduled_slots(
    faculty_name: str = Query(..., description="Faculty member full name"),
    version_id: Optional[int] = Query(None, description="Timetable version ID"),
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    """Retrieves all scheduled classes, subjects, sections, and venues for a teacher to enable one-click substitution."""
    from app.services.substitute_dispatcher import SubstituteDispatcher
    return await SubstituteDispatcher.get_faculty_schedule_summary(
        db=db,
        faculty_name=faculty_name,
        version_id=version_id
    )


@router.post("/substitute/dispatch", response_model=Dict[str, Any])
async def dispatch_substitute_faculty(
    payload: SubstituteDispatchRequest,
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    """Executes safe substitute assignment with pre-snapshot rollback guard and ground-truth validation."""
    from app.services.substitute_dispatcher import SubstituteDispatcher
    try:
        return await SubstituteDispatcher.dispatch_substitute(
            db=db,
            session_id=payload.session_id,
            entry_id=payload.entry_id,
            substitute_faculty_id=payload.substitute_faculty_id,
            original_faculty_name=payload.original_faculty_name,
            reason=payload.reason,
            expected_version_id=payload.expected_version_id,
            expected_version_token=payload.expected_version_token,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/substitute/request-whatsapp", response_model=Dict[str, Any])
async def request_substitute_whatsapp(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    _actor: Dict[str, Any] = Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    """Dispatches interactive WhatsApp substitute request via NotificationGatewayPort (ADR-0005)."""
    entry_id = payload.get("entry_id")
    session_id = payload.get("session_id")
    if not entry_id:
        raise HTTPException(status_code=400, detail="entry_id is required")

    from app.services.substitute_dispatcher import SubstituteDispatcher
    try:
        return await SubstituteDispatcher.request_substitute_via_whatsapp(
            db=db,
            session_id=int(session_id) if session_id else None,
            entry_id=int(entry_id),
            substitute_faculty_id=int(payload["substitute_faculty_id"]) if payload.get("substitute_faculty_id") else None,
            phone_number=payload.get("phone_number") or payload.get("phone"),
            original_faculty_name=payload.get("original_faculty_name"),
            reason=str(payload.get("reason") or "Faculty medical / emergency leave"),
            idempotency_key=idempotency_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/substitute/webhook", response_model=Dict[str, Any])
async def handle_substitute_whatsapp_webhook(
    request: Request,
    db: AsyncSession = Depends(get_webhook_db)
):
    """Authenticates the configured WAHA webhook before processing substitute replies."""
    from app.services.substitute_dispatcher import SubstituteDispatcher
    secret = os.getenv("WAHA_WEBHOOK_HMAC_KEY")
    body = await request.body()
    if not SubstituteDispatcher.verify_waha_webhook_signature(
        body,
        request.headers.get("X-Webhook-Hmac"),
        request.headers.get("X-Webhook-Hmac-Algorithm"),
        secret,
    ):
        raise HTTPException(status_code=401, detail="Invalid or missing WAHA webhook signature")
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="Webhook payload must be a JSON object")
        if str(payload.get("event") or "").strip().lower() == "message.ack":
            from app.services.notifications.waha_ack_reconciliation import reconcile_waha_message_ack
            return await reconcile_waha_message_ack(db, payload)
        return await SubstituteDispatcher.handle_whatsapp_webhook(db=db, payload=payload)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid WhatsApp webhook payload") from exc


@router.post("/substitute/confirm-whatsapp", response_model=Dict[str, Any])
async def confirm_substitute_whatsapp(
    request: Request,
    db: AsyncSession = Depends(get_webhook_db)
):
    """Authenticated compatibility alias for the WAHA webhook."""
    return await handle_substitute_whatsapp_webhook(request=request, db=db)


@router.get("/substitute/pending-requests", response_model=Dict[str, Any])
async def get_pending_substitute_requests(
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["DEPT_COORDINATOR", "HOD", "ADMIN"])),
):
    """Returns durable, tenant-scoped offers without exposing callback secrets."""
    try:
        from app.services.substitute_offer_service import list_offers
        from app.models.substitute_offer import SubstituteOfferOutbox
        institution_id = int(actor["institution_id"])
        offers = await list_offers(db, institution_id)
        outbox_rows = (await db.execute(select(SubstituteOfferOutbox).where(
            SubstituteOfferOutbox.institution_id == institution_id,
            SubstituteOfferOutbox.offer_id.in_([int(row.id) for row in offers] or [-1]),
        ).order_by(SubstituteOfferOutbox.id.asc()))).scalars().all()
        latest_delivery = {}
        for row in outbox_rows:
            latest_delivery[int(row.offer_id)] = row.status
        reqs = [{
            "offer_id": int(offer.id),
            # Compatibility identifier only; never return the provider callback token.
            "token": f"offer-{int(offer.id)}",
            "created_at": offer.created_at.timestamp() if offer.created_at else None,
            "substitute_name": offer.candidate_name,
            "phone_number": "Registered phone",
            "status": offer.status,
            "entry_id": int(offer.timetable_entry_id),
            "dispatch_record": {"status": latest_delivery.get(int(offer.id), "UNKNOWN")},
        } for offer in offers]
        return {
            "total_pending": sum(r.get("status") in {"PENDING", "PENDING_SEND", "RESPONSE_QUEUED"} for r in reqs),
            "total_requests": len(reqs),
            "requests": reqs
        }
    except Exception as exc:
        if "does not exist" in str(exc) or "UndefinedTable" in type(exc).__name__:
            logger.warning("Substitute offer tables not yet provisioned in tenant DB: %s", exc)
            return {
                "total_pending": 0,
                "total_requests": 0,
                "requests": []
            }
        raise


@router.post("/substitute/outbox/{outbox_id}/retry", response_model=Dict[str, Any], status_code=202)
async def retry_ambiguous_substitute_delivery(
    outbox_id: int,
    payload: SubstituteOutboxRetryRequest,
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    """Retry an ambiguous provider send only after an administrator verifies non-delivery."""
    from app.models.agent import AgentEvent
    from app.models.substitute_offer import SubstituteOfferOutbox
    from app.services.substitute_offer_service import authorize_retry

    institution_id = int(actor["institution_id"])
    try:
        row = await authorize_retry(
            db,
            institution_id,
            outbox_id,
            confirmed_not_delivered=payload.confirmed_not_delivered,
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    current = (await db.execute(select(SubstituteOfferOutbox).where(
        SubstituteOfferOutbox.institution_id == institution_id,
        SubstituteOfferOutbox.id == outbox_id,
    ))).scalar_one()
    from app.models.substitute_offer import SubstituteOffer
    offer = (await db.execute(select(SubstituteOffer).where(
        SubstituteOffer.institution_id == institution_id,
        SubstituteOffer.id == current.offer_id,
    ))).scalar_one()
    db.add(AgentEvent(
        institution_id=institution_id,
        session_id=int(offer.session_id),
        event_type="SUBSTITUTE_OUTBOX_RETRY_AUTHORIZED",
        source="administrator",
        severity="medium",
        summary=f"An administrator authorized retry for substitute outbox #{outbox_id}.",
        payload={"outbox_id": outbox_id, "offer_id": int(offer.id), "actor": str(actor.get("sub") or ""), "reason": payload.reason[:2000]},
    ))
    await db.commit()
    enqueue_status = "QUEUED"
    try:
        from backend.tasks.substitute_offer_tasks import deliver_substitute_offer_outbox
        deliver_substitute_offer_outbox.delay(
            institution_id,
            int(offer.id),
            str(current.message_kind),
            int(current.id),
        )
    except Exception as exc:
        enqueue_status = f"PENDING_RECONCILIATION:{type(exc).__name__}"
    return {"status": "RETRY_QUEUED", "outbox_id": int(row.id), "offer_id": int(offer.id), "enqueue_status": enqueue_status}


@router.post("/substitute/offers/{offer_id}/resume-response", response_model=Dict[str, Any], status_code=202)
async def resume_queued_substitute_response(
    offer_id: int,
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    """Re-enqueue a verified callback whose worker publish was interrupted."""
    from app.models.agent import AgentEvent
    from app.models.substitute_offer import SubstituteOffer

    institution_id = int(actor["institution_id"])
    offer = (await db.execute(select(SubstituteOffer).where(
        SubstituteOffer.institution_id == institution_id,
        SubstituteOffer.id == offer_id,
    ).with_for_update())).scalar_one_or_none()
    if offer is None:
        raise HTTPException(status_code=404, detail="Substitute offer was not found")
    if offer.status != "RESPONSE_QUEUED" or offer.response_action not in {"ACCEPT", "REJECT"}:
        raise HTTPException(status_code=409, detail="Only a verified queued response can be resumed")
    db.add(AgentEvent(
        institution_id=institution_id,
        session_id=int(offer.session_id),
        event_type="SUBSTITUTE_RESPONSE_RESUME_REQUESTED",
        source="administrator",
        severity="medium",
        summary=f"An administrator re-enqueued callback processing for offer #{offer_id}.",
        payload={"offer_id": offer_id, "actor": str(actor.get("sub") or "")},
    ))
    await db.commit()
    try:
        from backend.tasks.substitute_offer_tasks import process_substitute_offer_response
        process_substitute_offer_response.delay(institution_id, offer_id)
    except Exception as exc:
        return {"status": "RESPONSE_QUEUED", "offer_id": offer_id, "enqueue_status": f"PENDING_RECONCILIATION:{type(exc).__name__}"}
    return {"status": "RESPONSE_QUEUED", "offer_id": offer_id, "enqueue_status": "QUEUED"}


@router.get("/exam/overview", response_model=Dict[str, Any])
@router.get("/exam/meta", response_model=Dict[str, Any])
async def get_exam_overview_metadata(
    version_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    coordinator=Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    """Retrieves live database metadata for exam generation: active cohorts, subjects, halls, and invigilator pool."""
    from app.services.exam_scheduler_agent import ExamSchedulerAgent
    return await ExamSchedulerAgent.get_exam_overview(
        db=db,
        version_id=version_id
    )


@router.post("/exam/generate", response_model=Dict[str, Any])
@router.post("/exam/jobs", response_model=Dict[str, Any])
async def generate_exam_schedule(
    payload: Optional[Dict[str, Any]] = None,
    db: AsyncSession = Depends(get_db),
    coordinator=Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    """Validate and enqueue; optimization never runs in the API event loop."""
    from app.services.exam_planner import validate_options
    from backend.tasks.exam_tasks import run_exam_task
    p = payload or {}
    # Tenant identity comes from the verified user membership, never request JSON.
    p["institution_id"] = coordinator["institution_id"]
    try:
        validate_options(p)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    from uuid import uuid4
    job_id = str(uuid4())
    from datetime import datetime, timezone
    from app.models.solver_run import SolverRun
    owner_run = SolverRun(
        institution_id=p["institution_id"],
        started_at=datetime.now(timezone.utc),
        algorithm="CP-SAT-EXAM",
        status="pending",
        celery_job_id=job_id,
        config={k: v for k, v in p.items() if k != "exam_inputs"},
        scope_json={"sections": p.get("target_sections", [])},
    )
    db.add(owner_run)
    await db.commit()
    try:
        run_exam_task.apply_async(args=[p], task_id=job_id)
    except Exception as exc:
        owner_run.status = "failed"
        owner_run.completed_at = datetime.now(timezone.utc)
        owner_run.error_message = "The examination job could not be queued."
        await db.commit()
        logger.warning("Failed to enqueue exam job (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="The background job service is temporarily unavailable. Please retry shortly.",
            headers={"Retry-After": "3"},
        ) from exc
    return {"status": "QUEUED", "job_id": job_id}


@router.get("/exam/jobs/{job_id}", response_model=Dict[str, Any])
async def get_exam_job(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    coordinator=Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    from uuid import UUID
    try:
        UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid exam job ID")
    institution_id = coordinator.get("institution_id") if isinstance(coordinator, dict) else None
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=403, detail="Authenticated institution scope is required")
    from sqlalchemy import select
    from app.models.solver_run import SolverRun
    saved_run = (await db.execute(select(SolverRun).where(
        SolverRun.institution_id == institution_id,
        SolverRun.algorithm == "CP-SAT-EXAM",
        SolverRun.celery_job_id == job_id,
    ))).scalar_one_or_none()
    if saved_run is None:
        # Never query global Celery state until a tenant-owned run proves that
        # this job ID belongs to the caller's institution.
        raise HTTPException(status_code=404, detail="Examination job not found")
    if saved_run and saved_run.result_json is not None:
        return {"status": "SUCCESS", "result": saved_run.result_json}
    if saved_run and saved_run.status == "failed":
        return {"status": "FAILURE", "error": saved_run.error_message or "Examination planning failed."}
    if saved_run and saved_run.status == "cancelled":
        return {"status": "REVOKED", "error": saved_run.error_message or "Examination planning was cancelled."}
    try:
        from backend.tasks.celery_app import celery_app
        from celery.result import AsyncResult
        job = AsyncResult(job_id, app=celery_app)
        if job.successful():
            # The task's result can briefly precede its database commit. Expose
            # only the result_json persisted on the tenant-owned run above.
            return {"status": "SUCCESS"}
        if job.failed():
            return {"status": "FAILURE", "error": "Exam generation failed. Check selected curriculum and resource availability."}
        return {"status": job.state}
    except Exception as exc:
        logger.warning("Failed to read exam job status (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="The background job service is temporarily unavailable. Please retry shortly.",
            headers={"Retry-After": "3"},
        ) from exc


@router.post("/exam/jobs/{job_id}/cancel", response_model=Dict[str, Any])
async def cancel_exam_job(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    coordinator=Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    """Cancel a queued exam solve, preserving the durable tenant-owned run.

    The row lock serializes this state change with the worker's pending-to-
    running claim. Celery revoke is best-effort; the worker checks this durable
    state before invoking the solver, so a delayed delivery cannot start work.
    """
    from datetime import datetime, timezone
    from uuid import UUID
    from sqlalchemy import select
    from app.models.audit_log import AuditLog
    from app.models.solver_run import SolverRun

    try:
        UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid exam job ID")
    institution_id = coordinator.get("institution_id") if isinstance(coordinator, dict) else None
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=403, detail="Authenticated institution scope is required")

    run = (await db.execute(select(SolverRun).where(
        SolverRun.institution_id == institution_id,
        SolverRun.algorithm == "CP-SAT-EXAM",
        SolverRun.celery_job_id == job_id,
    ).with_for_update())).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="Examination job not found")
    if str(run.status) not in {"pending", "cancelled"}:
        raise HTTPException(status_code=409, detail="Only a queued examination job can be cancelled")

    if str(run.status) == "pending":
        now = datetime.now(timezone.utc)
        run.status = "cancelled"
        run.completed_at = now
        run.error_message = "Cancelled by an authorized coordinator before exam solving started."
        db.add(AuditLog(
            institution_id=institution_id,
            user_id=str(coordinator.get("sub") or "")[:50] or None,
            action="CANCEL_EXAM_JOB",
            entity_type="solver_run",
            entity_id=str(run.id),
            old_values={"status": "pending", "celery_job_id": job_id},
            new_values={"status": "cancelled", "cancelled_at": now.isoformat()},
        ))
        await db.commit()

    # Repeated requests re-try revoke if the prior broker call was unavailable.
    # The database state remains authoritative in either case.
    revoke_requested = False
    try:
        from backend.tasks.celery_app import celery_app
        celery_app.control.revoke(job_id, terminate=False)
        revoke_requested = True
    except Exception as exc:
        logger.warning("Failed to revoke cancelled exam job (%s)", type(exc).__name__)
    return {"status": "CANCELLED", "job_id": job_id, "revoke_requested": revoke_requested}


def _exam_run_metrics_fields(run) -> Dict[str, Any]:
    result = run.result_json or {}
    metrics_status = result.get("metrics_status")
    if metrics_status is None:
        metrics_status = "MEASURED" if result.get("status") == "COMPLETED" else "NOT_MEASURED"
    return {
        "hard_violations": run.hard_violations if metrics_status == "MEASURED" else None,
        "metrics_status": metrics_status,
    }


@router.get("/exam/runs", response_model=Dict[str, Any])
async def list_exam_runs(
    limit: int = Query(25, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    coordinator=Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    """Lists durable examination planning runs for the coordinator history view."""
    from sqlalchemy import select
    from app.models.solver_run import SolverRun
    rows = (await db.execute(
        select(SolverRun).where(
            SolverRun.institution_id == coordinator["institution_id"],
            SolverRun.algorithm == "CP-SAT-EXAM",
        )
        .order_by(SolverRun.started_at.desc(), SolverRun.id.desc()).limit(limit)
    )).scalars().all()
    return {"runs": [{
        "id": row.id,
        "job_id": row.celery_job_id,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "status": row.status,
        "algorithm": row.algorithm,
        "config": row.config or {},
        **_exam_run_metrics_fields(row),
        "runtime_seconds": row.runtime_seconds,
        "error_message": row.error_message,
        "has_result": row.result_json is not None,
    } for row in rows]}


@router.get("/exam/runs/{run_id}", response_model=Dict[str, Any])
async def get_exam_run(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    coordinator=Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    """Loads a persisted exam result, including student tickets when imported."""
    from app.models.solver_run import SolverRun
    institution_id = coordinator.get("institution_id") if isinstance(coordinator, dict) else None
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=403, detail="Authenticated institution scope is required")
    row = (await db.execute(select(SolverRun).where(
        SolverRun.id == run_id,
        SolverRun.institution_id == institution_id,
        SolverRun.algorithm == "CP-SAT-EXAM",
    ))).scalar_one_or_none()
    if not row or row.algorithm != "CP-SAT-EXAM":
        raise HTTPException(status_code=404, detail="Examination run not found")
    return {
        "id": row.id, "job_id": row.celery_job_id, "status": row.status,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "config": row.config or {},
        **_exam_run_metrics_fields(row),
        "runtime_seconds": row.runtime_seconds, "error_message": row.error_message,
        "result": row.result_json,
    }


@router.post("/pareto/evaluate", response_model=Dict[str, Any])
async def evaluate_pareto_frontier(
    payload: Optional[Dict[str, Any]] = None,
    db: AsyncSession = Depends(get_db)
):
    """Evaluates multi-objective Pareto trade-offs across Faculty, Student, and Infrastructure profiles."""
    p = payload or {}
    from app.services.pareto_optimizer import ParetoOptimizer
    resolved_v = await _require_timetable_version(db, p.get("version_id"))
    return await ParetoOptimizer.evaluate_timetable(
        db=db,
        version_id=resolved_v,
        candidate_entries=p.get("entries")
    )


@router.post("/hierarchical/solve", response_model=Dict[str, Any])
async def solve_hierarchically(
    payload: Optional[Dict[str, Any]] = None,
    db: AsyncSession = Depends(get_db)
):
    """Triggers V2 Hierarchical Domain Decomposition (Phase 1 Macro Locks -> Phase 2 Parallel Micro-Solvers)."""
    p = payload or {}
    from app.solver.hierarchical_decomposer import HierarchicalDecomposer
    resolved_v = await _require_timetable_version(db, p.get("version_id"))
    return await HierarchicalDecomposer.solve_hierarchically(
        db=db,
        version_id=resolved_v,
        timeout_seconds=int(p.get("timeout_seconds", 30))
    )


# ============================================================================
# Enhanced Agent Blueprint Endpoints (Individual 15-Agent Production Upgrades)
# ============================================================================

@router.post("/enhanced/curriculum-audit", response_model=Dict[str, Any])
async def audit_enhanced_curriculum(payload: Dict[str, Any]):
    """Audits CBCS elective baskets, section quotas, and prerequisite temporal ordering."""
    from app.services.enhanced_agent_blueprints import EnhancedSectionCurriculumAgent, ModularSectionSpec, ElectiveBasket
    raw_specs = payload.get("specs") or {}
    specs = {}
    for sec_id, s in raw_specs.items():
        baskets = [
            ElectiveBasket(
                basket_id=b.get("basket_id", "B1"),
                track_subjects=b.get("track_subjects", []),
                credit_hours=int(b.get("credit_hours", 3)),
                is_parallel_locked=bool(b.get("is_parallel_locked", True))
            )
            for b in s.get("elective_baskets", [])
        ]
        specs[sec_id] = ModularSectionSpec(
            section_id=sec_id,
            year=int(s.get("year", 2)),
            target_teaching_slots=int(s.get("target_teaching_slots", 36)),
            elective_baskets=baskets,
            prerequisite_pairs=s.get("prerequisite_pairs", [])
        )
    agent = EnhancedSectionCurriculumAgent(specs)
    return agent.audit_curriculum_integrity(payload.get("entries", []))


@router.post("/enhanced/faculty-welfare-audit", response_model=Dict[str, Any])
async def audit_enhanced_faculty_welfare(payload: Dict[str, Any]):
    """Audits Academic Load Index (ALI), circadian rest turnaround, and subject prep diversity."""
    from app.services.enhanced_agent_blueprints import EnhancedFacultyWorkloadAgent, FacultyProfile
    raw_profiles = payload.get("profiles") or {}
    profiles = {
        f_id: FacultyProfile(
            faculty_id=f_id,
            name=p.get("name", f_id),
            designation=p.get("designation", "Assistant Professor"),
            max_teaching_hours=int(p.get("max_teaching_hours", 16)),
            admin_load_equivalent=int(p.get("admin_load_equivalent", 0))
        )
        for f_id, p in raw_profiles.items()
    }
    agent = EnhancedFacultyWorkloadAgent(profiles)
    return agent.audit_faculty_welfare(payload.get("entries", []))


@router.post("/enhanced/transit-flow-audit", response_model=Dict[str, Any])
async def audit_enhanced_transit_flow(payload: Dict[str, Any]):
    """Audits 3D campus transit delays, floor elevation stairs penalties, and inter-block walks."""
    from app.services.enhanced_agent_blueprints import EnhancedVenueBlockAgent, RoomSpec
    raw_rooms = payload.get("rooms") or {}
    rooms = {
        r_code: RoomSpec(
            room_code=r_code,
            floor=int(r.get("floor", 1)),
            block=r.get("block", "New Block"),
            capacity=int(r.get("capacity", 60)),
            has_gpu=bool(r.get("has_gpu", False))
        )
        for r_code, r in raw_rooms.items()
    }
    agent = EnhancedVenueBlockAgent(rooms)
    return agent.audit_venue_flow(payload.get("entries", []))


@router.post("/enhanced/temporal-flow-audit", response_model=Dict[str, Any])
async def audit_enhanced_temporal_flow(payload: Dict[str, Any]):
    """Mitigates post-lunch cognitive slump for heavy theory courses in Period 6."""
    from app.services.enhanced_agent_blueprints import EnhancedTemporalFlowAgent
    agent = EnhancedTemporalFlowAgent()
    return agent.audit_pedagogical_flow(payload.get("entries", []))


@router.post("/enhanced/student-welfare-audit", response_model=Dict[str, Any])
async def audit_enhanced_student_welfare(payload: Dict[str, Any]):
    """Tracks continuous student cognitive load and flags uninterrupted >=4-hour marathons."""
    from app.services.enhanced_agent_blueprints import EnhancedStudentWelfareAgent
    agent = EnhancedStudentWelfareAgent()
    return agent.audit_mental_wellbeing(payload.get("entries", []))


@router.post("/enhanced/maintenance-audit", response_model=Dict[str, Any])
async def audit_enhanced_maintenance(payload: Dict[str, Any]):
    """Audits scheduled IT server/lab maintenance windows against allocations."""
    from app.services.enhanced_agent_blueprints import EnhancedLabTechInfraAgent, MaintenanceWindow
    windows = [
        MaintenanceWindow(
            room_code=w.get("room_code", ""),
            day=w.get("day", "SAT"),
            periods=w.get("periods", []),
            reason=w.get("reason", "Maintenance")
        )
        for w in payload.get("maintenance_windows", [])
    ]
    agent = EnhancedLabTechInfraAgent(windows)
    return agent.audit_hardware_availability(payload.get("entries", []))


@router.post("/enhanced/candidate-conflict-summary", response_model=Dict[str, Any])
async def summarize_enhanced_candidate_conflicts(payload: Dict[str, Any]):
    """Returns a bounded conflict scan and content digest, not timetable acceptance."""
    from app.services.enhanced_agent_blueprints import EnhancedValidatorAgent
    agent = EnhancedValidatorAgent()
    return agent.summarize_candidate_conflicts(payload.get("entries", []))


@router.post("/enhanced/proof-certificate", response_model=Dict[str, Any], deprecated=True)
async def generate_enhanced_proof_certificate(payload: Dict[str, Any]):
    """Deprecated compatibility route; returns only a bounded conflict summary."""
    return await summarize_enhanced_candidate_conflicts(payload)


@router.post("/enhanced/consensus-ballots", response_model=Dict[str, Any])
async def evaluate_enhanced_consensus(
    payload: Dict[str, Any],
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
):
    """Evaluates cryptographic stake-weighted ballots with HMAC-SHA256 verification and supermajority."""
    from app.services.enhanced_agent_blueprints import EnhancedMultiAgentConsensusEngine, CryptographicBallot
    if "secret_key" in payload:
        raise HTTPException(status_code=400, detail="Caller-supplied secret_key is forbidden; server signing key is mandatory.")
    raw_ballots = payload.get("ballots", [])
    if not isinstance(raw_ballots, list):
        raise HTTPException(status_code=422, detail="ballots must be a list")
    try:
        ballots = [
            CryptographicBallot(
                role=b["role"],
                stake_weight=float(b["stake_weight"]),
                vote=b["vote"],
                timestamp=b.get("timestamp", ""),
                signature=b["signature"]
            )
            for b in raw_ballots
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Invalid ballot payload: {exc}") from exc
    engine = EnhancedMultiAgentConsensusEngine()
    digest = str(payload.get("decision_digest", ""))
    secret = str(os.environ.get("TIMETABLE_HMAC_KEY") or "").strip()
    if not secret:
        raise HTTPException(status_code=503, detail="Consensus HMAC secret key (TIMETABLE_HMAC_KEY) is not configured")
    return engine.evaluate_weighted_consensus(ballots=ballots, decision_digest=digest, secret_key=secret)


@router.post("/enhanced/cnp-auction", response_model=Dict[str, Any])
async def run_contract_net_auction(payload: Dict[str, Any]):
    """Executes Contract Net Protocol (CNP) multi-round auction for scarce venues."""
    from app.services.enhanced_agent_blueprints import ContractNetNegotiator, ContractorBid
    bids = [
        ContractorBid(
            agent_name=b["agent_name"],
            proposed_cost=float(b["proposed_cost"]),
            candidate_room=b["candidate_room"],
            rationale=b.get("rationale", "")
        )
        for b in payload.get("bids", [])
    ]
    negotiator = ContractNetNegotiator(manager_name=str(payload.get("manager_name", "MasterArbiter")))
    return negotiator.evaluate_cfp_bids(
        task_id=str(payload.get("task_id", "TASK_001")),
        resource_id=str(payload.get("resource_id", "")),
        bids=bids
    )


@router.post("/mcp/rpc", response_model=Dict[str, Any])
async def handle_mcp_rpc(payload: Any = Body(...), db: AsyncSession = Depends(get_db)):
    """Authenticated JSON-RPC 2.0 HTTP route for bounded agent timetable tools."""
    from app.services.mcp_timetable_server import MCPTimetableServer, MCPRequest
    from pydantic import ValidationError

    if not isinstance(payload, dict):
        return MCPTimetableServer.invalid_request()
    request_id = payload.get("id")
    valid_request_id = (
        type(request_id) is int
        or (isinstance(request_id, str) and bool(request_id.strip()))
    )
    notification = "id" not in payload
    if not notification and not valid_request_id:
        return MCPTimetableServer.invalid_request()
    try:
        req = MCPRequest.model_validate(payload)
    except ValidationError:
        return MCPTimetableServer.invalid_request(request_id if valid_request_id else None)
    if req.jsonrpc != "2.0" or not req.method.strip():
        return MCPTimetableServer.invalid_request(request_id if valid_request_id else None)
    if notification:
        await MCPTimetableServer.process_rpc_request(req, db=db)
        return Response(status_code=204)
    return await MCPTimetableServer.process_rpc_request(req, db=db)


@router.post("/branch/create", response_model=Dict[str, Any])
async def create_ephemeral_branch(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN", "HOD"])),
):
    """Clones master timetable into an isolated ephemeral sandbox for agent dry-runs."""
    from app.services.ephemeral_branch_engine import EphemeralBranchEngine
    master_version_id = await _require_timetable_version(db, payload.get("master_version_id"))
    return await EphemeralBranchEngine.create_ephemeral_branch(
        db=db,
        master_version_id=master_version_id,
        branch_name=str(payload.get("branch_name", "dry_run")),
        agent_id=str(payload.get("agent_id", "MasterArbiter")),
        owner_user_id=str(actor.get("id") or actor.get("sub") or ""),
        policy_revision=str(payload["policy_revision"]) if payload.get("policy_revision") else None,
    )


@router.post("/branch/commit", response_model=Dict[str, Any])
async def commit_ephemeral_branch(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
):
    """Validates an ephemeral branch and emits an HMAC-SHA256 proof certificate."""
    from app.services.ephemeral_branch_engine import EphemeralBranchEngine
    if "secret_salt" in payload:
        raise HTTPException(status_code=400, detail="Caller-supplied secret_salt is forbidden; server signing salt is mandatory.")
    branch_id = str(payload.get("branch_id", ""))
    if not branch_id:
        raise HTTPException(status_code=400, detail="branch_id is required")
    secret_salt = str(os.environ.get("TIMETABLE_HMAC_SALT") or "").strip()
    if not secret_salt:
        raise HTTPException(status_code=503, detail="Branch commit HMAC salt (TIMETABLE_HMAC_SALT) is not configured")
    try:
        return await EphemeralBranchEngine.commit_branch_to_master(
            db=db,
            branch_id=branch_id,
            secret_salt=secret_salt,
            actor_user_id=str(actor.get("id") or actor.get("sub") or ""),
            expected_policy_revision=str(payload["policy_revision"]) if payload.get("policy_revision") else None,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Substitute Dispatcher — WhatsApp Webhook Endpoints
# Implements the three REST surfaces required by SubstituteDispatcher:
#   POST /api/v1/agent/substitute/request-whatsapp  → dispatch substitute request
#   GET  /api/v1/agent/substitute/pending-requests  → list in-flight requests
#   POST /api/v1/agent/substitute/webhook           → WAHA callback
# ---------------------------------------------------------------------------

# Compatibility names share the authoritative route handlers above.
request_substitute_via_whatsapp = request_substitute_whatsapp
list_pending_substitute_requests = get_pending_substitute_requests


@router.get("/whatsapp/status", response_model=Dict[str, Any])
async def get_whatsapp_gateway_status(
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    """Returns the tenant's configured adapter and its current connection state."""
    from app.services.notification_gateway import WAHAWhatsAppAdapter
    from app.services.whatsapp_gateway_settings import get_tenant_notification_gateway
    institution_id = int(_actor["institution_id"])
    gw = await get_tenant_notification_gateway(db, institution_id)
    if isinstance(gw, WAHAWhatsAppAdapter):
        status = await gw.get_session_status()
        status["mode"] = "waha"
        return status

    # The supported non-WAHA adapter is the in-memory console simulator.
    from app.services.notification_gateway import ConsoleNotificationAdapter
    mode = "console" if isinstance(gw, ConsoleNotificationAdapter) else "waha"
    return {
        "configured": True,
        "mode": mode,
        "status": "WORKING" if mode == "console" else "NOT_CONFIGURED",
        "phone": None
    }


@router.get("/whatsapp/qr")
async def get_whatsapp_pairing_qr(
    _actor: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
):
    """Proxies the pairing QR code PNG stream directly from WAHA to the frontend."""
    waha_url = os.getenv("WAHA_BASE_URL", "http://whatsapp_gateway:3000").rstrip("/")
    session = os.getenv("WAHA_SESSION", "default")
    from app.services.notification_gateway import waha_api_headers
    headers = {**waha_api_headers(), "Accept": "image/png"}
    connected_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="0 0 200 200">'
        '<rect width="200" height="200" rx="16" fill="#f0fdf4"/>'
        '<circle cx="100" cy="75" r="28" fill="#22c55e"/>'
        '<path d="M90 75l7 7 15-15" stroke="#ffffff" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        '<text x="100" y="130" text-anchor="middle" font-family="sans-serif" font-weight="bold" font-size="13" fill="#15803d">WhatsApp Connected</text>'
        '<text x="100" y="150" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#16a34a">Session is Active</text>'
        '</svg>'
    )
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            # If the session is already active and working, return badge immediately without waiting 10s on QR
            try:
                status_res = await client.get(f"{waha_url}/api/sessions/{session}", headers=waha_api_headers(), timeout=3.0)
                if status_res.status_code == 200 and status_res.json().get("status") == "WORKING":
                    return Response(content=connected_svg, media_type="image/svg+xml")
            except Exception:
                pass

            res = await client.get(f"{waha_url}/api/{session}/auth/qr", headers=headers)
            if res.status_code == 200 and res.content:
                return Response(content=res.content, media_type="image/png")
            if res.status_code == 422:
                return Response(content=connected_svg, media_type="image/svg+xml")
            logger.info(
                "WAHA QR endpoint returned status %d for session %s; trying screenshot fallback.",
                res.status_code,
                session,
            )
            # Fallback to screenshot if QR format is in browser view
            res_ss = await client.get(f"{waha_url}/api/screenshot?session={session}", headers=waha_api_headers())
            if res_ss.status_code == 200 and res_ss.content:
                return Response(content=res_ss.content, media_type="image/png")
            logger.warning(
                "WAHA QR and screenshot endpoints returned statuses %d and %d for session %s.",
                res.status_code,
                res_ss.status_code,
                session,
            )
    except httpx.TimeoutException:
        logger.warning("Timed out while retrieving a pairing QR from WAHA for session %s.", session)
        raise HTTPException(
            status_code=503,
            detail="WhatsApp pairing QR is not ready yet. Retry shortly.",
            headers={"Retry-After": "5"},
        )
    except httpx.HTTPError as exc:
        logger.warning("WAHA QR request failed for session %s (%s).", session, type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="WhatsApp gateway could not provide the pairing QR.",
            headers={"Retry-After": "5"},
        ) from exc
    raise HTTPException(
        status_code=503,
        detail="WhatsApp pairing QR is not ready yet. Retry shortly.",
        headers={"Retry-After": "5"},
    )


@router.post("/whatsapp/restart", response_model=Dict[str, Any])
async def restart_whatsapp_session(
    _actor: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
):
    """Restarts or unlinks the WAHA default session."""
    waha_url = os.getenv("WAHA_BASE_URL", "http://whatsapp_gateway:3000").rstrip("/")
    session = os.getenv("WAHA_SESSION", "default")
    from app.services.notification_gateway import waha_api_headers
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.post(f"{waha_url}/api/sessions/{session}/restart", headers=waha_api_headers())
            if not res.is_success:
                logger.warning("WAHA session restart returned HTTP %d", res.status_code)
                raise HTTPException(
                    status_code=502,
                    detail="WhatsApp gateway rejected the restart request.",
                    headers={"Retry-After": "3"} if res.status_code >= 500 else None,
                )
            # The gateway accepted the operation. Session recovery is asynchronous.
            return {"status": "ACCEPTED", "confirmed": False, "code": res.status_code}
    except HTTPException:
        raise
    except httpx.TimeoutException as exc:
        logger.warning("WAHA session restart timed out (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="WhatsApp gateway did not confirm the restart request.", headers={"Retry-After": "3"}) from exc
    except httpx.HTTPError as exc:
        logger.warning("WAHA session restart request failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=502, detail="WhatsApp gateway could not process the restart request.", headers={"Retry-After": "3"}) from exc


@router.post("/whatsapp/mode", response_model=Dict[str, Any])
async def set_whatsapp_gateway_mode(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    """Persist a tenant-scoped outbound mode shared with Celery workers."""
    from app.services.whatsapp_gateway_settings import set_tenant_gateway_mode
    mode = str(payload.get("mode") or "waha").strip().lower()
    try:
        gw = await set_tenant_gateway_mode(db, int(_actor["institution_id"]), mode)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {
        "status": "UPDATED",
        "mode": mode,
        "adapter": type(gw).__name__
    }


@router.post("/whatsapp/test-message", response_model=Dict[str, Any])
async def send_test_whatsapp_message(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    """Dispatches a test ping message through the active notification gateway."""
    from app.services.notification_gateway import WAHAWhatsAppAdapter
    from app.services.whatsapp_gateway_settings import get_tenant_notification_gateway
    to_phone = str(payload.get("phone") or "").strip()
    if not to_phone:
        raise HTTPException(status_code=400, detail="Phone number is required")

    institution_id = int(_actor["institution_id"])
    gw = await get_tenant_notification_gateway(db, institution_id)
    test_text = (
        "⚡ *Timetable System Test*\n\n"
        "This is an automated test ping from the Timetable Scheduler WhatsApp Gateway.\n"
        "Your mobile device is successfully paired and ready to receive emergency substitute requests!"
    )
    try:
        if isinstance(gw, WAHAWhatsAppAdapter):
            # Check if WAHA session is connected before attempting outbound dispatch
            try:
                from app.services.notification_gateway import waha_api_headers
                async with httpx.AsyncClient(timeout=3.0) as client:
                    status_res = await client.get(f"{gw.base_url}/api/sessions/{gw.session_name}", headers=waha_api_headers())
                    if status_res.status_code == 200:
                        sess_data = status_res.json()
                        status = sess_data.get("status")
                        if status != "WORKING":
                            return {
                                "status": "NOT_CONNECTED",
                                "message": f"WhatsApp session is in '{status}' state. Please scan the QR code in Settings first.",
                                "session_status": status
                            }
            except Exception:
                pass
            res = await gw.send_message(to_phone=to_phone, text=test_text)
        else:
            res = await gw.send_substitute_request(
                to_phone=to_phone,
                faculty_name="Faculty Test",
                slot_info={"day": "MON", "period": 1, "section": "Sample Section", "subject": "Test Ping", "room": "R101"},
                callback_token="TEST99"
            )
    except Exception as exc:
        logger.warning("WhatsApp test message send failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="WhatsApp gateway could not process the test message.",
        ) from exc
    return _whatsapp_test_delivery_response(res)


def _whatsapp_test_delivery_response(result: Dict[str, Any]) -> Dict[str, Any]:
    """Expose adapter outcomes without claiming delivery from a simulation or error."""
    if not isinstance(result, dict):
        result = {}
    provider_status = str(result.get("status") or "").upper()
    if provider_status in {"DISPATCHED_SIMULATED", "SIMULATED"}:
        return {
            "status": "SIMULATED",
            "confirmed": False,
            "message": "Console mode recorded a simulation; no WhatsApp message was sent.",
            "response": result,
        }
    if provider_status in {"DISPATCHED_WAHA", "ACCEPTED", "SENT"}:
        return {
            "status": "ACCEPTED",
            "confirmed": False,
            "message": "WhatsApp gateway accepted the send request; recipient delivery is not confirmed.",
            "response": result,
        }
    if provider_status == "DELIVERED":
        return {"status": "DELIVERED", "confirmed": True, "response": result}
    logger.warning("WhatsApp test send did not succeed (provider status=%s)", provider_status or "missing")
    raise HTTPException(
        status_code=502,
        detail="WhatsApp gateway did not accept the test message or file.",
    )


@router.post("/whatsapp/dispatch-timetable-pdf", response_model=Dict[str, Any])
async def dispatch_timetable_pdfs(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    """
    Triggers TargetedTimetableNotificationAgent to dispatch individual timetable files (PDF, XLSX, or both) via WhatsApp:
    - Initial timetable broadcast requires mode='all'.
    - Modified dispatch requires caller-provided before_entries and is retained for API compatibility.
    - Manual editor changes use /timetable/notifications/change-sets/{id}/dispatch.
    - test_phone_override, when explicitly supplied, routes to that test phone.
    - format: "pdf", "xlsx", or "both".
    """
    from app.services.notifications.targeted_notification_agent import TargetedTimetableNotificationAgent
    from app.services.timetable_service import TimetableService

    version_id = await _require_timetable_version(db, payload.get("version_id"))
    test_phone_override = payload.get("test_phone_override")
    max_faculty = int(payload["max_faculty"]) if payload.get("max_faculty") else None
    export_format = str(payload.get("format") or payload.get("export_format") or "pdf").lower()
    mode = str(payload.get("mode") or "").lower()
    before_entries = payload.get("before_entries")
    after_entries = payload.get("after_entries")

    if after_entries is None:
        v_data = await TimetableService.get_version_timetable(db, version_id=version_id)
        after_entries = v_data.get("entries", []) if v_data else []

    if mode == "modified" and before_entries is None:
        raise HTTPException(
            status_code=422,
            detail="Modified dispatch requires a real before_entries snapshot. Use the schedule editor's saved change notification action for manual edits.",
        )

    res = await TargetedTimetableNotificationAgent.dispatch_faculty_schedule_pdfs(
        db=db,
        version_id=version_id,
        before_entries=before_entries,
        after_entries=after_entries,
        test_phone_override=test_phone_override,
        max_faculty=max_faculty,
        export_format=export_format
    )
    return res


@router.post("/whatsapp/send-test-file", response_model=Dict[str, Any])
async def send_whatsapp_test_file(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    """
    Directly dispatches a test file (PDF, XLSX, or PNG image) to verify WhatsApp file delivery.
    """
    from app.services.whatsapp_gateway_settings import get_tenant_notification_gateway
    import re

    raw_phone = str(payload.get("to_phone") or "").strip()
    to_phone = re.sub(r"[\s().-]", "", raw_phone)
    if not re.fullmatch(r"\+[1-9]\d{7,14}", to_phone):
        raise HTTPException(status_code=422, detail="A valid destination phone in international format is required")
    file_type = str(payload.get("file_type") or "pdf").lower()
    if file_type not in {"pdf", "xlsx", "image", "png"}:
        raise HTTPException(status_code=422, detail="File type must be pdf, xlsx, or image")
    gw = await get_tenant_notification_gateway(db, int(_actor["institution_id"]))

    if file_type == "xlsx":
        from io import BytesIO
        from openpyxl import Workbook

        workbook = Workbook()
        worksheet = workbook.active or workbook.create_sheet()
        worksheet.title = "Delivery Test"
        worksheet.append(["Timetable WhatsApp Delivery Test"])
        worksheet.append(["Synthetic artifact only; no timetable or faculty data is included."])
        buffer = BytesIO()
        workbook.save(buffer)
        file_bytes = buffer.getvalue()
        filename = "Timetable_Delivery_Test.xlsx"
        caption = "📊 *[TEST]* Synthetic Excel attachment delivery check."
    elif file_type in ("image", "png"):
        # 1x1 transparent PNG badge
        file_bytes = b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
        filename = "Timetable_Badge_Test.png"
        caption = "🖼️ *[TEST]* Image (.png) dispatch verification."
    else:
        from io import BytesIO
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas

        buffer = BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=A4)
        pdf.setTitle("Timetable WhatsApp Delivery Test")
        pdf.drawString(72, 770, "Timetable WhatsApp Delivery Test")
        pdf.drawString(72, 748, "Synthetic artifact only; no timetable or faculty data is included.")
        pdf.save()
        file_bytes = buffer.getvalue()
        filename = "Timetable_Delivery_Test.pdf"
        caption = "📄 *[TEST]* Synthetic PDF attachment delivery check."

    try:
        res = await gw.send_document(
            to_phone=to_phone,
            file_bytes=file_bytes,
            filename=filename,
            caption=caption
        )
    except Exception as exc:
        logger.warning("WhatsApp test file send failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="WhatsApp gateway could not process the test file.",
        ) from exc
    outcome = _whatsapp_test_delivery_response(res)
    return {**outcome, "file_type": file_type}





@router.post("/reports/export")
async def export_studio_report(payload: Dict[str, Any]):
    """Render reviewed result rows, including draft data that is not persisted."""
    import re
    from starlette.concurrency import run_in_threadpool
    from fastapi.responses import StreamingResponse
    from app.services.studio_report import render_report
    title = str(payload.get("title") or "Timetable report")[:120]
    headers, rows = payload.get("headers"), payload.get("rows")
    format = str(payload.get("format", "xlsx"))
    if not isinstance(headers, list) or not isinstance(rows, list) or any(not isinstance(row, list) for row in rows):
        raise HTTPException(status_code=422, detail="Report headers and rows must be arrays")
    if any(not isinstance(cell, (str, int, float)) for row in [headers, *rows] for cell in row):
        raise HTTPException(status_code=422, detail="Report cells must be text or numbers")
    try:
        stream, mime = await run_in_threadpool(render_report, title, headers, rows, format)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    filename = re.sub(r"[^A-Za-z0-9_-]", "_", title)[:80] or "Timetable_report"
    return StreamingResponse(stream, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{filename}.{format}"'})

@router.get("/reports/operations")
async def get_studio_operations_report(
    kind: str,
    version_id: int,
    scope: Optional[str] = None,
    compare_id: Optional[int] = None,
    db: AsyncSession = Depends(get_db),
):
    from app.services.studio_operations import operational_report
    try:
        return {"rows": await operational_report(db, kind, version_id, scope, compare_id)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@router.post("/exam/preflight")
async def preflight_studio_exam(
    payload: Dict[str, Any], db: AsyncSession = Depends(get_db),
    coordinator=Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    from app.services.exam_planner import exam_preflight, validate_options
    from app.services.exam_scheduler_agent import ExamSchedulerAgent
    from app.services.tool_registry import ToolRegistry
    try:
        validate_options(payload)
        tasks, sections, mapped, faculty = await ExamSchedulerAgent.prepare_papers(
            db, payload.get("target_sections"), payload.get("exam_mode", "THEORY"),
            payload.get("papers_per_section", 0), payload.get("selected_subjects"))
        from app.services.exam_inputs import attach_exam_inputs
        tasks, rooms = attach_exam_inputs(tasks, await ToolRegistry.get_rooms(db), payload.get("exam_inputs"))
        ExamSchedulerAgent.attach_examiner_approvals(tasks, faculty, payload.get("exam_inputs"))
        result = exam_preflight(tasks, rooms, payload)
        for paper in result["papers"]:
            paper.pop("roster", None)
        result["sections_without_papers"] = [s["name"] for s in sections if s["name"] not in mapped]
        return result
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

from app.core.auth import require_roles as _studio_roles


@router.get("/substitute/qualifications")
async def get_studio_qualifications(
    db: AsyncSession = Depends(get_db),
    _actor=Depends(_studio_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    from app.services.studio_qualifications import read_qualifications
    return {"records": await read_qualifications(db)}


@router.put("/substitute/qualifications")
async def put_studio_qualifications(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    coordinator=Depends(_studio_roles(["ADMIN"])),
):
    from app.services.studio_qualifications import save_qualifications
    try:
        return {"records": await save_qualifications(db, payload.get("records"))}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@router.post("/reports/package")
async def export_studio_package(payload: Dict[str, Any]):
    import csv
    import re
    from io import BytesIO, StringIO
    from zipfile import ZIP_DEFLATED, ZipFile
    from fastapi.responses import StreamingResponse
    from app.services.studio_report import safe_cell

    sheets = payload.get("reports")
    if not isinstance(sheets, list) or not 1 <= len(sheets) <= 8:
        raise HTTPException(status_code=422, detail="Select 1 to 8 reports")
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as archive:
        for i, report in enumerate(sheets, 1):
            if not isinstance(report, dict):
                raise HTTPException(status_code=422, detail="Invalid report")
            headers, rows = report.get("headers"), report.get("rows")
            if (not isinstance(headers, list) or not 1 <= len(headers) <= 20
                    or not isinstance(rows, list) or len(rows) > 5000
                    or any(not isinstance(row, list) or len(row) != len(headers) for row in rows)
                    or any(not isinstance(cell, (str, int, float)) or len(str(cell)) > 4000
                           for row in [headers, *rows] for cell in row)):
                raise HTTPException(status_code=422, detail="A report exceeds the supported row, column or cell limits")
            filename = re.sub(r"[^A-Za-z0-9_-]", "_", str(report.get("title") or "report")[:70])
            csv_buffer = StringIO(newline="")
            writer = csv.writer(csv_buffer)
            writer.writerows([safe_cell(cell) for cell in row] for row in [headers, *rows])
            archive.writestr(f"{i:02d}_{filename}.csv", csv_buffer.getvalue().encode("utf-8-sig"))
    out.seek(0)
    return StreamingResponse(out, media_type="application/zip",
                             headers={"Content-Disposition": 'attachment; filename="timetable_reports.zip"'})

@router.get("/reports/policy-audit")
async def audit_studio_protected_periods(
    version_id: int,
    counselling: bool = True,
    minors: bool = True,
    self_learning: bool = True,
    db: AsyncSession = Depends(get_db),
):
    from app.models.timetable import TimetableVersion
    from app.services.timetable_service import TimetableService
    inst_id = _require_tenant_scope(db)
    v_stmt = select(TimetableVersion).where(
        TimetableVersion.id == version_id,
        TimetableVersion.institution_id == inst_id,
    )
    if not (await db.execute(v_stmt)).scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Timetable version not found")
    snapshot = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
    findings = []
    for entry in snapshot.get("entries", []):
        section, day = entry["section"], entry["day"]
        start = int(entry["period"])
        span = int(entry.get("span_periods") or 1)
        periods = set(range(start, start + span))
        kind = str(entry.get("entry_type") or entry.get("type") or "").upper()
        subject = str(entry.get("subject") or "").upper()
        rules = []
        if kind in {"P", "LAB", "PRACTICAL"} and ((min(periods) <= 5 < max(periods)) or (span == 3 and start not in (3, 6))):
            rules.append("Lab continuity and lunch protection")
        if counselling and day == "WED" and 5 in periods and "COUNSELL" not in kind + subject:
            rules.append("Wednesday counselling period")
        if minors and day in {"WED", "THU"} and periods & {7, 8} and not any(t in kind + subject for t in ("MINOR", "HONOR", "M_H")):
            rules.append("Minors and honors period")
        if self_learning and section.upper().startswith("IV ") and periods & {1, 2} and not any(t in kind + subject for t in ("SL_EL", "SELF-LEARNING", "SELF LEARNING", "EXPERIENTIAL")):
            rules.append("Year 4 self-learning period")
        findings.extend({"rule": rule, "section": section, "day": day, "period": start, "subject": entry.get("subject") or ""}
                        for rule in rules)
    return {"findings": findings}
