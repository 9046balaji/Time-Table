from fastapi import APIRouter, Body, Depends, Path, Query, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from app.core.auth import get_current_user, require_roles
from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.services.timetable_service import TimetableService

router = APIRouter()


def _assert_requested_entry_version(entry: Any, requested_version_id: Any) -> None:
    """Reject manual edits whose entry ID belongs to a different version."""
    if entry is None:
        return
    entry_version_id = int(entry.timetable_version_id)
    requested_id = int(requested_version_id)
    if entry_version_id != requested_id:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "ENTRY_VERSION_MISMATCH",
                "message": "The selected timetable entry does not belong to the requested version.",
                "entry_version_id": entry_version_id,
                "requested_version_id": requested_id,
            },
        )


async def _resolve_requested_timetable_version(db: AsyncSession, value: Any) -> int:
    """Resolve an omitted write version to the tenant's current version, never ID 5."""
    if value is None:
        version_id = await TimetableService._resolve_version_id(db, None)
        if type(version_id) is not int or version_id < 1:
            raise HTTPException(status_code=404, detail="No timetable version is available for this institution")
        return version_id
    if type(value) is int:
        version_id = value
    elif isinstance(value, str) and value.strip().isdigit():
        version_id = int(value.strip())
    else:
        raise HTTPException(status_code=422, detail="version_id must be a positive integer")
    if version_id < 1:
        raise HTTPException(status_code=422, detail="version_id must be a positive integer")
    return version_id


def _assert_section_version_academic_year(section: Any, version: Any) -> None:
    """Prevent writes that attach a section from another academic year to a version."""
    section_year_id = getattr(section, "academic_year_id", None)
    version_year_id = getattr(version, "academic_year_id", None)
    if section_year_id is None or version_year_id is None or int(section_year_id) != int(version_year_id):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "SECTION_ACADEMIC_YEAR_MISMATCH",
                "message": "The selected section does not belong to the timetable version's academic year.",
            },
        )


class CanonicalDraftRequest(BaseModel):
    """Versioned P04 envelope accepted only through the gated draft writer."""

    model_config = ConfigDict(extra="forbid")

    version_label: str = Field(min_length=1, max_length=100)
    source_version_id: int = Field(gt=0)
    notes: str = Field(default="", max_length=2000)
    session_contract_snapshot: Dict[str, Any]


@router.post("/canonical-draft")
async def create_canonical_timetable_draft(
    payload: CanonicalDraftRequest,
    db: AsyncSession = Depends(get_db),
    user: Dict[str, Any] = Depends(get_current_user),
    _admin: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
):
    """Create a canonical-session draft, retaining all legacy correctness gates.

    The API never trusts a caller-supplied institution. Tenant identity comes
    from the authenticated principal and is checked against the calendar.
    """
    from app.services.session_compatibility_bridge import (
        SessionContractSnapshot,
        publish_session_contract_schedule,
    )

    institution_id = user.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=401, detail="An authenticated institution context is required")
    try:
        snapshot = SessionContractSnapshot.model_validate(payload.session_contract_snapshot)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid canonical session contract: {exc}") from exc
    if snapshot.calendar.institution_id != institution_id or any(
        session.institution_id != institution_id for session in snapshot.sessions
    ):
        raise HTTPException(status_code=403, detail="Canonical session tenant does not match the authenticated institution")
    if db.info.get("institution_id") not in (None, institution_id):
        raise HTTPException(status_code=403, detail="Database tenant context does not match the authenticated institution")
    db.info["institution_id"] = institution_id
    try:
        return await publish_session_contract_schedule(
            db,
            # 0 is deliberately not a user ID: ToolRegistry will create a fresh
            # audit AgentSession scoped to this authenticated tenant.
            session_id=0,
            snapshot_data=snapshot,
            version_label=payload.version_label,
            source_version_id=payload.source_version_id,
            notes=payload.notes,
        )
    except ValueError as exc:
        # The production acceptance and demand gates remain fail-closed while
        # their independent rule coverage is incomplete.
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _current_tenant_id(db: AsyncSession) -> int:
    from app.core.tenant_context import current_institution_id

    institution_id = db.info.get("institution_id") or current_institution_id()
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=401, detail="An authenticated institution context is required")
    return institution_id


async def _section_calendar_shift_code(
    db: AsyncSession,
    *,
    institution_id: int,
    section_id: int,
) -> Optional[str]:
    """Resolve the tenant-owned section shift used by version calendar lookups."""
    from sqlalchemy import select
    from app.models.campus import SectionProfile

    result = await db.execute(select(SectionProfile.shift_code).where(
        SectionProfile.institution_id == int(institution_id),
        SectionProfile.section_id == int(section_id),
    ))
    value = result.scalar_one_or_none()
    return str(value).strip().upper() if value else None


async def _table_has_tenant_column(db: AsyncSession, table_name: str) -> bool:
    """Check schema compatibility for the two notification-related tenant tables."""
    from sqlalchemy import text

    if table_name not in {"timetable_change_sets", "timetable_versions"}:
        raise ValueError(f"Unsupported tenant-column check: {table_name}")
    dialect_name = db.get_bind().dialect.name
    if dialect_name == "sqlite":
        result = await db.execute(text(f"PRAGMA table_info({table_name})"))  # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text -- table_name strictly allowlist-validated above
        return any(row[1] == "institution_id" for row in result.all())
    if dialect_name == "postgresql":
        result = await db.execute(
            text("""
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_schema = current_schema()
                      AND table_name = :table_name
                      AND column_name = 'institution_id'
                )
            """),
            {"table_name": table_name},
        )
        return bool(result.scalar())
    raise RuntimeError(f"Unsupported database dialect for timetable notifications: {dialect_name}")


@router.get("", response_model=Dict[str, Any])
@router.get("/", response_model=Dict[str, Any], include_in_schema=False)
async def get_timetable_root(
    version_id: Optional[int] = Query(None, description="Specific timetable version ID; defaults to latest active version if omitted"),
    section_name: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    return await TimetableService.get_version_timetable(db, version_id=version_id, section_name=section_name)


def _safe_format_date(val: Any) -> str:
    if not val:
        return ""
    if hasattr(val, "strftime"):
        return val.strftime("%d-%m-%Y")
    return str(val)


@router.get("/versions")
async def list_timetable_versions(
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db)
):
    from app.core.redis_cache import RedisCacheManager
    from app.core.tenant_context import current_institution_id
    tenant_id = db.info.get("institution_id") or current_institution_id()
    cache_key = f"cache:timetable:versions:list:{tenant_id or 'default'}"
    if not nocache:
        try:
            cached = await RedisCacheManager.get_json(cache_key)
            if cached is not None:
                return cached
        except Exception:
            pass

    from sqlalchemy import select, func, or_, exists, cast, String
    from app.models.section import Section
    from app.models.timetable import TimetableVersion, TimetableEntry
    from app.models.timetable_entry_faculty import TimetableEntryFaculty
    from app.services.version_lifecycle_service import VersionLifecycleService

    stmt = (
        select(
            TimetableVersion,
            func.count(TimetableEntry.id).label("cnt"),
            func.count(func.distinct(TimetableEntry.section_id)).label("sec_cnt"),
        )
        .outerjoin(TimetableEntry, TimetableVersion.id == TimetableEntry.timetable_version_id)
    )
    if type(tenant_id) is int and tenant_id >= 1:
        stmt = stmt.where(TimetableVersion.institution_id == tenant_id)
    stmt = stmt.group_by(TimetableVersion.id).order_by(TimetableVersion.id.asc())
    res = await db.execute(stmt)
    versions_with_counts = res.all()
    if not versions_with_counts:
        return []

    version_ids = [v.id for v, _cnt, _sec_cnt in versions_with_counts]
    exempt_room_types = ("LIB", "LIBRARY", "BREAK", "LUNCH", "SL_EL", "CRT", "SL", "COUNSELLING", "MENTORING")
    raw_room_upper = func.upper(func.coalesce(TimetableEntry.raw_room_text, ""))
    blank_room_stmt = (
        select(TimetableEntry.timetable_version_id, func.count(TimetableEntry.id))
        .where(
            TimetableEntry.timetable_version_id.in_(version_ids),
            or_(
                TimetableEntry.room_id.is_(None),
                raw_room_upper.like("ROOM-PENDING%"),
                raw_room_upper.contains("__CLASS_ONLY__"),
            ),
            ~func.upper(func.coalesce(TimetableEntry.entry_type, "L")).in_(exempt_room_types),
        )
        .group_by(TimetableEntry.timetable_version_id)
    )
    blank_rooms_map = {
        vid: int(cnt or 0)
        for vid, cnt in (await db.execute(blank_room_stmt)).all()
    }

    has_entry_faculty = exists().where(TimetableEntryFaculty.timetable_entry_id == TimetableEntry.id)
    fac_json_text = func.replace(func.coalesce(cast(TimetableEntry.faculty_ids, String), ""), " ", "")
    blank_fac_stmt = (
        select(TimetableEntry.timetable_version_id, func.count(TimetableEntry.id))
        .where(
            TimetableEntry.timetable_version_id.in_(version_ids),
            or_(
                TimetableEntry.faculty_ids.is_(None),
                fac_json_text.in_(("", "[]", "null")),
            ),
            ~has_entry_faculty,
            ~func.upper(func.coalesce(TimetableEntry.entry_type, "L")).in_(exempt_room_types),
        )
        .group_by(TimetableEntry.timetable_version_id)
    )
    blank_fac_map = {
        vid: int(cnt or 0)
        for vid, cnt in (await db.execute(blank_fac_stmt)).all()
    }

    sec_total_stmt = select(Section.institution_id, func.count(Section.id)).where(Section.is_active == True)
    if type(tenant_id) is int and tenant_id >= 1:
        sec_total_stmt = sec_total_stmt.where(Section.institution_id == tenant_id)
    sec_total_by_inst = {
        inst_id: int(cnt or 0)
        for inst_id, cnt in (await db.execute(sec_total_stmt.group_by(Section.institution_id))).all()
    }

    from app.core.datetime_utils import format_indian_12h, format_institution_12h
    from app.models.institution import Institution
    inst_tz_map: dict[int, str] = {}
    inst_ids = {int(v.institution_id) for v, _, _ in versions_with_counts if getattr(v, "institution_id", None) is not None}
    if inst_ids:
        tz_rows = (
            await db.execute(select(Institution.id, Institution.timezone).where(Institution.id.in_(inst_ids)))
        ).all()
        inst_tz_map = {int(iid): (str(tz).strip() if tz else "UTC") for iid, tz in tz_rows}

    result = []
    for v, cnt, sec_cnt in versions_with_counts:
        inst_tz = inst_tz_map.get(int(v.institution_id), "UTC") if getattr(v, "institution_id", None) is not None else "UTC"
        total_active_sections = sec_total_by_inst.get(v.institution_id, 0)
        classification = VersionLifecycleService.classify_version_state(
            slots_count=int(cnt or 0),
            sections_covered=int(sec_cnt or 0),
            total_active_sections=total_active_sections,
            hard_violations_count=getattr(v, "hard_violations_count", 0) or 0,
            is_current=bool(v.is_current),
            source=getattr(v, "source", None),
            notes=getattr(v, "notes", None),
            period_config_snapshot=getattr(v, "period_config_snapshot", None),
            constraint_config_snapshot=getattr(v, "constraint_config_snapshot", None),
            session_contract_snapshot=getattr(v, "session_contract_snapshot", None),
            blank_rooms_count=blank_rooms_map.get(v.id, 0),
            blank_faculty_count=blank_fac_map.get(v.id, 0),
        )
        result.append({
            "id": v.id,
            "version_label": v.version_label or f"Version #{v.id}",
            "effective_date": _safe_format_date(v.valid_from or getattr(v, "created_at", None)),
            "institution_timezone": inst_tz,
            "created_at_local": format_institution_12h(getattr(v, "created_at", None), inst_tz),
            "updated_at_local": format_institution_12h(getattr(v, "updated_at", None), inst_tz),
            "created_at_ist": format_indian_12h(getattr(v, "created_at", None)),
            "updated_at_ist": format_indian_12h(getattr(v, "updated_at", None)),
            "is_active": v.is_current,
            "is_current": bool(v.is_current),
            "source": getattr(v, "source", None),
            "hard_violations_count": getattr(v, "hard_violations_count", 0) or 0,
            "notes": f"{v.notes or ''} ({cnt} slots)".strip(),
            "slots_count": cnt,
            **classification,
        })
    try:
        await RedisCacheManager.set_json(cache_key, result, ttl_seconds=30)
    except Exception:
        pass
    return result


@router.get("/versions/{version_id}/calendar")
async def get_timetable_version_calendar(
    version_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Return only the calendar snapshot bound to this tenant's version.

    The current calendar is deliberately not used as a fallback: older
    versions without a verifiable snapshot cannot be represented as historical
    exact calendars.
    """
    from sqlalchemy import select
    from app.core.tenant_context import current_institution_id
    from app.models.timetable import TimetableVersion
    from app.services.wizard_generation_provenance import verify_period_config_snapshot

    tenant_id = db.info.get("institution_id") or current_institution_id()
    if type(tenant_id) is not int or tenant_id < 1:
        raise HTTPException(status_code=401, detail="An authenticated institution context is required")

    result = await db.execute(
        select(TimetableVersion).where(
            TimetableVersion.id == version_id,
            TimetableVersion.institution_id == tenant_id,
        )
    )
    version = result.scalar_one_or_none()
    if version is None:
        raise HTTPException(status_code=404, detail="Timetable version not found")

    snapshot = getattr(version, "period_config_snapshot", None)
    base = {
        "version_id": version.id,
        "academic_year_id": version.academic_year_id,
        "status": "UNAVAILABLE_LEGACY",
        "snapshot": None,
    }
    if snapshot is None:
        return base

    # The digest protects snapshot contents; these bindings ensure it belongs
    # to this version and institution before any calendar rows reach the UI.
    is_bound = (
        isinstance(snapshot, dict)
        and snapshot.get("institution_id") == tenant_id
        and snapshot.get("academic_year_id") == version.academic_year_id
    )
    if not is_bound or not verify_period_config_snapshot(snapshot):
        return {**base, "status": "UNVERIFIED"}

    schema_version = snapshot.get("schema_version", 1)
    if schema_version == 1:
        shift = snapshot.get("shift_code")
        calendars = {
            shift: {
                "teaching_slots": snapshot.get("teaching_slots"),
                "blocked_intervals": snapshot.get("blocked_intervals"),
            }
        } if isinstance(shift, str) and shift.strip() and shift == shift.strip().upper() else None
    elif schema_version == 2:
        calendars = snapshot.get("shift_calendars")
    else:
        calendars = None

    structurally_valid = False
    if isinstance(calendars, dict) and calendars:
        structurally_valid = True
        for shift, calendar in calendars.items():
            teaching = calendar.get("teaching_slots") if isinstance(calendar, dict) else None
            blocked = calendar.get("blocked_intervals") if isinstance(calendar, dict) else None
            if not isinstance(shift, str) or not shift.strip() or not isinstance(teaching, list) or not teaching or not isinstance(blocked, list):
                structurally_valid = False
                break
            if any(
                not isinstance(row, dict)
                or str(row.get("shift_id") or "").strip().upper() != shift
                or not isinstance(row.get("day"), str)
                or not isinstance(row.get("start_time"), str)
                or not isinstance(row.get("end_time"), str)
                for row in [*teaching, *blocked]
            ):
                structurally_valid = False
                break
    if not structurally_valid:
        return {**base, "status": "UNVERIFIED"}

    return {**base, "status": "VERIFIED", "snapshot": snapshot}


@router.post("/versions/{version_id}/publish")
async def publish_timetable_version(
    version_id: int,
    db: AsyncSession = Depends(get_db),
    _admin: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "TIMETABLE_COMMITTEE"])),
):
    """Promote a complete, snapshotted, room-assigned timetable version to active."""
    from app.services.version_lifecycle_service import VersionLifecycleService

    return await VersionLifecycleService.publish_version(
        db=db,
        version_id=version_id,
        enforce_section_coverage=True,
        enforce_snapshots=True,
        enforce_room_completeness=True,
    )


@router.get("/versions/archived")
async def list_archived_timetable_versions(
    db: AsyncSession = Depends(get_db)
):
    """
    Retrieves all archived timetable versions stored in the backup table.
    """
    from app.services.version_lifecycle_service import VersionLifecycleService
    return await VersionLifecycleService.list_archived_versions(db)


@router.post("/versions/batch-delete")
async def batch_delete_timetable_versions(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db)
):
    """
    Atomically moves multiple timetable versions to backup storage and purges from active tables.
    """
    from app.services.version_lifecycle_service import VersionLifecycleService
    version_ids = payload.get("version_ids", [])
    deleted_by = payload.get("deleted_by", "Coordinator")
    return await VersionLifecycleService.batch_archive_versions(db, version_ids, deleted_by=deleted_by)


@router.post("/versions/batch-restore")
async def batch_restore_timetable_versions(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db)
):
    """
    Batch restores multiple archived versions from backup storage back into active timetable.
    """
    from app.services.version_lifecycle_service import VersionLifecycleService
    backup_ids = payload.get("backup_ids", [])
    return await VersionLifecycleService.batch_restore_versions(db, backup_ids)


@router.post("/versions/create-dummy")
async def create_dummy_timetable_versions(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db)
):
    """
    Creates dummy test versions with given names for rapid batch deletion and restoration testing.
    """
    from app.services.version_lifecycle_service import VersionLifecycleService
    names = payload.get("names", ["DUMMY-TEST-V1", "DUMMY-TEST-V2", "DUMMY-TEST-V3"])
    return await VersionLifecycleService.create_dummy_versions(db, names)


@router.post("/versions/{backup_id}/restore")
async def restore_timetable_version(
    backup_id: int,
    db: AsyncSession = Depends(get_db)
):
    """
    Restores an archived timetable version from backup storage back into primary active tables.
    """
    from app.services.version_lifecycle_service import VersionLifecycleService
    return await VersionLifecycleService.restore_version(db, backup_id)


@router.post("/versions/archived/batch-permanent-delete")
async def batch_permanently_delete_archived_versions(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db)
):
    """
    Permanently purges multiple backup records from timetable_versions_backup.
    """
    from app.services.version_lifecycle_service import VersionLifecycleService
    backup_ids = payload.get("backup_ids", [])
    return await VersionLifecycleService.batch_permanent_delete_archived(db, backup_ids)


@router.delete("/versions/archived/{backup_id}/permanent")
async def permanently_delete_archived_version(
    backup_id: int,
    db: AsyncSession = Depends(get_db),
    _admin: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "TIMETABLE_COMMITTEE"])),
):
    """
    Permanently purges a backup record from timetable_versions_backup.
    """
    from app.services.version_lifecycle_service import VersionLifecycleService
    return await VersionLifecycleService.permanent_delete_archived(db, backup_id)


@router.delete("/versions/{version_id}")
async def delete_timetable_version(
    version_id: int,
    db: AsyncSession = Depends(get_db),
    _admin: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "TIMETABLE_COMMITTEE"])),
):
    """
    Safely archives a specific timetable version, all its entries, and faculty mappings
    to the PostgreSQL backup table. Data is not permanently lost and can be restored.
    """
    from app.services.version_lifecycle_service import VersionLifecycleService
    return await VersionLifecycleService.archive_version(db, version_id)


@router.get("/versions/{version_id}/physical-rooms/audit")
async def audit_version_physical_rooms(
    version_id: int,
    db: AsyncSession = Depends(get_db),
    user: Dict[str, Any] = Depends(get_current_user),
):
    """
    Audits and computes optimal physical room allocations for a timetable version (P20).
    Uses Hopcroft-Karp maximum bipartite matching, enforcing:
    - HC-01 Room Exclusivity
    - HC-05 Venue Capacity Fit
    - HC-06 Venue Type Compatibility
    - HC-08 2-Hour Practical Continuity
    - SC-05/SC-07 Anchor Room Locality
    """
    from app.services.physical_room_allocator import PhysicalRoomAllocator

    institution_id = user.get("institution_id")
    if not isinstance(institution_id, int) or institution_id <= 0:
        raise HTTPException(status_code=403, detail="Institution context is required")
    try:
        result = await PhysicalRoomAllocator.allocate_rooms_for_version(
            db, version_id=version_id, institution_id=institution_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "version_id": version_id,
        "total_entries": result.total_entries,
        "allocated_count": result.allocated_count,
        "unallocated_count": result.unallocated_count,
        "excluded_count": result.excluded_count,
        "room_utilization": result.room_utilization,
        "unallocated_bottlenecks": result.unallocated_bottlenecks,
        "concurrency_by_slot": {
            f"{day}_{slot}": counts
            for (day, slot), counts in result.concurrency_by_slot.items()
        },
    }



@router.get("/version/{version_id}", response_model=Dict[str, Any])
@router.get("/{version_id:int}", response_model=Dict[str, Any])
async def get_version_timetable(
    version_id: Optional[int] = None,
    section_name: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    return await TimetableService.get_version_timetable(db, version_id=version_id, section_name=section_name)


@router.get("/faculty/{faculty_id}", response_model=Dict[str, Any])
async def get_faculty_timetable(
    faculty_id: int,
    version_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    return await TimetableService.get_faculty_timetable(db, faculty_id=faculty_id, version_id=version_id)


@router.get("/room/{room_code}", response_model=Dict[str, Any])
async def get_room_timetable(
    room_code: str,
    version_id: Optional[int] = Query(None),
    academic_year_id: Optional[int] = Query(None),
    shift_code: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    return await TimetableService.get_room_timetable(
        db,
        room_code=room_code,
        version_id=version_id,
        academic_year_id=academic_year_id,
        shift_code=shift_code,
    )

@router.post("/validate-move", response_model=Dict[str, Any])
async def validate_slot_move(req: Dict[str, Any], db: AsyncSession = Depends(get_db)):
    """
    Performs ultra-fast O(1) validation (< 5ms) for manual drag-and-drop cell moves.
    """
    from backend.solver.incremental_validator import ScheduleIndexStore
    requested_version_id = req.get("version_id")
    if requested_version_id is not None and (
        type(requested_version_id) is not int or requested_version_id < 1
    ):
        raise HTTPException(status_code=422, detail="version_id must be a positive integer")
    all_tt = await TimetableService.get_version_timetable(
        db, version_id=requested_version_id, section_name="ALL"
    )
    version_id = all_tt.get("version_id")
    if type(version_id) is not int or version_id < 1:
        raise HTTPException(status_code=404, detail="No timetable version is available for this institution")
    entries = all_tt.get("entries", [])
    
    store = ScheduleIndexStore.get_or_create(version_id, entries)

    entry_id = str(req.get("entry_id") or "")
    sec_name = str(req.get("section_name") or "").strip()
    if not sec_name:
        raise HTTPException(status_code=422, detail="section_name is required to validate a timetable move.")
    fac_names = req.get("faculty_names") or []
    if isinstance(fac_names, str):
        fac_names = [f.strip() for f in fac_names.split(",") if f.strip()]
    target_day_raw = req.get("target_day") or req.get("to_day")
    target_period_raw = req.get("target_period") if req.get("target_period") is not None else req.get("to_period")
    if not str(target_day_raw or "").strip() or target_period_raw is None:
        raise HTTPException(status_code=422, detail="target_day and target_period are required to validate a timetable move.")
    target_day = str(target_day_raw).strip()
    target_period = int(target_period_raw)
    target_room = req.get("target_room_code") or req.get("room_code")

    res = store.validate_move(
        entry_id=entry_id,
        section_name=sec_name,
        faculty_names=fac_names,
        target_day=target_day,
        target_period=target_period,
        target_room_code=target_room
    )
    if isinstance(res, dict):
        # Normalize target_day to uppercase for consistent test assertions
        res["target_day"] = target_day.strip().upper()
        res["target_period"] = target_period
    return res


@router.post("/update-slot", response_model=Dict[str, Any])
async def update_timetable_slot(req: Dict[str, Any], db: AsyncSession = Depends(get_db)):
    """
    Updates or inserts a timetable slot entry in real time.
    """
    version_id = await _resolve_requested_timetable_version(db, req.get("version_id"))
    entry_id = req.get("entry_id")
    section_name_explicit = bool(str(req.get("section_name") or "").strip())
    sec_name = str(req.get("section_name") or "").strip()
    if not sec_name:
        raise HTTPException(status_code=422, detail="section_name is required to update a timetable slot.")
    subj_code = str(req.get("subject_code") or "").strip()
    if not subj_code:
        raise HTTPException(status_code=422, detail="subject_code is required to update a timetable slot.")
    room_code = str(req.get("room_code") or "")
    day_raw = str(req.get("day") or "").strip()
    period_raw = req.get("period")
    if not day_raw or period_raw is None:
        raise HTTPException(status_code=422, detail="day and period are required to update a timetable slot.")
    day = day_raw
    period = int(period_raw)
    fac_names = req.get("faculty_names") or []
    if isinstance(fac_names, str):
        fac_names = [f.strip() for f in fac_names.split(",") if f.strip()]

    entry_obj = None
    # If DB session available, attempt database update
    if db is not None:
        try:
            from sqlalchemy import select
            from app.models.timetable import TimetableEntry
            from app.models.section import Section
            from app.models.campus import SectionProfile
            from app.models.time_slot import TimeSlot
            from app.models.timetable import TimetableVersion
            from app.models.room import Room
            from app.models.faculty import Faculty
            from app.models.timetable_entry_faculty import TimetableEntryFaculty

            from app.services.advisory_lock_manager import AdvisoryLockManager
            from app.core.redis_cache import RedisCacheManager
            async with AdvisoryLockManager.acquire_version_lock(db, version_id):
                from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
                try:
                    await assert_legacy_mutation_supported(db, int(version_id))
                except ValueError as exc:
                    raise HTTPException(status_code=409, detail=str(exc)) from exc
                from app.core.tenant_context import current_institution_id
                tenant_id = db.info.get("institution_id") or current_institution_id()
                has_tenant = type(tenant_id) is int and tenant_id >= 1
                if has_tenant:
                    from app.services.timetable_output_integrity import lock_timetable_output_version
                    await lock_timetable_output_version(
                        db,
                        institution_id=int(tenant_id),
                        version_id=int(version_id),
                    )

                # Find matching section & time slot (tenant-scoped when authenticated)
                sec_q = select(Section).where(Section.name == sec_name)
                if has_tenant:
                    sec_q = sec_q.where(Section.institution_id == tenant_id)
                sec_res = await db.execute(sec_q.limit(1))
                sec_obj = sec_res.scalar_one_or_none()

                ts_obj = None
                if has_tenant:
                    version_res = await db.execute(select(TimetableVersion).where(
                        TimetableVersion.id == int(version_id),
                        TimetableVersion.institution_id == int(tenant_id),
                    ))
                    selected_version = version_res.scalar_one_or_none()
                    if selected_version is None:
                        raise HTTPException(status_code=404, detail="Timetable version not found")
                    if bool(getattr(selected_version, "is_current", False)):
                        raise HTTPException(
                            status_code=409,
                            detail={
                                "code": "PUBLISHED_TIMETABLE_OUTPUT_IMMUTABLE",
                                "message": "Published timetable output cannot be edited. Create a draft version first.",
                            },
                        )
                    if sec_obj is not None:
                        _assert_section_version_academic_year(sec_obj, selected_version)
                    calendar_snapshot = selected_version.period_config_snapshot
                    snapshot_shift_calendars = (
                        calendar_snapshot.get("shift_calendars")
                        if isinstance(calendar_snapshot, dict)
                        and calendar_snapshot.get("schema_version") == 2
                        else None
                    )
                    if (
                        isinstance(snapshot_shift_calendars, dict)
                        and len(snapshot_shift_calendars) > 1
                        and not section_name_explicit
                    ):
                        raise HTTPException(
                            status_code=422,
                            detail={
                                "code": "SECTION_SHIFT_REQUIRED",
                                "message": "Specify the section when editing a multi-shift timetable version.",
                            },
                        )
                    shift_code = None
                    if sec_obj is not None:
                        shift_code = await _section_calendar_shift_code(
                            db,
                            institution_id=int(tenant_id),
                            section_id=int(sec_obj.id),
                        )
                    if isinstance(snapshot_shift_calendars, dict):
                        available_shifts = {
                            str(code).strip().upper() for code in snapshot_shift_calendars
                        }
                        if shift_code is None and len(available_shifts) == 1:
                            shift_code = next(iter(available_shifts))
                        if shift_code is None or shift_code not in available_shifts:
                            raise HTTPException(
                                status_code=422,
                                detail={
                                    "code": "SECTION_SHIFT_REQUIRED",
                                    "message": "The selected section must have a shift present in the version calendar.",
                                },
                            )
                    if not shift_code:
                        raise HTTPException(
                            status_code=422,
                            detail={
                                "code": "SECTION_SHIFT_REQUIRED",
                                "message": "An explicit shift code is required to resolve the version calendar coordinate.",
                            },
                        )
                    from app.services.version_calendar_slots import resolve_version_calendar_time_slots
                    version_slots = await resolve_version_calendar_time_slots(
                        db,
                        institution_id=int(tenant_id),
                        version_id=int(version_id),
                        shift_code=shift_code,
                    )
                    matching_slots = [
                        row for row in version_slots
                        if str(row.day).upper()[:3] == str(day).upper()[:3]
                        and row.period == period
                    ]
                    if len(matching_slots) > 1:
                        raise HTTPException(status_code=409, detail="Selected version has an ambiguous slot for this coordinate")
                    ts_obj = matching_slots[0] if matching_slots else None

                rm_obj = None
                if room_code:
                    rm_q = select(Room).where(Room.code == room_code)
                    if has_tenant:
                        rm_q = rm_q.where(Room.institution_id == tenant_id)
                    rm_res = await db.execute(rm_q.limit(1))
                    rm_obj = rm_res.scalar_one_or_none()

                from app.models.subject import Subject
                clean_subj = subj_code.split("(")[0].strip()
                sub_q = select(Subject).where((Subject.code == clean_subj) | (Subject.code == subj_code))
                if has_tenant:
                    sub_q = sub_q.where(Subject.institution_id == tenant_id)
                sub_res = await db.execute(sub_q.limit(1))
                sub_obj = sub_res.scalar_one_or_none()

                entry_obj = None
                if entry_id and str(entry_id).isdigit():
                    ent_q = select(TimetableEntry).where(TimetableEntry.id == int(entry_id))
                    if has_tenant:
                        ent_q = ent_q.where(TimetableEntry.institution_id == tenant_id)
                    ent_res = await db.execute(ent_q.with_for_update())
                    entry_obj = ent_res.scalar_one_or_none()
                    _assert_requested_entry_version(entry_obj, version_id)

                # If entry_obj was not found by entry_id, look up by (timetable_version_id, section_id, time_slot_id)
                if not entry_obj and sec_obj and ts_obj:
                    slot_q = select(TimetableEntry).where(
                        TimetableEntry.timetable_version_id == version_id,
                        TimetableEntry.section_id == sec_obj.id,
                        TimetableEntry.time_slot_id == ts_obj.id,
                    )
                    if has_tenant:
                        slot_q = slot_q.where(TimetableEntry.institution_id == tenant_id)
                    slot_lookup = await db.execute(slot_q.with_for_update())
                    entry_obj = slot_lookup.scalar_one_or_none()

                # Capture the exact server-side before state while the version lock is held.
                before_data = await TimetableService.get_version_timetable(
                    db, version_id=version_id, section_name="ALL", bypass_cache=True
                )
                before_row = (
                    next(
                        (row for row in before_data.get("entries", []) if str(row.get("id")) == str(entry_obj.id)),
                        None,
                    )
                    if entry_obj
                    else None
                )

                if entry_obj:
                    if req.get("subject_code"):
                        entry_obj.raw_subject_text = subj_code
                        entry_obj.subject_id = sub_obj.id if sub_obj else entry_obj.subject_id
                        entry_obj.entry_type = "P" if "(P)" in subj_code else ("T" if "(T)" in subj_code else "L")
                    if req.get("room_code") is not None:
                        entry_obj.raw_room_text = room_code
                        entry_obj.room_id = rm_obj.id if rm_obj else None
                    if sec_obj:
                        entry_obj.section_id = sec_obj.id
                    if ts_obj:
                        entry_obj.time_slot_id = ts_obj.id
                elif sec_obj and ts_obj:
                    entry_kwargs = dict(
                        timetable_version_id=version_id,
                        section_id=sec_obj.id,
                        subject_id=sub_obj.id if sub_obj else None,
                        time_slot_id=ts_obj.id,
                        room_id=rm_obj.id if rm_obj else None,
                        raw_subject_text=subj_code,
                        raw_room_text=room_code,
                        entry_type="P" if "(P)" in subj_code else ("T" if "(T)" in subj_code else "L")
                    )
                    if has_tenant:
                        entry_kwargs["institution_id"] = tenant_id
                    entry_obj = TimetableEntry(**entry_kwargs)
                    db.add(entry_obj)
                    await db.flush()

                # Sync normalized TimetableEntryFaculty join records & faculty_ids
                if entry_obj and fac_names:
                    from sqlalchemy import delete
                    await db.execute(
                        delete(TimetableEntryFaculty).where(
                            TimetableEntryFaculty.timetable_entry_id == entry_obj.id
                        )
                    )
                    f_ids = []
                    for idx, fn in enumerate(fac_names):
                        fac_stmt = select(Faculty).where(Faculty.name.ilike(f"%{fn}%"))
                        if has_tenant:
                            fac_stmt = fac_stmt.where(Faculty.institution_id == tenant_id)
                        fac_q = await db.execute(fac_stmt.order_by(Faculty.id.asc()).limit(1))
                        f_record = fac_q.scalar_one_or_none()
                        if f_record:
                            f_ids.append(f_record.id)
                            role = "LEAD" if idx == 0 else "CO_INSTRUCTOR"
                            tef_kwargs = dict(
                                timetable_entry_id=entry_obj.id,
                                faculty_id=f_record.id,
                                role_type=role
                            )
                            if has_tenant:
                                tef_kwargs["institution_id"] = tenant_id
                            db.add(TimetableEntryFaculty(**tef_kwargs))
                    entry_obj.faculty_ids = f_ids

                await db.flush()

                # Transactional Conflict Validation (delta-aware + context-aware)
                all_tt = await TimetableService.get_version_timetable(
                    db, version_id=version_id, section_name="ALL", bypass_cache=True
                )
                try:
                    from backend.solver.conflict_checker import ConflictChecker
                except ImportError:
                    from solver.conflict_checker import ConflictChecker
                checker = ConflictChecker()
                before_ctx = {}
                if before_data.get("rooms_deferred") is not None:
                    before_ctx["rooms_deferred"] = bool(before_data.get("rooms_deferred"))
                if before_data.get("combined_groups"):
                    before_ctx["verified_solver_combined_groups"] = before_data.get("combined_groups")
                before_report = checker.detect(before_data.get("entries", []), context=before_ctx or None)
                before_violations = (getattr(before_report, "total_hard_violations", 0) or 0) + (
                    getattr(before_report, "room_type_clashes", 0) or 0
                )

                after_ctx = {}
                if all_tt.get("rooms_deferred") is not None:
                    after_ctx["rooms_deferred"] = bool(all_tt.get("rooms_deferred"))
                if all_tt.get("combined_groups"):
                    after_ctx["verified_solver_combined_groups"] = all_tt.get("combined_groups")
                report = checker.detect(all_tt.get("entries", []), context=after_ctx or None)
                after_violations = (getattr(report, "total_hard_violations", 0) or 0) + (
                    getattr(report, "room_type_clashes", 0) or 0
                )
                if after_violations > before_violations:
                    await db.rollback()
                    return {
                        "success": False,
                        "error": "CONFLICT_REJECTED",
                        "message": f"Manual slot update rejected: Introduces new hard constraint clash(es) (total: {after_violations}).",
                        "hard_violations": after_violations,
                        "room_clashes": report.room_clashes,
                        "faculty_clashes": report.faculty_clashes
                    }

                after_row = next(
                    (row for row in all_tt.get("entries", []) if entry_obj and str(row.get("id")) == str(entry_obj.id)),
                    None,
                )
                change_set_id = None
                from app.services.notifications.state_diff_engine import TimetableStateDiffEngine
                before_rows = [before_row] if before_row else []
                after_rows = [after_row] if after_row else []
                if TimetableStateDiffEngine.compute_diff(before_rows, after_rows):
                    from sqlalchemy import text
                    import json
                    try:
                        institution_id = _current_tenant_id(db)
                        has_tenant_column = await _table_has_tenant_column(db, "timetable_change_sets")
                        if has_tenant_column:
                            insert_sql = text("""
                                INSERT INTO timetable_change_sets
                                    (institution_id, version_id, trigger_source, before_entries, after_entries, status, created_at, updated_at)
                                VALUES
                                    (:institution_id, :version_id, 'manual_slot_update', :before_entries, :after_entries, 'PENDING', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                                RETURNING id
                            """)
                        else:
                            insert_sql = text("""
                                INSERT INTO timetable_change_sets
                                    (version_id, trigger_source, before_entries, after_entries, status, created_at, updated_at)
                                VALUES
                                    (:version_id, 'manual_slot_update', :before_entries, :after_entries, 'PENDING', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                                RETURNING id
                            """)
                        parameters = {
                            "version_id": version_id,
                            "before_entries": json.dumps(before_rows),
                            "after_entries": json.dumps(after_rows),
                        }
                        if has_tenant_column:
                            parameters["institution_id"] = institution_id
                        async with db.begin_nested():
                            res = await db.execute(insert_sql, parameters)
                        change_set_id = res.scalar()
                    except Exception as cs_err:
                        import logging
                        logging.getLogger(__name__).warning("[ChangeSet Record Warning] %s", cs_err)
                        change_set_id = None

                await db.commit()
                await RedisCacheManager.invalidate_version_cache(
                    version_id, institution_id=tenant_id
                )
                try:
                    await RedisCacheManager.delete_json(f"cache:timetable:versions:list:{tenant_id or 'default'}")
                except Exception:
                    pass
        except HTTPException:
            await db.rollback()
            raise
        except Exception as ex:
            await db.rollback()
            import logging
            logging.getLogger(__name__).exception("[UpdateSlot Error DB Sync] %s", ex)
            return {
                "success": False,
                "error": "DB_UPDATE_FAILED",
                "message": f"Failed to persist slot update in database: {str(ex)}"
            }

    import time
    return {
        "success": True,
        "message": f"Updated slot for Section {sec_name} on {day} Period {period}.",
        "change_set_id": change_set_id if db is not None else None,
        "updated_slot": {
            "id": entry_obj.id if (db is not None and entry_obj) else (entry_id or f"slot_{int(time.time() * 1000)}"),
            "section": sec_name,
            "subject": subj_code,
            "room": room_code,
            "day": day,
            "period": period,
            "faculty": fac_names
        }
    }


@router.get("/notifications/change-sets/pending", response_model=Dict[str, Any])
async def get_pending_timetable_change_notification(
    version_id: Optional[int] = Query(None, ge=1, le=2_147_483_647), db: AsyncSession = Depends(get_db)
):
    from sqlalchemy import text

    try:
        institution_id = _current_tenant_id(db)
        change_sets_have_tenant_column = await _table_has_tenant_column(db, "timetable_change_sets")
        versions_have_tenant_column = await _table_has_tenant_column(db, "timetable_versions")
        conditions = []
        parameters = {}
        if change_sets_have_tenant_column:
            conditions.append("institution_id = :institution_id")
            parameters["institution_id"] = institution_id
        if versions_have_tenant_column:
            conditions.append(
                "version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id)"
            )
            parameters["institution_id"] = institution_id
        if version_id is not None:
            conditions.append("version_id = :version_id")
            parameters["version_id"] = version_id
        base_filter = " AND ".join(conditions) if conditions else "1 = 1"

        async def latest_with_status(status: str):
            sql_by_scope = {
                (False, False, False): "SELECT id, version_id FROM timetable_change_sets WHERE status = :status ORDER BY id DESC LIMIT 1",
                (True, False, False): "SELECT id, version_id FROM timetable_change_sets WHERE status = :status AND institution_id = :institution_id ORDER BY id DESC LIMIT 1",
                (False, True, False): "SELECT id, version_id FROM timetable_change_sets WHERE status = :status AND version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id) ORDER BY id DESC LIMIT 1",
                (True, True, False): "SELECT id, version_id FROM timetable_change_sets WHERE status = :status AND institution_id = :institution_id AND version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id) ORDER BY id DESC LIMIT 1",
                (False, False, True): "SELECT id, version_id FROM timetable_change_sets WHERE status = :status AND version_id = :version_id ORDER BY id DESC LIMIT 1",
                (True, False, True): "SELECT id, version_id FROM timetable_change_sets WHERE status = :status AND institution_id = :institution_id AND version_id = :version_id ORDER BY id DESC LIMIT 1",
                (False, True, True): "SELECT id, version_id FROM timetable_change_sets WHERE status = :status AND version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id) AND version_id = :version_id ORDER BY id DESC LIMIT 1",
                (True, True, True): "SELECT id, version_id FROM timetable_change_sets WHERE status = :status AND institution_id = :institution_id AND version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id) AND version_id = :version_id ORDER BY id DESC LIMIT 1",
            }
            return (await db.execute(
                text(sql_by_scope[(change_sets_have_tenant_column, versions_have_tenant_column, version_id is not None)]),
                {**parameters, "status": status},
            )).first()

        pending = await latest_with_status("PENDING")
        processing = await latest_with_status("PROCESSING")
        return {
            "change_set_id": pending[0] if pending else None,
            "version_id": pending[1] if pending else None,
            "processing_change_set_id": processing[0] if processing else None,
            "processing_version_id": processing[1] if processing else None,
            "outcome_unknown": processing is not None,
        }
    except Exception as ex:
        await db.rollback()
        import logging
        logging.getLogger(__name__).warning("Error fetching pending timetable change set: %s", ex)
        raise HTTPException(
            status_code=503,
            detail="Timetable notification status is unavailable; do not dispatch until it can be checked.",
        ) from ex


@router.post("/notifications/change-sets/{change_set_id}/dispatch", response_model=Dict[str, Any])
async def dispatch_timetable_change_notifications(
    change_set_id: int = Path(..., ge=1, le=2_147_483_647),
    db: AsyncSession = Depends(get_db),
):
    """Dispatch the saved edit's section and affected-faculty schedules exactly once."""
    from sqlalchemy import text
    import json

    active_tenant_id: Optional[int] = None
    delivery_attempt_started = False
    try:
        active_tenant_id = _current_tenant_id(db)
        institution_id = active_tenant_id
        is_pg = db.get_bind().dialect.name == "postgresql"
        change_sets_have_tenant_column = await _table_has_tenant_column(db, "timetable_change_sets")
        versions_have_tenant_column = await _table_has_tenant_column(db, "timetable_versions")
        select_parameters = {"id": change_set_id}
        if change_sets_have_tenant_column or versions_have_tenant_column:
            select_parameters["institution_id"] = institution_id
        select_sql_map = {
            (False, False, False): "SELECT id, version_id, status, dispatch_id, before_entries, after_entries FROM timetable_change_sets WHERE id = :id",
            (True, False, False): "SELECT id, version_id, status, dispatch_id, before_entries, after_entries FROM timetable_change_sets WHERE id = :id AND institution_id = :institution_id",
            (False, True, False): "SELECT id, version_id, status, dispatch_id, before_entries, after_entries FROM timetable_change_sets WHERE id = :id AND version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id)",
            (True, True, False): "SELECT id, version_id, status, dispatch_id, before_entries, after_entries FROM timetable_change_sets WHERE id = :id AND institution_id = :institution_id AND version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id)",
            (False, False, True): "SELECT id, version_id, status, dispatch_id, before_entries, after_entries FROM timetable_change_sets WHERE id = :id FOR UPDATE",
            (True, False, True): "SELECT id, version_id, status, dispatch_id, before_entries, after_entries FROM timetable_change_sets WHERE id = :id AND institution_id = :institution_id FOR UPDATE",
            (False, True, True): "SELECT id, version_id, status, dispatch_id, before_entries, after_entries FROM timetable_change_sets WHERE id = :id AND version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id) FOR UPDATE",
            (True, True, True): "SELECT id, version_id, status, dispatch_id, before_entries, after_entries FROM timetable_change_sets WHERE id = :id AND institution_id = :institution_id AND version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id) FOR UPDATE",
        }
        res = await db.execute(
            text(select_sql_map[(change_sets_have_tenant_column, versions_have_tenant_column, is_pg)]),
            select_parameters
        )
        row = res.first()
        if not row:
            raise HTTPException(status_code=404, detail="Timetable change set not found")

        cs_id, v_id, status_val, dispatch_id, before_e, after_e = row
        if status_val != "PENDING":
            response = {
                "status": status_val,
                "change_set_id": cs_id,
                "dispatch_id": dispatch_id,
                "message": "This timetable change notification has already been processed.",
            }
            if status_val == "PROCESSING":
                response.update({
                    "outcome_unknown": True,
                    "message": (
                        "A dispatch attempt is still marked as processing. Its provider outcome is unknown; "
                        "reconcile delivery before any retry."
                    ),
                })
            return response

        process_parameters = {"id": cs_id}
        if change_sets_have_tenant_column or versions_have_tenant_column:
            process_parameters["institution_id"] = institution_id
        process_sql_map = {
            (False, False): "UPDATE timetable_change_sets SET status = 'PROCESSING', updated_at = CURRENT_TIMESTAMP WHERE id = :id",
            (True, False): "UPDATE timetable_change_sets SET status = 'PROCESSING', updated_at = CURRENT_TIMESTAMP WHERE id = :id AND institution_id = :institution_id",
            (False, True): "UPDATE timetable_change_sets SET status = 'PROCESSING', updated_at = CURRENT_TIMESTAMP WHERE id = :id AND version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id)",
            (True, True): "UPDATE timetable_change_sets SET status = 'PROCESSING', updated_at = CURRENT_TIMESTAMP WHERE id = :id AND institution_id = :institution_id AND version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id)",
        }
        await db.execute(
            text(process_sql_map[(change_sets_have_tenant_column, versions_have_tenant_column)]),
            process_parameters
        )
        await db.commit()

        class _ChangeSetProxy:
            def __init__(self, cid, vid, before, after):
                self.id = cid
                self.version_id = vid
                self.trigger_source = "apply_timetable_change"
                self.before_entries = before if isinstance(before, list) else json.loads(before or "[]")
                self.after_entries = after if isinstance(after, list) else json.loads(after or "[]")
                self.status = "PROCESSING"
                self.dispatch_id = None
                self.error_detail = None
                self._persist_dispatch_link = True

        proxy_cs = _ChangeSetProxy(cs_id, v_id, before_e, after_e)
        from app.services.notifications.targeted_notification_agent import TargetedTimetableNotificationAgent
        # From this call onward the provider may have accepted one or more
        # messages even if a later audit write or commit fails. Keep PROCESSING
        # as an explicit unknown outcome instead of misreporting FAILED.
        delivery_attempt_started = True
        return await TargetedTimetableNotificationAgent.dispatch_change_set(db, proxy_cs)
    except HTTPException:
        raise
    except Exception as exc:
        await db.rollback()
        if delivery_attempt_started:
            import logging
            logging.getLogger(__name__).exception(
                "Timetable notification outcome is unknown; preserving PROCESSING state for change set %s",
                change_set_id,
            )
        else:
            try:
                change_sets_have_tenant_column = await _table_has_tenant_column(db, "timetable_change_sets")
                versions_have_tenant_column = await _table_has_tenant_column(db, "timetable_versions")
                failure_parameters = {"id": change_set_id, "err": str(exc)[:2000]}
                if (change_sets_have_tenant_column or versions_have_tenant_column) and active_tenant_id is not None:
                    failure_parameters["institution_id"] = active_tenant_id
                failure_sql_map = {
                    (False, False): "UPDATE timetable_change_sets SET status = 'FAILED', error_detail = :err, updated_at = CURRENT_TIMESTAMP WHERE id = :id",
                    (True, False): "UPDATE timetable_change_sets SET status = 'FAILED', error_detail = :err, updated_at = CURRENT_TIMESTAMP WHERE id = :id AND institution_id = :institution_id",
                    (False, True): "UPDATE timetable_change_sets SET status = 'FAILED', error_detail = :err, updated_at = CURRENT_TIMESTAMP WHERE id = :id AND version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id)",
                    (True, True): "UPDATE timetable_change_sets SET status = 'FAILED', error_detail = :err, updated_at = CURRENT_TIMESTAMP WHERE id = :id AND institution_id = :institution_id AND version_id IN (SELECT id FROM timetable_versions WHERE institution_id = :institution_id)",
                }
                await db.execute(
                    text(failure_sql_map[(change_sets_have_tenant_column, versions_have_tenant_column)]),
                    failure_parameters
                )
                await db.commit()
            except Exception:
                await db.rollback()
        raise HTTPException(status_code=500, detail="Timetable notification dispatch failed") from exc


@router.post("/notifications/change-sets/{change_set_id}/reconcile", response_model=Dict[str, Any])
async def reconcile_timetable_change_notification(
    change_set_id: int = Path(..., ge=1, le=2_147_483_647),
    payload: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "TIMETABLE_COMMITTEE"])),
):
    """Reconcile a PROCESSING timetable change-set after verifying provider outcomes."""
    from datetime import datetime, timezone
    from sqlalchemy import select, text
    from app.models.notification import NotificationDispatch, NotificationRecipient, NotificationStatus

    resolution = str(payload.get("resolution") or "").strip().upper()
    if resolution not in {"MARK_SENT", "MARK_FAILED"}:
        raise HTTPException(
            status_code=422,
            detail="resolution must be MARK_SENT or MARK_FAILED",
        )
    operator_note = str(payload.get("operator_note") or "").strip()[:500] or None
    recipient_outcomes = payload.get("recipient_outcomes") or []
    if not isinstance(recipient_outcomes, list):
        raise HTTPException(status_code=422, detail="recipient_outcomes must be a list")

    institution_id = _current_tenant_id(db)
    is_pg = db.get_bind().dialect.name == "postgresql"
    change_sets_have_tenant_column = await _table_has_tenant_column(db, "timetable_change_sets")
    params: Dict[str, Any] = {"id": change_set_id}
    if change_sets_have_tenant_column:
        params["institution_id"] = institution_id
    reconcile_select_map = {
        (False, False): "SELECT id, version_id, status, dispatch_id FROM timetable_change_sets WHERE id = :id",
        (True, False): "SELECT id, version_id, status, dispatch_id FROM timetable_change_sets WHERE id = :id AND institution_id = :institution_id",
        (False, True): "SELECT id, version_id, status, dispatch_id FROM timetable_change_sets WHERE id = :id FOR UPDATE",
        (True, True): "SELECT id, version_id, status, dispatch_id FROM timetable_change_sets WHERE id = :id AND institution_id = :institution_id FOR UPDATE",
    }

    row = (
        await db.execute(
            text(reconcile_select_map[(change_sets_have_tenant_column, is_pg)]),
            params,
        )
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Timetable change set not found")

    cs_id, _v_id, status_val, dispatch_id = row
    if status_val != "PROCESSING":
        raise HTTPException(
            status_code=409,
            detail=f"Change set {cs_id} is {status_val}; only PROCESSING change sets can be reconciled.",
        )

    reconciled_at = datetime.now(timezone.utc).isoformat()
    operator_id = current_user.get("email") or current_user.get("username") or current_user.get("sub") or "operator"
    updated_recipients = 0
    reconciled_recipient_statuses = []

    if dispatch_id is not None:
        outcome_by_id: Dict[int, Dict[str, Any]] = {}
        for item in recipient_outcomes:
            if not isinstance(item, dict) or item.get("recipient_id") is None:
                raise HTTPException(status_code=422, detail="Each recipient_outcome requires recipient_id")
            outcome_status = str(item.get("status") or "").strip().upper()
            if outcome_status not in {"DELIVERED", "FAILED"}:
                raise HTTPException(status_code=422, detail="recipient_outcome status must be DELIVERED or FAILED")
            outcome_by_id[int(item["recipient_id"])] = item

        rec_query = select(NotificationRecipient).where(NotificationRecipient.dispatch_id == int(dispatch_id))
        if change_sets_have_tenant_column:
            rec_query = rec_query.where(NotificationRecipient.institution_id == institution_id)
        recipients = (await db.execute(rec_query)).scalars().all()

        for rec in recipients:
            if rec.id in outcome_by_id:
                item = outcome_by_id[rec.id]
                new_status = NotificationStatus.DELIVERED if item["status"].upper() == "DELIVERED" else NotificationStatus.FAILED
                rec.status = new_status
                proof = dict(rec.delivery_proof or {})
                proof["reconciled_at"] = reconciled_at
                proof["reconciled_by"] = str(operator_id)
                if item.get("provider_message_id"):
                    proof["message_id"] = str(item["provider_message_id"])
                if item.get("note"):
                    proof["operator_note"] = str(item["note"])[:300]
                rec.delivery_proof = proof
                if new_status == NotificationStatus.DELIVERED and rec.sent_at is None:
                    rec.sent_at = datetime.now(timezone.utc)
                elif new_status == NotificationStatus.FAILED:
                    rec.error_detail = str(item.get("note") or operator_note or "Reconciled as FAILED")[:500]
                updated_recipients += 1
            elif rec.status == NotificationStatus.PENDING:
                rec.status = NotificationStatus.DELIVERED if resolution == "MARK_SENT" else NotificationStatus.FAILED
                proof = dict(rec.delivery_proof or {})
                proof["reconciled_at"] = reconciled_at
                proof["reconciled_by"] = str(operator_id)
                rec.delivery_proof = proof
                if rec.status == NotificationStatus.DELIVERED and rec.sent_at is None:
                    rec.sent_at = datetime.now(timezone.utc)
                elif rec.status == NotificationStatus.FAILED:
                    rec.error_detail = str(operator_note or "Reconciled as FAILED")[:500]
                updated_recipients += 1

        reconciled_recipient_statuses = [rec.status for rec in recipients]

        dispatch_row = (
            await db.execute(
                select(NotificationDispatch).where(NotificationDispatch.id == int(dispatch_id))
            )
        ).scalar_one_or_none()
        if dispatch_row is not None:
            dispatch_row.delivered_count = sum(1 for r in recipients if r.status == NotificationStatus.DELIVERED)
            dispatch_row.failed_count = sum(1 for r in recipients if r.status == NotificationStatus.FAILED)
            dispatch_row.dispatch_completed_at = datetime.now(timezone.utc)
            meta = dict(dispatch_row.metadata_json or {})
            meta["reconciled"] = {
                "resolution": resolution,
                "operator": str(operator_id),
                "reconciled_at": reconciled_at,
                "note": operator_note,
            }
            dispatch_row.metadata_json = meta

    if reconciled_recipient_statuses:
        delivered_count = sum(1 for status in reconciled_recipient_statuses if status == NotificationStatus.DELIVERED)
        failed_count = sum(1 for status in reconciled_recipient_statuses if status == NotificationStatus.FAILED)
        if delivered_count and failed_count:
            new_cs_status = "PARTIAL"
        elif delivered_count == len(reconciled_recipient_statuses):
            new_cs_status = "SENT"
        else:
            new_cs_status = "FAILED"
    else:
        new_cs_status = "SENT" if resolution == "MARK_SENT" else "FAILED"
    reconcile_update_sql = (
        "UPDATE timetable_change_sets SET status = :new_status, error_detail = :err, updated_at = CURRENT_TIMESTAMP "
        "WHERE id = :id AND institution_id = :institution_id"
        if change_sets_have_tenant_column
        else "UPDATE timetable_change_sets SET status = :new_status, error_detail = :err, updated_at = CURRENT_TIMESTAMP "
        "WHERE id = :id"
    )
    await db.execute(
        text(reconcile_update_sql),
        {
            **params,
            "new_status": new_cs_status,
            "err": operator_note if new_cs_status == "FAILED" else None,
        },
    )
    await db.commit()
    return {
        "change_set_id": cs_id,
        "dispatch_id": dispatch_id,
        "status": new_cs_status,
        "outcome_unknown": False,
        "updated_recipients": updated_recipients,
        "reconciled_at": reconciled_at,
    }


@router.delete("/slot/{entry_id}", response_model=Dict[str, Any])
async def delete_timetable_slot(
    entry_id: int,
    version_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    _admin: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "TIMETABLE_COMMITTEE"])),
):
    """
    Safely deletes a timetable entry and its associated faculty mappings.
    Returns 404 if the entry does not exist.
    """
    from sqlalchemy import select, delete
    from app.models.timetable import TimetableEntry
    from app.models.timetable_entry_faculty import TimetableEntryFaculty
    from app.services.advisory_lock_manager import AdvisoryLockManager
    from app.core.redis_cache import RedisCacheManager

    from app.core.tenant_context import current_institution_id
    tenant_id = db.info.get("institution_id") or current_institution_id()

    try:
        ent_q = select(TimetableEntry).where(TimetableEntry.id == entry_id)
        if type(tenant_id) is int and tenant_id >= 1:
            ent_q = ent_q.where(TimetableEntry.institution_id == tenant_id)
        entry_res = await db.execute(ent_q)
        entry = entry_res.scalar_one_or_none()
    except Exception:
        entry = None

    if entry is None:
        raise HTTPException(status_code=404, detail=f"Slot {entry_id} not found.")

    v_id = entry.timetable_version_id or version_id
    if not v_id:
        v_id = await TimetableService._resolve_version_id(db, None)

    try:
        async with AdvisoryLockManager.acquire_version_lock(db, v_id):
            from app.services.timetable_output_integrity import lock_timetable_output_version
            await lock_timetable_output_version(
                db,
                institution_id=int(entry.institution_id),
                version_id=int(v_id),
            )
            from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
            try:
                await assert_legacy_mutation_supported(db, int(v_id))
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            await db.execute(
                delete(TimetableEntryFaculty).where(TimetableEntryFaculty.timetable_entry_id == entry_id)
            )
            await db.delete(entry)
            await db.commit()
            if v_id:
                await RedisCacheManager.invalidate_version_cache(
                    v_id, institution_id=int(entry.institution_id)
                )
                try:
                    await RedisCacheManager.delete_json(f"cache:timetable:versions:list:{tenant_id or 'default'}")
                except Exception:
                    pass
    except HTTPException:
        await db.rollback()
        raise
    except Exception as ex:
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to delete slot {entry_id}: {ex}")

    return {"success": True, "message": f"Slot {entry_id} deleted successfully."}


@router.get("/entries/{entry_id}/explain", response_model=Dict[str, Any])
@router.get("/entry/{entry_id}/explain", response_model=Dict[str, Any])
async def explain_timetable_cell(
    entry_id: int,
    version_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    """
    On-Demand Lazy Cell Rationale & Constraint Explanation Engine.
    Computes cell-level rationale and constraint explanations on-demand via API
    rather than pre-generating them for all 2,000+ slots.
    """
    from sqlalchemy import select
    from app.models.timetable import TimetableEntry
    from app.models.timetable import TimetableVersion
    from app.models.time_slot import TimeSlot
    from app.models.faculty import Faculty
    from app.models.timetable_entry_faculty import TimetableEntryFaculty

    tenant_id = _current_tenant_id(db)
    selected_version_id = version_id
    if selected_version_id is None:
        selected_version_id = await TimetableService._resolve_version_id(
            db, None, institution_id=tenant_id
        )
    if selected_version_id is None or selected_version_id < 1:
        raise HTTPException(status_code=404, detail="Timetable entry was not found in the requested version")

    version = (await db.execute(select(TimetableVersion).where(
        TimetableVersion.id == selected_version_id,
        TimetableVersion.institution_id == tenant_id,
    ))).scalar_one_or_none()
    if version is None:
        raise HTTPException(status_code=404, detail="Timetable entry was not found in the requested version")

    entry = None
    try:
        from sqlalchemy.orm import selectinload

        res = await db.execute(
            select(TimetableEntry)
            .options(
                selectinload(TimetableEntry.section),
                selectinload(TimetableEntry.subject),
                selectinload(TimetableEntry.room),
            )
            .where(
                TimetableEntry.id == entry_id,
                TimetableEntry.institution_id == tenant_id,
                TimetableEntry.timetable_version_id == selected_version_id,
            )
        )
        entry = res.scalar_one_or_none()
    except Exception:
        entry = None

    # Fallback to search in version timetable entries
    entry_dict = None
    all_tt = await TimetableService.get_version_timetable(
        db, version_id=selected_version_id, section_name="ALL"
    )
    entries_list = all_tt.get("entries", [])
    for e in entries_list:
        if str(e.get("id")) == str(entry_id) or e.get("entry_id") == entry_id:
            entry_dict = e
            break

    # A requested version is part of the entry identity. Never explain a row
    # from another version, and never manufacture a plausible-looking cell
    # when the ID cannot be resolved.
    if entry is not None and int(entry.version_id or 0) != int(selected_version_id):
        entry = None
        entry_dict = None
    if entry is None and entry_dict is None:
        raise HTTPException(status_code=404, detail="Timetable entry was not found in the requested version")

    sec_name = (
        getattr(entry, "raw_section_text", None)
        or (entry.section.name if getattr(entry, "section", None) else None)
        if entry else None
    ) or (entry_dict.get("section") if entry_dict else None)
    sub_code = (
        getattr(entry, "raw_subject_text", None)
        or (entry.subject.code if getattr(entry, "subject", None) else None)
        if entry else None
    ) or (entry_dict.get("subject") if entry_dict else None)
    room_code = (
        getattr(entry, "raw_room_text", None)
        or (entry.room.code if getattr(entry, "room", None) else None)
        if entry else None
    ) or (entry_dict.get("room") if entry_dict else None)
    day = None
    period = None
    faculty_names = []

    if entry and entry.time_slot_id:
        calendar_snapshot = version.period_config_snapshot
        ts_stmt = select(TimeSlot).where(
            TimeSlot.id == entry.time_slot_id,
            TimeSlot.institution_id == tenant_id,
        )
        if isinstance(calendar_snapshot, dict) and calendar_snapshot.get("schema_version") == 2:
            from app.services.wizard_generation_provenance import verify_period_config_snapshot

            if not verify_period_config_snapshot(calendar_snapshot):
                raise HTTPException(status_code=409, detail="Version calendar snapshot is invalid")
            year_id = int(calendar_snapshot.get("academic_year_id") or version.academic_year_id)
            ts_stmt = ts_stmt.where(
                TimeSlot.academic_year_id == year_id,
            )
            ts = (await db.execute(ts_stmt)).scalar_one_or_none()
            shift = str(getattr(ts, "shift_code", None) or "").strip().upper()
            shift_calendars = calendar_snapshot.get("shift_calendars")
            if ts is None or not isinstance(shift_calendars, dict) or shift not in shift_calendars:
                raise HTTPException(status_code=409, detail="Entry time slot is outside the version's saved shift calendars")
            calendar = shift_calendars[shift]
            teaching = calendar.get("teaching_slots") if isinstance(calendar, dict) else None
            snapshot_slot = next((row for row in teaching or [] if (
                isinstance(row, dict)
                and str(row.get("day") or "").strip().upper()[:3] == str(ts.day).strip().upper()[:3]
                and row.get("period") == ts.period
                and str(row.get("start_time") or "")[:5] == (ts.start_time.strftime("%H:%M") if ts.start_time else "")
                and str(row.get("end_time") or "")[:5] == (ts.end_time.strftime("%H:%M") if ts.end_time else "")
            )), None)
            if snapshot_slot is None:
                raise HTTPException(status_code=409, detail="Entry time slot does not match the version's saved shift calendar")
        else:
            if isinstance(calendar_snapshot, dict) and calendar_snapshot:
                ts_stmt = ts_stmt.where(
                    TimeSlot.academic_year_id == int(
                        calendar_snapshot.get("academic_year_id") or version.academic_year_id
                    ),
                    TimeSlot.shift_code == str(calendar_snapshot.get("shift_code") or "").strip().upper(),
                )
            else:
                distinct_shifts = (
                    await db.execute(
                        select(TimeSlot.shift_code)
                        .where(
                            TimeSlot.institution_id == tenant_id,
                            TimeSlot.academic_year_id.is_(None),
                        )
                        .distinct()
                    )
                ).scalars().all()
                non_empty_shifts = {str(s).strip().upper() for s in distinct_shifts if s and str(s).strip()}
                if len(non_empty_shifts) == 1:
                    ts_stmt = ts_stmt.where(
                        TimeSlot.academic_year_id.is_(None),
                        TimeSlot.shift_code == next(iter(non_empty_shifts)),
                    )
                elif "REGULAR" in non_empty_shifts:
                    ts_stmt = ts_stmt.where(
                        TimeSlot.academic_year_id.is_(None),
                        TimeSlot.shift_code == "REGULAR",
                    )
                else:
                    raise HTTPException(
                        status_code=409,
                        detail="Cannot determine the canonical shift calendar for this legacy timetable version.",
                    )
            ts = (await db.execute(ts_stmt)).scalar_one_or_none()
        if ts:
            day = ts.day
            period = ts.period
    elif entry_dict:
        day = str(entry_dict.get("day") or "").upper() or None
        raw_period = entry_dict.get("period")
        period = int(raw_period) if raw_period is not None else None

    if entry:
        fac_join = (await db.execute(
            select(Faculty.name)
            .join(TimetableEntryFaculty, TimetableEntryFaculty.faculty_id == Faculty.id)
            .join(TimetableEntry, TimetableEntry.id == TimetableEntryFaculty.timetable_entry_id)
            .where(
                TimetableEntryFaculty.timetable_entry_id == entry.id,
                TimetableEntryFaculty.institution_id == tenant_id,
                Faculty.institution_id == tenant_id,
                TimetableEntry.institution_id == tenant_id,
                TimetableEntry.timetable_version_id == selected_version_id,
            )
        )).scalars().all()
        faculty_names = list(fac_join)
    elif entry_dict:
        fn = entry_dict.get("faculty")
        if isinstance(fn, list):
            faculty_names = fn
        elif fn:
            faculty_names = [str(fn)]

    sub_code_text = str(sub_code or "")
    is_lab = bool(
        "(P)" in sub_code_text
        or "LAB" in sub_code_text.upper()
        or (entry and getattr(entry, "entry_type", "") == "P")
    )

    # Room Rationale
    room_rationale = {
        "room_code": room_code,
        "room_type": "Laboratory" if is_lab else ("Classroom" if sub_code else None),
        "capacity_fit": None,
        "is_gpu_lab": None,
        "campus_block": None,
        "satisfies_venue_type": None,
        "verification_status": "NOT_EVALUATED",
    }

    # Temporal Rationale
    temporal_rationale = {
        "day": day,
        "period": period,
        "diurnal_alignment": None,
        "lunch_guard_compliant": None,
        "break_window_protected": None,
        "counselling_protected": None,
        "minors_honors_slot": None,
        "verification_status": "NOT_EVALUATED",
    }

    # Faculty Rationale
    faculty_rationale = {
        "instructors": faculty_names,
        "workload_equity_compliant": None,
        "daily_fatigue_within_limit": None,
        "morning_exclusion_verified": None,
        "verification_status": "NOT_EVALUATED",
    }

    # Hard constraints satisfied
    hard_constraints_satisfied = []
    alternative_venues = []

    summary = (
        f"Slot #{entry_id}: {sub_code or 'Unknown subject'} for {sec_name or 'Unknown section'} "
        f"in {room_code or 'Unknown room'} at {day or 'unknown day'} Period {period if period is not None else 'unknown'}. "
        "This endpoint reports stored entry details only; constraint compliance and alternatives were not evaluated."
    )

    return {
        "entry_id": entry_id,
        "version_id": version_id,
        "section": sec_name,
        "subject": sub_code,
        "room": room_code,
        "day": day,
        "period": period,
        "faculty": faculty_names,
        "room_rationale": room_rationale,
        "temporal_rationale": temporal_rationale,
        "faculty_rationale": faculty_rationale,
        "hard_constraints_satisfied": hard_constraints_satisfied,
        "soft_objective_score": None,
        "alternative_venues": alternative_venues,
        "verification_status": "NOT_EVALUATED",
        "explanation": summary
    }

