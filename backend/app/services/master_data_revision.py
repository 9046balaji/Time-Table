"""Optional revision preconditions for administration clients; no new DB columns."""
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select, text

from app.models.department import Department
from app.models.branch import Branch
from app.models.academic_year import AcademicYear
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.subject import Subject
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.combined_cohort import CombinedCohort
from app.models.institutional_slot_lock import InstitutionalSlotLock
from app.models.time_slot import TimeSlot

MODELS = {"departments": Department, "branches": Branch, "academic-years": AcademicYear,
          "faculty": Faculty, "rooms": Room, "subjects": Subject, "sections": Section,
          "combined-cohorts": CombinedCohort, "slot-locks": InstitutionalSlotLock, "time-slots": TimeSlot}


async def guard_master_write(request, db):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and db.get_bind().dialect.name == "postgresql":
        # Master editing is infrequent. Serialize these transactions before any
        # parent/dependent row locks to prevent cross-table lock-order cycles.
        await db.execute(text("SELECT pg_advisory_xact_lock(8611261105)"))


def normalized(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


_PG_INT32_MAX = 2_147_483_647


def _is_pg_int32(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= _PG_INT32_MAX


async def check_master_revision(request, db):
    if request.method not in {"PUT", "POST"} or "application/json" not in request.headers.get("content-type", ""):
        return
    try:
        body = await request.json()
    except (ValueError, TypeError):
        return  # Let FastAPI's JSON parser emit the standard 422 response.
    expected = body.get("expected_updated_at") if isinstance(body, dict) else None
    if expected is None:
        return  # Existing automation clients retain their documented contracts.
    parts = request.url.path.rstrip("/").split("/")
    inst_id = (getattr(db, "info", {}) or {}).get("institution_id")
    has_inst = isinstance(inst_id, int) and not isinstance(inst_id, bool) and inst_id >= 1
    record = None
    if request.method == "PUT" and len(parts) >= 2 and parts[-2] in MODELS and parts[-1].isdigit():
        target_id = int(parts[-1])
        if not _is_pg_int32(target_id):
            return  # Let route/DB validation handle out-of-range identifiers safely.
        model = MODELS[parts[-2]]
        stmt = select(model).where(model.id == target_id)
        if has_inst and hasattr(model, "institution_id"):
            stmt = stmt.where(model.institution_id == inst_id)
        record = (await db.execute(stmt.with_for_update())).scalar_one_or_none()
    elif request.method == "POST" and parts[-1] == "assignments":
        section_id = body.get("section_id")
        subject_id = body.get("subject_id")
        if not (_is_pg_int32(section_id) and _is_pg_int32(subject_id)):
            return  # Let Pydantic validation emit 422 instead of querying Postgres with invalid types/bounds.
        sec_stmt = select(Section).where(Section.id == section_id)
        if has_inst:
            sec_stmt = sec_stmt.where(Section.institution_id == inst_id)
        await db.execute(sec_stmt.with_for_update())
        sub_stmt = select(SectionSubject).where(
            SectionSubject.section_id == section_id,
            SectionSubject.subject_id == subject_id,
        )
        if has_inst:
            sub_stmt = sub_stmt.where(SectionSubject.institution_id == inst_id)
        record = (await db.execute(sub_stmt.with_for_update())).scalar_one_or_none()
    else:
        return
    try:
        matches = record is not None and normalized(expected) == normalized(record.updated_at)
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=422, detail="Invalid expected_updated_at revision.")
    if not matches:
        raise HTTPException(status_code=409, detail="This record changed after you opened it. Reload the latest record and review your changes before saving again.")
