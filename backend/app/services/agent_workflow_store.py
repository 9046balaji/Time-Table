"""Durable tenant-scoped persistence and approval for agent workflow checkpoints."""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import AgentSession
from app.models.agent_workflow import (
    AgentWorkflowCandidateSnapshot,
    AgentWorkflowCheckpoint,
    AgentWorkflowEvent,
)
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.user import User
from backend.solver.conflict_checker import ConflictChecker


ZERO_HASH = "0" * 64
# The HTTP endpoints currently admit only ADMIN through require_roles(). Keep
# the service policy identical so direct callers cannot silently broaden it.
APPROVER_ROLES = {"ADMIN"}


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _tenant_id(db: AsyncSession) -> int:
    tenant_id = db.info.get("institution_id")
    if type(tenant_id) is not int or tenant_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution context is required.")
    return tenant_id


async def _actor_record(db: AsyncSession, actor: Dict[str, Any], tenant_id: int) -> User:
    email = str(actor.get("sub") or "").strip()
    if not email or actor.get("institution_id") != tenant_id:
        raise HTTPException(status_code=403, detail="Actor tenant does not match the checkpoint tenant.")
    user = (await db.execute(
        select(User).where(
            User.institution_id == tenant_id,
            func.lower(User.email) == email.lower(),
            User.is_active.is_(True),
        )
    )).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=401, detail="Active institutional membership is required.")
    return user


async def _version_digest(db: AsyncSession, tenant_id: int, version_id: int, *, lock: bool = True) -> str:
    version_query = select(TimetableVersion).where(
        TimetableVersion.institution_id == tenant_id,
        TimetableVersion.id == version_id,
    )
    if lock:
        version_query = version_query.with_for_update()
    version = (await db.execute(
        version_query
    )).scalar_one_or_none()
    if version is None:
        raise HTTPException(status_code=404, detail="Source timetable version not found in this institution.")
    entry_query = select(TimetableEntry).where(
        TimetableEntry.institution_id == tenant_id,
        TimetableEntry.timetable_version_id == version_id,
    ).order_by(TimetableEntry.id.asc())
    if lock:
        entry_query = entry_query.with_for_update()
    entries = (await db.execute(entry_query)).scalars().all()
    version_payload = [{
        "id": row.id,
        "section_id": row.section_id,
        "subject_id": row.subject_id,
        "room_id": row.room_id,
        "time_slot_id": row.time_slot_id,
        "faculty_ids": row.faculty_ids or [],
        "entry_type": row.entry_type,
        "is_global_sync": row.is_global_sync,
        "span_periods": row.span_periods,
        "version_token": row.version_token,
    } for row in entries]
    return _sha256({
        "version_id": version_id,
        "version_label": version.version_label,
        "valid_from": version.valid_from.isoformat() if version.valid_from else None,
        "is_current": version.is_current,
        "source": version.source,
        "period_config_snapshot": version.period_config_snapshot,
        "constraint_config_snapshot": version.constraint_config_snapshot,
        "session_contract_snapshot": version.session_contract_snapshot,
        "entries": version_payload,
    })


def _event_hash(previous_hash: str, event: Dict[str, Any]) -> str:
    return _sha256({"previous_hash": previous_hash, "event": event})


def _request_fingerprint(operation: str, request: Dict[str, Any]) -> str:
    """Bind an idempotency key to the complete semantic request body."""
    return _sha256({"operation": operation, "request": request})


def _event_data(event: AgentWorkflowEvent) -> Dict[str, Any]:
    return {
        "workflow_id": event.workflow_id,
        "session_id": event.session_id,
        "sequence": event.sequence,
        "event_type": event.event_type,
        "actor_user_id": event.actor_user_id,
        "actor_email": event.actor_email,
        "actor_role": event.actor_role,
        "rationale": event.rationale,
        "candidate_snapshot_id": event.candidate_snapshot_id,
        "candidate_sha256": event.candidate_sha256,
        "base_timetable_version_id": event.base_timetable_version_id,
        "base_version_sha256": event.base_version_sha256,
        "idempotency_key": event.idempotency_key,
        "payload": event.payload,
    }


def _verify_event_chain(
    events: list[AgentWorkflowEvent], snapshot: AgentWorkflowCandidateSnapshot,
) -> bool:
    previous_hash = ZERO_HASH
    for expected_sequence, event in enumerate(events, start=1):
        if (
            event.sequence != expected_sequence
            or event.previous_hash != previous_hash
            or event.candidate_snapshot_id != snapshot.id
            or event.candidate_sha256 != snapshot.candidate_sha256
            or event.base_timetable_version_id != snapshot.base_timetable_version_id
            or event.base_version_sha256 != snapshot.base_version_sha256
            or event.event_hash != _event_hash(previous_hash, _event_data(event))
        ):
            return False
        previous_hash = event.event_hash
    return bool(events and events[0].event_type == "CHECKPOINT_CREATED")


async def _events_for_workflow(
    db: AsyncSession, tenant_id: int, workflow_id: str,
) -> list[AgentWorkflowEvent]:
    return list((await db.execute(
        select(AgentWorkflowEvent).where(
            AgentWorkflowEvent.institution_id == tenant_id,
            AgentWorkflowEvent.workflow_id == workflow_id,
        ).order_by(AgentWorkflowEvent.sequence.asc())
    )).scalars().all())


async def _append_event(
    db: AsyncSession,
    *,
    tenant_id: int,
    checkpoint: AgentWorkflowCheckpoint,
    snapshot: AgentWorkflowCandidateSnapshot,
    actor: User,
    event_type: str,
    rationale: str,
    idempotency_key: str,
    payload: Dict[str, Any],
) -> AgentWorkflowEvent:
    previous = (await db.execute(
        select(AgentWorkflowEvent)
        .where(
            AgentWorkflowEvent.institution_id == tenant_id,
            AgentWorkflowEvent.workflow_id == checkpoint.workflow_id,
        )
        .order_by(AgentWorkflowEvent.sequence.desc())
        .limit(1)
    )).scalar_one_or_none()
    previous_hash = previous.event_hash if previous else ZERO_HASH
    sequence = (previous.sequence + 1) if previous else 1
    event_data = {
        "workflow_id": checkpoint.workflow_id,
        "session_id": checkpoint.session_id,
        "sequence": sequence,
        "event_type": event_type,
        "actor_user_id": actor.id,
        "actor_email": actor.email,
        "actor_role": actor.role,
        "rationale": rationale,
        "candidate_snapshot_id": snapshot.id,
        "candidate_sha256": snapshot.candidate_sha256,
        "base_timetable_version_id": snapshot.base_timetable_version_id,
        "base_version_sha256": snapshot.base_version_sha256,
        "idempotency_key": idempotency_key,
        "payload": payload,
    }
    event = AgentWorkflowEvent(
        institution_id=tenant_id,
        **event_data,
        previous_hash=previous_hash,
        event_hash=_event_hash(previous_hash, event_data),
    )
    db.add(event)
    await db.flush()
    return event


def _checkpoint_result(checkpoint: AgentWorkflowCheckpoint) -> Dict[str, Any]:
    persisted = checkpoint.status == "applied"
    return {
        "workflow_id": checkpoint.workflow_id,
        "session_id": checkpoint.session_id,
        "revision": checkpoint.revision,
        "status": checkpoint.status,
        "approval_status": checkpoint.approval_status,
        "candidate_snapshot_id": checkpoint.candidate_snapshot_id,
        "candidate_sha256": checkpoint.candidate_sha256,
        "base_timetable_version_id": checkpoint.base_timetable_version_id,
        "base_version_sha256": checkpoint.base_version_sha256,
        "state": checkpoint.state_json,
        "persistence_status": "COMMITTED" if persisted else "NOT_ATTEMPTED",
    }


async def create_checkpoint(
    db: AsyncSession,
    *,
    session_id: int,
    actor: Dict[str, Any],
    idempotency_key: str,
) -> Dict[str, Any]:
    tenant_id = _tenant_id(db)
    key = idempotency_key.strip()
    if not key or len(key) > 128:
        raise HTTPException(status_code=400, detail="Idempotency-Key must contain 1 to 128 characters.")
    principal = await _actor_record(db, actor, tenant_id)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"agent-workflow:{tenant_id}:{key}"))))
    session = (await db.execute(
        select(AgentSession)
        .where(AgentSession.institution_id == tenant_id, AgentSession.id == session_id)
        .with_for_update()
    )).scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=404, detail="Agent session not found in this institution.")
    context = dict(session.context or {})
    entries = context.get("candidate_entries")
    raw_version = context.get("version_id") or (context.get("active_disruption") or {}).get("version_id")
    try:
        version_id = int(raw_version)
    except (TypeError, ValueError):
        raise HTTPException(status_code=409, detail="Repair candidate has no source timetable version.")
    if not isinstance(entries, list) or not entries:
        raise HTTPException(status_code=409, detail="No pending repair candidate is available to checkpoint.")
    if any(not isinstance(entry, dict) for entry in entries):
        raise HTTPException(status_code=409, detail="Repair candidate contains malformed rows.")

    candidate_payload = json.loads(_canonical(entries))
    candidate_hash = _sha256(candidate_payload)
    base_hash = await _version_digest(db, tenant_id, version_id)
    existing = (await db.execute(
        select(AgentWorkflowCheckpoint).where(
            AgentWorkflowCheckpoint.institution_id == tenant_id,
            AgentWorkflowCheckpoint.idempotency_key == key,
        )
    )).scalar_one_or_none()
    if existing is not None:
        if existing.session_id != session_id or existing.candidate_sha256 != candidate_hash:
            raise HTTPException(status_code=409, detail="Idempotency key is already bound to another workflow input.")
        existing_snapshot = (await db.execute(
            select(AgentWorkflowCandidateSnapshot).where(
                AgentWorkflowCandidateSnapshot.institution_id == tenant_id,
                AgentWorkflowCandidateSnapshot.id == existing.candidate_snapshot_id,
            )
        )).scalar_one()
        if not _verify_event_chain(await _events_for_workflow(db, tenant_id, existing.workflow_id), existing_snapshot):
            raise HTTPException(status_code=409, detail="Workflow audit history failed integrity verification.")
        await db.commit()
        return _checkpoint_result(existing)

    workflow_id = str(uuid.uuid4())
    from app.services.agent_workflow_graph import WorkflowPhase, WorkflowState

    state = WorkflowState(
        workflow_id=workflow_id,
        session_id=str(session_id),
        phase=WorkflowPhase.APPROVAL_GATE,
        current_schedule=list(context.get("source_entries") or []),
        disrupted_slot=dict(context.get("active_disruption") or {}),
        available_rooms=list(context.get("available_rooms") or []),
        repaired_schedule=candidate_payload,
        requires_human_approval=True,
        is_interrupted=True,
        completion_status="PENDING_APPROVAL",
    )
    snapshot = AgentWorkflowCandidateSnapshot(
        institution_id=tenant_id,
        session_id=session_id,
        workflow_id=workflow_id,
        base_timetable_version_id=version_id,
        base_version_sha256=base_hash,
        candidate_entries=candidate_payload,
        candidate_sha256=candidate_hash,
        proposer_user_id=principal.id,
        proposer_email=principal.email,
        proposer_role=principal.role,
    )
    db.add(snapshot)
    await db.flush()
    checkpoint = AgentWorkflowCheckpoint(
        institution_id=tenant_id,
        session_id=session_id,
        workflow_id=workflow_id,
        revision=1,
        status="pending_approval",
        approval_status="pending_approval",
        state_json=state.model_dump(mode="json"),
        candidate_snapshot_id=snapshot.id,
        candidate_sha256=candidate_hash,
        base_timetable_version_id=version_id,
        base_version_sha256=base_hash,
        created_by_user_id=principal.id,
        created_by_email=principal.email,
        idempotency_key=key,
    )
    db.add(checkpoint)
    await db.flush()
    await _append_event(
        db,
        tenant_id=tenant_id,
        checkpoint=checkpoint,
        snapshot=snapshot,
        actor=principal,
        event_type="CHECKPOINT_CREATED",
        rationale="Durable approval checkpoint created from the tenant-scoped repair candidate.",
        idempotency_key=f"{workflow_id}:created",
        payload={"revision": 1, "status": checkpoint.status},
    )
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    await db.refresh(checkpoint)
    return _checkpoint_result(checkpoint)


async def get_checkpoint(
    db: AsyncSession, *, session_id: int, workflow_id: str,
) -> Dict[str, Any]:
    tenant_id = _tenant_id(db)
    checkpoint = (await db.execute(
        select(AgentWorkflowCheckpoint).where(
            AgentWorkflowCheckpoint.institution_id == tenant_id,
            AgentWorkflowCheckpoint.session_id == session_id,
            AgentWorkflowCheckpoint.workflow_id == workflow_id,
        )
    )).scalar_one_or_none()
    if checkpoint is None:
        raise HTTPException(status_code=404, detail="Workflow checkpoint not found in this institution.")
    snapshot = (await db.execute(
        select(AgentWorkflowCandidateSnapshot).where(
            AgentWorkflowCandidateSnapshot.institution_id == tenant_id,
            AgentWorkflowCandidateSnapshot.id == checkpoint.candidate_snapshot_id,
        )
    )).scalar_one()
    events = await _events_for_workflow(db, tenant_id, workflow_id)
    result = _checkpoint_result(checkpoint)
    result["candidate_entries"] = snapshot.candidate_entries
    snapshot_valid = (
        _sha256(snapshot.candidate_entries) == snapshot.candidate_sha256
        and checkpoint.candidate_snapshot_id == snapshot.id
        and checkpoint.candidate_sha256 == snapshot.candidate_sha256
        and checkpoint.base_timetable_version_id == snapshot.base_timetable_version_id
        and checkpoint.base_version_sha256 == snapshot.base_version_sha256
    )
    result["candidate_snapshot_valid"] = snapshot_valid
    result["audit_chain_valid"] = snapshot_valid and _verify_event_chain(events, snapshot)
    result["events"] = [{
        "sequence": event.sequence,
        "event_type": event.event_type,
        "actor_user_id": event.actor_user_id,
        "actor_email": event.actor_email,
        "actor_role": event.actor_role,
        "rationale": event.rationale,
        "candidate_sha256": event.candidate_sha256,
        "base_timetable_version_id": event.base_timetable_version_id,
        "base_version_sha256": event.base_version_sha256,
        "idempotency_key": event.idempotency_key,
        "previous_hash": event.previous_hash,
        "event_hash": event.event_hash,
        "payload": event.payload,
    } for event in events]
    return result


async def _validate_approval_candidate(db: AsyncSession, snapshot: AgentWorkflowCandidateSnapshot) -> None:
    from time import monotonic
    from app.services.repair_inputs import load_repair_inputs
    from app.services.tool_registry import ToolRegistry
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver
    candidate = snapshot.candidate_entries
    version = snapshot.base_timetable_version_id
    source = await ToolRegistry.get_current_timetable(db, version_id=version)
    try:
        inputs = await load_repair_inputs(db, version, source["entries"], await ToolRegistry.get_rooms(db),
                                          deadline=monotonic() + 30)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="Version calendar or repair evidence is stale.") from exc
    if inputs is None or not inputs.time_slots:
        raise HTTPException(status_code=409, detail="Missing version calendar or approved repair context.")
    ctx = dict(inputs.acceptance_context, time_slots=inputs.time_slots)
    policy = ctx.get("approved_policy_snapshot")
    if (not policy or not policy.get("YEAR4_SL") or not policy.get("MINORS")
            or not ctx.get("section_years_by_id") or not ctx.get("faculty_daily_caps")):
        raise HTTPException(status_code=409, detail="Incomplete policy or faculty context for approval.")
    if inputs.check(source["entries"], candidate)["status"] != "VALIDATED":
        raise HTTPException(status_code=409, detail="Candidate failed version-bound repair validation.")
    # Only audit copies receive canonical DB identities. Keep signed snapshot bytes unchanged.
    audit = LearnedLNSRepairSolver._expanded_for_audit(inputs.occupied_rows(candidate), context=ctx)
    if not audit:
        raise HTTPException(status_code=409, detail="Candidate cannot be expanded for approval.")
    for row in audit:
        code = ctx["subject_codes"].get(row.get("subject_id"))
        if not code:
            raise HTTPException(status_code=409, detail="Unknown curriculum subject for approval.")
        row.update(subject=code, subject_code=code, subjectCode=code, type=row["entry_type"])
    report = ConflictChecker(time_slots=inputs.time_slots, allow_dynamic_calendar=True).detect(
        audit, context=ctx, check_extended_rules=True)
    if report.total_hard_violations != 0 or report.candidate_coordinate_unevaluated_items:
        raise HTTPException(status_code=409, detail="Candidate failed independent hard-rule/coordinate validation.")
    from app.api.v1.agent import _evaluate_multi_agent_entries, _validate_builder_candidate_coverage
    await _validate_builder_candidate_coverage(db, snapshot.base_timetable_version_id, candidate)
    result = _evaluate_multi_agent_entries(audit, context=ctx)
    if not result.get("unanimous"):
        raise HTTPException(status_code=409, detail="All seven agents and the validator must approve this exact candidate.")


async def decide_checkpoint(
    db: AsyncSession,
    *,
    session_id: int,
    workflow_id: str,
    actor: Dict[str, Any],
    decision: str,
    rationale: str,
    expected_revision: int,
    idempotency_key: str,
) -> Dict[str, Any]:
    tenant_id = _tenant_id(db)
    normalized = decision.strip().lower()
    reason = rationale.strip()
    key = idempotency_key.strip()
    if normalized not in {"approved", "rejected"}:
        raise HTTPException(status_code=400, detail="decision must be approved or rejected.")
    if not reason:
        raise HTTPException(status_code=400, detail="A non-empty rationale is required.")
    if not key or len(key) > 128:
        raise HTTPException(status_code=400, detail="Idempotency-Key must contain 1 to 128 characters.")
    principal = await _actor_record(db, actor, tenant_id)
    if principal.role not in APPROVER_ROLES:
        raise HTTPException(status_code=403, detail="Institutional administrator approval is required.")

    replay = (await db.execute(
        select(AgentWorkflowEvent).where(
            AgentWorkflowEvent.institution_id == tenant_id,
            AgentWorkflowEvent.idempotency_key == key,
        )
    )).scalar_one_or_none()
    if replay is not None:
        expected_fingerprint = _request_fingerprint("decision", {
            "workflow_id": workflow_id,
            "session_id": session_id,
            "decision": normalized,
            "rationale": reason,
            "expected_revision": expected_revision,
        })
        if (replay.workflow_id != workflow_id or replay.session_id != session_id
                or replay.event_type != normalized.upper()
                or replay.actor_user_id != principal.id
                or replay.candidate_sha256 != replay.payload.get("candidate_sha256")
                or replay.payload.get("request_fingerprint") != expected_fingerprint):
            raise HTTPException(status_code=409, detail="Idempotency key was already used for different workflow input.")
        replay_checkpoint = (await db.execute(
            select(AgentWorkflowCheckpoint).where(
                AgentWorkflowCheckpoint.institution_id == tenant_id,
                AgentWorkflowCheckpoint.workflow_id == workflow_id,
            )
        )).scalar_one()
        snapshot = (await db.execute(
            select(AgentWorkflowCandidateSnapshot).where(
                AgentWorkflowCandidateSnapshot.institution_id == tenant_id,
                AgentWorkflowCandidateSnapshot.id == replay_checkpoint.candidate_snapshot_id,
            )
        )).scalar_one()
        if not _verify_event_chain(await _events_for_workflow(db, tenant_id, workflow_id), snapshot):
            raise HTTPException(status_code=409, detail="Workflow audit history failed integrity verification.")
        return _checkpoint_result(replay_checkpoint)

    checkpoint = (await db.execute(
        select(AgentWorkflowCheckpoint).where(
            AgentWorkflowCheckpoint.institution_id == tenant_id,
            AgentWorkflowCheckpoint.session_id == session_id,
            AgentWorkflowCheckpoint.workflow_id == workflow_id,
        ).with_for_update()
    )).scalar_one_or_none()
    if checkpoint is None:
        raise HTTPException(status_code=404, detail="Workflow checkpoint not found in this institution.")
    if int(checkpoint.revision) != expected_revision:
        raise HTTPException(status_code=409, detail="Workflow checkpoint revision is stale.")
    if str(checkpoint.status) != "pending_approval" or str(checkpoint.approval_status) != "pending_approval":
        raise HTTPException(status_code=409, detail="Workflow is no longer awaiting approval.")
    snapshot = (await db.execute(
        select(AgentWorkflowCandidateSnapshot).where(
            AgentWorkflowCandidateSnapshot.institution_id == tenant_id,
            AgentWorkflowCandidateSnapshot.id == checkpoint.candidate_snapshot_id,
        )
    )).scalar_one_or_none()
    if (snapshot is None or snapshot.candidate_sha256 != checkpoint.candidate_sha256
            or snapshot.base_timetable_version_id != checkpoint.base_timetable_version_id
            or snapshot.base_version_sha256 != checkpoint.base_version_sha256
            or _sha256(snapshot.candidate_entries) != snapshot.candidate_sha256):
        raise HTTPException(status_code=409, detail="Approval candidate snapshot binding is invalid.")
    if not _verify_event_chain(await _events_for_workflow(db, tenant_id, workflow_id), snapshot):
        raise HTTPException(status_code=409, detail="Workflow audit history failed integrity verification.")
    if principal.id == snapshot.proposer_user_id:
        raise HTTPException(status_code=403, detail="The candidate proposer cannot approve their own repair.")
    current_base_hash = await _version_digest(db, tenant_id, snapshot.base_timetable_version_id)
    if current_base_hash != snapshot.base_version_sha256:
        raise HTTPException(status_code=409, detail="Source timetable changed after this candidate was proposed.")
    state_json = dict(checkpoint.state_json)
    from app.services.agent_workflow_graph import WorkflowState
    state = WorkflowState.model_validate(state_json)
    if _sha256(state.repaired_schedule) != snapshot.candidate_sha256:
        raise HTTPException(status_code=409, detail="Checkpoint candidate differs from the immutable approval snapshot.")
    if normalized == "approved":
        await _validate_approval_candidate(db, snapshot)
    state.human_decision = normalized.upper()
    state.is_interrupted = False
    state.completion_status = "APPROVAL_DECIDED"

    target_checkpoint: Any = checkpoint
    target_checkpoint.state_json = state.model_dump(mode="json")
    target_checkpoint.approval_status = normalized
    target_checkpoint.status = normalized
    target_checkpoint.revision += 1
    await _append_event(
        db,
        tenant_id=tenant_id,
        checkpoint=checkpoint,
        snapshot=snapshot,
        actor=principal,
        event_type=normalized.upper(),
        rationale=reason,
        idempotency_key=key,
        payload={
            "revision": checkpoint.revision,
            "decision": normalized,
            "candidate_sha256": snapshot.candidate_sha256,
            "base_timetable_version_id": snapshot.base_timetable_version_id,
            "base_version_sha256": snapshot.base_version_sha256,
            "persistence_status": "NOT_ATTEMPTED",
            "request_fingerprint": _request_fingerprint("decision", {
                "workflow_id": workflow_id,
                "session_id": session_id,
                "decision": normalized,
                "rationale": reason,
                "expected_revision": expected_revision,
            }),
        },
    )
    await db.commit()
    await db.refresh(checkpoint)
    return _checkpoint_result(checkpoint)


async def resume_checkpoint(
    db: AsyncSession,
    *,
    session_id: int,
    workflow_id: str,
    actor: Dict[str, Any],
    expected_revision: int,
    idempotency_key: str,
) -> Dict[str, Any]:
    tenant_id = _tenant_id(db)
    principal = await _actor_record(db, actor, tenant_id)
    key = idempotency_key.strip()
    if not key or len(key) > 128:
        raise HTTPException(status_code=400, detail="Idempotency-Key must contain 1 to 128 characters.")
    replay = (await db.execute(
        select(AgentWorkflowEvent).where(
            AgentWorkflowEvent.institution_id == tenant_id,
            AgentWorkflowEvent.idempotency_key == key,
            AgentWorkflowEvent.workflow_id == workflow_id,
            AgentWorkflowEvent.session_id == session_id,
        )
    )).scalar_one_or_none()
    if replay is not None:
        expected_fingerprint = _request_fingerprint("resume", {
            "workflow_id": workflow_id,
            "session_id": session_id,
            "expected_revision": expected_revision,
        })
        if (replay.actor_user_id != principal.id
                or replay.event_type not in {"REPAIR_APPLIED", "VALIDATED_NOT_PERSISTED", "VALIDATION_FAILED"}
                or replay.payload.get("request_fingerprint") != expected_fingerprint):
            raise HTTPException(status_code=409, detail="Idempotency key was already used for another workflow action.")
        replay_checkpoint = (await db.execute(
            select(AgentWorkflowCheckpoint).where(
                AgentWorkflowCheckpoint.institution_id == tenant_id,
                AgentWorkflowCheckpoint.workflow_id == workflow_id,
            )
        )).scalar_one()
        snapshot = (await db.execute(
            select(AgentWorkflowCandidateSnapshot).where(
                AgentWorkflowCandidateSnapshot.institution_id == tenant_id,
                AgentWorkflowCandidateSnapshot.id == replay_checkpoint.candidate_snapshot_id,
            )
        )).scalar_one()
        if not _verify_event_chain(await _events_for_workflow(db, tenant_id, workflow_id), snapshot):
            raise HTTPException(status_code=409, detail="Workflow audit history failed integrity verification.")
        return _checkpoint_result(replay_checkpoint)

    checkpoint = (await db.execute(
        select(AgentWorkflowCheckpoint).where(
            AgentWorkflowCheckpoint.institution_id == tenant_id,
            AgentWorkflowCheckpoint.session_id == session_id,
            AgentWorkflowCheckpoint.workflow_id == workflow_id,
        ).with_for_update()
    )).scalar_one_or_none()
    if checkpoint is None:
        raise HTTPException(status_code=404, detail="Workflow checkpoint not found in this institution.")
    if int(checkpoint.revision) != expected_revision:
        raise HTTPException(status_code=409, detail="Workflow checkpoint revision is stale.")
    if str(checkpoint.status) != "approved" or str(checkpoint.approval_status) != "approved":
        raise HTTPException(status_code=409, detail="Only an approved workflow can be resumed for final validation.")
    snapshot = (await db.execute(
        select(AgentWorkflowCandidateSnapshot).where(
            AgentWorkflowCandidateSnapshot.institution_id == tenant_id,
            AgentWorkflowCandidateSnapshot.id == checkpoint.candidate_snapshot_id,
        )
    )).scalar_one()
    if (snapshot.candidate_sha256 != checkpoint.candidate_sha256
            or _sha256(checkpoint.state_json.get("repaired_schedule", [])) != snapshot.candidate_sha256):
        raise HTTPException(status_code=409, detail="Workflow state no longer matches the approved candidate.")
    if not _verify_event_chain(await _events_for_workflow(db, tenant_id, workflow_id), snapshot):
        raise HTTPException(status_code=409, detail="Workflow audit history failed integrity verification.")
    if await _version_digest(db, tenant_id, snapshot.base_timetable_version_id) != snapshot.base_version_sha256:
        raise HTTPException(status_code=409, detail="Source timetable changed after approval; resume is blocked.")

    from app.services.agent_workflow_graph import TimetableAgentWorkflowGraph, WorkflowState
    state = WorkflowState.model_validate(checkpoint.state_json)
    # Run outside the event loop; the workflow is already positioned at the
    # approval gate, so the resumed graph only consumes the decision and validates.
    from app.services.repair_inputs import load_repair_inputs
    from app.services.tool_registry import ToolRegistry
    from time import monotonic
    source = await ToolRegistry.get_current_timetable(db, version_id=snapshot.base_timetable_version_id)
    state.current_schedule = source["entries"]
    try:
        inputs = await load_repair_inputs(db, snapshot.base_timetable_version_id, state.current_schedule,
                                          await ToolRegistry.get_rooms(db), deadline=monotonic() + 30.0)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="Version calendar or repair evidence is stale.") from exc
    if inputs is None:
        raise HTTPException(status_code=409, detail="Repair evidence unavailable for this version")
    state = await asyncio.to_thread(TimetableAgentWorkflowGraph(repair_inputs=inputs).run, state)
    status = "validation_failed"
    mutation_result: Optional[Dict[str, Any]] = None
    if state.completion_status == "VALIDATED_NOT_PERSISTED":
        from app.services.write_tools import apply_timetable_change

        try:
            mutation_result = await apply_timetable_change(
                db,
                session_id=session_id,
                entries=snapshot.candidate_entries,
                version_id=snapshot.base_timetable_version_id,
                reason="approved_durable_workflow",
                commit=False,
                approved_workflow_id=workflow_id,
            )
            if mutation_result is None or mutation_result.get("status") != "applied":
                raise HTTPException(
                    status_code=409,
                    detail="The approved repair remains held; no timetable mutation was committed.",
                )
        except HTTPException:
            await db.rollback()
            raise
        except Exception as exc:
            await db.rollback()
            raise HTTPException(
                status_code=409,
                detail=f"Approved repair could not be applied; no workflow outcome was committed: {exc}",
            ) from exc

        status = "applied"
        state.completion_status = "REPAIR_APPLIED"
        state.persistence_status = "COMMITTED"
    else:
        state.persistence_status = "NOT_ATTEMPTED"
    try:
        target_checkpoint: Any = checkpoint
        target_checkpoint.state_json = state.model_dump(mode="json")
        target_checkpoint.status = status
        target_checkpoint.revision += 1
        event_type = "REPAIR_APPLIED" if status == "applied" else "VALIDATION_FAILED"
        await _append_event(
            db,
            tenant_id=tenant_id,
            checkpoint=checkpoint,
            snapshot=snapshot,
            actor=principal,
            event_type=event_type,
            rationale=(
                "Approved workflow resumed, the repair was validated and applied atomically."
                if status == "applied"
                else "Approved workflow resumed from its durable checkpoint and final validation failed."
            ),
            idempotency_key=key,
            payload={
                "revision": checkpoint.revision,
                "completion_status": state.completion_status,
                "hard_violations": state.hard_violations,
                "candidate_sha256": snapshot.candidate_sha256,
                "base_timetable_version_id": snapshot.base_timetable_version_id,
                "base_version_sha256": snapshot.base_version_sha256,
                "persistence_status": "COMMITTED" if status == "applied" else "NOT_ATTEMPTED",
                "change_set_id": mutation_result.get("change_set_id") if mutation_result else None,
                "request_fingerprint": _request_fingerprint("resume", {
                    "workflow_id": workflow_id,
                    "session_id": session_id,
                    "expected_revision": expected_revision,
                }),
            },
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    await db.refresh(checkpoint)
    result = _checkpoint_result(checkpoint)
    result["completion_status"] = state.completion_status
    result["hard_violations"] = state.hard_violations
    result["persistence_status"] = state.persistence_status
    if mutation_result is not None:
        from app.services.write_tools import _invalidate_version_cache_after_commit

        result["warnings"] = await _invalidate_version_cache_after_commit(
            snapshot.base_timetable_version_id, institution_id=tenant_id
        )
    return result
