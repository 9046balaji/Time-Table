"""
backend/app/core/seed_loader.py
Canonical, single-source-of-truth JSON seed loader for VFSTR Timetable Scheduler.

Centralizes file path resolution and in-memory caching for all static ground-truth
seed datasets in `data/seed/*.json`. Prevents duplicated disk I/O, divergent search
paths, and inconsistent fallback registries across solver and service modules.
"""

import os
import json
import logging
from functools import lru_cache
from typing import Dict, List, Any, Optional

logger = logging.getLogger(__name__)

# Search paths for static seed datasets, ordered by priority
_CANONICAL_SEED_PATHS = [
    os.path.abspath("data/seed"),
    os.path.abspath("/app/data/seed"),
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../data/seed")),
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../data/seed")),
    os.path.abspath("../data/seed"),
]


def resolve_seed_filepath(filename: str) -> Optional[str]:
    """Finds the absolute path to a seed JSON file across canonical search paths."""
    for base_dir in _CANONICAL_SEED_PATHS:
        full_path = os.path.join(base_dir, filename)
        if os.path.isfile(full_path):
            return full_path
    return None


@lru_cache(maxsize=64)
def _load_cached_json_file(abs_filepath: str) -> Any:
    """Reads and parses a JSON file once, caching the parsed structure in RAM."""
    try:
        with open(abs_filepath, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error("Failed reading JSON seed file '%s': %s", abs_filepath, e)
        return None


def load_json_seed(filename: str, default: Any = None) -> Any:
    """
    Unified entry point for loading any seed JSON file by filename.
    Automatically resolves path, caches in memory, and returns default on failure.
    """
    resolved_path = resolve_seed_filepath(filename)
    if not resolved_path:
        logger.debug("Seed file '%s' not found across search paths.", filename)
        return {} if default is None else default

    data = _load_cached_json_file(resolved_path)
    if data is None:
        return {} if default is None else default
    return data


# Typed Convenience Helpers for Primary Datasets
def load_physical_venues_seed() -> Dict[str, Any]:
    """Returns the 39 physical venues ground-truth registry."""
    return load_json_seed("physical_venues.json", default={})


def load_section_anchor_rooms_seed() -> Dict[str, str]:
    """Returns the section home-room anchor mappings."""
    return load_json_seed("section_anchor_rooms.json", default={})


def load_combined_cohort_directives_seed() -> List[Dict[str, Any]]:
    """Returns the 26 official cross-branch combined cohort directives."""
    return load_json_seed("combined_cohort_directives.json", default=[])


def load_master_subject_catalog_seed() -> List[Dict[str, Any]]:
    """Returns the master curriculum catalog and course typologies."""
    return load_json_seed("master_subject_catalog.json", default=[])


def load_leadership_faculty_seed() -> List[Dict[str, Any]]:
    """Returns leadership faculty metadata (morning teaching restrictions)."""
    return load_json_seed("leadership_faculty.json", default=[])


def load_lab_only_faculty_seed() -> List[Dict[str, Any]]:
    """Returns laboratory-only faculty metadata."""
    return load_json_seed("lab_only_faculty.json", default=[])


def load_curriculum_policies_seed() -> Dict[str, Any]:
    """Returns curriculum policies and section quotas."""
    return load_json_seed("curriculum_policies.json", default={})


def load_demo_timetable_seed() -> Dict[str, Any]:
    """Returns the full baseline timetable snapshot."""
    return load_json_seed("demo_timetable_seed.json", default={})
