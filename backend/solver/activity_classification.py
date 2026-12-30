"""Canonical classification for roomless, instructor-free activities.

Only library and self-learning activities are exempt from ordinary teacher and
physical-resource handling. Other special timetable activities (for example,
Minors/Honors, counselling, OE, CRT and NPTEL) remain scheduled classes.
"""
from __future__ import annotations

import os
import re
from typing import Any


def _legacy_subject_aliases_enabled() -> bool:
    return os.getenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", "false").strip().lower() == "true"


def is_library_activity(subject_type: Any, subject_code: Any, subject_name: Any = "") -> bool:
    st = str(subject_type or "").strip().upper().replace(" ", "_")
    code = str(subject_code or "").strip().upper()
    name = str(subject_name or "").strip().upper()
    legacy = _legacy_subject_aliases_enabled()
    return (
        st in {"LIB", "LIBRARY"}
        or code in {"LIB", "LIBRARY"}
        or (legacy and (code == "22LB001" or code.startswith("22LB")))
        or bool(re.search(r"\bLIB\b", code))
        or "LIBRARY" in code
        or "LIBRARY" in name
    )


def is_self_learning_activity(subject_type: Any, subject_code: Any, subject_name: Any = "") -> bool:
    st = str(subject_type or "").strip().upper().replace(" ", "_")
    code = str(subject_code or "").strip().upper()
    name = str(subject_name or "").strip().upper()
    legacy = _legacy_subject_aliases_enabled()
    return (
        st in {"SL", "SL_EL", "SL/EL", "SL-EL", "SELF_LEARNING", "SELF-LEARNING"}
        or code in {"SL", "SL_EL", "SL/EL", "SL-EL"}
        or (legacy and (code == "22SL401" or code.startswith("22SL")))
        or any(token in code for token in ("SL/EL", "SL_EL", "SL-EL", "SELF LEARNING", "SELF-LEARNING"))
        or any(token in name for token in ("SELF LEARNING", "SELF-LEARNING", "SL/EL", "SL_EL", "SL-EL"))
    )


def is_self_directed_activity(subject_type: Any, subject_code: Any, subject_name: Any = "") -> bool:
    return is_library_activity(subject_type, subject_code, subject_name) or is_self_learning_activity(
        subject_type, subject_code, subject_name
    )
