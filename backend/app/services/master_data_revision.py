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


async def check_master_revision(request, db):
    if request.method not in {"PUT", "POST"} or "application/json" not in request.headers.get("content-type", ""):
        return
    body = await request.json()
    expected = body.get("expected_updated_at") if isinstance(body, dict) else None
    if expected is None:
        return  # Existing automation clients retain their documented contracts.
    parts = request.url.path.rstrip("/").split("/")
    record = None
    if request.method == "PUT" and len(parts) >= 2 and parts[-2] in MODELS and parts[-1].isdigit():
        record = await db.get(MODELS[parts[-2]], int(parts[-1]), with_for_update=True)
    elif request.method == "POST" and parts[-1] == "assignments":
        await db.get(Section, body.get("section_id"), with_for_update=True)
        record = (await db.execute(select(SectionSubject).where(
            SectionSubject.section_id == body.get("section_id"),
            SectionSubject.subject_id == body.get("subject_id"),
        ).with_for_update())).scalar_one_or_none()
    else:
        return
    try:
        matches = record is not None and normalized(expected) == normalized(record.updated_at)
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=422, detail="Invalid expected_updated_at revision.")
    if not matches:
        raise HTTPException(status_code=409, detail="This record changed after you opened it. Reload the latest record and review your changes before saving again.")
