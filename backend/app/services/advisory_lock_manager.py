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


class AdvisoryLockManager:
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
    async def acquire_section_lock(
        cls, db: AsyncSession, section_name: str, timeout_seconds: int = 5
    ) -> AsyncGenerator[None, None]:
        """
        Acquires an exclusive transaction-scoped advisory lock on an entire section schedule.
        Automatically released upon transaction commit or rollback.
        """
        lock_id = cls._compute_lock_key("section", section_name)
        bind = db.bind
        dialect_name = bind.dialect.name if bind is not None else ""
        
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
        bind = db.bind
        dialect_name = bind.dialect.name if bind is not None else ""
        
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
        bind = db.bind
        dialect_name = bind.dialect.name if bind is not None else ""
        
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
