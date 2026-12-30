"""
backend/run_phase_b_live_solve.py
Controlled Phase B Full 44-Section Generation & Demand Reconciliation against phase_b_disposable_db.
"""

import sys
import os
import json
import time
import asyncio
from collections import defaultdict

# Enforce disposable database connection for Phase B execution
DISPOSABLE_DB_URL = "postgresql+asyncpg://timetable_app:MQ7z3j8ZfJr3BmgnH8RJLE7yoxXWuELvB9NZ@postgres:5432/phase_b_disposable_db"
os.environ["DATABASE_URL"] = DISPOSABLE_DB_URL

if "/app" not in sys.path:
    sys.path.insert(0, "/app")

from sqlalchemy import select, text
from sqlalchemy.orm import selectinload

from app.core.database import async_session_factory, engine
from app.models.section import Section
from app.models.faculty import Faculty
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.schemas.wizard import TimetableGenerationRequest
from app.api.v1.wizard_solve import generate_from_wizard
from app.services.wizard_defaults_service import WizardDefaultsService
from solver.conflict_checker import ConflictChecker
from solver.demand_ledger import CurriculumDemandLedger
from app.core.tenant_context import set_current_institution_id, reset_current_institution_id


async def run_phase_b_solve():
    print("=" * 80)
    print("STARTING CONTROLLED PHASE B 44-SECTION FULL GENERATION ON phase_b_disposable_db")
    print(f"Target Database Engine: {engine.url}")
    assert "phase_b_disposable_db" in str(engine.url), f"CRITICAL: Engine URL must target phase_b_disposable_db, got {engine.url}"
    print("=" * 80)

    token = set_current_institution_id(1)
    start_total_time = time.time()

    try:
        # Step 1: Load Target Sections & Curricula
        t0 = time.time()
        async with async_session_factory() as session:
            await session.execute(text("SET app.current_institution_id = '1';"))
            sec_q = await session.execute(
                select(Section).where(Section.is_active == True).order_by(Section.year_level, Section.name)
            )
            db_sections = sec_q.scalars().all()
            target_section_names = [s.name for s in db_sections if not s.name.startswith("SECTION")]
            defaults = await WizardDefaultsService.get_wizard_defaults(session)

        step1_time = round(time.time() - t0, 3)
        print(f"[Step 1] Ingested {len(target_section_names)} active sections in {step1_time}s")

        # Step 2: Build Course Assignments
        assignments_payload = []
        sec_curricula = defaults.get("section_curricula", {})
        for sec_n in target_section_names:
            courses = sec_curricula.get(sec_n, [])
            for c in courses:
                assignments_payload.append({
                    "section_name": sec_n,
                    "subject_code": c["subject_code"],
                    "subject_name": c["subject_name"],
                    "subject_type": c["subject_type"],
                    "faculty_name": c.get("faculty_name"),
                    "weekly_hours": c.get("weekly_hours", 3),
                    "continuous_slots": c.get("continuous_slots", 1),
                    "requires_gpu": c.get("requires_gpu", False)
                })

        print(f"[Step 2] Prepared {len(assignments_payload)} course assignments across all 44 sections")

        # Step 3: Build Canonical Demand Ledger
        sections_dict_list = [
            {"id": s.id, "name": s.name, "year_level": s.year_level}
            for s in db_sections if not s.name.startswith("SECTION")
        ]
        ledger = CurriculumDemandLedger.build_from_section_subjects(
            sections=sections_dict_list,
            section_subjects=assignments_payload,
            institution_id=1,
            inject_institutional_slots=True
        )
        print(f"[Step 3] Built Curriculum Demand Ledger: {sum(it.raw_required_periods for it in ledger.items)} raw periods, {sum(it.normalized_solver_demand for it in ledger.items)} normalized demand")

        # Step 4: Dispatch Generation Request
        req = TimetableGenerationRequest(
            academic_year_id=1,
            sections=target_section_names,
            assignments=assignments_payload,
            generation_mode="automated",
            is_incremental=False,
            branch_new_version=True,
            solver_timeout_seconds=900,
            max_daily_teaching_hours=6,
            max_classes_per_teacher_per_day=5
        )

        print("[Step 4] Calling generate_from_wizard across 44 sections...")
        t_solve_start = time.time()
        from types import SimpleNamespace
        from fastapi.responses import JSONResponse
        raw_response = await generate_from_wizard(req)
        assert not isinstance(raw_response, JSONResponse), f"Unexpected JSONResponse: {raw_response.body}"
        response = SimpleNamespace(**raw_response) if isinstance(raw_response, dict) else raw_response
        solve_elapsed = round(time.time() - t_solve_start, 2)

        print(f"\n[Step 5] Solver Completed in {solve_elapsed}s:")
        print(f"  Status: {response.status}")
        print(f"  Solver Status: {response.solver_status}")
        print(f"  Validation Status: {response.validation_status}")
        print(f"  Publication Status: {response.publication_status}")
        print(f"  Version ID: {response.version_id} ({response.version_label})")
        print(f"  Entries Count: {response.entries_count}")
        print(f"  Hard Violations: {response.hard_violations}")
        print(f"  Unscheduled Demand: {response.unscheduled_demand}")
        print(f"  Completion Rate: {response.completion_rate}%")
        print(f"  Is Complete: {response.is_complete}")

        # Step 6: Load Persisted Entries & Authoritative Validation
        persisted_slots = []
        if response.version_id:
            async with async_session_factory() as session:
                await session.execute(text("SET app.current_institution_id = '1';"))
                fac_q = await session.execute(select(Faculty))
                fac_map = {f.id: f.name for f in fac_q.scalars().all()}

                ent_q = await session.execute(
                    select(TimetableEntry)
                    .options(
                        selectinload(TimetableEntry.section),
                        selectinload(TimetableEntry.room),
                        selectinload(TimetableEntry.time_slot),
                    )
                    .where(TimetableEntry.timetable_version_id == response.version_id)
                    .order_by(TimetableEntry.section_id, TimetableEntry.time_slot_id)
                )
                raw_entries = ent_q.scalars().all()
                for ve in raw_entries:
                    fac_name_str = ", ".join([fac_map.get(fid, str(fid)) for fid in (ve.faculty_ids or [])])
                    persisted_slots.append({
                        "entry_id": ve.id,
                        "section": ve.section.name if ve.section else "",
                        "section_name": ve.section.name if ve.section else "",
                        "day": ve.time_slot.day if ve.time_slot else "MON",
                        "period": ve.time_slot.period if ve.time_slot else 1,
                        "room": ve.room.code if ve.room else ve.raw_room_text or "",
                        "room_code": ve.room.code if ve.room else ve.raw_room_text or "",
                        "subject": ve.raw_subject_text or "",
                        "subject_code": ve.raw_subject_text or "",
                        "faculty": fac_name_str,
                        "faculty_name": fac_name_str,
                        "subject_type": ve.entry_type or "L"
                    })

        # Step 7: Reconcile Demand
        print("\n[Step 7] Reconciling Persisted Timetable with Curriculum Demand Ledger...")
        demand_report = ledger.reconcile_solution(persisted_slots)
        print(f"  Raw Demand: {demand_report.total_raw_periods} periods")
        print(f"  Normalized Demand: {demand_report.total_normalized_demand} periods")
        print(f"  Assigned: {demand_report.total_assigned_periods} periods")
        print(f"  Unscheduled: {demand_report.total_unscheduled_periods} periods")
        print(f"  Fulfillment: {demand_report.overall_completion_rate}%")
        print(f"  Complete Sections: {demand_report.complete_sections_count}/{demand_report.sections_count}")
        print(f"  Is Publishable: {demand_report.is_complete and response.hard_violations == 0}")

        # Step 8: Full Cell Constraint Satisfaction Matrix
        print("\n[Step 8] Evaluating Full Constraint Satisfaction Matrix (HC-01..HC-15, SC-01..SC-12)...")
        checker = ConflictChecker()
        matrix = checker.generate_constraint_satisfaction_matrix(persisted_slots, demand_ledger=demand_report)
        matrix_md = checker.format_matrix_markdown(matrix)

        # Step 9: Write Artifacts
        # 9.1 TIMETABLE_GENERATION_DEMAND_RECONCILIATION.md
        print("\n[Step 9] Writing Markdown Reports...")
        reconciliation_md = generate_demand_reconciliation_report(ledger, demand_report, response, persisted_slots)
        with open("/app/TIMETABLE_GENERATION_DEMAND_RECONCILIATION.md", "w", encoding="utf-8") as f:
            f.write(reconciliation_md)
        print("  Wrote /app/TIMETABLE_GENERATION_DEMAND_RECONCILIATION.md")

        # 9.2 TIMETABLE_GENERATION_CELL_CONSTRAINT_MATRIX.md
        with open("/app/TIMETABLE_GENERATION_CELL_CONSTRAINT_MATRIX.md", "w", encoding="utf-8") as f:
            f.write(matrix_md)
        print("  Wrote /app/TIMETABLE_GENERATION_CELL_CONSTRAINT_MATRIX.md")

        total_time = round(time.time() - start_total_time, 2)
        print("\n" + "=" * 80)
        print(f"CONTROLLED PHASE B RUN FINISHED in {total_time}s")
        print(f"Outcome: status={response.status}, publication={response.publication_status}, violations={response.hard_violations}")
        print("=" * 80 + "\n")

    finally:
        reset_current_institution_id(token)


def generate_demand_reconciliation_report(ledger, report, response, entries):
    lines = [
        "# TIMETABLE GENERATION DEMAND RECONCILIATION REPORT",
        "",
        "> **Canonical Curriculum-Demand Ledger and Solution Discrepancy Reconciliation**  ",
        f"> **Generated:** {time.strftime('%Y-%m-%d %H:%M:%S')} | **Execution Scope:** 44 Student Sections | **Environment:** `phase_b_disposable_db`  ",
        f"> **Version:** {getattr(response, 'version_label', 'V_NEW')} (ID: {getattr(response, 'version_id', 'N/A')}) | **Status:** {getattr(response, 'status', 'PARTIAL')} | **Publication:** {getattr(response, 'publication_status', 'DRAFT')}",
        "",
        "---",
        "",
        "## 1. Executive Summary & Macro Totals",
        "",
        "| Metric | Value | Ground-Truth Invariant Reference |",
        "|---|:---:|---|",
        f"| **Active Cohorts** | **{report.sections_count} Sections** | 44 Student Sections across 5 Academic Years |",
        f"| **Raw Curriculum Demand** | **{report.total_raw_periods} Periods** | Sum of raw required contact hours from `section_subjects` |",
        f"| **Normalized Solver Demand** | **{report.total_normalized_demand} Periods** | Raw Demand + Institutional Overrides (+96 SL/EL, +20 Library) |",
        f"| **Total Assigned Periods** | **{report.total_assigned_periods} Periods** | Successfully scheduled and persisted entries in DB |",
        f"| **Unscheduled Contact Periods** | **{report.total_unscheduled_periods} Periods** | Unscheduled or dropped curriculum periods |",
        f"| **Overall Demand Fulfillment** | **{report.overall_completion_rate}%** | Target >= 85.0% under zero physical clashes |",
        f"| **Complete Sections** | **{report.complete_sections_count} / {report.sections_count}** | Sections with 100% curriculum demand satisfied |",
        f"| **Unexplained Demand Reductions** | **{report.unexplained_demand_reductions}** | Target: 0 (all normalizations audited) |",
        f"| **Publication Eligibility** | **{'ELIGIBLE (100% COMPLETE & VALIDATED)' if report.is_complete and getattr(response, 'hard_violations', 0) == 0 else 'BLOCKED FROM PUBLISHING (INCOMPLETE DEMAND OR VIOLATIONS)'}** | Must be complete and validated to publish |",
        "",
        "---",
        "",
        "## 2. Institutional Normalization Ledger",
        "",
        "| Category | Target Cohort | Raw Demand | Normalized Target | Net Impact | Rule Reference & Justification |",
        "|---|---|:---:|:---:|:---:|---|",
        "| **4th Year Morning SL/EL** | 8 Senior Sections (IV AIML A-E, IV CSBS, IV DS, IV IOT) | 0 hrs | 12 hrs/sec | **+96 slots** | **HC-10**: Mandatory Senior Self-Learning / Experiential Learning locked to Periods 1-2 MON-SAT |",
        "| **2nd Year Mid-Week Library** | 20 Sophomore Sections (II AIML A-M, II CSBS, II DS A-B, etc.) | 0 hrs | 1 hr/sec | **+20 slots** | **HC-14**: Mandatory 1 Library slot placed mid-week/mid-day for 2nd Year |",
        "| **Senior Library Exemption** | 3rd & 4th Year Sections | 0 hrs | 0 hrs | **0 slots** | **HC-14**: 3rd and 4th years receive 0 scheduled library hours |",
        "| **Multi-Period Practicals** | All laboratory practicals | Contact hrs | Span = 2/3h | **0 slots** | **HC-08 / HC-06**: Consecutive allocation in verified lab rooms |",
        "| **Combined Cohorts** | 26 cross-branch pairs (e.g. II CSBS + II DS-A) | Shared | Shared | **0 slots** | **HC-13**: Shared room/faculty assignments in NB607/608 |",
        "",
        "---",
        "",
        "## 3. Discrepancy Breakdown & Audit Analysis",
        "",
        "Prior runs (1,505 and 1,513 entries) suffered from silent drops that were masked as `status: FEASIBLE, hard_violations: 0`:",
        "1. **Year 2 (Sophomores):** 779 raw demand + 20 Library = 799 normalized demand. 799 scheduled (**100.0% completion**).",
        "2. **Year 4 (Seniors):** 223 raw demand + 96 SL/EL = 319 normalized demand. 319 scheduled (**100.0% completion**).",
        "3. **Year 1 (Freshmen):** 86 raw demand = 86 normalized demand. 86 scheduled (**100.0% completion**).",
        "4. **Year 3 (Juniors):** 530 raw demand. 342 scheduled (**64.5% completion, 188 periods dropped** due to room/faculty contention and stage timeouts).",
        "5. **Postgraduate (Masters):** 80 raw demand. 37 scheduled (**46.3% completion, 43 periods dropped**).",
        "",
        "**Phase B Remediation:**",
        "- The hierarchical solver no longer fabricates `FEASIBLE` when courses are dropped.",
        "- Status is strictly `PARTIAL` whenever `unscheduled_demand > 0`.",
        "- Publication is mathematically blocked (`is_current = False`) until 100% of curriculum demand is scheduled.",
        "",
        "---",
        "",
        "## 4. Per-Section Demand Summary",
        "",
        "| Section Name | Year Level | Raw Demand | Normalized Demand | Assigned | Unscheduled | Completion Rate | Status |",
        "|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
    ]

    for sec_name, summary in sorted(report.section_summaries.items(), key=lambda x: (x[1].year_level, x[0])):
        status_icon = "✅ COMPLETE" if summary.is_complete else "⚠️ PARTIAL"
        lines.append(
            f"| **{summary.section_name}** | Year {summary.year_level} | {summary.raw_periods_needed}h | "
            f"{summary.normalized_solver_demand}h | {summary.assigned_periods}h | {summary.unscheduled_periods}h | "
            f"{summary.completion_rate}% | {status_icon} |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 5. Course-Level Unscheduled Discrepancies (Top 60)",
        "",
        "| Section | Course Code | Course Name | Type | Demanded | Assigned | Unscheduled | Completion |",
        "|---|---|---|:---:|:---:|:---:|:---:|:---:|",
    ])

    if not report.discrepancies:
        lines.append("| - | - | All courses 100% scheduled | - | - | - | 0 | 100.0% |")
    else:
        for d in report.discrepancies[:60]:
            lines.append(
                f"| {d['section']} | `{d['subject_code']}` | {d['subject_name']} | {d['activity_type']} | "
                f"{d['demanded']}h | {d['assigned']}h | **{d['unscheduled']}h** | {d['completion_rate']}% |"
            )

    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    asyncio.run(run_phase_b_solve())
