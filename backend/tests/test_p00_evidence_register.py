"""Guard evidence-register input integrity without application/DB execution."""
import csv
import importlib.util
import json
from pathlib import Path

import pytest


@pytest.fixture
def register_tool():
    path = Path(__file__).resolve().parents[2] / "scripts/timetable_p00_register.py"
    spec = importlib.util.spec_from_file_location("p00_register_tool", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_portfolio(path, *, malformed_id=None, duplicate_id=False):
    fields = ["id", "evidence_needed", "owner"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        for number in range(1, 106):
            identity = f"CAP-{number:03}"
            if duplicate_id and number == 105:
                identity = "CAP-104"
            if identity == malformed_id:
                writer.writerow([identity, "Per-course candidate domain", " exact eliminations and reproducible blocker proof", "Engineering"])
            else:
                writer.writerow([identity, "Exact evidence, including a comma", "Engineering"])


def test_known_malformed_row_is_corrected_without_modifying_input(register_tool, tmp_path, monkeypatch):
    path = tmp_path / "original.csv"
    write_portfolio(path, malformed_id="CAP-062")
    original = path.read_bytes()
    monkeypatch.setattr(register_tool, "PORTFOLIO", path)
    _, rows, corrections = register_tool.read_portfolio()
    repaired = next(row for row in rows if row["id"] == "CAP-062")
    assert repaired["owner"] == "Engineering"
    assert repaired["evidence_needed"] == "Per-course candidate domain, exact eliminations and reproducible blocker proof"
    assert corrections[0]["original_parsed_fields"][None] == ["Engineering"]
    assert path.read_bytes() == original


def test_unexpected_malformed_row_is_rejected(register_tool, tmp_path, monkeypatch):
    path = tmp_path / "unexpected.csv"
    write_portfolio(path, malformed_id="CAP-061")
    monkeypatch.setattr(register_tool, "PORTFOLIO", path)
    with pytest.raises(ValueError, match="Unexpected malformed portfolio row: CAP-061"):
        register_tool.read_portfolio()


def test_duplicate_identity_cannot_hide_missing_capability(register_tool, tmp_path, monkeypatch):
    path = tmp_path / "duplicate.csv"
    write_portfolio(path, duplicate_id=True)
    monkeypatch.setattr(register_tool, "PORTFOLIO", path)
    with pytest.raises(ValueError, match="exactly CAP-001..105"):
        register_tool.read_portfolio()


def test_concurrent_invalid_source_is_reported_without_execution(register_tool, tmp_path, monkeypatch):
    path = tmp_path / "source.py"
    path.write_text("raise RuntimeError('must never execute')\ndef incomplete(:\n", encoding="utf-8")
    monkeypatch.setattr(register_tool, "ROOT", tmp_path)
    result = register_tool.source_data([path])["source.py"]
    assert result["syntax_error"]
    assert result["imports"] == []
    assert result["definitions"] == []


def test_unknown_phase_cannot_become_an_unowned_acceptance_gate(register_tool, tmp_path, monkeypatch):
    rows = [{"id": f"CAP-{number:03}"} for number in range(1, 106)]
    mapping = [{**row, "primary_phase": "P00", "supporting_phases": []} for row in rows]
    mapping[0]["primary_phase"] = "P99"
    path = tmp_path / "phases.json"
    path.write_text(json.dumps({"capabilities": mapping}), encoding="utf-8")
    monkeypatch.setattr(register_tool, "PHASE_MAPPING", path)
    with pytest.raises(ValueError, match="Unknown phase in mapping: CAP-001"):
        register_tool.read_phase_mapping(rows)
