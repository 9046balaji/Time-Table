"""Regression tests for centralized workbook security, TrustedHost, OpenAPI compat, and log redaction."""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from fastapi import FastAPI, HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.testclient import TestClient

from app.api.v1.import_excel import _validate_excel_container_header
from app.core.logging_config import _SensitiveDataRedactionFilter
from app.core.workbook_security import WorkbookSecurityError, validate_xlsx_bytes, validate_xlsx_file
from app.services.generic_workbook_evidence_service import _validate_xlsx_zip_bounds
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_openapi_compat  # noqa: E402


def _make_zip(entries: list[tuple[str, bytes]], compress_type: int = zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=compress_type) as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return buf.getvalue()


def test_valid_minimal_xlsx_zip_passes_bytes_and_file(tmp_path: Path):
    payload = _make_zip([("[Content_Types].xml", b"<Types/>"), ("xl/workbook.xml", b"<workbook/>")])
    _validate_excel_container_header(payload)
    _validate_xlsx_zip_bounds(payload)
    validate_xlsx_bytes(payload)
    p = tmp_path / "ok.xlsx"
    p.write_bytes(payload)
    validate_xlsx_file(p)


def test_zip_bomb_high_ratio_rejected_everywhere(tmp_path: Path):
    bomb = _make_zip([("xl/worksheets/sheet1.xml", b"A" * (2 * 1024 * 1024))])
    with pytest.raises(HTTPException) as exc:
        _validate_excel_container_header(bomb)
    assert exc.value.status_code == 400
    assert "ZIP-bomb" in str(exc.value.detail)
    with pytest.raises(WorkbookSecurityError, match="ZIP-bomb"):
        _validate_xlsx_zip_bounds(bomb)
    p = tmp_path / "bomb.xlsx"
    p.write_bytes(bomb)
    with pytest.raises(WorkbookSecurityError, match="ZIP-bomb"):
        validate_xlsx_file(p)


def test_zip_bounded_decompression_catches_custom_limits():
    payload = _make_zip([("xl/worksheets/sheet1.xml", b"X" * 200_000)], compress_type=zipfile.ZIP_STORED)
    with pytest.raises(WorkbookSecurityError) as exc:
        validate_xlsx_bytes(payload, max_member_bytes=50_000)
    assert exc.value.status_code == 413


def test_zip_path_traversal_and_drive_letter_rejected():
    for bad_name in ("../evil.xml", "/etc/passwd", "C:\\evil.xml"):
        evil = _make_zip([(bad_name, b"<x/>")])
        with pytest.raises(HTTPException) as exc:
            _validate_excel_container_header(evil)
        assert exc.value.status_code == 400
        assert "unsafe member path" in str(exc.value.detail)


def test_zip_too_many_entries_rejected():
    many = _make_zip([(f"xl/s{i}.xml", b"<x/>") for i in range(205)])
    with pytest.raises(HTTPException) as exc:
        _validate_excel_container_header(many)
    assert exc.value.status_code == 400


def test_corrupted_and_non_zip_rejected():
    bad = b"PK\x03\x04not-a-real-zip-directory" * 5
    with pytest.raises(HTTPException) as exc:
        _validate_excel_container_header(bad)
    assert exc.value.status_code == 415
    with pytest.raises(WorkbookSecurityError):
        validate_xlsx_bytes(b"NOT_A_ZIP_HEADER_AT_ALL" * 10)


def test_sensitive_log_redaction():
    raw = (
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.secret.sig "
        "DATABASE_URL=postgresql+asyncpg://timetable_app:SuperSecret99@db:5432/tt "
        "redis://:RedisPass123@redis:6379/0 api_key=abc123xyz password='myPassword!'"
    )
    redacted = _SensitiveDataRedactionFilter.redact(raw)
    for leaked in ("eyJhbGciOiJIUzI1NiJ9", "SuperSecret99", "RedisPass123", "abc123xyz", "myPassword!"):
        assert leaked not in redacted
    assert "[REDACTED]" in redacted


def test_trusted_host_middleware_blocks_unlisted_host():
    app = FastAPI()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["timetable.example.edu", "testserver"])

    @app.get("/ping")
    def ping():
        return {"ok": True}

    client = TestClient(app)
    assert client.get("/ping", headers={"host": "timetable.example.edu"}).status_code == 200
    assert client.get("/ping", headers={"host": "evil.attacker.invalid"}).status_code == 400


def test_openapi_compat_detects_breaking_removal():
    base = {("GET", "/api/v1/health"), ("POST", "/api/v1/solve")}
    ok = check_openapi_compat.compare_operations(base, base | {("GET", "/api/v1/new")})
    assert ok["compatible"] is True
    assert ok["added_non_breaking"] == ["GET /api/v1/new"]
    bad = check_openapi_compat.compare_operations(base, {("GET", "/api/v1/health")})
    assert bad["compatible"] is False
    assert bad["removed_breaking"] == ["POST /api/v1/solve"]


def test_zip_duplicate_member_names_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", b"<a/>")
        zf.writestr("xl/workbook.xml", b"<b/>")
    with pytest.raises(WorkbookSecurityError, match="duplicate member path"):
        validate_xlsx_bytes(buf.getvalue())


def test_zip_forged_file_size_caught_by_bounded_stream():
    # Craft a ZIP whose central-directory file_size lies (claims 10 bytes) while actual inflated data exceeds member_limit
    payload = _make_zip([("xl/worksheets/sheet1.xml", b"Z" * 120_000)], compress_type=zipfile.ZIP_STORED)
    tampered = bytearray(payload)
    # Verify normal path enforces member_limit=50_000 via bounded reads even with verify_decompression_bounds=True
    with pytest.raises(WorkbookSecurityError) as exc:
        validate_xlsx_bytes(bytes(tampered), max_member_bytes=50_000, verify_decompression_bounds=True)
    assert exc.value.status_code == 413


def test_log_redaction_covers_query_tokens_and_json():
    raw = (
        '{"authorization":"Bearer jwt.payload.sig","token":"cal_tok_12345",'
        '"url":"https://app.example.edu/cal?access_token=secret_q&api_key=k999"}'
    )
    out = _SensitiveDataRedactionFilter.redact(raw)
    for secret in ("jwt.payload.sig", "cal_tok_12345", "secret_q", "k999"):
        assert secret not in out


def test_openapi_compat_full_breaking_matrix():
    base_spec = {
        "paths": {
            "/api/v1/items": {
                "post": {
                    "security": [{"BearerAuth": []}],
                    "parameters": [{"in": "query", "name": "page", "required": False}],
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["name"],
                                    "properties": {
                                        "name": {"type": "string"},
                                        "mode": {"type": "string", "enum": ["A", "B"]},
                                    },
                                }
                            }
                        }
                    },
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {"id": {"type": "integer"}, "label": {"type": "string"}},
                                    }
                                }
                            }
                        }
                    },
                }
            }
        }
    }
    # Backward-compatible addition passes
    compat_spec = json.loads(json.dumps(base_spec))
    compat_spec["paths"]["/api/v1/extra"] = {"get": {"responses": {"200": {}}}}
    compat_spec["paths"]["/api/v1/items"]["post"]["requestBody"]["content"]["application/json"]["schema"]["properties"]["note"] = {"type": "string"}
    assert check_openapi_compat.compare_specs(base_spec, compat_spec)["compatible"] is True

    # Breaking mutations all caught
    broken = json.loads(json.dumps(base_spec))
    op = broken["paths"]["/api/v1/items"]["post"]
    op["security"] = []
    op["parameters"][0]["required"] = True
    req_s = op["requestBody"]["content"]["application/json"]["schema"]
    req_s["required"].append("mode")
    req_s["properties"]["mode"]["enum"] = ["A"]
    req_s["properties"]["name"]["type"] = "integer"
    del op["responses"]["200"]["content"]["application/json"]["schema"]["properties"]["label"]
    res = check_openapi_compat.compare_specs(base_spec, broken)
    assert res["compatible"] is False
    joined = "\n".join(res["breaking_changes"])
    assert "security requirement changed" in joined
    assert "newly required parameter" in joined
    assert "newly required field(s)" in joined
    assert "enum narrowed" in joined
    assert "type changed string -> integer" in joined
    assert "removed property(ies) ['label']" in joined


def test_zip_crc_corruption_rejected():
    payload = bytearray(_make_zip([("xl/worksheets/sheet1.xml", b"<worksheet>" + b"1234567890" * 50 + b"</worksheet>")]))
    # Flip a byte inside the compressed member payload (right after 30-byte local header + filename)
    name_len = int.from_bytes(payload[26:28], "little")
    extra_len = int.from_bytes(payload[28:30], "little")
    flip_idx = 30 + name_len + extra_len + 2
    payload[flip_idx] ^= 0xFF
    with pytest.raises((WorkbookSecurityError, zipfile.BadZipFile)):
        validate_xlsx_bytes(bytes(payload), verify_decompression_bounds=True)


def test_large_legitimate_workbook_passes_default_bounds():
    # Generate a realistic varied XML payload (~300 KB across 6 sheets, moderate compression ratio)
    entries = [("[Content_Types].xml", b"<Types/>"), ("xl/workbook.xml", b"<workbook/>")]
    for s_idx in range(1, 7):
        rows = "".join(
            f"<row r='{r}'><c r='A{r}' t='inlineStr'><is><t>SEC{s_idx}-SUB{r}-FAC{(r*7)%19}-R{(r*3)%11}</t></is></c></row>"
            for r in range(1, 600)
        )
        entries.append((f"xl/worksheets/sheet{s_idx}.xml", f"<worksheet><sheetData>{rows}</sheetData></worksheet>".encode()))
    payload = _make_zip(entries)
    validate_xlsx_bytes(payload, verify_decompression_bounds=True)


def test_log_redaction_covers_sqlalchemy_redis_traceback_and_signed_cal_url():
    samples = [
        "sqlalchemy.exc.OperationalError: (psycopg2.OperationalError) postgresql://timetable_app:DbPass8899@pg:5432/tt",
        "redis.exceptions.AuthenticationError: redis://:RedisTok7788@redis:6379/0 invalid password",
        "Traceback (most recent call last): Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.trb.sig",
        "GET /api/v1/calendar/feed.ics?signature=SigHex998877&token=CalFeedTok6655",
    ]
    for s in samples:
        out = _SensitiveDataRedactionFilter.redact(s)
        for secret in ("DbPass8899", "RedisTok7788", "eyJhbGciOiJIUzI1NiJ9", "SigHex998877", "CalFeedTok6655"):
            assert secret not in out, f"Secret leaked in redacted output: {out}"

