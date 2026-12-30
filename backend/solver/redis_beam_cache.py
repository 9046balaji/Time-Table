"""
Redis-backed stage memoization and beam frontier cache for HierarchicalBeamSearch.

Uses Redis (with zlib compression and short TTLs) when REDIS_URL / localhost:6379
is reachable, and transparently falls back to a bounded in-process LRU cache so
solver execution never fails or blocks when Redis is offline.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from copy import deepcopy
import zlib
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)


class RedisBeamCache:
    """Content-addressed cache for per-stage CP-SAT results and beam frontiers."""

    def __init__(
        self,
        redis_url: Optional[str] = None,
        ttl_seconds: int = 600,
        max_local_items: int = 256,
        connect_timeout: float = 0.25,
    ) -> None:
        self.ttl_seconds = max(30, int(ttl_seconds))
        self.max_local_items = max(16, int(max_local_items))
        self._lock = threading.Lock()
        self._local_cache: OrderedDict[str, Tuple[float, Dict[str, Any]]] = OrderedDict()
        self._redis = None
        self.backend_name = "memory"

        url = redis_url or os.environ.get("REDIS_URL") or "redis://localhost:6379/0"
        if os.environ.get("DISABLE_REDIS_BEAM_CACHE", "").strip().lower() in ("1", "true", "yes"):
            return
        try:
            import redis  # type: ignore

            client = redis.Redis.from_url(
                url,
                socket_connect_timeout=connect_timeout,
                socket_timeout=connect_timeout,
            )
            if client.ping():
                self._redis = client
                self.backend_name = "redis"
        except Exception as exc:
            logger.debug("[RedisBeamCache] Redis unavailable (%s); using in-memory fallback.", exc)

    CACHE_SCHEMA_VERSION = "v5"

    @staticmethod
    def build_stage_key(
        stage_secs: List[Dict[str, Any]],
        stage_subjs: List[Dict[str, Any]],
        blocked_rooms: Set[Tuple[str, str]],
        blocked_faculty: Set[Tuple[str, str]],
        seed: int,
        global_minors_scope: bool,
        soft_slack: bool = False,
        locked_assignments: Optional[List[Dict[str, Any]]] = None,
        solver_tag: str = "CPSATSolver",
        extra_sig: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Build a deterministic SHA-256 key scoped to the stage's faculty/rooms/locks."""
        stage_facs: Set[str] = set()
        for ss in stage_subjs:
            for fk in ("faculty_name", "faculty", "facultyName"):
                val = str(ss.get(fk) or "").strip().upper()
                if val:
                    stage_facs.add(val)
                    stage_facs.add("".join(ch for ch in val if ch.isalnum()))
            for co in ss.get("co_faculty") or []:
                c_val = str(co or "").strip().upper()
                if c_val:
                    stage_facs.add(c_val)
                    stage_facs.add("".join(ch for ch in c_val if ch.isalnum()))

        relevant_fac_locks = sorted(
            f"{fk}:{tk}"
            for fk, tk in blocked_faculty
            if not stage_facs or str(fk).upper() in stage_facs
        )
        relevant_room_locks = sorted(f"{rk}:{tk}" for rk, tk in blocked_rooms)
        sec_ids = sorted(str(s.get("id") or s.get("name") or "") for s in stage_secs)
        sec_names_upper = {str(s.get("name") or s.get("id") or "").strip().upper() for s in stage_secs}
        subj_sig = sorted(
            f"{ss.get('section_id')}:{ss.get('subject_id')}:{ss.get('total_slots_needed')}"
            for ss in stage_subjs
        )
        relevant_stage_locks = sorted(
            f"{lk.get('section_id')}:{lk.get('subject_code')}:{lk.get('day')}:{lk.get('period')}:{lk.get('room_id')}"
            for lk in (locked_assignments or [])
            if str(lk.get("section_id") or "").strip().upper() in sec_names_upper
            or str(lk.get("section_id") or "") in set(sec_ids)
        )
        payload = json.dumps(
            {
                "v": RedisBeamCache.CACHE_SCHEMA_VERSION,
                "solver": solver_tag,
                "secs": sec_ids,
                "subjs": subj_sig,
                "r_locks": relevant_room_locks,
                "f_locks": relevant_fac_locks,
                "slot_locks": relevant_stage_locks,
                "extra": extra_sig or {},
                "seed": seed,
                "minors": global_minors_scope,
                "slack": soft_slack,
            },
            sort_keys=True,
            default=str,
        )
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
        return f"beam:stage:{digest}"

    def get_stage_result(self, key: str) -> Optional[Dict[str, Any]]:
        if self._redis is not None:
            try:
                raw = self._redis.get(key)
                if raw:
                    return json.loads(zlib.decompress(raw).decode("utf-8"))
            except Exception:
                pass
        with self._lock:
            hit = self._local_cache.get(key)
            if hit is not None:
                expires, snapshot = hit
                if time.monotonic() >= expires:
                    self._local_cache.pop(key)
                    return None
                self._local_cache.move_to_end(key)
                return deepcopy(snapshot)
        return None

    def set_stage_result(self, key: str, result: Dict[str, Any]) -> None:
        compact = {
            "status": result.get("status", "UNKNOWN"),
            "entries": deepcopy([dict(e) for e in (result.get("entries") or [])]),
            "soft_violations": float(result.get("soft_violations", 0) or 0.0),
        }
        if self._redis is not None:
            try:
                blob = zlib.compress(json.dumps(compact, default=str).encode("utf-8"), level=6)
                self._redis.setex(key, self.ttl_seconds, blob)
            except Exception:
                pass
        with self._lock:
            self._local_cache[key] = (time.monotonic() + self.ttl_seconds, compact)
            self._local_cache.move_to_end(key)
            while len(self._local_cache) > self.max_local_items:
                self._local_cache.popitem(last=False)

    def record_frontier_score(self, run_id: str, depth: int, branch_id: str, score: float) -> None:
        """Record beam frontier scores in a Redis Sorted Set when Redis is available."""
        if self._redis is None:
            return
        try:
            fkey = f"beam:frontier:{run_id}:d{depth}"
            pipe = self._redis.pipeline()
            pipe.zadd(fkey, {branch_id: float(score)})
            pipe.expire(fkey, self.ttl_seconds)
            pipe.execute()
        except Exception:
            pass
