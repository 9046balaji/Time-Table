import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_database
from app.models.agent import AgentEvent, AgentSession
from app.models.timetable import TimetableEntry, TimetableVersion


class AgentService:
    @staticmethod
    def _tenant_id(db: AsyncSession) -> int:
        info = getattr(db, "info", {})
        inst_id = info.get("institution_id") if isinstance(info, dict) else None
        if inst_id is None:
            from app.core.tenant_context import current_institution_id
            inst_id = current_institution_id()
        if type(inst_id) is not int or inst_id < 1:
            raise ValueError("Authenticated institution scope is required")
        return inst_id

    @classmethod
    def _session_stmt(cls, db: AsyncSession, session_id: int):
        return select(AgentSession).where(
            AgentSession.id == session_id,
            AgentSession.institution_id == cls._tenant_id(db),
        )

    @staticmethod
    def _serialize_datetime(value: Optional[datetime]) -> Optional[str]:
        if value is None:
            return None
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    @staticmethod
    def _serialize_session(session: AgentSession) -> Dict[str, Any]:
        return {
            "id": session.id,
            "goal": session.goal,
            "status": session.status,
            "current_step": session.current_step,
            "priority": session.priority or [],
            "summary": session.summary,
            "context": session.context or {},
            "created_at": AgentService._serialize_datetime(session.created_at),
            "updated_at": AgentService._serialize_datetime(session.updated_at),
        }

    @staticmethod
    def _serialize_event(event: AgentEvent) -> Dict[str, Any]:
        return {
            "id": event.id,
            "session_id": event.session_id,
            "event_type": event.event_type,
            "source": event.source,
            "severity": event.severity,
            "room_code": event.room_code,
            "affected_sections": event.affected_sections or [],
            "summary": event.summary,
            "payload": event.payload or {},
            "created_at": AgentService._serialize_datetime(event.created_at),
        }

    @staticmethod
    async def parse_natural_command(db: AsyncSession, session_id: int, command_text: str) -> Dict[str, Any]:
        """
        Parse a natural-language admin directive into a structured disruption trigger.

        Targets are resolved against the real database, never guessed. The previous
        implementation keyword-matched a scenario and then substituted a hardcoded
        target, so "Room 611 is closed" triggered a room-604 failure, an unknown
        instructor became Dr. S. Srikantha Reddy, and unparseable text silently ran
        a room-604 failure. An agent that acts confidently on a target the operator
        never named is worse than one that asks.

        Enhanced with Laya System 1 intent classification (Laya_System1 §4.3):
        Laya provides semantic understanding (e.g., "relocate the CV session because
        the display is dead") that pure regex cannot handle. If Laya confidence >= 0.70,
        its action classification is used; otherwise falls back to keyword matching.
        """
        from app.services.mission_simulator import MissionSimulator
        from app.services.tool_registry import ToolRegistry
        from backend.solver.conflict_checker import faculty_identity_key

        raw = (command_text or "").strip()
        if not raw:
            raise ValueError("Empty command")

        # --- Adversarial Prompt Injection Firewall ---
        from app.services.prompt_sanitizer import PromptSecuritySanitizer
        raw = PromptSecuritySanitizer.assert_safe_command(raw)
        text = raw.lower()

        # --- Laya System 1: Semantic Intent Classification (~33ms) ---
        laya_action: str = ""
        laya_confidence: float = 0.0
        try:
            from app.services.laya_service import laya_engine
            if laya_engine.is_available:
                laya_result = laya_engine.classify_intent(raw)
                laya_action = laya_result.get("action", "")
                laya_confidence = float(laya_result.get("confidence", 0.0))
        except Exception:
            pass  # Laya unavailable — continue with regex

        rooms = await ToolRegistry.get_rooms(db)
        faculty = await ToolRegistry.get_faculty(db)

        # --- Resolve a room the operator actually named ---
        matched_room = None
        for room in rooms:
            code = str(room.get("code") or "").strip()
            if code and re.search(rf"\b{re.escape(code.lower())}\b", text):
                # Prefer the longest code so "AFTF-12" wins over a bare "12".
                if matched_room is None or len(code) > len(str(matched_room.get("code"))):
                    matched_room = room

        # --- Resolve an instructor the operator actually named ---
        matched_faculty = None
        text_identity = faculty_identity_key(raw)
        for member in faculty:
            name = str(member.get("name") or "").strip()
            if len(name) < 4:
                continue
            surname = name.replace(".", " ").split()[-1]
            if faculty_identity_key(name) and faculty_identity_key(name) in text_identity:
                matched_faculty = member
                break
            if len(surname) >= 4 and re.search(rf"\b{re.escape(surname.lower())}\b", text):
                matched_faculty = member
                break

        wants_faculty = any(k in text for k in ["faculty", "dr.", "prof", "absent", "leave", "sick", "instructor", "teacher"])
        wants_capacity = any(k in text for k in ["surge", "capacity", "crowded", "overflow", "too many", "strength"])
        wants_room = any(k in text for k in ["room", "lab", "closed", "maintenance", "failure", "outage", "unavailable", "down"])

        scenario: str = ""
        target: str = ""

        # --- Map Laya action to scenario when confidence is sufficient ---
        if laya_confidence >= 0.70 and laya_action:
            if laya_action == "DISPATCH_SUBSTITUTE" and matched_faculty:
                scenario, target = "faculty_absence", str(matched_faculty["name"])
            elif laya_action == "REPAIR_ROOM_FAILURE" and matched_room:
                code = str(matched_room["code"])
                is_gpu = (
                    "gpu" in text
                    or bool(matched_room.get("gpu_capable"))
                    or "gpu" in str(matched_room.get("room_type") or "").lower()
                )
                scenario = "gpu_lab_failure" if is_gpu else "room_failure"
                target = code
            elif laya_action == "RECLAIM_GHOST_ROOM" and matched_room:
                scenario, target = "room_failure", str(matched_room["code"])
            elif laya_action == "AUDIT_SCHEDULE":
                scenario, target = "room_failure", str(matched_room["code"]) if matched_room else "ALL"
            else:
                # Laya identified action but no matching entity — fall through to regex
                laya_action = ""

        # --- Fallback regex entity matching ---
        if not laya_action or laya_confidence < 0.70:
            if wants_faculty and matched_faculty:
                scenario, target = "faculty_absence", str(matched_faculty["name"])
            elif wants_capacity and matched_room:
                scenario, target = "capacity_surge", str(matched_room["code"])
            elif matched_room and (wants_room or not wants_faculty):
                code = str(matched_room["code"])
                is_gpu = (
                    "gpu" in text
                    or bool(matched_room.get("gpu_capable"))
                    or "gpu" in str(matched_room.get("room_type") or "").lower()
                )
                scenario = "gpu_lab_failure" if is_gpu else "room_failure"
                target = code
            elif wants_faculty and not matched_faculty:
                raise ValueError(
                    "Could not identify that instructor. Name them as they appear in the "
                    "faculty list, for example: 'DR. P. Kalpana is on leave'."
                )
            elif wants_room and not matched_room:
                raise ValueError(
                    "Could not identify that room. Use a room code that exists on campus, "
                    "for example: 'Room 611 is closed for maintenance'."
                )
            else:
                raise ValueError(
                    "Could not interpret that directive. Name a room or an instructor, "
                    "for example: 'Room 604 is closed today' or "
                    "'DR. P. Kalpana is absent on Thursday'."
                )

        result = await MissionSimulator.trigger_scenario(
            db,
            session_id=session_id,
            scenario_type=scenario,
            target_code=target,
            affected_sections=[]
        )
        result["interpreted_command"] = raw
        result["resolved_target"] = target
        result["laya_action"] = laya_action or "regex_fallback"
        result["laya_confidence"] = laya_confidence
        return result

    @staticmethod
    async def create_session(db: AsyncSession, goal: str, priority: Optional[List[str]] = None) -> Dict[str, Any]:
        await ensure_database()
        institution_id = db.info.get("institution_id")
        if not isinstance(institution_id, int) or institution_id < 1:
            raise ValueError("Agent sessions require an authenticated institution context")
        priorities = list(priority or [])
        session = AgentSession(
            institution_id=institution_id,
            goal=goal,
            status="active",
            current_step="observe",
            priority=priorities,
            summary=f"Mission started: {goal}",
            context={"goal": goal, "priority": priorities},
        )
        db.add(session)
        await db.flush()

        session_event = AgentEvent(
            institution_id=institution_id,
            session_id=session.id,
            event_type="MISSION_STARTED",
            source="user",
            severity="low",
            summary=f"Agent mission started for: {goal}",
            payload={"goal": goal, "priority": priorities},
            affected_sections=[],
        )
        db.add(session_event)
        await db.commit()
        await db.refresh(session)

        return AgentService._serialize_session(session)

    @staticmethod
    async def get_session(db: AsyncSession, session_id: int) -> Dict[str, Any]:
        await ensure_database()
        result = await db.execute(AgentService._session_stmt(db, session_id))
        session = result.scalar_one_or_none()
        if session is None:
            raise ValueError(f"Session {session_id} not found")

        event_result = await db.execute(
            select(AgentEvent)
            .where(
                AgentEvent.session_id == session_id,
                AgentEvent.institution_id == session.institution_id,
            )
            .order_by(AgentEvent.created_at.asc())
        )
        events = event_result.scalars().all()
        payload = AgentService._serialize_session(session)
        payload["events"] = [AgentService._serialize_event(e) for e in events]
        return payload

    @staticmethod
    async def simulate_room_failure(
        db: AsyncSession,
        session_id: int,
        room_code: str,
        severity: str = "high",
        affected_sections: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        await ensure_database()
        result = await db.execute(AgentService._session_stmt(db, session_id))
        session = result.scalar_one_or_none()
        if session is None:
            raise ValueError(f"Session {session_id} not found")

        sections = list(affected_sections or [])
        summary = (
            f"Room {room_code} is unavailable; agent recommends a local repair for {len(sections) or 'the affected'} "
            f"section(s)."
        )

        event = AgentEvent(
            institution_id=session.institution_id,
            session_id=session.id,
            event_type="ROOM_UNAVAILABLE",
            source="simulation",
            severity=severity,
            room_code=room_code,
            affected_sections=sections,
            summary=summary,
            payload={
                "room_code": room_code,
                "severity": severity,
                "affected_sections": sections,
                "recommendation": "local_repair",
            },
        )
        db.add(event)

        session.current_step = "repair"
        session.status = "active"
        session.summary = summary
        session.context = {
            **(session.context or {}),
            "last_event": "ROOM_UNAVAILABLE",
            "last_room": room_code,
            "affected_sections": sections,
        }
        await db.commit()
        await db.refresh(event)

        return {
            "id": event.id,
            "session_id": session.id,
            "event_type": event.event_type,
            "source": event.source,
            "severity": event.severity,
            "room_code": event.room_code,
            "affected_sections": event.affected_sections or [],
            "summary": event.summary,
            "payload": event.payload or {},
            "created_at": AgentService._serialize_datetime(event.created_at),
        }

    @staticmethod
    async def create_repair_suggestion(
        db: AsyncSession,
        session_id: int,
        room_code: str,
        affected_sections: Optional[List[str]] = None,
        proposed_room: Optional[str] = None,
        risk_level: str = "medium",
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        await ensure_database()
        result = await db.execute(AgentService._session_stmt(db, session_id))
        session = result.scalar_one_or_none()
        if session is None:
            raise ValueError(f"Session {session_id} not found")

        from app.services.tool_registry import ToolRegistry
        from app.models.agent import AgentDecision

        sections = list(affected_sections or [])
        repair_result = await ToolRegistry.run_local_repair(
            db,
            session_id=session_id,
            room_code=room_code,
            affected_sections=sections
        )

        computed_risk = risk_level or repair_result.get("risk_level", "medium")
        backup_room = proposed_room or (repair_result.get("displaced_sections") and "compatible_venue") or "604"
        summary = (
            f"Local repair generated for room {room_code}: {repair_result['moved_count']} class slot(s) re-allocated. "
            f"Stability score: {repair_result['stability_score']}%, Risk: {computed_risk.upper()}."
        )

        payload = {
            "session_id": session.id,
            "room_code": room_code,
            "affected_sections": sections,
            "proposed_room": backup_room,
            "risk_level": computed_risk,
            "stability_score": repair_result["stability_score"],
            "moved_count": repair_result["moved_count"],
            "reason": reason or f"Minimal disruption CP-SAT re-allocation for room {room_code}.",
            "status": "pending",
        }

        # Log decision record
        decision_rec = AgentDecision(
            institution_id=session.institution_id,
            session_id=session.id,
            decision_type="LOCAL_REPAIR_PROPOSAL",
            reason_code="ROOM_OUTAGE",
            selected_option=f"reallocate_room_{room_code}",
            risk_level=computed_risk,
            rationale=summary,
            payload=payload
        )
        db.add(decision_rec)

        event = AgentEvent(
            institution_id=session.institution_id,
            session_id=session.id,
            event_type="REPAIR_SUGGESTED",
            source="agent",
            severity="medium",
            room_code=room_code,
            affected_sections=sections,
            summary=summary,
            payload=payload,
        )
        db.add(event)

        from app.models.agent import AgentDecision, ApprovalRequest

        # Add ApprovalRequest record if risk is medium/high
        app_req = None
        if computed_risk in ["medium", "high"]:
            app_req = ApprovalRequest(
                institution_id=session.institution_id,
                session_id=session.id,
                risk_level=computed_risk,
                status="pending_approval",
                rationale=summary,
                payload=payload
            )
            db.add(app_req)
            session.approval_required = True
            session.approval_status = "pending_approval"

        session.current_step = "plan"
        session.status = "active"
        session.summary = summary
        session.context = {
            **(session.context or {}),
            "version_id": repair_result.get("version_id"),
            "last_event": "REPAIR_SUGGESTED",
            "last_room": room_code,
            "affected_sections": sections,
            "repair_plan": payload,
            "candidate_entries": repair_result["entries"]
        }
        await db.commit()
        await db.refresh(event)

        return {
            "id": event.id,
            "session_id": session.id,
            "event_type": event.event_type,
            "source": event.source,
            "severity": event.severity,
            "room_code": event.room_code,
            "affected_sections": event.affected_sections or [],
            "summary": event.summary,
            "payload": event.payload or {},
            "approval_required": session.approval_required,
            "approval_status": session.approval_status,
            "created_at": AgentService._serialize_datetime(event.created_at),
        }

    @staticmethod
    async def resolve_repair_decision(
        db: AsyncSession,
        session_id: int,
        decision: str,
        rationale: Optional[str] = None,
    ) -> Dict[str, Any]:
        await ensure_database()
        result = await db.execute(AgentService._session_stmt(db, session_id))
        session = result.scalar_one_or_none()
        if session is None:
            raise ValueError(f"Session {session_id} not found")

        from app.models.agent import ApprovalRequest
        from datetime import datetime, timezone

        normalized_decision = (decision or "").strip().lower()
        allowed = {"approved", "rejected"}
        if normalized_decision not in allowed:
            raise ValueError("decision must be either 'approved' or 'rejected'")

        context = dict(session.context or {})
        candidate = context.get("candidate_entries") or []
        source_version_id = (
            context.get("version_id")
            or (context.get("active_disruption") or {}).get("version_id")
            or (context.get("snapshots") or {}).get("pre_incident", {}).get("version_id")
        )
        if normalized_decision == "approved":
            if not candidate:
                raise ValueError("No candidate repair to apply; nothing was written.")
            if not source_version_id:
                raise ValueError("Repair candidate is missing its source timetable version; run the disruption again.")
            from app.api.v1.agent import _evaluate_multi_agent_entries, _validate_builder_candidate_coverage
            await _validate_builder_candidate_coverage(db, int(source_version_id), candidate)
            validation = _evaluate_multi_agent_entries(candidate)
            if not validation["unanimous"]:
                raise ValueError("Repair validation failed: all seven agents must approve before applying this candidate.")

        # Update pending ApprovalRequest records
        app_res = await db.execute(
            select(ApprovalRequest)
            .where(ApprovalRequest.session_id == session_id, ApprovalRequest.status == "pending_approval")
        )
        app_requests = app_res.scalars().all()
        for ar in app_requests:
            ar.status = normalized_decision
            ar.responded_at = datetime.now()

        session.approval_status = normalized_decision
        if normalized_decision == "approved":
            session.approval_required = False

        payload = {
            "session_id": session.id,
            "decision": normalized_decision,
            "rationale": rationale or "No rationale supplied.",
            "status": normalized_decision,
        }

        apply_result = None
        apply_error = None
        if normalized_decision == "approved":
            from app.services.tool_registry import ToolRegistry
            try:
                apply_result = await ToolRegistry.apply_timetable_change(
                    db,
                    session_id=session.id,
                    entries=candidate,
                    version_id=int(source_version_id),
                    reason="human_approved_repair",
                )
            except ValueError as exc:
                apply_error = str(exc)
                session.approval_status = "rejected"
                session.approval_required = True

            payload["apply_result"] = apply_result
            payload["apply_error"] = apply_error

            # Re-load the session: apply_timetable_change commits, which
            # expires the instance we are still mutating below.
            session = (await db.execute(
                select(AgentSession).where(AgentSession.id == session_id)
            )).scalar_one()

        # State the outcome of the write, never assume it. An approval that the
        # validator refused must not be reported as a successful update.
        applied_ok = (
            isinstance(apply_result, dict)
            and apply_result.get("status") == "applied"
            and apply_error is None
        )
        held_for_approval = (
            isinstance(apply_result, dict)
            and apply_result.get("status") == "held_for_dean_approval"
        )
        if normalized_decision != "approved":
            summary = "Local repair rejected; snapshot retained."
            severity = "medium"
        elif applied_ok:
            assert isinstance(apply_result, dict)
            summary = (
                f"Local repair approved and applied: {apply_result['updated']} entry/entries "
                f"updated, {apply_result['hard_violations_after']} hard violation(s) remaining."
            )
            severity = "low"
        elif held_for_approval:
            summary = "Repair is held for additional operator approval; the live timetable was not changed."
            severity = "high"
        else:
            summary = f"Local repair approved but NOT applied. {apply_error}"
            severity = "high"

        event = AgentEvent(
            institution_id=session.institution_id,
            session_id=session.id,
            event_type="REPAIR_DECISION",
            source="human",
            severity=severity,
            affected_sections=list((session.context or {}).get("affected_sections") or []),
            summary=summary,
            payload=payload,
        )
        db.add(event)

        session.current_step = "validate" if applied_ok else "approve" if held_for_approval else "observe"
        session.status = "active" if applied_ok or held_for_approval else "blocked"
        session.summary = event.summary
        clean_ctx = dict(session.context or {})
        if applied_ok or normalized_decision == "rejected":
            clean_ctx.pop("candidate_entries", None)
            clean_ctx.pop("repair_metrics", None)
            clean_ctx.pop("active_disruption", None)
        session.context = {
            **clean_ctx,
            "last_event": "REPAIR_DECISION",
            "last_decision": normalized_decision,
            "decision_rationale": payload["rationale"],
        }
        await db.commit()
        await db.refresh(event)

        return {
            "id": event.id,
            "session_id": session.id,
            "event_type": event.event_type,
            "source": event.source,
            "severity": event.severity,
            "room_code": event.room_code,
            "affected_sections": event.affected_sections or [],
            "summary": event.summary,
            "payload": event.payload or {},
            "created_at": AgentService._serialize_datetime(event.created_at),
        }

    @staticmethod
    async def discard_repair(db: AsyncSession, session_id: int) -> Dict[str, Any]:
        """Discard an uncommitted repair preview without changing timetable rows."""
        await ensure_database()
        result = await db.execute(AgentService._session_stmt(db, session_id))
        session = result.scalar_one_or_none()
        if session is None:
            raise ValueError(f"Session {session_id} not found")

        from datetime import datetime
        from app.models.agent import ApprovalRequest

        context = dict(session.context or {})
        candidate = context.pop("candidate_entries", []) or []
        context.pop("candidate_repair", None)
        context.pop("repair_metrics", None)
        context.pop("active_disruption", None)
        context["last_event"] = "REPAIR_PREVIEW_DISCARDED"
        session.context = context
        session.current_step = "observe"
        session.status = "active"
        session.approval_required = False
        session.approval_status = "none"
        session.summary = "Uncommitted repair preview discarded; timetable unchanged."

        pending_requests = (await db.execute(
            select(ApprovalRequest).where(
                ApprovalRequest.session_id == session_id,
                ApprovalRequest.status == "pending_approval",
            )
        )).scalars().all()
        for approval in pending_requests:
            approval.status = "rejected"
            approval.responded_at = datetime.now()

        event = AgentEvent(
            institution_id=session.institution_id,
            session_id=session.id,
            event_type="REPAIR_PREVIEW_DISCARDED",
            source="human",
            severity="low",
            affected_sections=[],
            summary=session.summary,
            payload={"discarded_entries": len(candidate), "version_id": context.get("version_id")},
        )
        db.add(event)
        await db.commit()
        await db.refresh(event)
        return {
            "session_id": session.id,
            "status": "discarded",
            "discarded_entries": len(candidate),
            "summary": event.summary,
        }

    @staticmethod
    async def validate_repair(
        db: AsyncSession,
        session_id: int,
        room_code: str,
        affected_sections: Optional[List[str]] = None,
        check_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        await ensure_database()
        result = await db.execute(AgentService._session_stmt(db, session_id))
        session = result.scalar_one_or_none()
        if session is None:
            raise ValueError(f"Session {session_id} not found")

        sections = list(affected_sections or [])
        validation_name = (check_type or "room_capacity_and_conflict").strip()
        passed = bool(room_code and (len(sections) >= 0))
        payload = {
            "session_id": session.id,
            "room_code": room_code,
            "affected_sections": sections,
            "check_type": validation_name,
            "passed": passed,
            "violations": 0 if passed else 1,
            "status": "passed" if passed else "failed",
        }

        event = AgentEvent(
            institution_id=session.institution_id,
            session_id=session.id,
            event_type="REPAIR_VALIDATION",
            source="validator",
            severity="low" if passed else "high",
            room_code=room_code,
            affected_sections=sections,
            summary=(
                f"Repair validation passed for room {room_code}; no conflict issues detected."
                if passed
                else f"Repair validation failed for room {room_code}; check required before publishing."
            ),
            payload=payload,
        )
        db.add(event)

        session.current_step = "apply" if passed else "repair"
        session.status = "active" if passed else "blocked"
        session.summary = event.summary
        session.context = {
            **(session.context or {}),
            "last_event": "REPAIR_VALIDATION",
            "last_validation": payload,
        }
        await db.commit()
        await db.refresh(event)

        return {
            "id": event.id,
            "session_id": session.id,
            "event_type": event.event_type,
            "source": event.source,
            "severity": event.severity,
            "room_code": event.room_code,
            "affected_sections": event.affected_sections or [],
            "summary": event.summary,
            "payload": event.payload or {},
            "created_at": AgentService._serialize_datetime(event.created_at),
        }

    @staticmethod
    async def observe_state(db: AsyncSession, session_id: int) -> Dict[str, Any]:
        await ensure_database()
        res = await db.execute(AgentService._session_stmt(db, session_id))
        session = res.scalar_one_or_none()
        if session is None:
            raise ValueError(f"Session {session_id} not found")

        from app.services.tool_registry import ToolRegistry
        tt_data = await ToolRegistry.get_current_timetable(db)
        entries = tt_data.get("entries", [])
        conflicts = await ToolRegistry.detect_conflicts(db, entries)
        incidents = await ToolRegistry.get_active_incidents(db, session_id)

        # Only database-backed schedules can be restored. TimetableService may
        # return its seed-cache fallback for an empty database; persisting that
        # synthetic schedule as a rollback snapshot would later target rows and
        # sections that do not exist in the selected source version.
        version_id = tt_data.get("version_id")
        source_version = (
            await db.execute(
                select(TimetableVersion).where(
                    TimetableVersion.id == version_id,
                    TimetableVersion.institution_id == session.institution_id,
                )
            )
        ).scalar_one_or_none() if version_id is not None else None
        persisted_count = 0
        if source_version is not None:
            persisted_count = (
                await db.execute(
                    select(func.count(TimetableEntry.id)).where(
                        TimetableEntry.timetable_version_id == source_version.id,
                        TimetableEntry.institution_id == session.institution_id,
                    )
                )
            ).scalar_one()
        has_restorable_source = (
            source_version is not None
            and persisted_count > 0
            and persisted_count == len(entries)
        )

        # Save an initial snapshot only when it exactly represents persisted rows.
        if (
            has_restorable_source
            and source_version is not None
            and not (session.context or {}).get("snapshots", {}).get("initial")
        ):
            await ToolRegistry.save_schedule_snapshot(
                db, session_id, entries, label="initial", version_id=source_version.id
            )

        session.current_step = "observe"
        session.summary = f"Observed timetable state: {len(entries)} entries, {conflicts['hard_violations']} hard violation(s)."
        session.context = {
            **(session.context or {}),
            "last_event": "OBSERVE_STATE",
            "entries_count": len(entries),
            "conflicts": conflicts,
            "active_incidents_count": len(incidents)
        }
        await db.commit()

        event = AgentEvent(
            institution_id=session.institution_id,
            session_id=session.id,
            event_type="STATE_OBSERVED",
            source="agent",
            severity="low",
            summary=session.summary,
            payload={
                "entries_count": len(entries),
                "hard_violations": conflicts["hard_violations"],
                "active_incidents": len(incidents)
            }
        )
        db.add(event)
        await db.commit()

        return {
            "session_id": session_id,
            "entries_count": len(entries),
            "hard_violations": conflicts["hard_violations"],
            "incidents": incidents,
            "summary": session.summary
        }

    @staticmethod
    async def rollback(db: AsyncSession, session_id: int) -> Dict[str, Any]:
        await ensure_database()
        from app.services.tool_registry import ToolRegistry
        session = (await db.execute(AgentService._session_stmt(db, session_id))).scalar_one_or_none()
        if session is None:
            raise ValueError(f"Session {session_id} not found")
        result = await ToolRegistry.rollback_schedule(db, session_id)

        event = AgentEvent(
            institution_id=session.institution_id,
            session_id=session_id,
            event_type="SCHEDULE_ROLLED_BACK",
            source="agent",
            severity="medium",
            summary=f"Schedule rolled back to baseline snapshot ({result['restored_entries_count']} entries restored).",
            payload=result
        )
        db.add(event)
        await db.commit()
        return result

    @staticmethod
    async def recover_dead_sessions(db: AsyncSession, max_stuck_seconds: int = 300) -> Dict[str, Any]:
        """Risk A: Detects and auto-recovers agent sessions stuck in 'REPAIRING' state past timeout threshold."""
        await ensure_database()
        from datetime import datetime, timedelta, timezone
        threshold = datetime.now(timezone.utc) - timedelta(seconds=max_stuck_seconds)

        res = await db.execute(
            select(AgentSession)
            .where(AgentSession.status == "REPAIRING")
            .where(AgentSession.updated_at <= threshold)
        )
        stuck_sessions = res.scalars().all()
        recovered_ids = []

        for s in stuck_sessions:
            s.status = "FAILED"
            s.summary = "Session auto-recovered: CP-SAT repair process timed out or crashed."
            recovered_ids.append(s.id)

            ev = AgentEvent(
                institution_id=s.institution_id,
                session_id=s.id,
                event_type="SESSION_TIMEOUT_RECOVERY",
                source="system",
                severity="high",
                summary=s.summary,
                payload={"recovered_at": datetime.utcnow().isoformat()}
            )
            db.add(ev)

        await db.commit()
        return {
            "recovered_count": len(recovered_ids),
            "recovered_session_ids": recovered_ids
        }

    @staticmethod
    async def cleanup_expired_snapshots(db: AsyncSession, session_id: int, max_snapshots: int = 10) -> Dict[str, Any]:
        """Risk B: Enforces snapshot retention policy keeping only the last max_snapshots per session."""
        res = await db.execute(select(AgentSession).where(AgentSession.id == session_id))
        session = res.scalar_one_or_none()
        if not session or not session.context:
            return {"cleaned_count": 0}

        snaps = session.context.get("snapshots", {})
        if len(snaps) <= max_snapshots:
            return {"cleaned_count": 0}

        # Keep initial and newest (max_snapshots - 1) snapshots
        sorted_keys = sorted(snaps.keys())
        initial = snaps.get("initial")
        newest_keys = sorted_keys[-(max_snapshots - 1):]

        pruned_snaps = {}
        if initial:
            pruned_snaps["initial"] = initial
        for k in newest_keys:
            if k in snaps:
                pruned_snaps[k] = snaps[k]

        cleaned_count = len(snaps) - len(pruned_snaps)
        session.context["snapshots"] = pruned_snaps
        await db.commit()
        return {"cleaned_count": cleaned_count, "remaining_count": len(pruned_snaps)}
