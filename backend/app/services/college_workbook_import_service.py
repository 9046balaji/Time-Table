"""Transactional, tenant-scoped import for a complete CSE source-only report."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, time, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import CalendarShift, SectionProfile
from app.models.college_workbook_import import (
    CollegeSourceComponentDemand,
    CollegeSourceObservedDemand,
    CollegeWorkbookImportBatch,
    CollegeWorkbookImportRecord,
)
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.institution import Institution
from app.models.institution_config import InstitutionPeriodConfig
from app.models.room import Room
from app.models.section import Section
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from backend.parser.college_source_report import SourceReportPackage, extract_source_report_package
from backend.parser.college_approval_mapping_report import ApprovalMappingPackage, extract_approval_mapping_package
from app.schemas.institution import InstitutionCreateRequest
from app.services.institution_service import InstitutionService, _activate_tenant_scope


_WEEKDAYS: Tuple[Tuple[str, str], ...] = (
    ("MON", "Monday"),
    ("TUE", "Tuesday"),
    ("WED", "Wednesday"),
    ("THU", "Thursday"),
    ("FRI", "Friday"),
    ("SAT", "Saturday"),
)
_DAY_CODES = {full.casefold(): short for short, full in _WEEKDAYS}
_DAY_CODES.update({short.casefold(): short for short, _ in _WEEKDAYS})

_SUBJECTS: Dict[str, Tuple[str, str, Tuple[str, ...]]] = {
    "22CS406": ("22CS406", "Privacy Preserving and Intrusion Detection", ("PID",)),
    "22CS402": ("22CS402", "Big Data Analytics", ("BDA",)),
    "22CS403": ("22CS403", "Cloud Computing", ("CC",)),
    "22CS310": ("22CS310", "Computer Ethics", ("CE",)),
    "TMP-MLOPS-001": ("TMP-MLOPS-001", "Machine Learning Operations (MLOps)", ("MLOPS", "MLOps")),
    "TMP-NLP-001": ("TMP-NLP-001", "Natural Language Processing", ("NLP",)),
    "22CS959": ("22CS959", "Agentic AI", ("AI", "AAI")),
    "TMP-MINOR-001": ("TMP-MINOR-001", "Minor / Minors", ("MINOR", "MINORS")),
}

_CSE4_REVIEW_FIELDS: Dict[str, Tuple[str, ...]] = {
    "Room Assignments": ("approved_room",),
    "Room Types": ("approved_type", "approved_floor", "physical_room_id"),
    "Faculty Assignments": ("approved_faculty",),
    "Identity Review": ("approved_identity_id",),
    "Proposed Subject Demand": ("approved_sessions", "approved_minutes"),
    "Proposed Component Demand": ("approved_blocks", "approved_minutes"),
    "Joint Event Proposals": ("approved_arrangement", "approved_attendance", "approved_capacity"),
    "Calendar": ("approved_start", "approved_end", "approved_interval_type"),
}
_CSE4_REVIEW_DECISIONS = {"APPROVED", "REJECTED", "NEEDS_INFO"}
_CSE4_INTEGER_REVIEW_FIELDS = {
    "approved_sessions",
    "approved_minutes",
    "approved_blocks",
    "approved_attendance",
    "approved_capacity",
}


def source_fingerprint(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _int(value: Any, field: str, default: Optional[int] = None) -> int:
    if value is None or value == "":
        if default is not None:
            return default
        raise ValueError(f"Missing required numeric source field {field!r}")
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric source field {field!r}: {value!r}") from exc
    if result < 0:
        raise ValueError(f"Negative source value is not allowed for {field!r}")
    return result


def _time(value: str) -> time:
    hour, minute = [int(part) for part in str(value).strip().split(":")[:2]]
    return time(hour, minute)


def _record_key(row: Mapping[str, Any], key: str) -> str:
    value = row.get(key)
    if value is None or not str(value).strip():
        raise ValueError(f"Missing required value {key!r} in source row")
    return str(value).strip()


def _payload_digest(rows: Iterable[Tuple[int, Mapping[str, Any]]]) -> str:
    digest = hashlib.sha256()
    for source_row, payload in sorted(rows, key=lambda item: item[0]):
        encoded = json.dumps(
            {"source_row": int(source_row), "payload": payload},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        digest.update(encoded.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _int_id(row: Mapping[str, Any], name: str) -> int:
    value = getattr(row, "id", None)
    if value is None:
        raise RuntimeError(f"Database did not assign an identifier for {name}")
    return int(value)


def _records(package: SourceReportPackage) -> Dict[str, List[Dict[str, Any]]]:
    result: Dict[str, List[Dict[str, Any]]] = {}
    for item in package.records:
        result.setdefault(item["worksheet"], []).append(item)
    for rows in result.values():
        rows.sort(key=lambda item: int(item["source_row"]))
    return result


def _json_row(item: Mapping[str, Any]) -> Mapping[str, Any]:
    return item["payload"]


def _parse_aliases(alias_text: Any, canonical: str) -> List[str]:
    values = [canonical]
    values.extend(part.strip() for part in re.split(r"[,;/|]", str(alias_text or "")) if part.strip())
    folded = {value.casefold() for value in values}
    if canonical == "AAI":
        values.extend(value for value in ("AI", "AAI") if value.casefold() not in folded)
    if canonical == "MINOR":
        values.extend(value for value in ("MINOR", "MINORS") if value.casefold() not in folded)
    result: List[str] = []
    seen = set()
    for value in values:
        normalized = value.strip()
        if normalized and normalized.casefold() not in seen:
            result.append(normalized)
            seen.add(normalized.casefold())
    return result


def _calendar_intervals() -> List[Dict[str, Any]]:
    """The approved source interpretation; P1 is one 120m interval spanning coords 1–2."""
    return [
        {"period": 1, "coordinate_span": 2, "label": "P1-P2", "start": "08:30", "end": "10:30", "blocked": False, "reason": None},
        {"period": None, "coordinate_span": 1, "label": "TRANSITION 1", "start": "10:30", "end": "10:50", "blocked": True, "reason": "TRANSITION"},
        {"period": 3, "coordinate_span": 1, "label": "P3", "start": "10:50", "end": "11:40", "blocked": False, "reason": None},
        {"period": 4, "coordinate_span": 1, "label": "P4", "start": "11:40", "end": "12:30", "blocked": False, "reason": None},
        {"period": None, "coordinate_span": 1, "label": "TRANSITION 2", "start": "12:30", "end": "12:45", "blocked": True, "reason": "TRANSITION"},
        {"period": 5, "coordinate_span": 1, "label": "P5", "start": "12:45", "end": "13:30", "blocked": False, "reason": None},
        {"period": 6, "coordinate_span": 1, "label": "LUNCH", "start": "13:30", "end": "14:20", "blocked": True, "reason": "MEAL_INTERVAL"},
        {"period": 7, "coordinate_span": 1, "label": "P7", "start": "14:20", "end": "15:10", "blocked": False, "reason": None},
        {"period": 8, "coordinate_span": 1, "label": "P8", "start": "15:10", "end": "16:00", "blocked": False, "reason": None},
    ]


def _version_calendar_snapshot(institution_id: int, academic_year_id: int) -> Dict[str, Any]:
    """Build the signed one-shift calendar evidence consumed by timetable readers."""
    from app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot

    teaching_slots: List[Dict[str, Any]] = []
    blocked_intervals: List[Dict[str, Any]] = []
    for day_code, _ in _WEEKDAYS:
        for interval in _calendar_intervals():
            start_text = interval["start"]
            end_text = interval["end"]
            start_hour, start_minute = (int(part) for part in start_text.split(":"))
            end_hour, end_minute = (int(part) for part in end_text.split(":"))
            start_minutes = start_hour * 60 + start_minute
            end_minutes = end_hour * 60 + end_minute
            row = {
                "day": day_code,
                "period": interval["period"],
                "coordinate_span": int(interval["coordinate_span"]),
                "slot_name": interval["label"],
                "interval_type": interval["reason"] or "TEACHING",
                "start_time": start_text,
                "end_time": end_text,
                "start_minutes": start_minutes,
                "end_minutes": end_minutes,
                "duration_minutes": end_minutes - start_minutes,
                "is_blocked": bool(interval["blocked"]),
            }
            (blocked_intervals if interval["blocked"] else teaching_slots).append(row)
    return build_multi_shift_period_config_snapshot(
        institution_id=institution_id,
        academic_year_id=academic_year_id,
        calendar_status="PROVISIONAL",
        shift_calendars={
            "SHIFT-Y4-01": {
                "teaching_slots": teaching_slots,
                "blocked_intervals": blocked_intervals,
            },
        },
    )


def _logical_coordinate(physical_grid_column: int) -> int:
    if physical_grid_column < 1 or physical_grid_column > 7:
        raise ValueError(f"Unsupported source grid column {physical_grid_column}; expected 1–7")
    if physical_grid_column == 5:
        raise ValueError("A teaching occurrence cannot be placed in the lunch-break grid column")
    return 1 if physical_grid_column == 1 else physical_grid_column + 1


def _logical_span(physical_columns: Sequence[int]) -> int:
    if not physical_columns:
        raise ValueError("Occurrence has no source grid position")
    columns = sorted(set(int(value) for value in physical_columns))
    if columns[-1] - columns[0] + 1 != len(columns):
        raise ValueError("Occurrence spans a gap or an unrepresented source grid column")
    if 5 in columns:
        raise ValueError("Occurrence crosses the lunch-break grid column")
    return len(columns) + (1 if 1 in columns else 0)


async def _count(db: AsyncSession, model: Any, institution_id: int, *predicates: Any) -> int:
    statement = select(func.count()).select_from(model).where(model.institution_id == institution_id, *predicates)
    return int((await db.execute(statement)).scalar_one())


def _count_entry(source: int, persisted: int, readback: int, field_diff: int = 0) -> Dict[str, int]:
    return {
        "source": int(source),
        "parsed": int(source),
        "persisted": int(persisted),
        "readback": int(readback),
        "missing": max(0, int(source) - int(readback)),
        "extra": max(0, int(readback) - int(source)),
        "field_diff_count": int(field_diff),
    }


class CollegeWorkbookImportService:
    """Build a new College B tenant and import the whole source-only report atomically."""

    @staticmethod
    async def persist_college_b_report(
        db: AsyncSession,
        *,
        workbook_bytes: bytes,
        filename: str,
        institution_name: str = "College B",
        institution_short_name: str = "COLB",
        academic_year: int = 2026,
        semester: int = 1,
        department_code: str = "CSE",
        branch_code: str = "CSE",
        year_level: int = 4,
        section_strength: int = 60,
        room_capacity: int = 60,
        employee_id_prefix: str = "COLB-FAC",
    ) -> Dict[str, Any]:
        fingerprint = source_fingerprint(workbook_bytes)
        package = extract_source_report_package(workbook_bytes)
        if package.diagnostics:
            raise ValueError("Source report row-count validation failed: " + " ".join(package.diagnostics))

        inst_name = institution_name.strip()
        short_name = institution_short_name.strip().upper()
        dept_code = department_code.strip().upper()
        branch_norm = branch_code.strip().upper()
        prefix = employee_id_prefix.strip().upper()
        if not inst_name or not short_name or not dept_code or not branch_norm or not prefix:
            raise ValueError("Institution, department, branch and employee ID prefix must not be blank")
        if len(short_name) > 50 or len(prefix) > 20 or len(dept_code) > 20 or len(branch_norm) > 20:
            raise ValueError("An institution, department, branch, or employee prefix exceeds its supported length")
        if academic_year < 2000 or semester < 1 or semester > 3 or year_level != 4:
            raise ValueError("The import target must be a valid academic year, semester, and fourth-year scope")
        if section_strength < 1 or room_capacity < 1:
            raise ValueError("Section strength and room capacity must be positive")

        scope = {
            "institution_name": inst_name,
            "institution_short_name": short_name,
            "academic_year": academic_year,
            "semester": semester,
            "department_code": dept_code,
            "branch_code": branch_norm,
            "year_level": year_level,
            "section_strength": section_strength,
            "room_capacity": room_capacity,
            "employee_id_prefix": prefix,
            "start_date": None,
            "end_date": None,
            "calendar_shift_code": "SHIFT-Y4-01",
            "calendar_is_provisional": True,
        }

        existing_institution = (await db.execute(
            select(Institution).where(func.upper(Institution.short_name) == short_name)
        )).scalar_one_or_none()
        if existing_institution is not None:
            institution_id = int(existing_institution.id)
            await _activate_tenant_scope(db, institution_id)
            existing_batch = (await db.execute(select(CollegeWorkbookImportBatch).where(
                CollegeWorkbookImportBatch.institution_id == institution_id,
                CollegeWorkbookImportBatch.source_fingerprint == fingerprint,
            ))).scalar_one_or_none()
            if existing_batch is not None:
                recorded_scope = existing_batch.scope or {}
                if any(recorded_scope.get(key) != value for key, value in scope.items()):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="This workbook fingerprint was already imported with different target configuration.",
                    )
                return await CollegeWorkbookImportService.get_batch_readback(
                    db, int(existing_batch.id), institution_id=institution_id, idempotent=True,
                )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Institution {short_name!r} already exists without this import fingerprint; refusing an unreviewed merge.",
            )

        from app.models.timetable import TimetableEntry, TimetableVersion

        source_rows = _records(package)
        institution_payload = InstitutionCreateRequest(
            name=inst_name,
            short_name=short_name,
            country=None,
            timezone="UTC",
            academic_year_start_month=7,
            preset_key="CUSTOM",
            working_days=[day for day, _ in _WEEKDAYS],
            daily_periods=8,
            period_duration_minutes=50,
            morning_start="08:30",
            defer_timegrid=True,
            seed_default_constraints=True,
        )
        inst_result = await InstitutionService.create_institution(db, institution_payload, commit=False)
        institution_id = int(inst_result["institution"]["id"])

        academic_row = AcademicYear(
            institution_id=institution_id,
            year=academic_year,
            semester=semester,
            label=f"{academic_year}-{str(academic_year + 1)[-2:]} Sem {semester}",
            is_current=False,
            start_date=None,
            end_date=None,
        )
        department = Department(
            institution_id=institution_id,
            code=dept_code,
            name="Computer Science and Engineering",
            program_type="UG",
        )
        db.add_all([academic_row, department])
        await db.flush()
        academic_year_id = _int_id(academic_row, "academic year")
        department_id = _int_id(department, "department")

        branch = Branch(
            institution_id=institution_id,
            dept_id=department_id,
            code=branch_norm,
            name="Computer Science and Engineering",
        )
        db.add(branch)
        await db.flush()
        branch_id = _int_id(branch, "branch")

        batch = CollegeWorkbookImportBatch(
            institution_id=institution_id,
            source_fingerprint=fingerprint,
            source_filename=filename[:200],
            status="IMPORTED",
            scope={**scope, "academic_year_id": academic_year_id, "department_id": department_id, "branch_id": branch_id},
            counts={},
            readme_metadata=package.readme_metadata,
            diagnostics=[
                "Faculty and room candidates remain pending and are not assigned to timetable entries.",
                "Observed demand is retained separately from approved curriculum demand.",
                "The P1-P2 window is stored as one 120-minute interval spanning logical coordinates 1-2; no internal clock boundary was invented.",
                "The source timetable is a non-current imported draft and remains unpublished.",
            ],
        )
        db.add(batch)
        await db.flush()
        batch_id = _int_id(batch, "import batch")

        section_rows = [_json_row(item) for item in source_rows["Sections"]]
        sections_by_name: Dict[str, Section] = {}
        section_records_by_name: Dict[str, Mapping[str, Any]] = {}
        for row in section_rows:
            name = _record_key(row, "Section")
            if name in sections_by_name:
                raise ValueError(f"Duplicate section {name!r} in source report")
            section = Section(
                institution_id=institution_id,
                branch_id=branch_id,
                year_level=year_level,
                label=name,
                name=name,
                strength=section_strength,
                academic_year_id=academic_year_id,
                is_active=True,
            )
            sections_by_name[name] = section
            section_records_by_name[name] = row
            db.add(section)
        if len(sections_by_name) != 19:
            raise ValueError(f"Expected 19 sections, received {len(sections_by_name)}")
        await db.flush()
        sections_by_name = dict(sections_by_name)

        subject_rows = [_json_row(item) for item in source_rows["Subject Mapping"]]
        subjects_by_code: Dict[str, Subject] = {}
        subject_records_by_code: Dict[str, Mapping[str, Any]] = {}
        alias_to_code: Dict[str, str] = {}
        for row in subject_rows:
            raw_code = _record_key(row, "Config code").upper()
            canonical = _SUBJECTS.get(raw_code)
            if canonical is None:
                raise ValueError(f"Unrecognized source subject code {raw_code!r}")
            code, full_name, aliases = canonical
            if str(row.get("Full name") or "").strip() == "":
                raise ValueError(f"Missing full name for source subject {code}")
            for alias in _parse_aliases(row.get("Raw aliases"), str(row.get("Canonical alias") or "")) + list(aliases):
                alias_to_code[alias.casefold()] = code
            if code in subjects_by_code:
                raise ValueError(f"Duplicate subject code {code!r} in source report")
            subject = Subject(
                institution_id=institution_id,
                dept_id=department_id,
                code=code,
                full_name=full_name,
                lecture_hours=0,
                tutorial_hours=0,
                lab_hours=0,
                is_lab=False,
                slot_type="UNSPECIFIED",
                requires_consecutive=None,
                title_aliases=list(dict.fromkeys([*aliases, str(row.get("Canonical alias") or "").strip()])),
            )
            subjects_by_code[code] = subject
            subject_records_by_code[code] = row
            db.add(subject)
        if len(subjects_by_code) != 8:
            raise ValueError(f"Expected 8 subjects, received {len(subjects_by_code)}")
        await db.flush()

        room_rows = [_json_row(item) for item in source_rows["Rooms"]]
        rooms_by_code: Dict[str, Room] = {}
        room_records_by_code: Dict[str, Mapping[str, Any]] = {}
        for row in room_rows:
            code = _record_key(row, "Printed room ID").strip().upper()
            if code in rooms_by_code:
                raise ValueError(f"Duplicate room code {code!r} in source report")
            room = Room(
                institution_id=institution_id,
                dept_id=department_id,
                code=code,
                room_type="unspecified",
                capacity=room_capacity,
                block="UNSPECIFIED",
                floor=None,
                gpu_capable=False,
                is_available=True,
                aliases=[code],
            )
            rooms_by_code[code] = room
            room_records_by_code[code] = row
            db.add(room)
        if len(rooms_by_code) != 44:
            raise ValueError(f"Expected 44 room codes, received {len(rooms_by_code)}")
        await db.flush()

        faculty_rows = [_json_row(item) for item in source_rows["Faculty Index"]]
        faculty_by_local_key: Dict[str, Faculty] = {}
        faculty_records_by_row: Dict[int, Tuple[Faculty, str]] = {}
        for index, row in enumerate(faculty_rows, start=1):
            name = _record_key(row, "Exact parsed name")
            local_key = str(row.get("Generated local candidate key") or "").strip()
            employee_id = f"{prefix}-{index:04d}"
            contact = str(row.get("Printed contacts (text)") or "").strip()
            faculty = Faculty(
                institution_id=institution_id,
                dept_id=department_id,
                employee_id=employee_id,
                name=name,
                designation="Unspecified",
                phone=contact if contact and len(contact) <= 30 else None,
                email=None,
                is_external=False,
                aliases=[],
                availability=None,
                subject_preferences=[],
            )
            if local_key:
                if local_key in faculty_by_local_key:
                    raise ValueError(f"Duplicate source faculty candidate key {local_key!r}")
                faculty_by_local_key[local_key] = faculty
            faculty_records_by_row[index + 1] = (faculty, employee_id)
            db.add(faculty)
        if len(faculty_rows) != 113:
            raise ValueError(f"Expected 113 faculty identity candidates, received {len(faculty_rows)}")
        await db.flush()

        shift_code = "SHIFT-Y4-01"
        day_codes = [day for day, _ in _WEEKDAYS]
        expected_coordinates = {day: list(range(1, 9)) for day in day_codes}
        shift = CalendarShift(
            institution_id=institution_id,
            academic_year_id=academic_year_id,
            code=shift_code,
            name="Fourth Year CSE Shift",
            start_time=time(8, 30),
            end_time=time(16, 0),
            expected_working_days=day_codes,
            expected_periods_by_day=expected_coordinates,
            is_default=True,
            is_active=True,
        )
        db.add(shift)
        await db.flush()

        for section in sections_by_name.values():
            db.add(SectionProfile(
                institution_id=institution_id,
                section_id=_int_id(section, "section"),
                shift_code=shift_code,
            ))

        calendar_intervals = _calendar_intervals()
        slot_by_day_coordinate: Dict[Tuple[str, int], TimeSlot] = {}
        for day_code, _ in _WEEKDAYS:
            for interval in calendar_intervals:
                start_time = _time(interval["start"])
                end_time = _time(interval["end"])
                period = interval["period"]
                label = interval["label"]
                time_slot = TimeSlot(
                    institution_id=institution_id,
                    academic_year_id=academic_year_id,
                    shift_code=shift_code,
                    day=day_code,
                    period=period,
                    coordinate_span=int(interval["coordinate_span"]),
                    slot_label=label,
                    start_time=start_time,
                    end_time=end_time,
                    is_blocked=bool(interval["blocked"]),
                )
                db.add(time_slot)
                if period is not None:
                    slot_by_day_coordinate[(day_code, int(period))] = time_slot
                minutes = int((end_time.hour * 60 + end_time.minute) - (start_time.hour * 60 + start_time.minute))
                config_period = int(period) if period is not None else (-1 if label == "TRANSITION 1" else -2)
                db.add(InstitutionPeriodConfig(
                    institution_id=institution_id,
                    academic_year_id=academic_year_id,
                    shift_id=shift_code,
                    day=day_code,
                    period=config_period,
                    coordinate_span=int(interval["coordinate_span"]),
                    slot_label=label,
                    start_time=start_time,
                    end_time=end_time,
                    duration_minutes=minutes,
                    is_blocked=bool(interval["blocked"]),
                    block_reason=interval["reason"],
                ))
        await db.flush()

        position_rows = [_json_row(item) for item in source_rows["Grid Positions"]]
        grid_by_anchor: Dict[str, List[Mapping[str, Any]]] = {}
        for row in position_rows:
            anchor = str(row.get("Source anchor") or "").strip()
            if anchor:
                grid_by_anchor.setdefault(anchor, []).append(row)

        timetable_version = TimetableVersion(
            institution_id=institution_id,
            academic_year_id=academic_year_id,
            version_label=f"COLB-DRAFT-{fingerprint[:8]}",
            valid_from=None,
            is_current=False,
            source="IMPORTED",
            notes="Source-only CSE fourth-year import. Assignments and observed curriculum are pending review; not approved or published.",
            period_config_snapshot=_version_calendar_snapshot(institution_id, academic_year_id),
            constraint_config_snapshot=None,
            session_contract_snapshot=None,
        )
        db.add(timetable_version)
        await db.flush()
        version_id = _int_id(timetable_version, "draft timetable version")

        occurrence_rows = [_json_row(item) for item in source_rows["Occurrences"]]
        occurrence_by_anchor: Dict[str, Mapping[str, Any]] = {}
        entry_by_anchor: Dict[str, TimetableEntry] = {}
        for row in occurrence_rows:
            anchor = _record_key(row, "Occurrence ID")
            if anchor in occurrence_by_anchor:
                raise ValueError(f"Duplicate occurrence identifier {anchor!r}")
            occurrence_by_anchor[anchor] = row
            positions = grid_by_anchor.get(anchor, [])
            if not positions:
                raise ValueError(f"Occurrence {anchor!r} has no matching source grid position")
            physical_columns = [_int(item.get("Grid column"), "Grid column") for item in positions]
            start_column = min(physical_columns)
            logical_start = _logical_coordinate(start_column)
            span_periods = _logical_span(physical_columns)
            day_text = _record_key(row, "Day").casefold()
            day_code = _DAY_CODES.get(day_text)
            if not day_code:
                raise ValueError(f"Unsupported source weekday {row.get('Day')!r} in occurrence {anchor}")
            section_name = _record_key(row, "Section")
            section = sections_by_name.get(section_name)
            if section is None:
                raise ValueError(f"Occurrence {anchor!r} references unknown section {section_name!r}")
            config_code = str(row.get("Config code") or "").strip().upper()
            subject = subjects_by_code.get(config_code)
            if subject is None:
                alias = str(row.get("Canonical subject") or "").strip().casefold()
                config_code = alias_to_code.get(alias, config_code)
                subject = subjects_by_code.get(config_code)
            if subject is None:
                raise ValueError(f"Occurrence {anchor!r} references unknown subject code {config_code!r}")
            time_slot = slot_by_day_coordinate.get((day_code, logical_start))
            if time_slot is None:
                raise ValueError(f"Occurrence {anchor!r} has no calendar time slot at {day_code} coordinate {logical_start}")
            printed_component = str(row.get("Printed component") or "").strip().upper()
            entry_type = printed_component if printed_component in {"L", "T", "P"} else "UNSPECIFIED"
            raw_activity = str(row.get("Raw activity") or "").strip()
            raw_room = str(row.get("Printed room") or row.get("Room candidate") or "").strip()
            physical_calendar = {
                1: ("08:30", "10:30"),
                2: ("10:50", "11:40"),
                3: ("11:40", "12:30"),
                4: ("12:45", "13:30"),
                6: ("14:20", "15:10"),
                7: ("15:10", "16:00"),
            }
            observed_start = str(row.get("Start") or "").strip()
            observed_end = str(row.get("Config end") or "").strip()
            if observed_start != physical_calendar[start_column][0]:
                raise ValueError(f"Occurrence {anchor!r} start time does not match normalized source grid calendar")
            if observed_end != physical_calendar[max(physical_columns)][1]:
                raise ValueError(f"Occurrence {anchor!r} end time does not match normalized source grid calendar")
            entry = TimetableEntry(
                institution_id=institution_id,
                timetable_version_id=version_id,
                section_id=_int_id(section, "section"),
                subject_id=_int_id(subject, "subject"),
                room_id=None,
                time_slot_id=_int_id(time_slot, "time slot"),
                faculty_ids=None,
                entry_type=entry_type,
                is_global_sync=False,
                span_periods=span_periods,
                raw_subject_text=raw_activity[:100] if raw_activity else str(row.get("Canonical subject") or "")[:100],
                raw_room_text=raw_room[:50] if raw_room else None,
            )
            entry_by_anchor[anchor] = entry
            db.add(entry)
        if len(occurrence_by_anchor) != 446:
            raise ValueError(f"Expected 446 source occurrences, received {len(occurrence_by_anchor)}")
        await db.flush()

        source_record_objects: List[CollegeWorkbookImportRecord] = []
        source_record_by_sheet_row: Dict[Tuple[str, int], CollegeWorkbookImportRecord] = {}
        for item in package.records:
            worksheet = str(item["worksheet"])
            source_row = int(item["source_row"])
            record = CollegeWorkbookImportRecord(
                institution_id=institution_id,
                batch_id=batch_id,
                worksheet=worksheet,
                source_row=source_row,
                record_key=item.get("record_key"),
                payload=item["payload"],
                generated_values={},
            )
            source_record_objects.append(record)
            source_record_by_sheet_row[(worksheet, source_row)] = record
            db.add(record)

        for item in source_rows["Sections"]:
            row = _json_row(item)
            record = source_record_by_sheet_row[("Sections", int(item["source_row"]))]
            section = sections_by_name[_record_key(row, "Section")]
            record.resolved_entity = "sections"
            record.resolved_record_id = _int_id(section, "section")
            record.generated_values = {"strength": section_strength, "basis": "user-authorized provisional default"}
        for item in source_rows["Subject Mapping"]:
            row = _json_row(item)
            code = _record_key(row, "Config code").upper()
            record = source_record_by_sheet_row[("Subject Mapping", int(item["source_row"]))]
            subject = subjects_by_code[code]
            record.resolved_entity = "subjects"
            record.resolved_record_id = _int_id(subject, "subject")
            record.generated_values = {"canonical_aliases": list(subject.title_aliases or []), "curriculum_status": "UNAPPROVED"}
        for item in source_rows["Rooms"]:
            row = _json_row(item)
            code = _record_key(row, "Printed room ID").upper()
            record = source_record_by_sheet_row[("Rooms", int(item["source_row"]))]
            room = rooms_by_code[code]
            record.resolved_entity = "rooms"
            record.resolved_record_id = _int_id(room, "room")
            record.generated_values = {"capacity": room_capacity, "basis": "user-authorized provisional default", "physical_mapping": None}
        for row_number, (faculty, employee_id) in faculty_records_by_row.items():
            record = source_record_by_sheet_row[("Faculty Index", row_number)]
            record.resolved_entity = "faculty"
            record.resolved_record_id = _int_id(faculty, "faculty")
            record.generated_values = {"employee_id": employee_id, "basis": "generated candidate identifier", "identity_status": "UNVERIFIED_CANDIDATE"}
        for item in source_rows["Occurrences"]:
            row = _json_row(item)
            anchor = _record_key(row, "Occurrence ID")
            record = source_record_by_sheet_row[("Occurrences", int(item["source_row"]))]
            entry = entry_by_anchor[anchor]
            record.resolved_entity = "timetable_entries"
            record.resolved_record_id = _int_id(entry, "draft timetable entry")
            record.generated_values = {
                "faculty_assignment": "PENDING_APPROVAL",
                "room_assignment": "PENDING_APPROVAL",
                "span_periods": int(entry.span_periods),
                "entry_type": entry.entry_type,
            }

        await db.flush()
        evidence_by_sheet_key: Dict[Tuple[str, str], CollegeWorkbookImportRecord] = {}
        for item in package.records:
            payload = item["payload"]
            key = str(item.get("record_key") or "")
            evidence_by_sheet_key[(str(item["worksheet"]), key)] = source_record_by_sheet_row[
                (str(item["worksheet"]), int(item["source_row"]))
            ]

        section_id_by_name = {name: _int_id(row, "section") for name, row in sections_by_name.items()}
        subject_id_by_code = {code: _int_id(row, "subject") for code, row in subjects_by_code.items()}
        observed_rows = source_rows["Observed Demand"]
        for item in observed_rows:
            row = _json_row(item)
            section_name = _record_key(row, "Section")
            code = _record_key(row, "Config code").upper()
            subject = subjects_by_code.get(code)
            if subject is None:
                code = alias_to_code.get(str(row.get("Canonical subject") or "").casefold(), code)
                subject = subjects_by_code.get(code)
            if subject is None:
                raise ValueError(f"Observed demand references unknown subject {code!r}")
            source_record = source_record_by_sheet_row[("Observed Demand", int(item["source_row"]))]
            db.add(CollegeSourceObservedDemand(
                institution_id=institution_id,
                batch_id=batch_id,
                section_id=section_id_by_name[section_name],
                subject_id=subject_id_by_code[code],
                source_record_id=_int_id(source_record, "observed demand source record"),
                observed_blocks=_int(row.get("Blocks"), "Blocks"),
                observed_grid_positions=_int(row.get("Grid positions"), "Grid positions"),
                lecture_positions=_int(row.get("L positions"), "L positions", 0),
                tutorial_positions=_int(row.get("T positions"), "T positions", 0),
                practical_positions=_int(row.get("P positions"), "P positions", 0),
                unmarked_positions=_int(row.get("Unmarked"), "Unmarked", 0),
                minor_positions=_int(row.get("Minor"), "Minor", 0),
                observed_minutes_per_week=_int(row.get("Corrected min/week"), "Corrected min/week"),
                approved_sessions_per_week=None,
                approved_minutes_per_week=None,
                status="OBSERVED_ONLY",
            ))
        component_rows = source_rows["Component Demand"]
        for item in component_rows:
            row = _json_row(item)
            section_name = _record_key(row, "Section")
            code = _record_key(row, "Code").upper()
            subject = subjects_by_code.get(code)
            if subject is None:
                code = alias_to_code.get(str(row.get("Subject") or "").casefold(), code)
                subject = subjects_by_code.get(code)
            if subject is None:
                raise ValueError(f"Component demand references unknown subject {code!r}")
            source_record = source_record_by_sheet_row[("Component Demand", int(item["source_row"]))]
            raw_anchors = str(row.get("Source anchors") or "").strip()
            anchors = [part.strip() for part in raw_anchors.split("/") if part.strip()]
            db.add(CollegeSourceComponentDemand(
                institution_id=institution_id,
                batch_id=batch_id,
                section_id=section_id_by_name[section_name],
                subject_id=subject_id_by_code[code],
                source_record_id=_int_id(source_record, "component demand source record"),
                component_label=_record_key(row, "Printed component / activity"),
                observed_blocks=_int(row.get("Observed blocks/week"), "Observed blocks/week"),
                observed_positions=_int(row.get("Observed positions/week"), "Observed positions/week"),
                observed_minutes=_int(row.get("Observed minutes/week"), "Observed minutes/week"),
                approved_blocks=None,
                approved_minutes=None,
                status="OBSERVED_ONLY_PENDING_APPROVAL",
                source_anchors=anchors,
            ))

        if len(package.records) != 4697:
            raise ValueError(f"Expected 4,697 source evidence rows, received {len(package.records)}")
        if len(observed_rows) != 133 or len(component_rows) != 228 or len(occurrence_rows) != 446:
            raise ValueError("Source demand or occurrence counts do not match the reviewed report contract")

        entity_ids = {
            "Sections": [_int_id(row, "section") for row in sections_by_name.values()],
            "Subject Mapping": [_int_id(row, "subject") for row in subjects_by_code.values()],
            "Faculty Index": [_int_id(row[0], "faculty") for row in faculty_records_by_row.values()],
            "Rooms": [_int_id(row, "room") for row in rooms_by_code.values()],
        }
        batch_scope = dict(batch.scope)
        batch_scope["entity_ids"] = entity_ids
        batch_scope["draft"] = {
            "version_id": version_id,
            "entry_count": len(entry_by_anchor),
            "is_current": False,
            "published": False,
        }
        batch.scope = batch_scope

        source_digest_by_sheet = {
            worksheet: _payload_digest(
                (int(item["source_row"]), item["payload"])
                for item in package.records
                if item["worksheet"] == worksheet
            )
            for worksheet in package.source_counts
        }
        # Flush observed/component demand rows before taking persisted counts.
        # The session uses autoflush=False, so pending demand records would
        # otherwise be omitted from these validation queries.
        await db.flush()
        persisted_counts: Dict[str, int] = {}
        count_models = {
            "Sections": (Section, (Section.id.in_(entity_ids["Sections"]),)),
            "Subject Mapping": (Subject, (Subject.id.in_(entity_ids["Subject Mapping"]),)),
            "Observed Demand": (CollegeSourceObservedDemand, (CollegeSourceObservedDemand.batch_id == batch_id,)),
            "Component Demand": (CollegeSourceComponentDemand, (CollegeSourceComponentDemand.batch_id == batch_id,)),
            "Occurrences": (TimetableEntry, (TimetableEntry.timetable_version_id == version_id,)),
            "Faculty Index": (Faculty, (Faculty.id.in_(entity_ids["Faculty Index"]),)),
            "Rooms": (Room, (Room.id.in_(entity_ids["Rooms"]),)),
        }
        for worksheet in package.source_counts:
            if worksheet in count_models:
                model, predicates = count_models[worksheet]
                persisted_counts[worksheet] = await _count(db, model, institution_id, *predicates)
            else:
                persisted_counts[worksheet] = await _count(
                    db,
                    CollegeWorkbookImportRecord,
                    institution_id,
                    CollegeWorkbookImportRecord.batch_id == batch_id,
                    CollegeWorkbookImportRecord.worksheet == worksheet,
                )
        batch.counts = {
            "source_counts": package.source_counts,
            "persisted_counts": persisted_counts,
            "source_digest_by_sheet": source_digest_by_sheet,
            "total_source_records": len(package.records),
        }
        await db.flush()
        await db.commit()

        return await CollegeWorkbookImportService.get_batch_readback(
            db,
            batch_id,
            institution_id=institution_id,
            idempotent=False,
        )

    @staticmethod
    async def persist_cse4_approval_mappings(
        db: AsyncSession,
        *,
        workbook_bytes: bytes,
        filename: str,
        institution_short_name: str = "COLB",
        academic_year: int = 2026,
        semester: int = 1,
    ) -> Dict[str, Any]:
        """Store source-based proposals as tenant-scoped evidence only.

        This path deliberately does not update rooms, faculty assignments,
        demand, section strength, shift calendars, or timetable entries.
        """
        package: ApprovalMappingPackage = extract_approval_mapping_package(workbook_bytes)
        if package.diagnostics:
            raise ValueError("Approval mapping report validation failed: " + " ".join(package.diagnostics))

        short_name = institution_short_name.strip().upper()
        if (short_name, academic_year, semester) != ("COLB", 2026, 1):
            raise ValueError("This CSE4 approval-mappings report is scoped only to College B (COLB), 2026–27, Semester 1.")

        institution = (await db.execute(
            select(Institution).where(func.upper(Institution.short_name) == short_name)
        )).scalar_one_or_none()
        if institution is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Target institution {short_name!r} was not found; create its base College B setup first.",
            )
        institution_id = int(institution.id)
        await _activate_tenant_scope(db, institution_id)

        academic_row = (await db.execute(select(AcademicYear).where(
            AcademicYear.institution_id == institution_id,
            AcademicYear.year == academic_year,
            AcademicYear.semester == semester,
        ))).scalar_one_or_none()
        if academic_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The target academic year and semester are not configured for this institution.",
            )

        fingerprint = source_fingerprint(workbook_bytes)
        existing = (await db.execute(select(CollegeWorkbookImportBatch).where(
            CollegeWorkbookImportBatch.institution_id == institution_id,
            CollegeWorkbookImportBatch.source_fingerprint == fingerprint,
        ))).scalar_one_or_none()
        if existing is not None:
            existing_scope = existing.scope or {}
            if (
                existing_scope.get("source_kind") != "CSE4_SOURCE_BASED_APPROVAL_MAPPINGS"
                or existing_scope.get("academic_year_id") != int(academic_row.id)
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This workbook fingerprint is already registered for a different import purpose or academic scope.",
                )
            return await CollegeWorkbookImportService.get_batch_readback(
                db,
                int(existing.id),
                institution_id=institution_id,
                idempotent=True,
            )

        try:
            batch = CollegeWorkbookImportBatch(
                institution_id=institution_id,
                source_fingerprint=fingerprint,
                source_filename=filename[:200],
                status="IMPORTED",
                scope={
                    "institution_short_name": short_name,
                    "academic_year": academic_year,
                    "semester": semester,
                    "academic_year_id": int(academic_row.id),
                    "source_kind": "CSE4_SOURCE_BASED_APPROVAL_MAPPINGS",
                    "review_status": "PENDING_APPROVAL",
                    "operational_configuration_applied": False,
                    "proposal_summary": package.summary,
                },
                counts={
                    "source_counts": package.source_counts,
                    "persisted_counts": {},
                    "source_digest_by_sheet": {},
                    "total_source_records": len(package.records),
                },
                readme_metadata=package.start_here_metadata,
                diagnostics=[],
            )
            db.add(batch)
            await db.flush()
            batch_id = int(batch.id)

            for item in package.records:
                db.add(CollegeWorkbookImportRecord(
                    institution_id=institution_id,
                    batch_id=batch_id,
                    worksheet=str(item["worksheet"]),
                    source_row=int(item["source_row"]),
                    record_key=item.get("record_key"),
                    payload=dict(item["payload"]),
                    resolved_entity=None,
                    resolved_record_id=None,
                    generated_values={},
                ))

            source_digest_by_sheet = {
                worksheet: _payload_digest(
                    (int(item["source_row"]), item["payload"])
                    for item in package.records
                    if item["worksheet"] == worksheet
                )
                for worksheet in package.source_counts
            }
            await db.flush()
            persisted_counts = {
                worksheet: await _count(
                    db,
                    CollegeWorkbookImportRecord,
                    institution_id,
                    CollegeWorkbookImportRecord.batch_id == batch_id,
                    CollegeWorkbookImportRecord.worksheet == worksheet,
                )
                for worksheet in package.source_counts
            }
            batch.counts = {
                "source_counts": package.source_counts,
                "persisted_counts": persisted_counts,
                "source_digest_by_sheet": source_digest_by_sheet,
                "total_source_records": len(package.records),
            }
            await db.commit()
        except IntegrityError as exc:
            original = getattr(exc, "orig", None)
            diagnostic = getattr(original, "diag", None)
            constraint = getattr(diagnostic, "constraint_name", None)
            message = str(original or exc).casefold()
            is_fingerprint_race = (
                constraint == "uq_college_import_tenant_fingerprint"
                or "uq_college_import_tenant_fingerprint" in message
                or "college_workbook_import_batches.institution_id, college_workbook_import_batches.source_fingerprint" in message
            )
            if not is_fingerprint_race:
                raise
            await db.rollback()
            await _activate_tenant_scope(db, institution_id)
            raced_batch = (await db.execute(select(CollegeWorkbookImportBatch).where(
                CollegeWorkbookImportBatch.institution_id == institution_id,
                CollegeWorkbookImportBatch.source_fingerprint == fingerprint,
            ))).scalar_one_or_none()
            if raced_batch is None:
                raise
            raced_scope = raced_batch.scope or {}
            if (
                raced_scope.get("source_kind") != "CSE4_SOURCE_BASED_APPROVAL_MAPPINGS"
                or raced_scope.get("academic_year_id") != int(academic_row.id)
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This workbook fingerprint was concurrently imported for a different purpose or academic scope.",
                ) from exc
            return await CollegeWorkbookImportService.get_batch_readback(
                db,
                int(raced_batch.id),
                institution_id=institution_id,
                idempotent=True,
            )

        result = await CollegeWorkbookImportService.get_batch_readback(
            db,
            batch_id,
            institution_id=institution_id,
            idempotent=False,
        )
        result["proposal_state"] = "PENDING_APPROVAL"
        result["operational_configuration_applied"] = False
        result["proposal_summary"] = package.summary
        return result

    @staticmethod
    async def _get_cse4_review_batch(
        db: AsyncSession,
        batch_id: int,
        *,
        lock: bool = False,
    ) -> Tuple[CollegeWorkbookImportBatch, int]:
        institution = (await db.execute(select(Institution).where(
            func.upper(Institution.short_name) == "COLB",
        ))).scalar_one_or_none()
        if institution is None:
            raise HTTPException(status_code=404, detail="College B is not configured.")
        institution_id = int(institution.id)
        await _activate_tenant_scope(db, institution_id)
        academic_row = (await db.execute(select(AcademicYear).where(
            AcademicYear.institution_id == institution_id,
            AcademicYear.year == 2026,
            AcademicYear.semester == 1,
        ))).scalar_one_or_none()
        if academic_row is None:
            raise HTTPException(status_code=404, detail="College B 2026–27 Semester 1 is not configured.")

        statement = select(CollegeWorkbookImportBatch).where(
            CollegeWorkbookImportBatch.id == batch_id,
            CollegeWorkbookImportBatch.institution_id == institution_id,
        )
        if lock:
            statement = statement.with_for_update()
        batch = (await db.execute(statement)).scalar_one_or_none()
        if batch is None:
            raise HTTPException(status_code=404, detail="Approval-mappings batch was not found for College B.")
        scope = batch.scope or {}
        if (
            scope.get("source_kind") != "CSE4_SOURCE_BASED_APPROVAL_MAPPINGS"
            or scope.get("academic_year_id") != int(academic_row.id)
            or int(scope.get("academic_year", 0)) != 2026
            or int(scope.get("semester", 0)) != 1
        ):
            raise HTTPException(status_code=404, detail="The requested batch is not the College B CSE4 approval-mappings report.")
        return batch, institution_id

    @staticmethod
    def _cse4_review_metadata(record: CollegeWorkbookImportRecord) -> Dict[str, Any]:
        generated_values = record.generated_values
        if generated_values is None:
            generated_values = {}
        if not isinstance(generated_values, dict):
            raise HTTPException(status_code=409, detail="Stored approval review metadata is malformed.")
        review = generated_values.get("cse4_approval_review")
        if review is None:
            return {}
        if not isinstance(review, dict):
            raise HTTPException(status_code=409, detail="Stored approval review metadata is malformed.")
        approved_values = review.get("approved_values")
        history = review.get("history")
        if (approved_values is not None and not isinstance(approved_values, dict)) or (
            history is not None and not isinstance(history, list)
        ):
            raise HTTPException(status_code=409, detail="Stored approval review metadata is malformed.")
        return review

    @staticmethod
    def _cse4_review_record(record: CollegeWorkbookImportRecord) -> Dict[str, Any]:
        review = CollegeWorkbookImportService._cse4_review_metadata(record)
        return {
            "id": int(record.id),
            "batch_id": int(record.batch_id),
            "worksheet": str(record.worksheet),
            "source_row": int(record.source_row),
            "record_key": record.record_key,
            "payload": dict(record.payload or {}),
            "decision": review.get("decision", "PENDING"),
            "approved_values": dict(review.get("approved_values") or {}),
            "reason": review.get("reason"),
            "reviewed_by": review.get("reviewed_by"),
            "reviewed_at": review.get("reviewed_at"),
            "history": list(review.get("history") or []),
        }

    @staticmethod
    async def list_cse4_approval_review_records(
        db: AsyncSession,
        batch_id: int,
        *,
        worksheet: Optional[str] = None,
        decision_status: Optional[str] = None,
        offset: int = 0,
        limit: int = 50,
    ) -> Dict[str, Any]:
        batch, institution_id = await CollegeWorkbookImportService._get_cse4_review_batch(db, batch_id)
        filters = [
            CollegeWorkbookImportRecord.institution_id == institution_id,
            CollegeWorkbookImportRecord.batch_id == batch_id,
            CollegeWorkbookImportRecord.worksheet.in_(tuple(_CSE4_REVIEW_FIELDS)),
        ]
        if worksheet:
            if worksheet not in _CSE4_REVIEW_FIELDS:
                raise HTTPException(status_code=422, detail="This worksheet does not contain reviewable approval decisions.")
            filters.append(CollegeWorkbookImportRecord.worksheet == worksheet)

        requested_status = decision_status.strip().upper() if decision_status else None
        if requested_status:
            if requested_status not in {*_CSE4_REVIEW_DECISIONS, "PENDING"}:
                raise HTTPException(status_code=422, detail="decision_status must be PENDING, APPROVED, REJECTED, or NEEDS_INFO.")
            decision_expr = CollegeWorkbookImportRecord.generated_values["cse4_approval_review"]["decision"].as_string()
            filters.append(decision_expr.is_(None) if requested_status == "PENDING" else decision_expr == requested_status)
        review_decision_expr = CollegeWorkbookImportRecord.generated_values["cse4_approval_review"]["decision"].as_string()
        summary_rows = (await db.execute(
            select(review_decision_expr, func.count())
            .select_from(CollegeWorkbookImportRecord)
            .where(
                CollegeWorkbookImportRecord.institution_id == institution_id,
                CollegeWorkbookImportRecord.batch_id == batch_id,
                CollegeWorkbookImportRecord.worksheet.in_(tuple(_CSE4_REVIEW_FIELDS)),
            )
            .group_by(review_decision_expr)
        )).all()
        decision_summary = {"pending": 0, "approved": 0, "rejected": 0, "needs_info": 0}
        for raw_decision, count in summary_rows:
            normalized = str(raw_decision or "PENDING").casefold()
            key = "needs_info" if normalized == "needs_info" else normalized
            if key in decision_summary:
                decision_summary[key] += int(count)

        total = int((await db.execute(
            select(func.count()).select_from(CollegeWorkbookImportRecord).where(*filters)
        )).scalar_one())
        page = (await db.execute(
            select(CollegeWorkbookImportRecord).where(*filters).order_by(
                CollegeWorkbookImportRecord.worksheet,
                CollegeWorkbookImportRecord.source_row,
            ).offset(offset).limit(limit)
        )).scalars().all()
        return {
            "batch_id": int(batch_id),
            "total": total,
            "offset": int(offset),
            "limit": int(limit),
            "operational_configuration_applied": False,
            "decision_summary": decision_summary,
            "records": [CollegeWorkbookImportService._cse4_review_record(row) for row in page],
        }

    @staticmethod
    async def get_latest_cse4_approval_mappings_batch(db: AsyncSession) -> Optional[Dict[str, Any]]:
        institution = (await db.execute(select(Institution).where(
            func.upper(Institution.short_name) == "COLB",
        ))).scalar_one_or_none()
        if institution is None:
            return None
        institution_id = int(institution.id)
        await _activate_tenant_scope(db, institution_id)
        academic_row = (await db.execute(select(AcademicYear).where(
            AcademicYear.institution_id == institution_id,
            AcademicYear.year == 2026,
            AcademicYear.semester == 1,
        ))).scalar_one_or_none()
        if academic_row is None:
            return None
        batch = (await db.execute(select(CollegeWorkbookImportBatch).where(
            CollegeWorkbookImportBatch.institution_id == institution_id,
            CollegeWorkbookImportBatch.scope["source_kind"].as_string() == "CSE4_SOURCE_BASED_APPROVAL_MAPPINGS",
            CollegeWorkbookImportBatch.scope["academic_year_id"].as_integer() == int(academic_row.id),
        ).order_by(CollegeWorkbookImportBatch.id.desc()).limit(1))).scalar_one_or_none()
        if batch is None:
            return None
        scope = batch.scope or {}
        return {
            "batch_id": int(batch.id),
            "status": str(batch.status),
            "institution_id": institution_id,
            "academic_year_id": int(academic_row.id),
            "source_fingerprint": str(batch.source_fingerprint),
            "source_kind": "CSE4_SOURCE_BASED_APPROVAL_MAPPINGS",
            "proposal_state": scope.get("review_status", "PENDING_APPROVAL"),
            "operational_configuration_applied": False,
            "proposal_summary": scope.get("proposal_summary"),
        }

    @staticmethod
    async def save_cse4_approval_review_decision(
        db: AsyncSession,
        batch_id: int,
        record_id: int,
        *,
        decision: str,
        approved_values: Mapping[str, Any],
        reason: str,
        reviewer: str,
        revision: bool = False,
    ) -> Dict[str, Any]:
        batch, institution_id = await CollegeWorkbookImportService._get_cse4_review_batch(db, batch_id)
        record = (await db.execute(select(CollegeWorkbookImportRecord).where(
            CollegeWorkbookImportRecord.id == record_id,
            CollegeWorkbookImportRecord.institution_id == institution_id,
            CollegeWorkbookImportRecord.batch_id == batch_id,
        ).with_for_update())).scalar_one_or_none()
        if record is None:
            raise HTTPException(status_code=404, detail="Approval-mappings source row was not found in this batch.")
        allowed_fields = _CSE4_REVIEW_FIELDS.get(str(record.worksheet))
        if allowed_fields is None:
            raise HTTPException(status_code=422, detail="This worksheet is evidence-only and does not accept approval decisions.")

        normalized_decision = decision.strip().upper()
        if normalized_decision not in _CSE4_REVIEW_DECISIONS:
            raise HTTPException(status_code=422, detail="decision must be APPROVED, REJECTED, or NEEDS_INFO.")
        clean_reason = reason.strip()
        if not clean_reason or len(clean_reason) > 2000:
            raise HTTPException(status_code=422, detail="A reviewer reason between 1 and 2,000 characters is required.")
        if not isinstance(approved_values, Mapping):
            raise HTTPException(status_code=422, detail="approved_values must be an object.")
        unexpected = set(approved_values) - set(allowed_fields)
        if unexpected:
            raise HTTPException(status_code=422, detail="Unsupported approval fields: " + ", ".join(sorted(unexpected)))
        clean_values: Dict[str, Any] = {}
        for key, value in approved_values.items():
            if value is None:
                continue
            if key in _CSE4_INTEGER_REVIEW_FIELDS:
                if type(value) is int and value >= 0:
                    clean_values[key] = value
                elif isinstance(value, str) and value.strip().isdigit():
                    clean_values[key] = int(value.strip())
                else:
                    raise HTTPException(status_code=422, detail=f"{key} must be a non-negative integer.")
                continue
            if isinstance(value, str):
                value = value.strip()
                if len(value) > 200:
                    raise HTTPException(status_code=422, detail=f"{key} must be at most 200 characters.")
                if value:
                    clean_values[key] = value
            elif type(value) is int:
                if value < 0:
                    raise HTTPException(status_code=422, detail=f"{key} cannot be negative.")
                clean_values[key] = value
            elif type(value) is bool:
                clean_values[key] = value
            else:
                raise HTTPException(status_code=422, detail=f"{key} must be text, a non-negative integer, or null.")

        if normalized_decision == "APPROVED":
            missing = set(allowed_fields) - set(clean_values)
            if missing:
                raise HTTPException(status_code=422, detail="APPROVED requires values for: " + ", ".join(sorted(missing)))
            if record.worksheet == "Calendar":
                try:
                    start_time = time.fromisoformat(str(clean_values["approved_start"]))
                    end_time = time.fromisoformat(str(clean_values["approved_end"]))
                except ValueError as exc:
                    raise HTTPException(status_code=422, detail="Calendar approval times must use valid HH:MM values.") from exc
                if end_time <= start_time:
                    raise HTTPException(status_code=422, detail="Calendar approval end must be later than its start.")
            payload_obj = record.payload if isinstance(record.payload, dict) else {}
            recorded_conflicts = set()
            for conflict_key in ("overlapping_rooms", "collision_rooms", "conflict_rooms", "conflicting_rooms", "overlap_evidence", "Overlap Evidence"):
                raw_conflicts = payload_obj.get(conflict_key)
                if isinstance(raw_conflicts, str):
                    for part in raw_conflicts.replace(";", ",").split(","):
                        room_tok = part.split(":", 1)[0].strip().upper()
                        if room_tok:
                            recorded_conflicts.add(room_tok)
                elif isinstance(raw_conflicts, (list, tuple, set)):
                    recorded_conflicts.update(str(part).split(":", 1)[0].strip().upper() for part in raw_conflicts if str(part).strip())
            if record.worksheet == "Room Assignments":
                approved_room_norm = str(clean_values.get("approved_room", "")).strip().upper()
                if approved_room_norm and approved_room_norm in recorded_conflicts:
                    raise HTTPException(
                        status_code=409,
                        detail=f"{approved_room_norm} is recorded as overlapping this occurrence; resolve the collision before approval.",
                    )
        elif clean_values:
            raise HTTPException(status_code=422, detail="Only APPROVED decisions may include approved_values.")

        prior = CollegeWorkbookImportService._cse4_review_metadata(record)
        generated_values = dict(record.generated_values or {})
        if prior.get("decision") in {"APPROVED", "REJECTED"} and not revision:
            raise HTTPException(status_code=409, detail="This row already has a final decision; set revision=true to record a replacement decision.")
        now = datetime.now(timezone.utc).isoformat()
        review = {
            "decision": normalized_decision,
            "approved_values": clean_values,
            "reason": clean_reason,
            "reviewed_by": reviewer[:200],
            "reviewed_at": now,
            "history": list(prior.get("history") or []),
        }
        if prior:
            review["history"].append({key: prior.get(key) for key in ("decision", "approved_values", "reason", "reviewed_by", "reviewed_at")})
        generated_values["cse4_approval_review"] = review
        record.generated_values = generated_values

        scope: Dict[str, Any] = dict(batch.scope or {})
        scope["review_status"] = "IN_REVIEW"
        scope["operational_configuration_applied"] = False
        batch.scope = scope
        await db.commit()
        await db.refresh(record)
        return CollegeWorkbookImportService._cse4_review_record(record)

    @staticmethod
    async def get_batch_readback(
        db: AsyncSession,
        batch_id: int,
        *,
        institution_id: int,
        idempotent: bool = False,
    ) -> Dict[str, Any]:
        await _activate_tenant_scope(db, institution_id)
        batch = (await db.execute(select(CollegeWorkbookImportBatch).where(
            CollegeWorkbookImportBatch.id == batch_id,
            CollegeWorkbookImportBatch.institution_id == institution_id,
        ))).scalar_one_or_none()
        if batch is None:
            raise HTTPException(status_code=404, detail="Import batch not found for this institution.")

        db_counts: Dict[str, int] = {}
        source_record_counts = (await db.execute(
            select(CollegeWorkbookImportRecord.worksheet, func.count())
            .where(
                CollegeWorkbookImportRecord.institution_id == institution_id,
                CollegeWorkbookImportRecord.batch_id == batch_id,
            )
            .group_by(CollegeWorkbookImportRecord.worksheet)
        )).all()
        db_counts.update({str(sheet): int(count) for sheet, count in source_record_counts})

        count_models = {
            "Sections": Section,
            "Subject Mapping": Subject,
            "Observed Demand": CollegeSourceObservedDemand,
            "Component Demand": CollegeSourceComponentDemand,
            "Occurrences": TimetableEntry,
            "Faculty Index": Faculty,
            "Rooms": Room,
        }
        for dataset, model in count_models.items():
            predicates: List[Any] = []
            if dataset == "Observed Demand":
                predicates.append(CollegeSourceObservedDemand.batch_id == batch_id)
            elif dataset == "Component Demand":
                predicates.append(CollegeSourceComponentDemand.batch_id == batch_id)
            elif dataset == "Occurrences":
                predicates.append(TimetableEntry.timetable_version_id == batch.scope.get("draft", {}).get("version_id"))
            elif dataset in {"Sections", "Subject Mapping", "Faculty Index", "Rooms"}:
                ids_field = batch.scope.get("entity_ids", {}).get(dataset, [])
                # An empty (or missing) imported-ID list means this batch
                # persisted none of these entities. Omitting the predicate
                # would count every matching row in the tenant and could make
                # unrelated/pre-existing master data look like this batch's
                # read-back (or falsely report extra rows).
                predicates.append(model.id.in_(ids_field))
            db_counts[dataset] = await _count(db, model, institution_id, *predicates)

        evidence = (await db.execute(select(
            CollegeWorkbookImportRecord.worksheet,
            CollegeWorkbookImportRecord.source_row,
            CollegeWorkbookImportRecord.payload,
        ).where(
            CollegeWorkbookImportRecord.institution_id == institution_id,
            CollegeWorkbookImportRecord.batch_id == batch_id,
        ))).all()
        readback_digest_rows: Dict[str, List[Tuple[int, Mapping[str, Any]]]] = {}
        for sheet, row, payload in evidence:
            readback_digest_rows.setdefault(str(sheet), []).append((int(row), payload))

        counts: Dict[str, Dict[str, int]] = {}
        field_diff_total = 0
        for worksheet, source_count in batch.counts.get("source_counts", {}).items():
            # Database readback is authoritative. Older imports could record a
            # zero here when demand rows were still pending in an autoflush-off
            # session; refresh the stored persisted count from the scoped query.
            persisted_count = int(db_counts.get(
                worksheet,
                batch.counts.get("persisted_counts", {}).get(worksheet, 0),
            ))
            readback_count = db_counts.get(worksheet, 0)
            expected_digest = batch.counts.get("source_digest_by_sheet", {}).get(worksheet)
            actual_digest = _payload_digest(readback_digest_rows.get(worksheet, []))
            diff_count = 0 if expected_digest == actual_digest else 1
            if persisted_count != readback_count:
                diff_count += 1
            field_diff_total += diff_count
            counts[worksheet] = _count_entry(int(source_count), persisted_count, readback_count, diff_count)

        all_reconciled = all(
            item["missing"] == 0 and item["extra"] == 0 and item["field_diff_count"] == 0
            for item in counts.values()
        )
        final_status = "RECONCILED" if all_reconciled else "IMPORTED"
        stored_persisted_counts = batch.counts.get("persisted_counts", {})
        if (
            batch.status != final_status
            or batch.counts.get("field_diff_total") != field_diff_total
            or stored_persisted_counts != db_counts
        ):
            batch.status = final_status
            updated_counts: Dict[str, Any] = dict(batch.counts)
            updated_counts["field_diff_total"] = field_diff_total
            updated_counts["persisted_counts"] = dict(db_counts)
            batch.counts = updated_counts
            await db.commit()

        draft = dict(batch.scope.get("draft", {}))
        draft_version_id = draft.get("version_id")
        if draft_version_id:
            version = (await db.execute(select(TimetableVersion).where(
                TimetableVersion.institution_id == institution_id,
                TimetableVersion.id == int(draft_version_id),
            ))).scalar_one_or_none()
            draft["is_current"] = bool(version.is_current) if version is not None else False
            draft["entry_count"] = db_counts.get("Occurrences", 0)
            draft["published"] = bool(version.is_current) if version is not None else False

        return {
            "batch_id": int(batch.id),
            "status": final_status,
            "institution_id": int(institution_id),
            "academic_year_id": int(batch.scope["academic_year_id"]),
            "source_fingerprint": str(batch.source_fingerprint),
            "source_kind": (batch.scope or {}).get("source_kind", "CSE4_SOURCE_ONLY_SETUP"),
            "proposal_state": (batch.scope or {}).get("review_status"),
            "operational_configuration_applied": bool((batch.scope or {}).get("operational_configuration_applied", True)),
            "proposal_summary": (batch.scope or {}).get("proposal_summary"),
            "idempotent": bool(idempotent),
            "counts": counts,
            "draft": draft,
            "readme_metadata_rows": len(batch.readme_metadata or []),
            "diagnostics": list(batch.diagnostics or []),
        }
