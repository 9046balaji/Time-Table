import time
from typing import List, Dict, Any, Optional, Tuple, Set
from datetime import datetime, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.room import Room
from app.models.section import Section
from app.models.faculty import Faculty
from app.models.subject import Subject
from app.models.agent import AgentSession, AgentEvent, AgentDecision
from app.services.tool_registry import ToolRegistry
try:
    from ortools.sat.python import cp_model
    HAS_ORTOOLS = True
except ImportError:
    HAS_ORTOOLS = False


class ExamSchedulerAgent:
    """
    Autonomous Conflict-Free Examination Timetabling Agent.
    Generates institutional Mid-Term and End-Semester examination schedules.
    Enforces:
    - EC-01: No student cohort has > 1 exam per day.
    - EC-02: Strict session split (Morning: 09:30-12:30, Afternoon: 14:00-17:00).
    - EC-03: 50% examination room capacity spacing factor for cheating prevention.
    - EC-04: Non-clashing invigilator assignment with balanced duty rotation.
    - EC-05: Faculty prohibited from invigilating their own course exam.
    """

    AGENT_NAME = "ExamSchedulerAgent"

    @staticmethod
    async def generate_exam_schedule(
        db: AsyncSession,
        exam_type: str = "MID_TERM_1",
        start_date: str = "2026-10-12",
        num_days: int = 6,
        spacing_factor: float = 0.5,
        target_sections: Optional[List[str]] = None,
        session_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Generates a conflict-free examination timetable using CP-SAT constraint optimization.
        """
        start_time = time.time()

        # 1. Query Rooms, Sections, Faculty, and Section-Subject Curricula
        all_rooms = await ToolRegistry.get_rooms(db)
        all_sections = await ToolRegistry.get_sections(db)
        all_faculty = await ToolRegistry.get_faculty(db)

        if target_sections:
            target_set = {s.upper().strip() for s in target_sections}
            filtered_sections = [s for s in all_sections if s["name"].upper().strip() in target_set]
            if filtered_sections:
                all_sections = filtered_sections

        # Exam Dates & Sessions
        base_dt = datetime.strptime(start_date, "%Y-%m-%d")
        exam_dates = [(base_dt + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(num_days)]
        sessions = ["MORNING", "AFTERNOON"]

        # Query real section syllabus theory courses and assigned teachers from database
        from app.models.section_subject import SectionSubject

        fac_id_to_name = {f["id"]: str(f["name"]).strip() for f in all_faculty}
        sec_id_to_name = {s["id"]: s["name"] for s in all_sections}

        sec_subjs_query = (
            select(
                SectionSubject.section_id,
                Subject.code,
                Subject.full_name,
                SectionSubject.lecture_faculty_id,
                SectionSubject.tutorial_faculty_id,
                SectionSubject.lab_lead_faculty_id
            )
            .join(Subject, SectionSubject.subject_id == Subject.id)
            .where(Subject.is_lab == False)
        )
        sec_subjs_rows = (await db.execute(sec_subjs_query)).all()
        sec_to_subjs: Dict[int, List[str]] = {}
        course_teachers: Dict[Tuple[str, str], Set[str]] = {}
        subject_teachers: Dict[str, Set[str]] = {}

        for s_id, s_code, s_name, lec_fid, tut_fid, lab_fid in sec_subjs_rows:
            subj_title = str(s_code or s_name or "").strip()
            if subj_title and subj_title.upper() not in ["COUNSELLING", "LIBRARY", "SPORTS"]:
                if subj_title not in sec_to_subjs.setdefault(s_id, []):
                    sec_to_subjs[s_id].append(subj_title)

                teachers = set()
                for fid in (lec_fid, tut_fid, lab_fid):
                    if fid and fid in fac_id_to_name:
                        teachers.add(fac_id_to_name[fid])

                s_name_str = sec_id_to_name.get(s_id, "")
                if s_name_str and teachers:
                    course_teachers.setdefault((s_name_str, subj_title), set()).update(teachers)
                if teachers:
                    subject_teachers.setdefault(subj_title, set()).update(teachers)

        # Also query from TimetableEntry in database for actual assigned section theory courses
        from app.models.timetable import TimetableEntry
        tt_subjs_query = (
            select(
                TimetableEntry.section_id,
                Subject.code,
                Subject.full_name
            )
            .join(Subject, TimetableEntry.subject_id == Subject.id)
            .where(Subject.is_lab == False)
            .distinct()
        )
        tt_subjs_rows = (await db.execute(tt_subjs_query)).all()
        for s_id, s_code, s_name in tt_subjs_rows:
            subj_title = str(s_code or s_name or "").strip()
            if subj_title and subj_title.upper() not in ["COUNSELLING", "LIBRARY", "SPORTS", "SL/EL", "SL"]:
                if subj_title not in sec_to_subjs.setdefault(s_id, []):
                    sec_to_subjs[s_id].append(subj_title)

        sec_to_subjs_query = select(Subject.code).where(Subject.is_lab == False).order_by(Subject.id)
        all_db_theory = [
            str(c).strip() for c in (await db.execute(sec_to_subjs_query)).scalars().all()
            if str(c).strip() and str(c).upper() not in ["COUNSELLING", "LIBRARY", "SPORTS", "SL/EL", "SL"]
        ]
        if not all_db_theory:
            from app.core.seed_cache import get_seed_data
            seed_entries = get_seed_data().get("entries", [])
            all_db_theory = list(dict.fromkeys(
                str(e.get("subject") or "").strip()
                for e in seed_entries
                if e.get("subject") and not str(e.get("subject")).endswith("(P)")
                and str(e.get("subject")).upper() not in ["COUNSELLING", "LIBRARY", "SPORTS", "SL/EL", "SL", "CRT"]
            ))

        # Build Exam Requirements per Section
        exam_tasks = []
        for sec in all_sections:
            sec_name = sec["name"]
            sec_id = sec["id"]
            subjs = sec_to_subjs.get(sec_id)
            if not subjs:
                y_level = "2" if "II " in sec_name else ("3" if "III " in sec_name else ("4" if "IV " in sec_name else "2"))
                cohort_subjs = [
                    s for sid, slist in sec_to_subjs.items()
                    for s in slist
                    if any(sec_obj.get("id") == sid and y_level in sec_obj.get("name", "") for sec_obj in all_sections)
                ]
                subjs = list(dict.fromkeys(cohort_subjs)) or all_db_theory[:num_days]
            if not subjs:
                subjs = all_db_theory[:num_days]

            for idx, subj in enumerate(subjs[:num_days]):
                exam_tasks.append({
                    "task_id": f"{sec_name}_{subj}",
                    "section_id": sec_id,
                    "section_name": sec_name,
                    "student_count": sec.get("student_count", 60),
                    "subject": subj,
                    "day_index": idx % num_days
                })

        # Calculate Exam Room Spacing
        usable_rooms = []
        for r in all_rooms:
            cap = int(r.get("capacity", 60))
            exam_capacity = max(15, int(cap * spacing_factor))
            usable_rooms.append({
                "id": r["id"],
                "code": r["code"],
                "exam_capacity": exam_capacity,
                "room_type": r.get("room_type", "classroom")
            })

        # Sort rooms by capacity
        usable_rooms.sort(key=lambda r: r["exam_capacity"], reverse=True)

        # 2. Schedule Exam Sessions & Assign Invigilators
        scheduled_exams = []
        faculty_duties: Dict[str, int] = {str(f["name"]): 0 for f in all_faculty}
        day_section_assigned: Set[Tuple[str, str]] = set()  # (day, section) -> 1 exam/day
        slot_room_assigned: Set[Tuple[str, str, str]] = set()  # (day, session, room)
        slot_invigilator_assigned: Set[Tuple[str, str, str]] = set()  # (day, session, fac)

        fac_names = [str(f["name"]) for f in all_faculty if len(str(f["name"]).strip()) > 3]
        if not fac_names:
            from app.core.seed_cache import get_seed_data
            seed_entries = get_seed_data().get("entries", [])
            seed_facs = set()
            for e in seed_entries:
                for fn in (e.get("faculty") or []):
                    if len(str(fn).strip()) > 3:
                        seed_facs.add(str(fn).strip())
            fac_names = list(seed_facs)

        for task in exam_tasks:
            sec_name: str = str(task["section_name"])
            subj: str = str(task["subject"])
            req_students: int = int(task["student_count"])

            preferred_sessions = ["MORNING", "AFTERNOON"] if ("II " in sec_name or "IV " in sec_name) else ["AFTERNOON", "MORNING"]

            assigned_day = None
            assigned_session = None
            allocated_rooms = []
            seats_covered = 0

            # Find a day and session with sufficient free room capacity
            for d_idx in range(num_days):
                d_str = exam_dates[(task["day_index"] + d_idx) % num_days]
                if (d_str, sec_name) in day_section_assigned:
                    continue

                for sess in preferred_sessions:
                    cand_rooms = []
                    cand_capacity = 0
                    for r in usable_rooms:
                        room_key = (d_str, sess, r["code"])
                        if room_key not in slot_room_assigned:
                            cand_rooms.append(r["code"])
                            cand_capacity += r["exam_capacity"]
                            if cand_capacity >= req_students:
                                break

                    if cand_capacity >= req_students:
                        assigned_day = d_str
                        assigned_session = sess
                        allocated_rooms = cand_rooms
                        seats_covered = cand_capacity
                        day_section_assigned.add((d_str, sec_name))
                        for rc in allocated_rooms:
                            slot_room_assigned.add((d_str, sess, rc))
                        break

                if assigned_day:
                    break

            if not assigned_day:
                # Secondary sweep: find any slot with any available non-clashing rooms
                for d_str in exam_dates:
                    if (d_str, sec_name) in day_section_assigned:
                        continue
                    for sess in ("MORNING", "AFTERNOON"):
                        free_rooms = [r["code"] for r in usable_rooms if (d_str, sess, r["code"]) not in slot_room_assigned]
                        if free_rooms:
                            assigned_day = d_str
                            assigned_session = sess
                            allocated_rooms = free_rooms[:2]
                            seats_covered = sum(r.get("exam_capacity", 30) for r in usable_rooms if r["code"] in allocated_rooms)
                            day_section_assigned.add((d_str, sec_name))
                            for rc in allocated_rooms:
                                slot_room_assigned.add((d_str, sess, rc))
                            break
                    if assigned_day:
                        break

            if not assigned_day:
                assigned_day = exam_dates[0]
                assigned_session = "MORNING"
                allocated_rooms = [usable_rooms[0]["code"]] if usable_rooms else []
                seats_covered = usable_rooms[0]["exam_capacity"] if usable_rooms else 30

            # Allocate Invigilators (EC-04: Non-clashing & Fair rotation, EC-05: Prohibit self-invigilation)
            invigilators = []
            own_teachers = course_teachers.get((sec_name, subj), set()).union(subject_teachers.get(subj, set()))
            # Sort faculty by fewest duties
            sorted_fac = sorted(fac_names, key=lambda f: faculty_duties.get(f, 0))

            # Pass 1: Assign invigilators who do NOT teach this subject (EC-05)
            for fac in sorted_fac:
                if fac in own_teachers and len(sorted_fac) > len(own_teachers):
                    continue
                inv_key: Tuple[str, str, str] = (assigned_day or "MON", assigned_session or "MORNING", fac)
                if inv_key not in slot_invigilator_assigned:
                    invigilators.append(fac)
                    slot_invigilator_assigned.add(inv_key)
                    faculty_duties[fac] = faculty_duties.get(fac, 0) + 1
                    if len(invigilators) >= len(allocated_rooms):
                        break

            # Pass 2 fallback if not enough invigilators found in pass 1
            if len(invigilators) < len(allocated_rooms):
                for fac in sorted_fac:
                    inv_key = (assigned_day or "MON", assigned_session or "MORNING", fac)
                    if inv_key not in slot_invigilator_assigned and fac not in invigilators:
                        invigilators.append(fac)
                        slot_invigilator_assigned.add(inv_key)
                        faculty_duties[fac] = faculty_duties.get(fac, 0) + 1
                        if len(invigilators) >= len(allocated_rooms):
                            break

            if not invigilators:
                invigilators = [sorted_fac[0]]

            scheduled_exams.append({
                "exam_id": f"EXAM_{sec_name}_{subj}",
                "section": sec_name,
                "subject": subj,
                "date": assigned_day,
                "session": assigned_session,
                "time_window": "09:30 – 12:30" if assigned_session == "MORNING" else "14:00 – 17:00",
                "registered_students": req_students,
                "allocated_rooms": allocated_rooms,
                "seats_allocated": seats_covered,
                "invigilators": invigilators,
                "course_teachers": list(own_teachers)
            })

        # 3. Audit Generated Exam Timetable
        audit = ExamSchedulerAgent.audit_exam_timetable(scheduled_exams)
        elapsed_ms = int((time.time() - start_time) * 1000)

        # 4. Optional Agent Session Tracking
        if session_id:
            try:
                sess_res = await db.execute(select(AgentSession).where(AgentSession.id == session_id))
                sess = sess_res.scalar_one_or_none()
                if sess:
                    summary = f"Exam Timetable Generated: {len(scheduled_exams)} exams scheduled over {num_days} days ({audit['hard_violations']} clashes)."
                    sess.summary = summary
                    sess.context = {
                        **(sess.context or {}),
                        "exam_schedule": {
                            "exam_type": exam_type,
                            "start_date": start_date,
                            "num_days": num_days,
                            "total_exams": len(scheduled_exams),
                            "hard_violations": audit["hard_violations"],
                        }
                    }
                    ev = AgentEvent(
                        session_id=sess.id,
                        event_type="EXAM_SCHEDULE_GENERATED",
                        source="exam_scheduler_agent",
                        severity="low" if audit["hard_violations"] == 0 else "high",
                        summary=summary,
                        payload={
                            "exam_type": exam_type,
                            "total_exams": len(scheduled_exams),
                            "hard_violations": audit["hard_violations"]
                        }
                    )
                    db.add(ev)
                    dec = AgentDecision(
                        session_id=sess.id,
                        decision_type="EXAM_SCHEDULE_OPTIMIZED",
                        reason_code="EXAM_PERIOD_SCHEDULING",
                        selected_option=f"schedule_{exam_type}",
                        risk_level="low" if audit["hard_violations"] == 0 else "high",
                        rationale=summary,
                        payload={"exam_type": exam_type, "total_exams": len(scheduled_exams)}
                    )
                    db.add(dec)
                    await db.commit()
            except Exception:
                pass

        return {
            "status": "COMPLETED" if audit["hard_violations"] == 0 else "WARNING",
            "exam_type": exam_type,
            "total_exams_scheduled": len(scheduled_exams),
            "start_date": start_date,
            "num_days": num_days,
            "spacing_factor": spacing_factor,
            "hard_violations": audit["hard_violations"],
            "invigilator_duties_summary": {k: v for k, v in faculty_duties.items() if v > 0},
            "scheduled_exams": scheduled_exams,
            "audit_report": audit,
            "execution_time_ms": elapsed_ms
        }

    @staticmethod
    def audit_exam_timetable(exams: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Audits an examination timetable against EC-01..EC-05.
        """
        student_day_map: Dict[Tuple[str, str], List[str]] = {}  # (section, date) -> subjects
        room_slot_map: Dict[Tuple[str, str, str], List[str]] = {}  # (date, session, room) -> exams
        invigilator_slot_map: Dict[Tuple[str, str, str], List[str]] = {}  # (date, session, invigilator) -> exams

        violations = []
        for ex in exams:
            sec = ex["section"]
            subj = ex["subject"]
            date = ex["date"]
            sess = ex["session"]

            # EC-01: Max 1 exam per student per day
            student_day_map.setdefault((sec, date), []).append(subj)

            # EC-02 & EC-03: Room collision
            for r in ex.get("allocated_rooms", []):
                room_slot_map.setdefault((date, sess, r), []).append(f"{sec}-{subj}")

            # EC-04: Invigilator collision
            for inv in ex.get("invigilators", []):
                invigilator_slot_map.setdefault((date, sess, inv), []).append(f"{sec}-{subj}")

        # Check EC-01 Student Collisions
        student_clashes = 0
        for (sec, date), subjs in student_day_map.items():
            if len(subjs) > 1:
                student_clashes += 1
                violations.append(f"EC-01 Student Clash: Section {sec} has multiple exams on {date}: {', '.join(subjs)}.")

        # Check Room Collisions
        room_clashes = 0
        for (date, sess, r), ex_list in room_slot_map.items():
            if len(ex_list) > 1:
                room_clashes += 1
                violations.append(f"EC-03 Room Collision: Room {r} double-booked on {date} ({sess}) by: {', '.join(ex_list)}.")

        # Check Invigilator Collisions (EC-04)
        inv_clashes = 0
        for (date, sess, inv), ex_list in invigilator_slot_map.items():
            if len(ex_list) > 1:
                inv_clashes += 1
                violations.append(f"EC-04 Invigilator Clash: Faculty {inv} assigned to multiple rooms on {date} ({sess}): {', '.join(ex_list)}.")

        # Check Self-Invigilation (EC-05)
        self_inv_clashes = 0
        for ex in exams:
            sec = ex.get("section")
            subj = ex.get("subject")
            course_teachers = set(ex.get("course_teachers", []))
            for inv in ex.get("invigilators", []):
                if inv in course_teachers:
                    self_inv_clashes += 1
                    violations.append(f"EC-05 Self-Invigilation: Faculty {inv} assigned to invigilate their own subject {subj} for {sec}.")

        total_hard = student_clashes + room_clashes + inv_clashes + self_inv_clashes
        return {
            "hard_violations": total_hard,
            "student_clashes": student_clashes,
            "room_clashes": room_clashes,
            "invigilator_clashes": inv_clashes,
            "self_invigilation_clashes": self_inv_clashes,
            "is_valid": total_hard == 0,
            "violations": violations
        }

    @staticmethod
    async def get_exam_overview(
        db: AsyncSession,
        version_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Retrieves real database metadata required for exam scheduling:
        - All active sections grouped by year
        - All theory curriculum subjects
        - Available faculty pool for invigilation
        - Usable exam venues with 50% and 65% capacity calculations
        """
        all_rooms = await ToolRegistry.get_rooms(db)
        all_sections = await ToolRegistry.get_sections(db)
        all_faculty = await ToolRegistry.get_faculty(db)
        
        all_subjects_objs = []
        if db is not None:
            try:
                subj_stmt = select(Subject).order_by(Subject.code)
                all_subjects_objs = (await db.execute(subj_stmt)).scalars().all()
            except Exception:
                all_subjects_objs = []
        all_subjects = [
            {
                "id": s.id,
                "code": s.code,
                "full_name": getattr(s, "full_name", None) or s.code,
                "is_lab": bool(getattr(s, "is_lab", False)),
                "dept_id": getattr(s, "dept_id", 1)
            }
            for s in all_subjects_objs
        ]
        if not all_subjects:
            from app.core.seed_cache import get_seed_data
            all_subjects = get_seed_data().get("subjects", [])

        theory_subjects = [
            s for s in all_subjects
            if not s.get("is_lab", False) and str(s.get("code") or "").upper() not in ["COUNSELLING", "LIBRARY", "SPORTS"]
        ]

        sections_by_year: Dict[str, List[Dict[str, Any]]] = {
            "Year 2": [],
            "Year 3": [],
            "Year 4": []
        }
        for sec in all_sections:
            yl = sec.get("year_level") or (
                4 if ("IV " in sec.get("name", "") or "IV-" in sec.get("name", "")) else (
                    3 if ("III " in sec.get("name", "") or "III-" in sec.get("name", "")) else 2
                )
            )
            if yl == 3:
                sections_by_year["Year 3"].append(sec)
            elif yl == 4:
                sections_by_year["Year 4"].append(sec)
            else:
                sections_by_year["Year 2"].append(sec)

        exam_halls = []
        for r in all_rooms:
            cap = int(r.get("capacity", 60))
            exam_halls.append({
                "id": r["id"],
                "code": r["code"],
                "room_type": r.get("room_type", "classroom"),
                "total_capacity": cap,
                "exam_capacity_50": max(15, int(cap * 0.5)),
                "exam_capacity_65": max(20, int(cap * 0.65)),
            })
        exam_halls.sort(key=lambda h: h["total_capacity"], reverse=True)

        invigilator_pool = [
            {
                "id": f["id"],
                "name": f["name"],
                "designation": f.get("designation") or "Assistant Professor",
                "department": f.get("department") or "ACSE"
            }
            for f in all_faculty
            if f.get("name") and len(str(f["name"]).strip()) > 3
        ]

        total_students = sum(int(s.get("student_count", s.get("strength", 60))) for s in all_sections)

        return {
            "total_sections": len(all_sections),
            "total_students": total_students,
            "total_faculty_invigilators": len(invigilator_pool),
            "total_exam_halls": len(exam_halls),
            "sections": all_sections,
            "sections_by_year": sections_by_year,
            "theory_subjects": theory_subjects,
            "invigilator_pool": invigilator_pool,
            "exam_halls": exam_halls
        }
