from tests.test_p18_genuine_backup_restore import restored_service_probe
import pytest


@pytest.mark.parametrize("name", ["timetable_db", "postgres", "timetable_p18_restore_", "timetable_p18_restore_;DROP"])
def test_restore_probe_refuses_unowned_database(name):
    with pytest.raises(ValueError):
        restored_service_probe(name)


def test_restore_probe_uses_read_only_restored_database_service():
    code = restored_service_probe("timetable_p18_restore_abc123")
    assert "default_transaction_read_only" in code
    assert "TimetableService.get_version_timetable" in code
    assert "bypass_cache=True" in code
    compile(code, "restore_probe", "exec")
