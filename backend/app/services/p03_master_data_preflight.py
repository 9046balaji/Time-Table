"""Read-only evidence preflight for the canonical timetable input ledgers.

The database ``slots_needed`` fields and curriculum credits are source values,
not proof of approved contact demand. This module never fills missing values,
changes capacities, or writes to application tables.
"""

from __future__ import annotations

import csv
import json
from datetime import date
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from fastapi import HTTPException
from sqlalchemy import select


CURRICULUM_REQUIRED = {
    "canonical_key", "institution_id", "academic_year_id", "section_id",
    "section_name", "subject_id", "subject_code", "section_subject_id",
    "component", "activity_id", "database_requirement_value",
    "approved_contact_periods", "faculty_id", "status", "source", "owner",
}
COHORT_REQUIRED = {
    "code", "institution_id", "subject_code", "sections", "room_id",
    "room_code", "declared_attendance", "recorded_capacity", "shortfall",
    "status", "source", "owner", "next_action", "acceptance",
}
APPROVAL_FIELDS = {"approval_reference", "approved_by", "approved_at"}
MISSING_FACULTY_STATES = {"UNASSIGNED", "APPROVED_EXEMPTION"}


def read_csv(path: str | Path) -> list[dict[str, str]]:
    """Read UTF-8 CSV without changing source bytes or accepting duplicate headers."""
    with Path(path).open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError(f"CSV {path} must have unique, non-empty headers")
        rows = list(reader)
        if any(None in row for row in rows):
            raise ValueError(f"CSV {path} has rows with more values than headers")
        return rows


def parse_csv_bytes(content: bytes, *, label: str, max_bytes: int = 2_000_000) -> list[dict[str, str]]:
    """Parse bounded UTF-8 CSV for API preview using the same schema as the CLI."""
    import io

    if len(content) > max_bytes:
        raise ValueError(f"{label} CSV exceeds the {max_bytes}-byte preview limit")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label} CSV must be UTF-8") from exc
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise ValueError(f"{label} CSV must have unique, non-empty headers")
    rows = list(reader)
    if any(None in row for row in rows):
        raise ValueError(f"{label} CSV has rows with more values than headers")
    return rows


def _int(value: Any, field: str, row: dict[str, Any], *, minimum: int = 0) -> int:
    try:
        if isinstance(value, bool) or str(value).strip() == "":
            raise ValueError
        result = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be an integer in row {row.get('canonical_key', row.get('code', '?'))}")
    if result < minimum:
        raise ValueError(f"{field} must be >= {minimum} in row {row.get('canonical_key', row.get('code', '?'))}")
    return result


def _has_approval_shaped_fields(row: dict[str, Any]) -> bool:
    """Identify approval-shaped fields without treating CSV claims as authority."""
    value = str(row.get("approved_contact_periods", "")).strip()
    if not value or str(row.get("status", "")).strip().upper() != "APPROVED":
        return False
    if not APPROVAL_FIELDS.issubset(row):
        return False
    if any(not str(row.get(field, "")).strip() for field in APPROVAL_FIELDS):
        return False
    try:
        _int(value, "approved_contact_periods", row)
    except ValueError:
        return False
    return True


def audit_master_data(
    curriculum_rows: Iterable[dict[str, Any]],
    cohort_rows: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Return a deterministic readiness report; inputs are treated as immutable."""
    curriculum = [dict(row) for row in curriculum_rows]
    cohorts = [dict(row) for row in cohort_rows]
    if not curriculum or not cohorts:
        raise ValueError("Both curriculum and combined-cohort ledgers are required")
    curriculum_headers = set(curriculum[0])
    cohort_headers = set(cohorts[0])
    missing_curriculum_headers = sorted(CURRICULUM_REQUIRED - curriculum_headers)
    missing_cohort_headers = sorted(COHORT_REQUIRED - cohort_headers)
    if missing_curriculum_headers:
        raise ValueError(f"Curriculum ledger missing required columns: {', '.join(missing_curriculum_headers)}")
    if missing_cohort_headers:
        raise ValueError(f"Combined-cohort ledger missing required columns: {', '.join(missing_cohort_headers)}")

    keys: set[str] = set()
    identities: set[tuple[int, int, int, int]] = set()
    section_identities: set[tuple[int, int, int]] = set()
    component_identities: set[tuple[int, int, int, int, str]] = set()
    demand_unresolved: list[dict[str, Any]] = []
    faculty_unresolved: list[dict[str, Any]] = []
    invalid_rows: list[dict[str, Any]] = []
    faculty_counts: Counter[str] = Counter()
    for row in curriculum:
        key = str(row["canonical_key"]).strip()
        if not key or key in keys:
            raise ValueError(f"Curriculum canonical_key is blank or duplicated: {key!r}")
        keys.add(key)
        try:
            institution_id = _int(row["institution_id"], "institution_id", row, minimum=1)
            year_id = _int(row["academic_year_id"], "academic_year_id", row, minimum=1)
            section_id = _int(row["section_id"], "section_id", row, minimum=1)
            subject_id = _int(row["subject_id"], "subject_id", row, minimum=1)
            _int(row["database_requirement_value"], "database_requirement_value", row)
            _int(row["section_subject_id"], "section_subject_id", row, minimum=1)
            component = str(row["component"]).strip().upper()
            if component not in {"L", "T", "P"}:
                raise ValueError(f"component must be L, T or P in row {key}")
        except ValueError as exc:
            invalid_rows.append({"canonical_key": key, "reason": str(exc)})
            continue
        identities.add((institution_id, year_id, section_id, subject_id))
        section_identities.add((institution_id, year_id, section_id))
        component_identity = (institution_id, year_id, section_id, subject_id, component)
        if component_identity in component_identities:
            raise ValueError(f"Duplicate section-subject component identity: {component_identity}")
        component_identities.add(component_identity)
        approval_shaped = _has_approval_shaped_fields(row)
        demand_unresolved.append({
            "canonical_key": key,
            "institution_id": institution_id,
            "academic_year_id": year_id,
            "section_id": section_id,
            "section_name": row["section_name"],
            "subject_id": subject_id,
            "subject_code": row["subject_code"],
            "section_subject_id": row["section_subject_id"],
            "component": component,
            "database_requirement_value": row["database_requirement_value"],
            "source": row["source"],
            "owner": row["owner"],
            "status": row["status"],
            "approval_shaped_fields_present": approval_shaped,
            "reason": "CSV approval claims are not trusted; verify the reference against an approved P02 record and its signed event history.",
        })

        faculty_id = str(row.get("faculty_id", "")).strip()
        state = str(row.get("faculty_state", "")).strip().upper()
        if faculty_id:
            _int(faculty_id, "faculty_id", row, minimum=1)
            faculty_counts["STAFFED_REFERENCE"] += 1
        elif state not in MISSING_FACULTY_STATES:
            faculty_counts["UNRESOLVED"] += 1
            faculty_unresolved.append({
                "canonical_key": key,
                "section_name": row["section_name"],
                "subject_code": row["subject_code"],
                "component": component,
                "faculty_state": state or "UNRESOLVED",
                "source": row["source"],
                "owner": row["owner"],
                "reason": "Missing faculty reference has neither an explicit unassigned state nor a trusted exemption reference.",
            })
        elif state == "APPROVED_EXEMPTION":
            if not str(row.get("faculty_exemption_id", "")).strip() or not str(row.get("faculty_exemption_approval", "")).strip():
                faculty_counts["UNRESOLVED"] += 1
                faculty_unresolved.append({
                    "canonical_key": key,
                    "section_name": row["section_name"],
                    "subject_code": row["subject_code"],
                    "component": component,
                    "faculty_state": "UNRESOLVED_EXEMPTION_EVIDENCE",
                    "source": row["source"],
                    "owner": row["owner"],
                    "reason": "Exemption state lacks trusted exemption ID and approval evidence.",
                })
            else:
                faculty_counts["APPROVED_EXEMPTION"] += 1
        else:
            faculty_counts["UNASSIGNED"] += 1
            faculty_unresolved.append({
                "canonical_key": key,
                "section_name": row["section_name"],
                "subject_code": row["subject_code"],
                "component": component,
                "faculty_state": "UNASSIGNED",
                "source": row["source"],
                "owner": row["owner"],
                "reason": "Staffing assignment remains open; explicit UNASSIGNED is a transparent workflow state, not a solver-eligible instructor.",
            })

    cohort_seen: set[str] = set()
    capacity_unresolved: list[dict[str, Any]] = []
    cohort_identity_unresolved: list[dict[str, Any]] = []
    for row in cohorts:
        code = str(row["code"]).strip()
        if not code or code in cohort_seen:
            raise ValueError(f"Combined-cohort code is blank or duplicated: {code!r}")
        cohort_seen.add(code)
        _int(row["institution_id"], "institution_id", row, minimum=1)
        _int(row["room_id"], "room_id", row, minimum=1)
        if not str(row["subject_code"]).strip():
            raise ValueError(f"subject_code is blank for combined-cohort directive {code}")
        try:
            members = json.loads(str(row["sections"]))
        except (TypeError, json.JSONDecodeError):
            raise ValueError(f"sections must be a JSON array for combined-cohort directive {code}")
        if (not isinstance(members, list) or not members
                or any(not isinstance(member, str) or not member.strip() for member in members)
                ):
            raise ValueError(f"sections must contain non-empty member names for {code}")
        normalized_members = [member.strip() for member in members]
        identity_issues = []
        if len(normalized_members) < 2:
            identity_issues.append("Directive names only one section; confirm whether this is intentionally a single-section activity or not a combined cohort.")
        if len(set(normalized_members)) != len(normalized_members):
            identity_issues.append("Directive repeats a section name; verify the approved joint membership and source row.")
        if identity_issues:
            cohort_identity_unresolved.append({
                "code": code,
                "institution_id": row["institution_id"],
                "subject_code": row["subject_code"],
                "sections": row["sections"],
                "source": row["source"],
                "owner": row["owner"],
                "issues": " ".join(identity_issues),
            })
        declared = _int(row["declared_attendance"], "declared_attendance", row, minimum=1)
        capacity = _int(row["recorded_capacity"], "recorded_capacity", row, minimum=1)
        shortfall = _int(row["shortfall"], "shortfall", row)
        if shortfall != max(0, declared - capacity):
            raise ValueError(f"Recorded shortfall does not equal max(0, attendance-capacity) for {code}")
        if shortfall:
            capacity_unresolved.append({
                "code": code,
                "subject_code": row["subject_code"],
                "sections": row["sections"],
                "declared_attendance": declared,
                "recorded_capacity": capacity,
                "shortfall": shortfall,
                "room_id": row["room_id"],
                "room_code": row["room_code"],
                "source": row["source"],
                "owner": row["owner"],
                "next_action": row["next_action"],
                "reason": "Attendance/capacity needs owner verification and an authorized room decision; capacity is never inflated by this preflight.",
            })

    blocking_count = (len(demand_unresolved) + len(faculty_unresolved) + len(capacity_unresolved)
                      + len(cohort_identity_unresolved) + len(invalid_rows))
    return {
        "schema_version": "p03-master-data-preflight-v1",
        "mode": "READ_ONLY_EVIDENCE_PREFLIGHT",
        "ready_for_solver_input": blocking_count == 0,
        "source_counts": {
            "curriculum_component_rows": len(curriculum),
            "section_subject_identities": len(identities),
            "section_identities": len(section_identities),
            "combined_cohort_directives": len(cohorts),
        },
        "approval_counts": {
            "approved_contact_period_rows_with_complete_evidence": 0,
            "unresolved_contact_period_rows": len(demand_unresolved),
            "approval_shaped_but_unverified_rows": sum(bool(row.get("approval_shaped_fields_present")) for row in demand_unresolved),
        },
        "faculty_counts": dict(faculty_counts),
        "capacity_counts": {
            "directives_with_shortfall": len(capacity_unresolved),
            "total_recorded_shortfall": sum(row["shortfall"] for row in capacity_unresolved),
        },
        "blocking_counts": {
            "unresolved_demand": len(demand_unresolved),
            "unresolved_faculty": len(faculty_unresolved),
            "unresolved_capacity": len(capacity_unresolved),
            "unresolved_cohort_identity": len(cohort_identity_unresolved),
            "invalid_rows": len(invalid_rows),
            "total": blocking_count,
        },
        "unresolved_demand": demand_unresolved,
        "unresolved_faculty": faculty_unresolved,
        "unresolved_capacity": capacity_unresolved,
        "unresolved_cohort_identity": cohort_identity_unresolved,
        "invalid_rows": invalid_rows,
        "limitations": [
            "This report checks the supplied ledgers, not current database state or tenant authorization.",
            "The combined-cohort ledger has tenant ID and section names but no academic-year ID, section IDs or subject IDs; actual tenant/year/section/subject referential identity cannot be verified here.",
            "Staffed references are not independently verified against institution-qualified, available faculty.",
            "Room equipment, suitability, travel time and joint-session authorization require source-linked evidence not present in these ledgers.",
            "A row with complete approval-shaped fields is evidence-present only; the authority and approval signature still require independent verification.",
        ],
    }


def audit_files(curriculum_path: str | Path, cohort_path: str | Path) -> dict[str, Any]:
    return audit_master_data(read_csv(curriculum_path), read_csv(cohort_path))


async def compare_snapshot_with_database(
    db,
    *,
    institution_id: int,
    academic_year_id: int,
    policy_as_of: date,
    curriculum_rows: list[dict[str, Any]],
    cohort_rows: list[dict[str, Any]],
    user: dict[str, Any],
) -> dict[str, Any]:
    """Read-only, explicit-tenant comparison of a proposed snapshot with DB/P02.

    Missing and cross-tenant linked IDs intentionally share one opaque finding.
    The function performs SELECTs only; callers must provide an authenticated
    tenant session. Academic contact demand is accepted only when a referenced
    P02 CREDITS policy is approved, effective, section/component scoped, and its
    ``parameters.component_contact_periods[canonical_key]`` equals the row.
    """
    from app.models.academic_policy import AcademicPolicyVersion
    from app.models.academic_year import AcademicYear
    from app.models.combined_cohort import CombinedCohort
    from app.models.faculty import Faculty
    from app.models.room import Room
    from app.models.section import Section
    from app.models.section_subject import SectionSubject
    from app.models.subject import Subject
    from app.services.academic_policy_service import AcademicPolicyService

    if type(institution_id) is not int or institution_id < 1 or type(academic_year_id) is not int or academic_year_id < 1:
        raise HTTPException(status_code=422, detail="A valid authenticated institution and academic period are required.")
    if user.get("institution_id") != institution_id:
        raise HTTPException(status_code=404, detail="Academic period not found.")
    year = (await db.execute(select(AcademicYear.id).where(
        AcademicYear.id == academic_year_id,
        AcademicYear.institution_id == institution_id,
    ))).scalar_one_or_none()
    if year is None:
        raise HTTPException(status_code=404, detail="Academic period not found.")

    sections = list((await db.execute(select(Section).where(
        Section.institution_id == institution_id,
        Section.academic_year_id == academic_year_id,
    ))).scalars().all())
    subjects = list((await db.execute(select(Subject).where(
        Subject.institution_id == institution_id,
    ))).scalars().all())
    faculty = list((await db.execute(select(Faculty).where(
        Faculty.institution_id == institution_id,
    ))).scalars().all())
    rooms = list((await db.execute(select(Room).where(
        Room.institution_id == institution_id,
    ))).scalars().all())
    section_ids = [row.id for row in sections]
    assignments = list((await db.execute(select(SectionSubject).where(
        SectionSubject.institution_id == institution_id,
        SectionSubject.section_id.in_(section_ids) if section_ids else SectionSubject.id == -1,
    ))).scalars().all())
    cohort_codes = sorted({str(row.get("code", "")).strip() for row in cohort_rows if row.get("code")})
    cohorts = list((await db.execute(select(CombinedCohort).where(
        CombinedCohort.institution_id == institution_id,
        CombinedCohort.code.in_(cohort_codes) if cohort_codes else CombinedCohort.id == -1,
    ))).scalars().all())

    sections_by_id = {row.id: row for row in sections}
    sections_by_name = {row.name: row for row in sections}
    section_name_counts = Counter(row.name for row in sections)
    subjects_by_id = {row.id: row for row in subjects}
    subjects_by_code = {row.code.strip().casefold(): row for row in subjects}
    faculty_by_id = {row.id: row for row in faculty}
    rooms_by_id = {row.id: row for row in rooms}
    assignments_by_id = {row.id: row for row in assignments}
    cohorts_by_code = {row.code: row for row in cohorts}
    issues: list[dict[str, Any]] = []
    role_evidence_unverified: list[dict[str, Any]] = []

    def issue(code: str, reference: str, message: str) -> None:
        issues.append({"code": code, "reference": reference, "message": message})

    for row in curriculum_rows:
        key = str(row.get("canonical_key", ""))
        if str(row.get("institution_id", "")) != str(institution_id) or str(row.get("academic_year_id", "")) != str(academic_year_id):
            raise HTTPException(status_code=422, detail="Snapshot contains rows outside the authenticated institution or selected academic period.")
        try:
            section_id = int(row["section_id"])
            subject_id = int(row["subject_id"])
            assignment_id = int(row["section_subject_id"])
        except (KeyError, TypeError, ValueError):
            issue("LINKED_RECORD_NOT_FOUND_IN_TENANT", key, "Section, subject and assignment identifiers must resolve within the selected tenant and academic period.")
            continue
        section = sections_by_id.get(section_id)
        subject = subjects_by_id.get(subject_id)
        assignment = assignments_by_id.get(assignment_id)
        if section is None or subject is None or assignment is None:
            issue("LINKED_RECORD_NOT_FOUND_IN_TENANT", key, "Section, subject and assignment identifiers must resolve within the selected tenant and academic period.")
            continue
        if (section.name != str(row.get("section_name", ""))
                or subject.code.casefold() != str(row.get("subject_code", "")).strip().casefold()
                or assignment.section_id != section_id or assignment.subject_id != subject_id):
            issue("LINKED_RECORD_MISMATCH", key, "Snapshot names or assignment links do not match the tenant-scoped records.")
            continue
        component = str(row.get("component", "")).strip().upper()
        field_by_component = {
            "L": ("lecture_slots_needed", "lecture_faculty_id"),
            "T": ("tutorial_slots_needed", "tutorial_faculty_id"),
            "P": ("lab_slots_needed", "lab_lead_faculty_id"),
        }
        fields = field_by_component.get(component)
        if fields is None or int(getattr(assignment, fields[0])) != int(row.get("database_requirement_value", -1)):
            issue("ASSIGNMENT_VALUE_MISMATCH", key, "Component and recorded database demand do not match the linked assignment.")
            continue
        source_faculty = str(row.get("faculty_id", "")).strip()
        database_faculty = getattr(assignment, fields[1])
        try:
            source_faculty_id = int(source_faculty) if source_faculty else None
        except ValueError:
            source_faculty_id = None
            issue("FACULTY_REFERENCE_INVALID", key, "Faculty reference must be a positive tenant faculty ID.")
        if source_faculty_id != database_faculty:
            issue("FACULTY_ASSIGNMENT_MISMATCH", key, "Faculty assignment differs between snapshot and tenant assignment record.")
        if database_faculty is not None and database_faculty not in faculty_by_id:
            issue("FACULTY_REFERENCE_NOT_FOUND_IN_TENANT", key, "Faculty reference must resolve within this tenant.")
        if component in {"L", "T"}:
            role_evidence_unverified.append({
                "canonical_key": key,
                "component": component,
                "reason": "The current assignment model exposes only lab_co_faculty_ids; lecture/tutorial co-teaching roles cannot be established from this row.",
            })
        else:
            try:
                cofaculty_ids = json.loads(row.get("co_faculty_ids", "[]") or "[]")
            except (TypeError, json.JSONDecodeError):
                issue("COFACULTY_REFERENCE_INVALID", key, "Practical co-faculty references must be a JSON list of tenant faculty IDs.")
                cofaculty_ids = []
            if not isinstance(cofaculty_ids, list) or any(type(value) is not int or value not in faculty_by_id for value in cofaculty_ids):
                issue("COFACULTY_REFERENCE_NOT_FOUND_IN_TENANT", key, "Practical co-faculty references must resolve within this tenant.")
            else:
                database_cofaculty = assignment.lab_co_faculty_ids or []
                if (not isinstance(database_cofaculty, list)
                        or any(type(value) is not int or value not in faculty_by_id for value in database_cofaculty)):
                    issue("COFACULTY_REFERENCE_NOT_FOUND_IN_TENANT", key, "Stored practical co-faculty references must resolve within this tenant.")
                elif sorted(cofaculty_ids) != sorted(database_cofaculty):
                    issue("COFACULTY_ASSIGNMENT_MISMATCH", key, "Practical co-faculty references do not match the linked assignment record.")

    for row in cohort_rows:
        code = str(row.get("code", "")).strip()
        cohort = cohorts_by_code.get(code)
        if cohort is None:
            issue("COHORT_NOT_FOUND_IN_TENANT", code, "Combined directive must resolve within this institution.")
            continue
        try:
            source_members = json.loads(row["sections"])
        except (KeyError, TypeError, json.JSONDecodeError):
            source_members = []
        db_members = [cohort.primary_section_name, *(cohort.secondary_section_names or [])]
        if (sorted(str(value).strip() for value in source_members) != sorted(str(value).strip() for value in db_members)
                or cohort.subject_code.strip().casefold() != str(row.get("subject_code", "")).strip().casefold()
                or cohort.designated_room_id != int(row["room_id"])
                or cohort.room_capacity_needed != int(row["declared_attendance"])):
            issue("COHORT_SNAPSHOT_MISMATCH", code, "Combined directive membership, subject, room or required attendance differs from tenant records.")
        for name in source_members if isinstance(source_members, list) else []:
            if str(name) not in sections_by_name:
                issue("COHORT_SECTION_NOT_FOUND_IN_TENANT", code, "A named combined section is unavailable in this institution and academic period.")
            elif section_name_counts[str(name)] != 1:
                issue("COHORT_SECTION_NAME_AMBIGUOUS", code, "A combined section name maps to multiple section IDs in this academic period.")
        room = rooms_by_id.get(int(row["room_id"]))
        if (room is None or room.code.strip().casefold() != str(row.get("room_code", "")).strip().casefold()
                or room.capacity != int(row["recorded_capacity"]) or not room.is_available):
            issue("ROOM_NOT_FOUND_OR_MISMATCH_IN_TENANT", code, "Room must be available and its ID, code and recorded capacity must match a room in this institution.")
        if str(row.get("subject_code", "")).strip().casefold() not in subjects_by_code:
            issue("COHORT_SUBJECT_NOT_FOUND_IN_TENANT", code, "Combined directive subject must resolve within this institution.")

    policy_service = AcademicPolicyService(db, user)
    # Confirm active same-tenant authority even if this snapshot has no policy references.
    await policy_service.actor()
    policy_evidence: list[dict[str, Any]] = []
    approved_count = 0
    for row in curriculum_rows:
        key = str(row.get("canonical_key", ""))
        reference = str(row.get("approval_reference", "")).strip()
        if not reference:
            policy_evidence.append({"canonical_key": key, "status": "PENDING", "reason": "No P02 policy reference was supplied."})
            continue
        try:
            policy_id = int(reference)
            policy = await policy_service.detail(policy_id)
        except (ValueError, TypeError, HTTPException):
            policy_evidence.append({"canonical_key": key, "status": "UNAVAILABLE", "reason": "Policy reference is not available to this tenant."})
            continue
        section_id = int(row["section_id"])
        component = str(row["component"]).strip().upper()
        scoped_section_ids = policy["scope"].get("section_ids", [])
        scoped_components = policy["scope"].get("components", [])
        component_periods = policy["parameters"].get("component_contact_periods", {})
        expected_periods = component_periods.get(key) if isinstance(component_periods, dict) else None
        try:
            policy_value_matches = expected_periods is not None and int(expected_periods) == int(row.get("approved_contact_periods", -1))
        except (TypeError, ValueError):
            policy_value_matches = False
        valid = (
            policy["institution_id"] == institution_id
            and policy["academic_year_id"] == academic_year_id
            and policy["topic"] == "CREDITS"
            and policy["status"] == "APPROVED"
            and policy["effective_from"] <= policy_as_of <= policy["effective_to"]
            and section_id in scoped_section_ids
            and component in scoped_components
            and policy_value_matches
        )
        status_value = "APPROVED_MATCH" if valid else "PENDING_OR_SCOPE_MISMATCH"
        if valid:
            approved_count += 1
        policy_evidence.append({
            "canonical_key": key,
            "policy_reference": policy_id,
            "status": status_value,
            "reason": "Verified approved P02 content and event history match exact section, component, date and contact-period value." if valid
                else "Referenced policy is not an effective, approved, exact-scope CREDITS policy with the same contact-period value.",
        })

    base_report = audit_master_data(curriculum_rows, cohort_rows)
    base_report["database_reconciliation"] = {
        "institution_id": institution_id,
        "academic_year_id": academic_year_id,
        "record_counts": {
            "sections": len(sections), "subjects": len(subjects), "faculty": len(faculty),
            "rooms": len(rooms), "section_subject_assignments": len(assignments),
            "combined_cohort_directives": len(cohorts),
        },
        "linked_records_match": not issues,
        "issue_count": len(issues),
        "issues": issues,
        "unverified_role_evidence_count": len(role_evidence_unverified),
        "unverified_role_evidence": role_evidence_unverified,
    }
    base_report["p02_policy_reconciliation"] = {
        "policy_as_of": policy_as_of.isoformat(),
        "matched_approved_contact_period_rows": approved_count,
        "pending_or_unavailable_rows": len(curriculum_rows) - approved_count,
        "solver_effective": False,
        "evidence": policy_evidence,
    }
    base_report["approval_counts"] = {
        "approved_contact_period_rows_with_complete_p02_evidence": approved_count,
        "unresolved_contact_period_rows": len(curriculum_rows) - approved_count,
    }
    unresolved_keys = {row["canonical_key"] for row in policy_evidence if row["status"] != "APPROVED_MATCH"}
    base_report["unresolved_demand"] = [row for row in base_report["unresolved_demand"] if row["canonical_key"] in unresolved_keys]
    base_report["blocking_counts"]["unresolved_demand"] = len(unresolved_keys)
    base_report["blocking_counts"]["total"] = sum(
        value for key, value in base_report["blocking_counts"].items() if key != "total"
    )
    base_report["ready_for_solver_input"] = False
    base_report["input_acceptance_ready"] = False
    base_report["input_acceptance_reason"] = "This preflight does not verify every P03 source authority, faculty qualification/availability/workload, room suitability, attendance approval, or complete referential evidence."
    base_report["limitations"].extend([
        "Database comparisons validate referenced IDs and recorded values only; they do not establish faculty qualification, availability, workload eligibility, room equipment/GPU capability, travel feasibility or approved attendance.",
        "A matched P02 policy record is approval evidence only. P05 compilation and independent rule enforcement are not implemented by this preflight.",
    ])
    return base_report


def write_report(report: dict[str, Any], output_dir: str | Path) -> None:
    """Write reproducible review artifacts; never update source ledgers."""
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    (target / "preflight.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for key, filename in (
        ("unresolved_demand", "unresolved_demand.csv"),
        ("unresolved_faculty", "unresolved_faculty.csv"),
        ("unresolved_capacity", "unresolved_capacity.csv"),
        ("unresolved_cohort_identity", "unresolved_cohort_identity.csv"),
    ):
        rows = report[key]
        fields = list(dict.fromkeys(field for row in rows for field in row))
        if not fields:
            fields = ["status"]
        with (target / filename).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
