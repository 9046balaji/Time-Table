"""Test-only opt-in helper for legacy VFSTR-fixture test suites.

Enables legacy VFSTR room/subject/cohort registries strictly inside the calling
test function via ``legacy_policy_scope`` and updates module-level seed dicts/sets
in place so previously imported bindings (e.g. ``PHYSICAL_VENUES_39``) see the
legacy registry for that test and return to fail-closed empty defaults on exit.
"""

from __future__ import annotations

from contextlib import contextmanager
import importlib
import os
import sys
from typing import Any, Iterator

try:
    from backend.solver.legacy_compat import legacy_policy_scope
except ImportError:
    from solver.legacy_compat import legacy_policy_scope

_LEGACY_POLICY = {
    "enable_legacy_vfstr_room_aliases": True,
    "enable_legacy_vfstr_subject_aliases": True,
    "enable_legacy_vfstr_cohort_presets": True,
}

_SEED_MODULE_NAMES = (
    "solver.constraints",
    "backend.solver.constraints",
    "solver.course_typologies",
    "backend.solver.course_typologies",
    "solver.campus_spatial_matrix",
    "backend.solver.campus_spatial_matrix",
    "solver.activity_classification",
    "backend.solver.activity_classification",
    "solver.combined_cohorts",
    "backend.solver.combined_cohorts",
    "parser.normalizer",
    "backend.parser.normalizer",
)

_ENV_KEYS = (
    "ENABLE_LEGACY_VFSTR_ROOM_ALIASES",
    "ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES",
    "ENABLE_LEGACY_VFSTR_COHORT_PRESETS",
)


def _sync_seed_modules() -> None:
    """Reload legacy seed caches while preserving dict/set object identities."""
    for name in _SEED_MODULE_NAMES:
        mod = sys.modules.get(name)
        if mod is None:
            continue
        old_containers = {
            k: v for k, v in mod.__dict__.items()
            # Private raw seed dictionaries (including loop variables) can
            # alias the JSON loader's LRU values. Clearing them corrupts the
            # next fixture's source. Preserve public and spatial registries.
            if isinstance(v, (dict, set)) and (
                not k.startswith("_") or k.startswith("_DYNAMIC_") or k in {
                    "_DEFAULT_CLASSROOM_SET", "_DEFAULT_LAB_SET", "_DEFAULT_DEDICATED_LAB_SET",
                    "_ROOM_TO_BLOCK", "_ROOM_TO_FLOOR",
                    "_DEFAULT_ROOM_TO_BLOCK", "_DEFAULT_ROOM_TO_FLOOR",
                }
            )
        }
        reloaded = importlib.reload(mod)
        fresh = {k: vars(reloaded).get(k) for k in old_containers}
        for k, old_obj in old_containers.items():
            new_obj: Any = reloaded.__dict__.get(k)
            if isinstance(old_obj, dict) and isinstance(new_obj, dict) and old_obj is not new_obj:
                old_obj.clear()
                old_obj.update(new_obj)
                reloaded.__dict__[k] = old_obj
            elif isinstance(old_obj, set) and isinstance(new_obj, set) and old_obj is not new_obj:
                old_obj.clear()
                old_obj.update(new_obj)
                reloaded.__dict__[k] = old_obj
        # A newly defined class also needs the preserved containers, otherwise
        # aliases imported between fixture scopes retain stale seed data.
        if name.endswith(".constraints"):
            for attr, value in vars(reloaded.ConstraintRules).items():
                for key, original in old_containers.items():
                    if value is fresh.get(key) and value is not None:
                        setattr(reloaded.ConstraintRules, attr, original)
                        break
        if hasattr(reloaded, "_default_matrix"):
            setattr(reloaded, "_default_matrix", None)


@contextmanager
def vfstr_legacy_test_opt_in() -> Iterator[None]:
    prev_env = {k: os.environ.get(k) for k in _ENV_KEYS}
    try:
        for k in _ENV_KEYS:
            os.environ[k] = "true"
        with legacy_policy_scope(_LEGACY_POLICY):
            _sync_seed_modules()
            yield
    finally:
        # Import-time registries read the context before the environment.
        # Rebuild only after both have returned to the caller's values.
        for k, v in prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        _sync_seed_modules()
