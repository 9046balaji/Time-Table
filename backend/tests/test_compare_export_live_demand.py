"""Exact component snapshot reconciliation without database writes."""
import importlib.util
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / "scripts" / "compare_export_live_demand.py"
spec = importlib.util.spec_from_file_location("compare_export_live_demand", path)
assert spec is not None and spec.loader is not None
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def row(identifier=56, activity="L", periods=2, faculty=None, section="I MSC(DS)", code="22LB001"):
    return {"section_subject_id": identifier, "activity": activity, "periods": periods,
            "faculty_id": faculty, "section": section, "subject_code": code}


def test_exact_components_match_after_type_normalization():
    report = module.compare([row(identifier="56", periods="2", faculty="")], [row()])
    assert report["differences"] == []
    assert report["export_periods"] == report["live_periods"] == 2


def test_distinguishes_export_only_live_only_and_changed_fields():
    report = module.compare([row(56), row(8, periods=3, faculty=17)],
                            [row(8, periods=4, faculty=18), row(382, section="I BS(DS)")])
    assert report["difference_counts"] == {"CHANGED": 1, "EXPORT_ONLY": 1, "LIVE_ONLY": 1}
    changed = next(d for d in report["differences"] if d["status"] == "CHANGED")
    assert changed["changed_fields"] == ["periods", "faculty_id"]
    assert (report["export_periods"], report["live_periods"]) == (5, 6)


@pytest.mark.parametrize("rows", [[row(), row()], [row(activity="X")], [row(periods=0)]])
def test_rejects_duplicate_or_invalid_source_components(rows):
    with pytest.raises(ValueError):
        module.compare(rows, [])


def test_comparison_sql_is_explicitly_read_only_and_tenant_scoped():
    assert "BEGIN TRANSACTION READ ONLY" in module.SQL
    assert "ss.institution_id=1" in module.SQL
    assert "s.is_active=true" in module.SQL
    assert "ROLLBACK" in module.SQL
