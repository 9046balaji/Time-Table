import io
from typing import Dict, Any, List, Optional
from reportlab.lib.pagesizes import A4, landscape, portrait  # type: ignore
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak  # type: ignore
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle  # type: ignore
from reportlab.lib import colors  # type: ignore

from parser.excel_parser import ExcelTimetableParser, resolve_version_path
from parser.normalizer import get_subject_full_name


class ExportService:
    @staticmethod
    def _tenant_id(db: Any) -> Optional[int]:
        if db is None:
            return None
        info = getattr(db, "info", {})
        inst_id = info.get("institution_id") if isinstance(info, dict) else None
        if inst_id is None:
            from app.core.tenant_context import current_institution_id
            inst_id = current_institution_id()
        return inst_id if isinstance(inst_id, int) and not isinstance(inst_id, bool) and inst_id >= 1 else None

    @classmethod
    def _scope_tenant(cls, stmt: Any, model: Any, db: Any) -> Any:
        inst_id = cls._tenant_id(db)
        if inst_id is not None and hasattr(model, "institution_id"):
            return stmt.where(model.institution_id == inst_id)
        return stmt

    @staticmethod
    def _version_section_shift_map(rows: Any, section_ids: Any) -> Dict[int, str]:
        """Derive section shifts from the slots saved on a timetable version."""
        expected = {int(section_id) for section_id in section_ids}
        shifts_by_section: Dict[int, set[str]] = {}
        for section_id, raw_shift in rows:
            section_id = int(section_id)
            shift = str(raw_shift or "REGULAR").strip().upper()
            if section_id not in expected or not shift or len(shift) > 20:
                raise ValueError("Version entries contain an invalid section or shift identity")
            shifts_by_section.setdefault(section_id, set()).add(shift)
        conflicting = sorted(section_id for section_id, shifts in shifts_by_section.items() if len(shifts) != 1)
        if conflicting:
            raise ValueError(f"Version entries assign sections to multiple shifts: {conflicting}")
        missing = sorted(expected - set(shifts_by_section))
        if missing:
            raise ValueError(f"Multi-shift export cannot resolve saved shift for sections: {missing}")
        return {section_id: next(iter(shifts)) for section_id, shifts in shifts_by_section.items()}

    @staticmethod
    def _single_shift_export_calendar(snapshot: Any, version_id: int) -> tuple[Any, bool]:
        """Unwrap verified v2 snapshots only when their shift dimension is singular."""
        if not isinstance(snapshot, dict) or snapshot.get("schema_version") != 2:
            return snapshot, False
        from fastapi import HTTPException
        from app.services.wizard_generation_provenance import verify_period_config_snapshot

        if not verify_period_config_snapshot(snapshot):
            raise HTTPException(
                status_code=422,
                detail="CALENDAR_SNAPSHOT_TAMPERED: Export is blocked because the version calendar snapshot digest is invalid.",
            )
        calendars = snapshot.get("shift_calendars")
        if not isinstance(calendars, dict) or not calendars:
            raise HTTPException(status_code=422, detail="CALENDAR_SNAPSHOT_INVALID: No shift calendars are present.")
        if len(calendars) != 1:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "MULTI_SHIFT_EXPORT_UNSUPPORTED",
                    "message": "This export path does not yet support a timetable version with multiple shift calendars.",
                    "version_id": int(version_id),
                },
            )
        shift, calendar = next(iter(calendars.items()))
        return {
            **snapshot,
            "shift_code": shift,
            "teaching_slots": calendar["teaching_slots"],
            "blocked_intervals": calendar["blocked_intervals"],
        }, True

    @staticmethod
    def _version_export_shift_calendars(snapshot: Any, version_id: int) -> Dict[str, Dict[str, Any]]:
        """Decode a verified v2 calendar into shift-preserving display layouts."""
        if not isinstance(snapshot, dict) or snapshot.get("schema_version") != 2:
            return {}
        from fastapi import HTTPException
        from app.services.wizard_generation_provenance import verify_period_config_snapshot

        if not verify_period_config_snapshot(snapshot):
            raise HTTPException(
                status_code=422,
                detail="CALENDAR_SNAPSHOT_TAMPERED: Export is blocked because the version calendar snapshot digest is invalid.",
            )
        raw_calendars = snapshot.get("shift_calendars")
        if not isinstance(raw_calendars, dict) or not raw_calendars:
            raise HTTPException(status_code=422, detail="CALENDAR_SNAPSHOT_INVALID: No shift calendars are present.")
        layouts: Dict[str, Dict[str, Any]] = {}
        day_order = {day: index for index, day in enumerate(("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"))}
        for raw_shift, calendar in raw_calendars.items():
            shift = str(raw_shift or "").strip().upper()
            if not shift or len(shift) > 20 or shift in layouts or not isinstance(calendar, dict):
                raise HTTPException(status_code=422, detail="CALENDAR_SNAPSHOT_INVALID: Shift calendar key or value is invalid.")
            teaching = calendar.get("teaching_slots")
            blocked = calendar.get("blocked_intervals")
            if not isinstance(teaching, list) or not teaching or not isinstance(blocked, list):
                raise HTTPException(status_code=422, detail=f"CALENDAR_SNAPSHOT_INVALID: Shift {shift} calendar is incomplete.")
            raw_rows = [*teaching, *blocked]
            if any(
                not isinstance(row, dict)
                or str(row.get("shift_id") or "").strip().upper() != shift
                or str(row.get("day") or "").strip().upper()[:3] not in day_order
                for row in raw_rows
            ):
                raise HTTPException(status_code=422, detail=f"CALENDAR_SNAPSHOT_INVALID: Shift {shift} contains a foreign or invalid row.")
            coordinates: set[tuple[str, int]] = set()
            for row in teaching:
                period = row.get("period")
                day = str(row.get("day") or "").strip().upper()[:3]
                if type(period) is not int or period < 1:
                    raise HTTPException(
                        status_code=422,
                        detail={
                            "code": "CALENDAR_SNAPSHOT_INVALID",
                            "message": "Teaching slot periods must be positive exact integers.",
                            "shift_code": shift,
                            "version_id": int(version_id),
                        },
                    )
                coord = (day, period)
                if coord in coordinates:
                    raise HTTPException(status_code=422, detail=f"CALENDAR_SNAPSHOT_INVALID: Shift {shift} has duplicate teaching coordinates.")
                coordinates.add(coord)
            for row in raw_rows:
                try:
                    start = str(row.get("start_time") or "")[:5]
                    end = str(row.get("end_time") or "")[:5]
                    start_hour, start_minute = (int(piece) for piece in start.split(":"))
                    end_hour, end_minute = (int(piece) for piece in end.split(":"))
                    start_value = start_hour * 60 + start_minute
                    end_value = end_hour * 60 + end_minute
                except (TypeError, ValueError, OverflowError) as exc:
                    raise HTTPException(status_code=422, detail=f"CALENDAR_SNAPSHOT_INVALID: Shift {shift} has an invalid clock interval.") from exc
                if end_value <= start_value:
                    raise HTTPException(status_code=422, detail=f"CALENDAR_SNAPSHOT_INVALID: Shift {shift} has a non-increasing clock interval.")
            time_slots = [
                {
                    "day": str(row["day"]).strip().upper()[:3],
                    "period": int(row["period"]) if row.get("period") is not None else None,
                    "start_time": str(row.get("start_time") or "")[:5] or None,
                    "end_time": str(row.get("end_time") or "")[:5] or None,
                    "is_blocked": bool(row.get("is_blocked", row.get("period") is None)),
                    "slot_label": row.get("slot_name") or row.get("slot_label") or "",
                    "shift_id": shift,
                }
                for row in raw_rows
            ]
            days = sorted({str(row["day"]).strip().upper()[:3] for row in teaching}, key=day_order.__getitem__)
            layouts[shift] = {"operating_days": days, "time_slots": time_slots}
        return layouts

    @classmethod
    async def _require_legacy_6x8_export_calendar(cls, db: Any, version_id: int) -> None:
        """Fail closed before rendering a fixed MON-SAT/P1-P8 export template."""
        if db is None:
            return
        institution_id = cls._tenant_id(db)
        if institution_id is None:
            from fastapi import HTTPException
            raise HTTPException(
                status_code=401,
                detail="An authenticated institution context is required for database-backed export.",
            )
        from fastapi import HTTPException
        from sqlalchemy import select
        from app.models.timetable import TimetableVersion

        version = (await db.execute(select(TimetableVersion).where(
            TimetableVersion.id == version_id,
            TimetableVersion.institution_id == institution_id,
        ))).scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Timetable version not found")
        snapshot, v2_verified = cls._single_shift_export_calendar(version.period_config_snapshot, int(version.id))
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("teaching_slots"), list):
            # Pre-snapshot versions retain their historical export behavior.
            return
        if not v2_verified and (snapshot.get("schema_version") == 1 or snapshot.get("snapshot_sha256")):
            from app.services.wizard_generation_provenance import verify_period_config_snapshot
            if not verify_period_config_snapshot(snapshot):
                raise HTTPException(
                    status_code=422,
                    detail="CALENDAR_SNAPSHOT_TAMPERED: Export is blocked because the version calendar snapshot digest is invalid.",
                )
        expected = {
            (day, period)
            for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
            for period in range(1, 9)
        }
        rows = snapshot["teaching_slots"]
        coordinates = set()
        for row in rows:
            if not isinstance(row, dict):
                coordinates.clear()
                break
            day = str(row.get("day") or "").strip().upper()[:3]
            period = row.get("period")
            if day not in {d for d, _ in expected} or type(period) is not int:
                coordinates.clear()
                break
            coordinates.add((day, period))
        if len(rows) != 48 or coordinates != expected:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "LEGACY_EXPORT_CALENDAR_UNSUPPORTED",
                    "message": (
                        "This export template supports only the legacy MON-SAT/P1-P8 grid; "
                        "the selected version uses a different calendar and would be truncated."
                    ),
                    "version_id": int(version.id),
                },
            )

    @classmethod
    async def _load_tenant_calendar_layout(cls, db: Any, version_id: Optional[int] = None) -> Dict[str, Any]:
        """Load tenant operating_days, slot rows, and banner cleanly for dynamic exports."""
        inst_id = cls._tenant_id(db)
        if db is None or inst_id is None:
            return {"institution_id": None, "operating_days": None, "time_slots": None, "title_banner": None}
        try:
            from fastapi import HTTPException
            from sqlalchemy import select
            from app.models.institution import Institution
            from app.models.institution_config import InstitutionPeriodConfig
            from app.models.time_slot import TimeSlot
            from app.models.timetable import TimetableVersion

            inst = (await db.execute(select(Institution).where(Institution.id == inst_id))).scalar_one_or_none()
            version = None
            if version_id is not None:
                version = (await db.execute(select(TimetableVersion).where(
                    TimetableVersion.id == version_id,
                    TimetableVersion.institution_id == inst_id,
                ))).scalar_one_or_none()
                if version is None:
                    raise HTTPException(status_code=404, detail="Timetable version not found")
            raw_snapshot = getattr(version, "period_config_snapshot", None)
            shift_layouts = cls._version_export_shift_calendars(
                raw_snapshot,
                int(version.id) if version is not None else int(version_id or 0),
            )
            if shift_layouts:
                one = next(iter(shift_layouts.values())) if len(shift_layouts) == 1 else None
                banner = f"{inst.name} Timetable" if inst and inst_id != 1 else None
                return {
                    "institution_id": inst_id,
                    "operating_days": one["operating_days"] if one else None,
                    "time_slots": one["time_slots"] if one else None,
                    "shift_calendars": shift_layouts,
                    "title_banner": banner,
                }
            snapshot, _v2_verified = cls._single_shift_export_calendar(
                raw_snapshot,
                int(version.id) if version is not None else int(version_id or 0),
            )
            if isinstance(snapshot, dict) and isinstance(snapshot.get("teaching_slots"), list):
                raw_rows = list(snapshot.get("teaching_slots") or []) + list(snapshot.get("blocked_intervals") or [])
                slot_dicts = [
                    {
                        "day": str(r.get("day") or ""),
                        "period": int(r["period"]) if r.get("period") is not None else None,
                        "start_time": str(r.get("start_time") or "")[:5] or None,
                        "end_time": str(r.get("end_time") or "")[:5] or None,
                        "is_blocked": bool(r.get("is_blocked", r.get("period") is None)),
                        "slot_label": r.get("slot_name") or r.get("slot_label") or "",
                    }
                    for r in raw_rows if isinstance(r, dict)
                ]
                # A published version carries the authoritative year/shift
                # calendar. Institution.working_days is mutable global setup
                # data and may describe a different calendar than this version.
                op_days = list(dict.fromkeys(
                    str(row.get("day") or "").strip().upper()[:3]
                    for row in snapshot.get("teaching_slots", [])
                    if isinstance(row, dict) and row.get("day")
                ))
                if not op_days:
                    op_days = list(getattr(inst, "working_days", None) or []) if inst else None
                banner = f"{inst.name} Timetable" if inst and inst_id != 1 else None
                return {"institution_id": inst_id, "operating_days": op_days or None, "time_slots": slot_dicts or None, "title_banner": banner}
            pc_stmt = select(InstitutionPeriodConfig).where(InstitutionPeriodConfig.institution_id == inst_id)
            if version is not None:
                pc_stmt = pc_stmt.where(
                    (InstitutionPeriodConfig.academic_year_id == version.academic_year_id)
                    | InstitutionPeriodConfig.academic_year_id.is_(None),
                    InstitutionPeriodConfig.shift_id == "REGULAR",
                )
                pc_order = (InstitutionPeriodConfig.day, InstitutionPeriodConfig.period)
            else:
                pc_stmt = pc_stmt.where(InstitutionPeriodConfig.academic_year_id.is_(None), InstitutionPeriodConfig.shift_id == "REGULAR")
                pc_order = (InstitutionPeriodConfig.day, InstitutionPeriodConfig.period)
            pc_rows = (
                await db.execute(
                    pc_stmt.order_by(*pc_order)
                )
            ).scalars().all()
            if version is not None:
                # Match the solver's year-specific -> institution-global fallback:
                # use year rows when configured for REGULAR, otherwise global rows.
                has_year_rows = any(row.academic_year_id == version.academic_year_id for row in pc_rows)
                pc_rows = [
                    row for row in pc_rows
                    if row.academic_year_id == version.academic_year_id or not has_year_rows
                ]
            ts_stmt = select(TimeSlot).where(TimeSlot.institution_id == inst_id)
            if version is not None:
                ts_stmt = ts_stmt.where(
                    (TimeSlot.academic_year_id == version.academic_year_id)
                    | TimeSlot.academic_year_id.is_(None),
                    TimeSlot.shift_code == "REGULAR",
                )
            else:
                ts_stmt = ts_stmt.where(TimeSlot.academic_year_id.is_(None), TimeSlot.shift_code == "REGULAR")
            ts_rows = (
                await db.execute(
                    ts_stmt
                    .order_by(TimeSlot.day, TimeSlot.period, TimeSlot.start_time)
                )
            ).scalars().all()
            if version is not None:
                has_year_slots = any(row.academic_year_id == version.academic_year_id for row in ts_rows)
                ts_rows = [
                    row for row in ts_rows
                    if row.academic_year_id == version.academic_year_id or not has_year_slots
                ]
            source_rows = pc_rows if pc_rows else ts_rows
            if not source_rows and inst_id != 1:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "EXPORT_CALENDAR_UNAVAILABLE",
                        "message": "This institution has no verifiable calendar for the selected timetable version.",
                        "version_id": int(version.id) if version is not None else None,
                    },
                )
            slot_dicts = [
                {
                    "day": str(r.day),
                    "period": int(r.period) if getattr(r, "period", None) is not None else None,
                    "start_time": r.start_time.strftime("%H:%M") if getattr(r, "start_time", None) else None,
                    "end_time": r.end_time.strftime("%H:%M") if getattr(r, "end_time", None) else None,
                    "is_blocked": bool(getattr(r, "is_blocked", False)),
                    "slot_label": getattr(r, "slot_label", None) or "",
                }
                for r in source_rows
            ]
            op_days = list(getattr(inst, "working_days", None) or []) if inst else None
            banner = f"{inst.name} Timetable" if inst and inst_id != 1 else None
            return {
                "institution_id": inst_id,
                "operating_days": op_days or None,
                "time_slots": slot_dicts or None,
                "title_banner": banner,
            }
        except HTTPException:
            raise
        except Exception as exc:
            if version_id is not None and inst_id != 1:
                from fastapi import HTTPException
                raise HTTPException(
                    status_code=503,
                    detail="The institution calendar could not be resolved for this export.",
                ) from exc
            return {"institution_id": inst_id, "operating_days": None, "time_slots": None, "title_banner": None}

    @staticmethod
    async def generate_excel_export(db: Any = None, version_id: int = 5) -> bytes:
        """Generate Excel workbook asynchronously for active timetable across all sections."""
        from fastapi import HTTPException
        from parser.excel_exporter import ExcelTimetableExporter
        from sqlalchemy import select
        from app.models.section import Section

        timetable_data: Dict[str, Any] = {}
        inst_id = ExportService._tenant_id(db)
        layout_meta = await ExportService._load_tenant_calendar_layout(db, version_id=version_id)
        if layout_meta.get("operating_days"):
            timetable_data["operating_days"] = layout_meta["operating_days"]
        if layout_meta.get("time_slots"):
            timetable_data["time_slots"] = layout_meta["time_slots"]
        if layout_meta.get("shift_calendars"):
            timetable_data["shift_calendars"] = layout_meta["shift_calendars"]

        if db is not None:
            try:
                # Query all active sections
                sec_res = await db.execute(
                    ExportService._scope_tenant(
                        select(Section).where(Section.is_active == True).order_by(Section.id),
                        Section,
                        db,
                    )
                )
                sections_db = sec_res.scalars().all()
                has_real_db_names = bool(sections_db) and not any(s.name.startswith("Section ") for s in sections_db)

                from app.models.campus import SectionProfile
                section_profiles = (await db.execute(
                    select(SectionProfile).where(
                        SectionProfile.institution_id == inst_id,
                        SectionProfile.section_id.in_([int(section.id) for section in sections_db]),
                    )
                )).scalars().all() if sections_db and inst_id is not None else []
                profile_shift_by_section_id = {
                    int(profile.section_id): str(profile.shift_code or "REGULAR").strip().upper()
                    for profile in section_profiles
                }
                shift_by_section_id = dict(profile_shift_by_section_id)
                if len(layout_meta.get("shift_calendars") or {}) > 1:
                    from app.models.time_slot import TimeSlot
                    from app.models.timetable import TimetableEntry

                    persisted_shift_rows = (await db.execute(
                        select(TimetableEntry.section_id, TimeSlot.shift_code)
                        .join(TimeSlot, TimeSlot.id == TimetableEntry.time_slot_id)
                        .where(
                            TimetableEntry.institution_id == inst_id,
                            TimetableEntry.timetable_version_id == int(version_id),
                        )
                    )).all()
                    try:
                        persisted_section_ids = {int(row[0]) for row in persisted_shift_rows}
                        version_section_shift_by_id = cls._version_section_shift_map(
                            persisted_shift_rows,
                            persisted_section_ids,
                        )
                        shift_by_section_id.update(version_section_shift_by_id)
                    except (TypeError, ValueError) as exc:
                        from fastapi import HTTPException
                        raise HTTPException(
                            status_code=422,
                            detail={
                                "code": "MULTI_SHIFT_EXPORT_SECTION_BINDING_INVALID",
                                "message": str(exc),
                                "version_id": int(version_id),
                            },
                        ) from exc
                section_shifts = {
                    str(section.name): shift_by_section_id.get(int(section.id), "REGULAR")
                    for section in sections_db
                }
                if section_shifts:
                    timetable_data["section_shifts"] = section_shifts

                if has_real_db_names or (inst_id is not None and inst_id != 1):
                    timetable_data["sections"] = [
                        {"name": s.name, "shift_code": section_shifts.get(str(s.name), "REGULAR")}
                        for s in sections_db
                    ]
                else:
                    v_label = "V7"
                    parsed_res = ExcelTimetableParser().parse_file(resolve_version_path(v_label))
                    timetable_data["sections"] = [{"name": sname} for sname in parsed_res.sections.keys()]

                from app.services.timetable_service import TimetableService
                tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
                slots = []
                for e in tt_res.get("entries", []):
                    fac = e.get("faculty")
                    fac_str = ", ".join(fac) if isinstance(fac, list) else str(fac or "")
                    sub_val = e.get("subject", "")
                    if e.get("entry_type") == "P" and not sub_val.endswith("(P)"):
                        sub_val = f"{sub_val}(P)"
                    slots.append({
                        "section": e.get("section", ""),
                        "section_id": e.get("section_id"),
                        "shift_code": section_shifts.get(
                            str(e.get("section", "")),
                            shift_by_section_id.get(int(e["section_id"]), "REGULAR")
                            if e.get("section_id") is not None else "REGULAR",
                        ),
                        "day": e.get("day", ""),
                        "period": e.get("period", 1),
                        "subject": sub_val,
                        "room": e.get("room", ""),
                        "faculty": fac_str,
                        "entry_type": e.get("entry_type", "L"),
                        "subject_type": e.get("entry_type", "L"),
                        "span_periods": e.get("span_periods", 1),
                        "spanPeriods": e.get("span_periods", 1)
                    })
                if slots:
                    timetable_data["slots"] = slots
            except HTTPException:
                raise
            except Exception as ex:
                print(f"[ExportService DB Query Error] {ex}")

        exporter = ExcelTimetableExporter(
            operating_days=layout_meta.get("operating_days"),
            time_slots=layout_meta.get("time_slots"),
            title_banner=layout_meta.get("title_banner"),
        )
        return exporter.export_timetable(timetable_data)

    @staticmethod
    async def generate_cohort_excel_export(db: Any = None, cohort_key: str = "II_AIML", version_id: int = 5) -> bytes:
        """Generate cohort-specific Excel workbook asynchronously for a given cohort key and database version."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        from parser.excel_exporter import ExcelTimetableExporter
        from sqlalchemy import select
        from app.models.section import Section
        from app.models.timetable import TimetableEntry
        from app.models.time_slot import TimeSlot
        from app.models.room import Room

        timetable_data = {}

        if db is not None:
            try:
                from app.services.timetable_service import TimetableService
                tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
                slots = []
                c_filter = cohort_key.replace("_", " ").upper()
                for e in tt_res.get("entries", []):
                    sec = str(e.get("section", "")).upper()
                    import re as _re
                    _ym = _re.search(r"(?:^|[^A-Z])(IV|III|II)(?:$|[^A-Z])", sec.upper())
                    _yr_tag = _ym.group(1) if _ym else ""
                    is_match = (c_filter in sec) or (cohort_key == "YEAR_2" and _yr_tag == "II") or (cohort_key == "YEAR_3" and _yr_tag == "III") or (cohort_key == "YEAR_4" and _yr_tag == "IV")
                    if is_match:
                        fac = e.get("faculty")
                        fac_str = ", ".join(fac) if isinstance(fac, list) else str(fac or "")
                        slots.append({
                            "section": e.get("section", ""),
                            "day": e.get("day", ""),
                            "period": e.get("period", 1),
                            "subject": e.get("subject", ""),
                            "room": e.get("room", ""),
                            "faculty": fac_str
                        })
                if slots:
                    timetable_data["slots"] = slots
            except Exception as ex:
                print(f"[ExportService Cohort Query Error] {ex}")

        exporter = ExcelTimetableExporter()
        return exporter.export_cohort_excel(cohort_key, timetable_data)

    @staticmethod
    async def generate_minors_honors_excel_export(db: Any = None, version_id: int = 5) -> bytes:
        """Generate Minors/Honors Department Master Allocation Sheet matching Screenshot 2026-07-23 214040.png."""
        from parser.excel_exporter import ExcelTimetableExporter
        exporter = ExcelTimetableExporter()
        return exporter.export_minors_honors_excel()

    @staticmethod
    async def generate_single_section_pdf(db: Any = None, section_id: Any = 1, version_id: int = 5) -> bytes:
        """Generate single section PDF for a specific section id or name."""
        return await ExportService.generate_section_pdfs(db, version_id=version_id, target_section=str(section_id))

    @staticmethod
    async def generate_section_pdfs(
        db: Any = None,
        version_id: int = 5,
        target_section: Optional[str] = None,
        target_sections: Optional[List[str]] = None
    ) -> bytes:
        """Generate printable PDF containing timetables for all sections for a given version."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=landscape(A4),
            rightMargin=20,
            leftMargin=20,
            topMargin=20,
            bottomMargin=20
        )
        styles = getSampleStyleSheet()
        elements = []

        title_style = ParagraphStyle(
            'UnivTitle',
            parent=styles['Heading1'],
            fontName='Helvetica-Bold',
            fontSize=13,
            textColor=colors.HexColor('#1E40AF'),
            alignment=1,
            spaceAfter=4
        )
        subtitle_style = ParagraphStyle(
            'UnivSubTitle',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=10,
            textColor=colors.HexColor('#334155'),
            alignment=1,
            spaceAfter=12
        )

        section_names = []
        slots_list = []

        if db is not None:
            try:
                from app.services.timetable_service import TimetableService
                tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
                entries = tt_res.get("entries", [])
                if entries:
                    slots_list = [
                        {
                            "section": e.get("section", ""),
                            "day": e.get("day", ""),
                            "period": e.get("period", 1),
                            "subject": e.get("subject", ""),
                            "room": e.get("room", ""),
                            "faculty": ", ".join(e.get("faculty", [])) if isinstance(e.get("faculty"), list) else str(e.get("faculty") or "")
                        }
                        for e in entries
                    ]
                    section_names = sorted(list({s["section"] for s in slots_list if s.get("section")}))
            except Exception as ex:
                import logging
                logging.getLogger(__name__).exception("[SectionPDF DB Error] %s", ex)

        # Do not fall back to a process-wide workbook when the authenticated
        # tenant/version has no entries: that could export another source's
        # timetable and bypass tenant isolation.
        if not slots_list:
            elements.append(Paragraph("No timetable entries are available for this version.", styles["Normal"]))

        if target_sections:
            norm_targets = [t.strip().upper() for t in target_sections if t.strip()]
            filtered = [
                s for s in section_names
                if any(nt == s.strip().upper() or nt in s.strip().upper() for nt in norm_targets)
            ]
            if filtered:
                section_names = filtered

        if target_section:
            resolved_target = (target_section or "").strip()
            if db is not None and resolved_target.isdigit():
                try:
                    from sqlalchemy import select
                    from app.models.section import Section
                    sec_q = await db.execute(
                        ExportService._scope_tenant(
                            select(Section).where(Section.id == int(resolved_target)),
                            Section,
                            db,
                        )
                    )
                    sec_obj = sec_q.scalar_one_or_none()
                    if sec_obj:
                        resolved_target = sec_obj.name
                except Exception:
                    pass
            filtered_names = [s for s in section_names if s == resolved_target or s.lower() == resolved_target.lower() or resolved_target in s]
            if filtered_names:
                section_names = filtered_names[:1]
            elif section_names:
                section_names = section_names[:1]

        ver_label = "Version 3 (13-Jul-2026)" if version_id == 3 else "Version 5 (15-Jul-2026)"

        for idx, sname in enumerate(section_names):
            elements.append(Paragraph("VIGNAN'S FOUNDATION FOR SCIENCE, TECHNOLOGY & RESEARCH", title_style))
            elements.append(Paragraph(f"DEPARTMENT OF ACSE — SECTION WEEKLY TIMETABLE: <b>{sname}</b> ({ver_label})", subtitle_style))

            # Build 11-Column Grid Table: Banner + Period Headers + Time Subheaders + Days MON..SAT
            row_banner = [sname] + [""] * 10
            row_periods = ["Period", "1", "2", "TEA BREAK", "3", "4", "5", "LUNCH BREAK", "6", "7", "8"]
            row_times = ["Day/Hour", "8:15-9:05", "9:05-09:55", "09:55 - 10:10", "10:10-11:00", "11:00-11:50", "11:50-12:40", "12:40 - 1:40", "1:40-2:30", "2:30-3:20", "3:20-4:05"]
            
            table_data = [row_banner, row_periods, row_times]

            days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
            for d in days:
                row = [d]
                for p in range(1, 9):
                    if p == 3:
                        row.append("TEA\nBREAK")
                    if p == 6:
                        row.append("LUNCH\nBREAK")

                    match = [s for s in slots_list if s.get("section") == sname and s.get("day") == d and s.get("period") == p]
                    if match:
                        slot = match[0]
                        subj = slot.get("subject", "")
                        rm = slot.get("room", "")
                        cell_text = f"{subj}\n{rm}" if rm else subj
                    else:
                        cell_text = "FREE"
                    row.append(str(cell_text))
                table_data.append(row)

            table = Table(table_data, colWidths=[62, 70, 70, 62, 70, 70, 70, 62, 70, 70, 70])
            table.setStyle(TableStyle([
                ('SPAN', (0, 0), (10, 0)),
                ('BACKGROUND', (0, 0), (10, 0), colors.HexColor('#A855F7')),
                ('TEXTCOLOR', (0, 0), (10, 0), colors.white),
                ('FONTNAME', (0, 0), (10, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (10, 0), 10),
                ('ALIGN', (0, 0), (10, 0), 'CENTER'),
                ('VALIGN', (0, 0), (10, 0), 'MIDDLE'),
                ('BACKGROUND', (0, 1), (-1, 2), colors.HexColor('#F1F5F9')),
                ('TEXTCOLOR', (0, 1), (-1, 2), colors.HexColor('#0F172A')),
                ('ALIGN', (0, 1), (-1, -1), 'CENTER'),
                ('VALIGN', (0, 1), (-1, -1), 'MIDDLE'),
                ('FONTNAME', (0, 1), (-1, 2), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 7.5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
                ('TOPPADDING', (0, 0), (-1, -1), 3),
                ('BACKGROUND', (3, 3), (3, -1), colors.HexColor('#FEF3C7')),
                ('BACKGROUND', (7, 3), (7, -1), colors.HexColor('#F1F5F9')),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
            ]))

            elements.append(table)
            elements.append(Spacer(1, 8))

            # Build 2-Column Faculty Allocation Table for PDF
            sec_slots = [s for s in slots_list if s.get("section") == sname]
            lec_fac_map = {}
            lab_fac_map = {}
            for s in sec_slots:
                subj = str(s.get("subject") or "")
                fac = str(s.get("faculty") or "")
                if subj:
                    clean = subj.replace("(P)", "").replace("(T&P)", "").replace("(T)", "").strip()
                    SKIP = {"BREAK", "LUNCH", "LIBRARY", "SL/EL", "IDP", "MINORS_HONORS", "CRT"}
                    if clean and clean not in SKIP:
                        fname = get_subject_full_name(clean)
                        if "(P)" in subj or "(T&P)" in subj or "(T)" in subj or "Lab" in subj:
                            sfx = "(T&P)" if "(T&P)" in subj else ("(T)" if "(T)" in subj else "(P)")
                            key = f"{fname}{sfx}"
                            if key not in lab_fac_map or (not lab_fac_map[key] and fac):
                                lab_fac_map[key] = fac
                        else:
                            key = f"{fname}(L)"
                            if key not in lec_fac_map or (not lec_fac_map[key] and fac):
                                lec_fac_map[key] = fac

            lec_list = list(lec_fac_map.items())
            lab_list = list(lab_fac_map.items())
            max_r = max(len(lec_list), len(lab_list))

            legend_style = ParagraphStyle(
                'PdfLegText',
                parent=styles['Normal'],
                fontName='Helvetica',
                fontSize=7,
                leading=9,
                textColor=colors.HexColor('#1E293B')
            )

            if max_r > 0:
                leg_table_data = []
                for r_idx in range(max_r):
                    l_str = f"<b>{lec_list[r_idx][0]}:</b> {lec_list[r_idx][1] or 'Department Instructor'}" if r_idx < len(lec_list) else ""
                    r_str = f"<b>{lab_list[r_idx][0]}:</b> {lab_list[r_idx][1] or 'Lab Instructor Team'}" if r_idx < len(lab_list) else ""
                    leg_table_data.append([Paragraph(l_str, legend_style), Paragraph(r_str, legend_style)])

                leg_table = Table(leg_table_data, colWidths=[360, 360])
                leg_table.setStyle(TableStyle([
                    ('VALIGN', (0,0), (-1,-1), 'TOP'),
                    ('BOTTOMPADDING', (0,0), (-1,-1), 2),
                    ('TOPPADDING', (0,0), (-1,-1), 2),
                    ('GRID', (0,0), (-1,-1), 0.4, colors.HexColor('#CBD5E1')),
                ]))
                elements.append(leg_table)

            if idx < len(section_names) - 1:
                elements.append(PageBreak())


        doc.build(elements)
        return buffer.getvalue()

    @staticmethod
    async def generate_single_faculty_pdf(db: Any = None, faculty_id: int = 1, version_id: int = 5) -> bytes:
        """Generate an individual single-page printable PDF schedule for a specific faculty member."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        from app.services.timetable_service import TimetableService
        fac_timetable = await TimetableService.get_faculty_timetable(db, faculty_id=faculty_id, version_id=version_id)

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=portrait(A4),
            rightMargin=25,
            leftMargin=25,
            topMargin=25,
            bottomMargin=25
        )
        styles = getSampleStyleSheet()
        elements = []

        title_style = ParagraphStyle(
            'FacultyDocTitle',
            parent=styles['Heading1'],
            fontName='Helvetica-Bold',
            fontSize=13,
            textColor=colors.HexColor('#1E40AF'),
            alignment=1,
            spaceAfter=4
        )
        subtitle_style = ParagraphStyle(
            'FacultySubTitle',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=10,
            textColor=colors.HexColor('#334155'),
            alignment=1,
            spaceAfter=12
        )

        fname = fac_timetable.get("faculty_name", "Faculty Member")
        desig = fac_timetable.get("designation", "Assistant Professor")
        assigned_hrs = fac_timetable.get("assigned_hours", 0)
        max_hrs = fac_timetable.get("max_hours_per_week", 16)
        entries = fac_timetable.get("entries", [])

        elements.append(Paragraph("VIGNAN'S FOUNDATION FOR SCIENCE, TECHNOLOGY & RESEARCH", title_style))
        elements.append(Paragraph(f"DEPARTMENT OF ACSE — FACULTY INDIVIDUAL TEACHING SCHEDULE: <b>{fname}</b>", subtitle_style))

        headers = ['Day / Period', 'P1\n08:15', 'P2\n09:05', 'P3\n10:10', 'P4\n11:00', 'P5\n11:50', 'P6\n13:40', 'P7\n14:30', 'P8\n15:20']
        table_data = [headers]
        days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]

        for d in days:
            row = [d]
            for p in range(1, 9):
                match = [e for e in entries if e.get("day") == d and e.get("period") == p]
                if match:
                    entry = match[0]
                    subj = entry.get("subject", "")
                    sec = entry.get("section", "")
                    room = entry.get("room", "")
                    cell_text = f"{subj}\n{sec}\n({room})" if room else f"{subj}\n{sec}"
                else:
                    cell_text = "—"
                row.append(cell_text)
            table_data.append(row)

        table = Table(table_data, colWidths=[65, 58, 58, 58, 58, 58, 58, 58, 58])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1E293B')),
            ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
            ('FONTSIZE', (0,0), (-1,-1), 7.5),
            ('BOTTOMPADDING', (0,0), (-1,-1), 5),
            ('TOPPADDING', (0,0), (-1,-1), 5),
            ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#CBD5E1')),
        ]))

        elements.append(table)
        elements.append(Spacer(1, 15))
        elements.append(Paragraph(
            f"<b>Faculty Profile:</b> {fname} ({desig}) • Assigned Workload: <b>{assigned_hrs} / {max_hrs} hrs/week</b> • Department: ACSE",
            styles['Normal']
        ))

        doc.build(elements)
        return buffer.getvalue()

    @staticmethod
    async def generate_faculty_pdfs(db: Any = None, version_id: int = 5) -> bytes:
        """Generate printable PDF containing weekly teaching schedules for all faculty."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        from app.services.timetable_service import TimetableService
        from app.core.seed_cache import get_seed_data

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=portrait(A4),
            rightMargin=25,
            leftMargin=25,
            topMargin=25,
            bottomMargin=25
        )
        styles = getSampleStyleSheet()
        elements = []

        title_style = ParagraphStyle(
            'FacultyDocTitle',
            parent=styles['Heading1'],
            fontName='Helvetica-Bold',
            fontSize=13,
            textColor=colors.HexColor('#1E40AF'),
            alignment=1,
            spaceAfter=4
        )
        subtitle_style = ParagraphStyle(
            'FacultySubTitle',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=10,
            textColor=colors.HexColor('#334155'),
            alignment=1,
            spaceAfter=12
        )

        valid_faculty = []
        if db is not None:
            try:
                from sqlalchemy import select
                from app.models.faculty import Faculty
                fac_rows = (
                    await db.execute(
                        ExportService._scope_tenant(select(Faculty).order_by(Faculty.name), Faculty, db)
                    )
                ).scalars().all()
                seen_names = set()
                for f in fac_rows:
                    fname = str(f.name or "").strip()
                    if not fname or fname.startswith("*") or ":" in fname or fname in seen_names or len(fname) < 3 or fname.isdigit():
                        continue
                    seen_names.add(fname)
                    valid_faculty.append({"id": f.id, "name": fname, "designation": f.designation or "Assistant Professor"})
            except Exception as ex:
                print(f"[ExportService Faculty PDF Query Error] {ex}")

        if not valid_faculty:
            from app.core.seed_cache import get_seed_data
            seed = get_seed_data()
            seen_names = set()
            for f in seed.get("faculty", []):
                fname = str(f.get("name", "")).strip()
                if not fname or fname.startswith("*") or ":" in fname or fname in seen_names or len(fname) < 3 or fname.isdigit():
                    continue
                seen_names.add(fname)
                valid_faculty.append(f)

        total_faculty = len(valid_faculty)

        for idx, f_obj in enumerate(valid_faculty):
            val_fid = f_obj.get("id")
            f_id = int(val_fid) if (val_fid is not None and str(val_fid).isdigit()) else None
            f_name = str(f_obj.get("name") or "Faculty Member")
            f_desig = str(f_obj.get("designation") or "Assistant Professor")

            fac_tt = await TimetableService.get_faculty_timetable(db, faculty_id=f_id, faculty_name=f_name, version_id=version_id)
            entries = fac_tt.get("entries", [])
            assigned_hrs = fac_tt.get("assigned_hours", len(entries))
            max_hrs = fac_tt.get("max_hours_per_week", 16)

            elements.append(Paragraph("VIGNAN'S FOUNDATION FOR SCIENCE, TECHNOLOGY & RESEARCH", title_style))
            elements.append(Paragraph(f"DEPARTMENT OF ACSE — FACULTY WEEKLY TEACHING SCHEDULE: <b>{f_name}</b>", subtitle_style))

            headers = ['Day / Period', 'P1\n08:15', 'P2\n09:05', 'P3\n10:10', 'P4\n11:00', 'P5\n11:50', 'P6\n13:40', 'P7\n14:30', 'P8\n15:20']
            table_data = [headers]
            days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]

            for d in days:
                row = [d]
                for p in range(1, 9):
                    match = [e for e in entries if e.get("day") == d and e.get("period") == p]
                    if match:
                        entry = match[0]
                        subj = entry.get("subject", "")
                        sec = entry.get("section", "")
                        room = entry.get("room", "")
                        cell_text = f"{subj}\n{sec}\n({room})" if room else f"{subj}\n{sec}"
                    else:
                        cell_text = "—"
                    row.append(cell_text)
                table_data.append(row)

            table = Table(table_data, colWidths=[65, 58, 58, 58, 58, 58, 58, 58, 58])
            table.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1E293B')),
                ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
                ('ALIGN', (0,0), (-1,-1), 'CENTER'),
                ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
                ('FONTSIZE', (0,0), (-1,-1), 7.5),
                ('BOTTOMPADDING', (0,0), (-1,-1), 5),
                ('TOPPADDING', (0,0), (-1,-1), 5),
                ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#CBD5E1')),
            ]))

            elements.append(table)
            elements.append(Spacer(1, 15))
            elements.append(Paragraph(
                f"<b>Faculty Profile:</b> {f_name} ({f_desig}) • Assigned Workload: <b>{assigned_hrs} / {max_hrs} hrs/week</b> • Department: ACSE",
                styles['Normal']
            ))

            if idx < total_faculty - 1:
                elements.append(PageBreak())

        doc.build(elements)
        return buffer.getvalue()



    @staticmethod
    async def generate_room_utilization_excel(db: Any = None, version_id: int = 5) -> bytes:
        """Generate room utilization Excel report across all rooms and 48 weekly time slots."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        import openpyxl  # type: ignore
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side  # type: ignore
        from app.services.timetable_service import TimetableService

        tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        entries = tt_res.get("entries", [])

        wb = openpyxl.Workbook()
        ws = wb.active
        if ws is None:
            ws = wb.create_sheet("Room Utilization Matrix")
        else:
            ws.title = "Room Utilization Matrix"

        # Headers
        ws.append(["VFSTR ACSE Room Utilization & Occupancy Report (Version V" + str(version_id) + ")"])
        ws.merge_cells("A1:I1")
        ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
        ws["A1"].fill = PatternFill(start_color="1E3A8A", fill_type="solid")
        ws["A1"].alignment = Alignment(horizontal="center", vertical="center")

        ws.append(["Room Code", "Room Type", "Capacity", "Occupied Periods / Week", "Utilization %", "MON", "TUE", "WED", "THU", "FRI", "SAT"])
        header_fill = PatternFill(start_color="334155", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")

        for col in range(1, 12):
            cell = ws.cell(row=2, column=col)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        # Map rooms from database
        rooms_list = await ExportService._get_all_rooms(db)
        room_dict = {r["code"]: r for r in rooms_list}
        all_rooms = list(room_dict.keys())
        room_stats: Dict[str, Any] = {
            r: {"total": 0, **{day.lower(): 0 for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")}}
            for r in all_rooms
        }

        # get_version_timetable projects each persisted entry as an occupied
        # period row.  span_periods describes its source session and is not a
        # duration to expand here: a two-period lab already has two rows.
        # Multiple sections sharing a room in the same slot occupy it once.
        seen_room_slots: set[tuple[str, str, int]] = set()
        for e in entries:
            rm = str(e.get("room", "")).strip()
            day = str(e.get("day", "")).strip().upper()
            if rm in room_stats:
                try:
                    period = int(e.get("period"))
                except (TypeError, ValueError) as exc:
                    raise ValueError("Room utilization requires an explicit period for every room assignment") from exc
                key = (rm, day, period)
                if key in seen_room_slots:
                    continue
                seen_room_slots.add(key)
                room_stats[rm]["total"] += 1
                if day in ("MON", "TUE", "WED", "THU", "FRI", "SAT"):
                    room_stats[rm][day.lower()] += 1

        for idx, rm in enumerate(all_rooms, start=3):
            st = room_stats[rm]
            r_obj = room_dict.get(rm, {})
            rtype = r_obj.get("room_type") or "Classroom"
            cap = r_obj.get("capacity") or 60
            util_pct = round((st["total"] / 48.0) * 100, 1)

            ws.append([rm, rtype, cap, st["total"], f"{util_pct}%", st["mon"], st["tue"], st["wed"], st["thu"], st["fri"], st["sat"]])

        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()

    @staticmethod
    async def generate_ical_export(db: Any = None, faculty_id: int = 1, version_id: int = 5) -> str:
        """Generate standard iCal (.ics) calendar file for faculty member teaching schedule."""
        from app.services.timetable_service import TimetableService
        full_timetable = await TimetableService.get_version_timetable(
            db, version_id=version_id, section_name="ALL"
        )
        from app.services.session_compatibility_bridge import SessionContractSnapshot
        from app.services.calendar_sync_service import CalendarSyncService, CanonicalCalendarUnavailable

        if full_timetable.get("session_contract_status") != "VERIFIED":
            raise CanonicalCalendarUnavailable(
                "Calendar export requires a verified canonical session snapshot with explicit validity and recurrence."
            )
        canonical_snapshot = full_timetable.get("session_contract_snapshot")
        if canonical_snapshot is None:
            raise CanonicalCalendarUnavailable(
                "Calendar export requires a verified canonical session snapshot with explicit validity and recurrence."
            )
        snapshot = SessionContractSnapshot.model_validate(canonical_snapshot)
        faculty_names = {
            item.faculty_id: item.faculty_name
            for item in snapshot.entity_bindings.faculty
        }
        allowed = {
            session.teaching_session_id
            for session in snapshot.sessions
            if any(assignment.faculty_id == faculty_id for assignment in session.faculty)
        }
        faculty_label = faculty_names.get(faculty_id, f"Faculty_{faculty_id}")
        return CalendarSyncService._build_session_contract_ical(
            f"{faculty_label} Teaching Schedule", canonical_snapshot, allowed
        )

    @staticmethod
    async def generate_single_section_excel(db: Any = None, section_id: Any = 1, version_id: int = 5) -> bytes:
        """Generate single section Excel workbook containing that section's weekly timetable."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        from parser.excel_exporter import ExcelTimetableExporter
        import openpyxl  # type: ignore

        resolved_target = str(section_id).strip()
        if db is not None and resolved_target.isdigit():
            try:
                from sqlalchemy import select
                from app.models.section import Section
                sec_q = await db.execute(
                    ExportService._scope_tenant(
                        select(Section).where(Section.id == int(resolved_target)),
                        Section,
                        db,
                    )
                )
                sec_obj = sec_q.scalar_one_or_none()
                if sec_obj:
                    resolved_target = sec_obj.name
            except Exception:
                pass

        from app.services.timetable_service import TimetableService
        tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        entries = tt_res.get("entries", [])
        slots = []
        for e in entries:
            sec = str(e.get("section", "")).strip()
            if sec.upper() == resolved_target.upper() or resolved_target.upper() in sec.upper():
                fac = e.get("faculty")
                fac_str = ", ".join(fac) if isinstance(fac, list) else str(fac or "")
                slots.append({
                    "section": sec,
                    "day": e.get("day", ""),
                    "period": e.get("period", 1),
                    "subject": e.get("subject", ""),
                    "room": e.get("room", ""),
                    "faculty": fac_str
                })

        inst_id = ExportService._tenant_id(db)
        layout_meta = await ExportService._load_tenant_calendar_layout(db, version_id=version_id)
        if not slots and (inst_id is None or inst_id == 1):
            from parser.excel_parser import ExcelTimetableParser, resolve_version_path
            v_label = "V7"
            parsed = ExcelTimetableParser().parse_file(resolve_version_path(v_label))
            slots = [
                {
                    "section": s.section,
                    "day": s.day,
                    "period": s.period,
                    "subject": s.subject_code,
                    "room": s.room or "",
                    "faculty": ", ".join(s.faculty_list) if s.faculty_list else ""
                }
                for s in parsed.raw_entries
                if s.section.upper() == resolved_target.upper() or resolved_target.upper() in s.section.upper()
            ]

        exporter = ExcelTimetableExporter(
            operating_days=layout_meta.get("operating_days"),
            time_slots=layout_meta.get("time_slots"),
            title_banner=layout_meta.get("title_banner"),
        )
        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = exporter._sanitize_sheet_title(resolved_target)
        lay = exporter._resolve_grid_layout()
        exporter._write_section_block(ws, 2, resolved_target, slots, layout=lay)

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    @staticmethod
    def _resolve_year_prefix(year_level: str) -> str:
        """Helper to return Roman numeral filter for Year 2, 3, or 4."""
        y = year_level.upper().replace("YEAR_", "").replace("YEAR", "").strip()
        if y in ("2", "II", "SECOND"):
            return "II "
        elif y in ("3", "III", "THIRD"):
            return "III "
        elif y in ("4", "IV", "FOURTH"):
            return "IV "
        return "II "

    @staticmethod
    async def generate_year_excel(db: Any = None, year_level: str = "YEAR_2", version_id: int = 5) -> bytes:
        """Generate Excel export for a specific academic year (e.g. YEAR_2, YEAR_3, YEAR_4)."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        prefix = ExportService._resolve_year_prefix(year_level)
        from parser.excel_exporter import ExcelTimetableExporter
        import openpyxl  # type: ignore

        from app.services.timetable_service import TimetableService
        tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        entries = tt_res.get("entries", [])
        
        slots = []
        sections_set = set()
        for e in entries:
            sec = str(e.get("section", "")).strip()
            if prefix in sec:
                sections_set.add(sec)
                fac = e.get("faculty")
                fac_str = ", ".join(fac) if isinstance(fac, list) else str(fac or "")
                slots.append({
                    "section": sec,
                    "day": e.get("day", ""),
                    "period": e.get("period", 1),
                    "subject": e.get("subject", ""),
                    "room": e.get("room", ""),
                    "faculty": fac_str
                })

        target_sections = sorted(list(sections_set))
        # A database-backed export is strictly scoped to the requested version.
        # Falling back to the bundled V7 workbook when that version has no
        # matching sections can silently export stale data from another version.
        if not target_sections and db is None:
            from parser.excel_parser import ExcelTimetableParser, resolve_version_path
            v_label = "V7"
            parsed = ExcelTimetableParser().parse_file(resolve_version_path(v_label))
            target_sections = sorted([s for s in parsed.sections.keys() if prefix in s])
            slots = [
                {
                    "section": s.section,
                    "day": s.day,
                    "period": s.period,
                    "subject": s.subject_code,
                    "room": s.room or "",
                    "faculty": ", ".join(s.faculty_list) if s.faculty_list else ""
                }
                for s in parsed.raw_entries if prefix in s.section
            ]

        exporter = ExcelTimetableExporter()
        wb = openpyxl.Workbook()
        if wb.active is not None:
            wb.remove(wb.active)

        # Sheet 1: Year Stacked Master View
        ws_master = wb.create_sheet(title=f"Year {prefix.strip()} Master View")
        curr_row = 2
        for sname in target_sections:
            curr_row = exporter._write_section_block(ws_master, curr_row, sname, slots)

        # Sheets 2+: Individual Section Tabs
        for sname in target_sections:
            ws = wb.create_sheet(title=exporter._sanitize_sheet_title(sname, wb.sheetnames))
            exporter._write_section_block(ws, 2, sname, slots)

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    @staticmethod
    async def generate_year_pdf(db: Any = None, year_level: str = "YEAR_2", version_id: int = 5) -> bytes:
        """Generate printable PDF containing all section timetables for a specific academic year."""
        prefix = ExportService._resolve_year_prefix(year_level)
        return await ExportService.generate_section_pdfs(db, version_id=version_id, target_sections=[prefix])

    @staticmethod
    async def generate_cohort_pdf(db: Any = None, cohort_key: str = "II_AIML", version_id: int = 5) -> bytes:
        """Generate printable PDF for a specific cohort branch group."""
        from parser.excel_exporter import COHORT_GROUPS
        cohort_info = COHORT_GROUPS.get(cohort_key, COHORT_GROUPS.get("II_AIML", {}))
        sections = cohort_info.get("sections", [])
        return await ExportService.generate_section_pdfs(db, version_id=version_id, target_sections=sections)

    @staticmethod
    async def generate_single_faculty_excel(db: Any = None, faculty_id: int = 1, version_id: int = 5) -> bytes:
        """Generate professional Excel workbook for a single faculty member."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        import openpyxl  # type: ignore
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side  # type: ignore
        from app.services.timetable_service import TimetableService

        fac_tt = await TimetableService.get_faculty_timetable(db, faculty_id=faculty_id, version_id=version_id)
        f_name = fac_tt.get("faculty_name", f"Faculty_{faculty_id}")
        desig = fac_tt.get("designation", "Assistant Professor")
        assigned = fac_tt.get("assigned_hours", 0)
        max_hrs = fac_tt.get("max_hours_per_week", 16)
        entries = fac_tt.get("entries", [])

        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        import re
        safe_fname = re.sub(r'[\\/*?:\[\]]', '_', str(f_name))[:20].strip()
        ws.title = f"Faculty_{safe_fname}" if safe_fname else "Faculty_Schedule"

        banner_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
        header_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
        break_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
        lunch_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
        
        title_font = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
        sub_font = Font(name="Calibri", size=10, bold=True, color="334155")
        hdr_font = Font(name="Calibri", size=10, bold=True, color="000000")
        bold_cell_font = Font(name="Calibri", size=9, bold=True)
        normal_font = Font(name="Calibri", size=9)

        thin_border = Border(
            left=Side(style='thin', color='CBD5E1'),
            right=Side(style='thin', color='CBD5E1'),
            top=Side(style='thin', color='CBD5E1'),
            bottom=Side(style='thin', color='CBD5E1')
        )
        center = Alignment(horizontal="center", vertical="center", wrap_text=True)

        ws.merge_cells("A1:K1")
        c1 = ws.cell(row=1, column=1, value="VIGNAN'S FOUNDATION FOR SCIENCE, TECHNOLOGY & RESEARCH — ACSE")
        c1.font = title_font
        c1.fill = banner_fill
        c1.alignment = center

        ws.merge_cells("A2:K2")
        c2 = ws.cell(row=2, column=1, value=f"FACULTY TEACHING SCHEDULE: {f_name.upper()} ({desig}) — Workload: {assigned}/{max_hrs} hrs/week")
        c2.font = sub_font
        c2.alignment = center

        period_headers = ["Period", "1", "2", "BREAK", "3", "4", "5", "LUNCH", "6", "7", "8"]
        time_headers = ["Day/Hour", "8:15-9:05", "9:05-9:55", "09:55-10:10", "10:10-11:00", "11:00-11:50", "11:50-12:40", "12:40-13:40", "13:40-14:30", "14:30-15:20", "15:20-16:05"]
        
        for c_idx, h in enumerate(period_headers, start=1):
            cell = ws.cell(row=3, column=c_idx, value=h)
            cell.font = hdr_font
            cell.fill = header_fill
            cell.alignment = center
            cell.border = thin_border

        for c_idx, h in enumerate(time_headers, start=1):
            cell = ws.cell(row=4, column=c_idx, value=h)
            cell.font = hdr_font
            cell.border = thin_border
            cell.alignment = center

        days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
        for r_idx, d in enumerate(days, start=5):
            d_cell = ws.cell(row=r_idx, column=1, value=d)
            d_cell.font = hdr_font
            d_cell.alignment = center
            d_cell.border = thin_border

            for p in range(1, 9):
                col_target = p + 1
                if p >= 3: col_target += 1
                if p >= 6: col_target += 1

                match = [e for e in entries if str(e.get("day", "")).upper()[:3] == d and int(e.get("period", 1)) == p]
                if match:
                    m = match[0]
                    subj = m.get("subject", "")
                    sec = m.get("section", "")
                    rm = m.get("room", "")
                    cell_val = f"{subj}\n{sec}\n({rm})" if rm else f"{subj}\n{sec}"
                    cell_font = bold_cell_font
                else:
                    cell_val = "—"
                    cell_font = normal_font
                cell = ws.cell(row=r_idx, column=col_target, value=cell_val)
                cell.font = cell_font
                cell.alignment = center
                cell.border = thin_border

        ws.merge_cells("D5:D10")
        b_cell = ws.cell(row=5, column=4, value="B\nR\nE\nA\nK")
        b_cell.font = hdr_font
        b_cell.fill = break_fill
        b_cell.alignment = center
        for r in range(5, 11): ws.cell(row=r, column=4).border = thin_border

        ws.merge_cells("H5:H10")
        l_cell = ws.cell(row=5, column=8, value="L\nU\nN\nC\nH")
        l_cell.font = hdr_font
        l_cell.fill = lunch_fill
        l_cell.alignment = center
        for r in range(5, 11): ws.cell(row=r, column=8).border = thin_border

        ws.column_dimensions['A'].width = 12
        for c in ['B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K']:
            ws.column_dimensions[c].width = 15

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    @staticmethod
    async def generate_all_faculty_excel(db: Any = None, version_id: int = 5) -> bytes:
        """Generate Excel workbook containing schedules for all department faculty."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        import openpyxl  # type: ignore
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side  # type: ignore
        from app.services.timetable_service import TimetableService
        from app.core.seed_cache import get_seed_data

        valid_faculty = []
        if db is not None:
            try:
                from sqlalchemy import select
                from app.models.faculty import Faculty
                fac_rows = (
                    await db.execute(
                        ExportService._scope_tenant(select(Faculty).order_by(Faculty.name), Faculty, db)
                    )
                ).scalars().all()
                seen = set()
                for f in fac_rows:
                    fname = str(f.name or "").strip()
                    if not fname or fname.startswith("*") or ":" in fname or fname in seen or len(fname) < 3 or fname.isdigit():
                        continue
                    seen.add(fname)
                    valid_faculty.append({"id": f.id, "name": fname, "designation": f.designation or "Assistant Professor"})
            except Exception as ex:
                print(f"[ExportService Faculty Excel Query Error] {ex}")

        if not valid_faculty:
            from app.core.seed_cache import get_seed_data
            seed = get_seed_data()
            seen = set()
            for f in seed.get("faculty", []):
                fname = str(f.get("name", "")).strip()
                if not fname or fname.startswith("*") or ":" in fname or fname in seen or len(fname) < 3 or fname.isdigit():
                    continue
                seen.add(fname)
                valid_faculty.append(f)

        wb = openpyxl.Workbook()
        ws_dir = wb.active
        assert ws_dir is not None
        ws_dir.title = "Faculty Directory & Workload"
        
        banner_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
        header_fill = PatternFill(start_color="334155", end_color="334155", fill_type="solid")
        thin_border = Border(left=Side(style='thin', color='CBD5E1'), right=Side(style='thin', color='CBD5E1'), top=Side(style='thin', color='CBD5E1'), bottom=Side(style='thin', color='CBD5E1'))
        center = Alignment(horizontal="center", vertical="center")

        ws_dir.merge_cells("A1:E1")
        t = ws_dir.cell(row=1, column=1, value="VFSTR ACSE — ALL FACULTY TEACHING WORKLOAD DIRECTORY")
        t.font = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
        t.fill = banner_fill
        t.alignment = center

        hdrs = ["S.No", "Faculty Name", "Designation", "Assigned Hours / Week", "Max AICTE Cap"]
        for c_idx, h in enumerate(hdrs, start=1):
            c = ws_dir.cell(row=2, column=c_idx, value=h)
            c.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
            c.fill = header_fill
            c.alignment = center
            c.border = thin_border

        for idx, f_obj in enumerate(valid_faculty, start=1):
            fid = f_obj.get("id")
            fid_int = int(fid) if fid is not None and str(fid).isdigit() else None
            fname = str(f_obj.get("name") or "Faculty")
            desig = str(f_obj.get("designation") or "Assistant Professor")
            fac_tt = await TimetableService.get_faculty_timetable(db, faculty_id=fid_int, faculty_name=fname, version_id=version_id)
            assigned = fac_tt.get("assigned_hours", 0)
            max_h = fac_tt.get("max_hours_per_week", 16)

            row_vals = [idx, fname, desig, f"{assigned} hrs", f"{max_h} hrs"]
            for c_idx, val in enumerate(row_vals, start=1):
                c = ws_dir.cell(row=idx + 2, column=c_idx, value=val)
                c.font = Font(name="Calibri", size=9)
                c.alignment = Alignment(horizontal="left" if c_idx == 2 else "center", vertical="center")
                c.border = thin_border

        ws_dir.column_dimensions['A'].width = 8
        ws_dir.column_dimensions['B'].width = 30
        ws_dir.column_dimensions['C'].width = 25
        ws_dir.column_dimensions['D'].width = 20
        ws_dir.column_dimensions['E'].width = 16

        for f_obj in valid_faculty[:40]:
            fid = f_obj.get("id")
            fid_int = int(fid) if fid is not None and str(fid).isdigit() else None
            fname = str(f_obj.get("name") or "Faculty")
            import re
            name_part = fname.split()[-1] if len(fname.split()) > 1 else fname
            clean_name = re.sub(r'[\\/*?:\[\]]', '_', name_part).strip()
            sheet_title = f"{clean_name[:25]}" if clean_name else f"Fac_{fid}"
            if sheet_title in wb.sheetnames:
                sheet_title = f"{sheet_title}_{fid}"
            ws_f = wb.create_sheet(title=sheet_title)
            
            fac_tt = await TimetableService.get_faculty_timetable(db, faculty_id=fid_int, faculty_name=fname, version_id=version_id)
            entries = fac_tt.get("entries", [])
            desig = fac_tt.get("designation", "Assistant Professor")
            assigned = fac_tt.get("assigned_hours", 0)
            max_h = fac_tt.get("max_hours_per_week", 16)

            ws_f.merge_cells("A1:K1")
            c1 = ws_f.cell(row=1, column=1, value=f"{fname.upper()} ({desig}) — {assigned}/{max_h} hrs/week")
            c1.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            c1.fill = banner_fill
            c1.alignment = center

            for c_idx, h in enumerate(["Period", "1", "2", "BREAK", "3", "4", "5", "LUNCH", "6", "7", "8"], start=1):
                cell = ws_f.cell(row=2, column=c_idx, value=h)
                cell.font = Font(name="Calibri", size=9, bold=True)
                cell.fill = PatternFill(start_color="F1F5F9", fill_type="solid")
                cell.alignment = center
                cell.border = thin_border

            for r_idx, d in enumerate(["MON", "TUE", "WED", "THU", "FRI", "SAT"], start=3):
                d_cell = ws_f.cell(row=r_idx, column=1, value=d)
                d_cell.font = Font(name="Calibri", size=9, bold=True)
                d_cell.alignment = center
                d_cell.border = thin_border

                for p in range(1, 9):
                    col_target = p + 1
                    if p >= 3: col_target += 1
                    if p >= 6: col_target += 1

                    match = [e for e in entries if str(e.get("day", "")).upper()[:3] == d and int(e.get("period", 1)) == p]
                    cell = ws_f.cell(row=r_idx, column=col_target)
                    if match:
                        m = match[0]
                        subj = m.get("subject", "")
                        sec = m.get("section", "")
                        rm = m.get("room", "")
                        cell.value = f"{subj}\n{sec}\n({rm})" if rm else f"{subj}\n{sec}"
                        cell.font = Font(name="Calibri", size=8, bold=True)
                    else:
                        cell.value = "—"
                        cell.font = Font(name="Calibri", size=8)
                    cell.alignment = center
                    cell.border = thin_border

            ws_f.column_dimensions['A'].width = 10
            for c in ['B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K']:
                ws_f.column_dimensions[c].width = 14

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    @staticmethod
    async def _get_all_rooms(db: Any = None) -> List[Dict[str, Any]]:
        """Fetch all active room codes from DB or seed cache."""
        if db is not None:
            try:
                from sqlalchemy import select
                from app.models.room import Room
                res = await db.execute(
                    ExportService._scope_tenant(
                        select(Room).where(Room.is_available == True).order_by(Room.code),
                        Room,
                        db,
                    )
                )
                db_rooms = res.scalars().all()
                if db_rooms:
                    return [{"code": r.code, "room_type": r.room_type, "capacity": r.capacity} for r in db_rooms]
            except Exception:
                pass
        from app.core.seed_cache import get_seed_data
        seed = get_seed_data()
        rooms = seed.get("rooms", [])
        if rooms:
            return [{"code": r.get("code") or r.get("id"), "room_type": r.get("room_type", "classroom"), "capacity": r.get("capacity", 66)} for r in rooms]
        return []

    @staticmethod
    async def generate_single_room_pdf(db: Any = None, room_code: str = "601", version_id: int = 5) -> bytes:
        """Generate printable PDF timetable for a specific room or lab."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        from app.services.timetable_service import TimetableService
        rm_tt = await TimetableService.get_room_timetable(db, room_code=room_code, version_id=version_id)
        entries = rm_tt.get("entries", [])
        occupied = rm_tt.get("occupied_slots", len(entries))
        util_pct = rm_tt.get("utilization_pct", 0)

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=landscape(A4),
            rightMargin=20, leftMargin=20, topMargin=20, bottomMargin=20
        )
        styles = getSampleStyleSheet()
        elements = []

        title_style = ParagraphStyle(
            'RoomDocTitle', parent=styles['Heading1'],
            fontName='Helvetica-Bold', fontSize=13,
            textColor=colors.HexColor('#1E40AF'), alignment=1, spaceAfter=4
        )
        subtitle_style = ParagraphStyle(
            'RoomSubTitle', parent=styles['Normal'],
            fontName='Helvetica-Bold', fontSize=10,
            textColor=colors.HexColor('#334155'), alignment=1, spaceAfter=12
        )

        ver_label = f"V{version_id}"
        elements.append(Paragraph("VIGNAN'S FOUNDATION FOR SCIENCE, TECHNOLOGY & RESEARCH", title_style))
        elements.append(Paragraph(f"DEPARTMENT OF ACSE — VENUE OCCUPANCY SCHEDULE: <b>ROOM {room_code.upper()}</b> ({ver_label})", subtitle_style))

        row_periods = ["Period", "1", "2", "TEA BREAK", "3", "4", "5", "LUNCH BREAK", "6", "7", "8"]
        row_times = ["Day/Hour", "8:15-9:05", "9:05-09:55", "09:55 - 10:10", "10:10-11:00", "11:00-11:50", "11:50-12:40", "12:40 - 1:40", "1:40-2:30", "2:30-3:20", "3:20-4:05"]
        table_data = [row_periods, row_times]
        days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]

        for d in days:
            row = [d]
            for p in range(1, 9):
                if p == 3: row.append("TEA\nBREAK")
                if p == 6: row.append("LUNCH\nBREAK")
                match = [e for e in entries if str(e.get("day", "")).upper()[:3] == d and int(e.get("period", 1)) == p]
                if match:
                    m = match[0]
                    subj = m.get("subject", "")
                    sec = m.get("section", "")
                    fac = m.get("faculty", "")
                    fac_str = ", ".join(fac) if isinstance(fac, list) else str(fac or "")
                    if fac_str:
                        cell_text = f"{subj}\n{sec}\n({fac_str[:16]})"
                    else:
                        cell_text = f"{subj}\n{sec}"
                else:
                    cell_text = "FREE"
                row.append(cell_text)
            table_data.append(row)

        table = Table(table_data, colWidths=[62, 70, 70, 62, 70, 70, 70, 62, 70, 70, 70])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 1), colors.HexColor('#1E293B')),
            ('TEXTCOLOR', (0, 0), (-1, 1), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('FONTNAME', (0, 0), (-1, 1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 7.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BACKGROUND', (3, 2), (3, -1), colors.HexColor('#FEF3C7')),
            ('BACKGROUND', (7, 2), (7, -1), colors.HexColor('#F1F5F9')),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
        ]))
        elements.append(table)
        elements.append(Spacer(1, 10))
        elements.append(Paragraph(
            f"<b>Venue Utilization:</b> Room {room_code.upper()} • Occupied: <b>{occupied} / 48 slots/week ({util_pct}%)</b> • ACSE Department",
            styles['Normal']
        ))
        doc.build(elements)
        return buffer.getvalue()

    @staticmethod
    async def generate_single_room_excel(db: Any = None, room_code: str = "601", version_id: int = 5) -> bytes:
        """Generate Excel schedule workbook for a single room or lab."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        import openpyxl  # type: ignore
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side  # type: ignore
        from app.services.timetable_service import TimetableService

        rm_tt = await TimetableService.get_room_timetable(db, room_code=room_code, version_id=version_id)
        entries = rm_tt.get("entries", [])
        occupied = rm_tt.get("occupied_slots", len(entries))
        util_pct = rm_tt.get("utilization_pct", 0)

        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        import re
        safe_rm = re.sub(r'[\\/*?:\[\]]', '_', room_code).strip()
        ws.title = f"Room {safe_rm.upper()[:20]}"

        banner_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
        header_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
        thin_border = Border(left=Side(style='thin', color='CBD5E1'), right=Side(style='thin', color='CBD5E1'), top=Side(style='thin', color='CBD5E1'), bottom=Side(style='thin', color='CBD5E1'))
        center = Alignment(horizontal="center", vertical="center", wrap_text=True)

        ws.merge_cells("A1:K1")
        t1 = ws.cell(row=1, column=1, value=f"VFSTR ACSE — VENUE TIMETABLE: ROOM {room_code.upper()}")
        t1.font = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
        t1.fill = banner_fill
        t1.alignment = center

        ws.merge_cells("A2:K2")
        t2 = ws.cell(row=2, column=1, value=f"Weekly Occupancy: {occupied}/48 Slots ({util_pct}%) • Department of ACSE")
        t2.font = Font(name="Calibri", size=10, bold=True, color="334155")
        t2.alignment = center

        period_headers = ["Period", "1", "2", "BREAK", "3", "4", "5", "LUNCH", "6", "7", "8"]
        time_headers = ["Day/Hour", "8:15-9:05", "9:05-9:55", "09:55-10:10", "10:10-11:00", "11:00-11:50", "11:50-12:40", "12:40-13:40", "13:40-14:30", "14:30-15:20", "15:20-16:05"]
        
        for c_idx, h in enumerate(period_headers, start=1):
            cell = ws.cell(row=3, column=c_idx, value=h)
            cell.font = Font(name="Calibri", size=9, bold=True)
            cell.fill = header_fill
            cell.alignment = center
            cell.border = thin_border

        for c_idx, h in enumerate(time_headers, start=1):
            cell = ws.cell(row=4, column=c_idx, value=h)
            cell.font = Font(name="Calibri", size=9, bold=True)
            cell.border = thin_border
            cell.alignment = center

        days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
        for r_idx, d in enumerate(days, start=5):
            d_cell = ws.cell(row=r_idx, column=1, value=d)
            d_cell.font = Font(name="Calibri", size=9, bold=True)
            d_cell.alignment = center
            d_cell.border = thin_border

            for p in range(1, 9):
                col_target = p + 1
                if p >= 3: col_target += 1
                if p >= 6: col_target += 1

                match = [e for e in entries if str(e.get("day", "")).upper()[:3] == d and int(e.get("period", 1)) == p]
                if match:
                    m = match[0]
                    subj = m.get("subject", "")
                    sec = m.get("section", "")
                    fac = m.get("faculty", "")
                    fac_str = ", ".join(fac) if isinstance(fac, list) else str(fac or "")
                    cell_val = f"{subj}\n{sec}\n({fac_str[:15]})" if fac_str else f"{subj}\n{sec}"
                    cell_font = Font(name="Calibri", size=8.5, bold=True)
                else:
                    cell_val = "FREE"
                    cell_font = Font(name="Calibri", size=8.5)
                cell = ws.cell(row=r_idx, column=col_target, value=cell_val)
                cell.font = cell_font
                cell.alignment = center
                cell.border = thin_border

        ws.merge_cells("D5:D10")
        b = ws.cell(row=5, column=4, value="B\nR\nE\nA\nK")
        b.font = Font(name="Calibri", size=9, bold=True)
        b.fill = PatternFill(start_color="FEF3C7", fill_type="solid")
        b.alignment = center
        for r in range(5, 11): ws.cell(row=r, column=4).border = thin_border

        ws.merge_cells("H5:H10")
        l = ws.cell(row=5, column=8, value="L\nU\nN\nC\nH")
        l.font = Font(name="Calibri", size=9, bold=True)
        l.fill = PatternFill(start_color="F1F5F9", fill_type="solid")
        l.alignment = center
        for r in range(5, 11): ws.cell(row=r, column=8).border = thin_border

        ws.column_dimensions['A'].width = 12
        for c in ['B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K']:
            ws.column_dimensions[c].width = 15

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    @staticmethod
    async def generate_all_rooms_pdf(db: Any = None, version_id: int = 5) -> bytes:
        """Generate printable multi-page PDF containing weekly occupancy for all department rooms & labs."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        from app.services.timetable_service import TimetableService
        all_rooms = await ExportService._get_all_rooms(db)
        all_tt = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        all_entries = all_tt.get("entries", [])

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=landscape(A4),
            rightMargin=20, leftMargin=20, topMargin=20, bottomMargin=20
        )
        styles = getSampleStyleSheet()
        elements = []

        title_style = ParagraphStyle(
            'RoomDocTitle', parent=styles['Heading1'],
            fontName='Helvetica-Bold', fontSize=13,
            textColor=colors.HexColor('#1E40AF'), alignment=1, spaceAfter=4
        )
        subtitle_style = ParagraphStyle(
            'RoomSubTitle', parent=styles['Normal'],
            fontName='Helvetica-Bold', fontSize=10,
            textColor=colors.HexColor('#334155'), alignment=1, spaceAfter=12
        )

        ver_label = f"V{version_id}"
        row_periods = ["Period", "1", "2", "TEA BREAK", "3", "4", "5", "LUNCH BREAK", "6", "7", "8"]
        row_times = ["Day/Hour", "8:15-9:05", "9:05-09:55", "09:55 - 10:10", "10:10-11:00", "11:00-11:50", "11:50-12:40", "12:40 - 1:40", "1:40-2:30", "2:30-3:20", "3:20-4:05"]
        days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]

        total_r = len(all_rooms)
        for idx, r_obj in enumerate(all_rooms):
            rcode = str(r_obj.get("code", "")).strip()
            if not rcode: continue
            
            entries = [e for e in all_entries if str(e.get("room", "")).strip().upper() == rcode.upper()]
            occupied = len(entries)
            util_pct = round((occupied / 48.0) * 100, 1)

            elements.append(Paragraph("VIGNAN'S FOUNDATION FOR SCIENCE, TECHNOLOGY & RESEARCH", title_style))
            elements.append(Paragraph(f"DEPARTMENT OF ACSE — VENUE OCCUPANCY SCHEDULE: <b>ROOM {rcode.upper()}</b> ({ver_label})", subtitle_style))

            table_data = [row_periods, row_times]
            for d in days:
                row = [d]
                for p in range(1, 9):
                    if p == 3: row.append("TEA\nBREAK")
                    if p == 6: row.append("LUNCH\nBREAK")
                    match = [e for e in entries if str(e.get("day", "")).upper()[:3] == d and int(e.get("period", 1)) == p]
                    if match:
                        m = match[0]
                        subj = m.get("subject", "")
                        sec = m.get("section", "")
                        fac = m.get("faculty", "")
                        fac_str = ", ".join(fac) if isinstance(fac, list) else str(fac or "")
                        cell_text = f"{subj}\n{sec}\n({fac_str[:15]})" if fac_str else f"{subj}\n{sec}"
                    else:
                        cell_text = "FREE"
                    row.append(cell_text)
                table_data.append(row)

            table = Table(table_data, colWidths=[62, 70, 70, 62, 70, 70, 70, 62, 70, 70, 70])
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 1), colors.HexColor('#1E293B')),
                ('TEXTCOLOR', (0, 0), (-1, 1), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('FONTNAME', (0, 0), (-1, 1), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 7.5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
                ('TOPPADDING', (0, 0), (-1, -1), 3),
                ('BACKGROUND', (3, 2), (3, -1), colors.HexColor('#FEF3C7')),
                ('BACKGROUND', (7, 2), (7, -1), colors.HexColor('#F1F5F9')),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
            ]))
            elements.append(table)
            elements.append(Spacer(1, 10))
            elements.append(Paragraph(
                f"<b>Venue Utilization:</b> Room {rcode.upper()} • Occupied: <b>{occupied} / 48 slots/week ({util_pct}%)</b> • ACSE Department",
                styles['Normal']
            ))

            if idx < total_r - 1:
                elements.append(PageBreak())

        doc.build(elements)
        return buffer.getvalue()

    @staticmethod
    async def generate_all_rooms_excel(db: Any = None, version_id: int = 5) -> bytes:
        """Generate Excel workbook containing schedules and utilization for all rooms."""
        await ExportService._require_legacy_6x8_export_calendar(db, version_id)
        import openpyxl  # type: ignore
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side  # type: ignore
        from app.services.timetable_service import TimetableService

        all_rooms = await ExportService._get_all_rooms(db)
        all_tt = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        all_entries = all_tt.get("entries", [])

        wb = openpyxl.Workbook()
        ws_util = wb.active
        assert ws_util is not None
        ws_util.title = "Room Utilization Matrix"

        banner_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
        header_fill = PatternFill(start_color="334155", end_color="334155", fill_type="solid")
        thin_border = Border(left=Side(style='thin', color='CBD5E1'), right=Side(style='thin', color='CBD5E1'), top=Side(style='thin', color='CBD5E1'), bottom=Side(style='thin', color='CBD5E1'))
        center = Alignment(horizontal="center", vertical="center")

        ws_util.merge_cells("A1:G1")
        t = ws_util.cell(row=1, column=1, value=f"VFSTR ACSE — ALL ROOMS UTILIZATION & OCCUPANCY (Version V{version_id})")
        t.font = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
        t.fill = banner_fill
        t.alignment = center

        hdrs = ["Room Code", "Type", "Capacity", "Occupied Slots / Week", "Total Slots", "Utilization %", "Status"]
        for c_idx, h in enumerate(hdrs, start=1):
            c = ws_util.cell(row=2, column=c_idx, value=h)
            c.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
            c.fill = header_fill
            c.alignment = center
            c.border = thin_border

        for idx, r_obj in enumerate(all_rooms, start=1):
            rcode = str(r_obj.get("code", "")).strip()
            rtype = str(r_obj.get("room_type", "Classroom")).replace("_", " ").title()
            cap = r_obj.get("capacity", 66)
            entries = [e for e in all_entries if str(e.get("room", "")).strip().upper() == rcode.upper()]
            occupied = len(entries)
            pct = round((occupied / 48.0) * 100, 1)
            status = "High Demand" if pct >= 75 else ("Optimal" if pct >= 40 else "Underutilized")

            row_vals = [rcode, rtype, cap, occupied, 48, f"{pct}%", status]
            for c_idx, val in enumerate(row_vals, start=1):
                c = ws_util.cell(row=idx + 2, column=c_idx, value=val)
                c.font = Font(name="Calibri", size=9)
                c.alignment = center
                c.border = thin_border

        ws_util.column_dimensions['A'].width = 14
        ws_util.column_dimensions['B'].width = 18
        ws_util.column_dimensions['C'].width = 12
        ws_util.column_dimensions['D'].width = 22
        ws_util.column_dimensions['E'].width = 14
        ws_util.column_dimensions['F'].width = 16
        ws_util.column_dimensions['G'].width = 16

        # Individual room tabs
        for r_obj in all_rooms:
            rcode = str(r_obj.get("code", "")).strip()
            if not rcode: continue
            entries = [e for e in all_entries if str(e.get("room", "")).strip().upper() == rcode.upper()]
            occupied = len(entries)
            pct = round((occupied / 48.0) * 100, 1)

            ws_r = wb.create_sheet(title=f"Room {rcode[:25]}")
            ws_r.merge_cells("A1:K1")
            t1 = ws_r.cell(row=1, column=1, value=f"ROOM {rcode.upper()} SCHEDULE — Occupancy: {occupied}/48 ({pct}%)")
            t1.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            t1.fill = banner_fill
            t1.alignment = center

            for c_idx, h in enumerate(["Period", "1", "2", "BREAK", "3", "4", "5", "LUNCH", "6", "7", "8"], start=1):
                cell = ws_r.cell(row=2, column=c_idx, value=h)
                cell.font = Font(name="Calibri", size=9, bold=True)
                cell.fill = PatternFill(start_color="F1F5F9", fill_type="solid")
                cell.alignment = center
                cell.border = thin_border

            for r_idx, d in enumerate(["MON", "TUE", "WED", "THU", "FRI", "SAT"], start=3):
                d_cell = ws_r.cell(row=r_idx, column=1, value=d)
                d_cell.font = Font(name="Calibri", size=9, bold=True)
                d_cell.alignment = center
                d_cell.border = thin_border

                for p in range(1, 9):
                    col_target = p + 1
                    if p >= 3: col_target += 1
                    if p >= 6: col_target += 1

                    match = [e for e in entries if str(e.get("day", "")).upper()[:3] == d and int(e.get("period", 1)) == p]
                    cell = ws_r.cell(row=r_idx, column=col_target)
                    if match:
                        m = match[0]
                        subj = m.get("subject", "")
                        sec = m.get("section", "")
                        cell.value = f"{subj}\n{sec}"
                        cell.font = Font(name="Calibri", size=8.5, bold=True)
                    else:
                        cell.value = "FREE"
                        cell.font = Font(name="Calibri", size=8.5)
                    cell.alignment = center
                    cell.border = thin_border

            ws_r.column_dimensions['A'].width = 10
            for c in ['B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K']:
                ws_r.column_dimensions[c].width = 14

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
