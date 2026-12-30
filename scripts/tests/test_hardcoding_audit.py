"""Isolated property tests for the Python hardcoding candidate detector."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

from hypothesis import given, strategies as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from hardcoding_audit import LiteralVisitor  # noqa: E402


@given(value=st.sampled_from(["AIML", "ACSE", "VFSTR", "AFTF-12", "II AIML-A", "Block-VI"]))
def test_institutional_literals_are_reported(value: str) -> None:
    tree = ast.parse(f"code = {value!r}")
    visitor = LiteralVisitor("generated.py")
    visitor.visit(tree)

    assert [(finding["kind"], finding["value"]) for finding in visitor.findings] == [
        ("institutional_text", value)
    ]


@given(
    code=st.sampled_from(["AIML", "ACSE", "VFSTR", "AFTF-12"]),
    spacing=st.sampled_from(["", " ", "  ", "\t", " \t "]),
)
def test_equivalent_python_spacing_preserves_findings(code: str, spacing: str) -> None:
    tree = ast.parse(f"branch_code{spacing}={spacing}{code!r}")
    visitor = LiteralVisitor("generated.py")
    visitor.visit(tree)

    assert [finding["value"] for finding in visitor.findings] == [code]


@given(value=st.sampled_from(["MON", "SAT", "P1", "REGULAR", "OR-Tools", "HTTP"]))
def test_protocol_and_calendar_labels_are_not_institutional_candidates(value: str) -> None:
    tree = ast.parse(f"label = {value!r}")
    visitor = LiteralVisitor("generated.py")
    visitor.visit(tree)

    assert visitor.findings == []
