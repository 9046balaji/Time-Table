import logging
import re
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from sqlalchemy.orm import selectinload
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.section import Section
from app.models.faculty import Faculty
from app.models.time_slot import TimeSlot
from app.core.redis_cache import RedisCacheManager
from app.core.datetime_utils import format_indian_12h

logger = logging.getLogger(__name__)


class TimetableService:
    @staticmethod
    def count_occupied_periods(entries: List[Dict[str, Any]], *, period_rows: bool = False) -> int:
        """Count session durations or explicit period projections, as specified by caller.

        Persisted timetable rows already represent a single occupied period;
        their span field describes the originating session.  Duplicate times
        count as one occupied period, not additional time available in a day.
        """
        if period_rows:
            coordinates = set()
            for entry in entries:
                day = str(entry.get("day") or "").strip().upper()
                period = entry.get("period")
                if not day or isinstance(period, bool):
                    raise ValueError("Period rows require an explicit day and period")
                try:
                    period = int(period)
                except (TypeError, ValueError) as exc:
                    raise ValueError("Period rows require an explicit day and period") from exc
                if period <= 0:
                    raise ValueError("Period rows require a positive period")
                coordinates.add((day, period))
            return len(coordinates)
        return sum(
            max(1, int(entry.get("span_periods") or entry.get("spanPeriods") or 1))
            for entry in entries
        )

    @staticmethod
    async def _resolve_version_id(
        db: Optional[AsyncSession], version_id: Any = None, institution_id: Optional[int] = None
    ) -> Optional[int]:
        """Resolves version parameter (e.g. 77, '77', 'V14', None) to the exact DB primary key ID with entries."""
        if db is None:
            return None
        try:
            from app.core.tenant_context import current_institution_id
            tenant_id = institution_id or db.info.get("institution_id") or current_institution_id()
            v_id_int = int(version_id) if (version_id is not None and str(version_id).isdigit()) else None

            # 1. If explicit primary key ID passed, verify if it exists
            if v_id_int is not None and v_id_int > 0:
                exact_stmt = (
                    select(TimetableVersion.id, func.count(TimetableEntry.id))
                    .outerjoin(TimetableEntry, TimetableVersion.id == TimetableEntry.timetable_version_id)
                    .where(TimetableVersion.id == v_id_int)
                )
                if tenant_id is not None:
                    exact_stmt = exact_stmt.where(TimetableVersion.institution_id == tenant_id)
                exact_res = await db.execute(exact_stmt.group_by(TimetableVersion.id))
                exact_row = exact_res.first()
                if exact_row:
                    return exact_row[0]
                # A numeric version ID is an exact object reference. Under an
                # authenticated tenant scope, an absent ID may be foreign or
                # deleted; never remap it to a label/current-version fallback.
                if tenant_id is not None:
                    return None

            # 2. Match by version_label (e.g. "V14", "V5") ordered by is_current desc, id desc
            if version_id:
                labels = [str(version_id)]
                if v_id_int is not None:
                    labels.append(f"V{v_id_int}")
                label_stmt = (
                    select(TimetableVersion.id)
                    .outerjoin(TimetableEntry, TimetableVersion.id == TimetableEntry.timetable_version_id)
                    .where(TimetableVersion.version_label.in_(labels))
                )
                if tenant_id is not None:
                    label_stmt = label_stmt.where(TimetableVersion.institution_id == tenant_id)
                lbl_res = await db.execute(
                    label_stmt.group_by(TimetableVersion.id)
                    .order_by(TimetableVersion.is_current.desc(), func.count(TimetableEntry.id).desc(), TimetableVersion.id.desc())
                    .limit(1)
                )
                lbl_id = lbl_res.scalar_one_or_none()
                if lbl_id is not None:
                    return lbl_id

            # 3. Fallback to active/current version first, then version with most entries
            cur_stmt = (
                select(TimetableVersion.id)
                .outerjoin(TimetableEntry, TimetableVersion.id == TimetableEntry.timetable_version_id)
            )
            if tenant_id is not None:
                cur_stmt = cur_stmt.where(TimetableVersion.institution_id == tenant_id)
            cur_stmt = cur_stmt.group_by(TimetableVersion.id).order_by(
                TimetableVersion.is_current.desc(), func.count(TimetableEntry.id).desc(), TimetableVersion.id.desc()
            ).limit(1)
            res_cur = await db.execute(cur_stmt)
            best_id = res_cur.scalar_one_or_none()
            if best_id is not None:
                return best_id
            if tenant_id is not None:
                return None
            return v_id_int or 46
        except Exception as ex:
            logger.exception("Error in _resolve_version_id for %s: %s", version_id, ex)
            try:
                from app.core.tenant_context import current_institution_id
                if institution_id or db.info.get("institution_id") or current_institution_id():
                    return None
            except Exception:
                pass
            return int(version_id) if (version_id is not None and str(version_id).isdigit()) else 46

    @staticmethod
    async def get_version_timetable(
        db: Optional[AsyncSession],
        version_id: Optional[int] = None,
        section_name: Optional[str] = None,
        bypass_cache: bool = False
    ) -> Dict[str, Any]:
        """Fetch timetable entries from DB asynchronously with high-performance selectinload eager loading and Redis L1 caching."""
        from app.core.tenant_context import current_institution_id
        tenant_id = (db.info.get("institution_id") if db is not None else None) or current_institution_id()
        actual_v_id = await TimetableService._resolve_version_id(db, version_id, institution_id=tenant_id) if db else version_id
        if db is not None and actual_v_id is None:
            dialect_name = getattr(getattr(getattr(db, "bind", None), "dialect", None), "name", None)
            if dialect_name == "sqlite" and tenant_id is None:
                # SQLite is the explicit offline/test mode for seed-backed
                # timetables. Preserve its historical seed fallback when no
                # DB version exists; production tenant databases remain
                # fail-closed and never fall back across missing/RLS-hidden IDs.
                actual_v_id = version_id if version_id is not None else None
            else:
                return {
                    "version_id": None,
                    "count": 0,
                    "entries": [],
                    "slots": [],
                    "canonical_sessions": None,
                    "session_contract_status": "UNAVAILABLE_LEGACY",
                    "session_contract_snapshot": None,
                }
        target_vid = actual_v_id or version_id or 5

        def cache_is_safe(payload: Optional[Dict[str, Any]]) -> bool:
            if payload is None:
                return False
            if tenant_id is None:
                return payload.get("session_contract_snapshot") is None and payload.get("roomless_class_placement_snapshot") is None
            if payload.get("institution_id") != tenant_id or "academic_year_id" not in payload:
                return False
            if payload.get("session_contract_snapshot") is not None:
                return payload.get("session_contract_status") == "VERIFIED" and payload.get("canonical_sessions") is not None
            if payload.get("roomless_class_placement_snapshot") is not None:
                return payload.get("class_placement_contract_status") == "VERIFIED_ROOMLESS_CLASS_ONLY"
            return True

        is_all_sections = not section_name or section_name.strip().upper() == "ALL"
        if not bypass_cache:
            if is_all_sections:
                cached_data = await RedisCacheManager.get_version_timetable(target_vid)
                if cache_is_safe(cached_data) and cached_data is not None:
                    return cached_data
            elif section_name:
                # Check L1 section cache
                sec_cached = await RedisCacheManager.get_section_timetable(target_vid, section_name)
                if cache_is_safe(sec_cached) and sec_cached is not None:
                    return sec_cached

                # Check if full version is cached; slice directly in memory (0.1ms)
                full_cached = await RedisCacheManager.get_version_timetable(target_vid)
                full_cache_safe = cache_is_safe(full_cached)
                if full_cache_safe and full_cached and full_cached.get("entries"):
                    target_norm = section_name.strip().replace(" ", "").replace("-", "").upper()
                    sliced = [
                        e for e in full_cached["entries"]
                        if str(e.get("section", "")).replace(" ", "").replace("-", "").upper() == target_norm
                        or str(e.get("section_id", "")) == section_name.strip()
                    ]
                    if sliced:
                        canonical_sessions = full_cached.get("canonical_sessions")
                        snapshot = full_cached.get("session_contract_snapshot")
                        if canonical_sessions is not None and snapshot is not None:
                            from app.services.session_compatibility_bridge import SessionContractSnapshot
                            typed_snapshot = SessionContractSnapshot.model_validate(snapshot)
                            try:
                                section_id = int(section_name)
                            except (TypeError, ValueError):
                                section_id = None
                            target_norm = section_name.strip().replace(" ", "").replace("-", "").upper()
                            labels = {item.section_id: item.section_name for item in typed_snapshot.entity_bindings.sections}
                            canonical_sessions = [session for session in canonical_sessions if (
                                not session.get("participating_section_ids")
                                or section_id in session.get("participating_section_ids", [])
                                or any(labels.get(int(sid), "").replace(" ", "").replace("-", "").upper() == target_norm
                                       for sid in session.get("participating_section_ids", []))
                            )]
                        ret = {
                            "version_id": target_vid,
                            "count": len(sliced),
                            "entries": sliced,
                            "slots": sliced,
                            "institution_id": full_cached.get("institution_id"),
                            "canonical_sessions": canonical_sessions,
                            "session_contract_status": full_cached.get("session_contract_status", "UNAVAILABLE_LEGACY"),
                            "session_contract_snapshot": None,
                        }
                        roomless_snapshot = full_cached.get("roomless_class_placement_snapshot")
                        if roomless_snapshot is not None:
                            target_ids = {int(e.get("section_id")) for e in sliced if e.get("section_id") is not None}
                            from app.services.roomless_class_placement_contract import slice_roomless_class_placement_snapshot
                            ret["roomless_class_placement_snapshot"] = slice_roomless_class_placement_snapshot(
                                roomless_snapshot, target_ids
                            )
                            ret["class_placement_contract_status"] = full_cached.get("class_placement_contract_status")
                        await RedisCacheManager.set_section_timetable(target_vid, section_name, ret)
                        return ret

        result = []
        v_obj = None
        section_timestamps: Dict[str, str] = {}
        if db is not None and actual_v_id is not None:
            try:
                version_stmt = select(TimetableVersion).where(TimetableVersion.id == actual_v_id)
                if tenant_id is not None:
                    version_stmt = version_stmt.where(TimetableVersion.institution_id == tenant_id)
                v_res = await db.execute(version_stmt)
                v_obj = v_res.scalar_one_or_none()

                stmt = select(TimetableEntry)\
                    .options(
                        selectinload(TimetableEntry.section),
                        selectinload(TimetableEntry.time_slot),
                        selectinload(TimetableEntry.room),
                        selectinload(TimetableEntry.subject),
                        selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty)
                    )\
                    .where(TimetableEntry.timetable_version_id == actual_v_id)
                if tenant_id is not None:
                    stmt = stmt.where(TimetableEntry.institution_id == tenant_id)

                res = await db.execute(stmt)
                entries = res.scalars().all()

                faculty_names_by_id: Dict[int, str] = {}
                needed_ids = {
                    fid
                    for e in entries
                    for fid in (e.faculty_ids if isinstance(e.faculty_ids, list) else [])
                }
                if needed_ids:
                    faculty_stmt = select(Faculty).where(Faculty.id.in_(needed_ids))
                    if tenant_id is not None:
                        faculty_stmt = faculty_stmt.where(Faculty.institution_id == tenant_id)
                    fac_res = await db.execute(faculty_stmt)
                    faculty_names_by_id = {f.id: f.name for f in fac_res.scalars().all()}

                for e in entries:
                    if not e.section or not e.section.name:
                        raise ValueError(f"Timetable entry {e.id} is missing its linked section record.")
                    if not e.time_slot or not e.time_slot.day or e.time_slot.period is None:
                        raise ValueError(f"Timetable entry {e.id} is missing its linked time_slot record.")
                    sec_name = e.section.name
                    day_val = e.time_slot.day
                    period_val = e.time_slot.period
                    room_val = e.room.code if e.room else (e.raw_room_text or "")
                    
                    fac_names = [fa.faculty.name for fa in e.faculty_assignments if fa.faculty]
                    if not fac_names and e.faculty_ids:
                        fac_ids = e.faculty_ids if isinstance(e.faculty_ids, list) else []
                        fac_names = [faculty_names_by_id[fid] for fid in fac_ids if fid in faculty_names_by_id]

                    c_ist = format_indian_12h(getattr(e, "created_at", None))
                    if c_ist and sec_name not in section_timestamps:
                        section_timestamps[sec_name] = c_ist

                    raw_txt = (e.raw_subject_text or "").strip()
                    if raw_txt and any(raw_txt.endswith(sfx) for sfx in ("(P)", "(T)", "(T&P)", "(L)")):
                        subj_code = raw_txt
                    elif (e.entry_type == "P" or getattr(e.subject, "is_lab", False)) and raw_txt:
                        subj_code = raw_txt if raw_txt.endswith("(P)") else f"{raw_txt}(P)"
                    else:
                        if not e.subject and not raw_txt:
                            raise ValueError(f"Timetable entry {e.id} is missing both subject relation and raw_subject_text.")
                        subj_code = e.subject.code if e.subject else raw_txt
                    subj_name = (getattr(e.subject, "full_name", None) or getattr(e.subject, "name", None)) if e.subject else subj_code
                    canonical_subj_code = (getattr(e.subject, "code", None) or subj_code) if e.subject else subj_code
                    start_time_val = e.time_slot.start_time.strftime("%H:%M:%S") if getattr(e.time_slot, "start_time", None) else ""
                    end_time_val = e.time_slot.end_time.strftime("%H:%M:%S") if getattr(e.time_slot, "end_time", None) else ""
                    primary_fac = fac_names[0] if fac_names else ""

                    result.append({
                        "id": e.id,
                        "institution_id": e.institution_id,
                        "section_id": e.section_id,
                        "slot_shift_code": e.time_slot.shift_code,
                        "slot_academic_year_id": e.time_slot.academic_year_id,
                        "subject_id": e.subject_id,
                        "room_id": e.room_id,
                        "time_slot_id": e.time_slot_id,
                        "section": sec_name,
                        "day": day_val,
                        "period": period_val,
                        "start_time": start_time_val,
                        "end_time": end_time_val,
                        "subject": subj_name or subj_code,
                        "subjectCode": subj_code,
                        "subject_code": canonical_subj_code,
                        "canonical_subject_code": canonical_subj_code,
                        "subjectName": subj_name or subj_code,
                        "subject_name": subj_name or subj_code,
                        "room": room_val,
                        "roomCode": room_val,
                        "room_type": getattr(e.room, "room_type", None) if e.room else None,
                        "faculty": fac_names,
                        "facultyNames": fac_names,
                        "facultyName": primary_fac,
                        "faculty_ids": e.faculty_ids if isinstance(e.faculty_ids, list) else ([e.faculty_ids] if e.faculty_ids else []),
                        # Repair candidates must carry the exact OCC token from
                        # the snapshot they were derived from. Without it a
                        # later write could overwrite a concurrent edit.
                        "version_token": e.version_token,
                        "entry_type": e.entry_type or "L",
                        "span_periods": e.span_periods or 1,
                        "is_global_sync": bool(e.is_global_sync),
                        "created_at_ist": c_ist
                    })
            except ValueError:
                raise
            except Exception as ex:
                logger.exception("get_version_timetable DB read failed for version %s: %s", target_vid, ex)

        # Seed schedules are an explicit offline-only convenience. A tenant
        # database session returning no visible rows must stay empty, including
        # when the database is unavailable or the requested version is hidden.
        allow_seed_fallback = db is None or getattr(getattr(getattr(db, "bind", None), "dialect", None), "name", None) == "sqlite"
        if not result and allow_seed_fallback:
            from app.core.seed_cache import get_seed_data
            seed = get_seed_data()
            result = list(seed.get("entries", []))

        from app.core.datetime_utils import format_institution_12h
        inst_timezone = "UTC"
        if db is not None and tenant_id is not None:
            try:
                from app.models.institution import Institution
                tz_res = await db.execute(
                    select(Institution.timezone).where(Institution.id == tenant_id)
                )
                tz_val = tz_res.scalar_one_or_none()
                if tz_val and str(tz_val).strip():
                    inst_timezone = str(tz_val).strip()
            except Exception:
                inst_timezone = "UTC"
        created_at_ist = format_indian_12h(getattr(v_obj, "created_at", None)) if v_obj else None
        updated_at_ist = format_indian_12h(getattr(v_obj, "updated_at", None)) if v_obj else None
        created_at_local = format_institution_12h(getattr(v_obj, "created_at", None), inst_timezone, include_tz=True) if v_obj else None
        updated_at_local = format_institution_12h(getattr(v_obj, "updated_at", None), inst_timezone, include_tz=True) if v_obj else None
        version_label = getattr(v_obj, "version_label", f"V{target_vid}")
        session_snapshot = getattr(v_obj, "session_contract_snapshot", None) if v_obj else None
        canonical_sessions = None
        session_contract_status = "UNAVAILABLE_LEGACY"
        if session_snapshot is not None:
            if tenant_id is None:
                raise ValueError("Reading a canonical session snapshot requires an authenticated tenant scope")
            from app.services.session_compatibility_bridge import (
                SessionContractSnapshot,
                restore_sessions_from_legacy_read,
            )
            restored = restore_sessions_from_legacy_read(session_snapshot, result)
            canonical_sessions = [item.model_dump(mode="json") for item in restored]
            session_contract_status = "VERIFIED"

        roomless_placement_snapshot = None
        class_placement_contract_status = "UNAVAILABLE"
        config_snapshot = getattr(v_obj, "constraint_config_snapshot", None) if v_obj else None
        if isinstance(config_snapshot, dict) and config_snapshot.get("provisional_class_coverage") is True:
            raw_roomless_snapshot = config_snapshot.get("roomless_class_placement_snapshot_v1")
            if raw_roomless_snapshot is None:
                raise ValueError("Provisional class-coverage version is missing its roomless placement snapshot")
            else:
                from app.services.roomless_class_placement_contract import verify_roomless_class_placement_snapshot
                roomless_placement_snapshot = verify_roomless_class_placement_snapshot(raw_roomless_snapshot, result)
                class_placement_contract_status = "VERIFIED_ROOMLESS_CLASS_ONLY"

        # Always warm full version cache in Redis so all sections & faculty views are primed
        hard_violations = 0
        if result:
            full_ret = {
                "institution_id": tenant_id,
                "version_id": target_vid,
                "version_label": version_label,
                "academic_year_id": getattr(v_obj, "academic_year_id", None),
                "institution_timezone": inst_timezone,
                "created_at_ist": created_at_ist,
                "updated_at_ist": updated_at_ist,
                "created_at_local": created_at_local,
                "updated_at_local": updated_at_local,
                "section_timestamps": section_timestamps,
                "hard_violations": hard_violations,
                "count": len(result),
                "entries": result,
                "slots": result,
                "canonical_sessions": canonical_sessions,
                "session_contract_status": session_contract_status,
                "session_contract_snapshot": session_snapshot,
                "roomless_class_placement_snapshot": roomless_placement_snapshot,
                "class_placement_contract_status": class_placement_contract_status,
            }
            await RedisCacheManager.set_version_timetable(target_vid, full_ret)

        # If a specific section was requested, filter from the loaded entries
        sliced_result = result
        if not is_all_sections and section_name:
            target_norm = section_name.strip().replace(" ", "").replace("-", "").upper()
            sliced_result = [
                e for e in result
                if str(e.get("section", "")).replace(" ", "").replace("-", "").upper() == target_norm
                or str(e.get("section_id", "")) == section_name.strip()
            ]

        sliced_sessions = canonical_sessions
        if canonical_sessions is not None and not is_all_sections and section_name:
            try:
                target_section_id = int(section_name)
            except (TypeError, ValueError):
                target_section_id = None
            target_norm = section_name.strip().replace(" ", "").replace("-", "").upper()
            from app.services.session_compatibility_bridge import SessionContractSnapshot
            session_sections = {
                binding.section_id: binding.section_name
                for binding in SessionContractSnapshot.model_validate(session_snapshot).entity_bindings.sections
            }
            sliced_sessions = [
                session for session in canonical_sessions
                if not session.get("participating_section_ids")
                or target_section_id in session.get("participating_section_ids", [])
                or any(
                    session_sections.get(section_id, "").replace(" ", "").replace("-", "").upper() == target_norm
                    for section_id in session.get("participating_section_ids", [])
                )
            ]

        sliced_roomless_snapshot = roomless_placement_snapshot
        if roomless_placement_snapshot is not None and not is_all_sections and section_name:
            try:
                target_section_id = int(section_name)
            except (TypeError, ValueError):
                target_section_id = None
            target_norm = section_name.strip().replace(" ", "").replace("-", "").upper()
            target_ids = {e.get("section_id") for e in sliced_result if e.get("section_id") is not None}
            if target_section_id is not None:
                target_ids.add(target_section_id)
            from app.services.roomless_class_placement_contract import slice_roomless_class_placement_snapshot
            sliced_roomless_snapshot = slice_roomless_class_placement_snapshot(roomless_placement_snapshot, target_ids)

        ret = {
            "institution_id": tenant_id,
            "version_id": target_vid,
            "version_label": version_label,
            "academic_year_id": getattr(v_obj, "academic_year_id", None),
            "institution_timezone": inst_timezone,
            "created_at_ist": created_at_ist,
            "updated_at_ist": updated_at_ist,
            "created_at_local": created_at_local,
            "updated_at_local": updated_at_local,
            "section_timestamps": section_timestamps,
            "hard_violations": hard_violations,
            "count": len(sliced_result),
            "entries": sliced_result,
            "slots": sliced_result,
            "canonical_sessions": sliced_sessions,
            "session_contract_status": session_contract_status,
            "session_contract_snapshot": session_snapshot if is_all_sections else None,
            "roomless_class_placement_snapshot": sliced_roomless_snapshot,
            "class_placement_contract_status": class_placement_contract_status,
        }
        if section_name and section_name.upper() != "ALL":
            await RedisCacheManager.set_section_timetable(target_vid, section_name, ret)
        return ret

    @staticmethod
    async def get_faculty_timetable(
        db: Optional[AsyncSession],
        faculty_id: Optional[int] = None,
        faculty_name: Optional[str] = None,
        version_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """Fetch weekly teaching schedule specifically for a single faculty member."""
        from app.core.tenant_context import current_institution_id

        tenant_id = (
            (db.info.get("institution_id") if db is not None else None)
            or current_institution_id()
        )
        actual_v_id = (
            await TimetableService._resolve_version_id(
                db, version_id, institution_id=tenant_id
            )
            if db
            else version_id
        )
        dialect_name = getattr(
            getattr(getattr(db, "bind", None), "dialect", None), "name", None
        ) if db is not None else None

        def empty_result() -> Dict[str, Any]:
            return {
                "faculty_id": faculty_id,
                "faculty_name": faculty_name or None,
                "designation": None,
                "max_hours_per_week": None,
                "assigned_hours": 0,
                "count": 0,
                "entries": [],
                "slots": [],
            }

        # An explicit ID that is absent from the active tenant is a failed
        # object reference. Never fall back to that raw ID for a global Redis
        # read; the cache is shared across tenants.
        if db is not None and actual_v_id is None and tenant_id is not None:
            return empty_result()
        if db is not None and tenant_id is None and dialect_name != "sqlite":
            # A production database read without an authenticated tenant is
            # never permitted to use the unscoped legacy fallback.
            return empty_result()
        target_vid = actual_v_id if actual_v_id is not None else (version_id or 5)

        result = []
        target_name = faculty_name or ""
        fac_obj = None

        def normalize_name(name: str) -> str:
            if not name:
                return ''
            n = re.sub(r'^(Dr|Prof|Mr|Ms|Mrs|Smt|Sri|DR|PROF|MR|MS|MRS|SMT|SRI)\.?\s*', '', name, flags=re.IGNORECASE).strip()
            n = re.sub(r'[\.\s\-_,()]+', ' ', n).strip().lower()
            return n

        def is_fac_match(t_name: str, r_fac: str) -> bool:
            if not t_name or not r_fac:
                return False
            t_clean = normalize_name(t_name)
            r_clean = normalize_name(r_fac)
            if not t_clean or not r_clean:
                return False
            if t_clean == r_clean or t_clean in r_clean or r_clean in t_clean:
                return True
            t_toks = set(t_clean.split())
            r_toks = set(r_clean.split())
            if t_toks and (t_toks.issubset(r_toks) or r_toks.issubset(t_toks)):
                return True
            common = t_toks.intersection(r_toks)
            long_common = [c for c in common if len(c) >= 3]
            if len(long_common) >= 1 and (len(long_common) >= len(t_toks) - 1 or len(long_common) >= len(r_toks) - 1):
                return True
            return False

        # Resolve faculty object & name from DB if needed
        if db is not None:
            try:
                if faculty_id and not target_name:
                    faculty_stmt = select(Faculty).where(Faculty.id == faculty_id)
                    if tenant_id is not None:
                        faculty_stmt = faculty_stmt.where(Faculty.institution_id == tenant_id)
                    fac_res = await db.execute(faculty_stmt)
                    fac_obj = fac_res.scalar_one_or_none()
                    if fac_obj:
                        target_name = fac_obj.name
                    elif tenant_id is not None:
                        # A tenant cannot resolve another tenant's faculty ID.
                        # Do not use that ID to filter shared cache contents.
                        return empty_result()
                elif target_name and not faculty_id:
                    faculty_stmt = select(Faculty).where(Faculty.name.ilike(f"%{target_name}%"))
                    if tenant_id is not None:
                        faculty_stmt = faculty_stmt.where(Faculty.institution_id == tenant_id)
                    fac_res = await db.execute(faculty_stmt)
                    fac_obj = fac_res.scalars().first()
                    if fac_obj:
                        faculty_id = fac_obj.id
            except Exception:
                pass

        # 1. Fast L1 Cache check: Slice from full cached version if available
        full_cached = await RedisCacheManager.get_version_timetable(target_vid)
        if db is not None and tenant_id is not None and full_cached is not None:
            cached_version_id = full_cached.get("version_id")
            cache_matches_scope = (
                full_cached.get("institution_id") == tenant_id
                and cached_version_id is not None
                and str(cached_version_id) == str(target_vid)
            )
            if not cache_matches_scope:
                full_cached = None
        if full_cached and full_cached.get("entries"):
            for e in full_cached["entries"]:
                e_fids = e.get("faculty_ids") or []
                match_id = bool(faculty_id and (faculty_id in e_fids or str(faculty_id) in [str(x) for x in e_fids]))
                fac_names = e.get("faculty") or []
                if isinstance(fac_names, str):
                    fac_names = [fac_names]
                match_name = bool(target_name and (
                    any(is_fac_match(target_name, fn) for fn in fac_names) or
                    is_fac_match(target_name, e.get("raw_subject_text", "")) or
                    is_fac_match(target_name, e.get("subject", ""))
                ))
                if match_id or match_name:
                    result.append(e)

            if result:
                max_hours = fac_obj.max_hours_per_week if fac_obj else None
                return {
                    "faculty_id": faculty_id,
                    "faculty_name": target_name or (fac_obj.name if fac_obj else None),
                    "designation": fac_obj.designation if fac_obj else None,
                    "max_hours_per_week": max_hours,
                    "assigned_hours": TimetableService.count_occupied_periods(result, period_rows=True),
                    "count": len(result),
                    "entries": result,
                    "slots": result
                }

        # 2. Query DB directly with selectinload
        if db is not None and target_vid is not None:
            try:
                stmt = select(TimetableEntry)\
                    .options(
                        selectinload(TimetableEntry.section),
                        selectinload(TimetableEntry.time_slot),
                        selectinload(TimetableEntry.room),
                        selectinload(TimetableEntry.subject),
                        selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty)
                    )\
                    .where(TimetableEntry.timetable_version_id == target_vid)
                if tenant_id is not None:
                    stmt = stmt.where(TimetableEntry.institution_id == tenant_id)

                res = await db.execute(stmt)
                entries = res.scalars().all()

                needed_ids = {
                    fid
                    for e in entries
                    for fid in (e.faculty_ids if isinstance(e.faculty_ids, list) else [])
                }
                faculty_names_by_id: Dict[int, str] = {}
                if needed_ids:
                    faculty_stmt = select(Faculty).where(Faculty.id.in_(needed_ids))
                    if tenant_id is not None:
                        faculty_stmt = faculty_stmt.where(Faculty.institution_id == tenant_id)
                    fac_res2 = await db.execute(faculty_stmt)
                    faculty_names_by_id = {f.id: f.name for f in fac_res2.scalars().all()}

                for e in entries:
                    fac_names = [
                        fa.faculty.name
                        for fa in e.faculty_assignments
                        if fa.faculty
                        and (tenant_id is None or fa.faculty.institution_id == tenant_id)
                    ]
                    e_fids = e.faculty_ids if isinstance(e.faculty_ids, list) else ([e.faculty_ids] if e.faculty_ids else [])
                    if not fac_names and e_fids:
                        fac_names = [faculty_names_by_id[fid] for fid in e_fids if fid in faculty_names_by_id]

                    match_id = bool(faculty_id and (faculty_id in e_fids or str(faculty_id) in [str(x) for x in e_fids]))
                    match_assign = any(fa.faculty_id == faculty_id for fa in e.faculty_assignments) if faculty_id else False
                    match_name = bool(target_name and (
                        any(is_fac_match(target_name, fn) for fn in fac_names) or
                        is_fac_match(target_name, e.raw_subject_text or "")
                    ))

                    if match_id or match_assign or match_name:
                        if e.section is None:
                            raise ValueError(f"Timetable entry {e.id} is missing its linked section record.")
                        if e.time_slot is None:
                            raise ValueError(f"Timetable entry {e.id} is missing its linked time_slot record.")
                        raw_subj_txt = (e.raw_subject_text or "").strip()
                        if not e.subject and not raw_subj_txt:
                            raise ValueError(f"Timetable entry {e.id} is missing both subject relation and raw_subject_text.")
                        subj_code = e.subject.code if e.subject else raw_subj_txt
                        subj_name = (getattr(e.subject, "full_name", None) or getattr(e.subject, "name", None)) if e.subject else subj_code
                        room_val = e.room.code if e.room else (e.raw_room_text or "")
                        primary_fac = fac_names[0] if fac_names else (target_name or "")
                        sec_name = e.section.name
                        c_ist = format_indian_12h(getattr(e, "created_at", None))

                        result.append({
                            "id": e.id,
                            "section": sec_name,
                            "day": e.time_slot.day,
                            "period": e.time_slot.period,
                            "subject": subj_code,
                            "subjectCode": subj_code,
                            "subjectName": subj_name or subj_code,
                            "room": room_val,
                            "roomCode": room_val,
                            "faculty": fac_names or ([target_name] if target_name else []),
                            "facultyNames": fac_names or ([target_name] if target_name else []),
                            "facultyName": primary_fac,
                            "faculty_ids": e_fids,
                            "entry_type": e.entry_type or "L",
                            "span_periods": e.span_periods or 1,
                            "created_at_ist": c_ist
                        })
            except ValueError:
                raise
            except Exception as ex:
                logger.exception("get_faculty_timetable DB read failed for faculty %s: %s", faculty_id or target_name, ex)

        # Seed schedules are available only to callers that explicitly opt
        # into offline mode by omitting the DB session.
        allow_seed_fallback = db is None or getattr(getattr(getattr(db, "bind", None), "dialect", None), "name", None) == "sqlite"
        using_seed_rows = False
        if not result and allow_seed_fallback:
            using_seed_rows = True
            from app.core.seed_cache import get_seed_data
            seed = get_seed_data()
            if not target_name and faculty_id:
                facs = seed.get("faculty", [])
                if facs and faculty_id <= len(facs):
                    target_name = facs[faculty_id - 1].get("name", "")

            for e in seed.get("entries", []):
                fac_list = e.get("faculty") or e.get("faculty_candidates") or []
                if isinstance(fac_list, str):
                    fac_list = [fac_list]
                if target_name and any(is_fac_match(target_name, str(f)) for f in fac_list):
                    result.append(e)

        max_hours = fac_obj.max_hours_per_week if fac_obj else None
        assigned_hours = TimetableService.count_occupied_periods(result, period_rows=not using_seed_rows)

        return {
            "faculty_id": faculty_id,
            "faculty_name": target_name or (fac_obj.name if fac_obj else None),
            "designation": fac_obj.designation if fac_obj else None,
            "max_hours_per_week": max_hours,
            "assigned_hours": assigned_hours,
            "count": len(result),
            "entries": result,
            "slots": result
        }

    @staticmethod
    async def get_room_timetable(
        db: Any = None,
        room_code: str = "",
        version_id: Optional[int] = None,
        academic_year_id: Optional[int] = None,
        shift_code: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Fetch weekly occupancy schedule for a specific venue/room code using indexed DB query."""
        norm_code = str(room_code or "").strip().upper()
        if not norm_code:
            raise ValueError("room_code is required for room timetable lookup.")
        all_tt = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        entries = all_tt.get("entries", [])
        accepted_codes = {norm_code}
        if db is not None:
            try:
                from app.models.room import Room
                from app.core.tenant_context import current_institution_id

                tenant_id = db.info.get("institution_id") or current_institution_id()
                if type(tenant_id) is int and tenant_id >= 1:
                    room_result = await db.execute(
                        select(Room).where(
                            func.upper(Room.code) == norm_code,
                            Room.institution_id == tenant_id,
                        )
                    )
                    room = room_result.scalar_one_or_none()
                else:
                    room = None
                if room:
                    accepted_codes.update(str(alias).strip().upper() for alias in (room.aliases or []) if alias)
            except Exception as ex:
                logger.warning("Unable to load room aliases for %s: %s", room_code, ex)

        def is_room_match(target: str, entry_rm: str) -> bool:
            if not target or not entry_rm:
                return False
            t = target.strip().upper()
            r = entry_rm.strip().upper()
            if r in accepted_codes or t == r:
                return True
            clean_t = re.sub(r'[^A-Z0-9]', '', t)
            clean_r = re.sub(r'[^A-Z0-9]', '', r)
            if clean_t and clean_t == clean_r:
                return True
            # Match 601 with NB-601
            if clean_t and (clean_t.endswith(clean_r) or clean_r.endswith(clean_t)):
                return True
            return False

        matched = [
            e for e in entries
            if is_room_match(norm_code, str(e.get("room", "") or e.get("roomCode", "")))
        ]
        occupied_periods = TimetableService.count_occupied_periods(matched, period_rows=db is not None)
        total_weekly_slots: Optional[int] = None
        if db is not None:
            try:
                from sqlalchemy import func as sa_func
                from app.core.tenant_context import current_institution_id
                from app.models.time_slot import TimeSlot
                ts_stmt = select(sa_func.count(TimeSlot.id)).where(TimeSlot.is_blocked.is_(False))
                tenant_id = db.info.get("institution_id") or current_institution_id()
                if tenant_id is not None:
                    ts_stmt = ts_stmt.where(TimeSlot.institution_id == tenant_id)
                if academic_year_id is not None:
                    ts_stmt = ts_stmt.where(TimeSlot.academic_year_id == academic_year_id)
                if shift_code and str(shift_code).strip():
                    ts_stmt = ts_stmt.where(TimeSlot.shift_code == str(shift_code).strip().upper())
                counted = (await db.execute(ts_stmt)).scalar()
                if counted is not None and int(counted) > 0:
                    total_weekly_slots = int(counted)
            except Exception as _ex:
                logger.warning("Unable to compute dynamic room slot count for %s: %s", room_code, _ex)
                total_weekly_slots = None
        return {
            "room_code": room_code,
            "occupied_slots": occupied_periods,
            "session_count": len(matched),
            "total_weekly_slots": total_weekly_slots,
            "utilization_pct": round((occupied_periods / float(total_weekly_slots)) * 100, 1) if total_weekly_slots else None,
            "entries": matched,
            "slots": matched
        }

    @staticmethod
    async def update_entry_slot(
        db: AsyncSession,
        entry_id: int,
        new_time_slot_id: int,
        new_room_id: Optional[int] = None
    ) -> Optional[TimetableEntry]:
        """Update a specific entry slot assignment asynchronously with pessimistic row locking and transactional conflict validation."""
        # Resolve the version first, then acquire the same lock used by publish
        # before taking the entry row lock or mutating output. Recheck after the
        # row lock so a concurrent move cannot leave us holding the wrong lock.
        version_res = await db.execute(
            select(TimetableEntry.institution_id, TimetableEntry.timetable_version_id)
            .where(TimetableEntry.id == entry_id)
        )
        version_binding = version_res.one_or_none()
        if version_binding is None:
            return None
        bound_institution_id, bound_version_id = map(int, version_binding)
        from app.services.timetable_output_integrity import lock_timetable_output_version
        await lock_timetable_output_version(
            db,
            institution_id=bound_institution_id,
            version_id=bound_version_id,
        )

        stmt = select(TimetableEntry).where(TimetableEntry.id == entry_id).with_for_update()
        res = await db.execute(stmt)
        entry = res.scalar_one_or_none()
        if not entry:
            return None
        if (
            int(entry.institution_id) != bound_institution_id
            or int(entry.timetable_version_id) != bound_version_id
        ):
            await db.rollback()
            raise ValueError("Timetable entry moved to another version while acquiring the output lock; retry the edit.")

        from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
        await assert_legacy_mutation_supported(db, int(entry.timetable_version_id))

        orig_slot = entry.time_slot_id
        orig_room = entry.room_id

        entry.time_slot_id = new_time_slot_id
        if new_room_id:
            entry.room_id = new_room_id

        # Ensure the proposed move is visible to validation queries when autoflush=False.
        await db.flush()

        # Validate with ConflictChecker inside transaction (bypass cache to avoid stale reads)
        all_tt = await TimetableService.get_version_timetable(
            db, version_id=entry.timetable_version_id, section_name="ALL", bypass_cache=True
        )
        from backend.solver.conflict_checker import ConflictChecker
        checker = ConflictChecker()
        report = checker.detect(all_tt.get("entries", []))

        if report.total_hard_violations > 0:
            entry.time_slot_id = orig_slot
            entry.room_id = orig_room
            await db.rollback()
            raise ValueError(f"Manual slot update rejected: Introduces {report.total_hard_violations} hard constraint clash(es).")

        if hasattr(entry, "version_token"):
            entry.version_token = (entry.version_token or 1) + 1

        await db.commit()
        await RedisCacheManager.invalidate_version_cache(
            entry.timetable_version_id,
            institution_id=getattr(entry, "institution_id", None),
        )
        await db.refresh(entry)

        # GAP 11b: Trigger TargetedTimetableNotificationAgent on slot update
        try:
            from app.services.notifications.targeted_notification_agent import (
                TargetedTimetableNotificationAgent,
            )
            slot_rows = (await db.execute(
                select(TimeSlot).where(TimeSlot.id.in_([orig_slot, new_time_slot_id]))
            )).scalars().all()
            slot_by_id = {int(ts.id): ts for ts in slot_rows}
            orig_ts = slot_by_id.get(int(orig_slot)) if orig_slot is not None else None
            new_ts = slot_by_id.get(int(new_time_slot_id)) if new_time_slot_id is not None else None
            sec_label = getattr(entry.section, "name", None) if entry.section else None
            if sec_label and orig_ts is not None and new_ts is not None:
                TargetedTimetableNotificationAgent.spawn_background_task(
                    version_id=entry.timetable_version_id,
                    before_entries=[{
                        "section": sec_label,
                        "day": orig_ts.day,
                        "period": orig_ts.period,
                        "room": str(orig_room or ""),
                    }],
                    after_entries=[{
                        "section": sec_label,
                        "day": new_ts.day,
                        "period": new_ts.period,
                        "room": str(new_room_id or orig_room or ""),
                    }],
                    trigger_source="manual_slot_update",
                    db=db,
                )
        except Exception as _ex:
            logger.warning("Targeted notification spawn skipped: %s", _ex)

        return entry

    @staticmethod
    async def check_data_integrity(db: AsyncSession, version_id: Optional[int] = None) -> Dict[str, Any]:
        """Performs startup data integrity audit resolving raw text fields to database FK relations."""
        if version_id is not None and (type(version_id) is not int or version_id < 1):
            raise ValueError("version_id must be a positive integer")
        version_id = await TimetableService._resolve_version_id(db, version_id)
        if type(version_id) is not int or version_id < 1:
            return {
                "status": "UNAVAILABLE",
                "version_id": None,
                "total_entries": 0,
                "physical_entries_count": 0,
                "room_resolution_pct": None,
                "faculty_resolution_pct": None,
                "missing_room_fk_count": None,
                "missing_faculty_fk_count": None,
            }

        tt_data = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        entries = tt_data.get("entries", [])

        physical_slots = [
            e for e in entries
            if e.get("entry_type") not in ("LIBRARY", "BREAK", "LUNCH", "SL_EL", "CRT")
            and "LIBRARY" not in str(e.get("subject", "")).upper()
        ]
        total_physical = max(len(physical_slots), 1)

        valid_rooms = sum(1 for e in physical_slots if e.get("room"))
        valid_faculty = sum(1 for e in physical_slots if e.get("faculty"))

        room_resolution_pct = min(100.0, round((valid_rooms / total_physical) * 100, 1))
        faculty_resolution_pct = min(100.0, round((valid_faculty / total_physical) * 100, 1))
        is_healthy = room_resolution_pct >= 85.0 and faculty_resolution_pct >= 50.0

        return {
            "status": "HEALTHY" if is_healthy else "WARNING",
            "version_id": version_id,
            "total_entries": len(entries),
            "physical_entries_count": len(physical_slots),
            "room_resolution_pct": room_resolution_pct,
            "faculty_resolution_pct": faculty_resolution_pct,
            "missing_room_fk_count": len(entries) - sum(1 for e in entries if e.get("room")),
            "missing_faculty_fk_count": len(entries) - sum(1 for e in entries if e.get("faculty")),
        }

    @staticmethod
    async def bulk_create_timetable_entries(
        db: AsyncSession,
        entries_data: List[Dict[str, Any]]
    ) -> int:
        """High-performance batch bulk insert using SQLAlchemy insert execution."""
        if not db or not entries_data:
            return 0
        from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
        version_ids = {int(row["timetable_version_id"]) for row in entries_data if row.get("timetable_version_id") is not None}
        if len(version_ids) != 1 or any(row.get("timetable_version_id") is None for row in entries_data):
            raise ValueError("Bulk timetable writes require one explicit target version.")
        await assert_legacy_mutation_supported(db, next(iter(version_ids)))
        from sqlalchemy import insert
        stmt = insert(TimetableEntry).returning(TimetableEntry.id)
        res = await db.execute(stmt, entries_data)
        inserted_ids = list(res.scalars().all())
        faculty_links = []
        for idx, row in enumerate(entries_data):
            fac_id = row.get("faculty_id")
            if fac_id is not None and idx < len(inserted_ids):
                faculty_links.append({
                    "timetable_entry_id": inserted_ids[idx],
                    "faculty_id": int(fac_id),
                    "role": row.get("faculty_role") or "LEAD",
                    "institution_id": row.get("institution_id"),
                })
        if faculty_links:
            await db.execute(insert(TimetableEntryFaculty), faculty_links)
        await db.commit()
        return len(entries_data)
