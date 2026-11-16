import json
import time
import asyncio
import re
import logging
import os
from pathlib import Path
from fastapi import APIRouter, HTTPException, status, Query
from collections import defaultdict
from typing import Dict, Any, List, Optional, Tuple, Set

logger = logging.getLogger(__name__)
try:
    from app.schemas.wizard import TimetableGenerationRequest, WizardGenerationResponse, WorkingVersionSummary
except ImportError:
    from backend.app.schemas.wizard import TimetableGenerationRequest, WizardGenerationResponse, WorkingVersionSummary
from backend.solver.csat_solver import CPSATSolver, SolverConfig
try:
    from backend.solver.constraints import ConstraintRules
except ImportError:
    from solver.constraints import ConstraintRules
from app.core.database import async_session_factory
from app.core.tenant_context import current_institution_id
from app.models.section import Section
from app.models.room import Room
from app.models.faculty import Faculty
from app.models.subject import Subject
from app.models.section_subject import SectionSubject
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.time_slot import TimeSlot
from app.models.solver_run import SolverRun
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from sqlalchemy import select, delete, update, func, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.services.advisory_lock_manager import AdvisoryLockManager
from app.core.datetime_utils import format_indian_12h, now_ist
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from backend.app.services.multi_agent_scheduler import AgentVote

router = APIRouter()


async def _determine_next_version_label(db_session) -> str:
    """
    Computes a clean, sequential version label (e.g. V8, V9, V10)
    by inspecting existing version labels in PostgreSQL.
    """
    import re
    res = await db_session.execute(select(TimetableVersion.version_label))
    labels = res.scalars().all()
    max_v = 7  # Baseline official Excel is V7
    for lbl in labels:
        if not lbl:
            continue
        m = re.search(r'^V(\d+)$', str(lbl).strip(), re.IGNORECASE)
        if m:
            val = int(m.group(1))
            if val > max_v:
                max_v = val
    return f"V{max_v + 1}"


async def _safe_set_tenant_session(db_session: AsyncSession, inst_id: int) -> None:
    """Safely apply transaction-scoped tenant context to session, respecting PostgreSQL vs SQLite dialects."""
    try:
        db_session.info["institution_id"] = inst_id
        bind = getattr(db_session, "bind", None)
        dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
        if dialect_name == "postgresql":
            await db_session.execute(
                text("SELECT set_config('app.current_institution_id', :tenant_id, true)"),
                {"tenant_id": str(inst_id)},
            )
    except Exception:
        pass


async def _determine_version_publication_status(
    db_session: AsyncSession,
    scheduled_section_count: int,
    publish_if_complete: bool = False,
    is_validated: bool = True,
    unscheduled_periods: int = 0
) -> Tuple[bool, bool]:
    """
    Determines whether a generated timetable version qualifies to be published as 'is_current = True'.
    
    Invariants:
    1. A solve that is NOT fully validated (has hard clashes or agent vetoes) must NEVER be marked current (is_current = False)
       and must NEVER demote existing timetables.
    2. A solve with missing/unscheduled curriculum contact periods (unscheduled_periods > 0) is INCOMPLETE
       and must NEVER be marked current (is_current = False).
    3. A partial solve (< total active sections) must NEVER be marked current (is_current = False)
       and must NEVER demote existing timetables.
    4. A complete solve (scheduled_section_count >= total active sections) can only become current
       if publish_if_complete is explicitly True AND is_validated is True AND unscheduled_periods == 0.
    
    Returns:
        (is_current: bool, should_demote_existing: bool)
    """
    if not is_validated or unscheduled_periods > 0:
        return False, False

    total_active_secs_q = await db_session.execute(
        select(func.count(Section.id)).where(Section.is_active == True)
    )
    total_active = total_active_secs_q.scalar() or 0

    if scheduled_section_count < total_active or total_active == 0:
        return False, False

    if publish_if_complete:
        return True, True

    return False, False


@router.get("/working-version-summary", response_model=WorkingVersionSummary)
async def get_working_version_summary(
    version_id: Optional[int] = Query(None, description="Specific timetable version ID to inspect")
):
    """
    Returns summary of the specified or current working timetable version, showing which sections
    are already scheduled, which are pending, and conflict tracking metadata.
    """
    async with async_session_factory() as db_session:
        sec_q = await db_session.execute(
            select(Section.name).where(Section.is_active == True).order_by(Section.name)
        )
        all_sections = [sn.strip() for sn in sec_q.scalars().all() if sn]

        working_ver = None
        if version_id is not None:
            ver_q = await db_session.execute(
                select(TimetableVersion).where(TimetableVersion.id == version_id)
            )
            working_ver = ver_q.scalars().first()

        if not working_ver:
            ver_q = await db_session.execute(
                select(TimetableVersion)
                .order_by(TimetableVersion.is_current.desc(), TimetableVersion.id.desc())
                .limit(10)
            )
            versions = ver_q.scalars().all()
            for v in versions:
                ec_q = await db_session.execute(
                    select(func.count(TimetableEntry.id)).where(TimetableEntry.timetable_version_id == v.id)
                )
                if (ec_q.scalar() or 0) > 0:
                    working_ver = v
                    break

            if not working_ver and versions:
                working_ver = versions[0]

        if not working_ver:
            return WorkingVersionSummary(
                version_id=None,
                version_label="None",
                total_sections=0,
                scheduled_sections=[],
                available_sections=all_sections,
                pending_sections=all_sections,
                total_entries=0,
                is_current=False,
                notes="No working timetable versions found in database."
            )

        sec_counts_q = await db_session.execute(
            select(
                Section.name,
                func.count(TimetableEntry.id),
                func.min(TimetableEntry.created_at),
                func.max(TimetableEntry.created_at)
            )
            .join(Section, TimetableEntry.section_id == Section.id)
            .where(TimetableEntry.timetable_version_id == working_ver.id)
            .group_by(Section.name)
            .order_by(Section.name)
        )
        scheduled_list = []
        scheduled_names = set()
        section_timestamps: Dict[str, str] = {}
        total_entries = 0
        for s_name, s_count, s_min_dt, s_max_dt in sec_counts_q.all():
            clean_name = str(s_name).strip()
            c_ist = format_indian_12h(s_min_dt) or format_indian_12h(working_ver.created_at)
            u_ist = format_indian_12h(s_max_dt) or c_ist
            scheduled_list.append({
                "name": clean_name,
                "slots": s_count,
                "slots_count": s_count,
                "created_at_ist": c_ist,
                "updated_at_ist": u_ist,
            })
            if c_ist:
                section_timestamps[clean_name] = c_ist
            scheduled_names.add(clean_name)
            total_entries += s_count

        pending_list = [s for s in all_sections if s not in scheduled_names]

        return WorkingVersionSummary(
            version_id=working_ver.id,
            version_label=working_ver.version_label,
            total_sections=len(scheduled_list),
            scheduled_sections=scheduled_list,
            available_sections=all_sections,
            pending_sections=pending_list,
            total_entries=total_entries,
            is_current=working_ver.is_current,
            notes=working_ver.notes,
            created_at_ist=format_indian_12h(working_ver.created_at),
            updated_at_ist=format_indian_12h(working_ver.updated_at),
            section_timestamps=section_timestamps
        )


@router.post("/generate-from-wizard", response_model=WizardGenerationResponse)
@router.post("/wizard", response_model=WizardGenerationResponse)
async def generate_from_wizard(req: TimetableGenerationRequest):
    """
    Ingests wizard parameters, queries live PostgreSQL tables for real course hours and faculty assignments,
    and runs the CP-SAT solver to generate a 100% clash-free timetable matrix.
    """
    start_time = time.time()
    logger.info(
        "[Wizard Solve] Received timetable generation request: sections=%s, mode=%s, is_incremental=%s, target_version_id=%s, requested_timeout=%s",
        req.sections,
        getattr(req, "generation_mode", "incremental"),
        getattr(req, "is_incremental", True),
        req.target_version_id,
        getattr(req, "solver_timeout_seconds", None),
    )

    if not req.sections:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one target section must be selected."
        )

    # 1. Fetch live Section metadata & Section-Subject allocations from PostgreSQL
    sections_list = []
    section_db_map: Dict[str, Section] = {}
    sec_subject_fac_map: Dict[tuple, str] = {}
    sec_subject_hours_map: Dict[tuple, int] = {}
    fallback_fac_pool: List[str] = []

    active_inst_id = current_institution_id() or getattr(req, "institution_id", None) or 1
    async with async_session_factory() as db_session:
        await _safe_set_tenant_session(db_session, active_inst_id)
        # Fetch target sections
        sec_q = await db_session.execute(select(Section).where(Section.name.in_(req.sections)))
        db_secs = sec_q.scalars().all()
        for s in db_secs:
            section_db_map[str(s.name)] = s
            sections_list.append({
                "id": s.name,
                "name": s.name,
                "year_level": s.year_level,
                "student_count": s.strength or 60,
                "strength": s.strength or 60,
                "anchor_room_id": s.anchor_room_id,
                "anchor_room_code": s.anchor_room_code,
            })

        sec_ids = [s.id for s in db_secs]

        # Fetch active faculty names and caps for pool
        fac_q = await db_session.execute(
            select(
                Faculty.id, Faculty.name, Faculty.max_hours_per_week, Faculty.designation,
                Faculty.cadre, Faculty.max_daily_classes, Faculty.relief_hours,
            )
            .where(Faculty.name.isnot(None))
            .order_by(Faculty.name)
        )
        fac_caps: Dict[str, int] = {}
        fac_daily_caps: Dict[str, int] = {}
        fac_cadres: Dict[str, str] = {}
        fac_id_to_name: Dict[int, str] = {}
        for fid, fn, max_h, desig, cadre, max_daily, relief_hours in fac_q.all():
            fn_clean = str(fn).strip()
            if fn_clean and ":" not in fn_clean and not fn_clean[0].isdigit() and fn_clean not in ["***", "-", "NONE"]:
                fac_id_to_name[fid] = fn_clean
                clean_u = fn_clean.upper()
                if any(clean_u.startswith(p) for p in ("I ", "II ", "III ", "IV ")) or any(k in clean_u for k in ("AIML-", "CS-", "DS-", "CSBS", "IOT")):
                    continue
                fallback_fac_pool.append(fn_clean)
                # Respect the calibrated max_hours_per_week directly from PostgreSQL
                base_cap = max_h if (max_h and 4 <= max_h <= 30) else 18
                eff_cap = max(1, base_cap - max(int(relief_hours or 0), 0))
                fac_caps[fn_clean] = eff_cap
                fac_caps[clean_u] = eff_cap
                fac_daily_caps[fn_clean] = int(max_daily or 5)
                fac_daily_caps[clean_u] = int(max_daily or 5)
                fac_daily_caps[re.sub(r"[^A-Z0-9]", "", clean_u)] = int(max_daily or 5)
                fac_cadres[fn_clean] = str(cadre or desig or "")
                fac_cadres[clean_u] = str(cadre or desig or "")

        def is_pseudo_or_section_faculty(f: Optional[str]) -> bool:
            if not f:
                return True
            u = f.strip().upper()
            if u in ("VIRTUAL", "NONE", "NULL", "TBD", "NA", "NOTASSIGNED", "-", "***", "FACULTY", "MENTOR"):
                return True
            if u.startswith("FACULTY (") or u.startswith("MENTOR ("):
                return True
            # Section codes mistakenly placed into faculty fields
            if any(u.startswith(p) for p in ("I ", "II ", "III ", "IV ", "I-", "II-", "III-", "IV-")):
                return True
            if any(k in u for k in ("AIML", "CSBS", "IOT", "DS-", "CS-", "BS(DS)", "MSC(DS)", "MTECH(DS)")):
                return True
            return False

        def is_self_directed_subject(sub_code: str, stype: str = "") -> bool:
            sc_u = sub_code.strip().upper()
            st_u = stype.strip().upper()
            if st_u in ("SL_EL", "LIBRARY", "IIC", "COUNSELLING", "MINORS", "HONORS", "SL", "LIB", "OE", "CRT"):
                return True
            if sc_u in ("22SL401", "22LB001", "22CN001", "22MH301", "22OE301", "SL", "LIB", "COUNSELLING", "MINORS", "HONORS", "MINORS/HONORS", "CRT-FSD", "OE", "LIBRARY"):
                return True
            if sc_u.startswith("22SL") or sc_u.startswith("22LB") or sc_u.startswith("22MH") or sc_u.startswith("22OE"):
                return True
            if any(k in sc_u for k in ("SL/EL", "SL_EL", "SELF LEARNING", "LIBRARY", "COUNSELL")):
                return True
            return False

        def is_pure_sl(sub_code: str, stype: str = "") -> bool:
            sc_u = sub_code.strip().upper()
            st_u = stype.strip().upper()
            if sc_u in ("22MH301", "22LB001", "22CN001", "22OE301", "MINORS", "HONORS", "MINORS/HONORS", "LIBRARY", "COUNSELLING", "LIB", "COUNSELL", "CRT-FSD", "CRT", "OE"):
                return False
            if st_u in ("MINORS", "HONORS", "LIBRARY", "COUNSELLING", "LIB", "CRT", "OE"):
                return False
            if any(k in sc_u for k in ("CRT", "OE")):
                return False
            return (
                sc_u.startswith("22SL")
                or sc_u in ("SL", "SL/EL", "SL_EL", "SELF LEARNING", "SELF-LEARNING")
                or st_u in ("SL", "SL_EL", "SL/EL")
                or any(k in sc_u for k in ("SL/EL", "SL_EL", "SELF LEARNING"))
            )

        def get_faculty_cap(f_name: Optional[str]) -> int:
            if not f_name:
                return 14
            f_clean = f_name.strip()
            if f_clean in fac_caps:
                return fac_caps[f_clean]
            if f_clean.upper() in fac_caps:
                return fac_caps[f_clean.upper()]
            return 14

        # Build known subject -> faculty mapping from existing SectionSubject assignments across all roles
        known_sub_fac_map: Dict[str, List[str]] = {}
        for role_col in (SectionSubject.lecture_faculty_id, SectionSubject.lab_lead_faculty_id, SectionSubject.tutorial_faculty_id):
            sub_fac_q = await db_session.execute(
                select(Subject.code, Faculty.name)
                .join(SectionSubject, SectionSubject.subject_id == Subject.id)
                .join(Faculty, role_col == Faculty.id)
                .where(role_col.isnot(None))
            )
            for s_code, f_name in sub_fac_q.all():
                if s_code and f_name:
                    clean_sc = str(s_code).strip().upper()
                    clean_fn = str(f_name).strip()
                    if clean_fn in fallback_fac_pool:
                        if clean_fn not in known_sub_fac_map.setdefault(clean_sc, []):
                            known_sub_fac_map[clean_sc].append(clean_fn)
        def resolve_real_faculty(sec_n: str, subj_c: str, role_sfx: str = "") -> str:
            if CPSATSolver.is_self_directed_subject(role_sfx, subj_c):
                return ""
            clean_c = subj_c.split("(")[0].strip().upper()
            cands = known_sub_fac_map.get(clean_c, [])
            if cands:
                idx = abs(hash(f"{sec_n}_{clean_c}_{role_sfx}")) % len(cands)
                return cands[idx]
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"No recorded subject-qualified faculty for {sec_n} / {subj_c} ({role_sfx}). Approve a component faculty mapping before generation.",
            )

        # Keep recorded component teachers separate: the approved lecture,
        # tutorial and practical assignments may belong to different people.
        section_subject_lead: Dict[Tuple[str, str, str], str] = {}
        allocated_faculty_hours: Dict[str, int] = defaultdict(int)

        def get_balanced_faculty(base_fac: Optional[str], sec_n: str, subj_c: str, role_sfx: str, slots: int) -> str:
            clean_c = subj_c.split("(")[0].strip().upper()
            sec_clean = sec_n.strip().upper()
            cache_key = (sec_clean, clean_c, role_sfx.strip().upper())

            # Discard corrupted section names mistakenly stored as faculty
            if is_pseudo_or_section_faculty(base_fac):
                base_fac = None

            # 1. If this section and subject already has a locked lead faculty, ALWAYS return them
            if cache_key in section_subject_lead:
                lead = section_subject_lead[cache_key]
                allocated_faculty_hours[lead] += slots
                return lead

            # 2. If explicit base faculty is provided in DB/request, ALWAYS use them as the lead
            # NEVER replace or eject a designated teacher with an 'available' candidate!
            if base_fac and base_fac.strip():
                fac_name = base_fac.strip()
                section_subject_lead[cache_key] = fac_name
                allocated_faculty_hours[fac_name] += slots
                return fac_name

            # 3. Only if no faculty was assigned in DB/request, resolve a qualified instructor
            cands = [c for c in known_sub_fac_map.get(clean_c, []) if not is_pseudo_or_section_faculty(c)]
            if cands:
                cands.sort(key=lambda x: (allocated_faculty_hours[x], x))
                chosen = cands[0]
                section_subject_lead[cache_key] = chosen
                allocated_faculty_hours[chosen] += slots
                return chosen

            fac = resolve_real_faculty(sec_n, subj_c, role_sfx)
            section_subject_lead[cache_key] = fac
            allocated_faculty_hours[fac] += slots
            return fac

        # Fetch section_subjects with joined subjects and faculty
        sec_db_subjects: Dict[str, List[Dict[str, Any]]] = {}
        if sec_ids:
            ss_q = await db_session.execute(
                select(SectionSubject, Subject)
                .options(
                    selectinload(SectionSubject.lecture_faculty),
                    selectinload(SectionSubject.tutorial_faculty),
                    selectinload(SectionSubject.lab_lead_faculty)
                )
                .join(Subject, SectionSubject.subject_id == Subject.id)
                .where(SectionSubject.section_id.in_(sec_ids))
            )
            for ss_row, sub_row in ss_q.all():
                sec_obj = next((s for s in db_secs if s.id == ss_row.section_id), None)
                if not sec_obj:
                    continue
                s_name = sec_obj.name
                sub_code = sub_row.code.strip().upper()
                stype = getattr(sub_row, "slot_type", "L") or "L"
                sub_full_name = getattr(sub_row, "full_name", None) or getattr(sub_row, "name", None) or sub_code

                # HC-14: 3rd and 4th years receive exactly 0 library slots
                if sec_obj and sec_obj.year_level in (3, 4) and any(k in sub_code for k in ("LIB", "LIBRARY", "22LB")):
                    continue

                is_idp = (any(k in sub_code for k in ("IDP", "INTERDISCIPLINARY", "INTER-DEPARTMENTAL")) or stype == "IDP")
                is_oe = (any(k in sub_code for k in ("OE", "22OE", "OPEN ELECTIVE")) or stype == "OE")

                # Check lecture
                if (ss_row.lecture_slots_needed or 0) > 0:
                    l_needed = max(2, ss_row.lecture_slots_needed) if is_idp else ss_row.lecture_slots_needed
                    is_self_d = (
                        (stype in ("SL_EL", "LIBRARY", "IIC", "COUNSELLING", "MINORS", "HONORS", "SL", "LIB", "OE"))
                        or (sub_code in ("SL", "LIB", "COUNSELLING", "MINORS/HONORS", "CRT-FSD", "OE", "22SL401", "22LB001", "22CN001", "22MH301", "22OE301"))
                        or any(k in sub_code for k in ("SL/EL", "SL_EL", "SELF LEARNING", "LIBRARY", "22SL", "22LB", "22CN", "22MH", "22OE"))
                        or is_oe
                    )
                    raw_l_fac = ss_row.lecture_faculty.name if ss_row.lecture_faculty else None
                    l_fac = f"MENTOR ({s_name})" if is_self_d else get_balanced_faculty(raw_l_fac, s_name, sub_code, "L", l_needed)
                    self_d_type = (
                        stype if stype in ("SL_EL", "LIBRARY", "IIC", "COUNSELLING", "MINORS", "HONORS", "SL", "LIB", "OE")
                        else ("SL_EL" if (any(k in sub_code for k in ("SL", "EL", "22SL")) and not any(k in sub_code for k in ("CRT", "OE", "22OE")))
                        else ("LIBRARY" if ("LIB" in sub_code or "22LB" in sub_code)
                        else ("MINORS" if ("MINOR" in sub_code or "HONOR" in sub_code or "22MH" in sub_code)
                        else ("COUNSELLING" if ("COUNSELL" in sub_code or "22CN" in sub_code)
                        else ("OE" if is_oe
                        else "L")))))
                    )
                    sec_db_subjects.setdefault(s_name, []).append({
                        "subject_code": sub_code,
                        "subject_name": sub_full_name,
                        "subject_type": "IDP" if is_idp else (self_d_type if is_self_d else "L"),
                        "slots_needed": l_needed,
                        "faculty_name": l_fac,
                        "continuous_slots": 2 if is_idp else 1,
                        "co_faculty": []
                    })
                # Check tutorial
                if (ss_row.tutorial_slots_needed or 0) > 0:
                    t_needed = ss_row.tutorial_slots_needed
                    raw_t_fac = ss_row.tutorial_faculty.name if ss_row.tutorial_faculty else (ss_row.lecture_faculty.name if ss_row.lecture_faculty else None)
                    t_fac = get_balanced_faculty(raw_t_fac, s_name, sub_code, "T", t_needed)
                    sec_db_subjects.setdefault(s_name, []).append({
                        "subject_code": f"{sub_code}(T)",
                        "subject_name": f"{sub_full_name} (Tutorial)",
                        "subject_type": "T",
                        "slots_needed": t_needed,
                        "faculty_name": t_fac,
                        "continuous_slots": 1,
                        "co_faculty": []
                    })
                # Check lab (Rule G2: IDP is strictly 1 session of 2 continuous periods; do not duplicate)
                if (ss_row.lab_slots_needed or 0) > 0 and not is_idp:
                    p_needed = ss_row.lab_slots_needed
                    raw_p_fac = ss_row.lab_lead_faculty.name if ss_row.lab_lead_faculty else (ss_row.lecture_faculty.name if ss_row.lecture_faculty else None)
                    p_fac = get_balanced_faculty(raw_p_fac, s_name, sub_code, "P", p_needed)
                    co_facs = []
                    if ss_row.lab_co_faculty_ids and isinstance(ss_row.lab_co_faculty_ids, list):
                        for cid in ss_row.lab_co_faculty_ids:
                            cname = fac_id_to_name.get(cid)
                            if cname and not is_pseudo_or_section_faculty(cname) and cname != p_fac:
                                co_facs.append(cname)
                    sec_db_subjects.setdefault(s_name, []).append({
                        "subject_code": f"{sub_code}(P)",
                        "subject_name": f"{sub_full_name} (Lab)",
                        "subject_type": "P",
                        "slots_needed": p_needed,
                        "faculty_name": p_fac,
                        "continuous_slots": ss_row.lab_consecutive_override if ss_row.lab_consecutive_override else min(3, p_needed),
                        "co_faculty": co_facs
                    })
                elif (ss_row.lab_slots_needed or 0) > 0 and is_idp and (ss_row.lecture_slots_needed or 0) == 0:
                    # IDP recorded as lab-only (e.g., III IOT) - add exactly one 2-hour IDP block
                    raw_p_fac = ss_row.lab_lead_faculty.name if ss_row.lab_lead_faculty else (ss_row.lecture_faculty.name if ss_row.lecture_faculty else None)
                    p_fac = get_balanced_faculty(raw_p_fac, s_name, sub_code, "P", 2)
                    sec_db_subjects.setdefault(s_name, []).append({
                        "subject_code": sub_code,
                        "subject_name": f"{sub_full_name} (Project)",
                        "subject_type": "IDP",
                        "slots_needed": 2,
                        "faculty_name": p_fac,
                        "continuous_slots": 2,
                        "co_faculty": []
                    })

    # If any selected section wasn't in DB, provide default fallback
    for sec_name in req.sections:
        if not any(s["id"] == sec_name for s in sections_list):
            sections_list.append({"id": sec_name, "student_count": 60})

    # 2. Map course assignments and faculty per section
    section_subjects = []
    faculty_map: Dict[str, List[str]] = {}

    for sec_idx, sec in enumerate(req.sections, start=1):
        sec_match = next((s for s in db_secs if s.name == sec or s.id == sec), None)
        is_senior = bool(sec_match and sec_match.year_level in (3, 4))

        # Check for assignments designated specifically for this section
        matched_assigns = []
        if req.assignments:
            matched_assigns = [
                a for a in req.assignments
                if (getattr(a, "section_name", None) or getattr(a, "section", None) or getattr(a, "section_id", None)) == sec
            ]

        if matched_assigns:
            # 1. Use the specifically matched course assignments for this section
            # A. Deduplicate typo / redundant courses (e.g. MFSC when MFCS exists, duplicate LIB/LIBRARY)
            has_mfcs = any("MFCS" in str(getattr(it, "subject_code", "")).upper() for it in matched_assigns)
            clean_assigns = []
            for it in matched_assigns:
                sc_up = str(getattr(it, "subject_code", "")).strip().upper()
                if has_mfcs and "MFSC" in sc_up:
                    continue
                if "LIBRARY" in sc_up and any("LIB" == str(getattr(o, "subject_code", "")).strip().upper() for o in clean_assigns):
                    continue
                clean_assigns.append(it)

            # B. Check total demanded hours against institutional year quota (HC-12)
            y_lvl = getattr(sec_match, "year_level", 2) or 2
            # Harmonized Section Quota (HC-12): Yr 2 = 43, Yr 3 = 45, Yr 4 = 39-41
            is_fourth_sec = (y_lvl == 4) or any(sec.upper().startswith(p) for p in ("IV ", "IV-", "IV_")) or " IV" in sec.upper()
            is_cs_ds = any(k in sec.upper() for k in ("CS", "DS")) and "CSBS" not in sec.upper()
            sec_quota = 43 if y_lvl == 2 else (45 if y_lvl == 3 else ((41 if is_cs_ds else 39) if is_fourth_sec else 45))
            assign_needed_map = {}
            for idx_a, assign in enumerate(clean_assigns):
                is_idp = any(k in assign.subject_code.upper() for k in ("IDP", "INTERDISCIPLINARY", "INTER-DEPARTMENTAL")) or getattr(assign, "subject_type", "") == "IDP"
                is_cc = any(k in assign.subject_code.upper() for k in ("CC", "COMPETITIVE CODING"))
                default_hours = 4 if is_cc else (2 if assign.subject_type == "P" else 3)
                needed_slots = 2 if is_idp else getattr(assign, "weekly_hours", default_hours)
                assign_needed_map[idx_a] = needed_slots

            if is_fourth_sec:
                # 4th Year Architecture (HC-10 & HC-12):
                # Core non-SL courses allow up to 29-31 slots (including Minors) to preserve accredited syllabus
                core_indices = [
                    idx_a for idx_a, assign in enumerate(clean_assigns)
                    if not is_pure_sl(str(getattr(assign, "subject_code", "")), str(getattr(assign, "subject_type", "")))
                ]
                tot_core = sum(assign_needed_map[i] for i in core_indices)
                max_core_allowed = 31 if is_cs_ds else 29
                if tot_core > max_core_allowed:
                    excess_core = tot_core - max_core_allowed
                    # 1. Trim non-lab courses with >3 slots down to 3
                    for i in core_indices:
                        if excess_core <= 0:
                            break
                        assign = clean_assigns[i]
                        st = str(getattr(assign, "subject_type", "")).upper()
                        if st not in ("P", "LAB") and assign_needed_map[i] > 3:
                            trim_amt = min(excess_core, assign_needed_map[i] - 3)
                            assign_needed_map[i] -= trim_amt
                            excess_core -= trim_amt
                    # 2. Trim tutorials with >1 slot down to 1
                    if excess_core > 0:
                        for i in core_indices:
                            if excess_core <= 0:
                                break
                            assign = clean_assigns[i]
                            st = str(getattr(assign, "subject_type", "")).upper()
                            if st == "T" and assign_needed_map[i] > 1:
                                trim_amt = min(excess_core, assign_needed_map[i] - 1)
                                assign_needed_map[i] -= trim_amt
                                excess_core -= trim_amt
            else:
                tot_demanded = sum(assign_needed_map.values())
                if tot_demanded > sec_quota:
                    excess = tot_demanded - sec_quota
                    for idx_a, assign in enumerate(clean_assigns):
                        if excess <= 0:
                            break
                        sc_up = str(assign.subject_code).strip().upper()
                        cur_needed = assign_needed_map[idx_a]
                        if sc_up in ("SL", "SL/EL", "SL_EL", "SELF LEARNING") and cur_needed > 2:
                            trim_amount = min(excess, cur_needed - 2)
                            assign_needed_map[idx_a] -= trim_amount
                            excess -= trim_amount

            for idx, assign in enumerate(clean_assigns, start=101):
                if is_senior and any(k in assign.subject_code.upper() for k in ("LIB", "LIBRARY")):
                    continue
                sub_id = f"{sec}_{assign.subject_code}_{sec_idx:02d}_{idx}"
                co_facs = [co.strip() for co in getattr(assign, "co_faculty", []) if co.strip()]
                is_idp = any(k in assign.subject_code.upper() for k in ("IDP", "INTERDISCIPLINARY", "INTER-DEPARTMENTAL")) or getattr(assign, "subject_type", "") == "IDP"
                needed_slots = assign_needed_map.get(idx - 101, 2 if is_idp else getattr(assign, "weekly_hours", 2 if assign.subject_type == "P" else 3))
                c_slots = 2 if is_idp else min(2, getattr(assign, "continuous_slots", 2 if assign.subject_type == "P" else 1))
                fac_name = assign.faculty_name.strip() if assign.faculty_name else resolve_real_faculty(sec, assign.subject_code, assign.subject_type)

                section_subjects.append({
                    "section_id": sec,
                    "subject_id": sub_id,
                    "subject_code": assign.subject_code,
                    "subject_name": getattr(assign, "subject_name", None) or getattr(assign, "name", None) or assign.subject_code,
                    "subject_type": "IDP" if is_idp else assign.subject_type,
                    "total_slots_needed": needed_slots,
                    "faculty_name": fac_name,
                    "co_faculty": co_facs,
                    "continuous_slots": c_slots
                })
                if fac_name:
                    faculty_map.setdefault(fac_name, []).append(assign.subject_code)
                for co in co_facs:
                    if co not in faculty_map:
                        faculty_map[co] = []
                    if assign.subject_code not in faculty_map[co]:
                        faculty_map[co].append(assign.subject_code)

        elif sec in sec_db_subjects and len(sec_db_subjects[sec]) > 0:
            # 2. Use live verified database curriculum for this section
            raw_c_items = sec_db_subjects[sec]

            # A. Deduplicate typo / redundant courses (e.g. MFSC when MFCS exists, duplicate LIB/LIBRARY)
            has_mfcs = any("MFCS" in str(it.get("subject_code", "")).upper() for it in raw_c_items)
            clean_c_items = []
            for it in raw_c_items:
                sc_up = str(it.get("subject_code", "")).strip().upper()
                if has_mfcs and "MFSC" in sc_up:
                    continue  # Skip MFSC typo if MFCS already present
                if "LIBRARY" in sc_up and any("LIB" == str(o.get("subject_code", "")).strip().upper() for o in clean_c_items):
                    continue
                clean_c_items.append(dict(it))

            # B. Check total demanded hours against institutional year quota (HC-12)
            # Harmonized Section Quota (HC-12): Yr 2 = 43, Yr 3 = 45, Yr 4 = 39-41
            y_lvl = getattr(sec_match, "year_level", 2) or 2
            is_fourth_sec = (y_lvl == 4) or any(sec.upper().startswith(p) for p in ("IV ", "IV-", "IV_")) or " IV" in sec.upper()
            is_cs_ds = any(k in sec.upper() for k in ("CS", "DS")) and "CSBS" not in sec.upper()
            sec_quota = 43 if y_lvl == 2 else (45 if y_lvl == 3 else ((41 if is_cs_ds else 39) if is_fourth_sec else 45))

            if is_fourth_sec:
                # 4th Year Architecture (HC-10 & HC-12):
                # 1. Filter out phantom junior courses or dummy locks that might linger in DB (e.g. 22AM201 or unassigned 22MH301)
                clean_c_items = [
                    it for it in clean_c_items
                    if not str(it.get("subject_code", "")).strip().upper().startswith("22AM201")
                ]
                # 2. SL_EL is strictly 12 morning slots (P1-P2 MON-SAT, 2 continuous slots per day).
                # 3. Core academic subjects allow up to 25-27 slots/week (excluding 4h Minors/Honors and 12h SL_EL).
                sl_c = next((it for it in clean_c_items if is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", "")))), None)
                if sl_c:
                    sl_c["slots_needed"] = 12
                    sl_c["continuous_slots"] = 2
                    sl_c["subject_code"] = "SL_EL"
                    sl_c["subject_type"] = "SL_EL"
                else:
                    clean_c_items.append({
                        "subject_code": "SL_EL",
                        "subject_type": "SL_EL",
                        "slots_needed": 12,
                        "continuous_slots": 2,
                        "faculty_name": f"MENTOR ({sec})",
                        "co_faculty": []
                    })
                core_c = [
                    it for it in clean_c_items
                    if not is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", "")))
                    and not CPSATSolver.is_minors_subject(it.get("subject_code", ""), it.get("subject_type", ""), it.get("subject_name", ""))
                ]
                tot_core = sum(it.get("slots_needed", 0) for it in core_c)
                max_core_allowed = 27 if is_cs_ds else 25
                if tot_core > max_core_allowed:
                    excess_core = tot_core - max_core_allowed
                    # 1. Trim non-lab courses with >3 slots down to 3
                    for it in core_c:
                        if excess_core <= 0:
                            break
                        st = str(it.get("subject_type", "")).upper()
                        if st not in ("P", "LAB") and it.get("slots_needed", 0) > 3:
                            trim_amt = min(excess_core, it["slots_needed"] - 3)
                            it["slots_needed"] -= trim_amt
                            excess_core -= trim_amt
                    # 2. Trim tutorials with >1 slot down to 1
                    if excess_core > 0:
                        for it in core_c:
                            if excess_core <= 0:
                                break
                            st = str(it.get("subject_type", "")).upper()
                            if st == "T" and it.get("slots_needed", 0) > 1:
                                trim_amt = min(excess_core, it["slots_needed"] - 1)
                                it["slots_needed"] -= trim_amt
                                excess_core -= trim_amt
            else:
                tot_demanded = sum(it.get("slots_needed", 0) for it in clean_c_items)
                if tot_demanded > sec_quota:
                    excess = tot_demanded - sec_quota
                    # 1. Trim excess from self-learning / SL slots first
                    for it in clean_c_items:
                        if excess <= 0:
                            break
                        sc_up = str(it.get("subject_code", "")).strip().upper()
                        if sc_up in ("SL", "SL/EL", "SL_EL", "SELF LEARNING") and it.get("slots_needed", 0) > 2:
                            trim_amount = min(excess, it["slots_needed"] - 2)
                            it["slots_needed"] -= trim_amount
                            excess -= trim_amount
                    # 2. Trim from non-lab courses with >3 slots down to 3
                    if excess > 0:
                        for it in clean_c_items:
                            if excess <= 0:
                                break
                            st = str(it.get("subject_type", "")).upper()
                            if st not in ("P", "LAB") and it.get("slots_needed", 0) > 3:
                                trim_amount = min(excess, it["slots_needed"] - 3)
                                it["slots_needed"] -= trim_amount
                                excess -= trim_amount
                    # 3. Trim from non-lab courses with >2 slots down to 2
                    if excess > 0:
                        for it in clean_c_items:
                            if excess <= 0:
                                break
                            st = str(it.get("subject_type", "")).upper()
                            if st not in ("P", "LAB") and it.get("slots_needed", 0) > 2:
                                trim_amount = min(excess, it["slots_needed"] - 2)
                                it["slots_needed"] -= trim_amount
                                excess -= trim_amount
                    # 4. If excess still remains, trim tutorials with >1 slot down to 1
                    if excess > 0:
                        for it in clean_c_items:
                            if excess <= 0:
                                break
                            st = str(it.get("subject_type", "")).upper()
                            if st == "T" and it.get("slots_needed", 0) > 1:
                                trim_amount = min(excess, it["slots_needed"] - 1)
                                it["slots_needed"] -= trim_amount
                                excess -= trim_amount

            for idx, c_item in enumerate(clean_c_items, start=101):
                if is_senior and any(k in c_item["subject_code"].upper() for k in ("LIB", "LIBRARY")):
                    continue
                sub_id = f"{sec}_{c_item['subject_code']}_{sec_idx:02d}_{idx}"
                fac_name = c_item["faculty_name"]
                is_idp = any(k in c_item["subject_code"].upper() for k in ("IDP", "INTERDISCIPLINARY", "INTER-DEPARTMENTAL")) or c_item.get("subject_type") == "IDP"
                is_sl = is_pure_sl(c_item["subject_code"], c_item.get("subject_type", ""))
                c_slots = 2 if (is_idp or (is_fourth_sec and is_sl)) else c_item["continuous_slots"]
                needed_slots = max(2, c_item["slots_needed"]) if is_idp else c_item["slots_needed"]
                section_subjects.append({
                    "section_id": sec,
                    "subject_id": sub_id,
                    "subject_code": c_item["subject_code"],
                    "subject_name": c_item.get("subject_name") or c_item.get("name") or c_item["subject_code"],
                    "subject_type": "IDP" if is_idp else c_item["subject_type"],
                    "total_slots_needed": needed_slots,
                    "faculty_name": fac_name,
                    "co_faculty": c_item.get("co_faculty", []),
                    "continuous_slots": c_slots
                })
                if fac_name:
                    faculty_map.setdefault(fac_name, []).append(c_item["subject_code"])

        elif req.assignments:
            # 3. Untagged assignments in request: broadcast/apply to selected sections
            for idx, assign in enumerate(req.assignments, start=101):
                if is_senior and any(k in assign.subject_code.upper() for k in ("LIB", "LIBRARY")):
                    continue
                sub_id = f"{sec}_{assign.subject_code}_{sec_idx:02d}_{idx}"
                co_facs = [co.strip() for co in getattr(assign, "co_faculty", []) if co.strip()]
                is_idp = any(k in assign.subject_code.upper() for k in ("IDP", "INTERDISCIPLINARY", "INTER-DEPARTMENTAL")) or getattr(assign, "subject_type", "") == "IDP"
                is_cc = any(k in assign.subject_code.upper() for k in ("CC", "COMPETITIVE CODING"))
                default_hours = 4 if is_cc else (2 if assign.subject_type == "P" else 3)
                needed_slots = 2 if is_idp else getattr(assign, "weekly_hours", default_hours)
                c_slots = 2 if (is_idp or is_cc) else min(2, getattr(assign, "continuous_slots", 2 if assign.subject_type == "P" else 1))
                fac_name = assign.faculty_name.strip() if assign.faculty_name else resolve_real_faculty(sec, assign.subject_code, assign.subject_type)

                section_subjects.append({
                    "section_id": sec,
                    "subject_id": sub_id,
                    "subject_code": assign.subject_code,
                    "subject_name": getattr(assign, "subject_name", None) or getattr(assign, "name", None) or assign.subject_code,
                    "subject_type": "IDP" if is_idp else assign.subject_type,
                    "total_slots_needed": needed_slots,
                    "faculty_name": fac_name,
                    "co_faculty": co_facs,
                    "continuous_slots": c_slots
                })
                if fac_name:
                    faculty_map.setdefault(fac_name, []).append(assign.subject_code)
                for co in co_facs:
                    if co not in faculty_map:
                        faculty_map[co] = []
                    if assign.subject_code not in faculty_map[co]:
                        faculty_map[co].append(assign.subject_code)

    # Rule G2: Ensure IDP is strictly scheduled as 2 continuous periods only (no single periods)
    for ss_item in section_subjects:
        sc_u = str(ss_item.get("subject_code", "")).strip().upper()
        st_u = str(ss_item.get("subject_type", "")).strip().upper()
        if "IDP" in sc_u or "INTERDISCIPLINARY" in sc_u or st_u == "IDP":
            ss_item["continuous_slots"] = 2
            cur_slots = int(ss_item.get("total_slots_needed") or 2)
            if cur_slots < 2:
                ss_item["total_slots_needed"] = 2
            elif cur_slots % 2 != 0:
                ss_item["total_slots_needed"] = (cur_slots // 2 + 1) * 2

    # HC-12: Universal Section Quota Normalization (Yr 2: 36-43 slots/wk, Yr 3: 45 slots/wk, Yr 4: 43 slots/wk)
    for sec_name in req.sections:
        sec_str = sec_name.strip().upper()
        sec_items = [
            it for it in section_subjects
            if str(it.get("section_id", "")).strip().upper() == sec_str
            or str(it.get("section_name", "")).strip().upper() == sec_str
        ]
        sec_total = sum(int(it.get("total_slots_needed") or 0) for it in sec_items)
        is_fourth = any(sec_str.startswith(p) for p in ("IV ", "IV-", "IV_")) or " IV" in sec_str

        if is_fourth:
            is_cs_ds = any(k in sec_str for k in ("IV DS", "IV CS")) and "CSBS" not in sec_str
            target_quota = 41 if is_cs_ds else 39
            # Filter out phantom junior courses in 4th year (22AM201)
            sec_items = [
                it for it in sec_items
                if not str(it.get("subject_code", "")).strip().upper().startswith("22AM201")
            ]
            section_subjects[:] = [
                it for it in section_subjects
                if not (
                    (str(it.get("section_id", "")).strip().upper() == sec_str or str(it.get("section_name", "")).strip().upper() == sec_str)
                    and str(it.get("subject_code", "")).strip().upper().startswith("22AM201")
                )
            ]
            # In 4th Year, SL_EL is strictly 12 morning slots (P1-P2 MON-SAT, HC-10)
            sl_item = next(
                (it for it in sec_items if is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", "")))),
                None
            )
            if sl_item:
                sl_item["total_slots_needed"] = 12
                sl_item["continuous_slots"] = 2
                sl_item["is_self_directed"] = True
            else:
                mentor_name = f"MENTOR ({sec_name})"
                new_sl = {
                    "id": f"{sec_name}_SL_PAD",
                    "section_id": sec_name,
                    "section_name": sec_name,
                    "subject_id": f"{sec_name}_SL_EL",
                    "subject_code": "SL_EL",
                    "subject_name": "Self Learning / Experiential Learning",
                    "subject_type": "SL_EL",
                    "faculty_name": mentor_name,
                    "co_faculty": [],
                    "total_slots_needed": 12,
                    "continuous_slots": 2,
                    "is_self_directed": True
                }
                section_subjects.append(new_sl)
                sec_items.append(new_sl)
                if mentor_name not in faculty_map:
                    faculty_map[mentor_name] = ["SL_EL"]

            # Check core non-SL, non-Minors subjects: up to 25-27 slots
            core_items = [
                it for it in sec_items
                if not is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", "")))
                and not CPSATSolver.is_minors_subject(it.get("subject_code", ""), it.get("subject_type", ""), it.get("subject_name", ""))
            ]
            core_total = sum(int(it.get("total_slots_needed") or 0) for it in core_items)
            max_core_allowed = 27 if is_cs_ds else 25
            if core_total > max_core_allowed:
                excess_core = core_total - max_core_allowed
                # 1. Trim non-lab courses with >3 slots down to 3
                for it in core_items:
                    if excess_core <= 0:
                        break
                    st = str(it.get("subject_type", "")).upper()
                    if st not in ("P", "LAB"):
                        cur_val = int(it.get("total_slots_needed") or 0)
                        if cur_val > 3:
                            can_trim = min(cur_val - 3, excess_core)
                            it["total_slots_needed"] = cur_val - can_trim
                            excess_core -= can_trim
                # 2. Trim tutorials with >1 slot down to 1
                if excess_core > 0:
                    for it in core_items:
                        if excess_core <= 0:
                            break
                        st = str(it.get("subject_type", "")).upper()
                        if st == "T":
                            cur_val = int(it.get("total_slots_needed") or 0)
                            if cur_val > 1:
                                can_trim = min(cur_val - 1, excess_core)
                                it["total_slots_needed"] = cur_val - can_trim
                                excess_core -= can_trim
        else:
            is_masters = any(k in sec_str for k in ("MSC", "MTECH", "M.SC", "M.TECH"))
            if is_masters:
                target_quota = sec_total  # Respect postgraduate curriculum hours without artificial padding
            elif any(sec_str.startswith(p) for p in ("I ", "I-", "I_")) or sec_str.startswith("1"):
                target_quota = min(36, sec_total) if sec_total > 0 else 35
            elif any(sec_str.startswith(p) for p in ("II ", "II-", "II_")) or " II" in sec_str:
                # Dynamic Year 2 Quota: Respect natural accredited syllabus up to max 43 available weekly slots
                # (Leaves Wed P5 counselling and Wed/Thu P7-P8 minors intact)
                target_quota = min(43, max(36, sec_total))
            else:
                target_quota = 45  # Default 3rd Year: 45 slots/week

            if (not req.assignments or sec_total >= 25) and sec_total < target_quota:
                diff = target_quota - sec_total
                sl_item = next(
                    (it for it in sec_items if is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", "")))),
                    None
                )
                if sl_item:
                    sl_item["total_slots_needed"] = int(sl_item.get("total_slots_needed") or 0) + diff
                else:
                    mentor_name = f"MENTOR ({sec_name})"
                    new_sl = {
                        "id": f"{sec_name}_SL_PAD",
                        "section_id": sec_name,
                        "section_name": sec_name,
                        "subject_id": f"{sec_name}_SL_PAD",
                        "subject_code": "SL",
                        "subject_name": "Self Learning",
                        "subject_type": "SL",
                        "faculty_name": mentor_name,
                        "co_faculty": [],
                        "total_slots_needed": diff,
                        "continuous_slots": 1,
                        "is_self_directed": True
                    }
                    section_subjects.append(new_sl)
                    if mentor_name not in faculty_map:
                        faculty_map[mentor_name] = ["SL"]
            elif sec_total > target_quota:
                excess = sec_total - target_quota
                # 1. Trim pure SL/self-directed first
                for it in sec_items:
                    if excess <= 0:
                        break
                    if is_pure_sl(str(it.get("subject_code", "")), str(it.get("subject_type", ""))):
                        cur_val = int(it.get("total_slots_needed") or 0)
                        can_trim = min(cur_val, excess)
                        it["total_slots_needed"] = cur_val - can_trim
                        excess -= can_trim
                # 2. Trim non-lab courses with >3 slots down to 3
                if excess > 0:
                    for it in sec_items:
                        if excess <= 0:
                            break
                        st = str(it.get("subject_type", "")).upper()
                        if st not in ("P", "LAB"):
                            cur_val = int(it.get("total_slots_needed") or 0)
                            if cur_val > 3:
                                can_trim = min(cur_val - 3, excess)
                                it["total_slots_needed"] = cur_val - can_trim
                                excess -= can_trim
                # 3. Trim non-lab courses with >2 slots down to 2
                if excess > 0:
                    for it in sec_items:
                        if excess <= 0:
                            break
                        st = str(it.get("subject_type", "")).upper()
                        if st not in ("P", "LAB"):
                            cur_val = int(it.get("total_slots_needed") or 0)
                            if cur_val > 2:
                                can_trim = min(cur_val - 2, excess)
                                it["total_slots_needed"] = cur_val - can_trim
                                excess -= can_trim
                # 4. Trim tutorials with >1 slot down to 1
                if excess > 0:
                    for it in sec_items:
                        if excess <= 0:
                            break
                        st = str(it.get("subject_type", "")).upper()
                        if st == "T":
                            cur_val = int(it.get("total_slots_needed") or 0)
                            if cur_val > 1:
                                can_trim = min(cur_val - 1, excess)
                                it["total_slots_needed"] = cur_val - can_trim
                                excess -= can_trim

    if not section_subjects:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No course assignments found in database or request for the selected sections."
        )

    # 3. Dynamic Room Pool from PostgreSQL
    custom_rooms = getattr(req, "rooms", None)
    if custom_rooms:
        rooms_list = custom_rooms
    else:
        rooms_list = []
        try:
            async with async_session_factory() as db_session:
                await _safe_set_tenant_session(db_session, active_inst_id)
                r_q = await db_session.execute(
                    select(Room).where(Room.is_available == True).order_by(Room.code)
                )
                db_rooms = r_q.scalars().all()
                if db_rooms:
                    seen_canons = set()
                    rooms_list = []
                    for r in db_rooms:
                        raw_c = str(r.code).strip()
                        if raw_c in ("--", "/AL/IL", "VIRTUAL_LIBRARY"):
                            continue
                        canon_c = ConstraintRules.canonical_room_code(raw_c)
                        if not canon_c or canon_c in seen_canons:
                            continue
                        seen_canons.add(canon_c)
                        rooms_list.append({
                            "id": canon_c,
                            "code": canon_c,
                            "capacity": r.capacity or 66,
                            "room_type": r.room_type or "classroom",
                            "block": getattr(r, "block", "Aryabhatta Bhavan / U-Block"),
                            "gpu_capable": bool(getattr(r, "gpu_capable", False))
                        })
        except Exception as ex:
            logger.warning("[Wizard Room DB Warning] %s", ex)

        if not rooms_list:
            from app.services.room_service import RoomService
            seed_r = RoomService._get_seed_rooms()
            rooms_list = [{"id": str(r["code"]), "capacity": r.get("capacity", 66), "room_type": r.get("room_type", "classroom"), "block": r.get("block", "U-Block")} for r in seed_r]

    # 4. Build Time Slots (MON..SAT, Periods 1..8)
    time_slots = []
    for day in ["MON", "TUE", "WED", "THU", "FRI", "SAT"]:
        for period in range(1, 9):
            time_slots.append({
                "id": f"{day}_{period}",
                "day": day,
                "period": period,
                "is_blocked": False
            })

    total_needed_slots = sum(s.get("total_slots_needed", 0) for s in section_subjects)
    logger.info(
        "[Wizard Solve] Prepared inputs: %d section(s) %s, %d subject courses (%d total slots needed), %d rooms, %d time slots",
        len(sections_list),
        [s.get("name") or s.get("id") for s in sections_list],
        len(section_subjects),
        total_needed_slots,
        len(rooms_list),
        len(time_slots),
    )

    # Resolve the current rules before preflight and solver dispatch.
    from app.services.constraint_context_service import ConstraintContextService
    await ConstraintContextService.refresh_if_needed(force=True)

    # 5. Run Pre-Flight Capacity & Workload Diagnostics
    from app.services.preflight_analyzer import PreflightAnalyzer
    preflight = PreflightAnalyzer.analyze_request(sections_list, section_subjects, rooms_list, time_slots)

    # 6. Execute Parallel Solver Engine (Guided by Laya System 1 Neural Hints)
    warm_start_hints = []
    try:
        from app.services.laya_cpsat_integrator import LayaCPSATIntegrator
        warm_start_hints = LayaCPSATIntegrator.generate_warm_start_hints(
            sections=sections_list,
            section_subjects=section_subjects,
            rooms=rooms_list,
            time_slots=time_slots,
        )
    except Exception:
        pass

    # 5.5 Incremental Section Clash-Tracking & Existing Slot Pruning
    blocked_room_slots = set()
    blocked_faculty_slots = set()
    locked_sections = set()
    target_version_obj = None

    gen_mode = getattr(req, "generation_mode", "incremental")
    is_incremental = getattr(req, "is_incremental", True) if gen_mode != "fresh" else False
    if gen_mode == "fresh":
        req.target_version_id = None

    if is_incremental:
        try:
            async with async_session_factory() as db_session:
                if req.target_version_id:
                    v_q = await db_session.execute(
                        select(TimetableVersion).where(TimetableVersion.id == req.target_version_id)
                    )
                    target_version_obj = v_q.scalars().first()
                else:
                    v_q = await db_session.execute(
                        select(TimetableVersion)
                        .order_by(TimetableVersion.is_current.desc(), TimetableVersion.id.desc())
                        .limit(10)
                    )
                    recent_vers = v_q.scalars().all()
                    for rv in recent_vers:
                        ec_res = await db_session.execute(
                            select(func.count(TimetableEntry.id)).where(TimetableEntry.timetable_version_id == rv.id)
                        )
                        if (ec_res.scalar() or 0) > 0:
                            target_version_obj = rv
                            break

                if target_version_obj:
                    existing_entries_q = await db_session.execute(
                        select(TimetableEntry)
                        .options(
                            selectinload(TimetableEntry.section),
                            selectinload(TimetableEntry.room),
                            selectinload(TimetableEntry.time_slot),
                            selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty)
                        )
                        .where(TimetableEntry.timetable_version_id == target_version_obj.id)
                    )
                    existing_entries = existing_entries_q.scalars().all()

                    from backend.solver.combined_cohorts import get_official_combined_cohort_directives
                    combined_directives = get_official_combined_cohort_directives()

                    for ent in existing_entries:
                        sec_name = ent.section.name if ent.section else ""
                        if sec_name in req.sections:
                            continue

                        if sec_name:
                            locked_sections.add(sec_name)

                        if ent.time_slot:
                            ts_key = f"{ent.time_slot.day}_{ent.time_slot.period}".upper()

                            # Check if this entry is a combined cohort session shared with any section in req.sections
                            is_partner_combined = False
                            ent_sub_code = (ent.raw_subject_text or "").split("(")[0].strip().upper()
                            for cd in combined_directives:
                                cd_secs = [cd["primary_section"]] + cd.get("secondary_sections", [])
                                cd_sub = cd.get("subject_code", "").strip().upper()
                                if sec_name in cd_secs and any(rs in cd_secs for rs in req.sections):
                                    if cd_sub == ent_sub_code or not cd_sub:
                                        is_partner_combined = True
                                        break

                            # If it's a partner combined session, do not block the room or teacher from being joined
                            if not is_partner_combined:
                                r_code = ent.room.code if ent.room else ent.raw_room_text
                                if r_code and str(r_code).strip() not in ("--", "/AL/IL", "VIRTUAL_LIBRARY"):
                                    blocked_room_slots.add((str(r_code).strip().upper(), ts_key))

                                if ent.faculty_assignments:
                                    for fa in ent.faculty_assignments:
                                        if fa.faculty and fa.faculty.name:
                                            blocked_faculty_slots.add((str(fa.faculty.name).strip().upper(), ts_key))
        except Exception as ex:
            logger.warning("[Incremental Block Warning] %s", ex)

    if is_incremental and target_version_obj and target_version_obj.session_contract_snapshot is not None:
        from app.services.session_compatibility_bridge import require_legacy_clone_supported
        try:
            require_legacy_clone_supported(target_version_obj.session_contract_snapshot)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    if is_incremental:
        logger.info(
            "[Wizard Solve] Incremental clash barriers: target_version=%s, locked_sections=%s, blocked_rooms=%d, blocked_faculty=%d",
            target_version_obj.id if target_version_obj else "None",
            list(locked_sections),
            len(blocked_room_slots),
            len(blocked_faculty_slots),
        )

    req_timeout = getattr(req, "solver_timeout_seconds", None)
    if req_timeout and req_timeout > 0:
        calc_timeout = int(req_timeout)
    else:
        # Default: 10s per section + 60s baseline, capped at 420s (7 minutes)
        # to ensure generation completes well before the 900s (15 min) proxy timeout
        calc_timeout = max(90, min(420, len(req.sections) * 10 + 60))
    use_hierarchical = len(sections_list) > 1 and not ConstraintContextService.get_active_custom_rules()
    solver_cfg = SolverConfig(algorithm="CP-SAT", timeout_seconds=calc_timeout, use_hierarchical=use_hierarchical)
    # FIX (stop-start): Propagate total section count so per-stage configs can tune
    # num_search_workers (caps 16 → 4 for large runs) and disable log_search_progress
    solver_cfg.total_sections = len(sections_list)
    solver = CPSATSolver(solver_cfg)

    # Automated AICTE compliant daily teaching cap with dynamic slack resilience
    max_cap = getattr(req, "max_classes_per_teacher_per_day", None) or getattr(req, "max_daily_teaching_hours", None) or ConstraintRules.get_faculty_daily_cap()

    logger.info(
        "[Wizard Solve] Dispatching to CP-SAT solver: %d sections, %d courses, timeout=%ds, hierarchical=%s, max_daily_cap=%s",
        len(sections_list),
        len(section_subjects),
        calc_timeout,
        use_hierarchical,
        max_cap,
    )

    if use_hierarchical:
        result = await asyncio.to_thread(
            CPSATSolver.solve_hierarchically,
            sections=sections_list,
            section_subjects=section_subjects,
            rooms=rooms_list,
            time_slots=time_slots,
            faculty_subject_map=faculty_map,
            faculty_cadres=fac_cadres,
            faculty_weekly_caps=fac_caps,
            faculty_daily_caps=fac_daily_caps,
            max_classes_per_teacher_per_day=max_cap,
            warm_start_hints=warm_start_hints,
            blocked_room_slots=blocked_room_slots,
            blocked_faculty_slots=blocked_faculty_slots,
            config=solver_cfg,
        )
    else:
        result = await asyncio.to_thread(
            solver.solve,
            sections=sections_list,
            section_subjects=section_subjects,
            rooms=rooms_list,
            time_slots=time_slots,
            faculty_subject_map=faculty_map,
            faculty_cadres=fac_cadres,
            faculty_weekly_caps=fac_caps,
            faculty_daily_caps=fac_daily_caps,
            max_classes_per_teacher_per_day=max_cap,
            warm_start_hints=warm_start_hints,
            blocked_room_slots=blocked_room_slots,
            blocked_faculty_slots=blocked_faculty_slots,
        )

    raw_solver_status = result.get("status")
    # Reconcile at the API boundary for both flat and hierarchical routes.
    # This is the publication acceptance source, independent of solver status.
    canonical_demand = None
    try:
        from backend.solver.demand_ledger import CurriculumDemandLedger
        canonical_ledger = CurriculumDemandLedger.build_from_section_subjects(
            sections=sections_list,
            section_subjects=section_subjects,
            institution_id=int(active_inst_id),
            inject_institutional_slots=bool(len(sections_list) >= 30),
        )
        canonical_demand = canonical_ledger.reconcile_solution(result.get("entries", []))
        result["demand_report"] = canonical_demand.to_dict()
        result["unscheduled_demand"] = canonical_demand.total_unscheduled_periods
        result["completion_rate"] = canonical_demand.overall_completion_rate
        result["is_complete"] = canonical_demand.is_complete
        result["candidate_assignment_periods"] = canonical_demand.total_candidate_assignment_periods
        result["valid_demand_covered_periods"] = canonical_demand.total_valid_covered_periods
        result["excess_assignment_periods"] = canonical_demand.total_excess_periods
        result["unmapped_assignment_periods"] = canonical_demand.total_unmapped_periods
        result["duplicate_assignment_periods"] = canonical_demand.total_duplicate_periods
        result["exempt_assignment_periods"] = canonical_demand.total_exempt_periods
        if not canonical_demand.is_complete:
            result["hard_violations"] = int(result.get("hard_violations", 0)) + (
                canonical_demand.total_unscheduled_periods
                + canonical_demand.total_excess_periods
                + canonical_demand.total_unmapped_periods
                + canonical_demand.total_duplicate_periods
            )
            if result.get("status") in ("OPTIMAL", "FEASIBLE"):
                result["status"] = "PARTIAL"
    except Exception:
        logger.exception("[Wizard Solve] Canonical demand gate failed; rejecting candidate")
        result["is_complete"] = False
        result["demand_gate_error"] = "Canonical demand reconciliation failed"
        result["hard_violations"] = int(result.get("hard_violations", 0)) + 1
        if result.get("status") in ("OPTIMAL", "FEASIBLE"):
            result["status"] = "PARTIAL"

    elapsed = round(time.time() - start_time, 2)
    is_ok = result["status"] in ("OPTIMAL", "FEASIBLE")
    entries_list = result.get("entries", [])
    has_entries = len(entries_list) > 0
    can_persist = has_entries and (is_ok or result.get("status") == "PARTIAL")
    logger.info(
        "[Wizard Solve] Solver execution finished in %.2fs: status=%s, entries=%d, hard_violations=%d, soft_violations=%d (can_persist=%s)",
        elapsed,
        result.get("status"),
        len(entries_list),
        result.get("hard_violations", 0),
        result.get("soft_violations", 0),
        can_persist,
    )

    db_version_id = None
    all_agent_votes: List["AgentVote"] = []
    exec_synthesis = None
    unanimous = False
    passed_agents = 0
    is_validated = False
    is_current_val = False
    persistence_status = "NOT_ATTEMPTED"
    persistence_error = None
    response_warnings: List[str] = []
    persisted_entry_count = 0
    candidate_matrix: Dict[str, Any] = {}

    if can_persist:
        try:
            from datetime import date
            from backend.solver.conflict_checker import ConflictChecker
            from backend.solver.combined_cohorts import is_authorized_combined_cohort
            from app.services.multi_agent_scheduler import (
                SectionCurriculumAgent, FacultyWorkloadAgent, VenueBlockAgent,
                TemporalFlowAgent, StudentWelfareAgent, LabTechInfraAgent, ValidatorAgent,
                AgentVote
            )
            from app.services.executive_synthesis_service import ExecutiveTimetableSynthesizer

            # -------------------------------------------------------------
            # PHASE 1: PRE-COMMIT CANDIDATE ASSEMBLY (IN-MEMORY)
            # -------------------------------------------------------------
            # Validate against recorded tenant room capacities, never a solver
            # suggestion or a request override of the physical capacity.
            async with async_session_factory() as validation_session:
                await _safe_set_tenant_session(validation_session, active_inst_id)
                capacity_rows = (await validation_session.execute(
                    select(Room).where(Room.institution_id == active_inst_id)
                )).scalars().all()
            validation_capacities: Dict[str, Optional[int]] = {}
            capacity_room_ids: Dict[str, int] = {}
            for capacity_room in capacity_rows:
                for alias in [capacity_room.code] + list(capacity_room.aliases or []):
                    room_key = ConstraintRules.canonical_room_code(alias)
                    if room_key in capacity_room_ids and capacity_room_ids[room_key] != capacity_room.id:
                        validation_capacities[room_key] = None
                    else:
                        capacity_room_ids[room_key] = capacity_room.id
                        validation_capacities[room_key] = capacity_room.capacity
            new_candidate_slots: List[Dict[str, Any]] = []
            for e in entries_list:
                s_name = e.get("section") or e.get("section_id") or ""
                day = e.get("day") or "MON"
                period = e.get("period") or 1
                sub_code = e.get("subject_code") or e.get("subjectCode") or e.get("subject") or ""
                room_code = e.get("room") or ""
                fac_names_val = e.get("facultyNames")
                if isinstance(fac_names_val, list) and fac_names_val:
                    fac_names = [str(f).strip() for f in fac_names_val if f and str(f).strip()]
                else:
                    fac_val = e.get("faculty")
                    fac_names = fac_val if isinstance(fac_val, list) else [f.strip() for f in str(fac_val or "").split(",") if f.strip()]
                fac_name_str = ", ".join(fac_names)

                new_candidate_slots.append({
                    "section": s_name,
                    "day": day,
                    "period": period,
                    "room": room_code,
                    "subject": sub_code,
                    "faculty": fac_name_str,
                    "subject_type": e.get("entry_type") or e.get("subjectType") or e.get("type") or "L",
                    "span_periods": e.get("span_periods") or e.get("spanPeriods") or 1,
                    "room_capacity": validation_capacities.get(ConstraintRules.canonical_room_code(room_code)),
                    "section_strength": section_db_map[s_name].strength if s_name in section_db_map else None,
                })

            locked_candidate_slots: List[Dict[str, Any]] = []
            if is_incremental and target_version_obj:
                target_sec_ids = [section_db_map[sn].id for sn in req.sections if sn in section_db_map]
                async with async_session_factory() as read_session:
                    old_ents_q = await read_session.execute(
                        select(TimetableEntry)
                        .options(
                            selectinload(TimetableEntry.section),
                            selectinload(TimetableEntry.room),
                            selectinload(TimetableEntry.time_slot),
                            selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty)
                        )
                        .where(
                            TimetableEntry.timetable_version_id == target_version_obj.id,
                            TimetableEntry.section_id.notin_(target_sec_ids) if target_sec_ids else True
                        )
                    )
                    for oe in old_ents_q.scalars().all():
                        oe_fac = ", ".join([fa.faculty.name for fa in oe.faculty_assignments if fa.faculty and fa.faculty.name])
                        locked_candidate_slots.append({
                            "section": oe.section.name if oe.section else "",
                            "day": oe.time_slot.day if oe.time_slot else "MON",
                            "period": oe.time_slot.period if oe.time_slot else 1,
                            "room": oe.room.code if oe.room else oe.raw_room_text or "",
                            "subject": oe.raw_subject_text or "",
                            "faculty": oe_fac,
                            "subject_type": oe.entry_type or "L",
                            "span_periods": oe.span_periods or 1,
                            "room_capacity": oe.room.capacity if oe.room else None,
                            "section_strength": oe.section.strength if oe.section else None,
                        })

            all_candidate_slots = locked_candidate_slots + new_candidate_slots

            diagnostic_path = os.environ.get("TIMETABLE_REJECTED_CANDIDATE_DIAGNOSTIC")
            if diagnostic_path:
                try:
                    initial_diagnostic = {
                        "capture_version": 1,
                        "capture_point": "solver_return_before_agent_veto",
                        "institution_id": active_inst_id,
                        "solver_status": result.get("status"),
                        "demand_report": result.get("demand_report"),
                        "candidate_metrics": {key: result.get(key) for key in (
                            "entries_count", "candidate_assignment_periods", "valid_demand_covered_periods",
                            "unscheduled_demand", "completion_rate", "excess_assignment_periods",
                            "unmapped_assignment_periods", "duplicate_assignment_periods", "hard_violations",
                        )},
                        "candidate_entries": all_candidate_slots,
                        "stage_results": result.get("manifest", []),
                        "blocking_constraints": result.get("blocking_constraints", []),
                        "agent_findings": None,
                        "checker": None,
                        "rejection": None,
                    }
                    initial_path = Path(diagnostic_path)
                    initial_path.parent.mkdir(parents=True, exist_ok=True)
                    initial_path.write_text(json.dumps(initial_diagnostic, indent=2, default=str), encoding="utf-8")
                except Exception:
                    logger.exception("[Wizard Solve] Optional pre-veto candidate capture failed")

            # -------------------------------------------------------------
            # PHASE 2: PRE-COMMIT AUTHORITATIVE VALIDATION & MULTI-AGENT GATE
            # -------------------------------------------------------------
            checker = ConflictChecker()
            c_report = checker.detect(all_candidate_slots)
            candidate_matrix = checker.generate_constraint_satisfaction_matrix(
                new_candidate_slots,
                demand_ledger=canonical_demand,
            )
            logger.info(
                "[Wizard Solve Pre-Commit Gate] Violations=%d, matrix_valid=%s (Room Clashes=%d, Faculty Clashes=%d)",
                c_report.total_hard_violations, candidate_matrix.get("is_valid", False),
                c_report.physical_room_clashes, c_report.faculty_clashes
            )

            def _safe_agent_cast_vote(agent_cls, name: str, slots: List[Dict[str, Any]]) -> AgentVote:
                try:
                    return agent_cls.cast_vote(slots)
                except Exception as exc:
                    logger.exception("[Wizard Solve] Agent %s crashed during validation: %s", name, exc)
                    has_veto = getattr(agent_cls, "AGENT_NAME", name) in (
                        "ValidatorAgent", "SectionCurriculumAgent", "FacultyWorkloadAgent", "VenueBlockAgent"
                    )
                    return AgentVote(
                        agent_name=name,
                        vote="REJECT" if has_veto else "ABSTAIN",
                        has_veto_power=has_veto,
                        violations_detected=1 if has_veto else 0,
                        rationale=f"FAIL-CLOSED SECURITY: Agent {name} threw exception ({exc}). Validation rejected.",
                        metrics={"status": "EXCEPTION", "error": str(exc)}
                    )

            _vote_results = await asyncio.gather(
                asyncio.to_thread(_safe_agent_cast_vote, SectionCurriculumAgent, "SectionCurriculumAgent", all_candidate_slots),
                asyncio.to_thread(_safe_agent_cast_vote, FacultyWorkloadAgent, "FacultyWorkloadAgent", all_candidate_slots),
                asyncio.to_thread(_safe_agent_cast_vote, VenueBlockAgent, "VenueBlockAgent", all_candidate_slots),
                asyncio.to_thread(_safe_agent_cast_vote, TemporalFlowAgent, "TemporalFlowAgent", all_candidate_slots),
                asyncio.to_thread(_safe_agent_cast_vote, StudentWelfareAgent, "StudentWelfareAgent", all_candidate_slots),
                asyncio.to_thread(_safe_agent_cast_vote, LabTechInfraAgent, "LabTechInfraAgent", all_candidate_slots),
                asyncio.to_thread(_safe_agent_cast_vote, ValidatorAgent, "ValidatorAgent", all_candidate_slots),
            )
            all_agent_votes = list(_vote_results)
            passed_agents = sum(1 for v in all_agent_votes if v.vote == "APPROVE")
            unanimous = all(v.vote == "APPROVE" for v in all_agent_votes)

            has_hard_violations = (c_report.total_hard_violations > 0)
            has_hard_veto = any(v.vote == "REJECT" and v.has_veto_power for v in all_agent_votes)
            has_agent_exception = any(v.metrics.get("status") == "EXCEPTION" and v.has_veto_power for v in all_agent_votes)

            # Genuine hard-constraint vetoes CANNOT be overridden by majority approval.
            demand_gate_failed = not bool(result.get("is_complete", False))
            matrix_gate_failed = not bool(candidate_matrix.get("is_valid", False))
            is_validated = ((not has_hard_violations) and (not has_hard_veto)
                            and (not has_agent_exception) and not demand_gate_failed and not matrix_gate_failed)

            if not is_validated:
                diagnostic_path = os.environ.get("TIMETABLE_REJECTED_CANDIDATE_DIAGNOSTIC")
                if diagnostic_path:
                    try:
                        diagnostic = {
                            "capture_version": 1,
                            "capture_point": "wizard_precommit_rejection_before_persistence",
                            "institution_id": active_inst_id,
                            "solver_status": result.get("status"),
                            "demand_report": result.get("demand_report"),
                            "candidate_metrics": {key: result.get(key) for key in (
                                "entries_count", "candidate_assignment_periods", "valid_demand_covered_periods",
                                "unscheduled_demand", "completion_rate", "excess_assignment_periods",
                                "unmapped_assignment_periods", "duplicate_assignment_periods", "hard_violations",
                            )},
                            "candidate_entries": all_candidate_slots,
                            "stage_results": result.get("manifest", []),
                            "blocking_constraints": result.get("blocking_constraints", []),
                            "checker": {
                                "hard_violations": c_report.total_hard_violations,
                                "room_clashes": c_report.physical_room_clashes,
                                "faculty_clashes": c_report.faculty_clashes,
                                "section_clashes": c_report.student_clashes,
                                "details": [
                                    {"constraint": item.clash_type, "message": item.message, "day": item.day,
                                     "period": item.period, "section_a": item.section_a, "section_b": item.section_b}
                                    for item in c_report.details
                                ],
                            },
                            "constraint_matrix": candidate_matrix,
                            "agent_findings": [
                                {"agent": vote.agent_name, "vote": vote.vote,
                                 "finding_count": vote.violations_detected, "rationale": vote.rationale,
                                 "metrics": vote.metrics}
                                for vote in all_agent_votes
                            ],
                            "rejection": {"demand_gate_failed": demand_gate_failed,
                                          "hard_veto": has_hard_veto, "agent_exception": has_agent_exception},
                        }
                        path = Path(diagnostic_path)
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(json.dumps(diagnostic, indent=2, default=str), encoding="utf-8")
                    except Exception:
                        logger.exception("[Wizard Solve] Optional rejected-candidate diagnostic capture failed")
                rejection_details = [
                    f"{v.agent_name}: vote={v.vote}, veto={v.has_veto_power}, rationale={v.rationale}"
                    for v in all_agent_votes if v.vote == "REJECT" or v.metrics.get("status") == "EXCEPTION"
                ]
                logger.error(
                    "[Wizard Solve Pre-Commit Gate REJECTED] Candidate failed validation! Violations=%d, HardVeto=%s, Exception=%s. Details: %s. Rolling back all persistence.",
                    c_report.total_hard_violations, has_hard_veto, has_agent_exception, "; ".join(rejection_details)
                )
                async with async_session_factory() as fail_session:
                    fail_run = SolverRun(
                        scope_json={"scope": req.year_level or "WIZARD_SECTIONS"},
                        algorithm="CP-SAT",
                        status="failed",
                        hard_violations=c_report.total_hard_violations,
                        soft_violations=result.get("soft_violations", 0),
                        runtime_seconds=elapsed,
                        config={
                            "sections": req.sections,
                            "rejection_reason": "Pre-commit validation failed (hard violations or agent veto)",
                            "hard_violations": c_report.total_hard_violations,
                            "hard_veto": has_hard_veto,
                        }
                    )
                    fail_session.add(fail_run)
                    await fail_session.commit()

                return WizardGenerationResponse(
                    status="FAILED",
                    solver_status=raw_solver_status,
                    validation_status="REJECTED",
                    publication_status="FAILED",
                    runtime_seconds=elapsed,
                    entries_count=0,
                    candidate_entries_count=len(all_candidate_slots),
                    hard_violations=result.get("hard_violations", c_report.total_hard_violations),
                    soft_violations=result.get("soft_violations", 0),
                    unscheduled_demand=result.get("unscheduled_demand", 0),
                    completion_rate=result.get("completion_rate", 0.0),
                    is_complete=False,
                    message=(f"Validation Rejected: {c_report.total_hard_violations} hard violation(s), "
                             f"demand_complete={not demand_gate_failed}, constraint_matrix_valid={not matrix_gate_failed}, "
                             f"or hard-constraint agent veto cast."),
                    version_id=None,
                    version_label=None,
                    generation_mode="incremental" if is_incremental else "fresh",
                    locked_sections_count=len(locked_sections),
                    locked_sections=sorted(list(locked_sections)),
                    locked_sections_info=[],
                    newly_scheduled_sections=[],
                    total_version_sections=len(locked_sections) + len(req.sections),
                    warm_start_hints_count=len(warm_start_hints) if warm_start_hints else 0,
                    warm_start_hints_source="not_reported_by_integrator",
                    laya_hints_count=len(warm_start_hints) if warm_start_hints else 0,
                    candidate_assignment_periods=result.get("candidate_assignment_periods"),
                    valid_demand_covered_periods=result.get("valid_demand_covered_periods"),
                    excess_assignment_periods=result.get("excess_assignment_periods"),
                    unmapped_assignment_periods=result.get("unmapped_assignment_periods"),
                    duplicate_assignment_periods=result.get("duplicate_assignment_periods"),
                    persisted_entry_count=0,
                    constraint_matrix=candidate_matrix,
                    created_at_ist=format_indian_12h(now_ist()),
                    version_created_at_ist=format_indian_12h(now_ist()),
                    version_updated_at_ist=format_indian_12h(now_ist()),
                    section_timestamps={},
                    agent_audit={
                        "critiques_count": sum(v.violations_detected for v in all_agent_votes),
                        "hard_vetoes": sum(1 for v in all_agent_votes if v.vote == "REJECT" and v.has_veto_power),
                        "finding_count": sum(v.violations_detected for v in all_agent_votes),
                        "rejecting_agents_count": sum(1 for v in all_agent_votes if v.vote == "REJECT"),
                        "vetoing_agents_count": sum(1 for v in all_agent_votes if v.vote == "REJECT" and v.has_veto_power),
                        "status": "REJECTED",
                        "agents_passed": passed_agents,
                        "total_agents": 7,
                        "consensus": "REJECTED",
                        "votes": [
                            {
                                "agent": v.agent_name,
                                "vote": v.vote,
                                "violations": v.violations_detected,
                                "rationale": v.rationale
                            }
                            for v in all_agent_votes
                        ]
                    },
                    excel_file_name=None,
                    executive_synthesis=None,
                    entries=[],
                    warnings=[f"Timetable candidate rejected prior to database commit: {c_report.total_hard_violations} hard violations."]
                )

            # -------------------------------------------------------------
            # PHASE 3: ATOMIC DATABASE PERSISTENCE (ONLY AFTER 100% VALIDATION)
            # -------------------------------------------------------------
            persistence_status = "FAILED"  # COMMITTED only after commit returns successfully.
            async with async_session_factory() as db_session:
                await _safe_set_tenant_session(db_session, active_inst_id)
                is_target_published = bool(target_version_obj and target_version_obj.is_current)
                branch_new = True if is_target_published else getattr(req, "branch_new_version", False)
                total_secs_count = len(locked_sections) + len(req.sections)

                # Acquire PostgreSQL Advisory Locks to guarantee deadlock immunity and serialize concurrent generation
                lock_ctx = (
                    AdvisoryLockManager.acquire_version_lock(db_session, target_version_obj.id)
                    if (is_incremental and target_version_obj and not branch_new)
                    else AdvisoryLockManager.acquire_timetable_generation_lock(db_session, academic_year_id=1)
                )
                async with lock_ctx:
                    async with AdvisoryLockManager.acquire_multi_section_lock(db_session, req.sections):
                        run_rec = SolverRun(
                            scope_json={"scope": req.year_level or "WIZARD_SECTIONS"},
                            algorithm="CP-SAT",
                            status="completed" if is_ok else "partial",
                            hard_violations=result.get("hard_violations", 0),
                            soft_violations=result.get("soft_violations", 0),
                            runtime_seconds=elapsed,
                            config={
                                "sections": req.sections,
                                "is_incremental": is_incremental,
                                "locked_sections": list(locked_sections),
                                "max_daily_hours": req.max_daily_teaching_hours
                            }
                        )
                        db_session.add(run_rec)
                        await db_session.flush()

                        sched_sec_names = {e.get("section") or e.get("section_id") for e in entries_list if e.get("section") or e.get("section_id")}
                        sec_note = f"{total_secs_count} sections scheduled (latest: {', '.join(req.sections)})" if is_ok else f"Partial: {len(sched_sec_names)}/{len(req.sections)} sections scheduled ({len(entries_list)} slots)"

                        # Determine publication status based on section completeness, demand fulfillment & explicit flag
                        is_current_val, should_demote = await _determine_version_publication_status(
                            db_session=db_session,
                            scheduled_section_count=total_secs_count,
                            publish_if_complete=getattr(req, "publish_if_complete", False),
                            is_validated=is_validated,
                            unscheduled_periods=result.get("unscheduled_demand", 0)
                        )

                        if is_incremental and target_version_obj and not branch_new:
                            db_version_id = target_version_obj.id
                            target_sec_ids = [section_db_map[sn].id for sn in req.sections if sn in section_db_map]
                            if target_sec_ids:
                                await db_session.execute(
                                    delete(TimetableEntry).where(
                                        TimetableEntry.timetable_version_id == db_version_id,
                                        TimetableEntry.section_id.in_(target_sec_ids)
                                    )
                                )
                            t_ver = await db_session.get(TimetableVersion, db_version_id)
                            if t_ver:
                                t_ver.notes = f"AI Generated: {sec_note}" if is_current_val else f"Draft Scoped Solve: {sec_note}"
                                t_ver.solver_run_id = run_rec.id
                                t_ver.is_current = is_current_val
                        else:
                            if should_demote:
                                await db_session.execute(update(TimetableVersion).values(is_current=False))
                            next_v_label = await _determine_next_version_label(db_session)
                            new_ver = TimetableVersion(
                                academic_year_id=1,
                                version_label=next_v_label,
                                source="WIZARD",
                                valid_from=date.today(),
                                is_current=is_current_val,
                                solver_run_id=run_rec.id,
                                notes=f"AI Generated: {sec_note}" if is_current_val else f"Draft Scoped Solve: {sec_note}"
                            )
                            db_session.add(new_ver)
                            await db_session.flush()
                            db_version_id = new_ver.id

                            if is_incremental and target_version_obj:
                                copy_q = await db_session.execute(
                                    select(TimetableEntry)
                                    .options(selectinload(TimetableEntry.faculty_assignments))
                                    .where(
                                        TimetableEntry.timetable_version_id == target_version_obj.id,
                                        TimetableEntry.section_id.notin_(
                                            [section_db_map[sn].id for sn in req.sections if sn in section_db_map]
                                        )
                                    )
                                )
                                cloned_fac_links = []
                                for old_ent in copy_q.scalars().all():
                                    cloned_entry = TimetableEntry(
                                        timetable_version_id=db_version_id,
                                        section_id=old_ent.section_id,
                                        subject_id=old_ent.subject_id,
                                        room_id=old_ent.room_id,
                                        time_slot_id=old_ent.time_slot_id,
                                        entry_type=old_ent.entry_type,
                                        span_periods=old_ent.span_periods,
                                        raw_subject_text=old_ent.raw_subject_text,
                                        raw_room_text=old_ent.raw_room_text,
                                        faculty_ids=old_ent.faculty_ids
                                    )
                                    db_session.add(cloned_entry)
                                    await db_session.flush()

                                    for old_fa in (old_ent.faculty_assignments or []):
                                        cloned_fac_links.append(
                                            TimetableEntryFaculty(
                                                timetable_entry_id=cloned_entry.id,
                                                faculty_id=old_fa.faculty_id,
                                                role_type=old_fa.role_type or "LEAD"
                                            )
                                        )
                                if cloned_fac_links:
                                    db_session.add_all(cloned_fac_links)
                                    await db_session.flush()

                        sec_res = await db_session.execute(select(Section))
                        sec_map = {str(s.name): s.id for s in sec_res.scalars().all()}

                        ts_res = await db_session.execute(select(TimeSlot))
                        ts_map = {(ts.day, ts.period): ts.id for ts in ts_res.scalars().all()}

                        sub_res = await db_session.execute(select(Subject))
                        sub_map: Dict[str, Any] = {}
                        for s in sub_res.scalars().all():
                            if s.code:
                                sid = int(s.id)
                                c_raw = str(s.code).strip()
                                c_up = c_raw.upper()
                                sub_map[c_raw] = sid
                                sub_map[c_up] = sid
                                sub_map["".join(ch for ch in c_up if ch.isalnum())] = sid
                                if s.name:
                                    s_n = str(s.name).strip()
                                    sub_map[s_n] = sid
                                    sub_map[s_n.upper()] = sid
                                    sub_map["".join(ch for ch in s_n.upper() if ch.isalnum())] = sid
                                if getattr(s, "full_name", None):
                                    s_fn = str(s.full_name).strip()
                                    sub_map[s_fn] = sid
                                    sub_map[s_fn.upper()] = sid
                                    sub_map["".join(ch for ch in s_fn.upper() if ch.isalnum())] = sid
                                if "22SL" in c_up or "SELF LEARNING" in str(s.name or "").upper():
                                    sub_map["SL"] = sid
                                    sub_map["SL_EL"] = sid
                                    sub_map["SL/EL"] = sid
                                    sub_map["SELF LEARNING"] = sid
                                if "22LB" in c_up or "LIBRARY" in str(s.name or "").upper():
                                    sub_map["LIB"] = sid
                                    sub_map["LIBRARY"] = sid
                                if "22CN" in c_up or "COUNSELLING" in str(s.name or "").upper():
                                    sub_map["COUNSELLING"] = sid
                                    sub_map["MENTORING"] = sid
                                if "22MH" in c_up or "MINOR" in str(s.name or "").upper() or "HONOR" in str(s.name or "").upper():
                                    sub_map["MINORS"] = sid
                                    sub_map["HONORS"] = sid
                                    sub_map["MINORHONOR"] = sid
                                    sub_map["MINORS/HONORS"] = sid

                        room_res = await db_session.execute(select(Room))
                        room_map: Dict[str, int] = {}
                        for r in room_res.scalars().all():
                            if not r.code:
                                continue
                            r_id = int(r.id)
                            c_str = str(r.code).strip()
                            c_upper = c_str.upper()
                            c_clean = "".join(ch for ch in c_upper if ch.isalnum())
                            room_map[c_str] = r_id
                            room_map[c_upper] = r_id
                            room_map[c_clean] = r_id
                            
                            # Prefix normalization (619 <-> NB619)
                            if not c_upper.startswith("NB") and not c_upper.startswith("AFTF") and not c_upper.startswith("LIB"):
                                room_map[f"NB{c_str}"] = r_id
                                room_map[f"NB{c_upper}"] = r_id
                                room_map[f"NB-{c_str}"] = r_id
                                room_map[f"NB-{c_upper}"] = r_id
                            elif c_upper.startswith("NB"):
                                without_nb = c_upper[2:].lstrip("-").strip()
                                room_map[without_nb] = r_id
                                room_map["".join(ch for ch in without_nb if ch.isalnum())] = r_id
                                
                            # Alias mapping
                            if r.aliases:
                                alias_list = r.aliases
                                if isinstance(alias_list, str):
                                    try:
                                        alias_list = json.loads(alias_list)
                                    except Exception:
                                        alias_list = [alias_list]
                                if isinstance(alias_list, list):
                                    for a in alias_list:
                                        if a:
                                            a_str = str(a).strip()
                                            room_map[a_str] = r_id
                                            room_map[a_str.upper()] = r_id
                                            room_map["".join(ch for ch in a_str.upper() if ch.isalnum())] = r_id

                        for k in ("VIRTUAL", "VIRTUAL_LIBRARY", "VIRTUAL_ROOM"):
                            if k in room_map:
                                room_map["VIRTUAL"] = room_map[k]
                                room_map["VIRTUAL_LIBRARY"] = room_map[k]

                        fac_res = await db_session.execute(select(Faculty))
                        fac_map: Dict[str, Any] = {}
                        fac_map_clean: Dict[str, Any] = {}
                        for f in fac_res.scalars().all():
                            if f.name:
                                fac_map[f.name.upper().strip()] = f.id
                                clean_fn = "".join(c for c in f.name.upper() if c.isalnum())
                                fac_map_clean[clean_fn] = f.id

                        co_fac_map: Dict[Tuple[str, str], List[str]] = {}
                        for sn, s_list in sec_db_subjects.items():
                            for itm in s_list:
                                sc_item = itm.get("subject_code")
                                cf_list = itm.get("co_faculty") or []
                                if sc_item and cf_list:
                                    sc_code_str = str(sc_item).strip()
                                    co_fac_map[(sn.strip(), sc_code_str)] = cf_list
                                    co_fac_map[(sn.strip().upper(), sc_code_str.upper())] = cf_list

                        entry_fac_pairs = []

                        for e in result.get("entries", []):
                            s_name = e.get("section")
                            sec_id = sec_map.get(s_name)
                            day = e.get("day")
                            period = e.get("period")
                            ts_id = ts_map.get((day, period))

                            if not sec_id or not ts_id:
                                raise ValueError("Database mapping missing for candidate section or time slot; rollback required")

                            if sec_id and ts_id:
                                sub_code = e.get("subject_code") or e.get("subjectCode") or e.get("subject")
                                sub_name = e.get("subject_name") or e.get("subjectName") or e.get("subject") or sub_code
                                room_code = e.get("room")
                                fac_names_val = e.get("facultyNames")
                                if isinstance(fac_names_val, list) and fac_names_val:
                                    fac_names = [str(f).strip() for f in fac_names_val if f and str(f).strip()]
                                else:
                                    fac_val = e.get("faculty")
                                    fac_names = fac_val if isinstance(fac_val, list) else [f.strip() for f in str(fac_val or "").split(",") if f.strip()]
                                    cf_candidates = co_fac_map.get((str(s_name).strip(), str(sub_code).strip())) or co_fac_map.get((str(s_name).strip().upper(), str(sub_code).strip().upper())) or []
                                    for cf in cf_candidates:
                                        cf_str = cf.strip()
                                        if cf_str and cf_str not in fac_names:
                                            fac_names.append(cf_str)

                                matched_ids = []
                                for fn in fac_names:
                                    norm_fn = "".join(c for c in fn.upper() if c.isalnum())
                                    if fn.upper() in fac_map:
                                        matched_ids.append(fac_map[fn.upper()])
                                    elif norm_fn in fac_map_clean:
                                        matched_ids.append(fac_map_clean[norm_fn])

                                sub_clean = (sub_code or "").split("(")[0].strip().upper()
                                sub_clean_alnum = "".join(ch for ch in sub_clean if ch.isalnum())
                                sub_name_clean = (sub_name or "").split("(")[0].strip().upper()
                                sub_name_alnum = "".join(ch for ch in sub_name_clean if ch.isalnum())
                                matched_sub_id = (
                                    sub_map.get(sub_code)
                                    or sub_map.get(str(sub_code).strip().upper())
                                    or sub_map.get(sub_clean)
                                    or sub_map.get(sub_clean_alnum)
                                    or sub_map.get(sub_name)
                                    or sub_map.get(str(sub_name).strip().upper())
                                    or sub_map.get(sub_name_clean)
                                    or sub_map.get(sub_name_alnum)
                                )

                                clean_rc = "".join(ch for ch in str(room_code or "").upper() if ch.isalnum())
                                matched_room_id = (
                                    room_map.get(room_code)
                                    or room_map.get(str(room_code or "").strip())
                                    or room_map.get(str(room_code or "").strip().upper())
                                    or room_map.get(clean_rc)
                                )

                                is_entry_sync = bool(e.get("is_global_sync") or e.get("is_joint") or e.get("isGlobalSync"))
                                entry_row = TimetableEntry(
                                    timetable_version_id=db_version_id,
                                    section_id=sec_id,
                                    subject_id=matched_sub_id,
                                    room_id=matched_room_id,
                                    time_slot_id=ts_id,
                                    entry_type=e.get("entry_type") or e.get("subjectType") or e.get("type") or "L",
                                    span_periods=e.get("span_periods") or e.get("spanPeriods") or 1,
                                    raw_subject_text=sub_code,
                                    raw_room_text=room_code,
                                    faculty_ids=matched_ids if matched_ids else None,
                                    is_global_sync=is_entry_sync
                                )
                                entry_fac_pairs.append((entry_row, matched_ids, s_name, sub_code, room_code, e))

                        # Strict Authorized Combined Cohort Check:
                        # Set is_global_sync = True ONLY when is_authorized_combined_cohort confirms it.
                        if entry_fac_pairs:
                            rs_slots: Dict[Any, List[Any]] = defaultdict(list)
                            for item in entry_fac_pairs:
                                er = item[0]
                                r_val = getattr(er, "room_id", None)
                                ts_val = getattr(er, "time_slot_id", None)
                                if r_val is not None and ts_val is not None:
                                    slot_key = (int(r_val), int(ts_val))
                                    rs_slots[slot_key].append(item)

                            for (r_id, ts_id), items in rs_slots.items():
                                if len(items) > 1:
                                    for i in range(len(items)):
                                        for j in range(i + 1, len(items)):
                                            item_a, item_b = items[i], items[j]
                                            er_a, er_b = item_a[0], item_b[0]
                                            sec_a, sec_b = item_a[2], item_b[2]
                                            sub_a, sub_b = item_a[3], item_b[3]
                                            rm = item_a[4]
                                            if is_authorized_combined_cohort(sec_a, sec_b, sub_a, sub_b, room=rm):
                                                er_a.is_global_sync = True
                                                er_b.is_global_sync = True

                            entry_fac_pairs.sort(
                                key=lambda pair: (
                                    int(getattr(pair[0], "section_id", 0) or 0),
                                    int(getattr(pair[0], "time_slot_id", 0) or 0)
                                )
                            )
                            entries_to_add = [pair[0] for pair in entry_fac_pairs]

                            # Explicit Database Parity & Equivalence Gate (P1-10):
                            # Confirm persisted rows match in-memory candidate count and canonical attributes 1:1.
                            candidate_entries_list = result.get("entries", [])
                            if len(entries_to_add) != len(candidate_entries_list):
                                raise ValueError(
                                    f"Database parity mismatch: Candidate entries ({len(candidate_entries_list)}) "
                                    f"!= Persisted rows ({len(entries_to_add)}). Rollback enforced."
                                )

                            ctx_inst_id = current_institution_id()
                            req_inst_id = getattr(req, "institution_id", None)
                            bind = getattr(db_session, "bind", None)
                            dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
                            if ctx_inst_id is not None:
                                if req_inst_id is not None and ctx_inst_id != int(req_inst_id):
                                    raise ValueError(
                                        f"Tenant security violation: Request institution_id ({req_inst_id}) does not match authenticated context ({ctx_inst_id})."
                                    )
                                expected_inst_id = ctx_inst_id
                            else:
                                if dialect_name == "postgresql":
                                    raise ValueError("Tenant security violation: Unauthenticated requests cannot supply or override institution_id on PostgreSQL.")
                                expected_inst_id = req_inst_id or 1

                            for er, matched_ids, sec_name, sub_code, room_code, cand_e in entry_fac_pairs:
                                sec_val = getattr(er, "section_id", None)
                                sub_val = getattr(er, "subject_id", None)
                                ts_val = getattr(er, "time_slot_id", None)
                                if sec_val is None or sub_val is None or ts_val is None:
                                    raise ValueError(
                                        f"Database parity invalid row: Missing mandatory key (section_id={sec_val}, subject_id={sub_val}, time_slot_id={ts_val}) for {sec_name} - {sub_code}. Rollback enforced."
                                    )
                                # Fieldwise Parity checks:
                                expected_type = cand_e.get("entry_type") or cand_e.get("subjectType") or cand_e.get("type") or "L"
                                if getattr(er, "entry_type", None) != expected_type:
                                    raise ValueError(
                                        f"Database parity entry_type mismatch: expected {expected_type}, got {getattr(er, 'entry_type', None)} for {sec_name} - {sub_code}."
                                    )
                                expected_span = cand_e.get("span_periods") or cand_e.get("spanPeriods") or 1
                                if getattr(er, "span_periods", None) != expected_span:
                                    raise ValueError(
                                        f"Database parity span_periods mismatch: expected {expected_span}, got {getattr(er, 'span_periods', None)} for {sec_name} - {sub_code}."
                                    )
                                er_fids = getattr(er, "faculty_ids", None)
                                exp_fids = matched_ids if matched_ids else None
                                if er_fids != exp_fids:
                                    raise ValueError(
                                        f"Database parity faculty_ids mismatch for {sec_name} - {sub_code}."
                                    )
                                er_inst = getattr(er, "institution_id", None)
                                if er_inst is not None and er_inst != expected_inst_id:
                                    raise ValueError(
                                        f"Database parity tenant mismatch: Expected institution_id {expected_inst_id}, got {er_inst}. Rollback enforced."
                                    )

                            db_session.add_all(entries_to_add)
                            await db_session.flush()

                            fac_link_rows = []
                            for entry_row, matched_ids, _, _, _, _ in entry_fac_pairs:
                                for idx_fid, fid in enumerate(matched_ids):
                                    fac_link_rows.append(
                                        TimetableEntryFaculty(
                                            timetable_entry_id=entry_row.id,
                                            faculty_id=fid,
                                            role_type="LEAD" if idx_fid == 0 else "ASSISTANT"
                                        )
                                    )
                            if fac_link_rows:
                                db_session.add_all(fac_link_rows)
                                await db_session.flush()

                        await db_session.commit()
                        persistence_status = "COMMITTED"
                        persisted_entry_count = len(entries_list)

                        exec_synthesis = ExecutiveTimetableSynthesizer.synthesize_report(
                            version_id=db_version_id,
                            sections=req.sections,
                            slots=all_candidate_slots,
                            agent_votes=all_agent_votes,
                            conflict_report=c_report,
                            runtime_seconds=elapsed,
                            laya_hints_count=len(warm_start_hints) if warm_start_hints else 0
                        )

                        if exec_synthesis and run_rec:
                            run_rec.scope_json = {
                                "scope": req.year_level or "WIZARD_SECTIONS",
                                "executive_synthesis": exec_synthesis
                            }
                            await db_session.commit()

                # Invalidate Redis cache for this version
                try:
                    from app.core.redis_cache import RedisCacheManager
                    await RedisCacheManager.invalidate_version_cache(db_version_id)
                except Exception as ex_rc:
                    logger.warning("[Wizard Solve] Redis Cache Invalidation Notice: %s", ex_rc)

        except Exception as ex:
            logger.error("[Wizard Solve] DB Save Warning: %s", ex, exc_info=True)
            if persistence_status == "COMMITTED":
                # Summary/cache enrichment is optional and happens after the
                # timetable transaction. Do not claim that committed data rolled back.
                response_warnings.append("Timetable committed; optional post-commit processing failed.")
            else:
                db_version_id = None
                is_current_val = False
                persisted_entry_count = 0
                persistence_error = (
                    "Timetable storage failed; no saved version is confirmed."
                    if persistence_status == "FAILED" else
                    "Candidate validation could not complete; no candidate changes were committed."
                )
                response_warnings.append(persistence_error)

    version_sec_timestamps: Dict[str, str] = {}
    locked_sections_info: List[Dict[str, Any]] = []
    ver_created_at_val = None
    ver_updated_at_val = None
    ver_label_val = None

    if db_version_id:
        try:
            async with async_session_factory() as db_session:
                sec_ts_q = await db_session.execute(
                    select(
                        Section.name,
                        func.count(TimetableEntry.id),
                        func.min(TimetableEntry.created_at)
                    )
                    .join(Section, TimetableEntry.section_id == Section.id)
                    .where(TimetableEntry.timetable_version_id == db_version_id)
                    .group_by(Section.name)
                    .order_by(Section.name)
                )
                for sn, cnt, s_min in sec_ts_q.all():
                    clean_sn = str(sn).strip()
                    t_ist = format_indian_12h(s_min)
                    if t_ist:
                        version_sec_timestamps[clean_sn] = t_ist
                    if clean_sn in locked_sections:
                        locked_sections_info.append({
                            "name": clean_sn,
                            "slots": cnt,
                            "slots_count": cnt,
                            "created_at_ist": t_ist,
                            "status": "LOCKED"
                        })

                t_ver_obj = await db_session.get(TimetableVersion, db_version_id)
                if t_ver_obj:
                    ver_created_at_val = t_ver_obj.created_at
                    ver_updated_at_val = t_ver_obj.updated_at
                    ver_label_val = t_ver_obj.version_label
        except Exception as ex_ts:
            logger.warning("[Wizard Solve] Section Timestamps Read Warning: %s", ex_ts)

    total_version_secs = len(locked_sections) + len(req.sections)
    if persistence_error:
        msg = persistence_error
    elif persistence_status == "COMMITTED" and is_ok:
        msg = f"Validated timetable saved as {'published' if is_current_val else 'draft'} ({len(req.sections)} section(s) scheduled, {len(locked_sections)} existing section(s) protected)."
    elif not has_entries and is_ok:
        msg = "Solver returned no timetable entries; no version was saved or published."
    elif result.get("status") == "PARTIAL":
        scheduled_secs_count = len({e.get("section") or e.get("section_id") for e in result.get("entries", []) if e.get("section") or e.get("section_id")})
        msg = f"⚠ Partial Timetable Generated: {scheduled_secs_count}/{len(req.sections)} sections scheduled ({len(result.get('entries', []))} slots). Some sections encountered constraint bottlenecks."
    elif result.get("status") == "UNKNOWN":
        msg = f"Solver returned UNKNOWN within the {calc_timeout}s limit; no timetable was saved. This does not prove infeasibility."
    elif result.get("status") == "INFEASIBLE":
        msg = "Solver proved the modeled instance infeasible; no timetable was saved."
    else:
        msg = f"Solver returned {result.get('status', 'UNKNOWN')}; no timetable was saved."

    excel_filename = f"VFSTR_ACSE_TIMETABLE_AI_V{db_version_id}_{int(time.time())}.xlsx" if db_version_id else None

    actual_entries_count = len(result.get("entries", [])) if result.get("entries") is not None else result.get("entries_count", 0)

    logger.info(
        "[Wizard Solve] Request completed: status=%s, runtime=%.2fs, entries=%d, version_id=%s, locked_sections=%d, msg=%s",
        result.get("status"), elapsed, actual_entries_count, db_version_id, len(locked_sections), msg
    )

    return WizardGenerationResponse(
        status="FAILED" if persistence_error or (is_ok and not has_entries) else result["status"],
        solver_status=raw_solver_status,
        validation_status="VALIDATED" if is_validated else ("FAILED" if persistence_error else "NOT_EVALUATED"),
        publication_status=("PUBLISHED" if is_current_val else "DRAFT") if persistence_status == "COMMITTED" else ("FAILED" if persistence_error else "NOT_APPLICABLE"),
        persistence_status=persistence_status,
        persistence_error=persistence_error,
        warnings=response_warnings,
        runtime_seconds=elapsed,
        entries_count=persisted_entry_count,
        candidate_entries_count=len(all_candidate_slots) if "all_candidate_slots" in locals() else len(entries_list),
        hard_violations=result.get("hard_violations", 0),
        soft_violations=result.get("soft_violations", 0),
        unscheduled_demand=result.get("unscheduled_demand", 0),
        completion_rate=result.get("completion_rate", 100.0),
        is_complete=bool(result.get("is_complete", is_ok and result.get("unscheduled_demand", 0) == 0)),
        message=msg,
        version_id=db_version_id,
        version_label=ver_label_val or (f"V{db_version_id}" if db_version_id else None),
        generation_mode="incremental" if is_incremental else "fresh",
        locked_sections_count=len(locked_sections),
        locked_sections=sorted(list(locked_sections)),
        locked_sections_info=locked_sections_info,
        newly_scheduled_sections=req.sections if persistence_status == "COMMITTED" else [],
        total_version_sections=total_version_secs if persistence_status == "COMMITTED" else 0,
        warm_start_hints_count=len(warm_start_hints) if warm_start_hints else 0,
        warm_start_hints_source="not_reported_by_integrator",
        laya_hints_count=len(warm_start_hints) if warm_start_hints else 0,
        candidate_assignment_periods=result.get("candidate_assignment_periods"),
        valid_demand_covered_periods=result.get("valid_demand_covered_periods"),
        excess_assignment_periods=result.get("excess_assignment_periods"),
        unmapped_assignment_periods=result.get("unmapped_assignment_periods"),
        duplicate_assignment_periods=result.get("duplicate_assignment_periods"),
        persisted_entry_count=persisted_entry_count,
        constraint_matrix=candidate_matrix,
        created_at_ist=format_indian_12h(now_ist()),
        version_created_at_ist=format_indian_12h(ver_created_at_val) if db_version_id else None,
        version_updated_at_ist=format_indian_12h(ver_updated_at_val) if db_version_id else None,
        section_timestamps=version_sec_timestamps,
        agent_audit={
            "critiques_count": sum(v.violations_detected for v in all_agent_votes) if all_agent_votes else 0,
            "hard_vetoes": sum(1 for v in all_agent_votes if v.vote == "REJECT" and v.has_veto_power),
            "finding_count": sum(v.violations_detected for v in all_agent_votes) if all_agent_votes else result.get("hard_violations", 0),
            "rejecting_agents_count": sum(1 for v in all_agent_votes if v.vote == "REJECT"),
            "vetoing_agents_count": sum(1 for v in all_agent_votes if v.vote == "REJECT" and v.has_veto_power),
            "status": ("NOT_EVALUATED" if not all_agent_votes else
                       "APPROVED" if (is_validated and unanimous) else
                       "CONDITIONAL_APPROVE" if is_validated else "REJECTED"),
            "agents_passed": passed_agents,
            "total_agents": 7,
            "consensus": "NOT_EVALUATED" if not all_agent_votes else "UNANIMOUS" if unanimous else ("MAJORITY" if passed_agents >= 5 else "SPLIT"),
            "votes": [
                {
                    "agent": v.agent_name,
                    "vote": v.vote,
                    "violations": v.violations_detected,
                    "rationale": v.rationale
                }
                for v in all_agent_votes
            ] if all_agent_votes else []
        },
        excel_file_name=excel_filename,
        executive_synthesis=exec_synthesis,
        entries=result.get("entries", [])
    )
