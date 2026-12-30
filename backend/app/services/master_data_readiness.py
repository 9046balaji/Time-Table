"""Actionable checks of persisted master records, without seed fallbacks."""
import hashlib
import json
from collections import defaultdict
from typing import Any
from sqlalchemy import and_, select
from app.core.tenant_context import current_institution_id
from app.models.academic_policy import AcademicPolicyEvent, AcademicPolicyVersion
from app.models.section import Section
from app.models.subject import Subject
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section_subject import SectionSubject
from app.models.combined_cohort import CombinedCohort
from app.models.institutional_slot_lock import InstitutionalSlotLock
from app.services.assignment_demand_validation import invalid_assignment_demand_components
from app.services.academic_policy_service import AcademicPolicyService, policy_approval_provenance_status
from solver.constraints import ConstraintRules


def _effective_weekly_cap(member):
    """Return a cap estimate only when both persisted inputs are valid."""
    cap = getattr(member, "max_hours_per_week", None)
    relief = getattr(member, "relief_hours", None)
    if type(cap) is not int or not 1 <= cap <= 60:
        return None
    if type(relief) is not int or not 0 <= relief <= 20:
        return None
    return max(0, cap - relief)


def _weekly_quota_scope_applies(scope, section) -> bool:
    if not isinstance(scope, dict):
        return False
    section_ids = scope.get("section_ids", [])
    years = scope.get("cohort_years", [])
    if not isinstance(section_ids, list) or not isinstance(years, list):
        return False
    try:
        scoped_sections = {int(value) for value in section_ids}
        scoped_years = {int(value) for value in years}
    except (TypeError, ValueError):
        return False
    if scoped_sections and section.id not in scoped_sections:
        return False
    if scoped_years and section.year_level not in scoped_years:
        return False
    # Readiness cannot safely infer these dimensions from display labels.
    if scope.get("program_codes") or scope.get("components"):
        return False
    return True


async def _readiness_policy_heads(db, institution_id, academic_year_ids) -> list[dict[str, Any]]:
    """Load integrity-checked quota and Library policy heads for readiness.

    Seed-placeholder values may be displayed as configured comparisons, but
    their provenance is retained and they are never promoted to solver policy.
    """
    if not academic_year_ids:
        return []
    result = await db.execute(
        select(AcademicPolicyVersion, AcademicPolicyEvent)
        .outerjoin(
            AcademicPolicyEvent,
            and_(
                AcademicPolicyEvent.institution_id == AcademicPolicyVersion.institution_id,
                AcademicPolicyEvent.policy_version_id == AcademicPolicyVersion.id,
            ),
        )
        .where(
            AcademicPolicyVersion.institution_id == institution_id,
            AcademicPolicyVersion.academic_year_id.in_(academic_year_ids),
            AcademicPolicyVersion.topic.in_(("WEEKLY_QUOTAS", "LIBRARY")),
        )
        .order_by(
            AcademicPolicyVersion.academic_year_id,
            AcademicPolicyVersion.scope_key,
            AcademicPolicyVersion.revision,
            AcademicPolicyEvent.sequence,
        )
    )
    histories = defaultdict(list)
    versions = {}
    for version, event in result.all():
        versions[version.id] = version
        if event is not None:
            histories[version.id].append(event)

    latest_by_scope = {}
    for version in versions.values():
        key = (version.academic_year_id, version.topic, version.scope_key)
        previous = latest_by_scope.get(key)
        if previous is None or version.revision > previous.revision:
            latest_by_scope[key] = version

    verifier = AcademicPolicyService(db, {"institution_id": institution_id, "sub": "readiness"})
    heads: list[dict[str, Any]] = []
    for version in latest_by_scope.values():
        history = histories.get(version.id, [])
        try:
            verifier._verify_history(version, history)
            integrity_status = "VALID"
            provenance_status = policy_approval_provenance_status(version, history)
            decision_status = history[-1].action if history else "MISSING_HISTORY"
        except Exception:
            integrity_status = "INVALID"
            provenance_status = "INVALID_POLICY_HISTORY"
            decision_status = "INVALID_POLICY_HISTORY"
        params = version.parameters if isinstance(version.parameters, dict) else {}
        values_key = "periods_by_section" if version.topic == "WEEKLY_QUOTAS" else "required_periods_by_section"
        values = params.get(values_key)
        if not isinstance(values, dict):
            values = {}
        heads.append({
            "version": version,
            "scope": version.scope,
            "values": values,
            "history_status": decision_status,
            "integrity_status": integrity_status,
            "provenance_status": provenance_status,
        })
    return heads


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

    sections, subjects, faculty, rooms_list, mappings, cohorts, _locks = [
        await rows(model)
        for model in (Section, Subject, Faculty, Room, SectionSubject, CombinedCohort, InstitutionalSlotLock)
    ]
    from app.services.config_package_service import load_faculty_exempt_activity_codes
    faculty_exempt_codes = await load_faculty_exempt_activity_codes(db, inst_id)
    readiness_policy_heads = await _readiness_policy_heads(
        db,
        inst_id,
        {section.academic_year_id for section in sections if getattr(section, "academic_year_id", None) is not None},
    )
    weekly_quota_heads = [head for head in readiness_policy_heads if head["version"].topic == "WEEKLY_QUOTAS"]
    library_policy_heads = [head for head in readiness_policy_heads if head["version"].topic == "LIBRARY"]
    year4_sl_policy_heads = [head for head in readiness_policy_heads if head["version"].topic == "YEAR4_SL"]
    people = {row.id for row in faculty}
    courses = {row.id for row in subjects}
    course_by_id = {row.id: row for row in subjects}
    course_code_map = {}
    for course in subjects:
        course_code_map.setdefault(str(course.code or "").strip().casefold(), []).append(course)
    venues = {row.id: row for row in rooms_list}
    venues_by_code = {}
    for room in rooms_list:
        venues_by_code.setdefault(str(room.code or "").strip().casefold(), []).append(room)
    names = {}
    for section in sections:
        names.setdefault(str(section.name or "").strip().casefold(), []).append(section)
    issues = []

    entity_types = {
        "sections": "section", "courses": "course", "faculty": "faculty",
        "venues": "venue", "assignments": "assignment", "institution": "institution",
    }
    source_sensitive = {
        "OVER_QUOTA", "UNDER_QUOTA", "MISSING_INSTRUCTOR", "MISSING_CO_INSTRUCTOR",
        "CATALOG_ASSIGNMENT_DEMAND_MISMATCH", "POTENTIAL_FACULTY_CAP_EXCEEDED",
        "COHORT_MEMBERS", "DUPLICATE_COHORT_MEMBER", "COHORT_REFERENCE", "COHORT_VENUE",
        "AMBIGUOUS_COHORT_SECTION_REFERENCE", "AMBIGUOUS_COHORT_COURSE_REFERENCE",
        "AMBIGUOUS_COHORT_ROOM_REFERENCE", "INVALID_ASSIGNMENT_DEMAND", "EMPTY_CURRICULUM",
        "WEEKLY_QUOTA_SOURCE_UNVERIFIED", "WEEKLY_QUOTA_UNCONFIGURED",
        "WEEKLY_QUOTA_AMBIGUOUS", "INVALID_WEEKLY_QUOTA", "QUOTA_COMPARISON_UNVERIFIED",
    }

    def issue(code, message, tab, entity_id=None, severity="warning", **details):
        entity_type = entity_types.get(tab, "institution")
        is_cohort_issue = code.startswith(("COHORT_", "AMBIGUOUS_COHORT_")) or code == "DUPLICATE_COHORT_MEMBER"
        if is_cohort_issue:
            entity_type = "cohort"
        elif code in {"OVER_QUOTA", "EMPTY_CURRICULUM"}:
            entity_type = "section"
        target = {
            "tab": tab,
            "entity_type": "combined_cohort" if is_cohort_issue else entity_type,
            "entity_id": entity_id,
        }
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

    for head in weekly_quota_heads:
        if head["integrity_status"] != "VALID" or head["history_status"] != "APPROVED" or head["provenance_status"] == "AUTOMATED_SEED_PLACEHOLDERS_REQUIRE_OWNER_VERIFICATION":
            version = head["version"]
            issue(
                "WEEKLY_QUOTA_SOURCE_UNVERIFIED",
                "Stored weekly quotas are shown for comparison, but their approval source is not verified.",
                "assignments", severity="warning",
                current_values={
                    "academic_year_id": version.academic_year_id,
                    "policy_version_id": version.id,
                    "workflow_status": head["history_status"],
                    "integrity_status": head["integrity_status"],
                    "provenance_status": head["provenance_status"],
                },
                source_evidence={
                    "source": "persisted_academic_policy",
                    "rule_code": "WEEKLY_QUOTA_SOURCE_UNVERIFIED",
                    "policy_version_id": version.id,
                    "approval_provenance_status": head["provenance_status"],
                },
                reference_ids={"sections": sorted(
                    section.id for section in sections
                    if section.academic_year_id == version.academic_year_id
                    and str(section.id) in head["values"]
                    and _weekly_quota_scope_applies(head["scope"], section)
                )},
                proposed_action="Verify the stored quota source before treating the comparison as approved policy.",
            )

    sections_by_id = {row.id: row for row in sections}
    assignments_by_faculty = {}
    section_names = {}
    course_ids_by_code = {}
    for section in sections:
        section_names.setdefault(str(section.name or "").strip().casefold(), []).append(section.id)
    for course in subjects:
        course_ids_by_code.setdefault(str(course.code).strip().casefold(), []).append(course.id)
    for key, ids in section_names.items():
        if len(ids) > 1:
            issue("DUPLICATE_SECTION_NAME", f"Section name {key!r} is repeated.", "sections", min(ids), "error", current_values={"name": key}, reference_ids={"sections": sorted(ids)}, proposed_action="Review the duplicate section records and confirm the authoritative section identity.")
    for key, matching_rooms in venues_by_code.items():
        if key and len(matching_rooms) > 1:
            issue("DUPLICATE_ROOM_CODE", f"Room code {key!r} is repeated.", "venues", min(room.id for room in matching_rooms), "error", current_values={"code": key}, reference_ids={"rooms": sorted(room.id for room in matching_rooms)}, proposed_action="Review duplicate room codes before using code-based references.")
    for key, ids in course_ids_by_code.items():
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
        invalid_demand = invalid_assignment_demand_components(mapping)
        if invalid_demand:
            issue(
                "INVALID_ASSIGNMENT_DEMAND",
                f"Assignment #{getattr(mapping, 'id', '?')} has slot demand outside the supported 0–48 range.",
                "assignments", getattr(mapping, "id", None), "error",
                current_values={"invalid_components": invalid_demand},
                expected_values={"component_slot_demand": "integer from 0 through 48"},
                target_section_id=mapping.section_id,
                target_course_id=mapping.subject_id,
                target_field=next(iter(invalid_demand)),
                reference_ids={"section_subjects": [getattr(mapping, "id", None)]},
                proposed_action="Review and correct the persisted demand against the approved curriculum.",
            )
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
        course_demand = 0
        library_rows_as_empty = 0
        library_rows_counted = 0
        year4_slel_source_demand = 0
        applicable_library_policies = [
            head for head in library_policy_heads
            if head["version"].academic_year_id == getattr(section, "academic_year_id", None)
            and _weekly_quota_scope_applies(head["scope"], section)
            and str(section.id) in head["values"]
        ]
        verified_library_policy = (
            applicable_library_policies[0]
            if len(applicable_library_policies) == 1
            and applicable_library_policies[0]["integrity_status"] == "VALID"
            and applicable_library_policies[0]["history_status"] == "APPROVED"
            and applicable_library_policies[0]["provenance_status"] != "AUTOMATED_SEED_PLACEHOLDERS_REQUIRE_OWNER_VERIFICATION"
            else None
        )
        library_required_periods = (
            verified_library_policy["values"][str(section.id)]
            if verified_library_policy is not None else None
        )
        library_is_empty_by_policy = type(library_required_periods) is int and library_required_periods == 0
        applicable_year4_sl = [
            head for head in year4_sl_policy_heads
            if head["version"].academic_year_id == getattr(section, "academic_year_id", None)
            and _weekly_quota_scope_applies(head["scope"], section)
        ]
        year4_sl_head = applicable_year4_sl[0] if len(applicable_year4_sl) == 1 else None
        year4_sl_params = getattr(year4_sl_head["version"], "parameters", None) if year4_sl_head is not None else None
        year4_sl_explicit_applicable = (
            year4_sl_params.get("applicable")
            if isinstance(year4_sl_params, dict) and "applicable" in year4_sl_params
            else None
        )
        for row in curriculum:
            invalid_components = invalid_assignment_demand_components(row)
            row_demand = sum(
                getattr(row, field)
                for field in ("lecture_slots_needed", "tutorial_slots_needed", "lab_slots_needed")
                if field not in invalid_components
            )
            course = course_by_id.get(row.subject_id)
            if course is not None and ConstraintRules.is_library_subject(
                course.code, course.slot_type, course.full_name
            ):
                # Exclude Library demand only when one verified applicable
                # policy explicitly requires zero periods for this section.
                if library_is_empty_by_policy:
                    library_rows_as_empty += row_demand
                    continue
                library_rows_counted += row_demand
            if section.year_level == 4 and course is not None and ConstraintRules.is_sl_subject(
                course.code, course.slot_type, course.full_name
            ):
                year4_slel_source_demand += row_demand
                if year4_sl_explicit_applicable is True or (year4_sl_explicit_applicable is None):
                    continue
            course_demand += row_demand
        if section.year_level == 4 and year4_sl_explicit_applicable is True:
            slots_cfg = year4_sl_params.get("allowed_slots") if isinstance(year4_sl_params, dict) else None
            year4_sl_periods = len(slots_cfg) if isinstance(slots_cfg, list) and slots_cfg else 12
        elif section.year_level == 4 and year4_sl_explicit_applicable is None and year4_slel_source_demand > 0:
            year4_sl_periods = 12
        else:
            year4_sl_periods = 0
        total_demand = course_demand + year4_sl_periods
        quota_candidates = []
        for head in weekly_quota_heads:
            version = head["version"]
            if version.academic_year_id != getattr(section, "academic_year_id", None):
                continue
            if not _weekly_quota_scope_applies(head["scope"], section):
                continue
            key = str(section.id)
            if key in head["values"]:
                quota_candidates.append(head)
        if not quota_candidates:
            if getattr(section, "academic_year_id", None) is not None:
                issue(
                    "WEEKLY_QUOTA_UNCONFIGURED",
                    f"{section.name} has {total_demand} configured L/T/P periods, but no scoped weekly quota is stored.",
                    "assignments", section.id, "error",
                    current_values={
                        "assigned_slots": total_demand,
                        "course_ltp_slots": course_demand,
                        "library_rows_treated_as_empty": library_rows_as_empty,
                        "year4_sl_slots": year4_sl_periods,
                        "year4_slel_source_slots_replaced": year4_slel_source_demand,
                        "academic_year_id": section.academic_year_id,
                    },
                    source_evidence={"source": "section_subject_ltp", "rule_code": "WEEKLY_QUOTA_UNCONFIGURED"},
                    target_section_id=section.id,
                    reference_ids={"section_subjects": sorted(row.id for row in curriculum if getattr(row, "id", None) is not None)},
                    proposed_action="Review and record a scoped weekly quota; readiness will not infer a year-level limit.",
                )
        elif len(quota_candidates) > 1:
            issue(
                "WEEKLY_QUOTA_AMBIGUOUS",
                f"{section.name} has multiple scoped weekly quota records; readiness cannot choose between them.",
                "assignments", section.id, "warning",
                current_values={
                    "assigned_slots": total_demand,
                    "course_ltp_slots": course_demand,
                    "library_rows_treated_as_empty": library_rows_as_empty,
                    "year4_sl_slots": year4_sl_periods,
                    "year4_slel_source_slots_replaced": year4_slel_source_demand,
                    "policy_version_ids": [head["version"].id for head in quota_candidates],
                },
                target_section_id=section.id,
                proposed_action="Review the overlapping weekly quota scopes.",
            )
        else:
            head = quota_candidates[0]
            raw_quota = head["values"][str(section.id)]
            if type(raw_quota) is not int or raw_quota < 0:
                issue(
                    "INVALID_WEEKLY_QUOTA",
                    f"{section.name} has an invalid persisted weekly quota value.",
                    "assignments", section.id, "error",
                    current_values={
                        "assigned_slots": total_demand,
                        "course_ltp_slots": course_demand,
                        "library_rows_treated_as_empty": library_rows_as_empty,
                        "year4_sl_slots": year4_sl_periods,
                        "year4_slel_source_slots_replaced": year4_slel_source_demand,
                        "weekly_quota": raw_quota,
                    },
                    source_evidence={"source": "persisted_academic_policy", "policy_version_id": head["version"].id},
                    target_section_id=section.id,
                    proposed_action="Correct the stored quota through the academic policy workflow.",
                )
            elif total_demand != raw_quota:
                approved = (
                    head["integrity_status"] == "VALID"
                    and head["history_status"] == "APPROVED"
                    and head["provenance_status"] != "AUTOMATED_SEED_PLACEHOLDERS_REQUIRE_OWNER_VERIFICATION"
                )
                comparison_code = (
                    ("OVER_QUOTA" if total_demand > raw_quota else "UNDER_QUOTA")
                    if approved else "QUOTA_COMPARISON_UNVERIFIED"
                )
                issue(
                    comparison_code,
                    f"{section.name} has {total_demand} configured L/T/P periods against a stored weekly quota target of {raw_quota}."
                    if approved else f"{section.name} has {total_demand} configured L/T/P periods; its stored quota target of {raw_quota} needs source verification.",
                    "assignments", section.id, "error",
                    current_values={
                        "assigned_slots": total_demand,
                        "course_ltp_slots": course_demand,
                        "library_rows_treated_as_empty": library_rows_as_empty,
                        "year4_sl_slots": year4_sl_periods,
                        "year4_slel_source_slots_replaced": year4_slel_source_demand,
                        "weekly_quota": raw_quota,
                        "policy_version_id": head["version"].id,
                    },
                    expected_values={"weekly_quota": raw_quota},
                    source_evidence={
                        "source": "persisted_academic_policy",
                        "policy_version_id": head["version"].id,
                        "workflow_status": head["history_status"],
                        "integrity_status": head["integrity_status"],
                        "approval_provenance_status": head["provenance_status"],
                    },
                    decision_status="UNRESOLVED_SOURCE_APPROVAL_REQUIRED" if not approved else None,
                    target_section_id=section.id,
                    reference_ids={"section_subjects": sorted(row.id for row in curriculum if getattr(row, "id", None) is not None)},
                    proposed_action="Review the section demand against its stored weekly quota and verify policy provenance.",
                )
        applicable_year4_sl = [
            head for head in year4_sl_policy_heads
            if head["version"].academic_year_id == getattr(section, "academic_year_id", None)
            and _weekly_quota_scope_applies(head["scope"], section)
        ]
        year4_sl_head = applicable_year4_sl[0] if len(applicable_year4_sl) == 1 else None
        year4_sl_params = getattr(year4_sl_head["version"], "parameters", None) if year4_sl_head is not None else None
        year4_sl_explicit_applicable = (
            year4_sl_params.get("applicable")
            if isinstance(year4_sl_params, dict) and "applicable" in year4_sl_params
            else None
        )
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
                slot_type_key = str(getattr(course, "slot_type", "") or "").strip().upper().replace(" ", "_") if course is not None else ""
                faculty_exempt = course is not None and (
                    ConstraintRules.is_self_directed_subject(course.slot_type, course.code)
                    or slot_type_key in faculty_exempt_codes
                )
                if type(comp_demand) is int and comp_demand > 0 and faculty_id not in people and not faculty_exempt:
                    issue("MISSING_INSTRUCTOR", f"{section.name}, course #{row.subject_id}: {label} demand has no valid lead instructor.", "assignments", getattr(row, "id", None), "error", current_values={"component": label, "demand": comp_demand, "faculty_id": faculty_id}, target_section_id=section.id, target_course_id=row.subject_id, target_field=f"{label}_faculty_id", reference_ids={"section_subjects": [getattr(row, "id", None)]}, proposed_action="Assign an approved qualified instructor or record an approved exception.")
                if type(comp_demand) is int and comp_demand > 0 and faculty_id in people:
                    assignments_by_faculty.setdefault(faculty_id, 0)
                    assignments_by_faculty[faculty_id] += comp_demand
            for faculty_id in set(row.lab_co_faculty_ids or []):
                if faculty_id in people and type(row.lab_slots_needed) is int and row.lab_slots_needed > 0:
                    assignments_by_faculty[faculty_id] = assignments_by_faculty.get(faculty_id, 0) + row.lab_slots_needed
            if type(row.lab_slots_needed) is int and row.lab_slots_needed > 0 and any(person not in people for person in (row.lab_co_faculty_ids or [])):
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
        if cap is None:
            issue("INVALID_FACULTY_WORKLOAD_CAP", f"{member.name} has missing or out-of-range workload cap inputs; readiness cannot assess the configured limit.", "faculty", member.id, "error", current_values={"max_hours_per_week": getattr(member, "max_hours_per_week", None), "relief_hours": getattr(member, "relief_hours", None)}, expected_values={"max_hours_per_week": "1–60", "relief_hours": "0–20"}, reference_ids={"faculty": [member.id]}, proposed_action="Review the persisted workload cap and relief values against approved faculty policy.")
            continue
        if cap is not None and assigned > cap:
            issue("POTENTIAL_FACULTY_CAP_EXCEEDED", f"{member.name} has {assigned} mapped curriculum periods versus {cap} effective configured hours; conversion is unverified, so treat this only as a review signal.", "faculty", member.id, "warning", current_values={"assigned_curriculum_periods": assigned, "effective_weekly_cap_hours": cap, "configured_weekly_cap_hours": member.max_hours_per_week, "relief_hours": member.relief_hours, "workload_unit_status": "UNVERIFIED_PERIOD_TO_HOUR_CONVERSION", "comparison_status": "POTENTIAL_ONLY_UNVERIFIED_UNITS"}, reference_ids={"faculty": [member.id]}, proposed_action="Review workload units and relief policy before treating this as a cap violation.")

    for cohort in cohorts:
        if not cohort.is_active:
            continue
        if not cohort.secondary_section_names:
            issue("COHORT_MEMBERS", f"{cohort.code} has no secondary section. Review its membership or deactivate it.", "institution", cohort.id, "error", current_values={"primary_section_name": cohort.primary_section_name, "secondary_section_names": cohort.secondary_section_names or []}, proposed_action="Review approved combined-cohort membership.")
        members = [cohort.primary_section_name, *(cohort.secondary_section_names or [])]
        if len({str(name or "").strip().casefold() for name in members}) != len(members):
            issue("DUPLICATE_COHORT_MEMBER", f"{cohort.code} repeats a section in its membership.", "institution", cohort.id, "error", current_values={"members": members}, reference_ids={"cohorts": [cohort.id]})
        normalized_members = [str(name or "").strip().casefold() for name in members]
        ambiguous_members = [name for name in sorted(set(normalized_members)) if len(names.get(name, [])) > 1]
        missing_members = [name for name in normalized_members if len(names.get(name, [])) == 0]
        inactive_members = [name for name in normalized_members if len(names.get(name, [])) == 1 and not names[name][0].is_active]
        if ambiguous_members:
            issue("AMBIGUOUS_COHORT_SECTION_REFERENCE", f"{cohort.code} references section names that do not identify a unique section.", "institution", cohort.id, "error", current_values={"ambiguous_section_names": ambiguous_members}, reference_ids={"cohorts": [cohort.id], "sections": sorted(section.id for name in ambiguous_members for section in names[name])}, proposed_action="Use unique section identities or resolve duplicate names before evaluating cohort membership.")
        course_matches = course_code_map.get(str(cohort.subject_code or "").strip().casefold(), [])
        if len(course_matches) > 1:
            issue("AMBIGUOUS_COHORT_COURSE_REFERENCE", f"{cohort.code} references a course code that does not identify one course.", "institution", cohort.id, "error", current_values={"subject_code": cohort.subject_code}, reference_ids={"cohorts": [cohort.id], "subjects": sorted(course.id for course in course_matches)}, proposed_action="Use a unique course code before evaluating cohort membership.")
        if missing_members or inactive_members or len(course_matches) != 1:
            issue("COHORT_REFERENCE", f"{cohort.code} has a missing section or course reference.", "institution", cohort.id, "error", current_values={"members": members, "subject_code": cohort.subject_code}, reference_ids={"cohorts": [cohort.id]}, proposed_action="Review cohort references against the approved section and course records.")
        # Never derive a capacity requirement from whichever duplicate row won a
        # dict-comprehension overwrite. An unresolved membership already has a
        # finding; suppress the dependent capacity conclusion until corrected.
        if not cohort.secondary_section_names or ambiguous_members or missing_members or inactive_members:
            continue
        enrollment = sum(names[name][0].strength for name in set(normalized_members))
        room_matches = venues_by_code.get(str(cohort.designated_room_code or "").strip().casefold(), [])
        room = venues.get(cohort.designated_room_id) if cohort.designated_room_id is not None else (room_matches[0] if len(room_matches) == 1 else None)
        if cohort.designated_room_id is None and len(room_matches) > 1:
            issue("AMBIGUOUS_COHORT_ROOM_REFERENCE", f"{cohort.code} references a room code that does not identify one room.", "institution", cohort.id, "error", current_values={"designated_room_code": cohort.designated_room_code}, reference_ids={"cohorts": [cohort.id], "rooms": sorted(item.id for item in room_matches)}, proposed_action="Use a unique room identity before evaluating cohort capacity.")
            continue
        if len(course_matches) != 1:
            continue
        required_capacity = max(enrollment, cohort.room_capacity_needed)
        if room is None or not room.is_available or room.capacity < required_capacity:
            issue("COHORT_VENUE", f"{cohort.code} needs an available venue for at least {required_capacity} students.", "institution", cohort.id, "error", current_values={"required_capacity": required_capacity, "room_capacity": getattr(room, "capacity", None)}, reference_ids={"cohorts": [cohort.id], "rooms": [room.id] if room else []}, proposed_action="Review cohort membership and designated venue.")

    # Do not require VFSTR-specific locks (Year-4 P1/P2, Wednesday P5, or
    # Wednesday/Thursday P7/P8) for every institution. Approved policy topics
    # are the scheduling authority and are enforced by policy compilation and
    # the independent conflict checker. This readiness report only reports
    # persisted master-data defects; it must not invent a tenant's policy.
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
