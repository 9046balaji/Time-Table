"""Read-only evidence preflight for the canonical timetable input ledgers.

The database ``slots_needed`` fields and curriculum credits are source values,
not proof of approved contact demand. This module never fills missing values,
changes capacities, or writes to application tables.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from datetime import date
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from fastapi import HTTPException
from sqlalchemy import select
from solver.activity_classification import is_self_directed_activity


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
            faculty_id = str(row.get("faculty_id", "")).strip()
            if faculty_id:
                _int(faculty_id, "faculty_id", row, minimum=1)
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

        state = str(row.get("faculty_state", "")).strip().upper()
        if faculty_id:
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
    report = {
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
    report["owner_decision_queue"] = build_owner_decision_queue(
        report, curriculum_rows=curriculum, cohort_rows=cohorts,
    )
    report["owner_decision_queue_count"] = len(report["owner_decision_queue"])
    return report


def build_owner_decision_queue(
    report: dict[str, Any],
    *,
    curriculum_rows: Iterable[dict[str, Any]],
    cohort_rows: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build a unified, editable queue without proposing or applying values.

    Each row has stable source and database references. Approval fields are
    deliberately blank and status is always UNSET; consuming this CSV does not
    make it authoritative or solver eligible.
    """
    curriculum_by_key = {str(row.get("canonical_key", "")): dict(row) for row in curriculum_rows}
    cohorts_by_code = {str(row.get("code", "")): dict(row) for row in cohort_rows}
    queue: list[dict[str, Any]] = []

    def curriculum_db_key(row: dict[str, Any]) -> str:
        return ";".join(
            f"{name}={row.get(name, '')}"
            for name in ("institution_id", "academic_year_id", "section_id", "subject_id", "section_subject_id", "component")
        )

    def add(kind: str, reference: str, source: str, owner: str, reason: str, *, db_key: str = "", details: Any = None) -> None:
        payload = f"{kind}\0{reference}\0{reason}"
        decision_id = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
        queue.append({
            "decision_id": f"P03-{decision_id}",
            "finding_type": kind,
            "source_reference": reference,
            "source_provenance": source,
            "database_key": db_key or reference,
            "owner": owner or "UNASSIGNED_OWNER",
            "reason": reason,
            "required_action": "Owner must verify source evidence and enter an authorized decision; do not infer or import a value.",
            "resolution_status": "OPEN",
            "decision_status": "UNSET",
            "approved_value": "",
            "approval_reference": "",
            "approved_by": "",
            "approved_at": "",
            "details_json": json.dumps(details, ensure_ascii=False, sort_keys=True, default=str) if details is not None else "{}",
        })

    category_specs = (
        ("unresolved_demand", "UNRESOLVED_COMPONENT_DEMAND"),
        ("unresolved_faculty", "UNRESOLVED_FACULTY_ASSIGNMENT"),
        ("unresolved_capacity", "UNRESOLVED_VENUE_CAPACITY"),
        ("unresolved_cohort_identity", "UNRESOLVED_COHORT_IDENTITY"),
        ("invalid_rows", "INVALID_SOURCE_ROW"),
    )
    for field, kind in category_specs:
        for finding in report.get(field, []):
            reference = str(finding.get("canonical_key", finding.get("code", "")))
            source_row = curriculum_by_key.get(reference) or cohorts_by_code.get(reference) or {}
            source = str(finding.get("source", source_row.get("source", "")))
            owner = str(finding.get("owner", source_row.get("owner", "")))
            reason = str(finding.get("reason", finding.get("issues", "Source needs correction/owner review.")))
            db_key = curriculum_db_key(source_row) if source_row and "canonical_key" in source_row else (
                f"institution_id={source_row.get('institution_id', '')};combined_cohorts.code={reference}"
                if source_row else reference
            )
            add(kind, reference, source, owner, reason, db_key=db_key, details=finding)

    # Database-link, qualification and policy findings are separate decisions
    # because they can coexist with the source-ledger finding for the same row.
    reconciliation = report.get("database_reconciliation") or {}
    for finding in reconciliation.get("issues", []):
        reference = str(finding.get("reference", ""))
        source_row = curriculum_by_key.get(reference) or cohorts_by_code.get(reference) or {}
        source_kind = "curriculum" if reference in curriculum_by_key else "combined_cohort" if reference in cohorts_by_code else "unknown"
        add(
            "DATABASE_REFERENCE_REQUIRES_RECONCILIATION",
            reference,
            str(source_row.get("source", f"{source_kind} ledger; source row not resolved")),
            str(source_row.get("owner", "Data steward")),
            str(finding.get("message", finding.get("code", "Database link requires review."))),
            db_key=curriculum_db_key(source_row) if source_kind == "curriculum" else f"institution_id={source_row.get('institution_id', '')};combined_cohorts.code={reference}",
            details=finding,
        )
    for finding in reconciliation.get("unverified_role_evidence", []):
        reference = str(finding.get("canonical_key", ""))
        source_row = curriculum_by_key.get(reference, {})
        add(
            "UNVERIFIED_FACULTY_ROLE_EVIDENCE", reference, str(source_row.get("source", "curriculum ledger")),
            str(source_row.get("owner", "Faculty data steward")), str(finding.get("reason", "Faculty role evidence is unresolved.")),
            db_key=curriculum_db_key(source_row), details=finding,
        )
    for finding in (report.get("p02_policy_reconciliation") or {}).get("evidence", []):
        if finding.get("status") == "APPROVED_MATCH":
            continue
        reference = str(finding.get("canonical_key", ""))
        source_row = curriculum_by_key.get(reference, {})
        add(
            "UNRESOLVED_POLICY_APPROVAL", reference, str(source_row.get("source", "curriculum ledger")),
            str(source_row.get("owner", "Academic policy owner")), str(finding.get("reason", "P02 policy decision is unresolved.")),
            db_key=curriculum_db_key(source_row), details=finding,
        )
    # Stable order makes diffs and owner updates reproducible.
    queue.sort(key=lambda row: (row["finding_type"], row["source_reference"], row["decision_id"]))
    return queue


def diagnose_missing_faculty_references(
    curriculum_rows: Iterable[dict[str, Any]],
    assignments: Iterable[Any],
    *,
    faculty_by_id: dict[int, Any],
    subjects_by_id: dict[int, Any],
    multi_faculty_assignments: Iterable[Any] = (),
) -> dict[str, Any]:
    """Explain what the current records can and cannot say about blank faculty.

    Same-subject/component links are reported only as candidate clues. This
    function does not treat them as qualifications or approved assignments,
    and never claims a cap, availability, or section/time conflict is the cause
    without the required evidence.
    """
    component_fields = {
        "L": ("lecture_slots_needed", "lecture_faculty_id"),
        "T": ("tutorial_slots_needed", "tutorial_faculty_id"),
        "P": ("lab_slots_needed", "lab_lead_faculty_id"),
    }
    candidates_by_subject_component: dict[tuple[int, str], set[int]] = defaultdict(set)
    candidates_by_subject: dict[int, set[int]] = defaultdict(set)
    selected_year_linked_load: Counter[int] = Counter()
    section_source_periods: dict[int, Counter[str]] = defaultdict(Counter)
    section_source_assignment_count: Counter[int] = Counter()
    section_source_invalid_count: Counter[int] = Counter()
    stale_zero_demand_faculty_links: list[dict[str, Any]] = []

    for assignment in assignments:
        subject_id = getattr(assignment, "subject_id", None)
        section_id = getattr(assignment, "section_id", None)
        if type(section_id) is int and section_id > 0:
            section_source_assignment_count[section_id] += 1
            section_load_valid = True
            for component, (period_field, _faculty_field) in component_fields.items():
                try:
                    periods = int(getattr(assignment, period_field, 0) or 0)
                    if periods < 0:
                        raise ValueError
                except (TypeError, ValueError, OverflowError):
                    section_load_valid = False
                    continue
                section_source_periods[section_id][component] += periods
            if not section_load_valid:
                section_source_invalid_count[section_id] += 1
        if type(subject_id) is not int:
            continue
        for component, (period_field, faculty_field) in component_fields.items():
            try:
                periods = max(0, int(getattr(assignment, period_field, 0) or 0))
            except (TypeError, ValueError):
                periods = 0
            faculty_id = getattr(assignment, faculty_field, None)
            if type(faculty_id) is int and faculty_id in faculty_by_id:
                if periods > 0:
                    candidates_by_subject_component[(subject_id, component)].add(faculty_id)
                    candidates_by_subject[subject_id].add(faculty_id)
                    selected_year_linked_load[faculty_id] += periods
                else:
                    stale_zero_demand_faculty_links.append({
                        "section_id": section_id,
                        "subject_id": subject_id,
                        "component": component,
                        "faculty_id": faculty_id,
                        "role": "LEAD",
                    })
            if component == "P":
                cofaculty_ids = getattr(assignment, "lab_co_faculty_ids", None) or []
                if isinstance(cofaculty_ids, list):
                    for cofaculty_id in cofaculty_ids:
                        if type(cofaculty_id) is int and cofaculty_id in faculty_by_id:
                            if periods > 0:
                                candidates_by_subject_component[(subject_id, component)].add(cofaculty_id)
                                candidates_by_subject[subject_id].add(cofaculty_id)
                                selected_year_linked_load[cofaculty_id] += periods
                            else:
                                stale_zero_demand_faculty_links.append({
                                    "section_id": section_id,
                                    "subject_id": subject_id,
                                    "component": component,
                                    "faculty_id": cofaculty_id,
                                    "role": "CO_FACULTY",
                                })

    for mfa in multi_faculty_assignments:
        subject_id = getattr(mfa, "subject_id", None)
        if type(subject_id) is not int:
            continue
        component = str(getattr(mfa, "component", "P") or "P").strip().upper()
        if component not in component_fields:
            component = "P"
        mfa_facs: list[int] = []
        primary_fid = getattr(mfa, "primary_faculty_id", None)
        if type(primary_fid) is int and primary_fid in faculty_by_id:
            mfa_facs.append(primary_fid)
        for co_fid in (getattr(mfa, "co_faculty_ids", None) or []):
            if type(co_fid) is int and co_fid in faculty_by_id and co_fid not in mfa_facs:
                mfa_facs.append(co_fid)
        for fid in mfa_facs:
            candidates_by_subject_component[(subject_id, component)].add(fid)
            candidates_by_subject[subject_id].add(fid)

    diagnostics: list[dict[str, Any]] = []
    for row in curriculum_rows:
        if str(row.get("faculty_id", "")).strip():
            continue
        if (
            str(row.get("faculty_state", "")).strip().upper() == "APPROVED_EXEMPTION"
            and str(row.get("faculty_exemption_id", "")).strip()
            and str(row.get("faculty_exemption_approval", "")).strip()
        ):
            continue
        component = str(row.get("component", "")).strip().upper()
        try:
            subject_id = int(row.get("subject_id"))
        except (TypeError, ValueError):
            subject_id = 0
        subject = subjects_by_id.get(subject_id)
        subject_code = str(row.get("subject_code", getattr(subject, "code", ""))).strip()
        subject_type = str(getattr(subject, "slot_type", "")).strip().upper()
        subject_name = str(getattr(subject, "full_name", "") or getattr(subject, "name", ""))
        is_potential_self_directed = is_self_directed_activity(subject_type, subject_code, subject_name)
        role_candidates = sorted(candidates_by_subject_component.get((subject_id, component), set()))
        other_component_candidates = sorted(candidates_by_subject.get(subject_id, set()) - set(role_candidates))
        candidate_evidence = []
        for candidate_id in role_candidates:
            candidate = faculty_by_id[candidate_id]
            stored_cap = getattr(candidate, "max_hours_per_week", None)
            try:
                stored_cap = int(stored_cap) if stored_cap is not None else None
            except (TypeError, ValueError):
                stored_cap = None
            linked_load = selected_year_linked_load[candidate_id]
            candidate_evidence.append({
                "faculty_id": candidate_id,
                "selected_year_linked_periods": linked_load,
                "stored_weekly_cap_value": stored_cap,
                "numeric_difference_cap_minus_linked_periods_unit_unverified": (
                    stored_cap - linked_load if stored_cap is not None else None
                ),
                "cap_period_unit_compatibility": "UNVERIFIED",
                "availability_status": (
                    "UNKNOWN_NULL" if getattr(candidate, "availability", None) is None
                    else "RECORDED_NOT_COMPARED_WITH_OCCURRENCE"
                ),
            })
        numeric_differences: list[int] = [
            int(item["numeric_difference_cap_minus_linked_periods_unit_unverified"])
            for item in candidate_evidence
            if item["numeric_difference_cap_minus_linked_periods_unit_unverified"] is not None
        ]
        if not role_candidates:
            capacity_signal = "NO_SAME_SUBJECT_COMPONENT_REFERENCE_FOUND"
        elif numeric_differences and all(int(value) <= 0 for value in numeric_differences):
            capacity_signal = "ALL_REFERENCE_CANDIDATES_NUMERICALLY_AT_OR_ABOVE_STORED_CAP_UNIT_UNVERIFIED"
        elif any(int(value) > 0 for value in numeric_differences):
            capacity_signal = "SOME_REFERENCE_CANDIDATE_NUMERIC_DIFFERENCE_POSITIVE_UNIT_UNVERIFIED"
        else:
            capacity_signal = "STORED_CAPACITY_DATA_UNAVAILABLE"
        recorded_caps = [
            item["stored_weekly_cap_value"]
            for item in candidate_evidence
            if item["stored_weekly_cap_value"] is not None
        ]
        try:
            row_section_id = int(row.get("section_id"))
            if row_section_id < 1:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            row_section_id = None
        section_assignment_count = section_source_assignment_count.get(row_section_id, 0) if row_section_id else 0
        section_source_demand = {
            "section_id": row_section_id,
            "status": (
                "RECORDED_SOURCE_PERIODS_LIMIT_UNVERIFIED"
                if section_assignment_count and not section_source_invalid_count.get(row_section_id, 0)
                else "PARTIAL_SOURCE_PERIODS_INVALID_VALUES"
                if section_assignment_count and section_source_invalid_count.get(row_section_id, 0)
                else "NO_SECTION_ID_OR_ASSIGNMENT_ROWS_IN_DIAGNOSTIC_INPUT"
            ),
            "assignment_row_count": section_assignment_count,
            "recorded_periods_by_component": {
                component: section_source_periods.get(row_section_id, {}).get(component, 0)
                for component in ("L", "T", "P")
            } if row_section_id else None,
            "recorded_total_periods": (
                int(sum(section_source_periods[row_section_id].values())) if row_section_id else None
            ),
            "source_unit_status": "RAW_SECTION_SUBJECT_PERIOD_VALUES_NOT_APPROVED",
            "limit_status": "UNKNOWN_NO_APPROVED_PER_SECTION_LIMIT",
            "schedule_occupancy_status": "UNKNOWN_NO_SCHEDULE_COORDINATES",
        }
        source_state = str(row.get("faculty_state", "")).strip().upper() or "UNSPECIFIED"
        diagnostics.append({
            "canonical_key": str(row.get("canonical_key", "")),
            "section_name": str(row.get("section_name", "")),
            "subject_id": subject_id or None,
            "subject_code": subject_code,
            "component": component,
            "classification": (
                "POTENTIAL_SELF_DIRECTED_REQUIRES_OWNER_CONFIRMATION"
                if is_potential_self_directed else "INSTRUCTIONAL_ASSIGNMENT_UNRESOLVED"
            ),
            "same_subject_component_reference_candidate_ids": role_candidates,
            "same_subject_other_component_reference_ids": other_component_candidates,
            "candidate_workload_evidence": candidate_evidence,
            "candidate_capacity_signal": capacity_signal,
            "section_source_demand_evidence": section_source_demand,
            "qualification_status": "UNKNOWN_NOT_REPRESENTED_IN_SOURCE_SCHEMA",
            "availability_status": "UNKNOWN_OR_NOT_COMPARED_WITH_OCCURRENCE_COORDINATES",
            "section_or_time_conflict_status": "NOT_EVALUATED_NO_SCHEDULE_COORDINATES",
            "root_cause_status": "UNDETERMINED_FROM_AVAILABLE_EVIDENCE",
            "cause_assessment": {
                "source_assignment": {
                    "status": "COMPONENT_FACULTY_REFERENCE_BLANK",
                    "source_state": source_state,
                    "meaning": "The source row has no faculty ID; this alone does not mean no eligible faculty exists.",
                },
                "weekly_workload_limit": {
                    "status": (
                        "NUMERIC_SIGNAL_ONLY_UNITS_AND_FULL_LOAD_UNVERIFIED"
                        if recorded_caps else "NOT_ASSESSABLE_CAP_DATA_MISSING"
                    ),
                    "candidate_ids": role_candidates,
                    "required_to_confirm": [
                        "approved faculty workload limits and relief",
                        "normalized contact-hour-to-period conversion",
                        "all effective-semester teaching loads, including cross-section loads",
                    ],
                },
                "section_teaching_limit": {
                    "status": (
                        "SOURCE_DEMAND_RECORDED_LIMIT_AND_SCHEDULE_OCCUPANCY_UNKNOWN"
                        if section_source_demand["status"] == "RECORDED_SOURCE_PERIODS_LIMIT_UNVERIFIED"
                        else "PARTIAL_SOURCE_DEMAND_LIMIT_AND_SCHEDULE_OCCUPANCY_UNKNOWN"
                        if section_source_demand["status"] == "PARTIAL_SOURCE_PERIODS_INVALID_VALUES"
                        else "NOT_ASSESSABLE_LIMIT_AND_SECTION_LOAD_MISSING"
                    ),
                    "source_demand_evidence": section_source_demand,
                    "required_to_confirm": [
                        "approved per-section teaching limits",
                        "all scheduled or reserved teaching periods for the affected section",
                    ],
                },
                "subject_eligibility": {
                    "status": "NOT_ASSESSABLE_QUALIFICATION_MAP_MISSING",
                    "required_to_confirm": [
                        "owner-approved faculty-to-subject/component qualification mapping",
                    ],
                },
                "faculty_availability": {
                    "status": "NOT_ASSESSABLE_EFFECTIVE_AVAILABILITY_OR_OCCURRENCES_MISSING",
                    "required_to_confirm": [
                        "effective-semester availability for candidate faculty",
                        "candidate timetable coordinates to compare with availability",
                    ],
                },
                "no_eligible_faculty": {
                    "status": "NOT_ESTABLISHED",
                    "meaning": "No eligible faculty can be concluded until qualification, workload, section-limit, and availability evidence are complete.",
                },
            },
            "notes": (
                "Same-subject references and stored weekly caps are diagnostic clues only. "
                "Stored caps are hours while linked assignment demand is periods; their units are not "
                "normalized here. These values do not establish qualification, approval, availability, "
                "relief-adjusted capacity, or the cause of the blank assignment."
            ),
        })

    classification_counts = Counter(row["classification"] for row in diagnostics)
    capacity_signal_counts = Counter(row["candidate_capacity_signal"] for row in diagnostics)
    candidate_ids = {
        candidate_id
        for row in diagnostics
        for candidate_id in row["same_subject_component_reference_candidate_ids"]
    }
    availability_recorded_candidate_count = sum(
        getattr(faculty_by_id.get(candidate_id), "availability", None) is not None
        for candidate_id in candidate_ids
    )
    return {
        "evidence_scope": "Selected institution/year SectionSubject references only",
        "diagnostic_count": len(diagnostics),
        "classification_counts": dict(sorted(classification_counts.items())),
        "candidate_capacity_signal_counts": dict(sorted(capacity_signal_counts.items())),
        "qualification_data_available": False,
        "availability_candidate_count": len(candidate_ids),
        "availability_recorded_candidate_count": availability_recorded_candidate_count,
        "availability_unknown_candidate_count": len(candidate_ids) - availability_recorded_candidate_count,
        "availability_complete": bool(candidate_ids) and availability_recorded_candidate_count == len(candidate_ids),
        "stale_zero_demand_links_count": len(stale_zero_demand_faculty_links),
        "stale_zero_demand_faculty_links": stale_zero_demand_faculty_links,
        "conclusion": "Blank faculty references are not assigned a single cause; eligibility and cause require owner-approved qualification, availability, cap/relief and schedule inputs.",
        "items": diagnostics,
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
    from app.models.multi_faculty_assignment import MultiFacultyAssignment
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
    assignment_ids = [row.id for row in assignments]
    multi_faculty_assignments = list((await db.execute(select(MultiFacultyAssignment).where(
        MultiFacultyAssignment.institution_id == institution_id,
        MultiFacultyAssignment.section_subject_id.in_(assignment_ids) if assignment_ids else MultiFacultyAssignment.id == -1,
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
        try:
            recorded_req = int(row.get("database_requirement_value", -1))
        except (TypeError, ValueError):
            recorded_req = -1
        if fields is None or recorded_req < 0 or int(getattr(assignment, fields[0])) != recorded_req:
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
        if "institution_id" in row and str(row.get("institution_id", "")).strip() not in ("", str(institution_id)):
            raise HTTPException(status_code=422, detail="Cohort snapshot contains rows outside the authenticated institution.")
        cohort = cohorts_by_code.get(code)
        if cohort is None:
            issue("COHORT_NOT_FOUND_IN_TENANT", code, "Combined directive must resolve within this institution.")
            continue
        try:
            source_members = json.loads(row["sections"])
        except (KeyError, TypeError, json.JSONDecodeError):
            source_members = []
        try:
            row_room_id = int(row["room_id"])
            row_attendance = int(row["declared_attendance"])
            row_recorded_cap = int(row["recorded_capacity"])
        except (KeyError, TypeError, ValueError):
            issue("COHORT_SNAPSHOT_MISMATCH", code, "Combined directive numeric fields (room_id, declared_attendance, recorded_capacity) are invalid.")
            continue
        db_members = [cohort.primary_section_name, *(cohort.secondary_section_names or [])]
        if (sorted(str(value).strip() for value in source_members) != sorted(str(value).strip() for value in db_members)
                or cohort.subject_code.strip().casefold() != str(row.get("subject_code", "")).strip().casefold()
                or cohort.designated_room_id != row_room_id
                or cohort.room_capacity_needed != row_attendance):
            issue("COHORT_SNAPSHOT_MISMATCH", code, "Combined directive membership, subject, room or required attendance differs from tenant records.")
        for name in source_members if isinstance(source_members, list) else []:
            if str(name) not in sections_by_name:
                issue("COHORT_SECTION_NOT_FOUND_IN_TENANT", code, "A named combined section is unavailable in this institution and academic period.")
            elif section_name_counts[str(name)] != 1:
                issue("COHORT_SECTION_NAME_AMBIGUOUS", code, "A combined section name maps to multiple section IDs in this academic period.")
        room = rooms_by_id.get(row_room_id)
        if (room is None or room.code.strip().casefold() != str(row.get("room_code", "")).strip().casefold()
                or room.capacity != row_recorded_cap or not room.is_available):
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
        try:
            section_id = int(row["section_id"])
        except (KeyError, TypeError, ValueError):
            policy_evidence.append({"canonical_key": key, "policy_reference": policy_id, "status": "PENDING_OR_SCOPE_MISMATCH", "reason": "Snapshot section_id is not a valid integer."})
            continue
        component = str(row.get("component", "")).strip().upper()
        scoped_section_ids = policy["scope"].get("section_ids", [])
        scoped_components = policy["scope"].get("components", [])
        scope_covers_section = not scoped_section_ids or section_id in scoped_section_ids
        scope_covers_component = not scoped_components or component in scoped_components
        params = policy["parameters"]
        component_periods = params.get("component_contact_periods", {})
        if isinstance(component_periods, dict) and key in component_periods:
            try:
                policy_value_matches = int(component_periods[key]) == int(row.get("approved_contact_periods", -1))
            except (TypeError, ValueError):
                policy_value_matches = False
        elif params.get("unit") == "weekly_periods" and params.get("component_manifest_sha256"):
            try:
                approved_val = int(row.get("approved_contact_periods", -1))
                db_val = int(row.get("database_requirement_value", -2))
                policy_value_matches = approved_val >= 0 and approved_val == db_val
            except (TypeError, ValueError):
                policy_value_matches = False
        else:
            policy_value_matches = False
        valid = (
            policy["institution_id"] == institution_id
            and policy["academic_year_id"] == academic_year_id
            and policy["topic"] == "CREDITS"
            and policy["status"] == "APPROVED"
            and policy["effective_from"] <= policy_as_of <= policy["effective_to"]
            and scope_covers_section
            and scope_covers_component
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
    faculty_diag = diagnose_missing_faculty_references(
        curriculum_rows,
        assignments,
        faculty_by_id=faculty_by_id,
        subjects_by_id=subjects_by_id,
        multi_faculty_assignments=multi_faculty_assignments,
    )
    base_report["faculty_assignment_diagnostics"] = faculty_diag
    strength_values = [getattr(sec, "strength", None) for sec in sections]
    uniform_60_count = sum(1 for val in strength_values if val == 60)
    avail_recorded_count = sum(1 for fac in faculty if getattr(fac, "availability", None))
    base_report["master_data_quality_warnings"] = {
        "sections_uniform_strength_warning": {
            "total_sections": len(sections),
            "uniform_60_count": uniform_60_count,
            "is_uniform_default_60": bool(sections) and uniform_60_count == len(sections),
        },
        "faculty_availability_coverage": {
            "total_faculty": len(faculty),
            "recorded_count": avail_recorded_count,
            "blank_count": len(faculty) - avail_recorded_count,
            "all_blank": bool(faculty) and avail_recorded_count == 0,
        },
        "zero_demand_stale_faculty_links_count": faculty_diag.get("stale_zero_demand_links_count", 0),
        "multi_faculty_assignments_count": len(multi_faculty_assignments),
    }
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
    base_report["owner_decision_queue"] = build_owner_decision_queue(
        base_report, curriculum_rows=curriculum_rows, cohort_rows=cohort_rows,
    )
    base_report["owner_decision_queue_count"] = len(base_report["owner_decision_queue"])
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
    queue_rows = report.get("owner_decision_queue", [])
    queue_fields = [
        "decision_id", "finding_type", "source_reference", "source_provenance", "database_key",
        "owner", "reason", "required_action", "resolution_status", "decision_status",
        "approved_value", "approval_reference", "approved_by", "approved_at", "details_json",
    ]
    with (target / "owner_decision_queue.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=queue_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(queue_rows)
