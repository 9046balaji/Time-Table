from types import SimpleNamespace

import pytest

from app.api.v1.analytics import _audit_checker_for_version_calendar


@pytest.mark.no_db
def test_analytics_audit_uses_version_snapshot_for_sunday_p9():
    version = SimpleNamespace(period_config_snapshot={
        "teaching_slots": [
            {"day": "SUN", "period": 9},
            {"day": "SUN", "period": 10},
        ],
    })

    checker, supported = _audit_checker_for_version_calendar(
        version,
        [{"day": "SUN", "period": 9}],
    )

    assert supported is True
    assert checker.allow_dynamic_calendar is True
    assert checker.operating_days == ("SUN",)
    assert checker.max_period == 10


@pytest.mark.no_db
def test_analytics_audit_does_not_certify_candidate_outside_snapshot_grid():
    version = SimpleNamespace(period_config_snapshot={
        "teaching_slots": [{"day": "SUN", "period": 9}],
    })

    _, supported = _audit_checker_for_version_calendar(
        version,
        [{"day": "SUN", "period": 10}],
    )

    assert supported is False


@pytest.mark.no_db
def test_legacy_analytics_audit_keeps_fixed_grid_fail_closed():
    version = SimpleNamespace(period_config_snapshot=None)

    checker, supported = _audit_checker_for_version_calendar(
        version,
        [{"day": "SUN", "period": 9}],
    )

    assert supported is False
    assert checker.allow_dynamic_calendar is False
