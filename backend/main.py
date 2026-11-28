import logging
import sys
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from app.core.config import settings
from app.core.database import engine, AsyncSessionLocal, ensure_database, get_db
from app.api.v1.router import api_v1_router
from app.services.seed_service import SeedService
from app.core.logging_config import setup_backend_logging, RequestAndErrorLoggingMiddleware

# Initialize enterprise file and console logging (new file created per startup)
setup_backend_logging()
logger = logging.getLogger("app.main")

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
    logger.info("Initializing VFSTR ACSE Timetable Backend Service (v%s)...", settings.VERSION)
    await ensure_database()

    if engine.dialect.name == "postgresql":
        try:
            async with engine.connect() as conn:
                res = await conn.execute(
                    text(
                        "SELECT "
                        "to_regclass('public.substitute_offers') IS NOT NULL AS substitute_offers, "
                        "to_regclass('public.solve_jobs') IS NOT NULL AS solve_jobs, "
                        "to_regclass('public.academic_policy_versions') IS NOT NULL AS academic_policy_versions"
                    )
                )
                row = res.mappings().first()
                if row:
                    row_dict: dict = dict(row)  # cast RowMapping → plain dict for type checker
                    missing = [
                        table_name
                        for table_name in ("substitute_offers", "solve_jobs", "academic_policy_versions")
                        if not row_dict.get(table_name)
                    ]
                    if missing:
                        logger.error(
                            "[Startup Schema Parity] Missing required migrated tables %s; run `alembic -c /app/alembic.ini upgrade head`.",
                            missing,
                        )
        except Exception as exc:
            logger.warning("[Startup Schema Parity] Could not verify migrated tables (%s)", type(exc).__name__)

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
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    default_response_class=JSONResponse,
    lifespan=lifespan
)

app.add_exception_handler(DomainException, rfc7807_domain_exception_handler)

from app.core.rate_limit import SolverRateLimiterMiddleware, AuthRateLimiterMiddleware
from app.core.security_headers import SecurityHeadersMiddleware

# Direct request, response, and error logging to log files
app.add_middleware(RequestAndErrorLoggingMiddleware)
app.add_middleware(SecurityHeadersMiddleware)

# CORS configuration with explicit origins when allow_credentials=True
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Protect solver endpoints from concurrent execution flooding (RFC 6585)
app.add_middleware(SolverRateLimiterMiddleware, max_requests=10, window_seconds=60)

# Protect authentication endpoints from credential brute-force and stuffing attacks (RFC 6585)
app.add_middleware(AuthRateLimiterMiddleware, max_requests=20, window_seconds=60)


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
                    text(
                        "SELECT "
                        "to_regclass('public.substitute_offers') IS NOT NULL AS substitute_offers, "
                        "to_regclass('public.solve_jobs') IS NOT NULL AS solve_jobs, "
                        "to_regclass('public.academic_policy_versions') IS NOT NULL AS academic_policy_versions"
                    )
                )
                row = res.mappings().first()
                if row and all(dict(row).get(t) for t in ("substitute_offers", "solve_jobs", "academic_policy_versions")):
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
@app.get(f"{settings.API_V1_STR}/versions", tags=["Timetable"], include_in_schema=False)
async def versions_alias(db=Depends(get_db)):
    from app.api.v1.timetable import list_timetable_versions
    return await list_timetable_versions(db=db)

