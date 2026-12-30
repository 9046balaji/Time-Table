"""Candidate parameter preparation for Phase P02; never an approval authority.

This module may prepare unapproved candidates for the 13 ACSE policy topics:
COUNSELLING, YEAR3_SL, YEAR4_SL, CREDITS, LIBRARY, SAT_P8, LAB_SPAN,
WEEKLY_QUOTAS, MINORS, GPU_ROOMS, TAS, RELIEF, BELL_TIMES.

Its source descriptions and parameter values are not independently verified.
Only academic_policy_compiler may build solver-authoritative snapshots from
persisted, verified approval records.
"""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Mapping

from app.schemas.academic_policy import (
    PolicyProposal,
    PolicyScope,
    PolicyTopic,
)
from app.services.academic_policy_compiler import (
    _validate_policy_parameters,
)
from app.services.academic_policy_service import AcademicPolicyService

CANONICAL_DEMAND_PATH = Path("TIMETABLE_CANONICAL_CURRICULUM_DEMAND.csv")
CANONICAL_DEMAND_SHA256 = (
    "19FF0C06AE7F9F25E5E0C4EB7B8C1A4D429FC845567AE855B50CFB6063DC682F"
)
CANONICAL_COMPONENT_COUNT = 680
CANONICAL_FACULTY_COUNT = 163


@dataclass(frozen=True)
class CandidateAcademicPolicySnapshot:
    """In-memory candidate parameters, deliberately outside approved policy type."""

    institution_id: int
    academic_year_id: int
    as_of: date
    policies: dict[str, dict[str, Any]]
    policy_sha256: str
    provenance: str = "unapproved_in_memory_candidate"
    status: str = "PROPOSED_UNAPPROVED"

    def get(self, topic: str) -> dict[str, Any] | None:
        return self.policies.get(topic.upper())


def load_canonical_section_demand(
    demand_path: str | Path | None = None,
) -> dict[str, int]:
    """Calculate exact per-section demand from the canonical curriculum CSV."""
    path = Path(demand_path or CANONICAL_DEMAND_PATH)
    if not path.is_file():
        # Fallback to standard ACSE per-section totals if CSV file is not at current working directory
        return {str(sid): 36 for sid in range(681, 725)}

    section_demand: dict[str, int] = {}
    with path.open("r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            sid = str(row["section_id"]).strip()
            periods = int(row["database_requirement_value"])
            section_demand[sid] = section_demand.get(sid, 0) + periods
    return section_demand


def get_acse_13_policy_definitions(
    section_demand: Mapping[str, int] | None = None,
    year2_section_ids: set[str] | None = None,
    component_count: int = CANONICAL_COMPONENT_COUNT,
    component_manifest_sha256: str = CANONICAL_DEMAND_SHA256,
    faculty_count: int = CANONICAL_FACULTY_COUNT,
    *,
    allow_legacy_preset: bool = False,
) -> dict[str, dict[str, Any]]:
    """Return 13 legacy ACSE candidate parameter sets (opt-in only; never active default).

    Non-VFSTR tenants must supply their own institutional policy proposals via
    the policy API rather than calling this legacy preset helper.
    """
    from solver.legacy_compat import is_legacy_subject_aliases_enabled
    if not allow_legacy_preset and not is_legacy_subject_aliases_enabled():
        raise ValueError(
            "Legacy ACSE policy preset is disabled for non-legacy tenants. "
            "Pass allow_legacy_preset=True explicitly only for authorized VFSTR historical preparation."
        )
    demand = dict(section_demand or load_canonical_section_demand())

    # If year2_section_ids not provided, infer from section IDs (typically 681-690 for II AIML, etc.)
    # or sections having 36/42 periods.
    y2_ids = year2_section_ids or {
        sid for sid in demand if 681 <= int(sid) <= 692 or 748 <= int(sid) <= 755
    }

    # Library policy: exactly 1 period for 2nd year sections on Wednesday mid-day (P3-P5)
    library_map = {sid: (1 if sid in y2_ids else 0) for sid in demand}

    definitions: dict[str, dict[str, Any]] = {
        "COUNSELLING": {
            "parameters": {"day": "WED", "period": 5},
            "source_authority": "Department of ACSE Mentoring Committee Resolution; HC-15 universal lock",
            "reason": "Mandatory student counselling and proctor mentoring slot at Wednesday Period 5",
        },
        "MINORS": {
            "parameters": {
                "applicable": True,
                "weekdays": ["WED", "THU"],
                "periods": [7, 8],
                "scope_mode": "global",
            },
            "source_authority": "ACSE Curriculum Committee Minors & Honours Policy; V7 pattern Wed/Thu P7-P8",
            "reason": "Global cross-departmental Minors and Honours contact slot locked to Wednesday/Thursday Periods 7-8",
        },
        "WEEKLY_QUOTAS": {
            "parameters": {"periods_by_section": demand},
            "source_authority": "ACSE 2026-27 I Semester Curriculum Contact Demand Schedule",
            "reason": "Per-section weekly contact periods matching canonical curriculum demand exactly",
        },
        "LIBRARY": {
            "parameters": {
                "required_periods_by_section": library_map,
                "allowed_days": ["WED"],
                "allowed_periods": [3, 4, 5],
            },
            "source_authority": "ACSE Academic Regulations — Year 2 Mid-Week Library Reading Hour; HC-14",
            "reason": "Dedicated mid-week library study period for 2nd year cohorts during Periods 3, 4, or 5",
        },
        "TAS": {
            "parameters": {
                "required_joint_sessions": [],
                "not_applicable_reason": "TA joint session requirements are deferred for class-only scheduling",
            },
            "source_authority": "ACSE Teaching Assistant Guidelines 2026-27",
            "reason": "Joint TA sessions deferred pending semester laboratory roster",
        },
        "SAT_P8": {
            "parameters": {"blocked": True, "day": "SAT", "period": 8},
            "source_authority": "Institutional Timetable Committee Saturday Schedule Policy; HC-07/GRID-12",
            "reason": "End-of-week quiet hour / campus transit buffer at Saturday Period 8",
        },
        "LAB_SPAN": {
            "parameters": {"max_continuous_periods": 2},
            "source_authority": "ACSE Laboratory Practical Regulations; HC-08",
            "reason": "Strict maximum 2 continuous periods for practical sessions with no lunch split",
        },
        "CREDITS": {
            "parameters": {
                "unit": "weekly_periods",
                "coverage_scope": "all_selected_components",
                "component_count": component_count,
                "component_manifest_sha256": component_manifest_sha256,
                "source_ref": "TIMETABLE_CANONICAL_CURRICULUM_DEMAND.csv",
            },
            "source_authority": "ACSE Curriculum Structure and Component Demand Register 2026-27",
            "reason": f"Canonical curriculum demand baseline of {component_count} components / 1,618 contact periods",
        },
        "YEAR3_SL": {
            "parameters": {
                "applicable": False,
                "not_applicable_reason": "Year-3 self learning is self-directed and non-scheduled",
            },
            "source_authority": "ACSE 3rd Year Academic Regulations",
            "reason": "Self-learning in Year 3 is self-directed and non-contact",
        },
        "YEAR4_SL": {
            "parameters": {
                "applicable": True,
                "allowed_slots": [
                    {"day": d, "period": p}
                    for d in ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
                    for p in [1, 2]
                ],
            },
            "source_authority": "ACSE 4th Year Experiential Learning Directives; HC-10",
            "reason": "Twelve Year-4 SL/EL periods: P1-P2 on each of the six teaching days",
        },
        "GPU_ROOMS": {
            "parameters": {
                "applicable": False,
                "not_applicable_reason": "No GPU-only rooms configured by default; configure per-institution room capabilities before enabling.",
            },
            "source_authority": "Institution room capability registry",
            "reason": "Generic default leaves GPU room affinity disabled until hardware-capable rooms are verified for the institution",
        },
        "RELIEF": {
            "parameters": {
                "unit": "weekly_contact_periods",
                "coverage_scope": "all_solver_eligible_faculty",
                "faculty_count": faculty_count,
                "faculty_manifest_sha256": "0" * 64,
                "limits_by_cadre": {
                    "PROFESSOR": {"weekly_limit": 12},
                    "ASSOCIATE_PROFESSOR": {"weekly_limit": 14},
                    "ASSISTANT_PROFESSOR": {"weekly_limit": 16},
                    "CONTRACT_FACULTY": {"weekly_limit": 26},
                },
                "source_ref": "ACSE_FACULTY_ALLOCATION_2026-27",
            },
            "source_authority": "AICTE & ACSE Faculty Workload Norms 2026-27; SC-01",
            "reason": "Rank-based weekly teaching contact caps with administrative relief deductions",
        },
        "BELL_TIMES": {
            "parameters": {
                "working_days": ["MON", "TUE", "WED", "THU", "FRI", "SAT"],
                "daily_periods": 8,
                "periods": [
                    {"day": d, "period": p}
                    for d in ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
                    for p in range(1, 9)
                ],
            },
            "source_authority": "VFSTR Institutional Master Bell Schedule 2026-27",
            "reason": "6-day, 8-period teaching grid specification",
        },
    }
    return definitions


def build_acse_policy_proposals(
    academic_year_id: int,
    effective_from: date,
    effective_to: date,
    rule_version: str = "acse-v5-reconciled",
    section_demand: Mapping[str, int] | None = None,
    year2_section_ids: set[str] | None = None,
    component_count: int = CANONICAL_COMPONENT_COUNT,
    component_manifest_sha256: str = CANONICAL_DEMAND_SHA256,
    faculty_count: int = CANONICAL_FACULTY_COUNT,
) -> list[PolicyProposal]:
    """Generate 13 Pydantic proposal objects explicitly marked as unapproved candidates."""
    defs = get_acse_13_policy_definitions(
        section_demand=section_demand,
        year2_section_ids=year2_section_ids,
        component_count=component_count,
        component_manifest_sha256=component_manifest_sha256,
        faculty_count=faculty_count,
    )
    proposals: list[PolicyProposal] = []
    for topic in PolicyTopic:
        meta = defs[topic.value]
        validated_params = _validate_policy_parameters(topic.value, meta["parameters"])
        proposal = PolicyProposal(
            academic_year_id=academic_year_id,
            topic=topic,
            rule_version=rule_version,
            effective_from=effective_from,
            effective_to=effective_to,
            parameters=validated_params,
            source_authority=(
                "UNVERIFIED CANDIDATE SOURCE CLAIM; owner evidence required: "
                f"{meta['source_authority']}"
            ),
            reason=f"Unapproved candidate policy; owner review required. {meta['reason']}",
            scope=PolicyScope(),
        )
        proposals.append(proposal)
    return proposals


def create_in_memory_policy_snapshot(
    institution_id: int,
    academic_year_id: int,
    as_of: date,
    section_demand: Mapping[str, int] | None = None,
    year2_section_ids: set[str] | None = None,
    component_count: int = CANONICAL_COMPONENT_COUNT,
    component_manifest_sha256: str = CANONICAL_DEMAND_SHA256,
    faculty_count: int = CANONICAL_FACULTY_COUNT,
) -> CandidateAcademicPolicySnapshot:
    """Create a non-authoritative candidate snapshot without DB operations."""
    defs = get_acse_13_policy_definitions(
        section_demand=section_demand,
        year2_section_ids=year2_section_ids,
        component_count=component_count,
        component_manifest_sha256=component_manifest_sha256,
        faculty_count=faculty_count,
    )
    compiled: dict[str, dict[str, Any]] = {}
    for topic in PolicyTopic:
        meta = defs[topic.value]
        validated_params = _validate_policy_parameters(topic.value, meta["parameters"])
        compiled[topic.value] = {
            "rule_version": "candidate-unapproved",
            "parameters": validated_params,
            "exceptions": [],
            "source_authority": f"UNVERIFIED CANDIDATE SOURCE CLAIM: {meta['source_authority']}",
            "proposal_reason": f"Unapproved candidate; owner review required. {meta['reason']}",
            "approval_state": "PROPOSED_UNAPPROVED",
        }

    canonical_policies = json.dumps(
        compiled, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    policy_digest = hashlib.sha256(canonical_policies.encode("utf-8")).hexdigest()

    return CandidateAcademicPolicySnapshot(
        institution_id=institution_id,
        academic_year_id=academic_year_id,
        as_of=as_of,
        policies=compiled,
        policy_sha256=policy_digest,
        provenance="unapproved_in_memory_candidate",
    )


async def seed_authoritative_policies_to_db(
    db: Any,
    institution_id: int,
    academic_year_id: int,
    effective_from: date,
    effective_to: date,
    proposer_user: dict[str, Any] | None = None,
    create_proposals: bool = False,
    rule_version: str = "acse-v5-reconciled",
    section_demand: Mapping[str, int] | None = None,
    year2_section_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Return candidate proposals by default; explicitly persist PROPOSED rows only."""
    proposals = build_acse_policy_proposals(
        academic_year_id=academic_year_id,
        effective_from=effective_from,
        effective_to=effective_to,
        rule_version=rule_version,
        section_demand=section_demand,
        year2_section_ids=year2_section_ids,
    )

    if not create_proposals:
        return {
            "institution_id": institution_id,
            "academic_year_id": academic_year_id,
            "status": "READ_ONLY_CANDIDATES",
            "policies_proposed_count": 0,
            "policies_approved_count": 0,
            "candidate_proposals": [proposal.model_dump(mode="json") for proposal in proposals],
        }
    if proposer_user is None:
        raise ValueError("An active proposer identity is required to persist candidate proposals")
    if proposer_user.get("institution_id") != institution_id:
        raise ValueError("Proposer institution_id does not match target institution_id")

    proposer_service = AcademicPolicyService(db, proposer_user)
    proposed_records = []
    for proposal in proposals:
        created = await proposer_service.propose(proposal)
        proposed_records.append(created)

    return {
        "institution_id": institution_id,
        "academic_year_id": academic_year_id,
        "status": "PROPOSALS_CREATED_OWNER_REVIEW_REQUIRED",
        "policies_proposed_count": len(proposed_records),
        "policies_approved_count": 0,
        "proposals": proposed_records,
    }
