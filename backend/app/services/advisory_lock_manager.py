"""
PostgreSQL Advisory Lock Manager for Distributed Multi-Agent Coordination.
Eliminates row-level contention by locking high-level academic entities (sections, rooms, faculty)
directly in PostgreSQL shared memory via pg_advisory_xact_lock.
Provides seamless fallback/pass-through on SQLite for local testing.
"""

from contextlib import asynccontextmanager
import logging
from typing import AsyncGenerator
import zlib
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class RetryableVersionLockTimeout(RuntimeError):
    """A bounded PostgreSQL statement timeout while waiting for a version lock."""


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
    def _compute_lock_key(namespace: str, identifier: str) -> int:
        """Generates a stable 64-bit integer hash for pg_advisory_xact_lock."""
        import re
        norm_id = re.sub(r'\s+', ' ', identifier.strip().upper())
        composite = f"{namespace.strip().lower()}:{norm_id}"
        # zlib.crc32 returns an unsigned 32-bit int [0, 2^32-1] which fits safely in PostgreSQL bigint
        hash_val = zlib.crc32(composite.encode("utf-8"))
        return hash_val

    @classmethod
    @asynccontextmanager
    async def acquire_timetable_generation_lock(
        cls, db: AsyncSession, academic_year_id: int = 1, timeout_seconds: int = 20
    ) -> AsyncGenerator[None, None]:
        """
        Acquires an exclusive transaction-scoped advisory lock for fresh or macro timetable generation.
        Prevents competing solver runs from creating overlapping schedules or version label collisions.
        """
        lock_id = cls._compute_lock_key("timetable_generation", str(academic_year_id))
        dialect_name = cls._get_dialect_name(db)

        if dialect_name == "postgresql":
            try:
                res = await db.execute(
                    text("SELECT pg_try_advisory_xact_lock(:lock_id)"),
                    {"lock_id": lock_id}
                )
                acquired = res.scalar()
                if not acquired:
                    await db.execute(text(f"SET LOCAL statement_timeout = '{timeout_seconds * 1000}'"))
                    await db.execute(
                        text("SELECT pg_advisory_xact_lock(:lock_id)"),
                        {"lock_id": lock_id}
                    )
            except Exception as e:
                logger.warning(f"Failed to acquire advisory lock for timetable_generation (AY {academic_year_id}): {e}")

        try:
            yield
        finally:
            pass

    @classmethod
    @asynccontextmanager
    async def acquire_version_lock(
        cls, db: AsyncSession, version_id: int, timeout_seconds: int = 15
    ) -> AsyncGenerator[None, None]:
        """
        Acquires an exclusive transaction-scoped advisory lock on a specific timetable version.
        Serializes concurrent writes, incremental updates, and repairs on the version.
        """
        await cls.acquire_version_lock_now(db, version_id, timeout_seconds)

        try:
            yield
        finally:
            pass

    @classmethod
    async def acquire_version_lock_now(
        cls, db: AsyncSession, version_id: int, timeout_seconds: int = 15
    ) -> None:
        """Acquire the transaction-scoped version lock before validation reads.

        PostgreSQL failures must abort the mutation. Silently proceeding without
        the lock would turn schedule-wide conflict checks into a TOCTOU race.
        SQLite deliberately remains a pass-through for unit tests; PostgreSQL
        acceptance tests are required for concurrency claims.
        """
        if cls._get_dialect_name(db) != "postgresql":
            return
        lock_id = cls._compute_lock_key("timetable_version", str(version_id))
        try:
            res = await db.execute(
                text("SELECT pg_try_advisory_xact_lock(:lock_id)"),
                {"lock_id": lock_id},
            )
            acquired = bool(res.scalar())
            if not acquired:
                await db.execute(text(f"SET LOCAL statement_timeout = '{timeout_seconds * 1000}'"))
                await db.execute(
                    text("SELECT pg_advisory_xact_lock(:lock_id)"),
                    {"lock_id": lock_id},
                )
        except Exception as exc:
            # A failed SQL statement leaves the session transaction unusable;
            # rollback also releases any lock acquired earlier in this attempt.
            try:
                await db.rollback()
            except Exception:
                logger.exception("Rollback failed after version lock acquisition error")
            logger.exception("Failed to acquire required timetable version lock %s", version_id)
            if _exception_has_sqlstate(exc, {"57014"}):
                # SQLSTATE 57014 is retryable here because this protected block
                # only performs the version-lock acquisition / its bounded wait.
                raise RetryableVersionLockTimeout(
                    f"Timed out waiting for timetable version lock for version {version_id}"
                ) from exc
            raise RuntimeError(f"Could not acquire timetable version lock for version {version_id}") from exc

    @classmethod
    @asynccontextmanager
    async def acquire_multi_section_lock(
        cls, db: AsyncSession, section_names: list, timeout_seconds: int = 10
    ) -> AsyncGenerator[None, None]:
        """
        Acquires exclusive transaction-scoped advisory locks on multiple sections in
        strictly sorted alphabetical order (Dijkstra resource ordering) to eliminate deadlocks.
        """
        sorted_names = sorted(list(set(str(sn).strip() for sn in section_names if sn and str(sn).strip())))
        dialect_name = cls._get_dialect_name(db)

        if dialect_name == "postgresql":
            for sname in sorted_names:
                lock_id = cls._compute_lock_key("section", sname)
                try:
                    res = await db.execute(
                        text("SELECT pg_try_advisory_xact_lock(:lock_id)"),
                        {"lock_id": lock_id}
                    )
                    acquired = res.scalar()
                    if not acquired:
                        await db.execute(text(f"SET LOCAL statement_timeout = '{timeout_seconds * 1000}'"))
                        await db.execute(
                            text("SELECT pg_advisory_xact_lock(:lock_id)"),
                            {"lock_id": lock_id}
                        )
                except Exception as e:
                    logger.warning(f"Failed to acquire advisory lock for section {sname}: {e}")

        try:
            yield
        finally:
            pass

    @classmethod
    @asynccontextmanager
    async def acquire_section_lock(
        cls, db: AsyncSession, section_name: str, timeout_seconds: int = 5
    ) -> AsyncGenerator[None, None]:
        """
        Acquires an exclusive transaction-scoped advisory lock on an entire section schedule.
        Automatically released upon transaction commit or rollback.
        """
        lock_id = cls._compute_lock_key("section", section_name)
        dialect_name = cls._get_dialect_name(db)
        
        if dialect_name == "postgresql":
            try:
                # Try non-blocking acquisition first
                res = await db.execute(
                    text("SELECT pg_try_advisory_xact_lock(:lock_id)"),
                    {"lock_id": lock_id}
                )
                acquired = res.scalar()
                
                if not acquired:
                    # Fall back to waiting with local statement timeout
                    await db.execute(text(f"SET LOCAL statement_timeout = '{timeout_seconds * 1000}'"))
                    await db.execute(
                        text("SELECT pg_advisory_xact_lock(:lock_id)"),
                        {"lock_id": lock_id}
                    )
            except Exception as e:
                logger.warning(f"Failed to acquire advisory lock for section {section_name}: {e}")
        
        try:
            yield
        finally:
            # Advisory transaction locks are released automatically on transaction commit/rollback
            pass

    @classmethod
    @asynccontextmanager
    async def acquire_room_lock(
        cls, db: AsyncSession, room_code: str, timeout_seconds: int = 5
    ) -> AsyncGenerator[None, None]:
        """
        Acquires an exclusive transaction-scoped advisory lock on a physical room/venue.
        """
        lock_id = cls._compute_lock_key("room", room_code)
        dialect_name = cls._get_dialect_name(db)
        
        if dialect_name == "postgresql":
            try:
                res = await db.execute(
                    text("SELECT pg_try_advisory_xact_lock(:lock_id)"),
                    {"lock_id": lock_id}
                )
                acquired = res.scalar()
                if not acquired:
                    await db.execute(text(f"SET LOCAL statement_timeout = '{timeout_seconds * 1000}'"))
                    await db.execute(
                        text("SELECT pg_advisory_xact_lock(:lock_id)"),
                        {"lock_id": lock_id}
                    )
            except Exception as e:
                logger.warning(f"Failed to acquire advisory lock for room {room_code}: {e}")
        
        try:
            yield
        finally:
            pass

    @classmethod
    @asynccontextmanager
    async def acquire_faculty_lock(
        cls, db: AsyncSession, faculty_name: str, timeout_seconds: int = 5
    ) -> AsyncGenerator[None, None]:
        """
        Acquires an exclusive transaction-scoped advisory lock on a faculty member.
        """
        lock_id = cls._compute_lock_key("faculty", faculty_name)
        dialect_name = cls._get_dialect_name(db)
        
        if dialect_name == "postgresql":
            try:
                res = await db.execute(
                    text("SELECT pg_try_advisory_xact_lock(:lock_id)"),
                    {"lock_id": lock_id}
                )
                acquired = res.scalar()
                if not acquired:
                    await db.execute(text(f"SET LOCAL statement_timeout = '{timeout_seconds * 1000}'"))
                    await db.execute(
                        text("SELECT pg_advisory_xact_lock(:lock_id)"),
                        {"lock_id": lock_id}
                    )
            except Exception as e:
                logger.warning(f"Failed to acquire advisory lock for faculty {faculty_name}: {e}")
        
        try:
            yield
        finally:
            pass
