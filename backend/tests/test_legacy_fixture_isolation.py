"""Import-time legacy caches must follow the surrounding test policy."""

import pytest
from copy import deepcopy
from app.core.seed_loader import load_physical_venues_seed

from solver import campus_spatial_matrix
from solver.legacy_compat import legacy_policy_scope
from tests._legacy_vfstr_opt_in import vfstr_legacy_test_opt_in


def test_legacy_seed_maps_restore_outer_policy_after_exception():
    baseline = deepcopy(load_physical_venues_seed())
    assert baseline
    rooms = campus_spatial_matrix._ROOM_TO_BLOCK
    with legacy_policy_scope({"enable_legacy_vfstr_room_aliases": False}):
        with pytest.raises(RuntimeError, match="fixture failure"):
            with vfstr_legacy_test_opt_in():
                assert rooms
                raise RuntimeError("fixture failure")
        assert rooms is campus_spatial_matrix._ROOM_TO_BLOCK
        assert rooms == {}
        assert load_physical_venues_seed() == baseline

def test_repeated_scopes_update_old_and_new_rule_bindings():
    from solver.constraints import ConstraintRules as earlier

    with vfstr_legacy_test_opt_in():
        from solver.constraints import ConstraintRules as later
        assert earlier.get_lab_rooms() and later.get_lab_rooms()
        assert earlier.LEADERSHIP_FACULTY_NAMES and later.LEADERSHIP_FACULTY_NAMES
    with vfstr_legacy_test_opt_in():
        assert earlier.LEADERSHIP_FACULTY_NAMES == later.LEADERSHIP_FACULTY_NAMES
        assert earlier.get_lab_rooms() == later.get_lab_rooms()
        assert earlier.get_lab_rooms()


def test_disabled_aliases_ignore_import_time_room_catalog(monkeypatch):
    from backend.solver import campus_spatial_matrix as matrix
    from app.services.constraint_context_service import ConstraintContextService

    monkeypatch.setattr(matrix, "_DEFAULT_ROOM_TO_BLOCK", {"STALE": "BLOCK"})
    monkeypatch.setattr(matrix, "_DEFAULT_ROOM_TO_FLOOR", {"STALE": 7})
    with legacy_policy_scope({"enable_legacy_vfstr_room_aliases": False}):
        assert "STALE" not in ConstraintContextService.get_room_to_block()
        assert "STALE" not in ConstraintContextService.get_room_to_floor()
        assert matrix.CampusSpatialMatrix().get_block("STALE") == "UNKNOWN"
