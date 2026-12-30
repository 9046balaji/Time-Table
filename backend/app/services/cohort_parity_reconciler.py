"""
Cohort Parity Reconciler Service (OG-02).

Analyzes combined cohort directives against live section_subjects to discover
exact course-code presence and shared-course candidates requiring academic review.
Operates strictly read-only on tenant database tables.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass
class CohortReconciliationFinding:
    directive_code: str
    target_subject_code: str
    target_subject_name: Optional[str]
    primary_section: str
    secondary_sections: List[str]
    status: str  # "PASS", "REVIEW_REQUIRED", "CURRICULUM_MISMATCH"
    shared_courses_found: List[str] = field(default_factory=list)
    recommended_aligned_code: Optional[str] = None
    notes: str = ""


class CohortParityReconciler:
    """Reports course presence without deciding academic course equivalence."""

    @classmethod
    async def reconcile_cohort_directives(
        cls,
        db: AsyncSession,
        institution_id: int = 1,
    ) -> Dict[str, Any]:
        """Read-only, deterministic source diagnostics scoped to one institution."""
        if isinstance(institution_id, bool) or not isinstance(institution_id, int) or institution_id <= 0:
            raise ValueError("institution_id must be a positive integer")

        # Fetch active directives
        res = await db.execute(text("""
            SELECT cc.id, cc.code, cc.primary_section_name, cc.secondary_section_names,
                   cc.subject_code, sub.full_name as subject_name
            FROM combined_cohorts cc
            LEFT JOIN subjects sub ON LOWER(sub.code) = LOWER(cc.subject_code) AND sub.institution_id = :inst_id
            WHERE cc.institution_id = :inst_id AND cc.is_active = true
            ORDER BY cc.code
        """), {"inst_id": institution_id})
        cohorts = res.fetchall()

        # Load all member curricula in one round trip instead of querying once
        # per section in the nested directive/member loop below.
        all_member_names: List[str] = []
        for cohort in cohorts:
            if not isinstance(cohort.primary_section_name, str) or not cohort.primary_section_name.strip():
                raise ValueError(f"Invalid primary member for directive {cohort.code}")
            secondary = (
                json.loads(cohort.secondary_section_names)
                if isinstance(cohort.secondary_section_names, str)
                else (cohort.secondary_section_names or [])
            )
            if not isinstance(secondary, list) or not all(
                isinstance(name, str) and name.strip() for name in secondary
            ):
                raise ValueError(f"Invalid secondary members for directive {cohort.code}")
            all_member_names.extend([cohort.primary_section_name, *secondary])
        normalized_member_names = sorted({name.strip().casefold() for name in all_member_names})
        courses_by_section: Dict[str, Dict[str, str]] = {}
        if normalized_member_names:
            member_courses_query = text("""
                SELECT sec.name AS section_name, sub.code, sub.full_name
                FROM sections sec
                JOIN section_subjects ss ON sec.id = ss.section_id
                JOIN subjects sub ON sub.id = ss.subject_id
                WHERE LOWER(sec.name) IN :section_names
                  AND sec.institution_id = :inst_id AND sec.is_active = true
                  AND ss.institution_id = :inst_id AND sub.institution_id = :inst_id
                  AND (ss.lecture_slots_needed > 0 OR ss.tutorial_slots_needed > 0 OR ss.lab_slots_needed > 0)
            """).bindparams(bindparam("section_names", expanding=True))
            course_rows = await db.execute(
                member_courses_query,
                {"section_names": normalized_member_names, "inst_id": institution_id},
            )
            for row in course_rows.fetchall():
                section_key = str(row.section_name).strip().casefold()
                courses_by_section.setdefault(section_key, {})[row.code] = row.full_name

        findings: List[CohortReconciliationFinding] = []
        passing_count = 0
        aligned_count = 0
        unaligned_count = 0

        for c in cohorts:
            sec_names = (
                json.loads(c.secondary_section_names)
                if isinstance(c.secondary_section_names, str)
                else (c.secondary_section_names or [])
            )
            if not isinstance(sec_names, list) or not all(isinstance(name, str) and name.strip() for name in sec_names):
                raise ValueError(f"Invalid secondary members for directive {c.code}")
            all_members = list(dict.fromkeys([c.primary_section_name] + sec_names))

            # All member course rows were fetched in one tenant-scoped query.
            member_courses = {
                member: courses_by_section.get(member.strip().casefold(), {})
                for member in all_members
            }

            target_cf = str(c.subject_code or "").strip().casefold()
            # Check exact code match (case-insensitive) across all members
            exact_match = len(all_members) >= 2 and all(
                any(str(code).strip().casefold() == target_cf for code in member_courses[m])
                for m in all_members
            )
            if exact_match:
                passing_count += 1
                findings.append(CohortReconciliationFinding(
                    directive_code=c.code,
                    target_subject_code=c.subject_code,
                    target_subject_name=c.subject_name,
                    primary_section=c.primary_section_name,
                    secondary_sections=sec_names,
                    status="PASS",
                    shared_courses_found=[c.subject_code],
                    recommended_aligned_code=c.subject_code,
                    notes="Exact course code present in all member sections.",
                ))
                continue

            # Find intersection of courses across all members
            member_code_sets = [set(member_courses[m].keys()) for m in all_members]
            shared_codes = sorted(set.intersection(*member_code_sets)) if len(member_code_sets) >= 2 else []

            # Filter out generic/legacy institutional codes from recommendation
            from solver.legacy_compat import is_legacy_subject_aliases_enabled
            institutional_codes = (
                {"22CN001", "22LB001", "22SL401", "22OE301", "22MH301"}
                if is_legacy_subject_aliases_enabled()
                else {"LIB", "LIBRARY", "COUNSELLING", "MENTORING", "SL", "OE", "MINORS", "HONORS"}
            )
            academic_shared = [code for code in shared_codes if code.strip().upper() not in institutional_codes]

            if academic_shared:
                aligned_count += 1
                findings.append(CohortReconciliationFinding(
                    directive_code=c.code,
                    target_subject_code=c.subject_code,
                    target_subject_name=c.subject_name,
                    primary_section=c.primary_section_name,
                    secondary_sections=sec_names,
                    status="REVIEW_REQUIRED",
                    shared_courses_found=academic_shared,
                    recommended_aligned_code=None,
                    notes=f"Shared courses are review candidates only. No equivalence to {c.subject_code} is established; do not inject them into solver directives.",
                ))
            else:
                unaligned_count += 1
                findings.append(CohortReconciliationFinding(
                    directive_code=c.code,
                    target_subject_code=c.subject_code,
                    target_subject_name=c.subject_name,
                    primary_section=c.primary_section_name,
                    secondary_sections=sec_names,
                    status="CURRICULUM_MISMATCH",
                    shared_courses_found=[],
                    recommended_aligned_code=None,
                    notes=f"No common academic course found across members {all_members}.",
                ))

        return {
            "total_directives": len(cohorts),
            "exact_pass_count": passing_count,
            "aligned_by_curriculum_count": 0,
            "review_required_count": aligned_count,
            "academic_equivalence_approved": False,
            "unaligned_count": unaligned_count,
            "findings": [
                {
                    "directive_code": f.directive_code,
                    "target_code": f.target_subject_code,
                    "target_name": f.target_subject_name,
                    "primary_section": f.primary_section,
                    "secondary_sections": f.secondary_sections,
                    "status": f.status,
                    "shared_courses": f.shared_courses_found,
                    "recommended_aligned_code": f.recommended_aligned_code,
                    "notes": f.notes,
                }
                for f in findings
            ],
        }
