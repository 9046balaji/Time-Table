"""
backend/solver/seed_loader.py
Solver proxy for the canonical seed loader in `backend/app/core/seed_loader.py`.
Ensures pure solver modules and standalone scripts have seamless access.
"""

try:
    from app.core.seed_loader import (
        resolve_seed_filepath,
        load_json_seed,
        load_physical_venues_seed,
        load_section_anchor_rooms_seed,
        load_combined_cohort_directives_seed,
        load_master_subject_catalog_seed,
        load_leadership_faculty_seed,
        load_lab_only_faculty_seed,
        load_curriculum_policies_seed,
        load_demo_timetable_seed,
    )
except ImportError:
    from backend.app.core.seed_loader import (
        resolve_seed_filepath,
        load_json_seed,
        load_physical_venues_seed,
        load_section_anchor_rooms_seed,
        load_combined_cohort_directives_seed,
        load_master_subject_catalog_seed,
        load_leadership_faculty_seed,
        load_lab_only_faculty_seed,
        load_curriculum_policies_seed,
        load_demo_timetable_seed,
    )

__all__ = [
    "resolve_seed_filepath",
    "load_json_seed",
    "load_physical_venues_seed",
    "load_section_anchor_rooms_seed",
    "load_combined_cohort_directives_seed",
    "load_master_subject_catalog_seed",
    "load_leadership_faculty_seed",
    "load_lab_only_faculty_seed",
    "load_curriculum_policies_seed",
    "load_demo_timetable_seed",
]
