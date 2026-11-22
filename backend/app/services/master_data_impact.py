"""Read-only dependency and affected-version preview for master editors."""
from sqlalchemy import select, func
from app.core.exceptions import ResourceNotFoundException
from app.services.master_data_revision import MODELS
from app.models.section_subject import SectionSubject
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.combined_cohort import CombinedCohort
from app.models.section import Section
from app.models.branch import Branch


from typing import Any, Dict


async def master_data_impact(db, entity_type, entity_id):
    models: Dict[str, Any] = {}
    for m in MODELS.values():
        models[str(m.__tablename__)] = m
    models["section_subjects"] = SectionSubject
    model = models.get(entity_type)
    if model is None:
        raise ResourceNotFoundException("Master entity type", entity_type)
    record = await db.get(model, entity_id)
    if record is None:
        raise ResourceNotFoundException(entity_type, entity_id)
    references = []
    for candidate in [*models.values(), TimetableEntry, TimetableVersion, TimetableEntryFaculty]:
        for column in candidate.__table__.columns:
            if any(key.column.table.name == entity_type for key in column.foreign_keys):
                count = (await db.execute(select(func.count()).select_from(candidate).where(column == entity_id))).scalar() or 0
                if count:
                    references.append({"relationship": f"{candidate.__tablename__}.{column.name}", "count": count})
    cohorts = list((await db.execute(select(CombinedCohort))).scalars().all())
    if entity_type == "sections":
        count = sum(record.name in (row.secondary_section_names or []) for row in cohorts)
        if count:
            references.append({"relationship": "combined cohort secondary section", "count": count})
    if entity_type == "subjects":
        count = sum(row.subject_code.upper() == record.code.upper() for row in cohorts)
        if count:
            references.append({"relationship": "combined cohort course", "count": count})
    if entity_type == "rooms":
        count = sum(row.designated_room_id is None and (row.designated_room_code or "").upper() == record.code.upper() for row in cohorts)
        if count:
            references.append({"relationship": "combined cohort venue code", "count": count})
    if entity_type == "faculty":
        teams = (await db.execute(select(SectionSubject.lab_co_faculty_ids))).scalars().all()
        count = sum(str(entity_id) in {str(value) for value in (team or [])} for team in teams)
        if count:
            references.append({"relationship": "curriculum lab co-instructor", "count": count})
    entries = list((await db.execute(select(TimetableEntry))).scalars().all())
    version_ids = set()
    section_ids = set()
    if entity_type == "sections": section_ids = {entity_id}
    elif entity_type == "branches": section_ids = set((await db.execute(select(Section.id).where(Section.branch_id == entity_id))).scalars().all())
    elif entity_type == "academic_years": section_ids = set((await db.execute(select(Section.id).where(Section.academic_year_id == entity_id))).scalars().all())
    elif entity_type == "departments": section_ids = set((await db.execute(select(Section.id).join(Branch, Section.branch_id == Branch.id).where(Branch.dept_id == entity_id))).scalars().all())
    elif entity_type == "section_subjects": section_ids = {record.section_id}
    elif entity_type == "combined_cohorts": section_ids = set((await db.execute(select(Section.id).where(Section.name.in_([record.primary_section_name, *(record.secondary_section_names or [])])))).scalars().all())
    faculty_entry_ids = set()
    if entity_type == "faculty":
        faculty_entry_ids = set((await db.execute(select(TimetableEntryFaculty.timetable_entry_id).where(TimetableEntryFaculty.faculty_id == entity_id))).scalars().all())
    for entry in entries:
        matches = entry.section_id in section_ids
        if entity_type == "subjects": matches = entry.subject_id == entity_id
        elif entity_type == "rooms": matches = entry.room_id == entity_id
        elif entity_type == "time_slots": matches = entry.time_slot_id == entity_id
        elif entity_type == "faculty": matches = entry.id in faculty_entry_ids or str(entity_id) in {str(value) for value in (entry.faculty_ids or [])}
        elif entity_type == "institutional_slot_locks": matches = True  # policy is shared by solver versions
        if matches:
            version_ids.add(entry.timetable_version_id)
    versions = list((await db.execute(select(TimetableVersion).where(TimetableVersion.id.in_(version_ids)).order_by(TimetableVersion.id.desc()))).scalars().all()) if version_ids else []
    return {"references": references, "affected_versions": [{"id": version.id, "label": version.version_label, "is_current": version.is_current} for version in versions], "scope": "Master records are shared across versions. The version selector changes metrics only; it does not isolate master edits."}
