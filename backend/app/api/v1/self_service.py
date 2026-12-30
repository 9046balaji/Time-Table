"""Self-service API endpoints for Faculty and Resource Manager workflows."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import require_roles
from app.core.database import get_db
from app.services.self_service_service import (
    SelfServiceService,
    _faculty_snapshot,
    _room_snapshot,
    _serialize_submission,
)

router = APIRouter()

_FACULTY_ROLES = ["FACULTY", "HOD", "DEPT_COORDINATOR", "ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"]
_ROOM_ROLES = ["RESOURCE_MANAGER", "ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"]
_ADMIN_REVIEW_ROLES = ["ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"]
_ADMIN_READ_ROLES = ["ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN", "HOD"]


def _inst_id(db: AsyncSession) -> int:
    inst_id = db.info.get("institution_id")
    if type(inst_id) is not int or inst_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution context required.")
    return inst_id


class FacultySubmitBody(BaseModel):
    confirm_and_lock: bool = False
    note: Optional[str] = Field(default=None, max_length=500)


class UnlockRequestBody(BaseModel):
    reason: str = Field(..., min_length=3, max_length=1000)


class RoomOwnerBody(BaseModel):
    user_email: str = Field(..., min_length=3, max_length=150)


class AdminReviewBody(BaseModel):
    decision: str  # APPROVE_UNLOCK | REJECT_UNLOCK | FORCE_LOCK
    note: Optional[str] = Field(default=None, max_length=1000)


# ── Faculty Self-Service ──────────────────────────────────────────────────────

@router.get("/faculty/me", response_model=Dict[str, Any], summary="Faculty self-service dashboard state")
async def get_faculty_self_service(
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_FACULTY_ROLES)),
):
    return await SelfServiceService.get_faculty_self_service_state(db, _inst_id(db), actor)


@router.put("/faculty/me", response_model=Dict[str, Any], summary="Update own preferences, availability, and workload")
async def update_faculty_self_service(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_FACULTY_ROLES)),
):
    return await SelfServiceService.update_faculty_self_service(db, _inst_id(db), actor, payload)


@router.post("/faculty/me/submit", response_model=Dict[str, Any], summary="Submit faculty self-service data")
async def submit_faculty_self_service(
    body: FacultySubmitBody = FacultySubmitBody(),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_FACULTY_ROLES)),
):
    inst = _inst_id(db)
    fac = await SelfServiceService.get_owned_faculty(db, inst, actor, for_update=True)
    sub = await SelfServiceService._transition_submit(
        db,
        inst,
        actor,
        "FACULTY",
        int(fac.id),
        _faculty_snapshot(fac),
        confirm_and_lock=body.confirm_and_lock,
        note=body.note,
    )
    return {"submission": _serialize_submission(sub), "is_locked": sub.status in {"LOCKED", "UNLOCK_REQUESTED"}}


@router.post("/faculty/me/confirm", response_model=Dict[str, Any], summary="Confirm and lock faculty self-service data")
async def confirm_faculty_self_service(
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_FACULTY_ROLES)),
):
    inst = _inst_id(db)
    fac = await SelfServiceService.get_owned_faculty(db, inst, actor, for_update=True)
    sub = await SelfServiceService._transition_confirm_lock(
        db, inst, actor, "FACULTY", int(fac.id), _faculty_snapshot(fac)
    )
    return {"submission": _serialize_submission(sub), "is_locked": True}


@router.post("/faculty/me/request-unlock", response_model=Dict[str, Any], summary="Request unlock of locked faculty data")
async def request_faculty_unlock(
    body: UnlockRequestBody,
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_FACULTY_ROLES)),
):
    inst = _inst_id(db)
    fac = await SelfServiceService.get_owned_faculty(db, inst, actor, for_update=True)
    sub = await SelfServiceService._transition_request_unlock(
        db, inst, actor, "FACULTY", int(fac.id), body.reason
    )
    return {"submission": _serialize_submission(sub), "is_locked": True}


# ── Resource-Manager Self-Service ─────────────────────────────────────────────

@router.get("/rooms/me", response_model=List[Dict[str, Any]], summary="List owned rooms and submission states")
async def list_my_managed_rooms(
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_ROOM_ROLES)),
):
    return await SelfServiceService.list_my_rooms(db, _inst_id(db), actor)


@router.post("/rooms/{room_id}/submit", response_model=Dict[str, Any], summary="Submit room configuration")
async def submit_room_self_service(
    room_id: int,
    body: FacultySubmitBody = FacultySubmitBody(),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_ROOM_ROLES)),
):
    inst = _inst_id(db)
    room = await SelfServiceService.verify_room_access(db, inst, room_id, actor, for_update=True)
    sub = await SelfServiceService._transition_submit(
        db,
        inst,
        actor,
        "ROOM",
        int(room.id),
        _room_snapshot(room),
        confirm_and_lock=body.confirm_and_lock,
        note=body.note,
    )
    return {"submission": _serialize_submission(sub), "is_locked": sub.status in {"LOCKED", "UNLOCK_REQUESTED"}}


@router.post("/rooms/{room_id}/confirm", response_model=Dict[str, Any], summary="Confirm and lock room configuration")
async def confirm_room_self_service(
    room_id: int,
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_ROOM_ROLES)),
):
    inst = _inst_id(db)
    room = await SelfServiceService.verify_room_access(db, inst, room_id, actor, for_update=True)
    sub = await SelfServiceService._transition_confirm_lock(
        db, inst, actor, "ROOM", int(room.id), _room_snapshot(room)
    )
    return {"submission": _serialize_submission(sub), "is_locked": True}


@router.post("/rooms/{room_id}/request-unlock", response_model=Dict[str, Any], summary="Request unlock of locked room data")
async def request_room_unlock(
    room_id: int,
    body: UnlockRequestBody,
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_ROOM_ROLES)),
):
    inst = _inst_id(db)
    room = await SelfServiceService.verify_room_access(db, inst, room_id, actor, for_update=True)
    sub = await SelfServiceService._transition_request_unlock(
        db, inst, actor, "ROOM", int(room.id), body.reason
    )
    return {"submission": _serialize_submission(sub), "is_locked": True}


@router.post("/rooms/{room_id}/owners", response_model=Dict[str, Any], summary="Assign room owner (Admin only)")
async def assign_room_owner(
    room_id: int,
    body: RoomOwnerBody,
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_ADMIN_REVIEW_ROLES)),
):
    return await SelfServiceService.assign_room_owner(db, _inst_id(db), room_id, body.user_email, actor)


@router.delete("/rooms/{room_id}/owners/{user_email}", status_code=204, summary="Remove room owner (Admin only)")
async def unassign_room_owner(
    room_id: int,
    user_email: str,
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_ADMIN_REVIEW_ROLES)),
):
    await SelfServiceService.unassign_room_owner(db, _inst_id(db), room_id, user_email, actor)
    return None


# ── Admin Review Queue & Audit History ────────────────────────────────────────

@router.get("/admin/submissions", response_model=List[Dict[str, Any]], summary="List self-service submissions for review")
async def list_admin_submissions(
    status: Optional[str] = Query(None),
    entity_type: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(_ADMIN_READ_ROLES)),
):
    return await SelfServiceService.list_admin_submissions(
        db, _inst_id(db), status_filter=status, entity_type=entity_type
    )


@router.post(
    "/admin/submissions/{submission_id}/review",
    response_model=Dict[str, Any],
    summary="Approve/reject unlock request or force-lock submission",
)
async def review_self_service_submission(
    submission_id: int,
    body: AdminReviewBody,
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_ADMIN_REVIEW_ROLES)),
):
    return await SelfServiceService.review_submission(
        db, _inst_id(db), submission_id, body.decision, body.note, actor
    )


@router.get("/history", response_model=List[Dict[str, Any]], summary="Self-service audit history")
async def get_self_service_history(
    entity_type: Optional[str] = Query(None),
    entity_id: Optional[int] = Query(None, gt=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_FACULTY_ROLES + ["RESOURCE_MANAGER"])),
):
    inst = _inst_id(db)
    role = str(actor.get("role") or "").strip().upper()
    if role in _ADMIN_READ_ROLES:
        return await SelfServiceService.get_history(
            db, inst, entity_type=entity_type, entity_id=entity_id, limit=limit
        )
    if role == "RESOURCE_MANAGER":
        if entity_type and entity_type.upper() != "ROOM":
            raise HTTPException(status_code=403, detail="Resource managers can only inspect room history.")
        if entity_id is not None:
            await SelfServiceService.verify_room_access(db, inst, entity_id, actor)
            return await SelfServiceService.get_history(
                db, inst, entity_type="ROOM", entity_id=entity_id, limit=limit
            )
        owned = await SelfServiceService.list_my_rooms(db, inst, actor)
        owned_ids = {str(item["room"]["room_id"]) for item in owned}
        rows = await SelfServiceService.get_history(db, inst, entity_type="ROOM", limit=limit)
        return [r for r in rows if r["entity_id"] in owned_ids]
    fac = await SelfServiceService.get_owned_faculty(db, inst, actor)
    return await SelfServiceService.get_history(
        db, inst, entity_type="FACULTY", entity_id=int(fac.id), limit=limit
    )
