import logging
import sys
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DataError, DBAPIError, IntegrityError, OperationalError
from app.core.config import settings
from app.core.database import engine, AsyncSessionLocal, ensure_database, establish_tenant_context, get_db
from app.api.v1.router import api_v1_router
from app.services.seed_service import SeedService
from app.core.logging_config import setup_backend_logging, RequestAndErrorLoggingMiddleware

# Initialize enterprise file and console logging (new file created per startup)
setup_backend_logging()
logger = logging.getLogger("app.main")

# Compensating runtime mitigation for transitive Pillow CVE-2026-137940 across all entrypoints.
from app.core.security_mitigations import apply_pillow_imagemath_mitigation as _apply_pillow_mitigation
_apply_pillow_mitigation()

REQUIRED_POSTGRES_TABLES = (
    "substitute_offers",
    "solve_jobs",
    "academic_policy_versions",
    "system_setting_revisions",
)
REQUIRED_POSTGRES_COLUMNS = (
    ("time_slots", "academic_year_id"),
    ("time_slots", "shift_code"),
    ("calendar_shifts", "academic_year_id"),
    ("institution_period_config", "academic_year_id"),
)


def _required_schema_table_probe_sql() -> str:
    """Build the schema readiness probe from the required public tables."""
    checks = ", ".join(
        f"to_regclass('public.{table_name}') IS NOT NULL AS {table_name}"
        for table_name in REQUIRED_POSTGRES_TABLES
    )
    return f"SELECT {checks}"


def _missing_required_schema_tables(row) -> list[str]:
    if row is None:
        return list(REQUIRED_POSTGRES_TABLES)
    values = dict(row)
    return [table_name for table_name in REQUIRED_POSTGRES_TABLES if not values.get(table_name)]


def _required_schema_column_probe_sql() -> str:
    """Build the schema readiness probe for columns required by calendar scoping."""
    required = ", ".join(
        f"('{table_name}', '{column_name}')"
        for table_name, column_name in REQUIRED_POSTGRES_COLUMNS
    )
    return (
        "SELECT required.table_name, required.column_name "
        f"FROM (VALUES {required}) AS required(table_name, column_name) "
        "WHERE NOT EXISTS ("
        "SELECT 1 FROM information_schema.columns AS actual "
        "WHERE actual.table_schema = 'public' "
        "AND actual.table_name = required.table_name "
        "AND actual.column_name = required.column_name)"
    )

# The isolated developer Conda environment can lag the pinned production
# requirements. Keep the legacy API importable there, but never mount an
# unimplemented SDK endpoint; the backend image installs MCP v2 from the pin.
try:
    from app.services.mcp_v2_server import authenticated_mcp_v2_app, mcp_server
except RuntimeError as exc:
    if "official MCP SDK v2 is required" not in str(exc):
        raise
    logger.warning("Official MCP v2 transport unavailable in this environment.")
    authenticated_mcp_v2_app = None
    mcp_server = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing Timetable Backend Service (v%s)...", settings.VERSION)
    await ensure_database()

    if engine.dialect.name == "postgresql":
        async with engine.connect() as conn:
            try:
                res = await conn.execute(
                    text(_required_schema_table_probe_sql())
                )
                row = res.mappings().first()
                missing = _missing_required_schema_tables(row)
                missing_columns = (
                    await conn.execute(text(_required_schema_column_probe_sql()))
                ).all()
            except Exception as exc:
                logger.exception("[Startup Schema Parity] Could not verify the required database schema.")
                raise RuntimeError(
                    "Could not verify database schema parity; refusing to start the API."
                ) from exc

            if missing:
                logger.error(
                    "[Startup Schema Parity] Missing required migrated tables %s; run `alembic -c /app/alembic.ini upgrade head`.",
                    missing,
                )
                raise RuntimeError(
                    "Database schema is behind the backend; apply Alembic migrations before starting the API."
                )
            if missing_columns:
                missing = [f"{table}.{column}" for table, column in missing_columns]
                logger.error(
                    "[Startup Schema Parity] Missing required migrated columns %s; run `alembic -c /app/alembic.ini upgrade head`.",
                    missing,
                )
                raise RuntimeError(
                    "Database schema is behind the backend; apply Alembic migrations before starting the API."
                )

    # PostgreSQL production data is populated through reviewed migrations and
    # explicit import/bootstrap workflows, never by a tenantless startup seed.
    # Keep SQLite development/test bootstrap behavior for local workflows.
    if engine.dialect.name == "sqlite":
        async with AsyncSessionLocal() as db:
            try:
                db.info["institution_id"] = 1
                await SeedService.auto_seed_if_empty(db)
                from app.services.constraint_service import ConstraintService
                await ConstraintService.seed_baseline_constraints(db)
                logger.info("Development database seed and constraint context verification completed.")
            except Exception as e:
                logger.exception("[Lifespan Seed Error] Development database verification encountered error: %s", e)

    # Mounted ASGI apps do not receive their own lifespan events. Start the
    # official MCP SDK session manager under this host lifespan exactly once.
    if mcp_server is not None:
        async with mcp_server.session_manager.run():
            yield
    else:
        yield
    logger.info("Gracefully shutting down VFSTR ACSE Timetable Backend Service.")


from app.core.exceptions import DomainException, rfc7807_domain_exception_handler
from fastapi.responses import JSONResponse

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description=(
        "Configurable multi-institution SaaS timetable scheduling API "
        "(FastAPI, PostgreSQL RLS, Redis session revocation, Celery workers, OR-Tools CP-SAT)."
    ),
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    servers=[{"url": "/", "description": "Current deployment origin"}],
    default_response_class=JSONResponse,
    lifespan=lifespan,
)


def _custom_openapi():
    """Enrich OpenAPI metadata and document router-level auth without changing runtime auth."""
    if app.openapi_schema:
        return app.openapi_schema
    from fastapi.openapi.utils import get_openapi

    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
        servers=app.servers,
    )
    components = schema.setdefault("components", {})
    security_schemes = components.setdefault("securitySchemes", {})
    security_schemes.setdefault(
        "OAuth2PasswordBearer",
        {
            "type": "oauth2",
            "flows": {
                "password": {
                    "tokenUrl": f"{settings.API_V1_STR}/auth/token",
                    "scopes": {},
                }
            },
        },
    )

    public_exact_paths = {
        "/health",
        f"{settings.API_V1_STR}/health",
        "/ready",
        "/ready/jobs",
        f"{settings.API_V1_STR}/auth/login",
        f"{settings.API_V1_STR}/auth/token",
        f"{settings.API_V1_STR}/substitute/webhook",
        f"{settings.API_V1_STR}/substitute/confirm-whatsapp",
        f"{settings.API_V1_STR}/agent/substitute/webhook",
        f"{settings.API_V1_STR}/agent/substitute/confirm-whatsapp",
    }
    signed_prefixes = (f"{settings.API_V1_STR}/calendar/signed/",)
    http_methods = {"get", "post", "put", "patch", "delete", "head", "options"}
    discovered_tags: set[str] = set()

    for path_key, path_item in schema.get("paths", {}).items():
        if not isinstance(path_item, dict):
            continue
        is_public = path_key in public_exact_paths or path_key.startswith(signed_prefixes)
        for method, operation in path_item.items():
            if method.lower() not in http_methods or not isinstance(operation, dict):
                continue
            for tag in operation.get("tags") or ():
                if isinstance(tag, str) and tag.strip():
                    discovered_tags.add(tag)
            if "security" not in operation:
                operation["security"] = [] if is_public else [{"OAuth2PasswordBearer": []}]
            if not str(operation.get("description") or "").strip():
                op_summary = str(operation.get("summary") or "").strip()
                tag_label = ", ".join(t for t in (operation.get("tags") or ()) if isinstance(t, str))
                if op_summary:
                    operation["description"] = f"{op_summary} ({tag_label})." if tag_label else f"{op_summary}."
                else:
                    operation["description"] = f"{method.upper()} {path_key}."
            responses = operation.setdefault("responses", {})
            has_4xx = any(str(code).startswith("4") for code in responses)
            if not has_4xx:
                if operation.get("security"):
                    responses["401"] = {"description": "Authentication required."}
                elif operation.get("parameters") or operation.get("requestBody"):
                    responses["422"] = {"description": "Validation Error."}

    if discovered_tags:
        existing_tags = {
            t.get("name") for t in schema.get("tags", []) if isinstance(t, dict)
        }
        tags_list = list(schema.get("tags", []))
        for tag in sorted(discovered_tags):
            if tag not in existing_tags:
                tags_list.append({"name": tag, "description": f"{tag} API operations."})
        schema["tags"] = tags_list

    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = _custom_openapi  # type: ignore[method-assign]

app.add_exception_handler(DomainException, rfc7807_domain_exception_handler)

from app.core.rate_limit import SolverRateLimiterMiddleware, AuthRateLimiterMiddleware
from app.core.security_headers import SecurityHeadersMiddleware
from app.core.analytics_request_metrics import AnalyticsRequestMetricsMiddleware

# Direct request, response, and error logging to log files
app.add_middleware(RequestAndErrorLoggingMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(AnalyticsRequestMetricsMiddleware)

# CORS configuration with explicit origins, methods, and headers when allow_credentials=True
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Accept",
        "Origin",
        "X-Requested-With",
        "X-CSRF-Token",
        "X-Institution-Id",
        "X-Request-ID",
        "X-Idempotency-Key",
    ],
)

# Protect solver endpoints from concurrent execution flooding (RFC 6585)
app.add_middleware(SolverRateLimiterMiddleware, max_requests=10, window_seconds=60)

# Protect authentication endpoints from credential brute-force and stuffing attacks (RFC 6585)
app.add_middleware(AuthRateLimiterMiddleware, max_requests=20, window_seconds=60)

# Configuration-driven Host header validation (fails closed in production when unset/wildcard)
import os as _os
_env_name = (_os.getenv("ENVIRONMENT") or "").strip().lower()
_trusted_hosts = [h.strip() for h in (settings.TRUSTED_HOSTS or "").split(",") if h.strip()]
if _env_name == "production" and (not _trusted_hosts or "*" in _trusted_hosts):
    raise RuntimeError("ENVIRONMENT=production requires explicit TRUSTED_HOSTS without wildcard '*'.")
if _trusted_hosts and "*" not in _trusted_hosts:
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_trusted_hosts)


@app.get("/health", tags=["Health"])
@app.get(f"{settings.API_V1_STR}/health", tags=["Health"])
async def health_check():
    """Liveness check: reports whether the API process is responding."""
    laya_module = sys.modules.get("app.services.laya_service")
    laya_engine = getattr(laya_module, "laya_engine", None) if laya_module else None
    decision_engine = (
        laya_engine.runtime_status if laya_engine is not None else {"status": "not_initialized"}
    )

    return {
        "status": "ok",
        "project": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "decision_engine": decision_engine,
    }


@app.get("/ready", tags=["Health"])
async def readiness_check():
    """Readiness check: verifies the API's database, schema parity, and Redis dependencies."""
    from redis.asyncio import Redis

    dependencies = {"database": "unavailable", "redis": "unavailable"}
    if engine.dialect.name == "postgresql":
        dependencies["schema"] = "unavailable"

    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            dependencies["database"] = "ready"
            if engine.dialect.name == "postgresql":
                res = await conn.execute(
                    text(_required_schema_table_probe_sql())
                )
                row = res.mappings().first()
                if not _missing_required_schema_tables(row):
                    dependencies["schema"] = "ready"
    except Exception as exc:
        logger.warning("Readiness check: database unavailable (%s)", type(exc).__name__)

    redis_client = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
    try:
        await redis_client.ping()
        dependencies["redis"] = "ready"
    except Exception as exc:
        logger.warning("Readiness check: Redis unavailable (%s)", type(exc).__name__)
    finally:
        await redis_client.aclose()

    is_ready = all(state == "ready" for state in dependencies.values())
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={"status": "ready" if is_ready else "not_ready", "dependencies": dependencies},
        headers={} if is_ready else {"Retry-After": "3"},
    )


@app.get("/ready/jobs", tags=["Health"])
async def job_readiness_check():
    """Readiness check for endpoints that enqueue background jobs."""
    from app.core.celery_health import get_celery_worker_status

    worker = await get_celery_worker_status()
    is_ready = worker["status"] == "ready"
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={"status": "ready" if is_ready else "not_ready", "celery": worker},
        headers={} if is_ready else {"Retry-After": "3"},
    )


@app.exception_handler(IntegrityError)
async def database_integrity_error_handler(request: Request, exc: IntegrityError):
    """Return 409 Conflict on FK/unique/check constraint violations instead of unhandled 500."""
    orig = getattr(exc, "orig", None)
    cause = getattr(orig, "__cause__", None) if orig is not None else None
    code_name = type(cause or orig or exc).__name__
    logger.warning(
        "Database integrity conflict for %s %s (%s)",
        request.method,
        request.url.path,
        code_name,
    )
    return JSONResponse(
        status_code=409,
        content={"detail": "Operation conflicts with existing records or relational constraints."},
    )


@app.exception_handler(DBAPIError)
async def database_dbapi_data_error_handler(request: Request, exc: DBAPIError):
    """Catch asyncpg.DataError wrapped inside SQLAlchemy DBAPIError (e.g. int32 overflow)."""
    orig = getattr(exc, "orig", None)
    cause = getattr(orig, "__cause__", None) if orig is not None else None
    orig_name = type(orig).__name__ if orig is not None else ""
    cause_name = type(cause).__name__ if cause is not None else ""
    msg = str(orig or exc).lower()
    if (
        isinstance(exc, DataError)
        or orig_name in {"DataError", "CharacterNotInRepertoireError", "UntranslatableCharacterError"}
        or cause_name in {"DataError", "CharacterNotInRepertoireError", "UntranslatableCharacterError"}
        or "value out of int32 range" in msg
        or "invalid input for query argument" in msg
        or "invalid byte sequence" in msg
        or "null byte" in msg
        or "surrogates not allowed" in msg
        or "character with byte sequence" in msg
    ):
        logger.warning(
            "Invalid data value for %s %s (%s/%s/%s)",
            request.method,
            request.url.path,
            type(exc).__name__,
            orig_name,
            cause_name,
        )
        return JSONResponse(
            status_code=422,
            content={"detail": "Input value is out of range or contains invalid characters for the target field."},
        )
    raise exc


@app.exception_handler(UnicodeEncodeError)
async def unicode_encode_error_handler(request: Request, exc: UnicodeEncodeError):
    """Return 422 when a request supplies lone UTF-16 surrogates or unencodable characters."""
    logger.warning(
        "Invalid Unicode sequence for %s %s (%s)",
        request.method,
        request.url.path,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=422,
        content={"detail": "Input contains invalid Unicode characters."},
    )


@app.exception_handler(DataError)
async def database_data_error_handler(request: Request, exc: DataError):
    """Return 422 when a request supplies an out-of-range integer or malformed DB value."""
    logger.warning(
        "Invalid data value for %s %s (%s)",
        request.method,
        request.url.path,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=422,
        content={"detail": "Input value is out of range or invalid for the target field."},
    )


@app.exception_handler(OperationalError)
async def database_unavailable_handler(request: Request, exc: OperationalError):
    """Return a retryable service error when PostgreSQL is temporarily unreachable."""
    logger.warning(
        "Database unavailable for %s %s (%s)",
        request.method,
        request.url.path,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=503,
        content={"detail": "Database is temporarily unavailable. Please retry shortly."},
        headers={"Retry-After": "3"},
    )


@app.exception_handler(ConnectionError)
async def dependency_connection_unavailable_handler(request: Request, exc: ConnectionError):
    """Normalize raw driver-level connection refusals to a retryable 503."""
    logger.warning(
        "A service dependency refused %s %s (%s)",
        request.method,
        request.url.path,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=503,
        content={"detail": "A service dependency is temporarily unavailable. Please retry shortly."},
        headers={"Retry-After": "3"},
    )


app.include_router(api_v1_router, prefix=settings.API_V1_STR)

# This mounted ASGI application is outside FastAPI's dependency injection
# system, so its own wrapper authenticates each request and binds the verified
# tenant context before the SDK handles protocol traffic.
if authenticated_mcp_v2_app is not None:
    app.mount(f"{settings.API_V1_STR}/agent/mcp/v2", authenticated_mcp_v2_app)

# Global compatibility route aliases for legacy or frontend calls
@app.get(
    f"{settings.API_V1_STR}/versions",
    tags=["Timetable"],
    include_in_schema=False,
    dependencies=[Depends(establish_tenant_context)],
)
async def versions_alias(db=Depends(get_db)):
    from app.api.v1.timetable import list_timetable_versions
    return await list_timetable_versions(db=db)

