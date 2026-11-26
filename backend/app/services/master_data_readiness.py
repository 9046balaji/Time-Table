"""Actionable checks of persisted master records, without seed fallbacks."""
from sqlalchemy import select
from app.core.tenant_context import current_institution_id
from app.models.section import Section
from app.models.subject import Subject
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section_subject import SectionSubject
from app.models.combined_cohort import CombinedCohort
from app.models.institutional_slot_lock import InstitutionalSlotLock
from solver.constraints import ConstraintRules


async def master_data_readiness(db):
    inst_id = (getattr(db, "info", {}) or {}).get("institution_id") or current_institution_id()

    async def rows(model):
        stmt = select(model).order_by(model.id)
        if type(inst_id) is int and inst_id > 0 and hasattr(model, "institution_id"):
            stmt = stmt.where(model.institution_id == inst_id)
        return list((await db.execute(stmt)).scalars().all())

    sections, subjects, faculty, rooms_list, mappings, cohorts, locks = [
        await rows(model)
        for model in (Section, Subject, Faculty, Room, SectionSubject, CombinedCohort, InstitutionalSlotLock)
    ]
    people = {row.id for row in faculty}
    courses = {row.id for row in subjects}
    course_by_id = {row.id: row for row in subjects}
    course_codes = {row.code.upper() for row in subjects}
    venues = {row.id: row for row in rooms_list}
    venues_by_code = {str(row.code or "").strip().upper(): row for row in rooms_list}
    names = {row.name: row for row in sections}
    issues = []

    def issue(code, message, tab, entity_id=None, severity="warning"):
        issues.append({"code": code, "message": message, "tab": tab, "entity_id": entity_id, "severity": severity})

    for section in sections:
        if not section.is_active:
            continue
        curriculum = [row for row in mappings if row.section_id == section.id]
        if not curriculum:
            issue("EMPTY_CURRICULUM", f"{section.name} has no course assignments.", "assignments", section.id, "error")
        total_demand = sum(row.lecture_slots_needed + row.tutorial_slots_needed + row.lab_slots_needed for row in curriculum)
        cap = {2: 36, 3: 45, 4: 39}.get(section.year_level, 48)
        if total_demand > cap:
            issue("OVER_QUOTA", f"{section.name} requires {total_demand} slots against a {cap}-slot weekly limit. Reduce curriculum demand; instructor corrections remain available.", "assignments", section.id, "error")
        for row in curriculum:
            if row.subject_id not in courses:
                issue("MISSING_COURSE", f"{section.name} has an assignment referencing missing course #{row.subject_id}.", "assignments", section.id, "error")
            for label, comp_demand, faculty_id in (
                ("lecture", row.lecture_slots_needed, row.lecture_faculty_id),
                ("tutorial", row.tutorial_slots_needed, row.tutorial_faculty_id),
                ("lab", row.lab_slots_needed, row.lab_lead_faculty_id),
            ):
                course = course_by_id.get(row.subject_id)
                self_directed = course is not None and ConstraintRules.is_self_directed_subject(course.slot_type, course.code)
                if comp_demand and faculty_id not in people and not self_directed:
                    issue("MISSING_INSTRUCTOR", f"{section.name}, course #{row.subject_id}: {label} demand has no valid lead instructor.", "assignments", section.id, "error")
            if any(person not in people for person in (row.lab_co_faculty_ids or [])):
                issue("MISSING_CO_INSTRUCTOR", f"{section.name}, course #{row.subject_id}: invalid lab co-instructor reference.", "assignments", section.id, "error")
        if section.anchor_room_id is not None:
            room = venues.get(section.anchor_room_id)
            if room is None or not room.is_available or room.capacity < section.strength:
                issue("ANCHOR_VENUE", f"{section.name} has a missing, unavailable or undersized anchor venue.", "sections", section.id, "error")

    for cohort in cohorts:
        if not cohort.is_active:
            continue
        if not cohort.secondary_section_names:
            issue("COHORT_MEMBERS", f"{cohort.code} has no secondary section. Review its membership or deactivate it.", "institution", cohort.id, "error")
        members = [cohort.primary_section_name, *(cohort.secondary_section_names or [])]
        if any(name not in names or not names[name].is_active for name in members) or cohort.subject_code.upper() not in course_codes:
            issue("COHORT_REFERENCE", f"{cohort.code} has a missing section or course reference.", "institution", cohort.id, "error")
        enrollment = sum(names[name].strength for name in set(members) if name in names)
        room = venues.get(cohort.designated_room_id) if cohort.designated_room_id is not None else venues_by_code.get(str(cohort.designated_room_code or "").strip().upper())
        if room is None or not room.is_available or room.capacity < max(enrollment, cohort.room_capacity_needed):
            issue("COHORT_VENUE", f"{cohort.code} needs an available venue for at least {max(enrollment, cohort.room_capacity_needed)} students.", "institution", cohort.id, "error")

    active = {(row.lock_type.upper(), row.day.upper(), row.period, row.target_year_level) for row in locks if row.is_active}
    for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT"):
        for period in ((1, 2, 6, 7, 8) if day == "SAT" else (1, 2)):
            if not any((kind, day, period, 4) in active for kind in ("SELF_LEARNING", "SL_EL")):
                issue("MISSING_PROTECTION", f"Year 4 {day} P{period} Self-Learning / Experiential Learning protection is missing.", "institution", severity="error")
    if ("COUNSELLING", "WED", 5, None) not in active:
        issue("MISSING_PROTECTION", "Universal Wednesday P5 counselling protection is missing.", "institution", severity="error")
    for day in ("WED", "THU"):
        for period in (7, 8):
            if not any(kind == "MINORS_HONORS" and lock_day == day and lock_period == period for kind, lock_day, lock_period, _year in active):
                issue("MISSING_PROTECTION", f"{day} P{period} Minors/Honors protection is missing.", "institution", severity="error")
    return {
        "counts": {
            "sections": len(sections),
            "courses": len(subjects),
            "faculty": len(faculty),
            "venues": len(rooms_list),
            "assignments": len(mappings),
        },
        "issues": issues,
    }
