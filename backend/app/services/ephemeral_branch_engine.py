"""Tenant-scoped Ephemeral Sandboxed Branching Engine (NEW-52 / UE-02).

Uses Redis (reusing ``settings.REDIS_URL``) with atomic Lua compare-and-swap
(CAS) revision updates, TTL expiration, and per-tenant branch caps for full
multi-worker consistency.

Storage mode policy:
- When Redis is reachable, **all** operations (create, get, mutate, commit,
  clear) use Redis exclusively (no inconsistent mixed local/Redis fallback).
- When ``EPHEMERAL_BRANCH_REQUIRE_REDIS=true`` and Redis is unavailable, all
  operations fail closed with ``RuntimeError``.
- Otherwise (e.g., local unit tests / single-process dev), falls back
  consistently to an ``RLock``-protected in-memory store and truthfully reports
  ``storage_backend="in_memory_single_process"``.
"""

from __future__ import annotations

import hashlib
from copy import deepcopy
import hmac
import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.timetable_service import TimetableService
try:
    from backend.solver.conflict_checker import ConflictChecker
except ImportError:
    from solver.conflict_checker import ConflictChecker


_LUA_CAS_UPDATE = """
local key = KEYS[1]
local expected_rev = tonumber(ARGV[1])
local new_payload = ARGV[2]
local ttl_s = tonumber(ARGV[3])
local cur_raw = redis.call('GET', key)
if not cur_raw then
    return {0, 'NOT_FOUND'}
end
local cur = cjson.decode(cur_raw)
if tonumber(cur['revision'] or 0) ~= expected_rev then
    return {0, 'REVISION_CONFLICT'}
end
redis.call('SET', key, new_payload, 'EX', ttl_s)
return {1, 'OK'}
"""


class EphemeralBranchEngine:
    DEFAULT_TTL_SECONDS: float = 3600.0
    MAX_BRANCHES_PER_TENANT: int = 32
    _lock = threading.RLock()
    _branches: Dict[str, Dict[str, Any]] = {}
    _redis_client: Optional[Any] = None
    _redis_checked_at: float = 0.0

    @classmethod
    def _resolve_backend(cls) -> Tuple[str, Optional[Any]]:
        require_redis = os.getenv("EPHEMERAL_BRANCH_REQUIRE_REDIS", "false").strip().lower() == "true"
        disable_redis = os.getenv("EPHEMERAL_BRANCH_DISABLE_REDIS", "false").strip().lower() == "true"
        if disable_redis:
            if require_redis:
                raise RuntimeError("EPHEMERAL_BRANCH_REQUIRE_REDIS conflicts with EPHEMERAL_BRANCH_DISABLE_REDIS.")
            return "in_memory_single_process", None
        now = time.monotonic()
        with cls._lock:
            if cls._redis_client is not None:
                return "redis", cls._redis_client
            if now - cls._redis_checked_at >= 5.0:
                cls._redis_checked_at = now
                try:
                    import redis
                    from app.core.config import settings
                    url = os.getenv("REDIS_URL") or getattr(settings, "REDIS_URL", None)
                    if url:
                        client = redis.Redis.from_url(url, socket_connect_timeout=0.5, socket_timeout=0.5, decode_responses=True)
                        client.ping()
                        cls._redis_client = client
                        return "redis", client
                except Exception:
                    cls._redis_client = None
        if require_redis:
            raise RuntimeError("Redis is required for EphemeralBranchEngine but is currently unreachable.")
        return "in_memory_single_process", None

    @staticmethod
    def _redis_key(institution_id: int, branch_id: str) -> str:
        return f"tt:branch:{int(institution_id)}:{branch_id}"

    @staticmethod
    def _redis_index_key(institution_id: int) -> str:
        return f"tt:branch_idx:{int(institution_id)}"

    @classmethod
    def _prune_expired_locked(cls, *, institution_id: Optional[int] = None) -> None:
        now = time.monotonic()
        expired = [
            bid
            for bid, b in cls._branches.items()
            if (institution_id is None or int(b.get("institution_id") or 0) == int(institution_id))
            and float(b.get("expires_at_monotonic", now + 1.0)) <= now
        ]
        for bid in expired:
            cls._branches.pop(bid, None)

    @staticmethod
    def _resolve_tenant_id(db: Optional[AsyncSession] = None, explicit: Optional[int] = None) -> int:
        from app.core.tenant_context import current_institution_id
        info = getattr(db, "info", None)
        trusted = [current_institution_id()]
        if isinstance(info, dict) and "institution_id" in info:
            trusted.append(info["institution_id"])
        ids = [value for value in trusted if value is not None]
        if not ids or any(type(value) is not int or value <= 0 for value in ids):
            raise ValueError("Authenticated institution context is required for ephemeral branch operations")
        if len(set(ids)) != 1 or (explicit is not None and (type(explicit) is not int or explicit != ids[0])):
            raise ValueError("Branch not found in authenticated institution")
        return ids[0]

    @staticmethod
    def _check_owner(branch: Dict[str, Any], actor_user_id: Optional[str]) -> None:
        owner = branch.get("owner_user_id")
        if owner and (not actor_user_id or str(actor_user_id) != str(owner)):
            raise PermissionError("Branch owner authorization required")

    @classmethod
    def _load_branch(cls, branch_id: str, *, institution_id: int) -> Tuple[str, Optional[Any], Dict[str, Any]]:
        backend, r = cls._resolve_backend()
        if backend == "redis" and r is not None:
            raw = r.get(cls._redis_key(institution_id, branch_id))
            if not raw:
                raise ValueError(f"Branch {branch_id} not found")
            branch = json.loads(raw)
            if int(branch.get("institution_id") or 0) != int(institution_id):
                raise ValueError(f"Branch {branch_id} not found")
            return backend, r, branch
        with cls._lock:
            cls._prune_expired_locked(institution_id=institution_id)
            branch = cls._branches.get(branch_id)
            if not branch or int(branch.get("institution_id") or 0) != int(institution_id):
                raise ValueError(f"Branch {branch_id} not found")
            return backend, None, branch

    @staticmethod
    def _canonical_digest_payload(entries: List[Dict[str, Any]]) -> str:
        normalized = [
            {
                "id": e.get("id"),
                "section": str(e.get("section") or e.get("section_id") or ""),
                "subject": str(e.get("subject_code") or e.get("subject") or e.get("subject_id") or ""),
                "faculty": str(e.get("faculty") or e.get("faculty_name") or e.get("faculty_id") or ""),
                "day": str(e.get("day") or ""),
                "period": int(e.get("period", 0) or 0),
                "span_periods": int(e.get("span_periods", 1) or 1),
                "room": str(e.get("room") or e.get("room_code") or e.get("room_id") or ""),
            }
            for e in entries
        ]
        normalized.sort(
            key=lambda x: (x["day"], x["period"], x["section"], x["subject"], x["room"], str(x["id"]))
        )
        return json.dumps(normalized, sort_keys=True, separators=(",", ":"))

    @classmethod
    async def create_ephemeral_branch(
        cls,
        db: AsyncSession,
        master_version_id: int,
        branch_name: str,
        agent_id: str = "MasterArbiter",
        institution_id: Optional[int] = None,
        owner_user_id: Optional[str] = None,
        policy_revision: Optional[str] = None,
        ttl_seconds: Optional[float] = None,
    ) -> Dict[str, Any]:
        resolved_inst_id = cls._resolve_tenant_id(db=db, explicit=institution_id)
        safe_name = "".join(ch for ch in str(branch_name or "dry_run") if ch.isalnum() or ch in ("-", "_"))[:32] or "dry_run"
        branch_id = f"branch_{resolved_inst_id}_{safe_name}_{uuid.uuid4().hex[:12]}"

        tt_res = await TimetableService.get_version_timetable(db, version_id=master_version_id, section_name="ALL")
        master_entries = [dict(e) for e in tt_res.get("entries", [])]
        effective_ttl = max(1, int(ttl_seconds if ttl_seconds is not None else cls.DEFAULT_TTL_SECONDS))
        source_digest = hashlib.sha256(cls._canonical_digest_payload(master_entries).encode("utf-8")).hexdigest()

        branch_data: Dict[str, Any] = {
            "branch_id": branch_id,
            "institution_id": resolved_inst_id,
            "branch_name": safe_name,
            "agent_id": str(agent_id or "MasterArbiter")[:64],
            "owner_user_id": str(owner_user_id) if owner_user_id else None,
            "policy_revision": str(policy_revision) if policy_revision else None,
            "master_version_id": master_version_id,
            "source_digest": source_digest,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "ttl_seconds": effective_ttl,
            "revision": 1,
            "status": "ACTIVE",
            "entries": master_entries,
            "mutation_count": 0,
        }

        backend, r = cls._resolve_backend()
        if backend == "redis" and r is not None:
            idx_key = cls._redis_index_key(resolved_inst_id)
            members = list(r.smembers(idx_key) or [])
            live_members = [m for m in members if r.exists(cls._redis_key(resolved_inst_id, m))]
            stale = set(members) - set(live_members)
            if stale:
                r.srem(idx_key, *stale)
            if len(live_members) >= cls.MAX_BRANCHES_PER_TENANT:
                evict_id = sorted(live_members)[0]
                r.delete(cls._redis_key(resolved_inst_id, evict_id))
                r.srem(idx_key, evict_id)
            r.set(cls._redis_key(resolved_inst_id, branch_id), json.dumps(branch_data, default=str), ex=effective_ttl)
            r.sadd(idx_key, branch_id)
            r.expire(idx_key, effective_ttl)
        else:
            branch_data["expires_at_monotonic"] = time.monotonic() + float(effective_ttl)
            with cls._lock:
                cls._prune_expired_locked(institution_id=resolved_inst_id)
                tenant_branches = [
                    (bid, b) for bid, b in cls._branches.items()
                    if int(b.get("institution_id") or 0) == resolved_inst_id
                ]
                if len(tenant_branches) >= cls.MAX_BRANCHES_PER_TENANT:
                    tenant_branches.sort(key=lambda pair: pair[1].get("created_at", ""))
                    cls._branches.pop(tenant_branches[0][0], None)
                cls._branches[branch_id] = branch_data

        return {
            "status": "CREATED",
            "branch_id": branch_id,
            "institution_id": resolved_inst_id,
            "owner_user_id": branch_data["owner_user_id"],
            "branch_name": safe_name,
            "revision": 1,
            "cloned_entries_count": len(master_entries),
            "master_version_id": master_version_id,
            "storage_backend": backend,
            "ephemeral_single_process": backend != "redis",
        }

    @classmethod
    def mutate_branch_entry(
        cls,
        branch_id: str,
        entry_id: int,
        mutations: Dict[str, Any],
        institution_id: Optional[int] = None,
        actor_user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        resolved_inst_id = cls._resolve_tenant_id(explicit=institution_id)
        backend, r, branch = cls._load_branch(branch_id, institution_id=resolved_inst_id)

        if branch.get("status") != "ACTIVE":
            raise ValueError(f"Branch {branch_id} is not active (status={branch.get('status')})")
        cls._check_owner(branch, actor_user_id)

        if backend == "redis" and r is not None:
            expected_rev = int(branch.get("revision") or 1)
            entries = [dict(e) for e in branch["entries"]]
            target = next((e for e in entries if e.get("id") == entry_id), None)
            if not target:
                raise ValueError(f"Entry {entry_id} not found in branch {branch_id}")
            for k, v in mutations.items():
                target[k] = v
            branch["entries"] = entries
            branch["mutation_count"] = int(branch.get("mutation_count") or 0) + 1
            branch["revision"] = expected_rev + 1
            ttl_s = max(1, int(branch.get("ttl_seconds") or cls.DEFAULT_TTL_SECONDS))
            cas_res = r.eval(
                _LUA_CAS_UPDATE, 1,
                cls._redis_key(resolved_inst_id, branch_id),
                expected_rev,
                json.dumps(branch, default=str),
                ttl_s,
            )
            if not int(cas_res[0]):
                raise RuntimeError(f"Branch mutation rejected ({cas_res[1]}); retry with latest branch revision.")
            snapshot = entries
            mutation_count = branch["mutation_count"]
            new_rev = branch["revision"]
        else:
            with cls._lock:
                local = cls._branches.get(branch_id)
                if not local or int(local.get("institution_id") or 0) != resolved_inst_id:
                    raise ValueError(f"Branch {branch_id} not found")
                target = next((e for e in local["entries"] if e.get("id") == entry_id), None)
                if not target:
                    raise ValueError(f"Entry {entry_id} not found in branch {branch_id}")
                for k, v in mutations.items():
                    target[k] = deepcopy(v)
                local["mutation_count"] = int(local.get("mutation_count") or 0) + 1
                local["revision"] = int(local.get("revision") or 1) + 1
                snapshot = [dict(e) for e in local["entries"]]
                mutation_count = local["mutation_count"]
                new_rev = local["revision"]

        report = ConflictChecker().detect(snapshot)
        return {
            "status": "MUTATED",
            "branch_id": branch_id,
            "entry_id": entry_id,
            "revision": new_rev,
            "hard_violations": report.total_hard_violations,
            "room_clashes": report.room_clashes,
            "faculty_clashes": report.faculty_clashes,
            "branch_mutation_count": mutation_count,
            "storage_backend": backend,
        }

    @classmethod
    async def commit_branch_to_master(
        cls,
        db: AsyncSession,
        branch_id: str,
        secret_salt: Optional[str] = None,
        institution_id: Optional[int] = None,
        actor_user_id: Optional[str] = None,
        expected_policy_revision: Optional[str] = None,
    ) -> Dict[str, Any]:
        resolved_inst_id = cls._resolve_tenant_id(db=db, explicit=institution_id)
        resolved_salt = str(
            secret_salt if secret_salt is not None else (os.environ.get("TIMETABLE_HMAC_SALT") or "")
        ).strip()
        if not resolved_salt:
            raise ValueError("TIMETABLE_HMAC_SALT must be configured for branch commit signing")

        backend, r, branch = cls._load_branch(branch_id, institution_id=resolved_inst_id)
        if branch.get("status") != "ACTIVE":
            raise ValueError(f"Branch {branch_id} is not active (status={branch.get('status')})")
        cls._check_owner(branch, actor_user_id)
        if (
            expected_policy_revision is not None
            and branch.get("policy_revision") is not None
            and str(expected_policy_revision) != str(branch.get("policy_revision"))
        ):
            raise ValueError("Branch policy revision is stale; recreate branch against current approved policy.")

        entries = [dict(e) for e in branch["entries"]]
        report = ConflictChecker().detect(entries)
        if not entries or not report.is_valid:
            raise ValueError(
                f"Branch promotion aborted: candidate contains {report.total_hard_violations} hard violation(s)."
            )

        canonical_str = cls._canonical_digest_payload(entries)
        digest = hmac.new(resolved_salt.encode("utf-8"), canonical_str.encode("utf-8"), hashlib.sha256).hexdigest()

        if backend == "redis" and r is not None:
            r.delete(cls._redis_key(resolved_inst_id, branch_id))
            r.srem(cls._redis_index_key(resolved_inst_id), branch_id)
        else:
            with cls._lock:
                cls._branches.pop(branch_id, None)

        return {
            "status": "VALIDATED_EPHEMERAL_READY_FOR_COMMIT",
            "persisted_to_db": False,
            "storage_backend": backend,
            "branch_id": branch_id,
            "institution_id": resolved_inst_id,
            "master_version_id": branch["master_version_id"],
            "total_entries": len(entries),
            "mutations_promoted": int(branch.get("mutation_count") or 0),
            "cryptographic_proof_hmac": digest,
        }

    @classmethod
    def get_branch(cls, branch_id: str, institution_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        try:
            resolved_inst_id = cls._resolve_tenant_id(explicit=institution_id)
            _backend, _r, branch = cls._load_branch(branch_id, institution_id=resolved_inst_id)
            return deepcopy(branch)
        except ValueError:
            return None

    @classmethod
    def clear_branches(cls, institution_id: Optional[int] = None) -> None:
        resolved_inst_id = cls._resolve_tenant_id(explicit=institution_id)
        backend, r = cls._resolve_backend()
        if backend == "redis" and r is not None:
            idx_key = cls._redis_index_key(resolved_inst_id)
            members = list(r.smembers(idx_key) or [])
            if members:
                r.delete(*[cls._redis_key(resolved_inst_id, m) for m in members])
            r.delete(idx_key)
        else:
            with cls._lock:
                for k in [k for k, v in cls._branches.items() if int(v.get("institution_id") or 0) == resolved_inst_id]:
                    cls._branches.pop(k, None)
