"""Source-selection tests for the explicitly supported V7 workbook."""

import tempfile
from pathlib import Path

import pytest

from backend.parser import excel_parser


def test_resolver_uses_exact_v7_source_and_ignores_neighbor_workbooks(monkeypatch):
    with tempfile.TemporaryDirectory(prefix=".pytest-p14-") as temp_dir:
        root = Path(temp_dir)
        supported = root / "ACSE_TIMETABLE_V7.xlsx"
        supported.write_bytes(b"supported V7 source")
        (root / "ACSE_TIMETABLE_V5.xlsx").write_bytes(b"retired source")
        (root / "unrelated.xlsx").write_bytes(b"arbitrary workbook")
        monkeypatch.setattr(excel_parser, "_supported_v7_candidates", lambda: (str(supported),))

        assert excel_parser.resolve_version_path("V7") == str(supported)


def test_resolver_does_not_fall_back_to_retired_or_arbitrary_workbooks(monkeypatch):
    with tempfile.TemporaryDirectory(prefix=".pytest-p14-") as temp_dir:
        root = Path(temp_dir)
        missing_v7 = root / "ACSE_TIMETABLE_V7.xlsx"
        (root / "ACSE_TIMETABLE_V5.xlsx").write_bytes(b"retired source")
        (root / "VFSTR_ACSE_Timetable_V52.xlsx").write_bytes(b"retired source")
        (root / "VFSTR_ACSE_Timetable_V53.xlsx").write_bytes(b"retired source")
        (root / "4th yr TT 17TH JULY.xlsx").write_bytes(b"retired supplement")
        (root / "unrelated.xlsx").write_bytes(b"arbitrary workbook")
        monkeypatch.setattr(excel_parser, "_supported_v7_candidates", lambda: (str(missing_v7),))

        with pytest.raises(FileNotFoundError, match="Supported V7 workbook"):
            excel_parser.resolve_version_path("V7")


def test_resolver_rejects_ambiguous_supported_v7_sources(monkeypatch):
    with tempfile.TemporaryDirectory(prefix=".pytest-p14-") as temp_dir:
        root = Path(temp_dir)
        first = root / "root" / "ACSE_TIMETABLE_V7.xlsx"
        second = root / "data" / "ACSE_TIMETABLE_V7.xlsx"
        first.parent.mkdir()
        second.parent.mkdir()
        first.write_bytes(b"first V7")
        second.write_bytes(b"second V7")
        monkeypatch.setattr(
            excel_parser,
            "_supported_v7_candidates",
            lambda: (str(first), str(second)),
        )

        with pytest.raises(ValueError, match="Ambiguous V7 workbook source"):
            excel_parser.resolve_version_path("V7")


def test_resolver_deduplicates_identical_v7_copies_and_prefers_canonical_primary(monkeypatch):
    with tempfile.TemporaryDirectory(prefix=".pytest-p14-") as temp_dir:
        root = Path(temp_dir)
        primary = root / "data" / "ACSE_TIMETABLE_V7.xlsx"
        copy = root / "time_table" / "ACSE_TIMETABLE_V7.xlsx"
        primary.parent.mkdir()
        copy.parent.mkdir()
        payload = b"same approved V7 bytes"
        primary.write_bytes(payload)
        copy.write_bytes(payload)
        monkeypatch.setattr(
            excel_parser,
            "_supported_v7_candidates",
            lambda: (str(copy), str(primary)),
        )
        monkeypatch.setattr(excel_parser, "_canonical_v7_primary_path", lambda: str(primary.resolve()))

        assert excel_parser.resolve_version_path("V7") == str(primary)


@pytest.mark.parametrize("label", ["V3", "V5", "V52", "V53", "V8"])
def test_resolver_rejects_unsupported_workbook_labels(label):
    with pytest.raises(ValueError, match="only the explicit V7 source is supported"):
        excel_parser.resolve_version_path(label)
