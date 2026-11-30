"""Actionable checks of persisted master records, without seed fallbacks."""
import hashlib
import json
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


def _effective_weekly_cap(member):
    """Return a display-only cap estimate; units/policy are not validated here."""
    cap = getattr(member, "max_hours_per_week", None)
    relief = getattr(member, "relief_hours", None)
    if type(cap) is not int or cap < 1 or cap > 26:
        cap = 15
    if type(relief) is not int or relief < 0:
        relief = 0
    return max(0, cap - relief)


async def master_data_readiness(db):
    inst_id = (getattr(db, "info", {}) or {}).get("institution_id") or current_institution_id()

    async def rows(model):
        stmt = select(model).order_by(model.id)
        if type(inst_id) is int and inst_id > 0 and hasattr(model, "institution_id"):
            stmt = stmt.where(model.institution_id == inst_id)
        elif hasattr(model, "institution_id"):
            # This service is called from tenant-authenticated routes. Never turn
            # a missing tenant context into an unscoped cross-institution read.
            raise RuntimeError("Institution context is required for master-data readiness")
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

    entity_types = {
        "sections": "section", "courses": "course", "faculty": "faculty",
        "venues": "venue", "assignments": "assignment", "institution": "institution",
    }
    source_sensitive = {
        "OVER_QUOTA", "MISSING_INSTRUCTOR", "MISSING_CO_INSTRUCTOR",
        "CATALOG_ASSIGNMENT_DEMAND_MISMATCH", "POTENTIAL_FACULTY_CAP_EXCEEDED",
        "COHORT_MEMBERS", "DUPLICATE_COHORT_MEMBER", "COHORT_REFERENCE", "COHORT_VENUE",
        "EMPTY_CURRICULUM",
    }

    def issue(code, message, tab, entity_id=None, severity="warning", **details):
        entity_type = entity_types.get(tab, "institution")
        if code.startswith("COHORT_") or code == "DUPLICATE_COHORT_MEMBER":
            entity_type = "cohort"
        elif code in {"OVER_QUOTA", "EMPTY_CURRICULUM"}:
            entity_type = "section"
        target = {"tab": tab, "entity_type": entity_type, "entity_id": entity_id}
        for key in ("section_id", "course_id", "field"):
            value = details.pop(f"target_{key}", None)
            if value is not None:
                target[key] = value
        decision_status = details.pop("decision_status", None)
        if decision_status is None:
            decision_status = "UNRESOLVED_SOURCE_APPROVAL_REQUIRED" if code in source_sensitive else (
                "ACTION_REQUIRED" if severity == "error" else "REVIEW_REQUIRED"
            )
        expected_values = details.pop("expected_values", None)
        details.pop("required_lock", None)
        if expected_values is None:
            expected_values = {}
            if code in {"INVALID_LAB_OVERRIDE", "INVALID_SUBJECT_CONSECUTIVE_DEFAULT"}:
                expected_values = {"maximum_consecutive_periods": 2}
        evidence = details.pop("source_evidence", None) or {
            "source": "persisted_master_data", "rule_code": code,
        }
        issues.append({
            "code": code, "message": message, "tab": tab, "entity_id": entity_id,
            "entity_type": entity_type, "target": target, "severity": severity,
            "current_values": details.get("current_values", {}),
            "expected_values": expected_values, "source_evidence": evidence,
            "decision_status": decision_status, **details,
        })

    sections_by_id = {row.id: row for row in sections}
    assignments_by_faculty = {}
    section_names = {}
    course_code_map = {}
    for section in sections:
        section_names.setdefault(str(section.name).strip().casefold(), []).append(section.id)
    for course in subjects:
        course_code_map.setdefault(str(course.code).strip().casefold(), []).append(course.id)
    for key, ids in section_names.items():
        if len(ids) > 1:
            issue("DUPLICATE_SECTION_NAME", f"Section name {key!r} is repeated.", "sections", min(ids), "error", current_values={"name": key}, reference_ids={"sections": sorted(ids)}, proposed_action="Review the duplicate section records and confirm the authoritative section identity.")
    for key, ids in course_code_map.items():
        if len(ids) > 1:
            issue("DUPLICATE_COURSE_CODE", f"Course code {key!r} is repeated.", "courses", min(ids), "error", current_values={"code": key}, reference_ids={"courses": sorted(ids)}, proposed_action="Review the duplicate course records and confirm the authoritative course identity.")
    for course in subjects:
        override = getattr(course, "requires_consecutive", None)
        if override is not None and (type(override) is not int or override < 1 or override > 2):
            issue("INVALID_SUBJECT_CONSECUTIVE_DEFAULT", f"Course {course.code} has a practical consecutive-period default outside the two-period limit.", "courses", course.id, "error", current_values={"requires_consecutive": override}, reference_ids={"subjects": [course.id]}, proposed_action="Review the source value; no automatic correction is proposed.")
    seen_pairs = {}
    for mapping in mappings:
        pair = (mapping.section_id, mapping.subject_id)
        seen_pairs.setdefault(pair, []).append(getattr(mapping, "id", None))
        if mapping.section_id not in sections_by_id:
            issue("ORPHAN_SECTION_ASSIGNMENT", f"Assignment #{getattr(mapping, 'id', '?')} references a missing section.", "assignments", getattr(mapping, "id", None), "error", reference_ids={"section_subjects": [getattr(mapping, "id", None)]}, target_course_id=mapping.subject_id)
        if mapping.subject_id not in courses:
            issue("ORPHAN_COURSE_ASSIGNMENT", f"Assignment #{getattr(mapping, 'id', '?')} references a missing course.", "assignments", getattr(mapping, "id", None), "error", reference_ids={"section_subjects": [getattr(mapping, "id", None)]}, target_section_id=mapping.section_id)

    for section in sections:
        if not section.is_active:
            continue
        curriculum = [row for row in mappings if row.section_id == section.id]
        if not curriculum:
            issue("EMPTY_CURRICULUM", f"{section.name} has no course assignments.", "assignments", section.id, "error")
        total_demand = sum(row.lecture_slots_needed + row.tutorial_slots_needed + row.lab_slots_needed for row in curriculum)
        cap = {2: 36, 3: 45, 4: 39}.get(section.year_level, 48)
        if total_demand > cap:
            issue("OVER_QUOTA", f"{section.name} requires {total_demand} slots against a {cap}-slot weekly limit. Confirm the approved curriculum demand and quota before correction.", "assignments", section.id, "error", current_values={"assigned_slots": total_demand, "weekly_limit": cap, "year_level": section.year_level}, expected_values={"weekly_limit": cap} if section.year_level in (2, 3, 4) else {}, source_evidence={"source": "configured_readiness_rule", "rule_code": "SECTION_WEEKLY_QUOTA", "unit_status": "slot_limit_is_configured_but_source_approval_for_correction_required"}, target_section_id=section.id, reference_ids={"section_subjects": sorted(row.id for row in curriculum if getattr(row, "id", None) is not None)}, proposed_action="Review authoritative curriculum demand and quota; no automatic correction is proposed.")
        for row in curriculum:
            override = getattr(row, "lab_consecutive_override", None)
            if override is not None and (type(override) is not int or override < 1 or override > 2):
                issue("INVALID_LAB_OVERRIDE", f"Assignment #{getattr(row, 'id', '?')} has an invalid practical consecutive-period override.", "assignments", getattr(row, "id", None), "error", current_values={"lab_consecutive_override": override}, target_section_id=row.section_id, target_course_id=row.subject_id, target_field="lab_consecutive_override", reference_ids={"section_subjects": [getattr(row, "id", None)]}, proposed_action="Review the source value; no automatic correction is proposed.")
            if row.subject_id in course_by_id:
                course = course_by_id[row.subject_id]
                catalog = (getattr(course, "lecture_hours", None), getattr(course, "tutorial_hours", None), getattr(course, "lab_hours", None))
                assigned = (row.lecture_slots_needed, row.tutorial_slots_needed, row.lab_slots_needed)
                if all(type(value) is int for value in catalog) and catalog != assigned:
                    issue("CATALOG_ASSIGNMENT_DEMAND_MISMATCH", f"{section.name}, course {course.code}: catalog component counts differ from assignment counts; confirm whether these fields share units.", "assignments", getattr(row, "id", None), "warning", current_values={"catalog": catalog, "assignment": assigned, "unit_status": "UNVERIFIED"}, source_evidence={"source": "persisted_master_data", "rule_code": "CATALOG_ASSIGNMENT_DEMAND_MISMATCH", "compared_fields": ["lecture_hours/tutorial_hours/lab_hours", "lecture_slots_needed/tutorial_slots_needed/lab_slots_needed"], "unit_status": "UNVERIFIED"}, target_section_id=section.id, target_course_id=row.subject_id, reference_ids={"subjects": [course.id], "section_subjects": [getattr(row, "id", None)]}, proposed_action="Review unit semantics and authoritative demand.")
            for label, comp_demand, faculty_id in (
                ("lecture", row.lecture_slots_needed, row.lecture_faculty_id),
                ("tutorial", row.tutorial_slots_needed, row.tutorial_faculty_id),
                ("lab", row.lab_slots_needed, row.lab_lead_faculty_id),
            ):
                course = course_by_id.get(row.subject_id)
                self_directed = course is not None and ConstraintRules.is_self_directed_subject(course.slot_type, course.code)
                if comp_demand and faculty_id not in people and not self_directed:
                    issue("MISSING_INSTRUCTOR", f"{section.name}, course #{row.subject_id}: {label} demand has no valid lead instructor.", "assignments", getattr(row, "id", None), "error", current_values={"component": label, "demand": comp_demand, "faculty_id": faculty_id}, target_section_id=section.id, target_course_id=row.subject_id, target_field=f"{label}_faculty_id", reference_ids={"section_subjects": [getattr(row, "id", None)]}, proposed_action="Assign an approved qualified instructor or record an approved exception.")
                if comp_demand and faculty_id in people:
                    assignments_by_faculty.setdefault(faculty_id, 0)
                    assignments_by_faculty[faculty_id] += comp_demand
            for faculty_id in set(row.lab_co_faculty_ids or []):
                if faculty_id in people:
                    assignments_by_faculty[faculty_id] = assignments_by_faculty.get(faculty_id, 0) + row.lab_slots_needed
            if any(person not in people for person in (row.lab_co_faculty_ids or [])):
                issue("MISSING_CO_INSTRUCTOR", f"{section.name}, course #{row.subject_id}: invalid lab co-instructor reference.", "assignments", getattr(row, "id", None), "error", current_values={"lab_co_faculty_ids": row.lab_co_faculty_ids or []}, target_section_id=section.id, target_course_id=row.subject_id, target_field="lab_co_faculty_ids", reference_ids={"section_subjects": [getattr(row, "id", None)]}, proposed_action="Review and map approved co-instructor references.")
        if section.anchor_room_id is not None:
            room = venues.get(section.anchor_room_id)
            if room is None or not room.is_available or room.capacity < section.strength:
                issue("ANCHOR_VENUE", f"{section.name} has a missing, unavailable or undersized anchor venue.", "sections", section.id, "error", current_values={"anchor_room_id": section.anchor_room_id, "section_strength": section.strength, "room_available": getattr(room, "is_available", None), "room_capacity": getattr(room, "capacity", None)}, reference_ids={"rooms": [room.id] if room else []}, proposed_action="Review the anchor venue reference, availability, and capacity.")

    for pair, ids in seen_pairs.items():
        if len(ids) > 1:
            issue("DUPLICATE_ASSIGNMENT", f"Section #{pair[0]} has duplicate assignments for course #{pair[1]}.", "assignments", next((item for item in ids if item is not None), None), "error", target_section_id=pair[0], target_course_id=pair[1], reference_ids={"section_subjects": sorted(item for item in ids if item is not None)})
    for member in faculty:
        assigned = assignments_by_faculty.get(member.id, 0)
        cap = _effective_weekly_cap(member)
        if assigned > cap:
            issue("POTENTIAL_FACULTY_CAP_EXCEEDED", f"{member.name} has {assigned} mapped curriculum periods versus {cap} effective configured hours; conversion is unverified, so treat this only as a review signal.", "faculty", member.id, "warning", current_values={"assigned_curriculum_periods": assigned, "effective_weekly_cap_hours": cap, "configured_weekly_cap_hours": member.max_hours_per_week, "relief_hours": member.relief_hours, "workload_unit_status": "UNVERIFIED_PERIOD_TO_HOUR_CONVERSION", "comparison_status": "POTENTIAL_ONLY_UNVERIFIED_UNITS"}, reference_ids={"faculty": [member.id]}, proposed_action="Review workload units and relief policy before treating this as a cap violation.")

    for cohort in cohorts:
        if not cohort.is_active:
            continue
        if not cohort.secondary_section_names:
            issue("COHORT_MEMBERS", f"{cohort.code} has no secondary section. Review its membership or deactivate it.", "institution", cohort.id, "error", current_values={"primary_section_name": cohort.primary_section_name, "secondary_section_names": cohort.secondary_section_names or []}, proposed_action="Review approved combined-cohort membership.")
        members = [cohort.primary_section_name, *(cohort.secondary_section_names or [])]
        if len(set(members)) != len(members):
            issue("DUPLICATE_COHORT_MEMBER", f"{cohort.code} repeats a section in its membership.", "institution", cohort.id, "error", current_values={"members": members}, reference_ids={"cohorts": [cohort.id]})
        if any(name not in names or not names[name].is_active for name in members) or cohort.subject_code.upper() not in course_codes:
            issue("COHORT_REFERENCE", f"{cohort.code} has a missing section or course reference.", "institution", cohort.id, "error", current_values={"members": members, "subject_code": cohort.subject_code}, reference_ids={"cohorts": [cohort.id]}, proposed_action="Review cohort references against the approved section and course records.")
        enrollment = sum(names[name].strength for name in set(members) if name in names)
        room = venues.get(cohort.designated_room_id) if cohort.designated_room_id is not None else venues_by_code.get(str(cohort.designated_room_code or "").strip().upper())
        required_capacity = max(enrollment, cohort.room_capacity_needed)
        if room is None or not room.is_available or room.capacity < required_capacity:
            issue("COHORT_VENUE", f"{cohort.code} needs an available venue for at least {required_capacity} students.", "institution", cohort.id, "error", current_values={"required_capacity": required_capacity, "room_capacity": getattr(room, "capacity", None)}, reference_ids={"cohorts": [cohort.id], "rooms": [room.id] if room else []}, proposed_action="Review cohort membership and designated venue.")

    active = {(row.lock_type.upper(), row.day.upper(), row.period, row.target_year_level) for row in locks if row.is_active}
    for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT"):
        for period in ((1, 2, 6, 7, 8) if day == "SAT" else (1, 2)):
            if not any((kind, day, period, 4) in active for kind in ("SELF_LEARNING", "SL_EL")):
                issue("MISSING_PROTECTION", f"Year 4 {day} P{period} Self-Learning / Experiential Learning protection is missing.", "institution", severity="error", current_values={"lock_exists": False}, expected_values={"lock_type": "SELF_LEARNING or SL_EL", "day": day, "period": period, "target_year_level": 4}, required_lock={"lock_type": "SELF_LEARNING or SL_EL", "day": day, "period": period, "target_year_level": 4})
    if ("COUNSELLING", "WED", 5, None) not in active:
        issue("MISSING_PROTECTION", "Universal Wednesday P5 counselling protection is missing.", "institution", severity="error", current_values={"lock_exists": False}, expected_values={"lock_type": "COUNSELLING", "day": "WED", "period": 5, "target_year_level": None}, required_lock={"lock_type": "COUNSELLING", "day": "WED", "period": 5, "target_year_level": None})
    for day in ("WED", "THU"):
        for period in (7, 8):
            if not any(kind == "MINORS_HONORS" and lock_day == day and lock_period == period for kind, lock_day, lock_period, _year in active):
                issue("MISSING_PROTECTION", f"{day} P{period} Minors/Honors protection is missing.", "institution", severity="error", current_values={"lock_exists": False}, expected_values={"lock_type": "MINORS_HONORS", "day": day, "period": period}, required_lock={"lock_type": "MINORS_HONORS", "day": day, "period": period})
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


async def master_data_reconciliation_preview(db):
    """Create deterministic, read-only issue proposals requiring human review."""
    report = await master_data_readiness(db)
    proposals = [
        {
            "issue_code": item["code"], "entity_id": item.get("entity_id"),
            "entity_type": item["entity_type"], "target": item["target"],
            "tab": item["tab"], "current_values": item.get("current_values", {}),
            "expected_values": item.get("expected_values", {}),
            "source_evidence": item.get("source_evidence", {}),
            "reference_ids": item.get("reference_ids", {}),
            "proposed_action": item.get("proposed_action", "Review source data and decide manually."),
            "decision_status": item["decision_status"],
        }
        for item in report["issues"]
    ]
    encoded = json.dumps(proposals, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return {"status": "READ_ONLY_REVIEW_REQUIRED", "manifest_version": 1, "preview_id": hashlib.sha256(encoded).hexdigest(), "proposals": proposals, "unresolved_count": len(proposals), "counts": report["counts"]}
