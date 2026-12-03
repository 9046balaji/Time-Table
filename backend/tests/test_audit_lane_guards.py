"""Negative coverage for the test harness, without database or model loading."""
import pytest

from audit_test_support import faculty_clone_url, repository_root, require_asset

pytestmark = pytest.mark.no_db


@pytest.mark.parametrize("raw", [
    "postgresql://timetable_app@localhost/timetable_db",
    "postgresql://vfstr@localhost/phase1_staging_clone",
    "postgresql://postgres@localhost/phase1_staging_clone",
    "sqlite:///phase1_staging_clone",
])
def test_faculty_audit_rejects_application_or_privileged_targets(raw):
    with pytest.raises(ValueError):
        faculty_clone_url(raw)


def test_asset_override_rejects_wrong_root(tmp_path, monkeypatch):
    monkeypatch.setenv("TIMETABLE_TEST_REPO_ROOT", str(tmp_path))
    with pytest.raises(pytest.fail.Exception, match="must point to a Time_Table checkout"):
        require_asset("start.py")


def test_asset_override_accepts_checkout_markers_without_agents_manifest(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    (root / "backend").mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "backend" / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (root / "scripts" / "timetable_pytest_runner.py").write_text("", encoding="utf-8")
    monkeypatch.setenv("TIMETABLE_TEST_REPO_ROOT", str(root))

    assert repository_root() == root.resolve()
    assert not (root / "AGENTS.md").exists()


@pytest.mark.asyncio
async def test_faculty_audit_connection_failure_is_not_a_pass(monkeypatch):
    from test_faculty_deduplication_and_reconciliation import TestFacultyDeduplicationAndNormalization
    import asyncpg

    async def fail_connection(*args, **kwargs):
        raise ConnectionError("deliberate connection failure")

    monkeypatch.setenv("FACULTY_AUDIT_DATABASE_URL", "postgresql://timetable_app@localhost/phase1_staging_clone")
    monkeypatch.setattr(asyncpg, "connect", fail_connection)
    with pytest.raises(ConnectionError, match="deliberate connection failure"):
        await TestFacultyDeduplicationAndNormalization().test_database_has_zero_multiline_or_duplicate_faculty()
