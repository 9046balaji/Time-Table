"""Test-only asset and database guards; never infer an application DB target."""
import os
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url


def repository_root() -> Path:
    explicit = os.getenv("TIMETABLE_TEST_REPO_ROOT")
    if explicit:
        root = Path(explicit).resolve()
        if not ((root / "backend" / "pytest.ini").is_file() and (root / "scripts" / "timetable_pytest_runner.py").is_file()):
            pytest.fail("TIMETABLE_TEST_REPO_ROOT must point to a Time_Table checkout", pytrace=False)
        return root
    return Path(__file__).resolve().parents[2]


def require_asset(relative: str) -> Path:
    root = repository_root()
    candidates = [root / relative]
    # The backend-only image mounts workbook sources under /app/time_table.
    if not os.getenv("TIMETABLE_TEST_REPO_ROOT"):
        candidates.append(Path(__file__).resolve().parents[1] / relative)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    pytest.skip(f"Required repository asset unavailable: {relative}; run the host source lane")
    raise FileNotFoundError(relative)


def faculty_clone_url(raw: str) -> str:
    url = make_url(raw)
    if (url.database != "phase1_staging_clone" or url.username != "timetable_app"
            or url.drivername not in {"postgresql", "postgresql+asyncpg"}):
        raise ValueError("Faculty audit requires phase1_staging_clone under timetable_app")
    return url.set(drivername="postgresql").render_as_string(hide_password=False)
