"""Preview-only calendar evidence extraction for legacy timetable workbooks."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple


_TIME_RANGE = re.compile(
    r"(?P<start>\d{1,2}(?:[:.]\d{2})?\s*(?:AM|PM)?)\s*\.?\s*[-–]\s*"
    r"(?P<end>\d{1,2}(?:[:.]\d{2})?\s*(?:AM|PM)?)",
    re.IGNORECASE,
)
_DAY_CODES = {
    "MON": "MON", "MONDAY": "MON",
    "TUE": "TUE", "TUESDAY": "TUE",
    "WED": "WED", "WEDNESDAY": "WED",
    "THU": "THU", "THURSDAY": "THU",
    "FRI": "FRI", "FRIDAY": "FRI",
    "SAT": "SAT", "SATURDAY": "SAT",
    "SUN": "SUN", "SUNDAY": "SUN",
}
_DAY_ORDER = {day: index for index, day in enumerate(("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"))}


def _day_code(value: Any) -> Optional[str]:
    return _DAY_CODES.get(str(value or "").strip().upper())


def _clock_minutes(value: str) -> Optional[int]:
    match = re.fullmatch(r"\s*(\d{1,2})(?:[:.](\d{2}))?\s*(AM|PM)?\s*", value, re.IGNORECASE)
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2) or 0)
    suffix = (match.group(3) or "").upper()
    if minute > 59:
        return None
    if suffix:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if suffix == "PM" else 0)
    elif 1 <= hour <= 7:
        # The supplied timetable uses 1–4 for afternoon clock values. Keep
        # this conversion explicitly provisional in the returned evidence.
        hour += 12
    if hour > 23:
        return None
    return hour * 60 + minute


def _interval(start: Any, end: Any) -> Optional[Tuple[str, str, int, bool]]:
    """Return normalized 24-hour endpoints, duration, and clock inference flag."""
    start_text, end_text = str(start or "").strip(), str(end or "").strip()
    inferred = any(not re.search(r"AM|PM", token, re.IGNORECASE) and
                   (m := re.match(r"\s*(\d{1,2})", token)) and 1 <= int(m.group(1)) <= 7
                   for token in (start_text, end_text))
    start_minutes, end_minutes = _clock_minutes(start_text), _clock_minutes(end_text)
    if start_minutes is None or end_minutes is None or end_minutes <= start_minutes:
        return None
    return (
        f"{start_minutes // 60:02d}:{start_minutes % 60:02d}",
        f"{end_minutes // 60:02d}:{end_minutes % 60:02d}",
        end_minutes - start_minutes,
        inferred,
    )


def _header_map(sheet: Any) -> Tuple[int, Dict[str, int]]:
    for row_index in range(1, sheet.max_row + 1):
        names = [str(cell.value).strip() if cell.value is not None else "" for cell in sheet[row_index]]
        if "Section" not in names and "SECTION" not in names:
            continue
        normalized = [name.casefold() for name in names]
        if len([name for name in normalized if name]) != len(set(name for name in normalized if name)):
            raise ValueError(f"Duplicate column names in {sheet.title!r} header row {row_index}")
        return row_index, {name.casefold(): index for index, name in enumerate(names) if name}
    raise ValueError(f"Missing recognizable column header row in {sheet.title!r}")


def _minute_value(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    if not text:
        return None
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", text)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        return hour * 60 + minute if hour < 24 and minute < 60 else None
    return _clock_minutes(text)


def _profile_for_section(
    section: str,
    days: Set[str],
    windows: Mapping[int, Mapping[str, Any]],
    break_days: Mapping[Tuple[int, str], Set[str]],
) -> Dict[str, Any]:
    period_windows: List[Dict[str, Any]] = []
    break_windows: List[Dict[str, Any]] = []
    intervals_for_overlap: List[Tuple[int, str, int, int, Set[str]]] = []
    for coordinate, window in sorted(windows.items()):
        start, end = window.get("start_time"), window.get("end_time")
        normalized = _interval(start, end)
        if normalized is None:
            continue
        start_text, end_text, duration, inferred = normalized
        marked_break_days: Dict[str, Set[str]] = defaultdict(set)
        for (break_coordinate, label), scoped_days in break_days.items():
            if break_coordinate == coordinate:
                marked_break_days[label].update(scoped_days)
        blocked_days = set().union(*marked_break_days.values()) if marked_break_days else set()
        active_days = days - blocked_days
        if active_days:
            period_windows.append({
                "coordinate": coordinate,
                "start_time": start_text,
                "end_time": end_text,
                "duration_minutes": duration,
                "days": sorted(active_days, key=lambda value: _DAY_ORDER.get(value, 99)),
                "clock_interpretation_provisional": inferred,
            })
            intervals_for_overlap.append((coordinate, "PERIOD", _minute_value(start_text) or 0,
                                           _minute_value(end_text) or 0, active_days))
        for label, scoped_days in marked_break_days.items():
            effective_days = scoped_days & days
            if effective_days:
                break_windows.append({
                    "coordinate": coordinate,
                    "label": label,
                    "start_time": start_text,
                    "end_time": end_text,
                    "duration_minutes": duration,
                    "days": sorted(effective_days, key=lambda value: _DAY_ORDER.get(value, 99)),
                    "clock_interpretation_provisional": inferred,
                })
                intervals_for_overlap.append((coordinate, label, _minute_value(start_text) or 0,
                                               _minute_value(end_text) or 0, effective_days))

    return {
        "sections": [section],
        "working_days": sorted(days, key=lambda value: _DAY_ORDER.get(value, 99)),
        "period_windows": period_windows,
        "break_windows": sorted(break_windows, key=lambda value: (value["coordinate"], value["label"])),
        "_intervals": intervals_for_overlap,
    }


def _evidence_from_profiles(section_profiles: Mapping[str, Dict[str, Any]], source_format: str) -> Dict[str, Any]:
    groups: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
    for section, item in sorted(section_profiles.items()):
        key = (
            tuple(item["working_days"]),
            tuple((
                w["coordinate"], w["start_time"], w["end_time"], tuple(w["days"]),
                w["clock_interpretation_provisional"],
            ) for w in item["period_windows"]),
            tuple((
                w["coordinate"], w["label"], w["start_time"], w["end_time"], tuple(w["days"]),
                w["clock_interpretation_provisional"],
            ) for w in item["break_windows"]),
        )
        if key not in groups:
            groups[key] = {k: v for k, v in item.items() if k != "_intervals"}
            groups[key]["sections"] = []
            groups[key]["_intervals"] = item["_intervals"]
        groups[key]["sections"].append(section)

    profiles: List[Dict[str, Any]] = []
    diagnostics: Dict[Tuple[int, str, int, str, int, Tuple[str, ...]], Dict[str, Any]] = {}
    for item in groups.values():
        intervals = item.pop("_intervals", [])
        for i, first in enumerate(intervals):
            for second in intervals[i + 1:]:
                if first[0] == second[0] or not (first[4] & second[4]):
                    continue
                overlap = min(first[3], second[3]) - max(first[2], second[2])
                if overlap <= 0:
                    continue
                overlap_days = tuple(sorted(
                    first[4] & second[4],
                    key=lambda value: _DAY_ORDER.get(value, 99),
                ))
                key = (first[0], first[1], second[0], second[1], overlap, overlap_days)
                diagnostic = diagnostics.setdefault(key, {
                    "code": "OVERLAPPING_CALENDAR_WINDOWS",
                    "severity": "BLOCKING_REVIEW",
                    "coordinates": [first[0], second[0]],
                    "labels": [first[1], second[1]],
                    "overlap_minutes": overlap,
                    "days": list(overlap_days),
                    "sections": [],
                })
                diagnostic["sections"].extend(item["sections"])
        profiles.append(item)

    for item in diagnostics.values():
        item["sections"] = sorted(set(item["sections"]))
        c1, c2 = item["coordinates"]
        item["message"] = (
            f"Grid coordinate {c1} ({item['labels'][0]}) overlaps coordinate {c2} "
            f"({item['labels'][1]}) by {item['overlap_minutes']} minutes. Confirm the approved "
            "bell schedule before saving this calendar."
        )

    warnings = [
        "Academic year, term, shift code, and section-to-shift mapping are not declared in this workbook; calendar scope remains unresolved.",
    ]
    if diagnostics:
        warnings.append("One or more source time windows overlap. Calendar evidence is preview-only until the approved boundary is confirmed.")
    if any(window.get("clock_interpretation_provisional") for profile in profiles
           for window in profile["period_windows"] + profile["break_windows"]):
        warnings.append("Some clock values use afternoon notation without AM/PM and are shown as provisional 24-hour candidates.")

    return {
        "source_format": source_format,
        "preview_only": True,
        "scope_status": "UNRESOLVED",
        "academic_year_id": None,
        "term": None,
        "shift_code": None,
        "profiles": profiles,
        "diagnostics": list(diagnostics.values()),
        "warnings": warnings,
    }


def extract_section_sheet_calendar_evidence(sheets: Sequence[Any]) -> Dict[str, Any]:
    """Extract time windows and merged daily break evidence from secN sheets."""
    section_profiles: Dict[str, Dict[str, Any]] = {}
    for sheet in sheets:
        header_row = None
        day_column = None
        for row_index in range(1, sheet.max_row + 1):
            for cell in sheet[row_index]:
                if str(cell.value or "").strip().casefold() in {"day", "days"}:
                    header_row, day_column = row_index, cell.column
                    break
            if header_row is not None:
                break
        if header_row is None or day_column is None:
            continue

        windows: Dict[int, Dict[str, Any]] = {}
        column_coordinate: Dict[int, int] = {}
        coordinate = 0
        for column in range(day_column + 1, sheet.max_column + 1):
            raw_header = str(sheet.cell(header_row, column).value or "").strip()
            match = _TIME_RANGE.search(raw_header)
            if match is None:
                continue
            normalized = _interval(match.group("start"), match.group("end"))
            if normalized is None:
                continue
            coordinate += 1
            column_coordinate[column] = coordinate
            windows[coordinate] = {"start_time": match.group("start"), "end_time": match.group("end")}

        day_rows: Dict[int, str] = {}
        for row_index in range(header_row + 1, sheet.max_row + 1):
            day = _day_code(sheet.cell(row_index, day_column).value)
            if day:
                day_rows[row_index] = day
        days = set(day_rows.values())
        if not days or not windows:
            continue

        breaks: Dict[Tuple[int, str], Set[str]] = defaultdict(set)
        merged_anchor_ranges: Set[Tuple[int, int]] = set()
        for merged in sheet.merged_cells.ranges:
            anchor = sheet.cell(merged.min_row, merged.min_col)
            label = str(anchor.value or "").strip().upper()
            if label not in {"BREAK", "LUNCH"} or merged.min_col not in column_coordinate:
                continue
            merged_anchor_ranges.add((merged.min_row, merged.min_col))
            grid_coordinate = column_coordinate[merged.min_col]
            for row_index, day in day_rows.items():
                if merged.min_row <= row_index <= merged.max_row:
                    breaks[(grid_coordinate, label)].add(day)

        for row_index, day in day_rows.items():
            for column, grid_coordinate in column_coordinate.items():
                value = sheet.cell(row_index, column).value
                label = str(value or "").strip().upper()
                if label in {"BREAK", "LUNCH"} and (row_index, column) not in merged_anchor_ranges:
                    breaks[(grid_coordinate, label)].add(day)

        section = ""
        for row_index in range(1, header_row + 1):
            for cell in sheet[row_index]:
                value = str(cell.value or "").strip()
                if value.upper().startswith("SECTION-"):
                    section = value
                    break
            if section:
                break
        if not section:
            match = re.fullmatch(r"sec(\d+)", sheet.title.strip(), re.IGNORECASE)
            section = f"SECTION-{int(match.group(1))}" if match else sheet.title.strip()

        section_profiles[section] = _profile_for_section(section, days, windows, breaks)

    return _evidence_from_profiles(section_profiles, "PER_SECTION_DISPLAY_SHEETS")


def extract_structured_workbook_calendar_evidence(workbook: Any, sections: Optional[Set[str]] = None) -> Dict[str, Any]:
    """Read calendar candidates from the companion extraction workbook tables."""
    windows_sheet, positions_sheet = workbook["Time Windows"], workbook["All Grid Positions"]
    window_header, window_columns = _header_map(windows_sheet)
    positions_header, position_columns = _header_map(positions_sheet)
    required_windows = {"section", "grid column no.", "start (24h)", "end (24h)"}
    required_positions = {"section", "day", "grid column no.", "classification", "raw activity"}
    if not required_windows.issubset(window_columns) or not required_positions.issubset(position_columns):
        raise ValueError("Structured timetable extraction is missing required calendar evidence columns")

    windows_by_section: Dict[str, Dict[int, Dict[str, Any]]] = defaultdict(dict)
    for values in windows_sheet.iter_rows(min_row=window_header + 1, values_only=True):
        section = str(values[window_columns["section"]] or "").strip()
        if not section or (sections is not None and section not in sections):
            continue
        try:
            coordinate = int(values[window_columns["grid column no."]])
        except (TypeError, ValueError):
            raise ValueError(f"Invalid grid coordinate in {windows_sheet.title!r}")
        start = values[window_columns["start (24h)"]]
        end = values[window_columns["end (24h)"]]
        if _interval(start, end) is None:
            raise ValueError(f"Invalid time interval for {section} grid coordinate {coordinate}")
        window = {"start_time": start, "end_time": end}
        existing = windows_by_section[section].get(coordinate)
        if existing is not None and existing != window:
            raise ValueError(f"Conflicting time windows for {section} grid coordinate {coordinate}")
        windows_by_section[section][coordinate] = window

    days_by_section: Dict[str, Set[str]] = defaultdict(set)
    breaks_by_section: Dict[str, Dict[Tuple[int, str], Set[str]]] = defaultdict(lambda: defaultdict(set))
    for values in positions_sheet.iter_rows(min_row=positions_header + 1, values_only=True):
        section = str(values[position_columns["section"]] or "").strip()
        if not section or (sections is not None and section not in sections):
            continue
        day = _day_code(values[position_columns["day"]])
        if not day:
            continue
        days_by_section[section].add(day)
        try:
            coordinate = int(values[position_columns["grid column no."]])
        except (TypeError, ValueError):
            continue
        classification = str(values[position_columns["classification"]] or "").strip().casefold()
        label = str(values[position_columns["raw activity"]] or "").strip().upper()
        if classification == "break" or label in {"BREAK", "LUNCH"}:
            breaks_by_section[section][(coordinate, "LUNCH" if label == "LUNCH" else "BREAK")].add(day)

    section_profiles: Dict[str, Dict[str, Any]] = {}
    for section, windows in windows_by_section.items():
        days = days_by_section.get(section, set())
        if days:
            section_profiles[section] = _profile_for_section(
                section, days, windows, breaks_by_section.get(section, {})
            )
    return _evidence_from_profiles(section_profiles, "STRUCTURED_EXTRACTION_WORKBOOK")


def _clock_text(value: Any) -> str:
    if hasattr(value, "strftime"):
        return value.strftime("%H:%M")
    return str(value or "").strip()[:5]


def extract_configuration_report_calendar_evidence(
    workbook: Any,
    sections: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """Read per-day intervals from the detailed, source-derived configuration report."""
    profile_sheet = workbook["Calendar Profiles"]
    section_sheet = workbook["Section Calendar"]
    interval_sheet = workbook["Bell Intervals"]
    required_profiles = {"calendar id", "academic session year", "term", "shift id", "effective from", "effective to", "status"}
    required_sections = {"section", "calendar id", "status"}
    required_intervals = {"calendar id", "day", "interval id", "type", "config start", "config end", "minutes"}

    def find_header(sheet: Any, required: Set[str]) -> Tuple[int, Dict[str, int]]:
        for row_index in range(1, sheet.max_row + 1):
            names = [str(cell.value).strip().casefold() if cell.value is not None else "" for cell in sheet[row_index]]
            if required.issubset(set(names)):
                nonblank = [name for name in names if name]
                if len(nonblank) != len(set(nonblank)):
                    raise ValueError(f"Duplicate column names in {sheet.title!r} header row {row_index}")
                return row_index, {name: index for index, name in enumerate(names) if name}
        raise ValueError(f"Missing required headers in {sheet.title!r}")

    profile_header, profile_columns = find_header(profile_sheet, required_profiles)
    section_header, section_columns = find_header(section_sheet, required_sections)
    interval_header, interval_columns = find_header(interval_sheet, required_intervals)

    profile_rows: Dict[str, Mapping[str, Any]] = {}
    for values in profile_sheet.iter_rows(min_row=profile_header + 1, values_only=True):
        profile_id = str(values[profile_columns["calendar id"]] or "").strip()
        if not profile_id:
            continue
        if profile_id in profile_rows:
            raise ValueError(f"Duplicate calendar profile {profile_id!r} in {profile_sheet.title!r}")
        profile_rows[profile_id] = {key: values[index] for key, index in profile_columns.items()}

    sections_by_profile: Dict[str, List[str]] = defaultdict(list)
    for values in section_sheet.iter_rows(min_row=section_header + 1, values_only=True):
        section = str(values[section_columns["section"]] or "").strip()
        profile_id = str(values[section_columns["calendar id"]] or "").strip()
        status = str(values[section_columns["status"]] or "").strip().casefold()
        if not section or not profile_id or status not in {"proposed assignment", "approved", "active"}:
            continue
        if profile_id not in profile_rows:
            raise ValueError(f"Section {section!r} references missing calendar profile {profile_id!r}")
        if sections is None or section in sections:
            sections_by_profile[profile_id].append(section)

    intervals_by_profile: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    seen_interval_ids: Set[Tuple[str, str, str]] = set()
    for row_index, values in enumerate(interval_sheet.iter_rows(min_row=interval_header + 1, values_only=True), start=interval_header + 1):
        profile_id = str(values[interval_columns["calendar id"]] or "").strip()
        if not profile_id:
            continue
        if profile_id not in profile_rows:
            raise ValueError(f"Interval row {row_index} references missing calendar profile {profile_id!r}")
        day = _day_code(values[interval_columns["day"]])
        label = str(values[interval_columns["interval id"]] or "").strip()
        kind = str(values[interval_columns["type"]] or "").strip()
        start, end = _clock_text(values[interval_columns["config start"]]), _clock_text(values[interval_columns["config end"]])
        normalized = _interval(start, end)
        if not day or not label or not kind or normalized is None:
            raise ValueError(f"Invalid interval in {interval_sheet.title!r} row {row_index}")
        _, _, duration, _ = normalized
        try:
            declared_duration = int(values[interval_columns["minutes"]])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid interval duration in {interval_sheet.title!r} row {row_index}") from exc
        if duration != declared_duration:
            raise ValueError(f"Interval duration does not match its clocks in {interval_sheet.title!r} row {row_index}")
        identity = (profile_id, day, label)
        if identity in seen_interval_ids:
            raise ValueError(f"Duplicate interval ID {label!r} for {day} in calendar {profile_id!r}")
        seen_interval_ids.add(identity)
        coordinate_match = re.search(r"(\d+)$", label)
        coordinate = int(coordinate_match.group(1)) if coordinate_match else row_index
        intervals_by_profile[profile_id].append({
            "coordinate": coordinate,
            "label": label,
            "kind": kind,
            "day": day,
            "start_time": normalized[0],
            "end_time": normalized[1],
            "duration_minutes": duration,
        })

    profiles: List[Dict[str, Any]] = []
    diagnostics: Dict[Tuple[str, str, str, str, int], Dict[str, Any]] = {}
    for profile_id, profile in profile_rows.items():
        assigned_sections = sorted(set(sections_by_profile.get(profile_id, [])))
        profile_intervals = intervals_by_profile.get(profile_id, [])
        days = sorted({item["day"] for item in profile_intervals}, key=lambda value: _DAY_ORDER.get(value, 99))
        period_windows: List[Dict[str, Any]] = []
        break_windows: List[Dict[str, Any]] = []
        other_windows: List[Dict[str, Any]] = []
        for item in profile_intervals:
            evidence = {
                key: item[key]
                for key in ("coordinate", "start_time", "end_time", "duration_minutes")
            }
            evidence.update({"days": [item["day"]], "label": item["label"]})
            kind = item["kind"].strip().casefold()
            if kind == "teaching":
                period_windows.append(evidence)
            elif kind in {"break", "lunch"}:
                break_windows.append(evidence)
            else:
                evidence["interval_type"] = item["kind"]
                other_windows.append(evidence)

        for day in days:
            day_intervals = sorted(
                (item for item in profile_intervals if item["day"] == day),
                key=lambda item: (item["start_time"], item["end_time"]),
            )
            for index, first in enumerate(day_intervals):
                for second in day_intervals[index + 1:]:
                    if second["start_time"] >= first["end_time"]:
                        break
                    overlap = min(first["end_time"], second["end_time"])
                    overlap_start = max(first["start_time"], second["start_time"])
                    start_minute, end_minute = _minute_value(overlap_start), _minute_value(overlap)
                    if start_minute is None or end_minute is None or end_minute <= start_minute:
                        continue
                    minutes = end_minute - start_minute
                    key = (profile_id, day, first["label"], second["label"], minutes)
                    diagnostics[key] = {
                        "code": "OVERLAPPING_CALENDAR_WINDOWS",
                        "severity": "BLOCKING_REVIEW",
                        "coordinates": [first["coordinate"], second["coordinate"]],
                        "labels": [first["label"], second["label"]],
                        "overlap_minutes": minutes,
                        "days": [day],
                        "sections": assigned_sections,
                        "message": f"{day} {first['label']} overlaps {second['label']} by {minutes} minutes. Confirm the approved bell schedule before saving this calendar.",
                    }

        profiles.append({
            "sections": assigned_sections,
            "working_days": days,
            "period_windows": sorted(period_windows, key=lambda item: (item["coordinate"], item["days"])),
            "break_windows": sorted(break_windows, key=lambda item: (item["coordinate"], item["days"])),
            "other_windows": sorted(other_windows, key=lambda item: (item["coordinate"], item["days"])),
        })

    warnings = [
        "Calendar, shift, and section assignments in this report are proposals. Nothing in the workbook establishes saved institution configuration.",
        "Academic session, term, and profile effective dates are blank; calendar scope remains unresolved.",
        "Unlabelled gaps are shown as source intervals and are not reclassified as approved breaks.",
    ]
    if diagnostics:
        warnings.append("One or more configured intervals overlap. Review the blocking diagnostics before saving a calendar.")
    return {
        "source_format": "FOURTH_YEAR_CONFIGURATION_REPORT",
        "preview_only": True,
        # A proposed calendar ID is not an institution-issued year/shift identity.
        "scope_status": "UNRESOLVED",
        "academic_year_id": None,
        "term": None,
        "shift_code": None,
        "profiles": profiles,
        "diagnostics": list(diagnostics.values()),
        "warnings": warnings,
    }
