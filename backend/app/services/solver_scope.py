"""Shared section-scope selection and shift resolution for solve submission and execution."""
from __future__ import annotations

import re
from typing import Any, Iterable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def select_sections_for_solver_scope(sections: Iterable[Any], scope: Any) -> list[Any]:
    """Apply the legacy generic-solver scope semantics to section rows.

    The submission gate and worker must select the same section set. `ALL`
    remains the compatibility default; named scopes may be an explicit list of
    section names/IDs or the existing II/III/IV year labels.
    """
    rows = list(sections)
    if isinstance(scope, (list, set, tuple)):
        allowed = {str(value) for value in scope}
        return [
            row for row in rows
            if _section_label(row) in allowed or str(_value(row, "id")) in allowed
        ]

    scope_text = str(scope or "ALL").strip()
    normalized = scope_text.upper()
    year_token = next(
        (token for token in ("IV", "III", "II")
         if normalized != "ALL" and re.search(rf"\b{token}\b", normalized)),
        None,
    )
    if year_token is None:
        return rows
    return [row for row in rows if _has_year_token(_section_label(row), year_token)]


async def load_configured_shift_codes(
    db: AsyncSession,
    institution_id: int,
    academic_year_id: Optional[int],
) -> set[str]:
    """Collect active configured shift codes for an institution and academic period."""
    from app.models.campus import CalendarShift
    from app.models.institution_config import InstitutionPeriodConfig
    from app.models.time_slot import TimeSlot

    shift_stmt = select(CalendarShift.code).where(
        CalendarShift.institution_id == institution_id,
        CalendarShift.is_active.is_(True),
    )
    slot_stmt = select(TimeSlot.shift_code).where(
        TimeSlot.institution_id == institution_id,
    )
    pc_stmt = select(InstitutionPeriodConfig.shift_id).where(
        InstitutionPeriodConfig.institution_id == institution_id,
    )
    if academic_year_id is not None:
        shift_stmt = shift_stmt.where(
            (CalendarShift.academic_year_id == academic_year_id)
            | CalendarShift.academic_year_id.is_(None)
        )
        slot_stmt = slot_stmt.where(
            (TimeSlot.academic_year_id == academic_year_id)
            | TimeSlot.academic_year_id.is_(None)
        )
        pc_stmt = pc_stmt.where(
            (InstitutionPeriodConfig.academic_year_id == academic_year_id)
            | InstitutionPeriodConfig.academic_year_id.is_(None)
        )

    codes: set[str] = set()
    for stmt in (shift_stmt, slot_stmt, pc_stmt):
        rows = (await db.execute(stmt)).scalars().all()
        for raw_code in rows:
            cleaned = str(raw_code or "").strip().upper()
            if cleaned:
                codes.add(cleaned)
    return codes


def resolve_section_shifts(
    sections: Iterable[Any],
    profile_rows: Iterable[Any],
    configured_shift_codes: Iterable[str],
) -> tuple[dict[int, str], list[dict[str, Any]], list[dict[str, Any]], list[int], set[str]]:
    """Resolve section shift bindings without silently inventing REGULAR.

    Returns ``(resolved, invalid_profiles, unresolved, duplicate_section_ids, normalized_configured)``.
    A section with no profile row inherits the calendar only when exactly one
    calendar shift is configured for its academic period. A persisted profile
    with a blank ``shift_code`` is always reported in ``invalid_profiles``.
    """
    profiles_by_section: dict[int, Any] = {}
    duplicate_section_ids: list[int] = []
    for row in profile_rows:
        section_id = int(row.section_id)
        if section_id in profiles_by_section:
            duplicate_section_ids.append(section_id)
            continue
        profiles_by_section[section_id] = row

    normalized_configured = {
        str(code or "").strip().upper()
        for code in configured_shift_codes
        if str(code or "").strip()
    }
    resolved: dict[int, str] = {}
    unresolved: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    for section in sections:
        section_id = int(section.id)
        section_name = str(getattr(section, "name", section_id))
        profile = profiles_by_section.get(section_id)
        raw_shift = getattr(profile, "shift_code", None) if profile is not None else None
        shift_code = str(raw_shift or "").strip().upper()
        if profile is not None and not shift_code:
            invalid.append({"section_id": section_id, "section_name": section_name})
            continue
        if profile is None:
            if len(normalized_configured) == 1:
                shift_code = next(iter(normalized_configured))
            else:
                unresolved.append({"section_id": section_id, "section_name": section_name})
                continue
        resolved[section_id] = shift_code
    return resolved, invalid, unresolved, duplicate_section_ids, normalized_configured


def _value(row: Any, key: str) -> Any:
    if isinstance(row, dict):
        return row.get(key)
    return getattr(row, key, None)


def _section_label(row: Any) -> str:
    return str(_value(row, "name") or _value(row, "id") or "")


def _has_year_token(label: str, token: str) -> bool:
    return bool(re.match(rf"^{re.escape(token)}(?:\b|[\s\-_])", label.strip().upper()))
