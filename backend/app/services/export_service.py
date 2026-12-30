import io
import base64
import re
from typing import Dict, Any, List, Optional
from reportlab.lib.pagesizes import A4, landscape, portrait  # type: ignore
from app.core.security_mitigations import apply_pillow_imagemath_mitigation as _apply_pillow_mitigation
_apply_pillow_mitigation()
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

    @staticmethod
    def _parse_configured_year_level(value: Any) -> Optional[int]:
        """Parse a positive persisted year level without imposing a program-length cap."""
        requested = re.sub(r"[_-]+", " ", str(value or "").strip().upper())
        requested = " ".join(requested.split())
        named_levels = {
            "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6,
            "FIRST": 1, "SECOND": 2, "THIRD": 3, "FOURTH": 4,
            "FIFTH": 5, "SIXTH": 6,
        }
        named_token = requested
        if named_token.startswith("YEAR "):
            named_token = named_token[5:].strip()
        if named_token.endswith(" YEAR"):
            named_token = named_token[:-5].strip()
        if named_token in named_levels:
            return named_levels[named_token]

        match = re.fullmatch(r"(?:YEAR\s*)?([1-9][0-9]*)(ST|ND|RD|TH)?(?:\s*YEAR)?", requested)
        if match is None:
            return None
        level = int(match.group(1))
        suffix = match.group(2)
        if suffix:
            expected_suffix = (
                "TH" if 10 <= level % 100 <= 13
                else {1: "ST", 2: "ND", 3: "RD"}.get(level % 10, "TH")
            )
            if suffix != expected_suffix:
                return None
        return level

    @classmethod
    def _scope_tenant(cls, stmt: Any, model: Any, db: Any) -> Any:
        inst_id = cls._tenant_id(db)
        if inst_id is not None and hasattr(model, "institution_id"):
            return stmt.where(model.institution_id == inst_id)
        return stmt

    @staticmethod
    def _cohort_group_key(branch_id: int, academic_year_id: int, year_level: int, shift_code: Optional[str]) -> str:
        """Build an opaque stable key from persisted cohort dimensions, never display names."""
        shift_token = "missing"
        if shift_code is not None:
            encoded = base64.urlsafe_b64encode(str(shift_code).strip().upper().encode("utf-8")).decode("ascii").rstrip("=")
            shift_token = f"code-{encoded}"
        return f"b{int(branch_id)}-y{int(academic_year_id)}-l{int(year_level)}-{shift_token}"

    @staticmethod
    def _parse_cohort_group_key(cohort_key: str) -> Optional[tuple[int, int, int, Optional[str]]]:
        """Parse a generated cohort key; reject display-name and legacy aliases."""
        match = re.fullmatch(
            r"b([1-9][0-9]*)-y([1-9][0-9]*)-l([1-9][0-9]*)-(missing|code-([A-Za-z0-9_-]+))",
            str(cohort_key or ""),
        )
        if match is None:
            return None
        branch_id, academic_year_id, year_level = (int(match.group(index)) for index in (1, 2, 3))
        token = match.group(4)
        if token == "missing":
            shift_code = None
        else:
            encoded = match.group(5)
            try:
                raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode("utf-8")
            except (ValueError, UnicodeDecodeError):
                return None
            shift_code = raw.strip().upper()
            if not shift_code or len(shift_code) > 20:
                return None
        return branch_id, academic_year_id, year_level, shift_code

    @classmethod
    async def list_cohort_groups(cls, db: Any, version_id: int) -> List[Dict[str, Any]]:
        """List configured branch/year/level/shift cohorts for one tenant version."""
        from fastapi import HTTPException
        from sqlalchemy import and_, select
        from app.models.academic_year import AcademicYear
        from app.models.branch import Branch
        from app.models.campus import SectionProfile
        from app.models.section import Section
        from app.models.timetable import TimetableVersion

        institution_id = cls._tenant_id(db)
        if institution_id is None:
            raise HTTPException(status_code=401, detail="An authenticated institution context is required to list export cohorts.")
        version_year_id = (await db.execute(
            select(TimetableVersion.academic_year_id).where(
                TimetableVersion.id == int(version_id),
                TimetableVersion.institution_id == institution_id,
            )
        )).scalar_one_or_none()
        if version_year_id is None:
            raise HTTPException(status_code=404, detail="Timetable version not found for this institution.")

        rows = (await db.execute(
            select(
                Section.id,
                Section.name,
                Section.year_level,
                Branch.id,
                Branch.code,
                Branch.name,
                AcademicYear.id,
                AcademicYear.year,
                AcademicYear.semester,
                AcademicYear.label,
                SectionProfile.shift_code,
            )
            .join(Branch, and_(Branch.id == Section.branch_id, Branch.institution_id == Section.institution_id))
            .join(AcademicYear, and_(AcademicYear.id == Section.academic_year_id, AcademicYear.institution_id == Section.institution_id))
            .outerjoin(SectionProfile, and_(SectionProfile.section_id == Section.id, SectionProfile.institution_id == Section.institution_id))
            .where(
                Section.institution_id == institution_id,
                Section.academic_year_id == int(version_year_id),
                Section.is_active.is_(True),
            )
            .order_by(Branch.code, Section.year_level, Section.label, Section.id)
        )).all()

        grouped: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            section_id, section_name, level, branch_id, branch_code, branch_name, year_id, year, semester, year_label, raw_shift = row
            shift_code = str(raw_shift).strip().upper() if raw_shift is not None else None
            key = cls._cohort_group_key(branch_id, year_id, level, shift_code)
            period_label = str(year_label or f"{year} Semester {semester}")
            branch_label = str(branch_code or branch_name or f"Branch {branch_id}")
            group = grouped.setdefault(key, {
                "key": key,
                "label": f"{branch_label} · {period_label} · Year {level} · {shift_code or 'Shift not assigned'}",
                "branch_id": int(branch_id),
                "branch_code": str(branch_code or ""),
                "branch_name": str(branch_name or ""),
                "academic_year_id": int(year_id),
                "academic_year": period_label,
                "year_level": int(level),
                "shift_code": shift_code,
                "section_ids": [],
                "sections": [],
            })
            group["section_ids"].append(int(section_id))
            group["sections"].append(str(section_name))
        return [
            {**group, "sections_count": len(group["section_ids"])}
            for group in grouped.values()
        ]

    @classmethod
    async def _resolve_cohort_export_group(cls, db: Any, cohort_key: str, version_id: int) -> Dict[str, Any]:
        from fastapi import HTTPException
        from sqlalchemy import or_, select
        from app.models.campus import CalendarShift
        from app.models.timetable import TimetableVersion

        parsed = cls._parse_cohort_group_key(cohort_key)
        if parsed is None:
            raise HTTPException(status_code=404, detail="Export cohort was not found. Reload the cohort list for the selected timetable version.")
        branch_id, academic_year_id, year_level, shift_code = parsed
        institution_id = cls._tenant_id(db)
        if institution_id is None:
            raise HTTPException(status_code=401, detail="An authenticated institution context is required for cohort export.")
        version = (await db.execute(
            select(TimetableVersion).where(
                TimetableVersion.id == int(version_id),
                TimetableVersion.institution_id == institution_id,
            )
        )).scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Timetable version not found for this institution.")
        if int(version.academic_year_id) != academic_year_id:
            raise HTTPException(status_code=409, detail="The selected export cohort belongs to a different academic period. Reload cohorts for this timetable version.")
        if shift_code is None:
            raise HTTPException(status_code=409, detail="This cohort has sections without an assigned shift. Assign and verify each section's shift before exporting.")

        registered_shift = (await db.execute(
            select(CalendarShift.id).where(
                CalendarShift.institution_id == institution_id,
                CalendarShift.code == shift_code,
                CalendarShift.is_active.is_(True),
                or_(CalendarShift.academic_year_id == academic_year_id, CalendarShift.academic_year_id.is_(None)),
            ).order_by(CalendarShift.academic_year_id.is_(None))
        )).scalars().first()
        if registered_shift is None:
            raise HTTPException(status_code=409, detail=f"Shift {shift_code} is not registered and active for this academic period.")

        groups = await cls.list_cohort_groups(db, version_id)
        group = next((item for item in groups if item["key"] == cohort_key), None)
        if group is None or group["branch_id"] != branch_id or group["year_level"] != year_level or group["shift_code"] != shift_code:
            raise HTTPException(status_code=404, detail="Export cohort no longer matches active section configuration.")
        if not group["section_ids"]:
            raise HTTPException(status_code=404, detail="No active sections are configured for this cohort.")
        return group

    @staticmethod
    def _version_section_shift_map(rows: Any, section_ids: Any) -> Dict[int, str]:
        """Derive section shifts from the slots saved on a timetable version."""
        expected = {int(section_id) for section_id in section_ids}
        shifts_by_section: Dict[int, set[str]] = {}
        for section_id, raw_shift in rows:
            section_id = int(section_id)
            shift = str(raw_shift or "").strip().upper()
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

    @classmethod
    async def _load_version_export_context(cls, db: Any, version_id: Optional[int]) -> Dict[str, Any]:
        """Resolve tenant-owned version entries, section identities, shifts and calendars for exports."""
        from fastapi import HTTPException
        from sqlalchemy import and_, select
        from app.models.section import Section
        from app.models.time_slot import TimeSlot
        from app.models.timetable import TimetableEntry, TimetableVersion
        from app.services.timetable_service import TimetableService

        institution_id = cls._tenant_id(db)
        if db is None or institution_id is None:
            raise HTTPException(status_code=401, detail="An authenticated institution context is required for timetable export.")
        if version_id is None or int(version_id) < 1:
            raise HTTPException(status_code=422, detail="A valid timetable version is required for export.")

        version = (await db.execute(
            select(TimetableVersion).where(
                TimetableVersion.id == int(version_id),
                TimetableVersion.institution_id == institution_id,
            )
        )).scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Timetable version not found for this institution.")

        persisted_rows = (await db.execute(
            select(TimetableEntry.id, TimetableEntry.section_id, TimeSlot.shift_code)
            .join(
                TimeSlot,
                and_(
                    TimeSlot.id == TimetableEntry.time_slot_id,
                    TimeSlot.institution_id == TimetableEntry.institution_id,
                ),
            )
            .where(
                TimetableEntry.institution_id == institution_id,
                TimetableEntry.timetable_version_id == int(version.id),
            )
            .order_by(TimetableEntry.id)
        )).all()
        if not persisted_rows:
            raise HTTPException(status_code=404, detail="The selected timetable version has no persisted entries to export.")

        persisted_entry_section = {int(row[0]): int(row[1]) for row in persisted_rows}
        section_ids = set(persisted_entry_section.values())
        try:
            shift_by_section_id = cls._version_section_shift_map(
                [(row[1], row[2]) for row in persisted_rows],
                section_ids,
            )
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "EXPORT_SECTION_SHIFT_INVALID", "message": str(exc), "version_id": int(version.id)},
            ) from exc

        section_rows = (await db.execute(
            select(Section.id, Section.name, Section.year_level)
            .where(
                Section.institution_id == institution_id,
                Section.academic_year_id == int(version.academic_year_id),
                Section.id.in_(sorted(section_ids)),
            )
            .order_by(Section.id)
        )).all()
        sections = {
            int(row[0]): {"id": int(row[0]), "name": str(row[1] or "").strip(), "year_level": row[2]}
            for row in section_rows
        }
        if set(sections) != section_ids or any(not section["name"] for section in sections.values()):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "EXPORT_SECTION_VERSION_SCOPE_MISMATCH",
                    "message": "One or more version entries reference a section outside this institution and academic period.",
                    "version_id": int(version.id),
                },
            )

        timetable_result = await TimetableService.get_version_timetable(
            db,
            version_id=int(version.id),
            section_name="ALL",
            bypass_cache=True,
        )
        if (
            timetable_result.get("institution_id") != institution_id
            or int(timetable_result.get("version_id") or 0) != int(version.id)
        ):
            raise HTTPException(status_code=409, detail="The timetable read did not resolve to the selected institution version.")
        entries = timetable_result.get("entries") or []
        returned_ids = {int(entry["id"]) for entry in entries if entry.get("id") is not None}
        if returned_ids != set(persisted_entry_section) or len(entries) != len(persisted_entry_section):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "EXPORT_VERSION_READBACK_MISMATCH",
                    "message": "The timetable readback does not match persisted entries for the selected version.",
                    "version_id": int(version.id),
                },
            )

        for entry in entries:
            entry_id = int(entry["id"])
            section_id = int(entry.get("section_id"))
            if persisted_entry_section.get(entry_id) != section_id or section_id not in sections:
                raise HTTPException(status_code=409, detail="A timetable readback entry has a different persisted section identity.")
            entry["section_id"] = section_id
            entry["section"] = sections[section_id]["name"]
            entry["shift_code"] = shift_by_section_id[section_id]

        from parser.excel_exporter import ExcelTimetableExporter

        layouts: Dict[str, Dict[str, Any]] = {}
        title_banner = None
        for shift_code in sorted(set(shift_by_section_id.values())):
            layout_meta = await cls._load_tenant_calendar_layout(
                db,
                version_id=int(version.id),
                shift_code=shift_code,
            )
            title_banner = title_banner or layout_meta.get("title_banner")
            raw_calendars = layout_meta.get("shift_calendars") or {}
            if raw_calendars:
                normalized = {str(code).strip().upper(): calendar for code, calendar in raw_calendars.items()}
                calendar = normalized.get(shift_code)
            else:
                layout_shift = str(layout_meta.get("shift_code") or "").strip().upper()
                calendar = {
                    "operating_days": layout_meta.get("operating_days"),
                    "time_slots": layout_meta.get("time_slots"),
                } if layout_shift == shift_code else None
            if (
                not isinstance(calendar, dict)
                or not isinstance(calendar.get("operating_days"), list)
                or not calendar["operating_days"]
                or not isinstance(calendar.get("time_slots"), list)
                or not calendar["time_slots"]
            ):
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "EXPORT_SHIFT_CALENDAR_UNAVAILABLE",
                        "message": f"The selected version has no usable saved calendar for shift {shift_code}.",
                        "version_id": int(version.id),
                        "shift_code": shift_code,
                    },
                )
            grid = ExcelTimetableExporter()._resolve_grid_layout(calendar)
            if not grid.get("is_custom") or not grid.get("period_mapping"):
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "EXPORT_SHIFT_CALENDAR_UNAVAILABLE",
                        "message": f"The saved calendar for shift {shift_code} has no explicit teaching-period layout.",
                        "version_id": int(version.id),
                        "shift_code": shift_code,
                    },
                )
            layouts[shift_code] = calendar

        return {
            "institution_id": institution_id,
            "version_id": int(version.id),
            "version_label": str(version.version_label or version.id),
            "academic_year_id": int(version.academic_year_id),
            "title_banner": title_banner or "Institution Timetable",
            "sections": sections,
            "section_shift_by_id": shift_by_section_id,
            "shift_calendars": layouts,
            "entries": entries,
        }

    @staticmethod
    def _pdf_timetable_grid(layout: Dict[str, Any], entries: List[Dict[str, Any]], *, empty_label: str = "FREE") -> Table:
        """Build a PDF grid from the same dynamic calendar layout used by Excel export."""
        from fastapi import HTTPException

        days = list(layout.get("days") or [])
        period_headers = list(layout.get("period_headers") or [])
        time_headers = list(layout.get("time_subheaders") or [])
        period_columns = {int(period): int(column) for period, column in layout.get("period_mapping", [])}
        if not days or not period_columns or len(period_headers) != len(time_headers):
            raise HTTPException(status_code=422, detail="The saved export calendar cannot be rendered as a timetable grid.")

        cells: Dict[tuple[str, int], List[str]] = {}
        for entry in entries:
            raw_period = entry.get("period")
            if raw_period is None:
                continue
            try:
                period = int(raw_period)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=422, detail="A saved timetable entry has an invalid period coordinate.") from exc
            day = str(entry.get("day") or "").strip().upper()[:3]
            if day not in days or period not in period_columns:
                raise HTTPException(
                    status_code=409,
                    detail={"code": "EXPORT_ENTRY_OUTSIDE_CALENDAR", "day": day, "period": period},
                )
            text = str(entry.get("export_cell") or "").strip()
            if text:
                cells.setdefault((day, period), []).append(text)

        table_data = [
            ["Day", *period_headers[1:]],
            ["", *time_headers[1:]],
        ]
        break_values = {int(column) - 1: str(label or "BREAK") for column, label in layout.get("break_cols", [])}
        for day in days:
            row: List[str] = [day] + [empty_label] * (len(period_headers) - 1)
            for column, label in break_values.items():
                if 0 <= column < len(row):
                    row[column] = label
            for period, column in period_columns.items():
                row[column - 1] = "\n".join(cells.get((day, period), [empty_label]))
            table_data.append(row)

        page_width = landscape(A4)[0] - 40
        first_width = 48
        remaining_columns = max(1, len(table_data[0]) - 1)
        other_width = max(24, (page_width - first_width) / remaining_columns)
        table = Table(table_data, colWidths=[first_width, *([other_width] * remaining_columns)], repeatRows=2)
        style = [
            ("BACKGROUND", (0, 0), (-1, 1), colors.HexColor("#1E293B")),
            ("TEXTCOLOR", (0, 0), (-1, 1), colors.whitesmoke),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("FONTNAME", (0, 0), (-1, 1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ]
        for column, label in break_values.items():
            fill = "#FEF3C7" if any(token in label.upper() for token in ("BREAK", "TEA", "PRAYER")) else "#E2E8F0"
            style.append(("BACKGROUND", (column, 2), (column, -1), colors.HexColor(fill)))
        table.setStyle(TableStyle(style))
        return table

    @staticmethod
    def _export_cell(entry: Dict[str, Any], purpose: str) -> str:
        subject = str(entry.get("subject") or "").strip()
        section = str(entry.get("section") or "").strip()
        room = str(entry.get("room") or "").strip()
        faculty = entry.get("faculty")
        faculty_text = ", ".join(str(name) for name in faculty if name) if isinstance(faculty, list) else str(faculty or "").strip()
        values = {
            "section": [subject, room, faculty_text],
            "faculty": [subject, section, room],
            "room": [subject, section, faculty_text],
        }.get(purpose)
        if values is None:
            raise ValueError(f"Unsupported export cell purpose {purpose}")
        return "\n".join(value for value in values if value)

    @staticmethod
    def _group_export_entries_by_shift(entries: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for entry in entries:
            shift = str(entry.get("shift_code") or "").strip().upper()
            if not shift:
                from fastapi import HTTPException
                raise HTTPException(status_code=422, detail="A timetable entry has no saved shift identity.")
            grouped.setdefault(shift, []).append(entry)
        return grouped

    @classmethod
    def _export_excel_grid_sheet(
        cls,
        workbook: Any,
        title: str,
        shift_code: str,
        entries: List[Dict[str, Any]],
        layout_meta: Dict[str, Any],
        *,
        purpose: str,
    ) -> Any:
        """Add a shift-scoped resource grid, merging coincident assignments into one visible cell."""
        from fastapi import HTTPException
        import openpyxl
        from parser.excel_exporter import ExcelTimetableExporter

        calendar = layout_meta["shift_calendars"].get(shift_code)
        if not isinstance(calendar, dict):
            raise HTTPException(status_code=422, detail=f"Shift calendar {shift_code} is unavailable for export.")
        exporter = ExcelTimetableExporter(title_banner=layout_meta.get("title_banner"))
        grid = exporter._resolve_grid_layout(calendar)
        if not grid.get("is_custom") or not grid.get("period_mapping"):
            raise HTTPException(status_code=422, detail=f"Shift calendar {shift_code} cannot be rendered without a fixed-grid fallback.")

        cells: Dict[tuple[str, int], List[str]] = {}
        for entry in entries:
            if entry.get("period") is None:
                continue
            day = str(entry.get("day") or "").strip().upper()[:3]
            try:
                period = int(entry["period"])
            except (KeyError, TypeError, ValueError) as exc:
                raise HTTPException(status_code=422, detail="A timetable entry has an invalid period coordinate.") from exc
            if day not in grid["days"] or period not in {int(item[0]) for item in grid["period_mapping"]}:
                raise HTTPException(status_code=409, detail={"code": "EXPORT_ENTRY_OUTSIDE_CALENDAR", "day": day, "period": period, "shift_code": shift_code})
            text = cls._export_cell(entry, purpose)
            if text:
                cells.setdefault((day, period), []).append(text)

        slots = [
            {"section": title, "day": day, "period": period, "subject": "\n---\n".join(values), "span_periods": 1}
            for (day, period), values in cells.items()
        ]
        sheet = workbook.create_sheet(title=exporter._sanitize_sheet_title(title, workbook.sheetnames))
        exporter._write_section_block(sheet, 2, title, slots, layout=grid)
        return sheet

    @classmethod
    async def _load_export_faculty_records(cls, db: Any, context: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
        from fastapi import HTTPException
        from sqlalchemy import select
        from app.models.faculty import Faculty

        faculty_ids: set[int] = set()
        for entry in context["entries"]:
            raw_ids = entry.get("faculty_ids") or []
            if not isinstance(raw_ids, list):
                raw_ids = [raw_ids]
            for raw_id in raw_ids:
                try:
                    faculty_ids.add(int(raw_id))
                except (TypeError, ValueError) as exc:
                    raise HTTPException(status_code=409, detail="A version entry has an invalid faculty ID binding.") from exc
        if not faculty_ids:
            raise HTTPException(status_code=404, detail="The selected timetable version has no persisted faculty assignments.")

        rows = (await db.execute(
            select(Faculty).where(
                Faculty.institution_id == context["institution_id"],
                Faculty.id.in_(sorted(faculty_ids)),
            ).order_by(Faculty.name, Faculty.id)
        )).scalars().all()
        records = {
            int(row.id): {
                "id": int(row.id),
                "name": str(row.name or "").strip(),
                "designation": str(row.designation or "").strip(),
                "max_hours_per_week": int(row.max_hours_per_week or 0),
            }
            for row in rows
        }
        if set(records) != faculty_ids or any(not item["name"] for item in records.values()):
            raise HTTPException(status_code=409, detail="One or more version faculty IDs do not resolve to tenant-owned faculty records.")
        return records

    @classmethod
    async def _load_export_room_records(cls, db: Any, context: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
        from fastapi import HTTPException
        from sqlalchemy import select
        from app.models.room import Room

        result = await db.execute(
            select(Room).where(Room.institution_id == context["institution_id"]).order_by(Room.code, Room.id)
        )
        rows = result.scalars().all()
        if not rows:
            raise HTTPException(status_code=404, detail="No tenant-owned rooms are configured for export.")
        all_records = {
            int(row.id): {
                "id": int(row.id),
                "code": str(row.code or "").strip(),
                "room_type": str(row.room_type or "Classroom"),
                "capacity": int(row.capacity or 0),
            }
            for row in rows
        }
        if any(not item["code"] for item in all_records.values()):
            raise HTTPException(status_code=409, detail="A tenant room has no persisted room code.")
        referenced_ids = {int(entry["room_id"]) for entry in context["entries"] if entry.get("room_id") is not None}
        if not referenced_ids <= set(all_records):
            raise HTTPException(status_code=409, detail="One or more scheduled room IDs do not resolve to this institution.")
        unbound_room_names = [
            str(entry.get("room") or "").strip()
            for entry in context["entries"]
            if entry.get("room_id") is None and str(entry.get("room") or "").strip()
        ]
        if unbound_room_names:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "EXPORT_ROOM_IDENTITY_UNBOUND",
                    "message": "Some timetable entries have room display text without a persisted room ID.",
                },
            )
        return all_records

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
    async def _require_legacy_6x8_export_calendar(
        cls,
        db: Any,
        version_id: int,
        shift_code: Optional[str] = None,
    ) -> None:
        """Fail closed before rendering a fixed MON-SAT/P1-P8 export template."""
        if db is None:
            from fastapi import HTTPException
            raise HTTPException(
                status_code=401,
                detail="An authenticated institution context is required for database-backed export.",
            )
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
        raw_snapshot = version.period_config_snapshot
        if shift_code and isinstance(raw_snapshot, dict) and raw_snapshot.get("schema_version") == 2:
            layouts = cls._version_export_shift_calendars(raw_snapshot, int(version.id))
            normalized_shift = str(shift_code).strip().upper()
            selected = layouts.get(normalized_shift)
            if selected is None:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "EXPORT_SHIFT_CALENDAR_UNAVAILABLE",
                        "message": f"The selected version has no calendar for shift {normalized_shift}.",
                        "version_id": int(version.id),
                    },
                )
            raw_calendar = next((
                calendar
                for raw_code, calendar in raw_snapshot.get("shift_calendars", {}).items()
                if str(raw_code or "").strip().upper() == normalized_shift
            ), {})
            snapshot = {
                **raw_snapshot,
                "shift_code": normalized_shift,
                "teaching_slots": raw_calendar.get("teaching_slots", []),
                "blocked_intervals": raw_calendar.get("blocked_intervals", []),
            }
            v2_verified = True
        else:
            snapshot, v2_verified = cls._single_shift_export_calendar(raw_snapshot, int(version.id))
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("teaching_slots"), list):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "EXPORT_CALENDAR_UNAVAILABLE",
                    "message": "A version-bound teaching calendar is required before this fixed-grid export can be generated.",
                    "version_id": int(version.id),
                },
            )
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
    async def _load_tenant_calendar_layout(
        cls,
        db: Any,
        version_id: Optional[int] = None,
        shift_code: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Load tenant operating_days, slot rows, and banner cleanly for dynamic exports."""
        from fastapi import HTTPException

        inst_id = cls._tenant_id(db)
        normalized_shift = str(shift_code or "REGULAR").strip().upper()
        if not normalized_shift or len(normalized_shift) > 20:
            raise HTTPException(status_code=422, detail="A valid shift code is required to resolve the export calendar.")
        if db is None or inst_id is None:
            return {"institution_id": None, "operating_days": None, "time_slots": None, "title_banner": None}
        try:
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
                banner = f"{inst.name} Timetable" if inst else None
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
                snapshot_shift = str(snapshot.get("shift_code") or "REGULAR").strip().upper()
                if shift_code is not None and snapshot_shift != normalized_shift:
                    raise HTTPException(
                        status_code=422,
                        detail={
                            "code": "EXPORT_SHIFT_CALENDAR_MISMATCH",
                            "message": "The saved version calendar does not match the selected cohort shift.",
                            "version_id": int(version.id) if version is not None else None,
                            "shift_code": normalized_shift,
                        },
                    )
                if shift_code is None:
                    normalized_shift = snapshot_shift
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
                banner = f"{inst.name} Timetable" if inst else None
                return {"institution_id": inst_id, "operating_days": op_days or None, "time_slots": slot_dicts or None, "title_banner": banner, "shift_code": snapshot_shift}
            pc_stmt = select(InstitutionPeriodConfig).where(InstitutionPeriodConfig.institution_id == inst_id)
            if version is not None:
                pc_stmt = pc_stmt.where(
                    (InstitutionPeriodConfig.academic_year_id == version.academic_year_id)
                    | InstitutionPeriodConfig.academic_year_id.is_(None),
                    InstitutionPeriodConfig.shift_id == normalized_shift,
                )
                pc_order = (InstitutionPeriodConfig.day, InstitutionPeriodConfig.period)
            else:
                pc_stmt = pc_stmt.where(InstitutionPeriodConfig.academic_year_id.is_(None), InstitutionPeriodConfig.shift_id == normalized_shift)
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
                    TimeSlot.shift_code == normalized_shift,
                )
            else:
                ts_stmt = ts_stmt.where(TimeSlot.academic_year_id.is_(None), TimeSlot.shift_code == normalized_shift)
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
            if not source_rows:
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
            op_days = list(dict.fromkeys(
                str(getattr(row, "day", "") or "").strip().upper()[:3]
                for row in source_rows
                if str(getattr(row, "day", "") or "").strip()
            ))
            if not op_days:
                op_days = list(getattr(inst, "working_days", None) or []) if inst else None
            banner = f"{inst.name} Timetable" if inst else None
            return {
                "institution_id": inst_id,
                "operating_days": op_days or None,
                "time_slots": slot_dicts or None,
                "title_banner": banner,
                "shift_code": normalized_shift,
            }
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail="The institution calendar could not be resolved for this export.",
            ) from exc

    @staticmethod
    async def generate_excel_export(db: Any = None, version_id: Optional[int] = None) -> bytes:
        """Export only rows and calendar configuration persisted for one tenant version."""
        from fastapi import HTTPException
        from sqlalchemy import and_, select
        from app.models.section import Section
        from app.models.time_slot import TimeSlot
        from app.models.timetable import TimetableEntry, TimetableVersion
        from parser.excel_exporter import ExcelTimetableExporter

        institution_id = ExportService._tenant_id(db)
        if db is None or institution_id is None:
            raise HTTPException(
                status_code=401,
                detail="An authenticated institution context is required for database-backed Excel export.",
            )
        if version_id is None or int(version_id) < 1:
            raise HTTPException(status_code=422, detail="A valid timetable version is required for Excel export.")

        version = (await db.execute(
            select(TimetableVersion).where(
                TimetableVersion.id == int(version_id),
                TimetableVersion.institution_id == institution_id,
            )
        )).scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Timetable version not found for this institution.")

        persisted_rows = (await db.execute(
            select(TimetableEntry.id, TimetableEntry.section_id, TimeSlot.shift_code)
            .join(
                TimeSlot,
                and_(
                    TimeSlot.id == TimetableEntry.time_slot_id,
                    TimeSlot.institution_id == TimetableEntry.institution_id,
                ),
            )
            .where(
                TimetableEntry.institution_id == institution_id,
                TimetableEntry.timetable_version_id == int(version.id),
            )
            .order_by(TimetableEntry.id)
        )).all()
        if not persisted_rows:
            raise HTTPException(
                status_code=404,
                detail="The selected timetable version has no persisted entries to export.",
            )

        persisted_entry_section = {int(row[0]): int(row[1]) for row in persisted_rows}
        section_ids = set(persisted_entry_section.values())
        try:
            shift_by_section_id = ExportService._version_section_shift_map(
                [(row[1], row[2]) for row in persisted_rows],
                section_ids,
            )
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "EXPORT_SECTION_SHIFT_INVALID",
                    "message": str(exc),
                    "version_id": int(version.id),
                },
            ) from exc

        section_rows = (await db.execute(
            select(Section.id, Section.name)
            .where(
                Section.institution_id == institution_id,
                Section.academic_year_id == int(version.academic_year_id),
                Section.id.in_(sorted(section_ids)),
            )
            .order_by(Section.id)
        )).all()
        section_name_by_id = {int(row[0]): str(row[1]) for row in section_rows}
        if set(section_name_by_id) != section_ids:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "EXPORT_SECTION_VERSION_SCOPE_MISMATCH",
                    "message": "One or more timetable sections do not belong to the selected institution and academic year.",
                    "version_id": int(version.id),
                },
            )

        layout_meta = await ExportService._load_tenant_calendar_layout(db, version_id=int(version.id))
        shift_calendars = layout_meta.get("shift_calendars") or {}
        if shift_calendars:
            missing_calendars = sorted(set(shift_by_section_id.values()) - {str(key).strip().upper() for key in shift_calendars})
            if missing_calendars:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "EXPORT_SHIFT_CALENDAR_MISSING",
                        "message": "The selected version has sections assigned to shifts without a saved calendar.",
                        "version_id": int(version.id),
                        "shift_codes": missing_calendars,
                    },
                )
        else:
            layout_shift = str(layout_meta.get("shift_code") or "").strip().upper()
            if not layout_meta.get("time_slots") or not layout_meta.get("operating_days") or not layout_shift:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "EXPORT_CALENDAR_UNAVAILABLE",
                        "message": "The selected institution version has no persisted or version-bound calendar for export.",
                        "version_id": int(version.id),
                    },
                )
            if set(shift_by_section_id.values()) != {layout_shift}:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "EXPORT_SHIFT_CALENDAR_MISMATCH",
                        "message": "The selected version has sections assigned to shifts that do not match its available calendar.",
                        "version_id": int(version.id),
                        "shift_codes": sorted(set(shift_by_section_id.values())),
                        "calendar_shift_code": layout_shift,
                    },
                )

        from app.services.timetable_service import TimetableService

        timetable_result = await TimetableService.get_version_timetable(
            db,
            version_id=int(version.id),
            section_name="ALL",
            bypass_cache=True,
        )
        if timetable_result.get("institution_id") != institution_id or int(timetable_result.get("version_id") or 0) != int(version.id):
            raise HTTPException(
                status_code=409,
                detail="The timetable read did not resolve to the selected institution version.",
            )
        entries = timetable_result.get("entries") or []
        returned_entry_ids = {
            int(entry["id"])
            for entry in entries
            if entry.get("id") is not None
        }
        if returned_entry_ids != set(persisted_entry_section) or len(entries) != len(persisted_entry_section):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "EXPORT_VERSION_READBACK_MISMATCH",
                    "message": "The timetable readback does not match persisted entries for the selected version.",
                    "version_id": int(version.id),
                },
            )

        slots = []
        for entry in entries:
            entry_id = int(entry["id"])
            section_id = int(entry.get("section_id"))
            if persisted_entry_section.get(entry_id) != section_id or section_id not in section_name_by_id:
                raise HTTPException(
                    status_code=409,
                    detail="A timetable readback entry has a different persisted section identity.",
                )
            faculty = entry.get("faculty")
            faculty_text = ", ".join(faculty) if isinstance(faculty, list) else str(faculty or "")
            subject = str(entry.get("subject") or "")
            if entry.get("entry_type") == "P" and not subject.endswith("(P)"):
                subject = f"{subject}(P)"
            slots.append({
                "section": section_name_by_id[section_id],
                "section_id": section_id,
                "shift_code": shift_by_section_id[section_id],
                "day": entry.get("day", ""),
                "period": entry.get("period", 1),
                "start_time": entry.get("start_time", ""),
                "end_time": entry.get("end_time", ""),
                "subject": subject,
                "subject_code": entry.get("canonical_subject_code") or entry.get("subject_code") or entry.get("subjectCode") or "",
                "canonical_subject_code": entry.get("canonical_subject_code") or entry.get("subject_code") or entry.get("subjectCode") or "",
                "subject_name": entry.get("subject_name") or entry.get("subjectName") or entry.get("subject", ""),
                "room": entry.get("room", ""),
                "faculty": faculty_text,
                "faculty_ids": list(entry.get("faculty_ids") or []),
                "entry_type": entry.get("entry_type", "L"),
                "subject_type": entry.get("entry_type", "L"),
                "span_periods": entry.get("span_periods", 1),
                "spanPeriods": entry.get("span_periods", 1),
                "session_id": entry.get("session_id") or entry.get("teaching_session_id") or str(entry_id),
            })

        timetable_data: Dict[str, Any] = {
            "sections": [
                {"id": section_id, "name": section_name_by_id[section_id], "shift_code": shift_by_section_id[section_id]}
                for section_id in sorted(section_ids)
            ],
            "slots": slots,
        }
        if layout_meta.get("operating_days"):
            timetable_data["operating_days"] = layout_meta["operating_days"]
        if layout_meta.get("time_slots"):
            timetable_data["time_slots"] = layout_meta["time_slots"]
        if shift_calendars:
            timetable_data["shift_calendars"] = shift_calendars

        exporter = ExcelTimetableExporter(
            operating_days=layout_meta.get("operating_days"),
            time_slots=layout_meta.get("time_slots"),
            title_banner=layout_meta.get("title_banner"),
        )
        return exporter.export_timetable(timetable_data)

    @staticmethod
    async def generate_cohort_excel_export(
        db: Any = None,
        cohort_key: Optional[str] = None,
        version_id: Optional[int] = None,
    ) -> bytes:
        """Export one tenant-owned branch/year/level/shift cohort from a selected version."""
        from fastapi import HTTPException
        from parser.excel_exporter import ExcelTimetableExporter
        from app.services.timetable_service import TimetableService

        if not cohort_key or version_id is None:
            raise HTTPException(status_code=422, detail="A selected cohort and timetable version are required for export.")
        group = await ExportService._resolve_cohort_export_group(db, cohort_key, version_id)
        section_ids = {int(section_id) for section_id in group["section_ids"]}
        tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        slots = []
        for entry in tt_res.get("entries", []):
            try:
                entry_section_id = int(entry.get("section_id"))
            except (TypeError, ValueError):
                continue
            if entry_section_id not in section_ids:
                continue
            faculty = entry.get("faculty")
            slots.append({
                "section_id": entry_section_id,
                "section": str(entry.get("section") or ""),
                "day": entry.get("day", ""),
                "period": entry.get("period", 1),
                "subject": entry.get("subject", ""),
                "room": entry.get("room", ""),
                "faculty": ", ".join(faculty) if isinstance(faculty, list) else str(faculty or ""),
                "entry_type": entry.get("entry_type", "L"),
                "span_periods": entry.get("span_periods", 1),
            })
        if not slots:
            raise HTTPException(
                status_code=404,
                detail="No timetable entries exist for this cohort in the selected version.",
            )
        scheduled_section_ids = {int(slot["section_id"]) for slot in slots}
        missing_section_ids = sorted(section_ids - scheduled_section_ids)
        if missing_section_ids:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "COHORT_EXPORT_INCOMPLETE",
                    "message": "The selected timetable version has no entries for one or more active cohort sections.",
                    "section_ids": missing_section_ids,
                },
            )

        shift_code = str(group["shift_code"])
        layout_meta = await ExportService._load_tenant_calendar_layout(db, version_id=version_id, shift_code=shift_code)
        shift_calendar = (layout_meta.get("shift_calendars") or {}).get(shift_code)
        if shift_calendar is None:
            if layout_meta.get("shift_code") not in (None, shift_code):
                raise HTTPException(status_code=422, detail="The saved version calendar does not match the selected cohort shift.")
            if not isinstance(layout_meta.get("time_slots"), list) or not layout_meta.get("time_slots"):
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "EXPORT_CALENDAR_UNAVAILABLE",
                        "message": f"No verifiable calendar is available for shift {shift_code} in this timetable version.",
                        "version_id": int(version_id),
                    },
                )
            shift_calendar = {
                "operating_days": layout_meta.get("operating_days"),
                "time_slots": layout_meta.get("time_slots"),
            }

        sections = [
            {"id": int(section_id), "name": str(section_name), "shift_code": shift_code}
            for section_id, section_name in zip(group["section_ids"], group["sections"])
        ]
        timetable_data = {
            "slots": slots,
            "sections": sections,
            "operating_days": shift_calendar.get("operating_days"),
            "time_slots": shift_calendar.get("time_slots"),
        }
        exporter = ExcelTimetableExporter(
            operating_days=shift_calendar.get("operating_days"),
            time_slots=shift_calendar.get("time_slots"),
            title_banner=layout_meta.get("title_banner"),
        )
        return exporter.export_cohort_excel(
            cohort_key,
            timetable_data,
            target_sections=sections,
            cohort_label=group["label"],
        )

    @staticmethod
    async def generate_minors_honors_excel_export(db: Any = None, version_id: Optional[int] = None) -> bytes:
        """Generate Minors/Honors Master Allocation Sheet from persisted version entries."""
        from app.services.timetable_service import TimetableService
        from parser.excel_exporter import ExcelTimetableExporter

        if db is None:
            raise ValueError("Database session is required to export Minors/Honors allocations.")
        if version_id is None:
            raise ValueError("version_id is required to export Minors/Honors allocations.")

        timetable_data = await TimetableService.get_version_timetable(
            db,
            version_id=version_id,
            section_name="ALL",
        )
        entries = timetable_data.get("entries", []) if isinstance(timetable_data, dict) else []
        grouped: Dict[tuple[str, str, str, str], Dict[str, Any]] = {}
        for e in entries:
            stype = str(e.get("subject_type") or e.get("entry_type") or e.get("type") or "").strip().upper()
            scode = str(e.get("subject_code") or e.get("subjectCode") or "").strip()
            sname = str(e.get("subject_name") or e.get("subjectName") or e.get("subject") or "").strip()
            is_mh = (
                stype in {"MINORS", "HONORS", "M_H", "MINOR", "HONOR"}
                or "MINOR" in stype
                or "HONOR" in stype
                or "MINOR" in sname.upper()
                or "HONOR" in sname.upper()
            )
            if not is_mh:
                continue
            sec = str(e.get("section") or e.get("section_name") or "").strip()
            branch = str(e.get("branch_code") or e.get("branch") or "General").strip() or "General"
            year_lbl = str(e.get("year_level") or "").strip() or "—"
            key = (branch, scode, sec, stype or "MINORS/HONORS")
            rec = grouped.setdefault(
                key,
                {
                    "branch": branch,
                    "year": year_lbl,
                    "semester": str(e.get("semester") or "—"),
                    "category": stype or "Minors/Honors",
                    "course_code": scode,
                    "course_name": sname or scode,
                    "section": sec or "—",
                    "room": str(e.get("room") or e.get("room_code") or "—"),
                    "faculty": set(),
                    "slots": 0,
                },
            )
            fac = e.get("faculty") or e.get("faculty_name")
            if isinstance(fac, list):
                rec["faculty"].update(str(f).strip() for f in fac if str(f).strip())
            elif fac:
                rec["faculty"].add(str(fac).strip())
            rec["slots"] += 1

        by_branch: Dict[str, List[tuple[str, ...]]] = {}
        for rec in grouped.values():
            fac_str = ", ".join(sorted(rec["faculty"])) or "—"
            by_branch.setdefault(rec["branch"], []).append(
                (
                    rec["year"],
                    rec["semester"],
                    rec["category"],
                    rec["course_code"],
                    rec["course_name"],
                    rec["section"],
                    rec["room"],
                    fac_str,
                    "—",
                    "—",
                    f"{rec['slots']} slots",
                )
            )

        exporter = ExcelTimetableExporter()
        return exporter.export_minors_honors_excel({"minors_honors_rows": list(by_branch.items())})

    @staticmethod
    async def generate_single_section_pdf(db: Any = None, section_id: Any = None, version_id: Optional[int] = None) -> bytes:
        """Generate single section PDF for a specific section id or name."""
        if section_id is None or not str(section_id).strip():
            raise ValueError("section_id is required for single-section PDF export.")
        if version_id is None or type(version_id) is not int or version_id < 1:
            raise ValueError("version_id is required for single-section PDF export.")
        return await ExportService.generate_section_pdfs(db, version_id=version_id, target_section=str(section_id))

    @staticmethod
    async def generate_section_pdfs(
        db: Any = None,
        version_id: Optional[int] = None,
        target_section: Optional[str] = None,
        target_sections: Optional[List[str]] = None,
        target_section_ids: Optional[List[int]] = None,
        calendar_shift_code: Optional[str] = None,
        target_year_level: Optional[int] = None,
    ) -> bytes:
        """Render section schedules using this version's saved shift calendars."""
        from fastapi import HTTPException
        from xml.sax.saxutils import escape  # nosemgrep: python.lang.security.use-defused-xml.use-defused-xml -- string escaping only for ReportLab Paragraph markup; no XML parsing occurs
        from parser.excel_exporter import ExcelTimetableExporter
        from reportlab.lib.pagesizes import A4, landscape

        context = await ExportService._load_version_export_context(db, version_id)
        records = sorted(context["sections"].values(), key=lambda item: (item["name"].casefold(), item["id"]))
        if target_section_ids is not None:
            wanted = {int(value) for value in target_section_ids}
            missing = sorted(wanted - {record["id"] for record in records})
            if not wanted or missing:
                raise HTTPException(status_code=409, detail={"code": "SECTION_EXPORT_INCOMPLETE", "section_ids": missing or []})
            records = [record for record in records if record["id"] in wanted]
        elif target_year_level is not None:
            records = [record for record in records if record.get("year_level") == int(target_year_level)]
            if not records:
                raise HTTPException(status_code=404, detail="No sections for the requested numeric year level exist in this version.")
        elif target_sections is not None:
            requested = [str(value).strip().casefold() for value in target_sections if str(value).strip()]
            records = [record for record in records if record["name"].casefold() in requested]
            if not requested or not records:
                raise HTTPException(status_code=404, detail="No exact requested sections exist in this version.")
            matched_names = [record["name"].casefold() for record in records]
            if len(matched_names) != len(set(matched_names)):
                raise HTTPException(status_code=409, detail="A requested section name is ambiguous; use stable section IDs.")
        elif target_section is not None:
            identifier = str(target_section).strip()
            matches = ([record for record in records if record["id"] == int(identifier)] if identifier.isdigit()
                       else [record for record in records if record["name"].casefold() == identifier.casefold()])
            if not matches:
                raise HTTPException(status_code=404, detail="No exact section identity matches the requested export.")
            if len(matches) > 1:
                raise HTTPException(status_code=409, detail="The section name is ambiguous; export by section ID.")
            records = matches
        if calendar_shift_code is not None:
            expected = str(calendar_shift_code).strip().upper()
            if any(context["section_shift_by_id"][record["id"]] != expected for record in records):
                raise HTTPException(status_code=409, detail="Selected sections do not belong to the requested shift calendar.")

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), rightMargin=20, leftMargin=20, topMargin=20, bottomMargin=20)
        styles = getSampleStyleSheet()
        title = ParagraphStyle("InstitutionExportTitle", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=13, alignment=1, spaceAfter=4)
        subtitle = ParagraphStyle("SectionExportSubtitle", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10, alignment=1, spaceAfter=12)
        elements = []
        by_section: Dict[int, List[Dict[str, Any]]] = {}
        for entry in context["entries"]:
            by_section.setdefault(int(entry["section_id"]), []).append(entry)
        for index, record in enumerate(records):
            section_id = int(record["id"])
            shift = context["section_shift_by_id"][section_id]
            calendar = context["shift_calendars"][shift]
            layout = ExcelTimetableExporter()._resolve_grid_layout(calendar)
            entries = by_section.get(section_id, [])
            grid_entries = [dict(entry, export_cell=ExportService._export_cell(entry, "section")) for entry in entries]
            elements.append(Paragraph(escape(context["title_banner"]), title))
            elements.append(Paragraph(f"SECTION TIMETABLE: <b>{escape(record['name'])}</b> · Shift {escape(shift)} · {escape(context['version_label'])}", subtitle))
            elements.append(ExportService._pdf_timetable_grid(layout, grid_entries))
            if index < len(records) - 1:
                elements.extend([Spacer(1, 10), PageBreak()])
        doc.build(elements)
        return buffer.getvalue()

    @classmethod
    async def _generate_faculty_pdf(cls, db: Any, version_id: Optional[int], faculty_id: Optional[int] = None) -> bytes:
        from fastapi import HTTPException
        from xml.sax.saxutils import escape  # nosemgrep: python.lang.security.use-defused-xml.use-defused-xml -- string escaping only for ReportLab Paragraph markup; no XML parsing occurs
        from parser.excel_exporter import ExcelTimetableExporter
        from reportlab.lib.pagesizes import A4, landscape

        context = await cls._load_version_export_context(db, version_id)
        faculty_records = await cls._load_export_faculty_records(db, context)
        if faculty_id is not None:
            faculty_id = int(faculty_id)
            if faculty_id not in faculty_records:
                raise HTTPException(status_code=404, detail="The selected faculty has no assignments in this version or is not tenant-owned.")
            faculty_records = {faculty_id: faculty_records[faculty_id]}

        pages = []
        for fid, record in faculty_records.items():
            assigned = []
            for entry in context["entries"]:
                raw_ids = entry.get("faculty_ids") or []
                if not isinstance(raw_ids, list):
                    raw_ids = [raw_ids]
                try:
                    ids = {int(value) for value in raw_ids}
                except (TypeError, ValueError) as exc:
                    raise HTTPException(status_code=409, detail="A timetable entry has an invalid faculty identity.") from exc
                if fid in ids:
                    assigned.append(entry)
            for shift_code, entries in cls._group_export_entries_by_shift(assigned).items():
                pages.append((record, shift_code, entries))
        if not pages:
            raise HTTPException(status_code=404, detail="No faculty schedules are available for this version.")

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), rightMargin=20, leftMargin=20, topMargin=20, bottomMargin=20)
        styles = getSampleStyleSheet()
        title = ParagraphStyle("FacultyExportTitle", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=13, alignment=1, spaceAfter=4)
        subtitle = ParagraphStyle("FacultyExportSubtitle", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10, alignment=1, spaceAfter=12)
        elements = []
        for index, (record, shift_code, entries) in enumerate(pages):
            layout = ExcelTimetableExporter()._resolve_grid_layout(context["shift_calendars"][shift_code])
            grid_entries = [dict(entry, export_cell=cls._export_cell(entry, "faculty")) for entry in entries]
            elements.append(Paragraph(escape(context["title_banner"]), title))
            elements.append(Paragraph(f"FACULTY SCHEDULE: <b>{escape(record['name'])}</b> · Shift {escape(shift_code)} · {escape(context['version_label'])}", subtitle))
            elements.append(cls._pdf_timetable_grid(layout, grid_entries, empty_label="—"))
            assigned = len({int(entry["id"]) for entry in entries})
            elements.extend([Spacer(1, 10), Paragraph(
                f"{escape(record['designation'] or 'Faculty')} · Assigned periods: {assigned} · Weekly limit: {record['max_hours_per_week']}",
                styles["Normal"],
            )])
            if index < len(pages) - 1:
                elements.append(PageBreak())
        doc.build(elements)
        return buffer.getvalue()

    @staticmethod
    async def generate_single_faculty_pdf(db: Any = None, faculty_id: Optional[int] = None, version_id: Optional[int] = None) -> bytes:
        """Generate a tenant/version/shift-bound faculty PDF schedule."""
        if faculty_id is None or type(faculty_id) is not int or faculty_id < 1:
            raise ValueError("faculty_id is required for single-faculty PDF export.")
        return await ExportService._generate_faculty_pdf(db, version_id, faculty_id=faculty_id)

    @staticmethod
    async def generate_faculty_pdfs(db: Any = None, version_id: Optional[int] = None) -> bytes:
        """Generate PDF schedules for faculty assigned in a tenant-owned version."""
        return await ExportService._generate_faculty_pdf(db, version_id)

    @staticmethod
    async def generate_room_utilization_excel(db: Any = None, version_id: Optional[int] = None) -> bytes:
        """Export tenant room utilization using version-bound day/period coordinates."""
        from fastapi import HTTPException
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill

        context = await ExportService._load_version_export_context(db, version_id)
        rooms = await ExportService._load_export_room_records(db, context)
        if not rooms:
            raise HTTPException(status_code=404, detail="No tenant rooms are configured for this export.")
        grids = {
            shift: __import__("parser.excel_exporter", fromlist=["ExcelTimetableExporter"]).ExcelTimetableExporter()._resolve_grid_layout(calendar)
            for shift, calendar in context["shift_calendars"].items()
        }
        possible_slots = sum(len(grid["days"]) * len(grid["period_mapping"]) for grid in grids.values())
        if possible_slots <= 0:
            raise HTTPException(status_code=422, detail="The selected version has no available room time coordinates.")
        occupied_by_room: Dict[int, set[tuple[str, str, int]]] = {room_id: set() for room_id in rooms}
        for entry in context["entries"]:
            room_id = entry.get("room_id")
            if room_id is None or entry.get("period") is None:
                continue
            room_id = int(room_id)
            shift = str(entry["shift_code"]).strip().upper()
            grid = grids[shift]
            day = str(entry.get("day") or "").strip().upper()[:3]
            period = int(entry["period"])
            if day not in grid["days"] or period not in {int(item[0]) for item in grid["period_mapping"]}:
                raise HTTPException(status_code=409, detail={"code": "EXPORT_ENTRY_OUTSIDE_CALENDAR", "day": day, "period": period, "shift_code": shift})
            occupied_by_room[room_id].add((shift, day, period))

        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = "Room Utilization"
        ws.merge_cells("A1:G1")
        title = ws.cell(row=1, column=1, value=f"{context['title_banner']} · {context['version_label']} Room Utilization")
        title.font = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
        title.fill = PatternFill("solid", fgColor="1E3A8A")
        title.alignment = Alignment(horizontal="center")
        headers = ["Room", "Type", "Capacity", "Occupied Coordinates", "Available Coordinates", "Utilization", "Shift Calendars"]
        ws.append(headers)
        for cell in ws[2]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="334155")
            cell.alignment = Alignment(horizontal="center", wrap_text=True)
        for room_id, record in sorted(rooms.items(), key=lambda pair: pair[1]["code"].casefold()):
            occupied = len(occupied_by_room[room_id])
            percent = round((occupied / possible_slots) * 100, 1)
            ws.append([record["code"], record["room_type"], record["capacity"], occupied, possible_slots, f"{percent}%", ", ".join(sorted(grids))])
        for col, width in zip("ABCDEFG", (18, 18, 12, 24, 23, 15, 28)):
            ws.column_dimensions[col].width = width
        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()


    @staticmethod
    async def generate_ical_export(db: Any = None, faculty_id: Optional[int] = None, version_id: Optional[int] = None) -> str:
        """Generate standard iCal (.ics) calendar file for faculty member teaching schedule."""
        if faculty_id is None or type(faculty_id) is not int or faculty_id < 1:
            raise ValueError("faculty_id is required for iCal export.")
        if version_id is None or type(version_id) is not int or version_id < 1:
            raise ValueError("version_id is required for iCal export.")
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
    async def generate_single_section_excel(
        db: Any = None,
        section_id: Any = None,
        version_id: Optional[int] = None,
    ) -> bytes:
        """Export one exact tenant section from one persisted timetable version."""
        from fastapi import HTTPException
        from sqlalchemy import and_, select
        from app.models.section import Section
        from app.models.time_slot import TimeSlot
        from app.models.timetable import TimetableEntry, TimetableVersion
        from parser.excel_exporter import ExcelTimetableExporter
        import openpyxl  # type: ignore

        institution_id = ExportService._tenant_id(db)
        if db is None or institution_id is None:
            raise HTTPException(status_code=401, detail="An authenticated institution context is required for section Excel export.")
        if version_id is None or int(version_id) < 1:
            raise HTTPException(status_code=422, detail="A valid timetable version is required for section Excel export.")
        identifier = str(section_id or "").strip()
        if not identifier:
            raise HTTPException(status_code=422, detail="A section ID or exact section name is required for export.")

        version = (await db.execute(
            select(TimetableVersion).where(
                TimetableVersion.id == int(version_id),
                TimetableVersion.institution_id == institution_id,
            )
        )).scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Timetable version not found for this institution.")

        section_stmt = select(Section.id, Section.name).where(
            Section.institution_id == institution_id,
            Section.academic_year_id == int(version.academic_year_id),
        )
        if identifier.isdigit():
            section_stmt = section_stmt.where(Section.id == int(identifier))
        section_rows = (await db.execute(section_stmt.order_by(Section.id))).all()
        if identifier.isdigit():
            matches = section_rows
        else:
            matches = [row for row in section_rows if str(row[1] or "").strip().casefold() == identifier.casefold()]
        if not matches:
            raise HTTPException(status_code=404, detail="No section with that exact identity exists in the selected version's academic year.")
        if len(matches) != 1:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "EXPORT_SECTION_NAME_AMBIGUOUS",
                    "message": "The section name matches multiple sections in this academic year; use a stable section ID.",
                    "section_name": identifier,
                    "section_ids": sorted(int(row[0]) for row in matches),
                },
            )
        resolved_section_id, section_name = int(matches[0][0]), str(matches[0][1] or "").strip()
        if not section_name:
            raise HTTPException(status_code=409, detail="The selected section has no display name configured.")

        persisted_rows = (await db.execute(
            select(TimetableEntry.id, TimetableEntry.section_id, TimeSlot.shift_code)
            .join(
                TimeSlot,
                and_(
                    TimeSlot.id == TimetableEntry.time_slot_id,
                    TimeSlot.institution_id == TimetableEntry.institution_id,
                ),
            )
            .where(
                TimetableEntry.institution_id == institution_id,
                TimetableEntry.timetable_version_id == int(version.id),
                TimetableEntry.section_id == resolved_section_id,
            )
            .order_by(TimetableEntry.id)
        )).all()
        if not persisted_rows:
            raise HTTPException(status_code=404, detail="The selected section has no persisted entries in this timetable version.")
        try:
            shift_by_section_id = ExportService._version_section_shift_map(
                [(row[1], row[2]) for row in persisted_rows],
                {resolved_section_id},
            )
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "EXPORT_SECTION_SHIFT_INVALID", "message": str(exc), "version_id": int(version.id)},
            ) from exc
        shift_code = shift_by_section_id[resolved_section_id]

        from app.services.timetable_service import TimetableService

        timetable_result = await TimetableService.get_version_timetable(
            db,
            version_id=int(version.id),
            section_name="ALL",
            bypass_cache=True,
        )
        if timetable_result.get("institution_id") != institution_id or int(timetable_result.get("version_id") or 0) != int(version.id):
            raise HTTPException(status_code=409, detail="The timetable read did not resolve to the selected institution version.")
        expected_entry_ids = {int(row[0]) for row in persisted_rows}
        entries = [
            entry for entry in (timetable_result.get("entries") or [])
            if entry.get("section_id") is not None and int(entry["section_id"]) == resolved_section_id
        ]
        returned_entry_ids = {int(entry["id"]) for entry in entries if entry.get("id") is not None}
        if returned_entry_ids != expected_entry_ids or len(entries) != len(expected_entry_ids):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "EXPORT_VERSION_READBACK_MISMATCH",
                    "message": "The timetable readback does not match persisted entries for this section and version.",
                    "version_id": int(version.id),
                    "section_id": resolved_section_id,
                },
            )

        layout_meta = await ExportService._load_tenant_calendar_layout(
            db,
            version_id=int(version.id),
            shift_code=shift_code,
        )
        raw_calendars = layout_meta.get("shift_calendars") or {}
        calendars = {str(code).strip().upper(): layout for code, layout in raw_calendars.items()}
        if calendars:
            calendar = calendars.get(shift_code)
            if (
                not isinstance(calendar, dict)
                or not calendar.get("operating_days")
                or not calendar.get("time_slots")
            ):
                raise HTTPException(
                    status_code=422,
                    detail={"code": "EXPORT_SHIFT_CALENDAR_MISSING", "version_id": int(version.id), "shift_code": shift_code},
                )
        else:
            layout_shift = str(layout_meta.get("shift_code") or "").strip().upper()
            if layout_shift != shift_code or not layout_meta.get("operating_days") or not layout_meta.get("time_slots"):
                raise HTTPException(
                    status_code=422,
                    detail={"code": "EXPORT_CALENDAR_UNAVAILABLE", "version_id": int(version.id), "shift_code": shift_code},
                )
            calendar = {"operating_days": layout_meta["operating_days"], "time_slots": layout_meta["time_slots"]}

        slots = []
        for entry in entries:
            faculty = entry.get("faculty")
            faculty_text = ", ".join(faculty) if isinstance(faculty, list) else str(faculty or "")
            slots.append({
                "section": section_name,
                "section_id": resolved_section_id,
                "shift_code": shift_code,
                "day": entry.get("day", ""),
                "period": entry.get("period", 1),
                "start_time": entry.get("start_time", ""),
                "end_time": entry.get("end_time", ""),
                "subject": entry.get("subject", ""),
                "subject_code": entry.get("canonical_subject_code") or entry.get("subject_code") or entry.get("subjectCode") or "",
                "canonical_subject_code": entry.get("canonical_subject_code") or entry.get("subject_code") or entry.get("subjectCode") or "",
                "subject_name": entry.get("subject_name") or entry.get("subjectName") or entry.get("subject", ""),
                "room": entry.get("room", ""),
                "faculty": faculty_text,
                "faculty_ids": list(entry.get("faculty_ids") or []),
                "entry_type": entry.get("entry_type", "L"),
                "span_periods": entry.get("span_periods", 1),
                "session_id": entry.get("session_id") or entry.get("teaching_session_id") or str(entry.get("id") or ""),
            })

        exporter = ExcelTimetableExporter(
            operating_days=calendar.get("operating_days"),
            time_slots=calendar.get("time_slots"),
            title_banner=layout_meta.get("title_banner"),
        )
        layout = exporter._resolve_grid_layout({
            "operating_days": calendar.get("operating_days"),
            "time_slots": calendar.get("time_slots"),
        })
        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = exporter._sanitize_sheet_title(section_name)
        exporter._write_section_block(ws, 2, section_name, slots, layout=layout)
        exporter._write_roundtrip_metadata(wb, slots)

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
    async def generate_year_excel(
        db: Any = None,
        year_level: str = "YEAR_2",
        version_id: Optional[int] = None,
    ) -> bytes:
        """Export sections for one numeric year level from a tenant-owned version."""
        from fastapi import HTTPException
        from sqlalchemy import and_, select
        from app.models.section import Section
        from app.models.time_slot import TimeSlot
        from app.models.timetable import TimetableEntry, TimetableVersion
        from parser.excel_exporter import ExcelTimetableExporter
        import openpyxl  # type: ignore

        institution_id = ExportService._tenant_id(db)
        if db is None or institution_id is None:
            raise HTTPException(status_code=401, detail="An authenticated institution context is required for year Excel export.")
        if version_id is None or int(version_id) < 1:
            raise HTTPException(status_code=422, detail="A valid timetable version is required for year Excel export.")

        numeric_year = ExportService._parse_configured_year_level(year_level)
        if numeric_year is None:
            raise HTTPException(
                status_code=422,
                detail="Year level must be a positive numeric level or a recognized ordinal label.",
            )

        version = (await db.execute(
            select(TimetableVersion).where(
                TimetableVersion.id == int(version_id),
                TimetableVersion.institution_id == institution_id,
            )
        )).scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Timetable version not found for this institution.")

        section_rows = (await db.execute(
            select(Section.id, Section.name, Section.year_level)
            .where(
                Section.institution_id == institution_id,
                Section.academic_year_id == int(version.academic_year_id),
                Section.year_level == numeric_year,
            )
            .order_by(Section.id)
        )).all()
        if not section_rows:
            raise HTTPException(
                status_code=404,
                detail=f"No sections for year level {numeric_year} exist in the selected version's academic year.",
            )
        section_name_by_id = {int(row[0]): str(row[1] or "").strip() for row in section_rows}
        if len(section_name_by_id) != len(section_rows) or any(not name for name in section_name_by_id.values()):
            raise HTTPException(status_code=409, detail="The selected year contains sections without unique persisted IDs and names.")
        section_ids = set(section_name_by_id)

        persisted_rows = (await db.execute(
            select(TimetableEntry.id, TimetableEntry.section_id, TimeSlot.shift_code)
            .join(
                TimeSlot,
                and_(
                    TimeSlot.id == TimetableEntry.time_slot_id,
                    TimeSlot.institution_id == TimetableEntry.institution_id,
                ),
            )
            .where(
                TimetableEntry.institution_id == institution_id,
                TimetableEntry.timetable_version_id == int(version.id),
                TimetableEntry.section_id.in_(sorted(section_ids)),
            )
            .order_by(TimetableEntry.id)
        )).all()
        if not persisted_rows:
            raise HTTPException(status_code=404, detail=f"No persisted timetable entries exist for year level {numeric_year} in this version.")
        try:
            shift_by_section_id = ExportService._version_section_shift_map(
                [(row[1], row[2]) for row in persisted_rows],
                section_ids,
            )
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "EXPORT_SECTION_SHIFT_INVALID", "message": str(exc), "version_id": int(version.id)},
            ) from exc

        from app.services.timetable_service import TimetableService

        timetable_result = await TimetableService.get_version_timetable(
            db,
            version_id=int(version.id),
            section_name="ALL",
            bypass_cache=True,
        )
        if timetable_result.get("institution_id") != institution_id or int(timetable_result.get("version_id") or 0) != int(version.id):
            raise HTTPException(status_code=409, detail="The timetable read did not resolve to the selected institution version.")
        persisted_entry_sections = {int(row[0]): int(row[1]) for row in persisted_rows}
        entries = [
            entry for entry in (timetable_result.get("entries") or [])
            if entry.get("section_id") is not None and int(entry["section_id"]) in section_ids
        ]
        returned_entry_ids = {int(entry["id"]) for entry in entries if entry.get("id") is not None}
        if returned_entry_ids != set(persisted_entry_sections) or len(entries) != len(persisted_entry_sections):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "EXPORT_VERSION_READBACK_MISMATCH",
                    "message": "The timetable readback does not match persisted entries for this year and version.",
                    "version_id": int(version.id),
                    "year_level": numeric_year,
                },
            )

        normalized_calendars: Dict[str, Dict[str, Any]] = {}
        title_banner = None
        for shift_code in sorted(set(shift_by_section_id.values())):
            layout_meta = await ExportService._load_tenant_calendar_layout(
                db,
                version_id=int(version.id),
                shift_code=shift_code,
            )
            title_banner = title_banner or layout_meta.get("title_banner")
            calendars = layout_meta.get("shift_calendars") or {}
            if calendars:
                normalized_calendars.update({str(code).strip().upper(): value for code, value in calendars.items()})
                selected_calendar = normalized_calendars.get(shift_code)
                if (
                    not isinstance(selected_calendar, dict)
                    or not selected_calendar.get("operating_days")
                    or not selected_calendar.get("time_slots")
                ):
                    raise HTTPException(
                        status_code=422,
                        detail={"code": "EXPORT_SHIFT_CALENDAR_MISSING", "version_id": int(version.id), "shift_code": shift_code},
                    )
            else:
                layout_shift = str(layout_meta.get("shift_code") or "").strip().upper()
                if layout_shift != shift_code or not layout_meta.get("operating_days") or not layout_meta.get("time_slots"):
                    raise HTTPException(
                        status_code=422,
                        detail={"code": "EXPORT_CALENDAR_UNAVAILABLE", "version_id": int(version.id), "shift_code": shift_code},
                    )
                normalized_calendars[shift_code] = {
                    "operating_days": layout_meta["operating_days"],
                    "time_slots": layout_meta["time_slots"],
                }

        slots = []
        for entry in entries:
            entry_id = int(entry["id"])
            section_id = int(entry.get("section_id"))
            if persisted_entry_sections.get(entry_id) != section_id:
                raise HTTPException(status_code=409, detail="A timetable readback entry has a different persisted section identity.")
            faculty = entry.get("faculty")
            faculty_text = ", ".join(faculty) if isinstance(faculty, list) else str(faculty or "")
            slots.append({
                "section": section_name_by_id[section_id],
                "section_id": section_id,
                "shift_code": shift_by_section_id[section_id],
                "day": entry.get("day", ""),
                "period": entry.get("period", 1),
                "subject": entry.get("subject", ""),
                "room": entry.get("room", ""),
                "faculty": faculty_text,
                "entry_type": entry.get("entry_type", "L"),
                "span_periods": entry.get("span_periods", 1),
            })

        sections = [
            {"id": section_id, "name": section_name_by_id[section_id], "shift_code": shift_by_section_id[section_id]}
            for section_id in sorted(section_ids)
        ]
        timetable_data = {"sections": sections, "slots": slots, "shift_calendars": normalized_calendars}
        exporter = ExcelTimetableExporter(title_banner=title_banner)
        shift_layouts = exporter._resolve_shift_grid_layouts(timetable_data)
        base_layout = exporter._resolve_grid_layout(timetable_data)
        wb = openpyxl.Workbook()
        if wb.active is not None:
            wb.remove(wb.active)
        roman_year = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V"}.get(numeric_year, str(numeric_year))
        master = wb.create_sheet(title=f"Year {roman_year} Master View")
        row = 2
        for section in sections:
            section_slots = [slot for slot in slots if int(slot["section_id"]) == int(section["id"])]
            display_name = f"{section['name']} (ID {section['id']})" if sum(item["name"] == section["name"] for item in sections) > 1 else section["name"]
            section_layout = exporter._layout_for_section(section, timetable_data, base_layout, shift_layouts)
            row = exporter._write_section_block(master, row, display_name, section_slots, layout=section_layout)
        section_name_counts: Dict[str, int] = {}
        for section in sections:
            section_name_counts[section["name"]] = section_name_counts.get(section["name"], 0) + 1
        for section in sections:
            section_id = int(section["id"])
            display_name = f"{section['name']} (ID {section_id})" if section_name_counts[section["name"]] > 1 else section["name"]
            worksheet = wb.create_sheet(title=exporter._sanitize_sheet_title(display_name, wb.sheetnames))
            section_slots = [slot for slot in slots if int(slot["section_id"]) == section_id]
            section_layout = exporter._layout_for_section(section, timetable_data, base_layout, shift_layouts)
            exporter._write_section_block(worksheet, 2, display_name, section_slots, layout=section_layout)
        exporter._write_roundtrip_metadata(wb, slots)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    @staticmethod
    async def generate_year_pdf(
        db: Any = None,
        year_level: str = "YEAR_2",
        version_id: Optional[int] = None,
    ) -> bytes:
        """Render one numeric academic year using its persisted sections and calendars."""
        from fastapi import HTTPException

        numeric_year = ExportService._parse_configured_year_level(year_level)
        if numeric_year is None:
            raise HTTPException(
                status_code=422,
                detail="Year level must be a positive numeric level or a recognized ordinal label.",
            )
        return await ExportService.generate_section_pdfs(
            db,
            version_id=version_id,
            target_year_level=numeric_year,
        )

    @staticmethod
    async def generate_cohort_pdf(
        db: Any = None,
        cohort_key: Optional[str] = None,
        version_id: Optional[int] = None,
    ) -> bytes:
        """Render a tenant-owned cohort through its saved version and shift calendar."""
        from fastapi import HTTPException
        if not cohort_key or version_id is None:
            raise HTTPException(status_code=422, detail="A selected cohort and timetable version are required for export.")
        group = await ExportService._resolve_cohort_export_group(db, cohort_key, version_id)
        return await ExportService.generate_section_pdfs(
            db,
            version_id=version_id,
            target_section_ids=[int(section_id) for section_id in group["section_ids"]],
            calendar_shift_code=group["shift_code"],
        )

    @staticmethod
    async def generate_single_faculty_excel(
        db: Any = None,
        faculty_id: Optional[int] = None,
        version_id: Optional[int] = None,
    ) -> bytes:
        """Export one tenant faculty schedule with one dynamic sheet per assigned shift."""
        from fastapi import HTTPException
        import openpyxl

        if faculty_id is None:
            raise ValueError("faculty_id is required for single faculty Excel export.")
        context = await ExportService._load_version_export_context(db, version_id)
        faculty_records = await ExportService._load_export_faculty_records(db, context)
        try:
            selected_id = int(faculty_id)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="A valid faculty ID is required for export.") from exc
        faculty = faculty_records.get(selected_id)
        if faculty is None:
            raise HTTPException(status_code=404, detail="The selected faculty member has no assignments in this version or is not tenant-owned.")

        entries_by_shift: Dict[str, List[Dict[str, Any]]] = {}
        for entry in context["entries"]:
            raw_ids = entry.get("faculty_ids") or []
            if not isinstance(raw_ids, list):
                raw_ids = [raw_ids]
            try:
                entry_faculty_ids = {int(value) for value in raw_ids}
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=409, detail="A timetable entry has an invalid faculty identity.") from exc
            if selected_id in entry_faculty_ids:
                shift = str(entry.get("shift_code") or "").strip().upper()
                if not shift:
                    raise HTTPException(status_code=409, detail="A faculty assignment has no persisted shift identity.")
                entries_by_shift.setdefault(shift, []).append(entry)
        if not entries_by_shift:
            raise HTTPException(status_code=404, detail="No faculty assignments are available for this version.")

        workbook = openpyxl.Workbook()
        summary = workbook.active
        assert summary is not None
        summary.title = "Faculty Summary"
        summary.append([context["title_banner"], context["version_label"]])
        summary.append(["Faculty ID", "Faculty", "Designation", "Assigned entries", "Shifts"])
        summary.append([
            faculty["id"], faculty["name"], faculty["designation"],
            sum(len(items) for items in entries_by_shift.values()),
            ", ".join(sorted(entries_by_shift)),
        ])
        for shift, entries in sorted(entries_by_shift.items()):
            ExportService._export_excel_grid_sheet(
                workbook,
                f"Faculty {selected_id} {shift}",
                shift,
                entries,
                context,
                purpose="faculty",
            )
        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()

    @staticmethod
    async def generate_all_faculty_excel(db: Any = None, version_id: Optional[int] = None) -> bytes:
        """Export assigned tenant faculty with dynamic, shift-isolated timetable sheets."""
        import openpyxl

        context = await ExportService._load_version_export_context(db, version_id)
        faculty_records = await ExportService._load_export_faculty_records(db, context)
        entries_by_faculty_shift: Dict[int, Dict[str, List[Dict[str, Any]]]] = {
            faculty_id: {} for faculty_id in faculty_records
        }
        for entry in context["entries"]:
            raw_ids = entry.get("faculty_ids") or []
            if not isinstance(raw_ids, list):
                raw_ids = [raw_ids]
            try:
                entry_faculty_ids = {int(value) for value in raw_ids}
            except (TypeError, ValueError) as exc:
                from fastapi import HTTPException
                raise HTTPException(status_code=409, detail="A timetable entry has an invalid faculty identity.") from exc
            shift = str(entry.get("shift_code") or "").strip().upper()
            if entry_faculty_ids and not shift:
                from fastapi import HTTPException
                raise HTTPException(status_code=409, detail="A faculty assignment has no persisted shift identity.")
            for faculty_id in entry_faculty_ids:
                if faculty_id not in entries_by_faculty_shift:
                    from fastapi import HTTPException
                    raise HTTPException(status_code=409, detail="A timetable entry references faculty outside the tenant export scope.")
                entries_by_faculty_shift[faculty_id].setdefault(shift, []).append(entry)

        workbook = openpyxl.Workbook()
        summary = workbook.active
        assert summary is not None
        summary.title = "Faculty Directory"
        summary.append([context["title_banner"], context["version_label"]])
        summary.append(["Faculty ID", "Faculty", "Designation", "Assigned entries", "Shifts"])
        for faculty_id, faculty in sorted(
            faculty_records.items(), key=lambda item: (item[1]["name"].casefold(), item[0])
        ):
            shifts = entries_by_faculty_shift[faculty_id]
            if not shifts:
                continue
            summary.append([
                faculty_id,
                faculty["name"],
                faculty["designation"],
                sum(len(items) for items in shifts.values()),
                ", ".join(sorted(shifts)),
            ])
            for shift, entries in sorted(shifts.items()):
                ExportService._export_excel_grid_sheet(
                    workbook,
                    f"Faculty {faculty_id} {shift}",
                    shift,
                    entries,
                    context,
                    purpose="faculty",
                )

        if workbook.sheetnames == ["Faculty Directory"] and summary.max_row == 2:
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="No faculty schedules are available for this version.")
        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()

    @classmethod
    async def _load_single_room_export_context(cls, db: Any, version_id: Optional[int], room_code: str) -> Dict[str, Any]:
        from fastapi import HTTPException

        context = await cls._load_version_export_context(db, version_id)
        rooms = await cls._load_export_room_records(db, context)
        requested = str(room_code or "").strip().casefold()
        if not requested:
            raise HTTPException(status_code=422, detail="A room code is required for export.")
        matches = [record for record in rooms.values() if record["code"].casefold() == requested]
        if not matches:
            raise HTTPException(status_code=404, detail="No tenant-owned room has the requested exact code.")
        if len(matches) != 1:
            raise HTTPException(status_code=409, detail="The room code is ambiguous within this institution.")
        room = matches[0]
        entries = [entry for entry in context["entries"] if entry.get("room_id") is not None and int(entry["room_id"]) == room["id"]]
        grouped = cls._group_export_entries_by_shift(entries) if entries else {}
        shifts = sorted(grouped) or [sorted(context["shift_calendars"])[0]]
        return {"context": context, "room": room, "entries_by_shift": grouped, "shifts": shifts}

    @staticmethod
    async def generate_single_room_pdf(db: Any = None, room_code: Optional[str] = None, version_id: Optional[int] = None) -> bytes:
        """Generate a tenant-owned room PDF with one dynamic page per assigned shift."""
        if not room_code or not str(room_code).strip():
            raise ValueError("room_code is required for single-room PDF export.")
        from xml.sax.saxutils import escape  # nosemgrep: python.lang.security.use-defused-xml.use-defused-xml -- string escaping only for ReportLab Paragraph markup; no XML parsing occurs
        from reportlab.lib.pagesizes import A4, landscape
        from parser.excel_exporter import ExcelTimetableExporter

        selection = await ExportService._load_single_room_export_context(db, version_id, room_code)
        context, room = selection["context"], selection["room"]
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), rightMargin=20, leftMargin=20, topMargin=20, bottomMargin=20)
        styles = getSampleStyleSheet()
        title = ParagraphStyle("RoomExportTitle", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=13, alignment=1, spaceAfter=4)
        subtitle = ParagraphStyle("RoomExportSubtitle", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10, alignment=1, spaceAfter=12)
        elements = []
        for index, shift in enumerate(selection["shifts"]):
            entries = selection["entries_by_shift"].get(shift, [])
            calendar = context["shift_calendars"][shift]
            layout = ExcelTimetableExporter()._resolve_grid_layout(calendar)
            grid_entries = [dict(entry, export_cell=ExportService._export_cell(entry, "room")) for entry in entries]
            elements.append(Paragraph(escape(context["title_banner"]), title))
            elements.append(Paragraph(f"ROOM {escape(room['code'])} · Shift {escape(shift)} · {escape(context['version_label'])}", subtitle))
            elements.append(ExportService._pdf_timetable_grid(layout, grid_entries))
            possible = len(layout["days"]) * len(layout["period_mapping"])
            occupied = len({(entry.get("day"), entry.get("period")) for entry in entries if entry.get("period") is not None})
            elements.extend([Spacer(1, 8), Paragraph(f"Occupied coordinates: {occupied} of {possible} · {room['room_type']} · Capacity {room['capacity']}", styles["Normal"])])
            if index < len(selection["shifts"]) - 1:
                elements.append(PageBreak())
        doc.build(elements)
        return buffer.getvalue()

    @staticmethod
    async def generate_single_room_excel(db: Any = None, room_code: Optional[str] = None, version_id: Optional[int] = None) -> bytes:
        """Generate a tenant-owned dynamic room workbook with shift-isolated sheets."""
        if not room_code or not str(room_code).strip():
            raise ValueError("room_code is required for single-room Excel export.")
        import openpyxl
        selection = await ExportService._load_single_room_export_context(db, version_id, room_code)
        context, room = selection["context"], selection["room"]
        wb = openpyxl.Workbook()
        default = wb.active
        if default is not None:
            wb.remove(default)
        for shift in selection["shifts"]:
            title = f"{room['code']} {shift}"
            ExportService._export_excel_grid_sheet(
                wb,
                title,
                shift,
                selection["entries_by_shift"].get(shift, []),
                context,
                purpose="room",
            )
        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()

    @staticmethod
    async def generate_all_rooms_pdf(db: Any = None, version_id: Optional[int] = None) -> bytes:
        """Generate tenant-owned room PDF pages using each version-bound shift calendar."""
        from xml.sax.saxutils import escape  # nosemgrep: python.lang.security.use-defused-xml.use-defused-xml -- string escaping only for ReportLab Paragraph markup; no XML parsing occurs
        from reportlab.lib.pagesizes import A4, landscape
        from parser.excel_exporter import ExcelTimetableExporter

        context = await ExportService._load_version_export_context(db, version_id)
        rooms = await ExportService._load_export_room_records(db, context)
        all_room_entries: Dict[int, Dict[str, List[Dict[str, Any]]]] = {room_id: {} for room_id in rooms}
        for entry in context["entries"]:
            if entry.get("room_id") is None:
                continue
            room_id = int(entry["room_id"])
            shift = str(entry["shift_code"]).strip().upper()
            all_room_entries[room_id].setdefault(shift, []).append(entry)

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), rightMargin=20, leftMargin=20, topMargin=20, bottomMargin=20)
        styles = getSampleStyleSheet()
        title = ParagraphStyle("RoomExportTitle", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=13, alignment=1, spaceAfter=4)
        subtitle = ParagraphStyle("RoomExportSubtitle", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10, alignment=1, spaceAfter=12)
        pages = []
        for room_id, room in sorted(rooms.items(), key=lambda pair: pair[1]["code"].casefold()):
            assigned_shifts = all_room_entries[room_id]
            shifts = sorted(assigned_shifts) or [sorted(context["shift_calendars"])[0]]
            for shift in shifts:
                pages.append((room, shift, assigned_shifts.get(shift, [])))
        elements = []
        for index, (room, shift, entries) in enumerate(pages):
            layout = ExcelTimetableExporter()._resolve_grid_layout(context["shift_calendars"][shift])
            grid_entries = [dict(entry, export_cell=ExportService._export_cell(entry, "room")) for entry in entries]
            elements.append(Paragraph(escape(context["title_banner"]), title))
            elements.append(Paragraph(f"ROOM {escape(room['code'])} · Shift {escape(shift)} · {escape(context['version_label'])}", subtitle))
            elements.append(ExportService._pdf_timetable_grid(layout, grid_entries))
            if index < len(pages) - 1:
                elements.append(PageBreak())
        doc.build(elements)
        return buffer.getvalue()

    @staticmethod
    async def generate_all_rooms_excel(db: Any = None, version_id: Optional[int] = None) -> bytes:
        """Generate tenant room utilization and per-room shift timetables."""
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill

        context = await ExportService._load_version_export_context(db, version_id)
        rooms = await ExportService._load_export_room_records(db, context)
        grids = {
            shift: __import__("parser.excel_exporter", fromlist=["ExcelTimetableExporter"]).ExcelTimetableExporter()._resolve_grid_layout(calendar)
            for shift, calendar in context["shift_calendars"].items()
        }
        available = sum(len(layout["days"]) * len(layout["period_mapping"]) for layout in grids.values())
        occupied: Dict[int, set[tuple[str, str, int]]] = {room_id: set() for room_id in rooms}
        by_room_shift: Dict[int, Dict[str, List[Dict[str, Any]]]] = {room_id: {} for room_id in rooms}
        for entry in context["entries"]:
            if entry.get("room_id") is None:
                continue
            room_id = int(entry["room_id"])
            shift = str(entry["shift_code"]).strip().upper()
            by_room_shift[room_id].setdefault(shift, []).append(entry)
            if entry.get("period") is not None:
                occupied[room_id].add((shift, str(entry.get("day") or "").upper()[:3], int(entry["period"])))

        wb = openpyxl.Workbook()
        summary = wb.active
        assert summary is not None
        summary.title = "Room Utilization"
        summary.append([context["title_banner"], context["version_label"]])
        summary.append(["Room", "Type", "Capacity", "Occupied Coordinates", "Available Coordinates", "Utilization"])
        for cell in summary[2]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="334155")
            cell.alignment = Alignment(horizontal="center")
        for room_id, room in sorted(rooms.items(), key=lambda pair: pair[1]["code"].casefold()):
            count = len(occupied[room_id])
            percent = round(count / available * 100, 1) if available else 0
            summary.append([room["code"], room["room_type"], room["capacity"], count, available, f"{percent}%"])
        for column, width in zip("ABCDEF", (18, 18, 12, 24, 23, 15)):
            summary.column_dimensions[column].width = width

        for room_id, room in sorted(rooms.items(), key=lambda pair: pair[1]["code"].casefold()):
            shift_entries = by_room_shift[room_id]
            shifts = sorted(shift_entries) or [sorted(context["shift_calendars"])[0]]
            for shift in shifts:
                ExportService._export_excel_grid_sheet(
                    wb,
                    f"{room['code']} {shift}",
                    shift,
                    shift_entries.get(shift, []),
                    context,
                    purpose="room",
                )
        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()
