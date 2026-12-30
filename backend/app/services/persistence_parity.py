"""Unconditional, multiset-aware database readback parity verification.

Extracted from observability hooks so persistence correctness never depends on
whether tracing is enabled. Intended to run *inside* the write transaction after
``flush()`` and *before* flipping ``is_current=True`` / ``SolveJob.status="published"``
and committing, raising ``PersistenceParityError`` to trigger rollback on any
mismatch or missing/extra row.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Tuple


class PersistenceParityError(RuntimeError):
    """Raised when persisted TimetableEntry rows diverge from candidate slots."""

    def __init__(self, message: str, report: Dict[str, Any]) -> None:
        self.report = report
        super().__init__(message)


def _norm_section_identity(record: Dict[str, Any]) -> str:
    raw_id = record.get("section_record_id")
    if raw_id is None:
        raw_id = record.get("section_id")
    try:
        section_id = int(raw_id)
    except (TypeError, ValueError):
        section_id = 0
    if section_id > 0:
        return f"ID:{section_id}"
    section_name = str(
        record.get("section_name") or record.get("section") or raw_id or ""
    ).strip()
    return f"NAME:{section_name.casefold()}"


def _norm_faculty_ids(raw: Any) -> Tuple[int, ...]:
    if not raw:
        return ()
    out: List[int] = []
    if isinstance(raw, (list, tuple, set)):
        items = raw
    else:
        items = [raw]
    for item in items:
        try:
            fid = int(item)
            if fid > 0:
                out.append(fid)
        except (TypeError, ValueError):
            continue
    return tuple(sorted(set(out)))


def _norm_coord_key(
    sec_id: str,
    day: str,
    period: int,
    subject_code: str,
) -> Tuple[str, str, int, str]:
    return (sec_id, day, period, subject_code)


def _norm_span(value: Any) -> int:
    try:
        span = int(value or 1)
        return span if span > 0 else 1
    except (TypeError, ValueError):
        return 1


async def verify_persistence_parity(
    *,
    db_session: Any,
    institution_id: int,
    db_version_id: int,
    all_candidate_slots: List[Dict[str, Any]],
    locked_sections: Iterable[str] = (),
    room_pending_mode: bool = False,
    raise_on_mismatch: bool = True,
    max_mapping_rows: int = 250,
) -> Dict[str, Any]:
    """Compare persisted TimetableEntry + junction rows against candidate slots.

    Uses multisets (lists per coordinate) so duplicate coordinates are detected
    instead of silently overwriting one another. Checks:
    - section identity
    - day / period
    - subject code / subject_id (when supplied)
    - span_periods
    - room code / room_id (including empty-vs-nonempty when not room_pending_mode)
    - normalized faculty_ids (and verifies junction consistency when populated)
    - is_global_sync (when supplied on candidate)
    - total row count parity
    """
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.models.timetable import TimetableEntry, TimetableVersion
    from app.models.timetable_entry_faculty import TimetableEntryFaculty

    if type(institution_id) is not int or institution_id <= 0:
        raise ValueError("Persistence verification requires a positive institution ID")
    if type(db_version_id) is not int or db_version_id <= 0:
        report = {
            "executed": False,
            "parity_ok": False,
            "parity_passed": False,
            "reason": "MISSING_VERSION_ID",
            "candidate_slots_count": len(all_candidate_slots or []),
            "db_entries_count": 0,
        }
        if raise_on_mismatch:
            raise PersistenceParityError("Cannot verify parity without a valid version ID.", report)
        return report

    version_result = await db_session.execute(
        select(TimetableVersion).where(
            TimetableVersion.id == db_version_id,
            TimetableVersion.institution_id == institution_id,
        )
    )
    version_obj = version_result.scalar_one_or_none()
    if version_obj is None:
        report = {
            "executed": True,
            "parity_ok": False,
            "parity_passed": False,
            "reason": "VERSION_NOT_FOUND_FOR_TENANT",
            "candidate_slots_count": len(all_candidate_slots or []),
            "db_entries_count": 0,
        }
        if raise_on_mismatch:
            raise PersistenceParityError(
                f"Version {db_version_id} not found for institution {institution_id}.",
                report,
            )
        return report

    entries_q = await db_session.execute(
        select(TimetableEntry)
        .options(
            selectinload(TimetableEntry.section),
            selectinload(TimetableEntry.subject),
            selectinload(TimetableEntry.room),
            selectinload(TimetableEntry.time_slot),
            selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty),
        )
        .where(
            TimetableEntry.timetable_version_id == db_version_id,
            TimetableEntry.institution_id == institution_id,
        )
    )
    db_entries = list(entries_q.scalars().all())

    cand_buckets: Dict[Tuple[str, str, int, str], List[Dict[str, Any]]] = defaultdict(list)
    for slot in (all_candidate_slots or []):
        sec_k = _norm_section_identity(slot)
        day_k = str(slot.get("day") or "").strip().upper()
        try:
            per_k = int(slot.get("period") or 0)
        except (TypeError, ValueError):
            per_k = 0
        sub_k = str(slot.get("subject_code") or slot.get("subject") or "").strip().upper()
        cand_buckets[_norm_coord_key(sec_k, day_k, per_k, sub_k)].append(slot)

    db_buckets: Dict[Tuple[str, str, int, str], List[Dict[str, Any]]] = defaultdict(list)
    junction_links_count = 0
    sec_counts: Counter[str] = Counter()
    mismatches: List[Dict[str, Any]] = []
    mapping_rows: List[Dict[str, Any]] = []

    for row in db_entries:
        sec_name = str(row.section.name if row.section else row.section_id).strip()
        sec_identity = f"ID:{int(row.section_id)}" if row.section_id is not None else f"NAME:{sec_name.casefold()}"
        day_str = str(row.time_slot.day if row.time_slot else "").strip().upper()
        period_int = int(row.time_slot.period if row.time_slot else 0)
        sub_txt = str(row.raw_subject_text or (row.subject.code if row.subject else "") or "").strip().upper()
        room_txt = str(row.room.code if row.room else (row.raw_room_text or "")).strip().upper()
        fa_objs = list(row.faculty_assignments or [])
        fa_names = sorted(str(fa.faculty.name).strip() for fa in fa_objs if fa.faculty and fa.faculty.name)
        fa_ids = tuple(sorted({int(fa.faculty_id) for fa in fa_objs if getattr(fa, "faculty_id", None)}))
        row_fids = _norm_faculty_ids(getattr(row, "faculty_ids", None))
        junction_links_count += len(fa_objs)
        sec_counts[sec_identity] += 1

        key = _norm_coord_key(sec_identity, day_str, period_int, sub_txt)
        db_rec = {
            "entry_id": int(row.id),
            "section_id": int(row.section_id) if row.section_id is not None else None,
            "section": sec_name,
            "day": day_str,
            "period": period_int,
            "span_periods": _norm_span(getattr(row, "span_periods", 1)),
            "subject_code": sub_txt,
            "subject_id": row.subject_id,
            "room": room_txt,
            "room_id": row.room_id,
            "faculty_junction": fa_names,
            "faculty_junction_ids": fa_ids,
            "faculty_ids": row_fids,
            "shift_code": str(getattr(row.time_slot, "shift_code", None) or "").strip().upper() or None,
            "is_global_sync": bool(getattr(row, "is_global_sync", False)),
        }
        db_buckets[key].append(db_rec)

    missing_in_db: List[List[Any]] = []
    extra_in_db: List[List[Any]] = []
    duplicate_coords: List[List[Any]] = []

    all_keys = sorted(set(cand_buckets.keys()) | set(db_buckets.keys()))
    for key in all_keys:
        c_list = cand_buckets.get(key, [])
        d_list = db_buckets.get(key, [])
        if len(c_list) > 1 or len(d_list) > 1:
            if len(c_list) != len(d_list):
                duplicate_coords.append([list(key), len(c_list), len(d_list)])
        if len(c_list) > len(d_list):
            for _ in range(len(c_list) - len(d_list)):
                missing_in_db.append(list(key))
        elif len(d_list) > len(c_list):
            for _ in range(len(d_list) - len(c_list)):
                extra_in_db.append(list(key))

        # Pair records deterministically within bucket for field checks.
        c_sorted = sorted(
            c_list,
            key=lambda s: (
                str(s.get("room") or s.get("roomCode") or s.get("room_code") or "").strip().upper(),
                _norm_span(s.get("span_periods")),
                _norm_faculty_ids(s.get("faculty_record_ids") or s.get("faculty_ids")),
                str(s.get("shift_code") or "").strip().upper(),
            ),
        )
        d_sorted = sorted(
            d_list,
            key=lambda d: (
                d["room"],
                d["span_periods"],
                d["faculty_ids"],
                d["shift_code"] or "",
            ),
        )
        for cand_match, db_rec in zip(c_sorted, d_sorted):
            shift = str(cand_match.get("shift_code") or "").strip().upper()
            if shift and shift != db_rec["shift_code"]:
                mismatches.append({"type": "SHIFT_MISMATCH", "coord": list(key),
                                   "candidate_shift": shift, "db_shift": db_rec["shift_code"]})
            if not room_pending_mode:
                cand_room = str(cand_match.get("room") or cand_match.get("roomCode") or cand_match.get("room_code") or "").strip().upper()
                db_room = db_rec["room"]
                if cand_room != db_room:
                    mismatches.append({
                        "type": "ROOM_MISMATCH",
                        "coord": list(key),
                        "candidate_room": cand_room,
                        "db_room": db_room,
                    })
                cand_room_id = cand_match.get("room_id")
                if cand_room_id is not None and str(cand_room_id).isdigit():
                    if db_rec["room_id"] is None or int(cand_room_id) != int(db_rec["room_id"]):
                        mismatches.append({
                            "type": "ROOM_ID_MISMATCH",
                            "coord": list(key),
                            "candidate_room_id": int(cand_room_id),
                            "db_room_id": db_rec["room_id"],
                        })

            if "span_periods" in cand_match and cand_match.get("span_periods") is not None:
                c_span = _norm_span(cand_match.get("span_periods"))
                if c_span != db_rec["span_periods"]:
                    mismatches.append({
                        "type": "SPAN_MISMATCH",
                        "coord": list(key),
                        "candidate_span": c_span,
                        "db_span": db_rec["span_periods"],
                    })

            cand_sub_id = cand_match.get("subject_record_id")
            if cand_sub_id is not None and str(cand_sub_id).isdigit() and db_rec["subject_id"] is not None:
                if int(cand_sub_id) != int(db_rec["subject_id"]):
                    mismatches.append({
                        "type": "SUBJECT_ID_MISMATCH",
                        "coord": list(key),
                        "candidate_subject_id": int(cand_sub_id),
                        "db_subject_id": int(db_rec["subject_id"]),
                    })

            cand_fids = _norm_faculty_ids(cand_match.get("faculty_record_ids") or cand_match.get("faculty_ids"))
            if cand_fids and cand_fids != (db_rec["faculty_ids"] or db_rec["faculty_junction_ids"]):
                mismatches.append({
                    "type": "FACULTY_IDS_MISMATCH",
                    "coord": list(key),
                    "candidate_faculty_ids": list(cand_fids),
                    "db_faculty_ids": list(db_rec["faculty_ids"]),
                })
            if db_rec["faculty_junction_ids"] and db_rec["faculty_ids"]:
                if db_rec["faculty_junction_ids"] != db_rec["faculty_ids"]:
                    mismatches.append({
                        "type": "FACULTY_JUNCTION_MISMATCH",
                        "coord": list(key),
                        "junction_faculty_ids": list(db_rec["faculty_junction_ids"]),
                        "entry_faculty_ids": list(db_rec["faculty_ids"]),
                    })

            if "is_global_sync" in cand_match and cand_match.get("is_global_sync") is not None:
                if bool(cand_match.get("is_global_sync")) != db_rec["is_global_sync"]:
                    mismatches.append({
                        "type": "GLOBAL_SYNC_MISMATCH",
                        "coord": list(key),
                        "candidate": bool(cand_match.get("is_global_sync")),
                        "db": db_rec["is_global_sync"],
                    })

            if len(mapping_rows) < max_mapping_rows:
                mapping_rows.append({
                    "coord": list(key),
                    "entry_id": db_rec["entry_id"],
                    "matched_candidate": True,
                    "db_room": db_rec["room"],
                    "junction_faculty_count": len(db_rec["faculty_junction_ids"]),
                })

    parity_passed = (
        not missing_in_db
        and not extra_in_db
        and not duplicate_coords
        and not mismatches
        and len(db_entries) == len(all_candidate_slots or [])
    )

    report = {
        "executed": True,
        "parity_ok": parity_passed,
        "parity_passed": parity_passed,
        "candidate_slots_count": len(all_candidate_slots or []),
        "db_entries_count": len(db_entries),
        "junction_links_count": junction_links_count,
        "missing_in_db_count": len(missing_in_db),
        "extra_in_db_count": len(extra_in_db),
        "duplicate_coord_mismatches_count": len(duplicate_coords),
        "field_mismatches_count": len(mismatches),
        "missing_in_db_sample": missing_in_db[:20],
        "extra_in_db_sample": extra_in_db[:20],
        "duplicate_coord_mismatches_sample": duplicate_coords[:20],
        "mismatches_sample": mismatches[:20],
        "mapping_rows": mapping_rows,
        "persisted_version_snapshot": {
            "version_id": int(db_version_id),
            "institution_id": institution_id,
            "version_label": getattr(version_obj, "version_label", None),
            "is_current": getattr(version_obj, "is_current", None),
            "total_db_entries": len(db_entries),
            "total_junction_links": junction_links_count,
            "sections_counts": dict(sec_counts),
            "locked_sections": sorted(str(s) for s in (locked_sections or [])),
        },
    }
    if not parity_passed and raise_on_mismatch:
        raise PersistenceParityError(
            "Database readback parity check failed "
            f"(missing={len(missing_in_db)}, extra={len(extra_in_db)}, "
            f"dup_mismatch={len(duplicate_coords)}, field_mismatch={len(mismatches)}, "
            f"cand={len(all_candidate_slots or [])}, db={len(db_entries)}).",
            report,
        )
    return report
