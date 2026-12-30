"""
backend/app/services/episodic_memory.py
Episodic Memory & Verbal Reflexion Buffer for Autonomous Timetable Scheduling.

Stores historical conflict resolutions, failed solver attempts, and verbal self-critiques (Reflexion)
to ensure that the ReAct solver and Master Arbiter never repeat past mistakes (e.g., attempting
to place a 3-hour lab across lunch or re-assigning overloaded faculty).
"""

from collections import OrderedDict
import json
import logging
import os
import re
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional, Set
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

_PROMPT_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")
_INJECTION_MARKER_RE = re.compile(r"(ignore\s+previous|system\s*:|assistant\s*:|user\s*:|###|<\|)", re.IGNORECASE)


def _sanitize_prompt_text(text: str, max_len: int = 240) -> str:
    cleaned = _PROMPT_CTRL_RE.sub(" ", str(text or "")).strip()
    cleaned = _INJECTION_MARKER_RE.sub("[redacted]", cleaned)
    return cleaned[:max_len]


class EpisodicMemoryRecord(BaseModel):
    """
    A single episodic memory record encapsulating a scheduling conflict encounter,
    the attempted action, outcome, and verbal self-critique.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    conflict_type: str
    signature: str
    disrupted_slot: Dict[str, Any] = Field(default_factory=dict)
    attempted_action: str
    action_parameters: Dict[str, Any] = Field(default_factory=dict)
    success: bool
    clash_count_before: int = 0
    clash_count_after: int = 0
    verbal_critique: str
    generalized_rule: str
    context_tags: List[str] = Field(default_factory=list)
    policy_revision: Optional[str] = None
    academic_year_id: Optional[int] = None
    timetable_version_id: Optional[int] = None
    actor_user_id: Optional[str] = None


class EpisodicMemoryBuffer:
    """
    Thread-safe, atomic-write, tenant-scoped episodic memory buffer for reflexive learning.
    """

    MAX_RECORDS: int = 500
    _SEED_COUNT: int = 3

    def __init__(
        self,
        persistence_path: Optional[str] = None,
        *,
        institution_id: Optional[int] = None,
        policy_revision: Optional[str] = None,
    ):
        self.institution_id = institution_id
        self.policy_revision = str(policy_revision) if policy_revision else None
        self.tenant_scoped = isinstance(institution_id, int) and not isinstance(institution_id, bool) and institution_id > 0
        self.persistence_path = persistence_path
        self._lock = threading.RLock()
        self._last_disk_mtime: float = 0.0
        self._records: List[EpisodicMemoryRecord] = []
        self._seed_foundational_memories()
        if self.persistence_path and os.path.exists(self.persistence_path):
            self.load_from_disk()

    def _seed_foundational_memories(self) -> None:
        """Seed institution-neutral hard-constraint reminders (no campus-specific rules)."""
        foundational = [
            EpisodicMemoryRecord(
                conflict_type="HC-08_LAB_LUNCH",
                signature="LAB_CONTINUITY_BREAK_BOUNDARY",
                disrupted_slot={"is_lab": True},
                attempted_action="MOVE_SLOT",
                action_parameters={},
                success=False,
                clash_count_before=1,
                clash_count_after=1,
                verbal_critique="Practical sessions must never span across a configured non-teaching break interval.",
                generalized_rule="Place contiguous practical sessions strictly within unblocked intervals of the institution's active calendar.",
                context_tags=["lab", "break", "hc-08", "continuity"],
            ),
            EpisodicMemoryRecord(
                conflict_type="HC-01_ROOM",
                signature="ROOM_EXCLUSIVITY_INVARIANT",
                disrupted_slot={},
                attempted_action="MOVE_ROOM",
                action_parameters={},
                success=True,
                clash_count_before=1,
                clash_count_after=0,
                verbal_critique="A physical room cannot host overlapping non-combined sessions on the same temporal interval.",
                generalized_rule="When resolving room collisions, verify capacity, type compatibility, and overlapping clock intervals across shifts.",
                context_tags=["room", "hc-01", "capacity", "overlap"],
            ),
            EpisodicMemoryRecord(
                conflict_type="HC-02_FACULTY",
                signature="FACULTY_EXCLUSIVITY_INVARIANT",
                disrupted_slot={},
                attempted_action="SWAP_FACULTY",
                action_parameters={},
                success=True,
                clash_count_before=1,
                clash_count_after=0,
                verbal_critique="An instructor cannot be double-booked across overlapping temporal intervals, including across differently named shifts.",
                generalized_rule="Verify canonical faculty identity availability, active leave, and approved workload caps before reassignment.",
                context_tags=["faculty", "hc-02", "availability", "overlap"],
            ),
        ]
        self._records.extend(foundational)
        self._seed_values = [self._content(r) for r in foundational]

    @staticmethod
    def _content(record: EpisodicMemoryRecord) -> Dict[str, Any]:
        return record.model_dump(exclude={"id", "timestamp"})

    def _is_seed_copy(self, record: EpisodicMemoryRecord) -> bool:
        # Each process creates different UUIDs for the same built-in reminders.
        return self._content(record) in self._seed_values

    def invalidate_for_policy_revision(self, new_policy_revision: str) -> int:
        """Drop non-seed memories authored under an obsolete policy revision."""
        rev = str(new_policy_revision or "").strip()
        with self._lock:
            kept = list(self._records[: self._SEED_COUNT])
            dropped = 0
            for rec in self._records[self._SEED_COUNT :]:
                if rec.policy_revision == rev:
                    kept.append(rec)
                else:
                    dropped += 1
            self._records = kept
            self.policy_revision = rev or None
            if dropped and self.persistence_path:
                self.save_to_disk()
            return dropped

    def _redis_client(self) -> Optional[Any]:
        if not self.tenant_scoped or os.getenv("EPISODIC_MEMORY_DISABLE_REDIS", "false").strip().lower() == "true":
            return None
        try:
            import redis
            from app.core.config import settings
            url = os.getenv("REDIS_URL") or getattr(settings, "REDIS_URL", None)
            if not url:
                return None
            c = redis.Redis.from_url(url, socket_connect_timeout=0.3, socket_timeout=0.3, decode_responses=True)
            c.ping()
            return c
        except Exception:
            return None

    def _redis_key(self) -> str:
        return f"tt:episodic:{int(self.institution_id or 0)}"

    def record_experience(self, record: EpisodicMemoryRecord) -> None:
        """Stores a new experience across Redis (when available) + locked local disk."""
        with self._lock:
            if self.policy_revision and not record.policy_revision:
                record.policy_revision = self.policy_revision
            self._records.append(record)
            while len(self._records) > self.MAX_RECORDS and len(self._records) > self._SEED_COUNT:
                self._records.pop(self._SEED_COUNT)
            r = self._redis_client()
            if r is not None:
                try:
                    rk = self._redis_key()
                    r.rpush(rk, record.model_dump_json())
                    r.ltrim(rk, -max(1, self.MAX_RECORDS - self._SEED_COUNT), -1)
                except Exception as exc:
                    logger.debug("Redis episodic memory push failed (%s); falling back to locked file", exc)
            if self.persistence_path:
                self.save_to_disk()

    def search_relevant_memories(
        self,
        conflict_type: str,
        context: Dict[str, Any],
        limit: int = 3
    ) -> List[EpisodicMemoryRecord]:
        norm_type = conflict_type.upper()
        context_tokens: Set[str] = set()
        for k, v in context.items():
            if isinstance(v, str):
                context_tokens.update(v.upper().replace("-", " ").replace("_", " ").split())
            elif isinstance(v, (int, float)):
                context_tokens.add(str(v))

        with self._lock:
            self._refresh_if_disk_newer_locked()
            self._refresh_from_redis_locked()
            snapshot = list(self._records)

        scored_records: List[tuple[float, EpisodicMemoryRecord]] = []
        for rec in snapshot:
            score = 0.0
            if rec.conflict_type.upper() in norm_type or norm_type in rec.conflict_type.upper():
                score += 3.0
            rec_tokens = set(rec.signature.upper().replace("_", " ").split())
            rec_tokens.update(t.upper() for t in rec.context_tags)
            score += len(context_tokens.intersection(rec_tokens)) * 0.8
            score += 0.5 if not rec.success else 0.3
            if score > 0.5:
                scored_records.append((score, rec))

        scored_records.sort(key=lambda x: x[0], reverse=True)
        return [r for _, r in scored_records[:limit]]

    def synthesize_guidance_prompt(
        self,
        conflict_type: str,
        context: Dict[str, Any]
    ) -> str:
        """Generate a sanitized, bounded prompt addendum of lessons learned."""
        relevant = self.search_relevant_memories(conflict_type, context, limit=3)
        if not relevant:
            return "No previous episodic memories found for this conflict pattern."

        lines = ["### Episodic Reflection & Lessons Learned:"]
        for i, rec in enumerate(relevant, 1):
            status = "CRITIQUE (Past Failure)" if not rec.success else "GUIDELINE (Past Success)"
            critique = _sanitize_prompt_text(rec.verbal_critique)
            rule = _sanitize_prompt_text(rec.generalized_rule)
            ctype = _sanitize_prompt_text(rec.conflict_type, max_len=64)
            lines.append(f"{i}. [{status}] {ctype}: {critique}")
            lines.append(f"   *Rule:* {rule}")
        return "\n".join(lines)

    def save_to_disk(self) -> None:
        """Cross-process locked read-merge-prune-atomic-replace to avoid lost updates (NEW-53)."""
        if not self.persistence_path:
            return
        with self._lock:
            target = os.path.abspath(self.persistence_path)
            target_dir = os.path.dirname(target)
            lock_path = f"{target}.lock"
            tmp_path = None
            lock_fh = None
            try:
                os.makedirs(target_dir, exist_ok=True)
                lock_fh = open(lock_path, "a+b")
                try:
                    import fcntl
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
                except ImportError:
                    import msvcrt
                    lock_fh.seek(0)
                    msvcrt.locking(lock_fh.fileno(), msvcrt.LK_LOCK, 1)

                # Re-read existing disk state under exclusive file lock so concurrent
                # worker writes are merged instead of silently overwritten.
                merged: Dict[str, EpisodicMemoryRecord] = {}
                if os.path.exists(target):
                    try:
                        with open(target, "r", encoding="utf-8") as rf:
                            for item in json.load(rf):
                                rec = EpisodicMemoryRecord(**item)
                                if self._is_seed_copy(rec):
                                    continue
                                if self.policy_revision and rec.policy_revision and rec.policy_revision != self.policy_revision:
                                    continue
                                merged[rec.id] = rec
                    except Exception:
                        pass
                seeds = list(self._records[: self._SEED_COUNT])
                for rec in self._records[self._SEED_COUNT :]:
                    merged[rec.id] = rec
                non_seeds = sorted(merged.values(), key=lambda r: r.timestamp)
                keep_cap = max(0, self.MAX_RECORDS - len(seeds))
                final_records = seeds + non_seeds[-keep_cap:] if keep_cap else seeds
                self._records = final_records

                data = [r.model_dump() for r in final_records]
                fd, tmp_path = tempfile.mkstemp(prefix=".episodic_", suffix=".tmp", dir=target_dir)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp_path, target)
                try:
                    self._last_disk_mtime = os.path.getmtime(target)
                except OSError:
                    pass
            except Exception as e:
                if tmp_path and os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
                logger.warning("Failed to persist episodic memory atomically: %s", e)
            finally:
                if lock_fh is not None:
                    try:
                        try:
                            import fcntl
                            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
                        except ImportError:
                            import msvcrt
                            lock_fh.seek(0)
                            msvcrt.locking(lock_fh.fileno(), msvcrt.LK_UNLCK, 1)
                    except Exception:
                        pass
                    lock_fh.close()

    def _refresh_if_disk_newer_locked(self) -> None:
        """Reload disk state when another worker process replaced the file (NEW-53)."""
        if not self.persistence_path or not os.path.exists(self.persistence_path):
            return
        try:
            cur_mtime = os.path.getmtime(self.persistence_path)
            if cur_mtime > self._last_disk_mtime:
                self.load_from_disk()
        except OSError:
            pass

    def _refresh_from_redis_locked(self) -> None:
        """Merge Redis-shared records so multi-container workers stay consistent without a shared volume (NEW-53)."""
        if not self.tenant_scoped:
            return
        r = self._redis_client()
        if r is None:
            return
        try:
            raw_items = r.lrange(self._redis_key(), -max(1, self.MAX_RECORDS - self._SEED_COUNT), -1)
            if not raw_items:
                return
            existing_ids = {rec.id for rec in self._records}
            added = False
            for raw in raw_items:
                try:
                    data = json.loads(raw)
                    rec = EpisodicMemoryRecord(**data)
                except Exception:
                    continue
                if rec.id in existing_ids:
                    continue
                if self.policy_revision and rec.policy_revision and rec.policy_revision != self.policy_revision:
                    continue
                self._records.append(rec)
                existing_ids.add(rec.id)
                added = True
            if added:
                while len(self._records) > self.MAX_RECORDS and len(self._records) > self._SEED_COUNT:
                    self._records.pop(self._SEED_COUNT)
        except Exception as exc:
            logger.debug("Redis episodic memory refresh failed (%s); retaining local view", exc)

    def load_from_disk(self) -> None:
        """Loads records from disk, dropping stale records if policy_revision differs."""
        if not self.persistence_path or not os.path.exists(self.persistence_path):
            return
        with self._lock:
            try:
                with open(self.persistence_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                loaded = [EpisodicMemoryRecord(**item) for item in data]
                existing_ids = {r.id for r in self._records}
                for rec in loaded:
                    if rec.id in existing_ids or self._is_seed_copy(rec):
                        continue
                    if self.policy_revision and rec.policy_revision and rec.policy_revision != self.policy_revision:
                        continue
                    self._records.append(rec)
                    existing_ids.add(rec.id)
                while len(self._records) > self.MAX_RECORDS and len(self._records) > self._SEED_COUNT:
                    self._records.pop(self._SEED_COUNT)
                try:
                    self._last_disk_mtime = os.path.getmtime(self.persistence_path)
                except OSError:
                    pass
            except Exception as e:
                logger.warning("Failed to load episodic memory: %s", e)


# Bounded LRU cache of tenant-scoped memory buffers (never shared across tenants).
_MAX_CACHED_TENANT_BUFFERS = 64
_tenant_cache_lock = threading.RLock()
_tenant_memory_buffers: "OrderedDict[int, EpisodicMemoryBuffer]" = OrderedDict()


def get_episodic_memory_buffer(
    institution_id: Optional[int] = None,
    *,
    policy_revision: Optional[str] = None,
) -> EpisodicMemoryBuffer:
    """Return an institution-scoped episodic memory buffer.

    When no authenticated institution_id is active, returns a fresh volatile
    in-memory buffer (``tenant_scoped=False``) so reflections never leak across
    tenants or onto disk.
    """
    resolved_id = institution_id
    if resolved_id is None:
        try:
            from app.core.tenant_context import current_institution_id
            resolved_id = current_institution_id()
        except Exception:
            resolved_id = None
    if not isinstance(resolved_id, int) or isinstance(resolved_id, bool) or resolved_id < 1:
        return EpisodicMemoryBuffer(persistence_path=None, institution_id=None, policy_revision=policy_revision)
    with _tenant_cache_lock:
        buf = _tenant_memory_buffers.get(resolved_id)
        if buf is None:
            base_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                "models", "episodic_memory",
            )
            cache_path = os.path.join(base_dir, f"institution_{resolved_id}.json")
            buf = EpisodicMemoryBuffer(
                persistence_path=cache_path,
                institution_id=resolved_id,
                policy_revision=policy_revision,
            )
            _tenant_memory_buffers[resolved_id] = buf
            while len(_tenant_memory_buffers) > _MAX_CACHED_TENANT_BUFFERS:
                _tenant_memory_buffers.popitem(last=False)
        else:
            _tenant_memory_buffers.move_to_end(resolved_id)
            if policy_revision and buf.policy_revision != str(policy_revision):
                buf.invalidate_for_policy_revision(str(policy_revision))
        return buf
