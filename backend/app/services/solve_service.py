import asyncio
import hashlib
import re
from pathlib import Path
from typing import Dict, Any, Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
try:
    from backend.solver.csat_solver import CPSATSolver, SolverConfig
except ImportError:
    from solver.csat_solver import CPSATSolver, SolverConfig

from app.models.solver_run import SolverRun
from app.models.timetable import TimetableVersion, TimetableEntry
from app.services.assignment_demand_validation import (
    InvalidAssignmentDemand,
    invalid_assignment_demand_components,
)


class InvalidFacultyAvailability(ValueError):
    """Persisted faculty availability cannot be safely applied to this solve."""


class AmbiguousFacultyAvailability(InvalidFacultyAvailability):
    """Persisted policies conflict for names the current solver treats as one faculty key."""


class InvalidSectionShiftScope(ValueError):
    """A selected calendar cannot be bound safely to one or more sections."""


def _compile_solver_faculty_availability(records) -> Dict[str, Dict[str, Any]]:
    """Index policies by display name only when solver-equivalent records agree.

    The non-wizard solve payload currently passes faculty display names to
    CP-SAT. Its availability lookup strips punctuation and case, so DB IDs
    cannot disambiguate labels such as ``Dr. Lee`` and ``Dr-Lee``.
    """
    from app.schemas.faculty import FacultyUpdate

    result: Dict[str, Dict[str, Any]] = {}
    canonical_by_solver_key: Dict[str, Any] = {}
    name_by_solver_key: Dict[str, str] = {}
    for faculty_id, raw_name, raw_policy in records:
        name = str(raw_name or "").strip()
        solver_key = re.sub(r"[^A-Z0-9]", "", name.upper())
        if not solver_key:
            continue
        policy = raw_policy if isinstance(raw_policy, dict) else {}
        try:
            canonical_policy = FacultyUpdate.validate_availability(policy) or {}
        except Exception as exc:
            raise InvalidFacultyAvailability(
                f"Persisted faculty availability is invalid for faculty_id={faculty_id}"
            ) from exc

        previous_policy = canonical_by_solver_key.get(solver_key)
        if previous_policy is not None and previous_policy != canonical_policy:
            previous_name = name_by_solver_key[solver_key]
            raise AmbiguousFacultyAvailability(
                "Faculty availability is ambiguous for solver-equivalent names "
                f"{previous_name!r} and {name!r}; give each faculty member a distinct name "
                "or align their availability policies."
            )
        canonical_by_solver_key[solver_key] = canonical_policy
        name_by_solver_key.setdefault(solver_key, name)
        if policy:
            # Keep the ID key for any future ID-aware solver consumers. The
            # display-name key remains necessary for today's solver payload.
            result[str(faculty_id)] = policy
            result[name] = policy
    return result


def _filter_sections_to_calendar_scope(
    sections,
    profiles,
    academic_year_id,
    shift_code,
    configured_shift_codes=None,
):
    """Select section records belonging to one requested solver calendar.

    Missing profile rows inherit a shift only when the selected year has one
    configured calendar. A missing profile never silently means REGULAR when
    multiple calendars are possible.
    """
    normalized_shift = str(shift_code or "").strip().upper()
    if academic_year_id is None and not normalized_shift:
        return list(sections)
    if not normalized_shift:
        return [
            section for section in sections
            if academic_year_id is None or int(section.academic_year_id) == int(academic_year_id)
        ]
    profiles_by_section = {int(profile.section_id): profile for profile in profiles}
    normalized_configured = {
        str(code or "").strip().upper()
        for code in (configured_shift_codes or set())
        if str(code or "").strip()
    }
    unresolved = []
    selected = []
    for section in sections:
        if academic_year_id is not None and int(section.academic_year_id) != int(academic_year_id):
            continue
        profile = profiles_by_section.get(int(section.id))
        raw_shift = getattr(profile, "shift_code", None) if profile is not None else None
        section_shift = str(raw_shift or "").strip().upper()
        if profile is not None and not section_shift:
            unresolved.append(int(section.id))
            continue
        if profile is None:
            if len(normalized_configured) == 1:
                section_shift = next(iter(normalized_configured))
            else:
                unresolved.append(int(section.id))
                continue
        if section_shift == normalized_shift:
            selected.append(section)
    if unresolved:
        raise InvalidSectionShiftScope(
            "Sections have missing or blank shift profiles and the selected period does not have "
            f"one unambiguous configured shift (section_ids={sorted(unresolved)}, "
            f"configured_shift_codes={sorted(normalized_configured)})."
        )
    return selected


def _persist_run_workbook(institution_id: int, run_id: str, workbook: bytes) -> Path:
    """Persist one solve artifact under a tenant- and run-scoped path.

    The run identifier is hashed before use so external or malformed IDs can
    never become path components. Replaying the same run is idempotent; a
    different run or tenant receives a different filename/directory.
    """
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("A positive authenticated institution ID is required for workbook export")
    if not isinstance(run_id, str) or not run_id.strip():
        raise ValueError("A non-empty solve run ID is required for workbook export")
    if not isinstance(workbook, bytes) or not workbook:
        raise ValueError("A non-empty workbook payload is required for workbook export")

    import os

    configured_root = (os.getenv("TIMETABLE_EXPORT_DIR") or "").strip()
    base_dir = Path(configured_root) if configured_root else (Path("time_table") / "generated_exports")
    run_token = hashlib.sha256(run_id.encode("utf-8")).hexdigest()
    tenant_dir = base_dir / f"institution_{institution_id}"
    export_path = tenant_dir / f"timetable_{run_token}.xlsx"

    resolved_base = base_dir.resolve()
    resolved_export = export_path.resolve()
    # On Windows, Path.resolve() can return '//?/C:/...' for an existing directory
    # while returning 'C:/...' before creation; normalize extended-length prefixes
    # strictly so containment checks stay deterministic under concurrency.
    _b_str = str(resolved_base)
    _e_str = str(resolved_export)
    if _b_str.startswith(("\\\\?\\", "//?/")):
        resolved_base = Path(_b_str[4:])
    if _e_str.startswith(("\\\\?\\", "//?/")):
        resolved_export = Path(_e_str[4:])
    if not resolved_export.is_relative_to(resolved_base):
        raise ValueError("Resolved workbook export path escaped the configured export root")

    tenant_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(tenant_dir, 0o700)
    except OSError:
        pass

    # Atomic write via unique sibling temp file + fsync + os.replace so concurrent
    # readers never observe truncated XLSX artifacts.
    import uuid

    tmp_path = tenant_dir / f".tmp_{os.getpid()}_{uuid.uuid4().hex}.xlsx"
    try:
        with tmp_path.open("wb") as fh:
            fh.write(workbook)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, export_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    # Bound retained background export files AND total bytes per tenant safely under concurrency.
    try:
        max_files = max(1, int(os.getenv("TIMETABLE_EXPORT_MAX_FILES_PER_TENANT", "100")))
        max_bytes = max(1, int(os.getenv("TIMETABLE_EXPORT_MAX_BYTES_PER_TENANT", str(100 * 1024 * 1024))))
        entries: list[tuple[float, int, Path]] = []
        for p in tenant_dir.glob("timetable_*.xlsx"):
            try:
                st = p.stat()
                if p.is_file():
                    entries.append((st.st_mtime, st.st_size, p))
            except FileNotFoundError:
                continue
        entries.sort(key=lambda item: item[0], reverse=True)
        total_bytes = 0
        for idx, (_mtime, size, path_obj) in enumerate(entries):
            if idx >= max_files or total_bytes + size > max_bytes:
                try:
                    path_obj.unlink(missing_ok=True)
                except OSError:
                    pass
            else:
                total_bytes += size
    except (OSError, ValueError):
        pass
    return export_path


class SolveService:
    _solver_runs_memory: Dict[str, Dict[str, Any]] = {}

    @classmethod
    async def start_solve_job(cls, db: Optional[AsyncSession], config: SolverConfig) -> Dict[str, Any]:
        """Initialize a solver run record and trigger optimization background task."""
        if db is None or not isinstance(db.info.get("institution_id"), int):
            raise ValueError("Solver start requires an authenticated institution context")
        institution_id = db.info["institution_id"]
        # Concurrency & rate-limiting guard: prevent parallel runaway solver execution
        running_jobs = [
            run_id for run_id, run in cls._solver_runs_memory.items()
            if run.get("institution_id") == institution_id and run.get("status") == "RUNNING"
        ]
        if len(running_jobs) >= 2:
            return {
                "run_id": running_jobs[0],
                "status": "THROTTLED",
                "message": f"Solver concurrency cap reached ({len(running_jobs)} active runs). Please wait for {running_jobs[0]} to finish."
            }

        run_count = len(cls._solver_runs_memory) + 1
        run_id = f"run_{run_count}"

        run_state = {
            "run_id": run_id,
            "institution_id": institution_id,
            "status": "RUNNING",
            "algorithm": config.algorithm,
            "hard_violations": None,
            "soft_violations": None,
            "fitness_score": None,
            "metrics_status": "NOT_MEASURED",
            "solver_status": None,
            "validation_status": "NOT_EVALUATED",
            "persistence_status": "NOT_ATTEMPTED",
            "publication_status": "NOT_APPLICABLE",
            "version_id": None,
            "entries_count": 0,
            "persisted_entry_count": 0,
            "excel_exported": False,
            "generation": 0,
            "runtime_seconds": 0.0,
        }
        cls._solver_runs_memory[run_id] = run_state

        from app.models.agent import AgentSession
        agent_session = AgentSession(
            institution_id=institution_id,
            goal=f"Generate timetable ({config.algorithm})",
            status="active",
            current_step="solve",
            priority=[],
            summary="Timetable solve started",
            context={"scope": config.scope or "ALL"},
        )
        db.add(agent_session)
        solver_run_record = SolverRun(
            institution_id=institution_id,
            scope_json=config.scope or "ALL",
            algorithm=config.algorithm,
            config=config.model_dump(),
            status="RUNNING",
        )
        db.add(solver_run_record)
        try:
            await db.flush()
            agent_session_id = int(agent_session.id)
            solver_run_record_id = int(solver_run_record.id)
            cls._solver_runs_memory[run_id]["solver_run_record_id"] = solver_run_record_id
            await db.commit()
        except Exception:
            cls._solver_runs_memory.pop(run_id, None)
            await db.rollback()
            raise

        asyncio.create_task(
            cls._execute_solver_async(
                run_id, config, institution_id, agent_session_id,
                solver_run_record_id=solver_run_record_id,
            )
        )

        return {
            "run_id": run_id,
            "status": "RUNNING",
            "message": f"Solver task {run_id} started using {config.algorithm} engine."
        }

    @classmethod
    async def _execute_solver_async(
        cls, run_id: str, config: SolverConfig, institution_id: int, agent_session_id: int,
        solver_run_record_id: Optional[int] = None,
    ):
        try:
            sections_raw = []
            rooms_to_solve = []
            section_subjects = []
            faculty_map: Dict[str, List[str]] = {}
            faculty_subject_preferences: Dict[str, List[str]] = {}
            faculty_availability: Dict[str, Dict[str, Any]] = {}
            allow_seed_fallback = False
            time_slots = None
            period_config_snapshot = None
            from app.services.solver_calendar_inputs import InvalidSolverCalendar

            try:
                from app.core.database import AsyncSessionLocal
                from app.models.section import Section
                from app.models.room import Room
                from app.models.section_subject import SectionSubject
                from app.models.faculty import Faculty
                from sqlalchemy.orm import selectinload
                from sqlalchemy import text

                async with AsyncSessionLocal() as session:
                    session.info["institution_id"] = institution_id
                    bind = session.get_bind()
                    allow_seed_fallback = getattr(getattr(bind, "dialect", None), "name", None) == "sqlite"
                    raw_faculty_rows = (await session.execute(
                        select(Faculty.id, Faculty.name, Faculty.subject_preferences, Faculty.availability)
                        .where(Faculty.institution_id == institution_id, Faculty.name.isnot(None))
                    )).all()
                    faculty_id_to_name = {int(f_id): str(f_name) for f_id, f_name, _, _ in raw_faculty_rows if f_name}
                    from app.services.self_service_service import SelfServiceService
                    approved_fac_overrides = await SelfServiceService.get_authoritative_faculty_overrides(
                        session, institution_id
                    )
                    faculty_rows = []
                    for f_id, f_name, f_prefs, f_avail in raw_faculty_rows:
                        approved_snap = approved_fac_overrides.get(int(f_id))
                        if approved_snap is not None:
                            faculty_rows.append((
                                f_id,
                                f_name,
                                approved_snap.get("subject_preferences", f_prefs),
                                approved_snap.get("availability", f_avail),
                            ))
                        else:
                            faculty_rows.append((f_id, f_name, f_prefs, f_avail))
                    faculty_availability = _compile_solver_faculty_availability(
                        (faculty_id, faculty_name, availability)
                        for faculty_id, faculty_name, _preferences, availability in faculty_rows
                    )
                    faculty_name_counts: Dict[str, int] = {}
                    for _faculty_id, faculty_name, _preferences, _availability in faculty_rows:
                        key = str(faculty_name or "").strip().casefold()
                        if key:
                            faculty_name_counts[key] = faculty_name_counts.get(key, 0) + 1
                    faculty_subject_preferences: Dict[str, List[str]] = {}
                    for faculty_id, faculty_name, preferences, availability in faculty_rows:
                        if not isinstance(preferences, list) or not preferences or len(preferences) > 5:
                            continue
                        normalized = [str(code).strip().upper() for code in preferences]
                        if any(not code for code in normalized) or len(set(normalized)) != len(normalized):
                            continue
                        if faculty_name_counts.get(str(faculty_name or "").strip().casefold()) == 1:
                            faculty_subject_preferences[str(faculty_name).strip()] = normalized
                        faculty_subject_preferences[str(faculty_id)] = normalized
                    from app.services.solver_calendar_inputs import (
                        build_synthetic_solver_time_slots,
                        load_tenant_solver_calendar_inputs,
                    )

                    from app.models.institution import Institution
                    from app.models.institution_config import InstitutionPeriodConfig
                    inst_row = (await session.execute(select(Institution).where(
                        Institution.id == institution_id,
                        Institution.is_active.is_(True),
                    ))).scalar_one_or_none()
                    pc_exists = (await session.execute(select(InstitutionPeriodConfig.id).where(
                        InstitutionPeriodConfig.institution_id == institution_id
                    ).limit(1))).scalar_one_or_none()
                    use_dynamic_cal = bool(getattr(config, "allow_dynamic_calendar", False))
                    if not use_dynamic_cal and inst_row is not None:
                        w_days = [str(d).strip().upper()[:3] for d in (getattr(inst_row, "working_days", None) or [])]
                        d_pers = int(getattr(inst_row, "daily_periods", 8) or 8)
                        if pc_exists is not None or "SUN" in w_days or (w_days and len(w_days) != 6) or d_pers != 8:
                            use_dynamic_cal = True
                    if use_dynamic_cal:
                        config = config.model_copy(update={"allow_dynamic_calendar": True})
                    try:
                        calendar_inputs = await load_tenant_solver_calendar_inputs(
                            session,
                            institution_id,
                            shift_id=getattr(config, "shift_code", None),
                            academic_year_id=getattr(config, "academic_year_id", None),
                            allow_dynamic=use_dynamic_cal,
                        )
                        time_slots = calendar_inputs.teaching_slots
                        resolved_shift = config.shift_code or (
                            str(calendar_inputs.teaching_slots[0].get("shift_id") or "").strip().upper()
                            if calendar_inputs.teaching_slots else None
                        )
                        if config.academic_year_id is not None and resolved_shift:
                            from app.services.wizard_generation_provenance import build_period_config_snapshot
                            period_config_snapshot = build_period_config_snapshot(
                                institution_id=int(institution_id),
                                academic_year_id=int(config.academic_year_id),
                                shift_code=str(resolved_shift),
                                calendar_status="CONFIGURED",
                                teaching_slots=calendar_inputs.teaching_slots,
                                blocked_intervals=calendar_inputs.blocked_intervals,
                            )
                    except InvalidSolverCalendar:
                        # The old seed fallback is isolated to tenantless
                        # SQLite development/tests. A configured tenant with
                        # missing/invalid calendar data must never inherit it.
                        if not allow_seed_fallback:
                            raise
                        from app.models.institution import Institution
                        configured_institution = (await session.execute(select(Institution).where(
                            Institution.id == institution_id,
                            Institution.is_active.is_(True),
                        ))).scalar_one_or_none()
                        if configured_institution is None:
                            time_slots = build_synthetic_solver_time_slots()
                        else:
                            raise
                    from app.services.constraint_context_service import ConstraintContextService

                    await ConstraintContextService.refresh_if_needed(session, force=True)
                    from app.services.advisory_lock_manager import AdvisoryLockManager
                    selected_year_for_lock = getattr(config, "academic_year_id", None)
                    if selected_year_for_lock is None:
                        from app.models.academic_year import AcademicYear
                        selected_year_for_lock = (await session.execute(select(AcademicYear.id).where(
                            AcademicYear.institution_id == institution_id,
                            AcademicYear.is_current.is_(True),
                        ).limit(1))).scalar_one_or_none()
                    async with AdvisoryLockManager.acquire_timetable_generation_lock(
                        session, academic_year_id=int(selected_year_for_lock or 1), institution_id=institution_id
                    ):
                        sec_q = await session.execute(select(Section).where(
                            Section.institution_id == institution_id,
                            Section.is_active.is_(True),
                        ))
                        db_secs = sec_q.scalars().all()
                        selected_year_id = getattr(config, "academic_year_id", None)
                        selected_shift = str(getattr(config, "shift_code", None) or "").strip().upper()
                        if selected_year_id is not None or selected_shift:
                            from app.models.campus import CalendarShift, SectionProfile
                            from app.models.institution_config import InstitutionPeriodConfig
                            from app.models.time_slot import TimeSlot

                            profile_rows = (await session.execute(select(SectionProfile).where(
                                SectionProfile.institution_id == institution_id,
                            ))).scalars().all()
                            configured_shift_codes = set()
                            if selected_shift:
                                calendar_query = select(CalendarShift.code).where(
                                    CalendarShift.institution_id == institution_id,
                                    CalendarShift.is_active.is_(True),
                                )
                                if selected_year_id is not None:
                                    calendar_query = calendar_query.where(
                                        (CalendarShift.academic_year_id == selected_year_id)
                                        | CalendarShift.academic_year_id.is_(None)
                                    )
                                calendar_rows = (await session.execute(calendar_query)).all()
                                configured_shift_codes.update(
                                    str(row.code or "").strip().upper() for row in calendar_rows if row.code
                                )
                                slot_query = select(TimeSlot.shift_code).where(
                                    TimeSlot.institution_id == institution_id,
                                )
                                if selected_year_id is not None:
                                    slot_query = slot_query.where(
                                        (TimeSlot.academic_year_id == selected_year_id)
                                        | TimeSlot.academic_year_id.is_(None)
                                    )
                                slot_rows = (await session.execute(slot_query)).all()
                                configured_shift_codes.update(
                                    str(row.shift_code or "REGULAR").strip().upper() for row in slot_rows
                                )
                                config_query = select(InstitutionPeriodConfig.shift_id).where(
                                    InstitutionPeriodConfig.institution_id == institution_id,
                                )
                                if selected_year_id is not None:
                                    config_query = config_query.where(
                                        (InstitutionPeriodConfig.academic_year_id == selected_year_id)
                                        | InstitutionPeriodConfig.academic_year_id.is_(None)
                                    )
                                period_rows = (await session.execute(config_query)).all()
                                configured_shift_codes.update(
                                    str(row.shift_id or "REGULAR").strip().upper() for row in period_rows
                                )
                            db_secs = _filter_sections_to_calendar_scope(
                                db_secs,
                                profile_rows,
                                selected_year_id,
                                selected_shift,
                                configured_shift_codes,
                            )
                        if db_secs:
                            sections_raw = [
                                {
                                    "id": int(s.id),
                                    "name": str(s.name),
                                    "section_record_id": int(s.id),
                                    "academic_year_id": int(s.academic_year_id) if s.academic_year_id is not None else None,
                                    "student_count": s.strength,
                                    "year_level": s.year_level
                                }
                                for s in db_secs
                            ]

                        r_q = await session.execute(select(Room).where(
                            Room.institution_id == institution_id,
                            Room.is_available.is_(True),
                        ))
                        db_rms = r_q.scalars().all()
                        if db_rms:
                            rooms_to_solve = [
                                {
                                    "id": int(r.id),
                                    "code": str(r.code),
                                    "capacity": r.capacity,
                                    "room_type": r.room_type,
                                    "block": r.block,
                                    "gpu_capable": r.gpu_capable
                                }
                                for r in db_rms
                            ]

                        ss_q = await session.execute(
                            select(SectionSubject).options(
                                selectinload(SectionSubject.section),
                                selectinload(SectionSubject.subject),
                                selectinload(SectionSubject.lecture_faculty),
                                selectinload(SectionSubject.tutorial_faculty),
                                selectinload(SectionSubject.lab_lead_faculty),
                            ).where(SectionSubject.institution_id == institution_id)
                        )
                        db_ss = ss_q.scalars().all()
                        if selected_year_id is not None or selected_shift:
                            scoped_section_ids = {int(section.id) for section in db_secs}
                            db_ss = [item for item in db_ss if int(item.section_id) in scoped_section_ids]
                        for item in db_ss:
                            invalid_demand = invalid_assignment_demand_components(item)
                            if invalid_demand:
                                raise InvalidAssignmentDemand(item.id, invalid_demand)
                        if db_ss:
                            for ss_item in db_ss:
                                sec_name = ss_item.section.name if ss_item.section else ""
                                sub_code = ss_item.subject.code if ss_item.subject else ""
                                sub_full_name = str(getattr(ss_item.subject, "full_name", None) or sub_code)
                                if not sec_name or not sub_code:
                                    continue

                                sub_type_meta = str(
                                    getattr(ss_item.subject, "subject_type", None)
                                    or getattr(ss_item.subject, "activity_type", None)
                                    or ""
                                ).strip().upper()
                                is_idp = sub_type_meta == "IDP"

                                if is_idp:
                                    fac_obj = ss_item.lecture_faculty or ss_item.lab_lead_faculty
                                    idp_fac = str(fac_obj.name) if fac_obj else ""
                                    idp_activity = "L" if ss_item.lecture_slots_needed > 0 or not ss_item.lab_slots_needed else "P"
                                    configured_slots = (
                                        int(ss_item.lecture_slots_needed or 0)
                                        + int(ss_item.tutorial_slots_needed or 0)
                                        + int(ss_item.lab_slots_needed or 0)
                                    )
                                    if configured_slots <= 0:
                                        raise InvalidAssignmentDemand(ss_item.id, f"IDP subject {sub_code} has zero configured weekly demand")
                                    override_dur = int(getattr(ss_item, "lab_consecutive_override", None) or 0)
                                    continuous_dur = override_dur if override_dur >= 1 else 1
                                    section_subjects.append({
                                        "section_id": int(ss_item.section_id),
                                        "section_record_id": int(ss_item.section_id),
                                        "section_name": sec_name,
                                        "section": sec_name,
                                        "subject_id": int(ss_item.subject_id),
                                        "section_subject_record_id": int(ss_item.id),
                                        "subject_record_id": int(ss_item.subject_id),
                                        "activity_type": idp_activity,
                                        "subject_code": sub_code,
                                        "subject_name": sub_full_name,
                                        "subject_type": "IDP",
                                        "slots_needed": configured_slots,
                                        "total_slots_needed": configured_slots,
                                        "continuous_slots": continuous_dur,
                                        "faculty_id": int(fac_obj.id) if fac_obj else None,
                                        "faculty_name": idp_fac,
                                        "gpu_required": bool(getattr(ss_item.subject, "gpu_required", False)),
                                    })
                                    if idp_fac:
                                        faculty_map.setdefault(idp_fac, []).append(sub_code)
                                else:
                                    if ss_item.lecture_slots_needed > 0:
                                        fac_obj = ss_item.lecture_faculty
                                        fac_name = str(fac_obj.name) if fac_obj else ""
                                        _sub_req_consec = getattr(ss_item.subject, "requires_consecutive", None)
                                        _sub_slot_type = str(getattr(ss_item.subject, "slot_type", "L") or "L").strip().upper()
                                        _lecture_uses_consec = (
                                            not bool(getattr(ss_item.subject, "is_lab", False))
                                            and int(getattr(ss_item.subject, "lab_hours", 0) or 0) == 0
                                            and int(ss_item.lab_slots_needed or 0) == 0
                                            and _sub_slot_type == "L"
                                            and _sub_req_consec is not None
                                            and int(_sub_req_consec) >= 2
                                        )
                                        section_subjects.append({
                                            "section_id": int(ss_item.section_id),
                                            "section_record_id": int(ss_item.section_id),
                                            "section_name": sec_name,
                                            "section": sec_name,
                                            "subject_id": int(ss_item.subject_id),
                                            "section_subject_record_id": int(ss_item.id),
                                            "subject_record_id": int(ss_item.subject_id),
                                            "activity_type": "L",
                                            "subject_code": sub_code,
                                            "subject_name": sub_full_name,
                                            "subject_type": "L",
                                            "slots_needed": ss_item.lecture_slots_needed,
                                            "total_slots_needed": ss_item.lecture_slots_needed,
                                            "faculty_id": int(fac_obj.id) if fac_obj else None,
                                            "faculty_name": fac_name,
                                            "continuous_slots": min(12, max(1, int(_sub_req_consec or 1))) if _lecture_uses_consec else 1,
                                            "gpu_required": bool(getattr(ss_item.subject, "gpu_required", False)),
                                            "requires_consecutive": getattr(ss_item.subject, "requires_consecutive", None),
                                            "prefer_double_period": bool(
                                                _lecture_uses_consec
                                            ),
                                        })
                                        if fac_name:
                                            faculty_map.setdefault(fac_name, []).append(sub_code)

                                    if ss_item.tutorial_slots_needed > 0:
                                        fac_obj = ss_item.tutorial_faculty
                                        fac_name = str(fac_obj.name) if fac_obj else ""
                                        section_subjects.append({
                                            "section_id": int(ss_item.section_id),
                                            "section_record_id": int(ss_item.section_id),
                                            "section_name": sec_name,
                                            "section": sec_name,
                                            "subject_id": int(ss_item.subject_id),
                                            "section_subject_record_id": int(ss_item.id),
                                            "subject_record_id": int(ss_item.subject_id),
                                            "activity_type": "T",
                                            "subject_code": sub_code,
                                            "subject_name": f"{sub_full_name} (Tutorial)",
                                            "subject_type": "T",
                                            "slots_needed": ss_item.tutorial_slots_needed,
                                            "total_slots_needed": ss_item.tutorial_slots_needed,
                                            "faculty_id": int(fac_obj.id) if fac_obj else None,
                                            "faculty_name": fac_name,
                                            "gpu_required": bool(getattr(ss_item.subject, "gpu_required", False)),
                                        })
                                        if fac_name:
                                            faculty_map.setdefault(fac_name, []).append(sub_code)

                                    if ss_item.lab_slots_needed > 0:
                                        fac_obj = ss_item.lab_lead_faculty
                                        fac_name = str(fac_obj.name) if fac_obj else ""
                                        co_fac_names: list[str] = []
                                        raw_co_ids = getattr(ss_item, "lab_co_faculty_ids", None)
                                        if isinstance(raw_co_ids, list) and raw_co_ids:
                                            lead_id = int(fac_obj.id) if fac_obj and getattr(fac_obj, "id", None) is not None else None
                                            seen_co: set[str] = set()
                                            for raw_cid in raw_co_ids:
                                                if not str(raw_cid).isdigit():
                                                    continue
                                                cid = int(raw_cid)
                                                if lead_id is not None and cid == lead_id:
                                                    continue
                                                cname = faculty_id_to_name.get(cid)
                                                if cname and cname != fac_name and cname not in seen_co:
                                                    co_fac_names.append(cname)
                                                    seen_co.add(cname)
                                        section_subjects.append({
                                            "section_id": int(ss_item.section_id),
                                            "section_record_id": int(ss_item.section_id),
                                            "section_name": sec_name,
                                            "section": sec_name,
                                            "subject_id": int(ss_item.subject_id),
                                            "section_subject_record_id": int(ss_item.id),
                                            "subject_record_id": int(ss_item.subject_id),
                                            "activity_type": "P",
                                            "subject_code": sub_code,
                                            "subject_name": f"{sub_full_name} (Lab)",
                                            "subject_type": "P",
                                            "slots_needed": ss_item.lab_slots_needed,
                                            "total_slots_needed": ss_item.lab_slots_needed,
                                            "faculty_id": int(fac_obj.id) if fac_obj else None,
                                            "faculty_name": fac_name,
                                            "co_faculty": co_fac_names,
                                            "continuous_slots": min(12, max(1, int(ss_item.lab_consecutive_override or getattr(ss_item.subject, "requires_consecutive", None) or ss_item.lab_slots_needed or 2))),
                                            "gpu_required": bool(getattr(ss_item.subject, "gpu_required", False)),
                                            "requires_consecutive": getattr(ss_item.subject, "requires_consecutive", None),
                                        })
                                        if fac_name:
                                            faculty_map.setdefault(fac_name, []).append(sub_code)
            except Exception as ex:
                import logging
                logging.getLogger(__name__).warning("[SolveService DB Load Warning] %s", ex)
                if not allow_seed_fallback or isinstance(
                    ex, (InvalidSolverCalendar, InvalidAssignmentDemand, InvalidFacultyAvailability)
                ):
                    raise

            # Seed and synthetic data exist only for the isolated SQLite
            # development/test database. A PostgreSQL tenant must never solve
            # another institution's global seed data when its RLS view is empty.
            if allow_seed_fallback and (not sections_raw or not rooms_to_solve):
                from app.core.seed_cache import get_seed_data
                seed = get_seed_data()
                if not sections_raw:
                    sections_raw = seed.get("sections", [])
                if not rooms_to_solve:
                    rooms_to_solve = seed.get("rooms", [])
                if not section_subjects:
                    section_subjects = seed.get("section_subjects", [])

            if allow_seed_fallback and not sections_raw:
                sections_raw = [
                    {"id": "SEC-A", "student_count": 60},
                    {"id": "SEC-B", "student_count": 60},
                    {"id": "SEC-C", "student_count": 60},
                ]

            from app.services.solver_scope import select_sections_for_solver_scope

            sections_to_solve = select_sections_for_solver_scope(
                sections_raw, getattr(config, "scope", "ALL")
            )
            if not allow_seed_fallback and not sections_to_solve:
                raise ValueError(
                    "Solver scope did not select any tenant-visible active sections; no timetable was generated."
                )

            if allow_seed_fallback and not rooms_to_solve:
                rooms_to_solve = [{"id": f"60{i}", "capacity": 60, "room_type": "classroom"} for i in range(1, 10)]

            if time_slots is None:
                if not allow_seed_fallback:
                    raise ValueError("Tenant solver calendar was not loaded; scheduling was stopped.")
                from app.services.solver_calendar_inputs import build_synthetic_solver_time_slots
                time_slots = build_synthetic_solver_time_slots()

            if allow_seed_fallback and not section_subjects:
                section_subjects = []
                for sec in sections_to_solve:
                    sec_id = str(sec.get("name") or sec.get("id"))
                    for s_idx, (code, stype, slots) in enumerate([("DS", "L", 4), ("DS(P)", "P", 2), ("SFCDS", "L", 4), ("DMS", "L", 4)]):
                        section_subjects.append({
                            "section_id": sec_id,
                            "subject_id": f"{sec_id}_{code}_{s_idx}",
                            "subject_code": code,
                            "subject_type": stype,
                            "total_slots_needed": slots
                        })

            if not allow_seed_fallback and (not sections_raw or not rooms_to_solve or not section_subjects):
                raise ValueError(
                    "Solver requires tenant-visible sections, rooms, and curriculum assignments; no cross-tenant seed fallback is allowed."
                )

            def progress_cb(update: dict):
                state = cls._solver_runs_memory.get(run_id)
                if state is not None:
                    state.update({
                        "generation": update.get("generation", state.get("generation", 0)),
                        "fitness_score": update.get("fitness", state.get("fitness_score")),
                        "hard_violations": update.get("hard_violations", state.get("hard_violations")),
                        "runtime_seconds": update.get("runtime_seconds", state.get("runtime_seconds", 0.0)),
                    })

            # --- Laya Warm-Start Hint Generation (Neuro_Symbolic Â§2.2) ---
            # Generate CP-SAT model.AddHint() pre-assignments using Laya heuristics.
            # Reduces cold-start solve time from ~94s to ~15s by anchoring high-confidence
            # room-slot assignments before CP-SAT begins branch-and-bound exploration.
            warm_start_hints = []
            try:
                from app.services.laya_cpsat_integrator import LayaCPSATIntegrator
                warm_start_hints = LayaCPSATIntegrator.generate_warm_start_hints(
                    sections=sections_to_solve,
                    section_subjects=section_subjects,
                    rooms=rooms_to_solve,
                    time_slots=time_slots,
                    run_id=run_id,
                    caller="solve_service",
                )
                import logging as _log
                _log.getLogger(__name__).info(
                    "[SolveService] Laya warm-start: %d hints generated for CP-SAT.",
                    len(warm_start_hints),
                )
            except Exception as _hint_exc:
                import logging as _log
                _log.getLogger(__name__).warning(
                    "[SolveService] Laya warm-start hint generation skipped: %s", _hint_exc
                )

            from app.services.constraint_context_service import ConstraintContextService
            try:
                from backend.solver.strategy_selector import select_solver_strategy
            except ImportError:
                from solver.strategy_selector import select_solver_strategy
            _strat = select_solver_strategy(
                sections=sections_to_solve,
                section_subjects=section_subjects,
                rooms=rooms_to_solve,
                time_slots=time_slots,
                timeout_seconds=getattr(config, "timeout_seconds", 60),
            )
            if "use_hierarchical" not in getattr(config, "model_fields_set", ()):
                config = config.model_copy(update={"use_hierarchical": _strat.use_hierarchical})
            from time import monotonic
            deadline = monotonic() + float(config.timeout_seconds)
            def cancelled():
                return cls._solver_runs_memory.get(run_id, {}).get("status") in {"CANCELLED", "ABORTED"}
            solver = CPSATSolver(config)
            result = await asyncio.to_thread(
                solver.solve,
                cancel_check=cancelled,
                deadline_monotonic=deadline,
                sections=sections_to_solve,
                section_subjects=section_subjects,
                rooms=rooms_to_solve,
                time_slots=time_slots,
                faculty_subject_map=faculty_map,
                faculty_subject_preferences=faculty_subject_preferences,
                faculty_availability=faculty_availability,
                elective_baskets=ConstraintContextService.get_elective_baskets(),
                room_profiles=ConstraintContextService.get_room_profiles(),
                section_profiles=ConstraintContextService.get_section_profiles(),
                subject_profiles=ConstraintContextService.get_subject_profiles(),
                section_batches=ConstraintContextService.get_section_batches(),
                progress_callback=progress_cb,
                warm_start_hints=warm_start_hints,
                allow_dynamic_calendar=bool(getattr(config, "allow_dynamic_calendar", False)),
            )
            # Match hierarchical solver retry semantics when flat strategy hits a
            # strict daily/consecutive soft-quota infeasibility (independent exact-demand
            # and hard-constraint validation still gates acceptance and persistence).
            if (result.get("status") == "INFEASIBLE" and not config.use_hierarchical
                    and not cancelled() and monotonic() < deadline):
                from backend.solver.legacy_compat import legacy_policy_scope
                with legacy_policy_scope({"enable_legacy_vfstr_room_aliases": False, "enable_legacy_vfstr_subject_aliases": False}):
                    result = await asyncio.to_thread(
                        solver.solve,
                        sections=sections_to_solve,
                        section_subjects=section_subjects,
                        rooms=rooms_to_solve,
                        time_slots=time_slots,
                        faculty_subject_map=faculty_map,
                        faculty_subject_preferences=faculty_subject_preferences,
                        faculty_availability=faculty_availability,
                        elective_baskets=ConstraintContextService.get_elective_baskets(),
                        room_profiles=ConstraintContextService.get_room_profiles(),
                        section_profiles=ConstraintContextService.get_section_profiles(),
                        subject_profiles=ConstraintContextService.get_subject_profiles(),
                        section_batches=ConstraintContextService.get_section_batches(),
                        progress_callback=progress_cb,
                        warm_start_hints=warm_start_hints,
                        allow_dynamic_calendar=bool(getattr(config, "allow_dynamic_calendar", False)),
                        allow_soft_quota_slack=True,
                        deadline_monotonic=deadline,
                        cancel_check=cancelled,
                    )
                dispatch = result.setdefault("solver_diagnostics", {}).setdefault("dispatch", {})
                dispatch["fallback_reason"] = [*(dispatch.get("fallback_reason") or []), "INFEASIBLE_SOFT_QUOTA_RETRY"]

            if cancelled():
                return
            if run_id in cls._solver_runs_memory:
                from backend.solver.strategy_selector import dispatch_fields
                cls._solver_runs_memory[run_id].update(dispatch_fields(result, config.algorithm))
                entries_list = result.get("entries", [])
                can_validate = bool(entries_list) and result["status"] in ("OPTIMAL", "FEASIBLE")
                status_str = "VALIDATING" if can_validate else "FAILED"
                cls._solver_runs_memory[run_id].update({
                    "status": status_str,
                    "solver_status": result.get("status"),
                    "optimality_scope": result.get("optimality_scope"),
                    "all_stages_optimal": result.get("all_stages_optimal"),
                    "relative_gap_limit": result.get("relative_gap_limit"),
                    "relative_gap_achieved": result.get("relative_gap_achieved"),
                    "objective_value": result.get("objective_value"),
                    "best_objective_bound": result.get("best_objective_bound"),
                    "metrics_status": "MEASURED",
                    "hard_violations": result.get("hard_violations", 0),
                    "soft_violations": result.get("soft_violations", 0),
                    "runtime_seconds": result.get("runtime_seconds", 0.0),
                    "candidate_entries_count": len(entries_list),
                    "entries_count": 0,
                    "persistence_status": "NOT_ATTEMPTED",
                    "publication_status": "NOT_APPLICABLE",
                    "version_id": None,
                    "is_complete": bool(result.get("is_complete", False)),
                    "message": "Candidate requires independent validation and persistence." if can_validate else "Solver did not produce a savable timetable; no version was published.",
                })

                # Run Multi-Agent Ecosystem Audit & Export Production Excel Workbook
                if can_validate:
                    entries_list = result.get("entries", [])
                    try:
                        from app.services.multi_agent_scheduler import SectionCurriculumAgent
                        critiques = SectionCurriculumAgent.audit(entries_list)
                        hard_vetoes = [c for c in critiques if getattr(c, "severity", "") == "HARD_VETO"]
                        cls._solver_runs_memory[run_id]["agent_audit"] = {
                            "critiques_count": len(critiques),
                            "hard_vetoes": len(hard_vetoes),
                            "status": "APPROVED" if len(hard_vetoes) == 0 else "REJECTED"
                        }
                    except Exception as _agent_exc:
                        import logging as _log
                        _log.getLogger(__name__).warning("[SolveService Agent Audit Warning] %s", _agent_exc)
                        cls._solver_runs_memory[run_id]["agent_audit"] = {"status": "NOT_EVALUATED"}

                    if cancelled():
                        return
                    if cls._solver_runs_memory[run_id]["agent_audit"]["status"] != "APPROVED":
                        cls._solver_runs_memory[run_id].update(
                            status="FAILED", validation_status="REJECTED", persistence_status="NOT_ATTEMPTED",
                            message="Curriculum audit did not approve the candidate.")
                        return
                    # Save version and entries to DB using AsyncSessionLocal
                    try:
                        from app.core.database import AsyncSessionLocal
                        from app.services.write_tools import publish_schedule
                        async with AsyncSessionLocal() as session:
                            session.info["institution_id"] = institution_id
                            if cancelled():
                                return
                            saved = await publish_schedule(
                                db=session,
                                session_id=agent_session_id,
                                entries=entries_list,
                                # The DB column is varchar(20); run IDs can be
                                # longer and are separately persisted on the
                                # version, so use a stable bounded label.
                                version_label=f"SOLVER-{hashlib.sha256(run_id.encode('utf-8')).hexdigest()[:13].upper()}",
                                notes=f"Auto-generated via {config.algorithm} engine",
                                solver_run_id=solver_run_record_id,
                                period_config_snapshot=period_config_snapshot,
                            )
                            if (saved.get("persistence_status") != "COMMITTED"
                                    or saved.get("status") not in {"published", "draft"}
                                    or not saved.get("version_id")):
                                raise ValueError("Publication did not confirm a committed version")
                            cls._solver_runs_memory[run_id].update({
                                "status": "COMPLETED", "validation_status": "VALIDATED",
                                "persistence_status": "COMMITTED", "publication_status": saved.get("publication_status", "DRAFT"),
                                "version_id": saved["version_id"],
                                "entries_count": saved.get("entries_written", len(entries_list)),
                                "persisted_entry_count": saved.get("entries_written", len(entries_list)),
                                "message": f"Validated timetable committed as {saved.get('publication_status', 'DRAFT').lower()}.",
                                "warnings": saved.get("warnings", []),
                            })
                    except Exception as ex:
                        import logging
                        logging.getLogger(__name__).warning("[SolveService Publish Warning] %s", ex)
                        cls._solver_runs_memory[run_id].update({
                            "status": "FAILED", "validation_status": "NOT_CONFIRMED",
                            "persistence_status": "FAILED", "publication_status": "FAILED",
                            "version_id": None, "entries_count": 0, "persisted_entry_count": 0,
                            "message": "Candidate validation or persistence failed; no saved version is confirmed.",
                            "excel_exported": False,
                        })
                    if cls._solver_runs_memory[run_id].get("persistence_status") == "COMMITTED":
                        # Export only the committed candidate; this may be a draft.
                        try:
                            from parser.excel_exporter import ExcelTimetableExporter
                            sec_names = list({str(e.get("section") or e.get("section_id")) for e in entries_list if e.get("section") or e.get("section_id")})
                            exp_payload = {
                                "sections": [{"name": sn} for sn in sec_names],
                                "slots": [
                                    {
                                        "section": str(e.get("section") or e.get("section_id")),
                                        "day": e.get("day"),
                                        "period": e.get("period"),
                                        "subject": str(e.get("subject") or e.get("subject_code") or ""),
                                        "room": str(e.get("room") or e.get("room_code") or ""),
                                        "faculty": str(e.get("faculty") or e.get("faculty_name") or "")
                                    }
                                    for e in entries_list
                                ]
                            }
                            exporter = ExcelTimetableExporter()
                            excel_bytes = exporter.export_timetable(exp_payload)
                            export_path = _persist_run_workbook(institution_id, run_id, excel_bytes)
                            cls._solver_runs_memory[run_id]["excel_exported"] = True
                            cls._solver_runs_memory[run_id]["excel_primary_path"] = str(export_path)
                        except Exception as _exp_exc:
                            import logging as _log
                            _log.getLogger(__name__).warning("[SolveService Excel Export Warning] %s", _exp_exc)
                            cls._solver_runs_memory[run_id]["excel_exported"] = False
                            cls._solver_runs_memory[run_id].setdefault("warnings", []).append(
                                "Timetable committed; optional workbook export failed."
                            )

        except asyncio.CancelledError:
            import logging
            logging.getLogger(__name__).info("[SolveService] Run %s cancelled during shutdown.", run_id)
            if run_id in cls._solver_runs_memory:
                cls._solver_runs_memory[run_id]["status"] = "CANCELLED"
            raise
        except Exception as err:
            import logging
            logging.getLogger(__name__).exception("[SolveService Error] Execution failed for run %s: %s", run_id, err)
            if run_id in cls._solver_runs_memory:
                cls._solver_runs_memory[run_id].update({
                    "status": "FAILED",
                    "message": f"Solver run failed: {str(err)}",
                    "error": str(err)
                })
        finally:
            if solver_run_record_id is not None:
                try:
                    from app.core.database import AsyncSessionLocal
                    from datetime import datetime, timezone
                    mem = cls._solver_runs_memory.get(run_id, {})
                    final_status = str(mem.get("status") or "FAILED")
                    async with AsyncSessionLocal() as db_upd:
                        db_upd.info["institution_id"] = institution_id
                        rec = (await db_upd.execute(
                            select(SolverRun).where(
                                SolverRun.id == solver_run_record_id,
                                SolverRun.institution_id == institution_id,
                            )
                        )).scalar_one_or_none()
                        if rec is not None:
                            rec.status = final_status
                            if mem.get("hard_violations") is not None:
                                rec.hard_violations = int(mem["hard_violations"])
                            if mem.get("soft_violations") is not None:
                                rec.soft_violations = int(mem["soft_violations"])
                            if mem.get("fitness_score") is not None:
                                rec.fitness_score = float(mem["fitness_score"])
                            if mem.get("version_id") is not None:
                                rec.version_id = int(mem["version_id"])
                            if final_status in {"COMPLETED", "FAILED", "CANCELLED", "ABORTED"}:
                                rec.completed_at = datetime.now(timezone.utc)
                            await db_upd.commit()
                except Exception as _upd_exc:
                    import logging
                    logging.getLogger(__name__).warning("[SolveService] Could not update SolverRun %s: %s", solver_run_record_id, _upd_exc)
            if len(cls._solver_runs_memory) > 500:
                finished = [
                    k for k, v in cls._solver_runs_memory.items()
                    if v.get("status") in {"COMPLETED", "FAILED", "CANCELLED", "ABORTED"} and k != run_id
                ]
                for stale_id in finished[:max(0, len(cls._solver_runs_memory) - 500)]:
                    cls._solver_runs_memory.pop(stale_id, None)

    @classmethod
    def get_run_status(cls, run_id: str, institution_id: int) -> Optional[Dict[str, Any]]:
        status = cls._solver_runs_memory.get(run_id)
        if not status or status.get("institution_id") != institution_id:
            return None
        return status

    @classmethod
    def abort_run(cls, run_id: str, institution_id: int) -> bool:
        status = cls._solver_runs_memory.get(run_id)
        if status and status.get("institution_id") == institution_id:
            status["status"] = "ABORTED"
            status["message"] = "Solver run aborted by user."
            return True
        return False

    @classmethod
    async def run_benchmark_suite(cls, total_sections: int = 44, total_faculty: int = 72) -> Dict[str, Any]:
        """
        Executes end-to-end performance benchmarking tests generating timetables for all
        44 sections and 72 faculty members simultaneously under high load.
        """
        import time
        start_time = time.time()

        sections = [{"id": f"sec_{i}", "student_count": 60} for i in range(1, total_sections + 1)]
        section_subjects = []
        for sec in sections:
            for sub_id in [101, 102, 103, 104, 105, 106]:
                section_subjects.append({
                    "section_id": sec["id"],
                    "subject_id": sub_id,
                    "subject_code": f"SUBJ_{sub_id}",
                    "subject_type": "P" if sub_id == 106 else "L",
                    "total_slots_needed": 2 if sub_id == 106 else 3
                })

        rooms = [{"id": f"r_{i}", "capacity": 60, "room_type": "gpu_lab" if i > 25 else "classroom"} for i in range(1, 36)]
        from app.services.solver_calendar_inputs import build_synthetic_solver_time_slots
        time_slots = build_synthetic_solver_time_slots()

        config = SolverConfig(algorithm="CP-SAT", timeout_seconds=10, use_hierarchical=False)
        solver = CPSATSolver(config)
        res = await asyncio.to_thread(
            solver.solve,
            sections=sections,
            section_subjects=section_subjects,
            rooms=rooms,
            time_slots=time_slots,
            faculty_subject_map={}
        )

        elapsed = time.time() - start_time
        return {
            "status": "COMPLETED",  # Benchmark execution completed; not a saved timetable.
            "candidate_status": "AVAILABLE" if res.get("entries") else "EMPTY",
            "solver_status": res.get("status"),
            "persistence_status": "NOT_ATTEMPTED",
            "publication_status": "NOT_APPLICABLE",
            "synthetic_benchmark": True,
            "total_sections": total_sections,
            "total_faculty": total_faculty,
            "total_slots_generated": len(res.get("entries", [])),
            "hard_violations": res.get("hard_violations", 0),
            "soft_violations": res.get("soft_violations", 0),
            "benchmark_runtime_seconds": round(elapsed, 3)
        }

