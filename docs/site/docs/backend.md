# Backend Architecture

**Evidence:** `repo://backend/main.py#L1-L120`, `repo://backend/requirements.txt#L1-L45`
**Scope:** Static source inspection (no live API traffic executed).

## Pinned Runtime Dependencies

From `backend/requirements.txt`:

- Web framework: `fastapi==0.136.0`, `starlette==1.3.1`, `uvicorn[standard]==0.35.0`
- Validation/config: `pydantic==2.12.5`, `pydantic-settings==2.5.2`
- Auth & crypto: `PyJWT>=2.8.0,<3.0.0`, `argon2-cffi>=23.1.0`
- Database & async driver: `sqlalchemy[asyncio]==2.0.35`, `asyncpg==0.29.0`, `alembic==1.13.2`
- Broker & workers: `celery[redis]==5.5.3`, `redis>=4.5.2,!=4.5.5,!=5.0.2,<=5.2.1`
- Solver & math: `ortools==9.15.6755`, `numpy>=1.26.0`
- MCP & SSE: `mcp==2.3.0`, `sse-starlette==3.0.3`
- Document I/O: `openpyxl==3.1.5`, `reportlab>=4.0.0`

> **Alignment note:** `config/quality/requirements-quality.txt` was reconciled on `2026-12-30` to `mypy==1.11.0` and `pytest==9.0.3` to match `backend/requirements-dev.txt` and `.github/workflows/ci.yml`.

## Entrypoint & Startup Safety Gates

In `backend/main.py`:

- Configures structured enterprise logging via `setup_backend_logging()` and attaches `RequestAndErrorLoggingMiddleware`.
- Applies `apply_pillow_imagemath_mitigation()` (`backend/app/core/security_mitigations.py`) as a compensating runtime mitigation for Pillow `CVE-2026-137940`.
- Guards optional MCP v2 imports (`authenticated_mcp_v2_app`, `mcp_server`) when the host Conda environment lags the pinned `mcp==2.3.0` backend image.
- During `lifespan()` on PostgreSQL, verifies required migrated tables (`substitute_offers`, `solve_jobs`, `academic_policy_versions`, `system_setting_revisions`) and calendar-scoping columns (`time_slots.academic_year_id`, `time_slots.shift_code`, `calendar_shifts.academic_year_id`, `institution_period_config.academic_year_id`). Refuses startup if schema parity fails.

## Module Inventory

- `backend/app/api/v1/`: **29** router modules (excluding `__init__.py` and `router.py`)
- `backend/app/core/`: **24** core modules (excluding `__init__.py`)
- `backend/app/services/`: **124** service modules (excluding `__init__.py`)
- `backend/app/models/`: **44** SQLAlchemy model modules (excluding `__init__.py`)
- `backend/tasks/`: **8** Celery/background task modules (excluding `__init__.py`)
- `backend/parser/`: **6** workbook parser/exporter modules (excluding `__init__.py`)
- `backend/tests/`: **436** pytest test files (`test_*.py`)

Back to [Overview](index.md).
