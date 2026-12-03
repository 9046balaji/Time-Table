import asyncio
import json
from datetime import date
from sqlalchemy import select, text
from app.core.database import async_session_factory
from app.models.section import Section
from app.models.room import Room
from app.models.faculty import Faculty
from app.models.time_slot import TimeSlot
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.services.academic_policy_compiler import (
    compile_approved_policy_snapshot,
    resolve_policy_scope_dimensions,
)
from app.services.academic_policy_solver_bridge import (
    policy_topic_execution_coverage,
    build_credits_component_manifest,
    credits_manifest_sha256,
    build_relief_faculty_manifest,
    relief_manifest_sha256,
)

async def test_manifests():
    async with async_session_factory() as db:
        await db.execute(text("SET app.current_institution_id = '1'"))
        
        # 1. Sections
        sections_q = await db.execute(select(Section).where(Section.institution_id == 1))
        db_secs = sections_q.scalars().all()
        sec_ids = {s.id for s in db_secs}
        section_ids_by_name = {s.name: s.id for s in db_secs}
        section_years_by_id = {s.id: s.year_level for s in db_secs if s.year_level is not None}
        section_enrollments_by_id = {s.id: s.strength or 60 for s in db_secs}
        
        # 2. Rooms
        rooms_q = await db.execute(select(Room).where(Room.institution_id == 1))
        rooms_list = [{"id": r.id, "name": r.code, "code": r.code, "capacity": r.capacity, "room_type": r.room_type} for r in rooms_q.scalars().all()]
        
        # 3. Faculty
        fac_q = await db.execute(select(Faculty).where(Faculty.institution_id == 1))
        all_fac = fac_q.scalars().all()
        fac_id_to_name = {f.id: f.name for f in all_fac}
        eligible_faculty_by_id = {
            f.id: {
                "faculty_id": f.id,
                "faculty_name": f.name,
                "cadre": (f.cadre or "").strip(),
                "relief_periods": f.relief_hours or 0,
            }
            for f in all_fac
        }
        
        # Build relief manifest
        relief_manifest = build_relief_faculty_manifest(eligible_faculty_by_id)
        relief_sha = relief_manifest_sha256(relief_manifest)
        print(f"Computed RELIEF manifest: count={len(relief_manifest)}, sha={relief_sha}")
        
        # 4. Section subjects expanded like wizard_solve
        ss_q = await db.execute(select(SectionSubject).where(SectionSubject.institution_id == 1))
        all_ss = ss_q.scalars().all()
        
        sub_q = await db.execute(select(Subject).where(Subject.institution_id == 1))
        sub_map = {sub.id: sub for sub in sub_q.scalars().all()}
        
        sec_db_subjects = {}
        for ss in all_ss:
            sec_obj = next((s for s in db_secs if s.id == ss.section_id), None)
            sub_obj = sub_map.get(ss.subject_id)
            if not sec_obj or not sub_obj:
                continue
            s_name = sec_obj.name
            sub_code = sub_obj.code
            sub_full_name = sub_obj.full_name
            
            # L
            if (ss.lecture_slots_needed or 0) > 0:
                sec_db_subjects.setdefault(s_name, []).append({
                    "section_id": int(sec_obj.id),
                    "section_record_id": int(sec_obj.id),
                    "section_name": s_name,
                    "section": s_name,
                    "section_subject_record_id": int(ss.id),
                    "subject_record_id": int(sub_obj.id),
                    "activity_type": "L",
                    "subject_code": sub_code,
                    "gpu_required": bool(getattr(sub_obj, "gpu_required", False)),
                    "subject_name": sub_full_name,
                    "subject_type": "L",
                    "slots_needed": ss.lecture_slots_needed,
                    "total_slots_needed": ss.lecture_slots_needed,
                    "faculty_name": fac_id_to_name.get(ss.lecture_faculty_id, "TBD"),
                    "faculty_id": ss.lecture_faculty_id,
                    "continuous_slots": 1,
                    "co_faculty": [],
                })
            # T
            if (ss.tutorial_slots_needed or 0) > 0:
                sec_db_subjects.setdefault(s_name, []).append({
                    "section_id": int(sec_obj.id),
                    "section_record_id": int(sec_obj.id),
                    "section_name": s_name,
                    "section": s_name,
                    "section_subject_record_id": int(ss.id),
                    "subject_record_id": int(sub_obj.id),
                    "activity_type": "T",
                    "subject_code": f"{sub_code}(T)",
                    "gpu_required": bool(getattr(sub_obj, "gpu_required", False)),
                    "subject_name": f"{sub_full_name} (Tutorial)",
                    "subject_type": "T",
                    "slots_needed": ss.tutorial_slots_needed,
                    "total_slots_needed": ss.tutorial_slots_needed,
                    "faculty_name": fac_id_to_name.get(ss.tutorial_faculty_id, "TBD"),
                    "faculty_id": ss.tutorial_faculty_id,
                    "continuous_slots": 1,
                    "co_faculty": [],
                })
            # P
            if (ss.lab_slots_needed or 0) > 0:
                sec_db_subjects.setdefault(s_name, []).append({
                    "section_id": int(sec_obj.id),
                    "section_record_id": int(sec_obj.id),
                    "section_name": s_name,
                    "section": s_name,
                    "section_subject_record_id": int(ss.id),
                    "subject_record_id": int(sub_obj.id),
                    "activity_type": "P",
                    "subject_code": f"{sub_code}(P)",
                    "gpu_required": bool(getattr(sub_obj, "gpu_required", False)),
                    "subject_name": f"{sub_full_name} (Lab)",
                    "subject_type": "P",
                    "slots_needed": ss.lab_slots_needed,
                    "total_slots_needed": ss.lab_slots_needed,
                    "faculty_name": fac_id_to_name.get(ss.lab_lead_faculty_id, "TBD"),
                    "faculty_id": ss.lab_lead_faculty_id,
                    "continuous_slots": 2,
                    "co_faculty": [],
                })
                
        # Flatten into section_subjects list
        section_subjects = []
        for s_name in sorted(sec_db_subjects.keys()):
            for item in sec_db_subjects[s_name]:
                section_subjects.append(item)
                
        credits_manifest = build_credits_component_manifest(
            section_subjects, section_ids=sec_ids, section_ids_by_name=section_ids_by_name
        )
        credits_sha = credits_manifest_sha256(credits_manifest)
        print(f"Computed CREDITS manifest: count={len(credits_manifest)}, sha={credits_sha}")
        
        # 5. TimeSlots
        ts_q = await db.execute(select(TimeSlot).where(TimeSlot.institution_id == 1))
        time_slots = ts_q.scalars().all()
        calendar_coords = {
            (str(ts.day).strip().upper()[:3], int(ts.period))
            for ts in time_slots if ts.period is not None
        }
        
        # 6. Policy snapshot
        academic_year_ids = {int(s.academic_year_id) for s in db_secs if s.academic_year_id is not None}
        program_codes, components = await resolve_policy_scope_dimensions(db, db_secs, [])
        snapshot = await compile_approved_policy_snapshot(
            db,
            institution_id=1,
            academic_year_id=next(iter(academic_year_ids)),
            as_of=date.today(),
            section_ids=sec_ids,
            year_levels={int(s.year_level) for s in db_secs if s.year_level is not None},
            program_codes=program_codes,
            components=components,
        )
        
        # 7. Check coverage directly with the newly seeded policy snapshot
        topic_coverage = policy_topic_execution_coverage(
            snapshot,
            section_ids=sec_ids,
            section_names={s.name for s in db_secs},
            section_ids_by_name=section_ids_by_name,
            section_years_by_id=section_years_by_id,
            section_subjects=section_subjects,
            rooms=rooms_list,
            section_enrollments_by_id=section_enrollments_by_id,
            eligible_faculty_by_id=eligible_faculty_by_id,
            calendar_coordinates=calendar_coords,
        )
        print("\n=== TOPIC COVERAGE RESULTS WITH COMPUTED MANIFESTS ===")
        print("Blockers count:", len(topic_coverage.get("blockers", [])))
        for b in topic_coverage.get("blockers", []):
            print("  BLOCKER:", b)
        for t in topic_coverage.get("topics", []):
            if t.get("solver_status") != "CONNECTED" or t.get("independent_status") != "CONNECTED":
                print(f"  Unconnected Topic {t.get('topic')}: solver={t.get('solver_status')}, independent={t.get('independent_status')}, reason={t.get('reason')}")

if __name__ == "__main__":
    asyncio.run(test_manifests())
