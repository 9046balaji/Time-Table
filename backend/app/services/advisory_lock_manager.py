"""
PostgreSQL Advisory Lock Manager for Distributed Multi-Agent Coordination.
Eliminates row-level contention by locking high-level academic entities (sections, rooms, faculty)
directly in PostgreSQL shared memory via pg_advisory_xact_lock.
Provides seamless fallback/pass-through on SQLite for local testing.
"""

from contextlib import asynccontextmanager
import hashlib
import logging
import re
from typing import AsyncGenerator, Optional
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant_context import current_institution_id

logger = logging.getLogger(__name__)


class RetryableVersionLockTimeout(RuntimeError):
    """A bounded PostgreSQL statement timeout while waiting for an advisory lock."""


def _exception_has_sqlstate(exc: BaseException, codes: set[str]) -> bool:
    pending = [exc]
    seen: set[int] = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if any(getattr(current, name, None) in codes for name in ("sqlstate", "pgcode")):
            return True
        pending.extend(
            child for child in (
                getattr(current, "orig", None),
                getattr(current, "__cause__", None),
                getattr(current, "__context__", None),
            ) if child is not None
        )
    return False


class AdvisoryLockManager:
    @staticmethod
    def _get_dialect_name(db: AsyncSession) -> str:
        """Safely extract the dialect name from an AsyncSession or mock."""
        bind = getattr(db, "bind", None)
        if bind is None and hasattr(db, "get_bind"):
            try:
                bind = db.get_bind()
            except Exception:
                bind = None
        if bind is not None and hasattr(bind, "dialect") and bind.dialect is not None:
            return getattr(bind.dialect, "name", "")
        return ""

    @staticmethod
    def _resolve_institution_id(db: Optional[AsyncSession], institution_id: Optional[int] = None) -> Optional[int]:
        if type(institution_id) is int and institution_id > 0:
            return institution_id
        if db is not None:
            db_info = getattr(db, "info", None)
            if isinstance(db_info, dict):
                cand = db_info.get("institution_id")
                if type(cand) is int and cand > 0:
                    return cand
        ctx_id = current_institution_id()
        if type(ctx_id) is int and ctx_id > 0:
            return ctx_id
        return None

    @staticmethod
    def _compute_lock_key(namespace: str, identifier: str, institution_id: Optional[int] = None) -> int:
        """Generates a stable non-negative 63-bit integer hash for pg_advisory_xact_lock."""
        norm_id = re.sub(r"\s+", " ", str(identifier).strip().upper())
        ns = str(namespace).strip().lower()
        if type(institution_id) is int and institution_id > 0:
            composite = f"inst:{institution_id}:{ns}:{norm_id}"
        else:
            composite = f"{ns}:{norm_id}"
        digest = hashlib.sha256(composite.encode("utf-8")).digest()[:8]
        # Non-negative 63-bit integer fits PostgreSQL signed bigint cleanly without 32-bit birthday collisions.
        return int.from_bytes(digest, "big", signed=False) & ((1 << 63) - 1)

    @classmethod
    async def _acquire_xact_lock(
        cls,
        db: AsyncSession,
        lock_id: int,
        lock_label: str,
        timeout_seconds: int = 10,
    ) -> None:
        if cls._get_dialect_name(db) != "postgresql":
            return
        try:
            res = await db.execute(
                text("SELECT pg_try_advisory_xact_lock(:lock_id)"),
                {"lock_id": lock_id},
            )
            acquired = bool(res.scalar())
            if not acquired:
                prev_timeout: Optional[str] = None
                try:
                    prev_res = await db.execute(text("SELECT current_setting('statement_timeout', true)"))
                    cand = prev_res.scalar() if prev_res is not None else None
                    if isinstance(cand, str) and cand.strip():
                        prev_timeout = cand.strip()
                except Exception:
                    prev_timeout = None
                wait_ms = str(max(1, int(timeout_seconds)) * 1000)
                await db.execute(
                    text("SELECT set_config('statement_timeout', :ms, true)"),
                    {"ms": wait_ms},
                )
                await db.execute(
                    text("SELECT pg_advisory_xact_lock(:lock_id)"),
                    {"lock_id": lock_id},
                )
                if prev_timeout is not None:
                    await db.execute(
                        text("SELECT set_config('statement_timeout', :prev, true)"),
                        {"prev": prev_timeout},
                    )
        except Exception as exc:
            try:
                await db.rollback()
            except Exception:
                logger.exception("Rollback failed after advisory lock acquisition error (%s)", lock_label)
            logger.exception("Failed to acquire required %s", lock_label)
            if _exception_has_sqlstate(exc, {"57014"}):
                raise RetryableVersionLockTimeout(
                    f"Timed out waiting for {lock_label}"
                ) from exc
            raise RuntimeError(f"Could not acquire {lock_label}") from exc

    @classmethod
    @asynccontextmanager
    async def acquire_timetable_generation_lock(
        cls,
        db: AsyncSession,
        academic_year_id: int = 1,
        timeout_seconds: int = 20,
        institution_id: Optional[int] = None,
    ) -> AsyncGenerator[None, None]:
        """
        Acquires an exclusive transaction-scoped advisory lock for generating or
        rebuilding a full timetable for a specific institution & academic year.
        """
        inst_id = cls._resolve_institution_id(db, institution_id)
        lock_id = cls._compute_lock_key("timetable_generation", str(academic_year_id), institution_id=inst_id)
        await cls._acquire_xact_lock(
            db,
            lock_id,
            f"timetable generation lock (AY {academic_year_id})",
            timeout_seconds=timeout_seconds,
        )
        yield

    @classmethod
    @asynccontextmanager
    async def acquire_version_lock(
        cls,
        db: AsyncSession,
        version_id: int,
        timeout_seconds: int = 20,
        institution_id: Optional[int] = None,
    ) -> AsyncGenerator[None, None]:
        """
        Acquires an exclusive transaction-scoped advisory lock for mutating a specific TimetableVersion.
        Prevents concurrent updates/deletes to the same timetable version across Celery/API workers.
        """
        await cls.acquire_version_lock_now(
            db,
            version_id,
            timeout_seconds=timeout_seconds,
            institution_id=institution_id,
        )
        yield

    @classmethod
    async def acquire_version_lock_now(
        cls,
        db: AsyncSession,
        version_id: int,
        timeout_seconds: int = 20,
        institution_id: Optional[int] = None,
    ) -> None:
        """
        Acquire the required transaction-scoped PostgreSQL lock for version_id.

        PostgreSQL failures must abort the mutation. Silently proceeding without
        the lock would turn schedule-wide conflict checks into a TOCTOU race.
        """
        inst_id = cls._resolve_institution_id(db, institution_id)
        lock_id = cls._compute_lock_key("timetable_version", str(version_id), institution_id=inst_id)
        await cls._acquire_xact_lock(
            db,
            lock_id,
            f"timetable version lock for version {version_id}",
            timeout_seconds=timeout_seconds,
        )

    @classmethod
    @asynccontextmanager
    async def acquire_multi_section_lock(
        cls,
        db: AsyncSession,
        section_names: list,
        timeout_seconds: int = 10,
        institution_id: Optional[int] = None,
    ) -> AsyncGenerator[None, None]:
        """
        Acquires exclusive transaction-scoped advisory locks on multiple sections in
        strictly sorted alphabetical order (Dijkstra resource ordering) to eliminate deadlocks.
        """
        inst_id = cls._resolve_institution_id(db, institution_id)
        sorted_names = sorted({str(sn).strip() for sn in section_names if sn and str(sn).strip()})
        for sname in sorted_names:
            lock_id = cls._compute_lock_key("section", sname, institution_id=inst_id)
            await cls._acquire_xact_lock(
                db,
                lock_id,
                f"section lock for {sname}",
                timeout_seconds=timeout_seconds,
            )
        yield

    @classmethod
    @asynccontextmanager
    async def acquire_section_lock(
        cls,
        db: AsyncSession,
        section_name: str,
        timeout_seconds: int = 5,
        institution_id: Optional[int] = None,
    ) -> AsyncGenerator[None, None]:
        """
        Acquires an exclusive transaction-scoped advisory lock on an entire section schedule.
        """
        inst_id = cls._resolve_institution_id(db, institution_id)
        lock_id = cls._compute_lock_key("section", section_name, institution_id=inst_id)
        await cls._acquire_xact_lock(
            db,
            lock_id,
            f"section lock for {section_name}",
            timeout_seconds=timeout_seconds,
        )
        yield

    @classmethod
    @asynccontextmanager
    async def acquire_room_lock(
        cls,
        db: AsyncSession,
        room_code: str,
        timeout_seconds: int = 5,
        institution_id: Optional[int] = None,
    ) -> AsyncGenerator[None, None]:
        """
        Acquires an exclusive transaction-scoped advisory lock on a physical room/venue.
        """
        inst_id = cls._resolve_institution_id(db, institution_id)
        lock_id = cls._compute_lock_key("room", room_code, institution_id=inst_id)
        await cls._acquire_xact_lock(
            db,
            lock_id,
            f"room lock for {room_code}",
            timeout_seconds=timeout_seconds,
        )
        yield

    @classmethod
    @asynccontextmanager
    async def acquire_faculty_lock(
        cls,
        db: AsyncSession,
        faculty_name: str,
        timeout_seconds: int = 5,
        institution_id: Optional[int] = None,
    ) -> AsyncGenerator[None, None]:
        """
        Acquires an exclusive transaction-scoped advisory lock on a faculty member.
        """
        inst_id = cls._resolve_institution_id(db, institution_id)
        lock_id = cls._compute_lock_key("faculty", faculty_name, institution_id=inst_id)
        await cls._acquire_xact_lock(
            db,
            lock_id,
            f"faculty lock for {faculty_name}",
            timeout_seconds=timeout_seconds,
        )
        yield
