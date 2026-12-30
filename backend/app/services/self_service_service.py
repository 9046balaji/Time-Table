"""Self-service lifecycle service for faculty and resource-manager ownership, submission, locking, unlock approvals, and audit history."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.self_service import ResourceManagerAssignment, SelfServiceSubmission
from app.models.subject import Subject

_ADMIN_ROLES = {"ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"}
_LOCKED_STATUSES = {"LOCKED", "UNLOCK_REQUESTED"}
_VALID_DAYS = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}


def _actor_email(actor: Dict[str, Any]) -> str:
    return str(actor.get("email") or actor.get("sub") or "").strip().lower()


def _actor_id(actor: Dict[str, Any]) -> Optional[str]:
    uid = actor.get("user_id") or actor.get("id") or actor.get("sub")
    return str(uid)[:50] if uid is not None else None


def _actor_role(actor: Dict[str, Any]) -> str:
    return str(actor.get("role") or "").strip().upper()


def _clean_snapshot_dict(snap: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(snap, dict):
        return None
    return {k: v for k, v in snap.items() if not str(k).startswith("_approved_")}


def _merge_snapshot(
    new_snap: Dict[str, Any],
    existing_snap: Optional[Dict[str, Any]] = None,
    *,
    mark_approved: bool = False,
    revision: int = 1,
) -> Dict[str, Any]:
    """Attach immutable _approved_snapshot/_approved_revision without losing prior approval on drafts."""
    merged = _clean_snapshot_dict(new_snap) or {}
    if mark_approved:
        merged["_approved_snapshot"] = dict(_clean_snapshot_dict(new_snap) or {})
        merged["_approved_revision"] = int(revision)
    elif isinstance(existing_snap, dict) and "_approved_snapshot" in existing_snap:
        merged["_approved_snapshot"] = existing_snap["_approved_snapshot"]
        merged["_approved_revision"] = existing_snap.get("_approved_revision")
    return merged


def _serialize_submission(sub: Optional[SelfServiceSubmission]) -> Optional[Dict[str, Any]]:
    if sub is None:
        return None
    snap = sub.payload_snapshot if isinstance(sub.payload_snapshot, dict) else None
    approved_rev = snap.get("_approved_revision") if snap else None
    has_approved = bool(snap and "_approved_snapshot" in snap)
    return {
        "id": int(sub.id),
        "institution_id": int(sub.institution_id),
        "entity_type": sub.entity_type,
        "entity_id": int(sub.entity_id),
        "owner_email": sub.owner_email,
        "status": sub.status,
        "revision": int(sub.revision),
        "approved_revision": int(approved_rev) if approved_rev is not None else None,
        "has_approved_snapshot": has_approved,
        "payload_snapshot": snap,
        "submitted_at": sub.submitted_at.isoformat() if sub.submitted_at else None,
        "confirmed_at": sub.confirmed_at.isoformat() if sub.confirmed_at else None,
        "locked_at": sub.locked_at.isoformat() if sub.locked_at else None,
        "locked_by_email": sub.locked_by_email,
        "unlock_reason": sub.unlock_reason,
        "unlock_requested_at": sub.unlock_requested_at.isoformat() if sub.unlock_requested_at else None,
        "reviewed_by_email": sub.reviewed_by_email,
        "reviewed_at": sub.reviewed_at.isoformat() if sub.reviewed_at else None,
        "review_note": sub.review_note,
        "updated_at": sub.updated_at.isoformat() if sub.updated_at else None,
    }


def _faculty_snapshot(fac: Faculty) -> Dict[str, Any]:
    return {
        "faculty_id": int(fac.id),
        "employee_id": fac.employee_id,
        "name": fac.name,
        "email": fac.email,
        "dept_id": fac.dept_id,
        "designation": fac.designation,
        "max_hours_per_week": int(fac.max_hours_per_week),
        "max_daily_classes": int(fac.max_daily_classes),
        "relief_hours": int(fac.relief_hours or 0),
        "availability": fac.availability,
        "subject_preferences": list(fac.subject_preferences or []),
    }


def _room_snapshot(room: Room) -> Dict[str, Any]:
    return {
        "room_id": int(room.id),
        "code": room.code,
        "room_type": room.room_type,
        "capacity": int(room.capacity),
        "block": room.block,
        "floor": room.floor,
        "gpu_capable": bool(room.gpu_capable),
        "is_available": bool(room.is_available),
        "dept_id": room.dept_id,
    }


async def _write_audit(
    db: AsyncSession,
    institution_id: int,
    actor: Dict[str, Any],
    action: str,
    entity_type: str,
    entity_id: int | str,
    old_values: Optional[Dict[str, Any]],
    new_values: Optional[Dict[str, Any]],
) -> None:
    db.add(
        AuditLog(
            institution_id=institution_id,
            user_id=_actor_id(actor),
            action=action[:50],
            entity_type=entity_type[:50],
            entity_id=str(entity_id)[:50],
            old_values=old_values,
            new_values=new_values,
        )
    )


def normalize_availability(raw_availability: Any) -> Optional[Dict[str, List[int]]]:
    if raw_availability is None:
        return None
    if not isinstance(raw_availability, dict):
        raise HTTPException(
            status_code=422,
            detail="availability must be an object mapping weekdays to period lists.",
        )
    normalized: Dict[str, List[int]] = {}
    for day, periods in raw_availability.items():
        d = str(day).strip().upper()
        if d not in _VALID_DAYS:
            raise HTTPException(status_code=422, detail=f"Unsupported weekday key: {day!r}")
        if (
            not isinstance(periods, list)
            or any(isinstance(p, bool) or not isinstance(p, int) or p < 1 or p > 24 for p in periods)
        ):
            raise HTTPException(
                status_code=422,
                detail=f"Periods for {d} must be a list of integers between 1 and 24.",
            )
        normalized[d] = sorted(set(periods))
    return normalized


class SelfServiceService:
    @staticmethod
    async def get_owned_faculty(
        db: AsyncSession,
        institution_id: int,
        actor: Dict[str, Any],
        *,
        for_update: bool = False,
    ) -> Faculty:
        email = _actor_email(actor)
        if not email:
            raise HTTPException(status_code=401, detail="Authenticated email identity required.")
        stmt = select(Faculty).where(
            Faculty.institution_id == institution_id,
            func.lower(Faculty.email) == email,
        )
        if for_update:
            stmt = stmt.with_for_update()
        fac = (await db.execute(stmt)).scalar_one_or_none()
        if fac is None:
            raise HTTPException(
                status_code=404,
                detail="No faculty profile is linked to this account in the active institution.",
            )
        return fac

    @staticmethod
    async def get_submission(
        db: AsyncSession,
        institution_id: int,
        entity_type: str,
        entity_id: int,
        *,
        for_update: bool = False,
    ) -> Optional[SelfServiceSubmission]:
        stmt = select(SelfServiceSubmission).where(
            SelfServiceSubmission.institution_id == institution_id,
            SelfServiceSubmission.entity_type == entity_type,
            SelfServiceSubmission.entity_id == int(entity_id),
        )
        if for_update:
            stmt = stmt.with_for_update()
        return (await db.execute(stmt)).scalar_one_or_none()

    @staticmethod
    async def ensure_not_locked(
        db: AsyncSession,
        institution_id: int,
        entity_type: str,
        entity_id: int,
        *,
        for_update: bool = False,
    ) -> Optional[SelfServiceSubmission]:
        sub = await SelfServiceService.get_submission(
            db, institution_id, entity_type, entity_id, for_update=for_update
        )
        if sub is not None and sub.status in _LOCKED_STATUSES:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"{entity_type} record {entity_id} is {sub.status}. "
                    "Submit an unlock request and await administrator approval before editing."
                ),
            )
        return sub

    @staticmethod
    async def verify_room_access(
        db: AsyncSession,
        institution_id: int,
        room_id: int,
        actor: Dict[str, Any],
        *,
        require_explicit_assignment_for_rm: bool = True,
        for_update: bool = False,
    ) -> Room:
        room_stmt = select(Room).where(
            Room.institution_id == institution_id,
            Room.id == int(room_id),
        )
        if for_update:
            room_stmt = room_stmt.with_for_update()
        room = (await db.execute(room_stmt)).scalar_one_or_none()
        if room is None:
            raise HTTPException(status_code=404, detail=f"Room {room_id} not found in active institution.")

        role = _actor_role(actor)
        if role in _ADMIN_ROLES:
            return room

        email = _actor_email(actor)
        assigned = (
            await db.execute(
                select(ResourceManagerAssignment).where(
                    ResourceManagerAssignment.institution_id == institution_id,
                    ResourceManagerAssignment.room_id == int(room_id),
                    func.lower(ResourceManagerAssignment.user_email) == email,
                )
            )
        ).scalar_one_or_none()
        if assigned is not None:
            return room

        any_owners = (
            await db.execute(
                select(ResourceManagerAssignment.id).where(
                    ResourceManagerAssignment.institution_id == institution_id,
                    ResourceManagerAssignment.room_id == int(room_id),
                )
            )
        ).first()
        if require_explicit_assignment_for_rm or any_owners is not None:
            raise HTTPException(
                status_code=403,
                detail=f"You are not assigned as an owner of room {room.code}.",
            )
        return room

    @staticmethod
    async def get_history(
        db: AsyncSession,
        institution_id: int,
        *,
        entity_type: Optional[str] = None,
        entity_id: Optional[int] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        stmt = select(AuditLog).where(
            AuditLog.institution_id == institution_id,
            AuditLog.action.like("SELF_SERVICE_%"),
        )
        if entity_type:
            stmt = stmt.where(AuditLog.entity_type == entity_type.upper())
        if entity_id is not None:
            stmt = stmt.where(AuditLog.entity_id == str(int(entity_id)))
        rows = (
            await db.execute(stmt.order_by(desc(AuditLog.timestamp), desc(AuditLog.id)).limit(min(limit, 200)))
        ).scalars().all()
        return [
            {
                "id": int(r.id),
                "action": r.action,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "user_id": r.user_id,
                "old_values": r.old_values,
                "new_values": r.new_values,
                "timestamp": r.timestamp.isoformat() if r.timestamp else None,
            }
            for r in rows
        ]

    @staticmethod
    async def get_faculty_self_service_state(
        db: AsyncSession,
        institution_id: int,
        actor: Dict[str, Any],
    ) -> Dict[str, Any]:
        fac = await SelfServiceService.get_owned_faculty(db, institution_id, actor)
        sub = await SelfServiceService.get_submission(db, institution_id, "FACULTY", int(fac.id))
        history = await SelfServiceService.get_history(
            db, institution_id, entity_type="FACULTY", entity_id=int(fac.id), limit=30
        )
        available_subjects = (
            await db.execute(
                select(Subject.code, Subject.name)
                .where(Subject.institution_id == institution_id)
                .order_by(Subject.code)
            )
        ).all()
        return {
            "profile": _faculty_snapshot(fac),
            "submission": _serialize_submission(sub),
            "is_locked": bool(sub and sub.status in _LOCKED_STATUSES),
            "available_subjects": [{"code": c, "name": n} for c, n in available_subjects],
            "history": history,
        }

    @staticmethod
    async def update_faculty_self_service(
        db: AsyncSession,
        institution_id: int,
        actor: Dict[str, Any],
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        # Row-lock parent Faculty row to serialize concurrent first-time draft
        # inserts and lock-vs-edit transitions under PostgreSQL.
        fac = await SelfServiceService.get_owned_faculty(db, institution_id, actor, for_update=True)
        sub = await SelfServiceService.ensure_not_locked(
            db, institution_id, "FACULTY", int(fac.id), for_update=True
        )
        old_snap = _faculty_snapshot(fac)

        if "availability" in payload:
            fac.availability = normalize_availability(payload.get("availability"))

        if "subject_preferences" in payload:
            raw_prefs = payload.get("subject_preferences")
            if raw_prefs is None:
                fac.subject_preferences = []
            elif not isinstance(raw_prefs, list):
                raise HTTPException(status_code=422, detail="subject_preferences must be a list of subject codes.")
            else:
                cleaned: List[str] = []
                seen = set()
                for item in raw_prefs:
                    code = str(item or "").strip().upper()
                    if not code:
                        continue
                    if code not in seen:
                        seen.add(code)
                        cleaned.append(code)
                if cleaned:
                    existing_codes = {
                        str(c).strip().upper()
                        for c in (
                            await db.execute(
                                select(Subject.code).where(
                                    Subject.institution_id == institution_id,
                                    func.upper(Subject.code).in_(cleaned),
                                )
                            )
                        ).scalars().all()
                    }
                    unknown = [c for c in cleaned if c not in existing_codes]
                    if unknown:
                        raise HTTPException(
                            status_code=422,
                            detail=f"Unknown subject code(s) for active institution: {unknown}",
                        )
                fac.subject_preferences = cleaned

        if "max_hours_per_week" in payload and payload["max_hours_per_week"] is not None:
            val = payload["max_hours_per_week"]
            if isinstance(val, bool) or not isinstance(val, int) or not (1 <= val <= 168):
                raise HTTPException(status_code=422, detail="max_hours_per_week must be an integer between 1 and 168.")
            fac.max_hours_per_week = val

        if "max_daily_classes" in payload and payload["max_daily_classes"] is not None:
            val = payload["max_daily_classes"]
            if isinstance(val, bool) or not isinstance(val, int) or not (1 <= val <= 24):
                raise HTTPException(status_code=422, detail="max_daily_classes must be an integer between 1 and 24.")
            fac.max_daily_classes = val

        if "relief_hours" in payload and payload["relief_hours"] is not None:
            val = payload["relief_hours"]
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise HTTPException(status_code=422, detail="relief_hours must be a non-negative integer.")
            if val > int(fac.max_hours_per_week):
                raise HTTPException(
                    status_code=422,
                    detail="relief_hours cannot exceed max_hours_per_week.",
                )
            fac.relief_hours = val
        elif int(fac.relief_hours or 0) > int(fac.max_hours_per_week):
            raise HTTPException(
                status_code=422,
                detail="Current relief_hours exceeds updated max_hours_per_week; adjust relief_hours too.",
            )

        new_snap = _faculty_snapshot(fac)
        if sub is None:
            sub = SelfServiceSubmission(
                institution_id=institution_id,
                entity_type="FACULTY",
                entity_id=int(fac.id),
                owner_email=_actor_email(actor),
                status="DRAFT",
                revision=1,
                payload_snapshot=_merge_snapshot(new_snap, mark_approved=False, revision=1),
            )
            db.add(sub)
        else:
            prev_snap = sub.payload_snapshot if isinstance(sub.payload_snapshot, dict) else None
            if sub.status in {"SUBMITTED", "APPROVED_FOR_EDIT", "REJECTED"}:
                sub.status = "DRAFT"
            sub.revision = int(sub.revision) + 1
            sub.payload_snapshot = _merge_snapshot(
                new_snap, prev_snap, mark_approved=False, revision=int(sub.revision)
            )

        await _write_audit(
            db, institution_id, actor, "SELF_SERVICE_DRAFT_SAVED", "FACULTY", int(fac.id), old_snap, new_snap
        )
        await db.commit()
        await db.refresh(fac)
        await db.refresh(sub)
        return {
            "profile": _faculty_snapshot(fac),
            "submission": _serialize_submission(sub),
            "is_locked": False,
        }

    @staticmethod
    async def _transition_submit(
        db: AsyncSession,
        institution_id: int,
        actor: Dict[str, Any],
        entity_type: str,
        entity_id: int,
        snapshot: Dict[str, Any],
        *,
        confirm_and_lock: bool = False,
        note: Optional[str] = None,
    ) -> SelfServiceSubmission:
        now = datetime.now(timezone.utc)
        sub = await SelfServiceService.get_submission(
            db, institution_id, entity_type, entity_id, for_update=True
        )
        if sub is not None and sub.status in _LOCKED_STATUSES:
            raise HTTPException(
                status_code=409,
                detail=f"{entity_type} {entity_id} is already {sub.status}.",
            )
        old_status = sub.status if sub else None
        new_status = "LOCKED" if confirm_and_lock else "SUBMITTED"
        email = _actor_email(actor)
        if sub is None:
            sub = SelfServiceSubmission(
                institution_id=institution_id,
                entity_type=entity_type,
                entity_id=int(entity_id),
                owner_email=email,
                status=new_status,
                revision=1,
                payload_snapshot=_merge_snapshot(snapshot, mark_approved=confirm_and_lock, revision=1),
                submitted_at=now,
                confirmed_at=now if confirm_and_lock else None,
                locked_at=now if confirm_and_lock else None,
                locked_by_email=email if confirm_and_lock else None,
                review_note=note,
            )
            db.add(sub)
        else:
            prev_snap = sub.payload_snapshot if isinstance(sub.payload_snapshot, dict) else None
            sub.status = new_status
            sub.owner_email = email
            sub.revision = int(sub.revision) + 1
            sub.payload_snapshot = _merge_snapshot(
                snapshot, prev_snap, mark_approved=confirm_and_lock, revision=int(sub.revision)
            )
            sub.submitted_at = now
            sub.unlock_reason = None
            sub.unlock_requested_at = None
            if confirm_and_lock:
                sub.confirmed_at = now
                sub.locked_at = now
                sub.locked_by_email = email
            if note is not None:
                sub.review_note = note

        action = "SELF_SERVICE_CONFIRMED_LOCKED" if confirm_and_lock else "SELF_SERVICE_SUBMITTED"
        await _write_audit(
            db,
            institution_id,
            actor,
            action,
            entity_type,
            int(entity_id),
            {"status": old_status},
            {"status": new_status, "revision": int(sub.revision), "snapshot": snapshot},
        )
        await db.commit()
        await db.refresh(sub)
        return sub

    @staticmethod
    async def _transition_confirm_lock(
        db: AsyncSession,
        institution_id: int,
        actor: Dict[str, Any],
        entity_type: str,
        entity_id: int,
        snapshot: Dict[str, Any],
    ) -> SelfServiceSubmission:
        now = datetime.now(timezone.utc)
        sub = await SelfServiceService.get_submission(
            db, institution_id, entity_type, entity_id, for_update=True
        )
        if sub is not None and sub.status == "LOCKED":
            return sub
        if sub is not None and sub.status == "UNLOCK_REQUESTED":
            raise HTTPException(
                status_code=409,
                detail="An unlock request is pending review for this record.",
            )
        old_status = sub.status if sub else None
        email = _actor_email(actor)
        if sub is None:
            sub = SelfServiceSubmission(
                institution_id=institution_id,
                entity_type=entity_type,
                entity_id=int(entity_id),
                owner_email=email,
                status="LOCKED",
                revision=1,
                payload_snapshot=_merge_snapshot(snapshot, mark_approved=True, revision=1),
                submitted_at=now,
                confirmed_at=now,
                locked_at=now,
                locked_by_email=email,
            )
            db.add(sub)
        else:
            prev_snap = sub.payload_snapshot if isinstance(sub.payload_snapshot, dict) else None
            sub.status = "LOCKED"
            sub.revision = int(sub.revision) + 1
            sub.payload_snapshot = _merge_snapshot(
                snapshot, prev_snap, mark_approved=True, revision=int(sub.revision)
            )
            sub.submitted_at = sub.submitted_at or now
            sub.confirmed_at = now
            sub.locked_at = now
            sub.locked_by_email = email

        await _write_audit(
            db,
            institution_id,
            actor,
            "SELF_SERVICE_CONFIRMED_LOCKED",
            entity_type,
            int(entity_id),
            {"status": old_status},
            {"status": "LOCKED", "revision": int(sub.revision), "snapshot": snapshot},
        )
        await db.commit()
        await db.refresh(sub)
        return sub

    @staticmethod
    async def _transition_request_unlock(
        db: AsyncSession,
        institution_id: int,
        actor: Dict[str, Any],
        entity_type: str,
        entity_id: int,
        reason: str,
    ) -> SelfServiceSubmission:
        cleaned_reason = str(reason or "").strip()
        if not cleaned_reason:
            raise HTTPException(status_code=422, detail="A non-empty unlock reason is required.")
        sub = await SelfServiceService.get_submission(
            db, institution_id, entity_type, entity_id, for_update=True
        )
        if sub is None or sub.status != "LOCKED":
            raise HTTPException(
                status_code=409,
                detail=f"Unlock requests can only be submitted when status is LOCKED (current: {sub.status if sub else 'NONE'}).",
            )
        now = datetime.now(timezone.utc)
        sub.status = "UNLOCK_REQUESTED"
        sub.unlock_reason = cleaned_reason
        sub.unlock_requested_at = now
        sub.revision = int(sub.revision) + 1
        await _write_audit(
            db,
            institution_id,
            actor,
            "SELF_SERVICE_UNLOCK_REQUESTED",
            entity_type,
            int(entity_id),
            {"status": "LOCKED"},
            {"status": "UNLOCK_REQUESTED", "reason": cleaned_reason},
        )
        await db.commit()
        await db.refresh(sub)
        return sub

    @staticmethod
    async def list_my_rooms(
        db: AsyncSession,
        institution_id: int,
        actor: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        role = _actor_role(actor)
        email = _actor_email(actor)
        if role in _ADMIN_ROLES:
            rooms = (
                await db.execute(
                    select(Room).where(Room.institution_id == institution_id).order_by(Room.code)
                )
            ).scalars().all()
        else:
            assigned_ids = (
                await db.execute(
                    select(ResourceManagerAssignment.room_id).where(
                        ResourceManagerAssignment.institution_id == institution_id,
                        func.lower(ResourceManagerAssignment.user_email) == email,
                    )
                )
            ).scalars().all()
            if not assigned_ids:
                return []
            rooms = (
                await db.execute(
                    select(Room)
                    .where(Room.institution_id == institution_id, Room.id.in_(assigned_ids))
                    .order_by(Room.code)
                )
            ).scalars().all()

        subs = (
            await db.execute(
                select(SelfServiceSubmission).where(
                    SelfServiceSubmission.institution_id == institution_id,
                    SelfServiceSubmission.entity_type == "ROOM",
                    SelfServiceSubmission.entity_id.in_([int(r.id) for r in rooms]) if rooms else False,
                )
            )
        ).scalars().all()
        sub_map = {int(s.entity_id): s for s in subs}
        owners_rows = (
            await db.execute(
                select(ResourceManagerAssignment).where(
                    ResourceManagerAssignment.institution_id == institution_id,
                    ResourceManagerAssignment.room_id.in_([int(r.id) for r in rooms]) if rooms else False,
                )
            )
        ).scalars().all()
        owners_map: Dict[int, List[str]] = {}
        for o in owners_rows:
            owners_map.setdefault(int(o.room_id), []).append(o.user_email)

        return [
            {
                "room": _room_snapshot(r),
                "owners": sorted(owners_map.get(int(r.id), [])),
                "submission": _serialize_submission(sub_map.get(int(r.id))),
                "is_locked": bool(sub_map.get(int(r.id)) and sub_map[int(r.id)].status in _LOCKED_STATUSES),
            }
            for r in rooms
        ]

    @staticmethod
    async def assign_room_owner(
        db: AsyncSession,
        institution_id: int,
        room_id: int,
        user_email: str,
        actor: Dict[str, Any],
    ) -> Dict[str, Any]:
        room = (
            await db.execute(
                select(Room).where(Room.institution_id == institution_id, Room.id == int(room_id))
            )
        ).scalar_one_or_none()
        if room is None:
            raise HTTPException(status_code=404, detail="Room not found in active institution.")
        email = str(user_email or "").strip().lower()
        if not email or "@" not in email:
            raise HTTPException(status_code=422, detail="A valid user_email is required.")
        existing = (
            await db.execute(
                select(ResourceManagerAssignment).where(
                    ResourceManagerAssignment.institution_id == institution_id,
                    ResourceManagerAssignment.room_id == int(room_id),
                    func.lower(ResourceManagerAssignment.user_email) == email,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            existing = ResourceManagerAssignment(
                institution_id=institution_id,
                room_id=int(room_id),
                user_email=email,
                assigned_by_email=_actor_email(actor),
            )
            db.add(existing)
            await _write_audit(
                db,
                institution_id,
                actor,
                "SELF_SERVICE_OWNER_ASSIGNED",
                "ROOM",
                int(room_id),
                None,
                {"room_code": room.code, "user_email": email},
            )
            await db.commit()
            await db.refresh(existing)
        return {
            "id": int(existing.id),
            "room_id": int(existing.room_id),
            "user_email": existing.user_email,
            "assigned_by_email": existing.assigned_by_email,
        }

    @staticmethod
    async def unassign_room_owner(
        db: AsyncSession,
        institution_id: int,
        room_id: int,
        user_email: str,
        actor: Dict[str, Any],
    ) -> None:
        email = str(user_email or "").strip().lower()
        row = (
            await db.execute(
                select(ResourceManagerAssignment).where(
                    ResourceManagerAssignment.institution_id == institution_id,
                    ResourceManagerAssignment.room_id == int(room_id),
                    func.lower(ResourceManagerAssignment.user_email) == email,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Room owner assignment not found.")
        await db.delete(row)
        await _write_audit(
            db,
            institution_id,
            actor,
            "SELF_SERVICE_OWNER_REMOVED",
            "ROOM",
            int(room_id),
            {"user_email": email},
            None,
        )
        await db.commit()

    @staticmethod
    async def list_admin_submissions(
        db: AsyncSession,
        institution_id: int,
        *,
        status_filter: Optional[str] = None,
        entity_type: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        stmt = select(SelfServiceSubmission).where(
            SelfServiceSubmission.institution_id == institution_id
        )
        if status_filter:
            stmt = stmt.where(SelfServiceSubmission.status == status_filter.strip().upper())
        if entity_type:
            stmt = stmt.where(SelfServiceSubmission.entity_type == entity_type.strip().upper())
        rows = (
            await db.execute(stmt.order_by(desc(SelfServiceSubmission.updated_at), desc(SelfServiceSubmission.id)))
        ).scalars().all()
        return [_serialize_submission(r) for r in rows if r is not None]

    @staticmethod
    async def review_submission(
        db: AsyncSession,
        institution_id: int,
        submission_id: int,
        decision: str,
        note: Optional[str],
        actor: Dict[str, Any],
    ) -> Dict[str, Any]:
        sub = (
            await db.execute(
                select(SelfServiceSubmission)
                .where(
                    SelfServiceSubmission.institution_id == institution_id,
                    SelfServiceSubmission.id == int(submission_id),
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if sub is None:
            raise HTTPException(status_code=404, detail="Self-service submission not found.")

        dec = str(decision or "").strip().upper()
        now = datetime.now(timezone.utc)
        old_status = sub.status
        if dec == "APPROVE_UNLOCK":
            if sub.status != "UNLOCK_REQUESTED":
                raise HTTPException(
                    status_code=409,
                    detail=f"Cannot APPROVE_UNLOCK when status is {sub.status}.",
                )
            sub.status = "APPROVED_FOR_EDIT"
            action = "SELF_SERVICE_UNLOCK_APPROVED"
        elif dec == "REJECT_UNLOCK":
            if sub.status != "UNLOCK_REQUESTED":
                raise HTTPException(
                    status_code=409,
                    detail=f"Cannot REJECT_UNLOCK when status is {sub.status}.",
                )
            # Preserve existing locked version untouched.
            sub.status = "LOCKED"
            action = "SELF_SERVICE_UNLOCK_REJECTED"
        elif dec == "FORCE_LOCK":
            sub.status = "LOCKED"
            sub.confirmed_at = sub.confirmed_at or now
            sub.locked_at = now
            sub.locked_by_email = _actor_email(actor)
            prev_snap = sub.payload_snapshot if isinstance(sub.payload_snapshot, dict) else {}
            sub.payload_snapshot = _merge_snapshot(
                prev_snap, prev_snap, mark_approved=True, revision=int(sub.revision) + 1
            )
            action = "SELF_SERVICE_FORCE_LOCKED"
        else:
            raise HTTPException(
                status_code=422,
                detail="decision must be APPROVE_UNLOCK, REJECT_UNLOCK, or FORCE_LOCK.",
            )

        sub.reviewed_by_email = _actor_email(actor)
        sub.reviewed_at = now
        sub.review_note = (str(note).strip() if note else None)
        sub.revision = int(sub.revision) + 1

        await _write_audit(
            db,
            institution_id,
            actor,
            action,
            sub.entity_type,
            int(sub.entity_id),
            {"status": old_status},
            {"status": sub.status, "decision": dec, "review_note": sub.review_note},
        )
        await db.commit()
        await db.refresh(sub)
        return _serialize_submission(sub)

    @staticmethod
    async def get_authoritative_faculty_overrides(
        db: AsyncSession,
        institution_id: int,
    ) -> Dict[int, Dict[str, Any]]:
        """Return last approved snapshots for faculty records currently in unconfirmed draft states.

        Prevents unconfirmed post-unlock edits from silently becoming authoritative solver inputs
        until the faculty member re-confirms and locks the new revision.
        """
        rows = (
            await db.execute(
                select(SelfServiceSubmission).where(
                    SelfServiceSubmission.institution_id == institution_id,
                    SelfServiceSubmission.entity_type == "FACULTY",
                    SelfServiceSubmission.status.in_(("DRAFT", "SUBMITTED", "APPROVED_FOR_EDIT", "REJECTED")),
                )
            )
        ).scalars().all()
        overrides: Dict[int, Dict[str, Any]] = {}
        for sub in rows:
            snap = sub.payload_snapshot if isinstance(sub.payload_snapshot, dict) else None
            approved = snap.get("_approved_snapshot") if snap else None
            if isinstance(approved, dict):
                overrides[int(sub.entity_id)] = approved
        return overrides
