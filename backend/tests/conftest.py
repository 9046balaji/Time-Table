import sys
import os

# In Linux containers the app checkout is rooted at /app and /app/backend is
# a compatibility symlink. Do not add / as the repo root there: /app itself
# has an __init__.py and would shadow the actual /app/app package.
resolved_test_file = os.path.abspath(__file__)
if os.path.isdir("/app/tests") and resolved_test_file.startswith("/app/"):
    backend_path = repo_root = "/app"
else:
    backend_path = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    repo_root = os.path.abspath(os.path.join(backend_path, ".."))

for import_root in (repo_root, backend_path):
    while import_root in sys.path:
        sys.path.remove(import_root)
    sys.path.insert(0, import_root)

expected_app_init = os.path.abspath(os.path.join(backend_path, "app", "__init__.py"))
loaded_app_init = getattr(sys.modules.get("app"), "__file__", None)
if loaded_app_init and os.path.abspath(loaded_app_init) != expected_app_init:
    # Pytest/plugin startup can import the backend root package named `app`
    # from /app/__init__.py before this conftest runs. Drop that wrong package
    # so imports resolve to the application package at /app/app instead.
    for module_name in tuple(sys.modules):
        if module_name == "app" or module_name.startswith("app."):
            sys.modules.pop(module_name, None)

import pytest
import pytest_asyncio
from datetime import time
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from app.models.base import BaseModel
from app.models.institution import Institution
from main import app as fastapi_app
from app.core.database import establish_tenant_context, get_db
from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
from starlette.requests import HTTPConnection

from sqlalchemy.pool import StaticPool

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"

# Requested explicitly by persistence tests; never an autouse policy override.
pytest_plugins = ["wizard_persistence_support", "pytest_environment_router"]


def _reset_app_rate_limiters():
    """Reset process-local rate limiter state between independent API tests."""
    try:
        from app.api.v1.agent import _last_simulation_times, _in_progress_simulations
        _last_simulation_times.clear()
        _in_progress_simulations.clear()
    except Exception:
        pass
    # Some legacy modules use backend.main.app, others main.app. Reset each
    # already imported ASGI instance so adding tests cannot consume a sibling
    # test's rate-limit allowance. Do not import/start another app here.
    applications = [fastapi_app]
    legacy_app = getattr(sys.modules.get("backend.main"), "app", None)
    if legacy_app is not None and legacy_app is not fastapi_app:
        applications.append(legacy_app)
    for application in applications:
        layer = application.middleware_stack
        while layer is not None:
            if type(layer).__name__ in {"SolverRateLimiterMiddleware", "AuthRateLimiterMiddleware"}:
                reset_fn = getattr(layer, "reset", None)
                if callable(reset_fn):
                    reset_fn()
            layer = getattr(layer, "app", None)


@pytest.fixture(autouse=True)
def default_test_tenant_context():
    """Give legacy unit fixtures an explicit tenant; individual tests may override it."""
    token = set_current_institution_id(1)
    try:
        _reset_app_rate_limiters()
        yield
    finally:
        _reset_app_rate_limiters()
        reset_current_institution_id(token)


async def _seed_test_institution(engine):
    async with AsyncSession(engine, expire_on_commit=False) as session:
        session.add(Institution(
            id=1,
            name="VFSTR Test Institution",
            short_name="VFSTR",
            domain="vfstr.test",
            morning_start=time(8, 15),
        ))
        await session.commit()

@pytest_asyncio.fixture(scope="function")
async def shared_test_engine():
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(BaseModel.metadata.create_all)
    await _seed_test_institution(engine)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def async_test_engine(shared_test_engine):
    async with shared_test_engine.begin() as conn:
        await conn.run_sync(BaseModel.metadata.create_all)
    yield shared_test_engine
    async with shared_test_engine.begin() as conn:
        await conn.run_sync(BaseModel.metadata.drop_all)

@pytest_asyncio.fixture
async def async_db_session(async_test_engine) -> AsyncGenerator[AsyncSession, None]:
    async_session = async_sessionmaker(async_test_engine, expire_on_commit=False, class_=AsyncSession)
    async with async_session() as session:
        session.info["institution_id"] = 1
        yield session

@pytest_asyncio.fixture(autouse=True)
async def setup_test_db_overrides(request):
    """Automatically patch FastAPI database engine and get_db dependency override to use SQLite in-memory."""
    if request.node.get_closest_marker("no_db"):
        yield
        return

    import app.models  # Register all SQLAlchemy models on BaseModel.metadata
    import app.core.database as db_mod
    test_engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(test_engine, expire_on_commit=False, class_=AsyncSession)
    
    orig_engine = db_mod.engine
    orig_maker = db_mod._CURRENT_SESSION_MAKER
    orig_ensure = db_mod.ensure_database
    
    db_mod.engine = test_engine
    db_mod._CURRENT_SESSION_MAKER = session_factory

    async with test_engine.begin() as conn:
        await conn.run_sync(BaseModel.metadata.create_all)
    await _seed_test_institution(test_engine)

    async def _mock_get_db():
        async with session_factory() as session:
            session.info["institution_id"] = 1
            yield session

    async def _mock_ensure_db():
        async with test_engine.begin() as conn:
            await conn.run_sync(BaseModel.metadata.create_all)

    db_mod.ensure_database = _mock_ensure_db
    fastapi_app.dependency_overrides[get_db] = _mock_get_db
    async def _mock_establish_tenant_context(connection: HTTPConnection):
        token = set_current_institution_id(1)
        if connection.scope.get("type") == "websocket":
            connection.state.authenticated_user = {
                "sub": "admin@vfstr.test",
                "role": "ADMIN",
                "dept_id": 1,
                "institution_id": 1,
            }
            async def _mock_revalidate_auth():
                return connection.state.authenticated_user

            connection.state.revalidate_auth = _mock_revalidate_auth
        try:
            yield
        finally:
            reset_current_institution_id(token)

    fastapi_app.dependency_overrides[establish_tenant_context] = _mock_establish_tenant_context

    from app.core.auth import get_current_user
    def mock_auth():
        return {
            "sub": "admin@vfstr.ac.in",
            "role": "ADMIN",
            "dept_id": 1,
            "institution_id": 1,
        }
    fastapi_app.dependency_overrides[get_current_user] = mock_auth
    try:
        import backend.main as bm
        bm.app.dependency_overrides[get_current_user] = mock_auth
        bm.app.dependency_overrides[establish_tenant_context] = _mock_establish_tenant_context
    except Exception:
        pass

    try:
        from app.api.v1.agent import _last_simulation_times
    except ImportError:
        _last_simulation_times = None

    if _last_simulation_times is not None:
        _last_simulation_times.clear()

    yield

    try:
        from app.api.v1.agent import _last_simulation_times
    except ImportError:
        _last_simulation_times = None

    if _last_simulation_times is not None:
        _last_simulation_times.clear()

    fastapi_app.dependency_overrides.pop(get_db, None)
    fastapi_app.dependency_overrides.pop(get_current_user, None)
    fastapi_app.dependency_overrides.pop(establish_tenant_context, None)
    try:
        import backend.main as bm
        bm.app.dependency_overrides.pop(get_current_user, None)
        bm.app.dependency_overrides.pop(establish_tenant_context, None)
    except Exception:
        pass
    db_mod.engine = orig_engine
    db_mod._CURRENT_SESSION_MAKER = orig_maker
    db_mod.ensure_database = orig_ensure
    await test_engine.dispose()


def pytest_addoption(parser):
    parser.addoption("--fail-on-skip", action="store_true", default=False,
                     help="Fail the selected audit lane if any prerequisite or case is skipped")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    result = yield
    report = result.get_result()
    if report.skipped and item.config.getoption("--fail-on-skip"):
        report.outcome = "failed"
        report.longrepr = f"Required audit case skipped: {report.longrepr}"


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """
    Ensures that after all tests, teardowns, and report summaries have completed,
    the process exits cleanly without hanging on lingering background worker threads
    (e.g., HTTP connection pools, OR-Tools solver threads, async engines).
    """
    import os
    import sys
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(exitstatus)

