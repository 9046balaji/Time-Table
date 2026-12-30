import time
from typing import Any, Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.tenant_context import current_institution_id
from app.models.subject import Subject
from app.models.agent import AgentSession, AgentEvent, AgentDecision
from app.models.section_subject import SectionSubject
from app.services.tool_registry import ToolRegistry
from backend.solver.constraints import ExamRules
from app.services.exam_planner import plan_exams, audit_exams, validate_options


def _exam_tenant_id(db: Optional[AsyncSession]) -> Optional[int]:
    info = getattr(db, "info", {}) if db is not None else {}
    inst_id = info.get("institution_id") if isinstance(info, dict) else None
    if inst_id is None:
        inst_id = current_institution_id()
    return inst_id if isinstance(inst_id, int) and not isinstance(inst_id, bool) and inst_id >= 1 else None


class ExamSchedulerAgent:
    AGENT_NAME = "ExamSchedulerAgent"

    @staticmethod
    def _positive_recorded_integer(value: Any) -> Optional[int]:
        """Return a persisted positive integer, without replacing missing data."""
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            return None
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None

    @classmethod
    def _sections_by_configured_year(cls, sections: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for section in sections:
            year = cls._positive_recorded_integer(section.get("year_level"))
            label = f"Year {year}" if year is not None else "Year not recorded"
            grouped.setdefault(label, []).append(section)
        return dict(sorted(grouped.items(), key=lambda item: (
            item[0] == "Year not recorded",
            cls._positive_recorded_integer(item[0].removeprefix("Year ")) or 0,
        )))

    @classmethod
    def _recorded_student_total(cls, sections: List[Dict[str, Any]]) -> tuple[Optional[int], int]:
        counts = [cls._positive_recorded_integer(section.get("student_count", section.get("strength")))
                  for section in sections]
        missing = sum(count is None for count in counts)
        return (None if missing else sum(count for count in counts if count is not None), missing)

    @staticmethod
    def _configured_invigilator_pool(faculty: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [
            {
                "id": member["id"],
                "name": member["name"],
                "designation": member.get("designation"),
                "department": member.get("department") or "",
            }
            for member in faculty
            if member.get("name") and str(member["name"]).strip()
        ]

    @staticmethod
    async def generate_exam_schedule(db: AsyncSession, exam_type="MID_TERM_1", start_date=None, num_days=6,
                                     spacing_factor=.5, target_sections=None, session_id=None,
                                     exam_mode="THEORY", papers_per_section=0, max_exams_per_day=1,
                                     selected_subjects=None, excluded_dates=None, exam_inputs=None,
                                     practical_batch_size=0, practical_minutes=180,
                                     morning_start="09:30", morning_end="12:30",
                                     afternoon_start="13:30", afternoon_end="16:30",
                                     session_time_overrides=None):
        inst_id = _exam_tenant_id(db)
        if session_id and inst_id is None:
            raise ValueError("Authenticated institution context is required to update an exam agent session.")
        options = dict(exam_type=exam_type, start_date=start_date, num_days=num_days, spacing_factor=spacing_factor,
                       exam_mode=exam_mode, papers_per_section=papers_per_section, max_exams_per_day=max_exams_per_day,
                       excluded_dates=excluded_dates or [], practical_batch_size=practical_batch_size,
                       practical_minutes=practical_minutes, morning_start=morning_start, morning_end=morning_end,
                       afternoon_start=afternoon_start, afternoon_end=afternoon_end,
                       session_time_overrides=session_time_overrides or [])
        validate_options(options)
        started = time.monotonic()
        tasks, sections, by_section, faculty = await ExamSchedulerAgent.prepare_papers(
            db, target_sections, exam_mode, papers_per_section, selected_subjects)
        from app.services.exam_inputs import attach_exam_inputs
        tasks, rooms = attach_exam_inputs(tasks, await ToolRegistry.get_rooms(db), exam_inputs)
        ExamSchedulerAgent.attach_examiner_approvals(tasks, faculty, exam_inputs)
        result = plan_exams(tasks, rooms, faculty, options)
        result["execution_time_ms"] = round((time.monotonic() - started) * 1000)
        result.update(start_date=start_date, num_days=num_days,
                      invigilator_duties_summary=result.get("invigilator_duty_summary", {}))
        result["sections_without_matching_papers"] = [s["name"] for s in sections if s["name"] not in by_section]
        if session_id:
            sess_stmt = select(AgentSession).where(AgentSession.id == session_id)
            sess_stmt = sess_stmt.where(AgentSession.institution_id == inst_id)
            session = (await db.execute(sess_stmt)).scalar_one_or_none()
            if session:
                summary = f"Exam planning {result['status']}: {result['total_exams_scheduled']} of {result['requested_papers']} papers allocated."
                session.summary = summary
                session.context = {**(session.context or {}), "exam_schedule": {"exam_type": exam_type,
                    "start_date": start_date, "num_days": num_days, "total_exams": result["total_exams_scheduled"],
                    "hard_violations": result["hard_violations"], "status": result["status"]}}
                db.add(AgentEvent(institution_id=session.institution_id, session_id=session_id, event_type="EXAM_SCHEDULE_GENERATED", source="exam_scheduler_agent",
                    severity="low" if result["status"] == "COMPLETED" else "high", summary=summary, payload=options))
                db.add(AgentDecision(institution_id=session.institution_id, session_id=session_id, decision_type="EXAM_SCHEDULE_OPTIMIZED", reason_code="EXAM_PERIOD_SCHEDULING",
                    selected_option=f"schedule_{exam_type}", risk_level="low" if result["status"] == "COMPLETED" else "high",
                    rationale=summary, payload={"total_exams": result["total_exams_scheduled"]}))
                await db.commit()
        return result

    @staticmethod
    async def prepare_papers(db, target_sections, exam_mode, papers_per_section, selected_subjects):
        sections = await ToolRegistry.get_sections(db)
        if target_sections:
            known = {s["name"] for s in sections}
            unknown = set(target_sections) - known
            if unknown:
                raise ValueError("Unknown sections: " + ", ".join(sorted(unknown)))
            sections = [s for s in sections if s["name"] in target_sections]
        section_map = {s["id"]: s for s in sections}
        faculty = await ToolRegistry.get_faculty(db)
        faculty_names = {f["id"]: f["name"] for f in faculty}
        inst_id = _exam_tenant_id(db)
        rows_stmt = (
            select(SectionSubject, Subject)
            .join(Subject, Subject.id == SectionSubject.subject_id)
            .where(SectionSubject.section_id.in_(section_map))
            .order_by(Subject.code)
        )
        if inst_id is not None:
            rows_stmt = rows_stmt.where(
                SectionSubject.institution_id == inst_id,
                Subject.institution_id == inst_id,
            )
        rows = (await db.execute(rows_stmt)).all()
        by_section = {}
        excluded = ExamRules.NON_ASSESSMENT_TYPES
        for curriculum, subject in rows:
            if subject.slot_type.upper() in excluded or subject.code.upper() in excluded:
                continue
            if selected_subjects and subject.code not in selected_subjects:
                continue
            sec = section_map[curriculum.section_id]
            student_count = ExamSchedulerAgent._positive_recorded_integer(
                sec.get("student_count", sec.get("strength"))
            )
            if student_count is None:
                raise ValueError(
                    f"Section {sec.get('name')!r} has no valid recorded student strength; "
                    "configure its strength before generating exams."
                )
            components = []
            if exam_mode in ("THEORY", "BOTH") and curriculum.lecture_slots_needed + curriculum.tutorial_slots_needed > 0:
                components.append("THEORY")
            if exam_mode in ("PRACTICAL", "BOTH") and curriculum.lab_slots_needed > 0:
                components.append("PRACTICAL")
            teachers = {curriculum.lecture_faculty_id, curriculum.tutorial_faculty_id, curriculum.lab_lead_faculty_id,
                        *(curriculum.lab_co_faculty_ids or [])}
            for component in components:
                by_section.setdefault(sec["name"], []).append({"section": sec["name"], "subject": subject.code,
                    "subject_name": subject.full_name, "component": component, "gpu_required": bool(subject.gpu_required),
                    "branch_code": sec.get("branch_code") or None,
                    "registered_students": student_count,
                    "course_teachers": sorted(faculty_names[f] for f in teachers if f in faculty_names)})
        tasks = []
        for papers in by_section.values():
            # Explicit paper selection is independent of the available number of days.
            tasks.extend(papers[:int(papers_per_section)] if int(papers_per_section) else papers)
        return tasks, sections, by_section, faculty

    @staticmethod
    def attach_examiner_approvals(tasks, faculty, exam_inputs):
        if not isinstance(exam_inputs, dict) or "examiners" not in exam_inputs:
            return
        approved = exam_inputs["examiners"]
        if not isinstance(approved, list) or len(approved) > 5000:
            raise ValueError("Examiner approvals must be a list of at most 5000 records")
        by_id = {f["id"]: f["name"] for f in faculty}
        faculty_ids_by_name = {}
        for member in faculty:
            name_key = str(member.get("name") or "").strip().casefold()
            faculty_id = member.get("id")
            if name_key and type(faculty_id) is int and faculty_id > 0:
                faculty_ids_by_name.setdefault(name_key, set()).add(faculty_id)
        by_paper = {}
        for item in approved:
            if (not isinstance(item, dict) or type(item.get("faculty_id")) is not int
                    or item["faculty_id"] < 1 or item["faculty_id"] not in by_id
                    or not isinstance(item.get("subject"), str)
                    or not item["subject"].strip()):
                raise ValueError("Each examiner approval requires a known faculty_id and subject code")
            name_key = str(by_id[item["faculty_id"]] or "").strip().casefold()
            if faculty_ids_by_name.get(name_key, set()) != {item["faculty_id"]}:
                raise ValueError(
                    "Examiner approval cannot be bound to a unique faculty identity; "
                    "the selected faculty shares a normalized name with another faculty record"
                )
            by_paper.setdefault(item["subject"].strip(), set()).add(by_id[item["faculty_id"]])
        for task in tasks:
            if task["component"] == "PRACTICAL":
                task["approved_examiners"] = sorted(by_paper.get(task["subject"], set()))

    @staticmethod
    def audit_exam_timetable(exams, max_exams_per_day=1, room_inventory=None):
        return audit_exams(exams, max_exams_per_day, room_inventory=room_inventory)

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
        
        inst_id = _exam_tenant_id(db)
        subj_stmt = select(Subject).order_by(Subject.code)
        if inst_id is not None:
            subj_stmt = subj_stmt.where(Subject.institution_id == inst_id)
        all_subjects_objs = (await db.execute(subj_stmt)).scalars().all()
        all_subjects = [
            {
                "id": s.id,
                "code": s.code,
                "full_name": getattr(s, "full_name", None) or s.code,
                "is_lab": bool(getattr(s, "is_lab", False)),
                "lecture_hours": s.lecture_hours,
                "lab_hours": s.lab_hours,
                "slot_type": s.slot_type,
            }
            for s in all_subjects_objs
        ]
        if not all_subjects and inst_id is None:
            from app.core.seed_cache import get_seed_data
            all_subjects = get_seed_data().get("subjects", [])

        theory_subjects = [
            s for s in all_subjects
            if int(s.get("lecture_hours", 0)) > 0 and str(s.get("slot_type", "L")).upper() in ["L", "T", "OE"]
        ]

        sections_by_year = ExamSchedulerAgent._sections_by_configured_year(all_sections)
        rooms_missing_capacity = sum(
            1 for room in all_rooms
            if room.get("is_available")
            and str(room.get("room_type") or "").strip()
            and "virtual" not in str(room.get("room_type") or "").lower()
            and ExamSchedulerAgent._positive_recorded_integer(room.get("capacity")) is None
        )
        rooms_missing_type = sum(
            1 for room in all_rooms
            if room.get("is_available") and not str(room.get("room_type") or "").strip()
        )

        exam_halls = []
        for r in all_rooms:
            if not r.get("is_available"):
                continue
            room_type = str(r.get("room_type") or "")
            if not room_type.strip() or "virtual" in room_type.lower():
                continue
            cap = ExamSchedulerAgent._positive_recorded_integer(r.get("capacity"))
            if cap is None:
                continue
            exam_halls.append({
                "id": r["id"],
                "code": r["code"],
                "room_type": room_type or None,
                "total_capacity": cap,
                "exam_capacity_50": int(cap * 0.5),
                "exam_capacity_65": int(cap * 0.65),
            })
        exam_halls.sort(key=lambda h: h["total_capacity"], reverse=True)

        invigilator_pool = ExamSchedulerAgent._configured_invigilator_pool(all_faculty)

        total_students, sections_missing_strength = ExamSchedulerAgent._recorded_student_total(all_sections)

        branches_map: Dict[str, str] = {}
        for sec in all_sections:
            b_code = str(sec.get("branch_code") or "").strip()
            if b_code and b_code not in branches_map:
                branches_map[b_code] = str(sec.get("branch_name") or b_code).strip()
        branches = [{"code": code, "name": name} for code, name in sorted(branches_map.items())]

        return {
            "total_sections": len(all_sections),
            "total_students": total_students,
            "sections_missing_strength": sections_missing_strength,
            "rooms_missing_capacity": rooms_missing_capacity,
            "rooms_missing_type": rooms_missing_type,
            "total_faculty_invigilators": len(invigilator_pool),
            "total_exam_halls": len(exam_halls),
            "sections": all_sections,
            "branches": branches,
            "sections_by_year": sections_by_year,
            "theory_subjects": theory_subjects,
            "subjects": all_subjects,
            "practical_subjects": [s for s in all_subjects if s.get("is_lab") or s.get("lab_hours", 0) > 0],
            "invigilator_pool": invigilator_pool,
            "exam_halls": exam_halls
        }
