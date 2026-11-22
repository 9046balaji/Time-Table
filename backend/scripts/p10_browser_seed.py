"""Seed a fresh isolated P10 database with the exact synthetic 44-section source.

Invoked only inside the isolated P10 API container with its one-use bootstrap
DSN. API and Celery processes use the restricted timetable_app role. The
seeded demand is a copied test fixture, not approved academic data.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import secrets
import sys
from pathlib import Path
import uuid

from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, "/app/tests")
from test_p08_synthetic_full44_postgres import _seed_synthetic_44


FIXTURE_DIR = Path("/app/tests/fixtures/synthetic_full44_20261117")


def _load_fixture() -> tuple[dict, dict, str]:
    scenario_path = FIXTURE_DIR / "scenario.json"
    source_path = FIXTURE_DIR / "source_components.json"
    scenario = json.loads(scenario_path.read_text(encoding="utf-8"))
    source_fixture = json.loads(source_path.read_text(encoding="utf-8"))
    if scenario.get("classification") != "SYNTHETIC_TEST_ONLY_NOT_ACADEMIC_APPROVAL":
        raise RuntimeError("P10 requires the explicitly synthetic P08 scenario.")
    rows = source_fixture.get("rows")
    sections = source_fixture.get("sections")
    if not isinstance(rows, list) or len(rows) != 680 or not isinstance(sections, list) or len(sections) != 44:
        raise RuntimeError("P10 requires exactly 680 source components and 44 synthetic sections.")
    if sum(int(row["weekly_periods_candidate"]) for row in rows) != 1618:
        raise RuntimeError("P10 fixture demand must remain the exact 1,618-period raw candidate.")
    digest = hashlib.sha256()
    for path in (scenario_path, source_path):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return scenario, source_fixture, digest.hexdigest().upper()


async def main() -> None:
    admin_dsn = os.environ.get("P10_ADMIN_DATABASE_URL", "")
    if (not admin_dsn.startswith("postgresql+asyncpg://codex:")
            or not re.search(r"@p10-postgres:5432/p07_fresh_[0-9a-f]{12}$", admin_dsn)):
        raise RuntimeError("P10 seed accepts only the isolated p10-postgres/p07_fresh_<12 hex> admin DSN")

    scenario, source_fixture, source_sha256 = _load_fixture()
    password = secrets.token_urlsafe(32)
    admin_engine = create_async_engine(admin_dsn)
    try:
        async with admin_engine.begin() as connection:
            fixture = await _seed_synthetic_44(
                connection, scenario, source_fixture, password, raw_source_only=True,
            )
    finally:
        await admin_engine.dispose()

    section_name_by_source_id = {
        int(item["source_section_id"]): f"{item['synthetic_section_name']} {fixture['token']}"
        for item in source_fixture["sections"]
    }
    expected_components = [
        {
            "section_name": section_name_by_source_id[int(row["source_section_id"])],
            "subject_code": str(row["subject_code"]).strip().upper(),
            "component": str(row["component"]).strip().upper(),
            "required_periods": int(row["weekly_periods_candidate"]),
        }
        for row in source_fixture["rows"]
    ]
    if len(expected_components) != 680 or sum(row["required_periods"] for row in expected_components) != 1618:
        raise RuntimeError("P10 expected-component manifest failed exact source reconciliation.")

    # The supervisor receives secrets and the exact expected component ledger
    # through captured stdout only. It writes the sanitized manifest to its
    # unique artifact directory and does not log credentials.
    print(json.dumps({
        "section_names": fixture["section_names"],
        "username": fixture["admin_email"],
        "password": password,
        "institution_id": fixture["institution"],
        "academic_year_id": fixture["year"],
        "source_component_count": len(expected_components),
        "expected_periods": 1618,
        "expected_periods_by_component": {
            component: sum(row["required_periods"] for row in expected_components
                           if row["component"] == component)
            for component in "LTP"
        },
        "source_sha256": source_sha256,
        "expected_components": expected_components,
        "synthetic": True,
        "class_only": True,
        "publishable": False,
    }))


if __name__ == "__main__":
    asyncio.run(main())
