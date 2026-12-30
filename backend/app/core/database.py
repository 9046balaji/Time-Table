import asyncio
import logging
import os
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base, Session as SyncSession
from app.core.config import settings

logger = logging.getLogger(__name__)

connect_args = {}
is_pgbouncer = False
if "asyncpg" in settings.DATABASE_URL:
    is_pgbouncer = (
        "6432" in settings.DATABASE_URL
        or "pgbouncer" in settings.DATABASE_URL.lower()
        or os.getenv("PGBOUNCER_MODE", "").strip().lower() in {"1", "true", "yes"}
    )
    # Default asyncpg statement_cache_size to 0 so PgBouncer / pooled proxies
    # on any port or dynamic schema tests never hit InvalidSQLStatementNameError.
    raw_cache_env = os.getenv("ASYNCPG_STATEMENT_CACHE_SIZE")
    if is_pgbouncer:
        stmt_cache = 0
    elif raw_cache_env is not None and raw_cache_env.isdigit():
        stmt_cache = int(raw_cache_env)
    else:
        stmt_cache = 0
    connect_args = {
        "statement_cache_size": stmt_cache,
        "prepared_statement_cache_size": stmt_cache,
        "command_timeout": 30,
    }


from contextlib import asynccontextmanager
from typing import Any, Dict
from fastapi import Depends, HTTPException, WebSocketException, status
from starlette.requests import HTTPConnection
from app.core.auth import (
    consume_websocket_ticket,
    get_current_user,
    revalidate_identity_membership,
    validate_access_token,
)
from app.core.auth_database import get_auth_db
from app.core.tenant_context import (
    current_institution_id,
    reset_current_institution_id,
    set_current_institution_id,
)

engine_kwargs: Dict[str, Any] = {
    "echo": False,
    "future": True,
}

if "sqlite" in settings.DATABASE_URL:
    from sqlalchemy.pool import StaticPool
    connect_args = {"check_same_thread": False}
    engine_kwargs.update({
        "connect_args": connect_args,
        "poolclass": StaticPool,
    })
elif "asyncpg" in settings.DATABASE_URL and is_pgbouncer:
    from sqlalchemy.pool import NullPool
    # PgBouncer transaction pooling owns connection multiplexing; disable
    # SQLAlchemy's client-side pool to avoid double-pooling starvation.
    engine_kwargs.update({
        "poolclass": NullPool,
        "connect_args": connect_args,
    })
else:
    engine_kwargs.update({
        "pool_pre_ping": True,
        "pool_size": settings.DB_POOL_SIZE,
        "max_overflow": settings.DB_MAX_OVERFLOW,
        "pool_timeout": settings.DB_POOL_TIMEOUT,
        "pool_recycle": settings.DB_POOL_RECYCLE,
        "connect_args": connect_args,
    })

engine = create_async_engine(settings.DATABASE_URL, **engine_kwargs)

_default_sessionmaker = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)
from typing import Any, Optional
_CURRENT_SESSION_MAKER = _default_sessionmaker
_PLATFORM_ADMIN_ENGINE: Optional[Any] = None
_PLATFORM_ADMIN_SESSION_MAKER: Optional[Any] = None


def _get_platform_admin_session_maker():
    """Return dedicated session maker for PLATFORM_ADMIN_DATABASE_URL if configured."""
    global _PLATFORM_ADMIN_ENGINE, _PLATFORM_ADMIN_SESSION_MAKER
    admin_url = getattr(settings, "PLATFORM_ADMIN_DATABASE_URL", None)
    if not admin_url:
        return None
    if _PLATFORM_ADMIN_SESSION_MAKER is None:
        from sqlalchemy.ext.asyncio import AsyncSession as _AsyncSession, async_sessionmaker as _asm, create_async_engine as _cae
        if admin_url.startswith("sqlite"):
            _PLATFORM_ADMIN_ENGINE = _cae(admin_url, future=True)
        else:
            _PLATFORM_ADMIN_ENGINE = _cae(
                admin_url,
                future=True,
                pool_size=2,
                max_overflow=2,
                pool_timeout=15,
                pool_recycle=1800,
                pool_pre_ping=True,
            )
        _PLATFORM_ADMIN_SESSION_MAKER = _asm(_PLATFORM_ADMIN_ENGINE, class_=_AsyncSession, expire_on_commit=False)
    return _PLATFORM_ADMIN_SESSION_MAKER


@asynccontextmanager
async def metadata_writer_session(db: AsyncSession):
    """Use a distinct PostgreSQL login only after checking API role and tenant."""
    if db.get_bind().dialect.name != "postgresql":
        yield db
        return
    from fastapi import HTTPException
    from sqlalchemy.pool import NullPool

    url = settings.METADATA_DATABASE_URL
    if not url or not url.startswith("postgresql+asyncpg://") or url == settings.DATABASE_URL:
        raise HTTPException(status_code=503, detail="Institution metadata writer unavailable.")
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as writer:
            allowed = await writer.scalar(text("""
                SELECT pg_has_role(session_user, 'timetable_metadata_writer', 'USAGE')
                   AND NOT pg_has_role(session_user, 'timetable_app', 'MEMBER')
                   AND NOT pg_has_role(session_user, 'timetable_platform_admin', 'MEMBER')
                   AND NOT has_any_column_privilege(session_user, 'public.institutions', 'UPDATE')
            """))
            if not allowed:
                raise HTTPException(status_code=503, detail="Invalid institution metadata writer.")
            yield writer
    finally:
        await engine.dispose()


@asynccontextmanager
async def platform_admin_session(fallback_db: Optional[AsyncSession] = None):
    """Yield an async session connected with PLATFORM_ADMIN_DATABASE_URL when set.

    When PLATFORM_ADMIN_DATABASE_URL is configured, connections authenticate as a
    separate DB role granted `timetable_platform_admin`. When unset, yields
    ``fallback_db`` (if supplied) or a regular session so PostgreSQL itself still
    enforces 42501 unless the role legitimately holds `timetable_platform_admin`.
    """
    maker = _get_platform_admin_session_maker()
    if maker is None:
        if fallback_db is not None:
            yield fallback_db
            return
        async with _default_sessionmaker() as sess:
            yield sess
        return
    async with maker() as sess:
        yield sess


@event.listens_for(SyncSession, "before_flush")
def _scope_new_rows_to_institution(session: SyncSession, _flush_context, _instances) -> None:
    """Apply the request's verified tenant to every new tenant-scoped ORM row."""
    institution_id = session.info.get("institution_id")
    if institution_id is None:
        institution_id = current_institution_id()
    for instance in session.new:
        if hasattr(type(instance), "institution_id"):
            existing_id = getattr(instance, "institution_id", None)
            if institution_id is None:
                if type(existing_id) is int and existing_id >= 1:
                    continue
                raise RuntimeError("Tenant-scoped writes require an authenticated institution context")
            if type(institution_id) is not int or institution_id < 1:
                raise RuntimeError("Tenant-scoped writes require a valid authenticated institution context")
            if existing_id is not None and existing_id != institution_id:
                raise ValueError("New row institution_id does not match the authenticated tenant")
            instance.institution_id = institution_id


@event.listens_for(SyncSession, "after_begin")
def _set_transaction_tenant(session: SyncSession, _transaction, connection) -> None:
    """Reapply the verified tenant on every transaction, including after commits."""
    institution_id = session.info.get("institution_id")
    if institution_id is None:
        institution_id = current_institution_id()
    if institution_id is not None and (type(institution_id) is not int or institution_id < 1):
        raise RuntimeError("Database transactions require a valid authenticated institution context")
    if institution_id is not None and connection.dialect.name == "postgresql":
        connection.execute(
            text("SELECT set_config('app.current_institution_id', :tenant_id, true)"),
            {"tenant_id": str(institution_id)},
        )

class _SessionLocalProxy:
    def __call__(self, *args, **kwargs):
        session = _CURRENT_SESSION_MAKER(*args, **kwargs)
        institution_id = current_institution_id()
        if institution_id is not None:
            session.info["institution_id"] = institution_id
        return session
    def __getattr__(self, name):
        return getattr(_CURRENT_SESSION_MAKER, name)

AsyncSessionLocal = _SessionLocalProxy()
async_session_factory = _SessionLocalProxy()

Base = declarative_base()


async def ensure_database() -> None:
    """Create all table definitions registered in the app metadata.

    This guard prevents requests from failing when the app is being exercised via
    ASGITransport or any startup path that does not trigger the FastAPI lifespan
    hook.
    """
    import app.models  # noqa: F401  # ensure all metadata is imported before create_all

    # PostgreSQL production schemas are changed only through reviewed Alembic
    # migrations. Runtime DDL through the application role would both bypass
    # migration review and require unsafe schema-owner privileges.
    if engine.dialect.name == "postgresql":
        return

    try:
        async with engine.connect() as conn:
            if conn.dialect.name == "postgresql":
                from sqlalchemy import text
                import asyncio
                
                # Acquire advisory lock non-blockingly to prevent query cancellation timeouts under PgBouncer
                acquired = False
                for _ in range(20):
                    try:
                        res = await conn.execute(text("SELECT pg_try_advisory_lock(84729103);"))
                        row = res.fetchone()
                        if row and row[0]:
                            acquired = True
                            break
                    except Exception:
                        pass
                    await asyncio.sleep(0.5)

                if not acquired:
                    return

                try:
                    await conn.run_sync(Base.metadata.create_all)
                    await conn.commit()
                    await conn.execute(text("SET LOCAL lock_timeout = '5s';"))
                    
                    async def add_col_if_missing(table_name: str, col_name: str, col_def: str):
                        res = await conn.execute(
                            text("SELECT 1 FROM information_schema.columns WHERE table_name=:tbl AND column_name=:col"),
                            {"tbl": table_name, "col": col_name}
                        )
                        if not res.fetchone():
                            await conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def};"))  # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text -- internal helper called only with static literal identifiers
                            await conn.commit()

                    await add_col_if_missing("agent_sessions", "iteration", "INTEGER DEFAULT 1 NOT NULL")
                    await add_col_if_missing("agent_sessions", "total_iterations", "INTEGER DEFAULT 1 NOT NULL")
                    await add_col_if_missing("agent_sessions", "approval_required", "BOOLEAN DEFAULT FALSE NOT NULL")
                    await add_col_if_missing("agent_sessions", "approval_status", "VARCHAR(30) DEFAULT 'none' NOT NULL")
                    await add_col_if_missing("agent_sessions", "completed_actions", "JSON DEFAULT '[]'::json NOT NULL")
                    await add_col_if_missing("agent_sessions", "failed_actions", "JSON DEFAULT '[]'::json NOT NULL")
                    await add_col_if_missing("agent_sessions", "session_timeout_at", "TIMESTAMP WITHOUT TIME ZONE")
                    await add_col_if_missing("faculty", "cadre", "VARCHAR(60)")
                    await add_col_if_missing("faculty", "admin_role", "VARCHAR(60)")
                    await add_col_if_missing("faculty", "relief_hours", "INTEGER DEFAULT 0 NOT NULL")
                    await add_col_if_missing("faculty", "max_daily_classes", "INTEGER DEFAULT 5 NOT NULL")
                    await add_col_if_missing("faculty", "phone", "VARCHAR(30) DEFAULT 'N/A'")
                    await add_col_if_missing("faculty", "email", "VARCHAR(100)")
                    await add_col_if_missing("timetable_entries", "version_token", "INTEGER DEFAULT 1 NOT NULL")
                    await add_col_if_missing("sections", "whatsapp_chat_id", "VARCHAR(64)")
                    await add_col_if_missing("sections", "anchor_room_id", "INTEGER")
                    await add_col_if_missing("sections", "anchor_room_code", "VARCHAR(20)")
                    await add_col_if_missing("rooms", "aliases", "JSON")
                    await add_col_if_missing("subjects", "title_aliases", "JSON")
                    await add_col_if_missing("constraint_definitions", "category", "VARCHAR(50) DEFAULT 'GENERAL' NOT NULL")
                    await add_col_if_missing("constraint_definitions", "weight", "INTEGER DEFAULT 1000 NOT NULL")
                    await add_col_if_missing("constraint_definitions", "default_weight", "INTEGER DEFAULT 1000 NOT NULL")
                    await add_col_if_missing("constraint_definitions", "is_active", "BOOLEAN DEFAULT TRUE NOT NULL")
                    await add_col_if_missing("constraint_definitions", "is_locked", "BOOLEAN DEFAULT TRUE NOT NULL")
                    await add_col_if_missing("constraint_definitions", "is_custom", "BOOLEAN DEFAULT FALSE NOT NULL")
                    await add_col_if_missing("constraint_definitions", "parameters", "TEXT")
                    await add_col_if_missing("solver_runs", "celery_job_id", "VARCHAR(36)")
                    await add_col_if_missing("solver_runs", "result_json", "JSON")
                    await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS idx_solver_runs_celery_job_id ON solver_runs (institution_id, celery_job_id);"))

                    # Ensure sections.label is wide enough (VARCHAR(50)) to prevent overflow
                    try:
                        await conn.execute(text("ALTER TABLE sections ALTER COLUMN label TYPE VARCHAR(50);"))
                        await conn.commit()
                    except Exception:
                        pass

                    # Ensure section_subjects has ON DELETE CASCADE on section_id
                    try:
                        await conn.execute(text("""
                            DO $$
                            BEGIN
                                IF EXISTS (
                                    SELECT 1 FROM information_schema.table_constraints 
                                    WHERE constraint_name = 'section_subjects_section_id_fkey'
                                ) THEN
                                    ALTER TABLE section_subjects DROP CONSTRAINT section_subjects_section_id_fkey;
                                    ALTER TABLE section_subjects ADD CONSTRAINT section_subjects_section_id_fkey 
                                        FOREIGN KEY (section_id) REFERENCES sections(id) ON DELETE CASCADE;
                                END IF;
                            END $$;
                        """))
                        await conn.commit()
                    except Exception:
                        pass

                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_entries_room_slot ON timetable_entries (timetable_version_id, room_id, time_slot_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_entries_version ON timetable_entries (timetable_version_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_entries_time_slot ON timetable_entries (time_slot_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_entries_subject ON timetable_entries (subject_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_entries_covering ON timetable_entries (timetable_version_id, section_id, time_slot_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_entries_room_version ON timetable_entries (room_id, timetable_version_id, time_slot_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_entries_version_section ON timetable_entries (timetable_version_id, section_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_entries_section_id ON timetable_entries (section_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_section_subjects_subject_id ON section_subjects (subject_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_section_subjects_lec_fac ON section_subjects (lecture_faculty_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_section_subjects_tut_fac ON section_subjects (tutorial_faculty_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_section_subjects_lab_fac ON section_subjects (lab_lead_faculty_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_clash_reports_room_id ON clash_reports (room_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_clash_reports_sec_a ON clash_reports (section_a_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_clash_reports_sec_b ON clash_reports (section_b_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_versions_academic_year ON timetable_versions (academic_year_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_versions_solver_run ON timetable_versions (solver_run_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_sections_academic_year ON sections (academic_year_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_faculty_dept_id ON faculty (dept_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_rooms_dept_id ON rooms (dept_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_subjects_dept_id ON subjects (dept_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_branches_dept_id ON branches (dept_id);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_solver_runs_status_id ON solver_runs (status, id DESC);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_clash_reports_version_type ON clash_reports (timetable_version_id, clash_type);"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_versions_active ON timetable_versions (is_current, id DESC);"))
                    await conn.commit()

                    try:
                        await conn.execute(text("ALTER TABLE timetable_entries ALTER COLUMN faculty_ids TYPE jsonb USING faculty_ids::jsonb;"))
                        await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tt_entries_faculty_ids_gin ON timetable_entries USING GIN (faculty_ids jsonb_path_ops);"))
                        await conn.commit()
                    except Exception:
                        pass
                    try:
                        await conn.execute(text("ALTER TABLE agent_events ALTER COLUMN affected_sections TYPE jsonb USING affected_sections::jsonb;"))
                        await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_agent_events_affected_sections_gin ON agent_events USING GIN (affected_sections jsonb_path_ops);"))
                        await conn.commit()
                    except Exception:
                        pass
                finally:
                    if acquired:
                        try:
                            await conn.execute(text("SELECT pg_advisory_unlock(84729103);"))
                            await conn.commit()
                        except Exception:
                            pass
            else:
                await conn.run_sync(Base.metadata.create_all)
                if conn.dialect.name == "sqlite":
                    columns = {row[1] for row in (await conn.exec_driver_sql("PRAGMA table_info(solver_runs)")).all()}
                    if "celery_job_id" not in columns:
                        await conn.exec_driver_sql("ALTER TABLE solver_runs ADD COLUMN celery_job_id VARCHAR(36)")
                    if "result_json" not in columns:
                        await conn.exec_driver_sql("ALTER TABLE solver_runs ADD COLUMN result_json JSON")
                    await conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS idx_solver_runs_celery_job_id ON solver_runs (institution_id, celery_job_id)")
                await conn.commit()
    except Exception:
        logger.exception("Database bootstrap failed; refusing to continue with an unverified schema")
        raise


@asynccontextmanager
async def tenant_session(institution_id: int):
    """
    Async database session context manager with transaction-local tenant context.
    Strictly isolated: uses set_config(..., true) so configuration reverts automatically
    on commit, rollback, or exception, preventing any connection-pool crosstalk.
    """
    token = set_current_institution_id(institution_id)
    try:
        async with AsyncSessionLocal() as session:
            session.info["institution_id"] = institution_id
            try:
                yield session
            except Exception:
                await session.rollback()
                raise
    finally:
        reset_current_institution_id(token)


async def get_webhook_db():
    """Create a database session for external signature-verified webhooks (e.g. WAHA)."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def authenticated_connection_user(connection: HTTPConnection, auth_db=None) -> Dict[str, Any]:
    """Validate a bearer token, WebSocket subprotocol, or single-use ws_ticket."""
    authorization = connection.headers.get("authorization", "")
    token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    if connection.scope.get("type") == "websocket":
        existing_ticket_identity = getattr(getattr(connection, "state", None), "_ws_ticket_identity", None)
        if isinstance(existing_ticket_identity, dict):
            if auth_db is not None:
                return await revalidate_identity_membership(existing_ticket_identity, auth_db)
            async with AsyncSessionLocal() as session:
                return await revalidate_identity_membership(existing_ticket_identity, session)

        query_params = getattr(connection, "query_params", {}) or {}
        ws_ticket = query_params.get("ws_ticket")
        if isinstance(ws_ticket, str) and ws_ticket.strip():
            if auth_db is not None:
                user = await consume_websocket_ticket(ws_ticket.strip(), auth_db)
            else:
                async with AsyncSessionLocal() as session:
                    user = await consume_websocket_ticket(ws_ticket.strip(), session)
            connection.state._ws_ticket_identity = user
            return user

        protocols = [
            value.strip()
            for value in (connection.headers.get("sec-websocket-protocol") or "").split(",")
            if value.strip()
        ]
        token = protocols[1] if len(protocols) == 2 and protocols[0] == "vfstr-auth" else ""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid bearer token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if auth_db is not None:
        return await validate_access_token(token, auth_db)
    async with AsyncSessionLocal() as session:
        return await validate_access_token(token, session)


async def revalidate_websocket_auth(connection: HTTPConnection) -> Dict[str, Any]:
    """Recheck shared revocation state and current membership for an open socket."""
    current_user = await authenticated_connection_user(connection)
    connection.state.authenticated_user = current_user
    return current_user


async def ensure_websocket_auth(connection: Any) -> Dict[str, Any]:
    """Fail closed and close an open socket before it sends protected data."""
    try:
        callback = getattr(connection.state, "revalidate_auth", None)
        if not callable(callback):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="WebSocket authentication context is unavailable",
            )
        return await callback()
    except HTTPException as exc:
        close_code = 4401 if exc.status_code in (401, 403) else 1011
        close_fn = getattr(connection, "close", None)
        if callable(close_fn):
            try:
                await close_fn(
                    code=close_code,
                    reason="Authentication expired" if close_code == 4401 else "Authentication unavailable",
                )
            except Exception:
                pass
        raise


async def _watch_websocket_auth(connection: Any) -> None:
    """Close idle sockets after membership or shared revocation state changes."""
    from starlette.websockets import WebSocketState

    while getattr(connection, "client_state", None) != WebSocketState.DISCONNECTED:
        await asyncio.sleep(15)
        try:
            await ensure_websocket_auth(connection)
        except HTTPException:
            return


async def _call_websocket_auth_callback(connection: Any) -> Dict[str, Any]:
    return await revalidate_websocket_auth(connection)


async def establish_tenant_context(connection: HTTPConnection, auth_db=Depends(get_auth_db)):
    """Bind verified HTTP/WebSocket membership to nested database sessions."""
    path = getattr(connection, "url", None) and connection.url.path or ""
    if path.endswith("/substitute/webhook") or path.endswith("/substitute/confirm-whatsapp"):
        yield
        return

    from starlette.websockets import WebSocket

    if isinstance(connection, WebSocket):
        try:
            current_user = await authenticated_connection_user(connection, auth_db)
        except HTTPException as exc:
            # Raising before yielding prevents FastAPI from entering the
            # endpoint after rejecting the unauthenticated WebSocket.
            raise WebSocketException(code=4401, reason="Authentication required") from exc

        institution_id = current_user.get("institution_id")
        if type(institution_id) is not int or institution_id < 1:
            raise WebSocketException(code=4401, reason="Institution membership required")

        connection.state.authenticated_user = current_user
        connection.state.revalidate_auth = lambda: _call_websocket_auth_callback(connection)

        token = set_current_institution_id(institution_id)
        auth_watch = asyncio.create_task(_watch_websocket_auth(connection))
        try:
            yield
        finally:
            auth_watch.cancel()
            await asyncio.gather(auth_watch, return_exceptions=True)
            reset_current_institution_id(token)
        return

    current_user = await authenticated_connection_user(connection, auth_db)
    institution_id = current_user["institution_id"]
    token = set_current_institution_id(institution_id)
    try:
        yield
    finally:
        reset_current_institution_id(token)


async def get_db(current_user: Dict[str, Any] = Depends(get_current_user)):
    """
    FastAPI dependency yielding a tenant-aware async database session.
    Uses only an institution claim issued after successful membership lookup;
    request headers and unauthenticated defaults never select a tenant.
    """
    institution_id = current_user["institution_id"]
    token = set_current_institution_id(institution_id)
    try:
        async with AsyncSessionLocal() as session:
            session.info["institution_id"] = institution_id
            try:
                yield session
            except Exception:
                await session.rollback()
                raise
    finally:
        reset_current_institution_id(token)


