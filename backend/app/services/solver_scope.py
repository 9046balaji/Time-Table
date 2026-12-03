"""Shared section-scope selection for solve submission and execution."""
from __future__ import annotations

import re
from typing import Any, Iterable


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


def _value(row: Any, key: str) -> Any:
    if isinstance(row, dict):
        return row.get(key)
    return getattr(row, key, None)


def _section_label(row: Any) -> str:
    return str(_value(row, "name") or _value(row, "id") or "")


def _has_year_token(label: str, token: str) -> bool:
    return bool(re.match(rf"^{re.escape(token)}(?:\b|[\s\-_])", label.strip().upper()))
