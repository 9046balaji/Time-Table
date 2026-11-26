"""Read-only dependency and affected-version preview for master editors."""
from typing import Any, Dict
from sqlalchemy import select, func
from app.core.exceptions import ResourceNotFoundException
from app.core.tenant_context import current_institution_id
from app.services.master_data_revision import MODELS
from app.models.section_subject import SectionSubject
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.combined_cohort import CombinedCohort
from app.models.section import Section
from app.models.branch import Branch


async def master_data_impact(db, entity_type, entity_id):
    inst_id = (getattr(db, "info", {}) or {}).get("institution_id") or current_institution_id()
    has_inst = type(inst_id) is int and inst_id > 0

    def _scope(stmt, cls):
        if has_inst and hasattr(cls, "institution_id"):
            return stmt.where(cls.institution_id == inst_id)
        return stmt

    models: Dict[str, Any] = {}
    for m in MODELS.values():
        models[str(m.__tablename__)] = m
    models["section_subjects"] = SectionSubject
    model = models.get(entity_type)
    if model is None:
        raise ResourceNotFoundException("Master entity type", entity_type)

    rec_stmt = _scope(select(model).where(model.id == entity_id), model)
    record = (await db.execute(rec_stmt)).scalar_one_or_none()
    if record is None:
        raise ResourceNotFoundException(entity_type, entity_id)

    references = []
    for candidate in [*models.values(), TimetableEntry, TimetableVersion, TimetableEntryFaculty]:
        for column in candidate.__table__.columns:
            if any(key.column.table.name == entity_type for key in column.foreign_keys):
                cnt_stmt = _scope(select(func.count()).select_from(candidate).where(column == entity_id), candidate)
                count = (await db.execute(cnt_stmt)).scalar() or 0
                if count:
                    references.append({"relationship": f"{candidate.__tablename__}.{column.name}", "count": count})

    cohorts = list((await db.execute(_scope(select(CombinedCohort), CombinedCohort))).scalars().all())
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
        teams = (await db.execute(_scope(select(SectionSubject.lab_co_faculty_ids), SectionSubject))).scalars().all()
        count = sum(str(entity_id) in {str(value) for value in (team or [])} for team in teams)
        if count:
            references.append({"relationship": "curriculum lab co-instructor", "count": count})

    version_ids: set[int] = set()
    if entity_type in {"sections", "branches", "academic_years", "departments", "section_subjects", "combined_cohorts"}:
        section_ids = set()
        if entity_type == "sections":
            section_ids = {entity_id}
        elif entity_type == "branches":
            section_ids = set((await db.execute(_scope(select(Section.id).where(Section.branch_id == entity_id), Section))).scalars().all())
        elif entity_type == "academic_years":
            section_ids = set((await db.execute(_scope(select(Section.id).where(Section.academic_year_id == entity_id), Section))).scalars().all())
        elif entity_type == "departments":
            section_ids = set((await db.execute(_scope(select(Section.id).join(Branch, Section.branch_id == Branch.id).where(Branch.dept_id == entity_id), Section))).scalars().all())
        elif entity_type == "section_subjects":
            section_ids = {record.section_id}
        elif entity_type == "combined_cohorts":
            section_ids = set((await db.execute(_scope(select(Section.id).where(Section.name.in_([record.primary_section_name, *(record.secondary_section_names or [])])), Section))).scalars().all())
        if section_ids:
            v_stmt = _scope(select(TimetableEntry.timetable_version_id).where(TimetableEntry.section_id.in_(section_ids)).distinct(), TimetableEntry)
            if entity_type == "section_subjects":
                v_stmt = v_stmt.where(TimetableEntry.subject_id == record.subject_id)
            version_ids.update((await db.execute(v_stmt)).scalars().all())
    elif entity_type == "subjects":
        version_ids.update((await db.execute(_scope(select(TimetableEntry.timetable_version_id).where(TimetableEntry.subject_id == entity_id).distinct(), TimetableEntry))).scalars().all())
    elif entity_type == "rooms":
        version_ids.update((await db.execute(_scope(select(TimetableEntry.timetable_version_id).where(TimetableEntry.room_id == entity_id).distinct(), TimetableEntry))).scalars().all())
    elif entity_type == "time_slots":
        version_ids.update((await db.execute(_scope(select(TimetableEntry.timetable_version_id).where(TimetableEntry.time_slot_id == entity_id).distinct(), TimetableEntry))).scalars().all())
    elif entity_type == "faculty":
        tef_vids = (await db.execute(
            _scope(
                select(TimetableEntry.timetable_version_id)
                .join(TimetableEntryFaculty, TimetableEntryFaculty.timetable_entry_id == TimetableEntry.id)
                .where(TimetableEntryFaculty.faculty_id == entity_id)
                .distinct(),
                TimetableEntry,
            )
        )).scalars().all()
        version_ids.update(tef_vids)
        legacy_rows = (await db.execute(_scope(select(TimetableEntry.timetable_version_id, TimetableEntry.faculty_ids).where(TimetableEntry.faculty_ids.is_not(None)), TimetableEntry))).all()
        for vid, fac_ids in legacy_rows:
            if isinstance(fac_ids, list) and str(entity_id) in {str(v) for v in fac_ids}:
                version_ids.add(vid)
    elif entity_type == "institutional_slot_locks":
        version_ids.update((await db.execute(_scope(select(TimetableVersion.id), TimetableVersion))).scalars().all())

    versions = list((await db.execute(_scope(select(TimetableVersion).where(TimetableVersion.id.in_(version_ids)).order_by(TimetableVersion.id.desc()), TimetableVersion))).scalars().all()) if version_ids else []
    return {
        "references": references,
        "affected_versions": [{"id": version.id, "label": version.version_label, "is_current": version.is_current} for version in versions],
        "scope": "Master records are shared across versions. The version selector changes metrics only; it does not isolate master edits.",
    }
