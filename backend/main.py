import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.database import engine, AsyncSessionLocal, ensure_database, get_db
from app.api.v1.router import api_v1_router
from app.services.seed_service import SeedService
from app.core.logging_config import setup_backend_logging, RequestAndErrorLoggingMiddleware

# Initialize enterprise file and console logging (new file created per startup)
setup_backend_logging()
logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing VFSTR ACSE Timetable Backend Service (v%s)...", settings.VERSION)
    await ensure_database()

    # Seed baseline database if empty
    async with AsyncSessionLocal() as db:
        try:
            await SeedService.auto_seed_if_empty(db)
            from app.services.constraint_service import ConstraintService
            await ConstraintService.seed_baseline_constraints(db)
            from app.services.constraint_context_service import ConstraintContextService
            await ConstraintContextService.refresh_if_needed(db, force=True)
            logger.info("Database baseline seed and constraint context verification completed.")
        except Exception as e:
            logger.exception("[Lifespan Seed Error] Database verification encountered error: %s", e)

    yield
    logger.info("Gracefully shutting down VFSTR ACSE Timetable Backend Service.")


from app.core.exceptions import DomainException, rfc7807_domain_exception_handler
try:
    import orjson
    from fastapi.responses import ORJSONResponse
    default_resp_class = ORJSONResponse
except Exception:
    from fastapi.responses import JSONResponse
    default_resp_class = JSONResponse

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    default_response_class=default_resp_class,
    lifespan=lifespan
)

app.add_exception_handler(DomainException, rfc7807_domain_exception_handler)

from app.core.rate_limit import SolverRateLimiterMiddleware

# Direct request, response, and error logging to log files
app.add_middleware(RequestAndErrorLoggingMiddleware)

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


@app.get("/health", tags=["Health"])
@app.get(f"{settings.API_V1_STR}/health", tags=["Health"])
async def health_check():
    return {
        "status": "ok",
        "project": settings.PROJECT_NAME,
        "version": settings.VERSION,
    }


app.include_router(api_v1_router, prefix=settings.API_V1_STR)

# Global compatibility route aliases for legacy or frontend calls
@app.get(f"{settings.API_V1_STR}/versions", tags=["Timetable"], include_in_schema=False)
async def versions_alias(db=Depends(get_db)):
    from app.api.v1.timetable import list_timetable_versions
    return await list_timetable_versions(db=db)

