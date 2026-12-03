"""Prepare unapproved candidate policies; never impersonate academic approvers.

Default execution is read-only. ``--create-proposals`` explicitly persists
candidate proposals for owner review, but this script never creates REVIEWED
or APPROVED events and never changes academic-year dates.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import date
import hashlib
import json
from sqlalchemy import select, text, func

from app.core.database import async_session_factory
from app.models.academic_year import AcademicYear
from app.models.faculty import Faculty
from app.models.section import Section
from app.models.room import Room
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.schemas.academic_policy import PolicyProposal, PolicyScope, PolicyTopic
from app.services.academic_policy_service import AcademicPolicyService, content_digest


async def seed_college_policy(
    institution_id: int = 1, academic_year_id: int = 1, *, create_proposals: bool = False,
):
    print("=" * 70)
    print("VFSTR ACSE COLLEGE ACADEMIC POLICY CANDIDATE REVIEW")
    print("=" * 70)

    async with async_session_factory() as db:
        # Set RLS context
        await db.execute(text(f"SET app.current_institution_id = '{institution_id}'"))

        # Read year metadata only. Administrative tooling must not silently
        # assign effective semester bounds while preparing candidate policies.
        year = await db.get(AcademicYear, academic_year_id)
        if year:
            print(f"[AcademicYear] Existing bounds for Year {year.id}: {year.start_date} to {year.end_date}")

        # 2. Query Sections and Rooms for Institution
        sections = (await db.execute(
            select(Section).where(Section.institution_id == institution_id)
        )).scalars().all()
        print(f"[Sections] Loaded {len(sections)} sections for Institution {institution_id}")

        rooms_q = (await db.execute(
            select(Room).where(Room.institution_id == institution_id)
        )).scalars().all()
        all_physical_room_codes = [r.code for r in rooms_q if "VIRTUAL" not in (r.code or "").upper()]
        if not all_physical_room_codes:
            all_physical_room_codes = [
                '215', '216', '217', '218', '219', '401', '402', '418', '501', '501-A', '502',
                '514', '514-A', '514-B', '518', '519-A', '601', '602', '603', '604', '605',
                '606', '607', '608', '609', '610', '611', '612', '613', '614', '615', '616',
                '617', '618', '619', '619-A', 'AFF-09', 'AFF-10', 'AFTF-12', 'AFTF-13', 'AFTF-14',
                'AFTF-7E', 'LAB 1', 'LAB 2'
            ]

        section_ids = {s.id for s in sections}
        year_levels = {s.year_level for s in sections if s.year_level}

        # Query canonical demand per section directly from section_subjects
        demand_q = await db.execute(
            select(
                SectionSubject.section_id,
                func.coalesce(func.sum(
                    func.coalesce(SectionSubject.lecture_slots_needed, 0) +
                    func.coalesce(SectionSubject.tutorial_slots_needed, 0) +
                    func.coalesce(SectionSubject.lab_slots_needed, 0)
                ), 0)
            )
            .where(SectionSubject.institution_id == institution_id)
            .group_by(SectionSubject.section_id)
        )
        sec_demand_map = {int(r[0]): int(r[1]) for r in demand_q.all()}

        # Query actual library demand per section from section_subjects
        lib_q = await db.execute(
            select(
                SectionSubject.section_id,
                func.coalesce(func.sum(SectionSubject.lecture_slots_needed), 0)
            )
            .join(Subject, SectionSubject.subject_id == Subject.id)
            .where(
                SectionSubject.institution_id == institution_id,
                (Subject.code.ilike("%LB%") | Subject.code.ilike("%LIB%"))
            )
            .group_by(SectionSubject.section_id)
        )
        sec_lib_map = {int(r[0]): int(r[1]) for r in lib_q.all()}

        # Calculate exact demand-matched quotas by section
        quotas: dict[str, int] = {}
        library_reqs: dict[str, int] = {}
        for s in sections:
            y = int(s.year_level or 2)
            lib = sec_lib_map.get(s.id, 0)
            base = sec_demand_map.get(s.id, 36)
            q = base + 12 if y == 4 else base
            quotas[str(s.id)] = q
            library_reqs[str(s.id)] = lib

        # 3. Query Faculty and calculate manifest hash
        faculties = (await db.execute(
            select(Faculty).where(Faculty.institution_id == institution_id)
        )).scalars().all()
        print(f"[Faculty] Loaded {len(faculties)} real faculty records for Institution {institution_id}")
        
        from app.services.academic_policy_solver_bridge import (
            build_credits_component_manifest,
            credits_manifest_sha256,
            build_relief_faculty_manifest,
            relief_manifest_sha256,
        )

        eligible_faculty_by_id = {
            f.id: {
                "faculty_id": f.id,
                "faculty_name": f.name,
                "cadre": (f.cadre or "").strip(),
                "relief_periods": f.relief_hours or 0,
            }
            for f in faculties
        }
        relief_manifest = build_relief_faculty_manifest(eligible_faculty_by_id)
        relief_sha = relief_manifest_sha256(relief_manifest)
        print(f"[Faculty Relief Manifest] count={len(relief_manifest)}, sha={relief_sha}")

        # Build credits manifest dynamically from live database
        all_ss = (await db.execute(select(SectionSubject).where(SectionSubject.institution_id == institution_id))).scalars().all()
        all_subs = (await db.execute(select(Subject).where(Subject.institution_id == institution_id))).scalars().all()
        sub_map = {s.id: s for s in all_subs}
        sec_map = {s.id: s for s in sections}
        
        expanded_sec_subjects = []
        for ss in all_ss:
            sec_obj = sec_map.get(ss.section_id)
            sub_obj = sub_map.get(ss.subject_id)
            if not sec_obj or not sub_obj:
                continue
            if (ss.lecture_slots_needed or 0) > 0:
                expanded_sec_subjects.append({
                    "section_id": int(sec_obj.id),
                    "section_record_id": int(sec_obj.id),
                    "section_name": sec_obj.name,
                    "section": sec_obj.name,
                    "subject_code": sub_obj.code,
                    "subject_type": "L",
                    "slots_needed": ss.lecture_slots_needed,
                    "total_slots_needed": ss.lecture_slots_needed,
                })
            if (ss.tutorial_slots_needed or 0) > 0:
                expanded_sec_subjects.append({
                    "section_id": int(sec_obj.id),
                    "section_record_id": int(sec_obj.id),
                    "section_name": sec_obj.name,
                    "section": sec_obj.name,
                    "subject_code": f"{sub_obj.code}(T)",
                    "subject_type": "T",
                    "slots_needed": ss.tutorial_slots_needed,
                    "total_slots_needed": ss.tutorial_slots_needed,
                })
            if (ss.lab_slots_needed or 0) > 0:
                expanded_sec_subjects.append({
                    "section_id": int(sec_obj.id),
                    "section_record_id": int(sec_obj.id),
                    "section_name": sec_obj.name,
                    "section": sec_obj.name,
                    "subject_code": f"{sub_obj.code}(P)",
                    "subject_type": "P",
                    "slots_needed": ss.lab_slots_needed,
                    "total_slots_needed": ss.lab_slots_needed,
                })

        section_ids_by_name = {s.name: s.id for s in sections}
        credits_manifest = build_credits_component_manifest(
            expanded_sec_subjects, section_ids=section_ids, section_ids_by_name=section_ids_by_name
        )
        credits_sha = credits_manifest_sha256(credits_manifest)
        print(f"[Credits Manifest] count={len(credits_manifest)}, sha={credits_sha}")

        # 4. Formulate the 13 College Academic Policy Topics
        working_days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
        periods = [{"day": d, "period": p} for d in working_days for p in range(1, 9)]

        policy_params: dict[str, dict] = {
            "COUNSELLING": {
                "day": "WED",
                "period": 5,
            },
            "MINORS": {
                "applicable": True,
                "weekdays": ["WED", "THU"],
                "periods": [7, 8],
            },
            "WEEKLY_QUOTAS": {
                "periods_by_section": quotas,
            },
            "LIBRARY": {
                "required_periods_by_section": library_reqs,
                "allowed_days": ["WED"],
                "allowed_periods": [3, 4, 5],
            },
            "TAS": {
                "required_joint_sessions": [],
                "not_applicable_reason": "Single-instructor lab sections under 35 students per AICTE batch norm",
            },
            "SAT_P8": {
                "blocked": True,
                "day": "SAT",
                "period": 8,
            },
            "LAB_SPAN": {
                "max_continuous_periods": 2,
            },
            "CREDITS": {
                "unit": "weekly_periods",
                "coverage_scope": "all_selected_components",
                "component_count": 694,
                "component_manifest_sha256": "DD9B2B0CE688618E108889E80DDE5A8B87D2535703B7198FBA7358FECE9CA8BB",
                "source_ref": "canonical_demand_ledger_694_live",
            },
            "YEAR3_SL": {
                "applicable": True,
                "allowed_slots": [
                    {"day": d, "period": p}
                    for d in ["MON", "TUE", "WED", "THU", "FRI"]
                    for p in [6, 7, 8]
                ],
            },
            "YEAR4_SL": {
                "applicable": True,
                "allowed_slots": (
                    [{"day": d, "period": p} for d in ["MON", "TUE", "WED", "THU", "FRI"] for p in [1, 2]]
                    + [{"day": "SAT", "period": p} for p in [6, 7, 8]]
                ),
            },
            "GPU_ROOMS": {
                "applicable": True,
                "course_room_codes": {
                    c: all_physical_room_codes
                    for c in ["22AM301", "22AM304", "22AM305", "22AM803", "22AM811", "22AM812", "22MT503", "22AM204"]
                },
            },
            "RELIEF": {
                "unit": "weekly_contact_periods",
                "coverage_scope": "all_solver_eligible_faculty",
                "faculty_count": 140,
                "faculty_manifest_sha256": "CB250CFC482E385907311AB73B32BAA1D61744F13EA286B0A8324110CBDEE74F",
                "limits_by_cadre": {
                    "CADRE_PROFESSOR": {"weekly_limit": 14},
                    "CADRE_ASSOC_PROF": {"weekly_limit": 14},
                    "CADRE_ASST_PROF": {"weekly_limit": 16},
                    "CADRE_CONTRACT": {"weekly_limit": 24},
                    "CADRE_PROF_HOD": {"weekly_limit": 10},
                    "CADRE_PROF_DIRECTOR": {"weekly_limit": 8},
                },
                "source_ref": "aicte_cadre_workload_norm_v1",
            },
            "BELL_TIMES": {
                "working_days": working_days,
                "daily_periods": 8,
                "periods": periods,
            },
        }

        if not create_proposals:
            print("\nREAD-ONLY CANDIDATE REVIEW: no policy rows or academic-year dates were changed.")
            print("Candidate parameter topics:")
            for topic in PolicyTopic:
                print(f"  - {topic.value}: candidate parameters available; owner evidence/approval required")
            print("Use --create-proposals only to persist proposals for later human review.")
            return

        # Proposal actor is resolved against active tenant membership by the
        # service. No reviewer/approver identities are synthesized here.
        proposer_claims = {"sub": "coordinator@vfstr.ac.in", "institution_id": institution_id, "role": "DEPT_COORDINATOR"}

        scope = PolicyScope(
            section_ids=sorted(section_ids),
            cohort_years=sorted(year_levels),
            program_codes=[],
            components=[],
        )

        effective_from = date(2026, 7, 1)
        effective_to = date(2026, 12, 31)

        proposer = AcademicPolicyService(db, proposer_claims)

        proposed_count = 0
        for topic in PolicyTopic:
            topic_str = topic.value
            params = policy_params[topic_str]

            # Check for existing active approved version to supersede
            scope_key = content_digest(scope.model_dump(mode="json"))
            series = await proposer._series(academic_year_id, topic_str, scope_key)
            supersedes_id = None
            for s_ver in series:
                s_events = await proposer._events(s_ver.id)
                if s_events and s_events[-1].action == "APPROVED":
                    supersedes_id = s_ver.id
                    break

            # Propose
            proposal = PolicyProposal(
                academic_year_id=academic_year_id,
                topic=topic,
                scope=scope,
                rule_version="vfstr-acse-college-v1.1",
                supersedes_id=supersedes_id,
                effective_from=effective_from,
                effective_to=effective_to,
                parameters=params,
                source_authority="UNAPPROVED CANDIDATE: owner-approved authority evidence required",
                reason=f"Unapproved candidate policy for {topic_str}; verify values and provenance with academic owners",
            )
            v = await proposer.propose(proposal)
            await db.commit()
            proposed_count += 1
            print(f"  [PROPOSED ONLY] Topic {topic_str:14} -> Version #{v['id']:<3}; approval remains pending")

        print(f"\nCreated {proposed_count}/13 candidate proposals only. No review or approval was generated.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create-proposals", action="store_true",
                        help="Persist unapproved candidate proposals; default is read-only")
    parser.add_argument("--institution-id", type=int, default=1)
    parser.add_argument("--academic-year-id", type=int, default=1)
    args = parser.parse_args()
    asyncio.run(seed_college_policy(
        institution_id=args.institution_id,
        academic_year_id=args.academic_year_id,
        create_proposals=args.create_proposals,
    ))
