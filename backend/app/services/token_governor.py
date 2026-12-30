"""Distributed-capable Token Spend Governor & Cost Circuit Breaker (NEW-51 / UE-05).

Uses Redis Lua-atomic scripts (reusing existing ``settings.REDIS_URL``) so hard
token/cost/call ceilings and single-probe ``HALF_OPEN`` circuit recovery are
enforced consistently across multiple FastAPI/Celery workers.

Falls back cleanly to a thread-safe in-memory store ONLY when Redis is
unavailable AND ``TOKEN_GOVERNOR_REQUIRE_REDIS`` is not set to ``true``; reports
``backend_mode`` explicitly so callers never mistake local state for a
distributed guarantee.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from enum import Enum
from typing import Any, Dict, Optional, Tuple

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class CircuitState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


MODEL_COSTS_PER_1M = {
    "gemini-3.5-flash": {"input": 0.075, "output": 0.30},
    "gemini-3.5-flash-lite": {"input": 0.0375, "output": 0.15},
    "gemini-3.6-flash": {"input": 0.075, "output": 0.30},
    "gemini-1.5-pro": {"input": 1.25, "output": 5.00},
    "gemini-1.5-flash": {"input": 0.075, "output": 0.30},
    "default": {"input": 0.10, "output": 0.40},
}


class SessionSpendRecord(BaseModel):
    session_id: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    reserved_tokens: int = 0
    estimated_cost_usd: float = 0.0
    call_count: int = 0
    half_open_probe_in_flight: bool = False
    state: CircuitState = CircuitState.CLOSED
    last_call_timestamp: float = Field(default_factory=time.time)
    tripped_reason: Optional[str] = None
    trip_timestamp: Optional[float] = None


_LUA_RESERVE = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local est = tonumber(ARGV[2])
local max_tok = tonumber(ARGV[3])
local max_cost = tonumber(ARGV[4])
local max_calls = tonumber(ARGV[5])
local cooldown = tonumber(ARGV[6])

local state = redis.call('HGET', key, 'state') or 'CLOSED'
local total_tok = tonumber(redis.call('HGET', key, 'total_tokens') or '0')
local res_tok = tonumber(redis.call('HGET', key, 'reserved_tokens') or '0')
local cost = tonumber(redis.call('HGET', key, 'estimated_cost_usd') or '0')
local calls = tonumber(redis.call('HGET', key, 'call_count') or '0')
local trip_ts = tonumber(redis.call('HGET', key, 'trip_timestamp') or '0')
local trip_reason = redis.call('HGET', key, 'tripped_reason') or ''
local probe_in_flight = redis.call('HGET', key, 'half_open_probe_in_flight') or '0'

if state == 'OPEN' then
    if trip_ts > 0 and (now - trip_ts) >= cooldown then
        state = 'HALF_OPEN'
        probe_in_flight = '0'
        redis.call('HSET', key, 'state', 'HALF_OPEN', 'half_open_probe_in_flight', '0')
    else
        return {0, 'CIRCUIT_BREAKER_OPEN: ' .. trip_reason}
    end
end

if state == 'HALF_OPEN' then
    if probe_in_flight == '1' then
        return {0, 'CIRCUIT_BREAKER_HALF_OPEN_PROBE_IN_FLIGHT'}
    end
    redis.call('HSET', key, 'half_open_probe_in_flight', '1',
               'reserved_tokens', tostring(res_tok + est),
               'call_count', tostring(calls + 1),
               'last_call_timestamp', tostring(now))
    redis.call('EXPIRE', key, 86400)
    return {1, ''}
end

if (total_tok + res_tok + est) > max_tok then
    local r = 'Token budget exceeded (' .. tostring(total_tok) .. '+' .. tostring(res_tok) .. '+~' .. tostring(est) .. '>' .. tostring(max_tok) .. ')'
    redis.call('HSET', key, 'state', 'OPEN', 'half_open_probe_in_flight', '0', 'tripped_reason', r, 'trip_timestamp', tostring(now))
    redis.call('EXPIRE', key, 86400)
    return {0, 'CIRCUIT_BREAKER_OPEN: ' .. r}
end
if cost >= max_cost then
    local r = 'Cost budget exceeded ($' .. string.format('%.4f', cost) .. '>=$' .. string.format('%.4f', max_cost) .. ')'
    redis.call('HSET', key, 'state', 'OPEN', 'half_open_probe_in_flight', '0', 'tripped_reason', r, 'trip_timestamp', tostring(now))
    redis.call('EXPIRE', key, 86400)
    return {0, 'CIRCUIT_BREAKER_OPEN: ' .. r}
end
if calls >= max_calls then
    local r = 'Max LLM call limit reached (' .. tostring(calls) .. '>=' .. tostring(max_calls) .. ')'
    redis.call('HSET', key, 'state', 'OPEN', 'half_open_probe_in_flight', '0', 'tripped_reason', r, 'trip_timestamp', tostring(now))
    redis.call('EXPIRE', key, 86400)
    return {0, 'CIRCUIT_BREAKER_OPEN: ' .. r}
end

redis.call('HSET', key,
           'state', 'CLOSED',
           'reserved_tokens', tostring(res_tok + est),
           'call_count', tostring(calls + 1),
           'last_call_timestamp', tostring(now))
redis.call('EXPIRE', key, 86400)
return {1, ''}
"""


def _get_sync_redis() -> Optional[Any]:
    try:
        import redis
        from app.core.config import settings
        url = os.getenv("REDIS_URL") or getattr(settings, "REDIS_URL", None)
        if not url:
            return None
        client = redis.Redis.from_url(url, socket_connect_timeout=0.5, socket_timeout=0.5, decode_responses=True)
        client.ping()
        return client
    except Exception:
        return None


class TokenSpendGovernor:
    """Thread-safe + Redis-backed distributed Token Spend Governor."""

    DEFAULT_MAX_TOKENS_PER_SESSION: int = 35_000
    DEFAULT_MAX_COST_USD_PER_SESSION: float = 0.25
    DEFAULT_MAX_CALLS_PER_SESSION: int = 8
    DEFAULT_COOLDOWN_SECONDS: float = 60.0

    _lock = threading.RLock()
    _session_records: Dict[str, SessionSpendRecord] = {}
    _redis_client: Optional[Any] = None
    _redis_checked_at: float = 0.0

    def __init__(
        self,
        max_tokens: int = DEFAULT_MAX_TOKENS_PER_SESSION,
        max_cost_usd: float = DEFAULT_MAX_COST_USD_PER_SESSION,
        max_calls: int = DEFAULT_MAX_CALLS_PER_SESSION,
        cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
        redis_client: Optional[Any] = None,
    ):
        self.max_tokens = max_tokens
        self.max_cost_usd = max_cost_usd
        self.max_calls = max_calls
        self.cooldown_seconds = cooldown_seconds
        self._explicit_redis = redis_client

    def _redis(self) -> Optional[Any]:
        if self._explicit_redis is not None:
            return self._explicit_redis
        if os.getenv("TOKEN_GOVERNOR_DISABLE_REDIS", "false").strip().lower() == "true":
            return None
        now = time.monotonic()
        with self._lock:
            if TokenSpendGovernor._redis_client is not None:
                return TokenSpendGovernor._redis_client
            if now - TokenSpendGovernor._redis_checked_at < 5.0:
                return None
            TokenSpendGovernor._redis_checked_at = now
            TokenSpendGovernor._redis_client = _get_sync_redis()
            return TokenSpendGovernor._redis_client

    @property
    def backend_mode(self) -> str:
        return "redis" if self._redis() is not None else "in_memory_single_process"

    @staticmethod
    def _redis_key(session_id: str) -> str:
        return f"tt:token_gov:{session_id}"

    @classmethod
    def get_session_record(cls, session_id: str) -> SessionSpendRecord:
        with cls._lock:
            if session_id not in cls._session_records:
                cls._session_records[session_id] = SessionSpendRecord(session_id=session_id)
            return cls._session_records[session_id]

    @classmethod
    def reset_session(cls, session_id: str) -> None:
        with cls._lock:
            cls._session_records.pop(session_id, None)
            if cls._redis_client is not None:
                try:
                    cls._redis_client.delete(cls._redis_key(session_id))
                except Exception:
                    pass

    @classmethod
    def clear_all(cls) -> None:
        with cls._lock:
            cls._session_records.clear()

    def check_can_execute(
        self,
        session_id: str,
        estimated_tokens: int = 1000,
        *,
        reserve: bool = False,
    ) -> Tuple[bool, Optional[str]]:
        est = max(0, int(estimated_tokens))
        require_redis = os.getenv("TOKEN_GOVERNOR_REQUIRE_REDIS", "false").strip().lower() == "true"
        r = self._redis()
        if r is not None and reserve:
            try:
                res = r.eval(
                    _LUA_RESERVE,
                    1,
                    self._redis_key(session_id),
                    time.time(),
                    est,
                    self.max_tokens,
                    self.max_cost_usd,
                    self.max_calls,
                    self.cooldown_seconds,
                )
                return bool(int(res[0])), (str(res[1]) or None)
            except Exception as exc:
                TokenSpendGovernor._redis_client = None
                logger.warning("[TokenSpendGovernor] Redis reserve failed (%s)", exc)
                if require_redis:
                    return False, "CIRCUIT_BREAKER_UNAVAILABLE: distributed Redis governor unreachable"
        elif r is None and require_redis:
            return False, "CIRCUIT_BREAKER_UNAVAILABLE: distributed Redis governor required but unreachable"

        with self._lock:
            record = self.get_session_record(session_id)
            now = time.time()

            if record.state == CircuitState.OPEN:
                if record.trip_timestamp and (now - record.trip_timestamp) >= self.cooldown_seconds:
                    record.state = CircuitState.HALF_OPEN
                    record.half_open_probe_in_flight = False
                else:
                    return False, f"CIRCUIT_BREAKER_OPEN: {record.tripped_reason}"

            if record.state == CircuitState.HALF_OPEN:
                if record.half_open_probe_in_flight:
                    return False, "CIRCUIT_BREAKER_HALF_OPEN_PROBE_IN_FLIGHT"
                if reserve:
                    record.half_open_probe_in_flight = True
                    record.reserved_tokens += est
                    record.call_count += 1
                    record.last_call_timestamp = now
                return True, None

            projected_tokens = record.total_tokens + record.reserved_tokens + est
            if projected_tokens > self.max_tokens:
                self._trip_circuit(
                    record,
                    f"Token budget exceeded ({record.total_tokens} + {record.reserved_tokens} + ~{est} > {self.max_tokens} cap)",
                )
                return False, f"CIRCUIT_BREAKER_OPEN: {record.tripped_reason}"

            if record.estimated_cost_usd >= self.max_cost_usd:
                self._trip_circuit(
                    record,
                    f"Cost budget exceeded (${record.estimated_cost_usd:.4f} >= ${self.max_cost_usd:.4f} cap)",
                )
                return False, f"CIRCUIT_BREAKER_OPEN: {record.tripped_reason}"

            if record.call_count >= self.max_calls:
                self._trip_circuit(
                    record,
                    f"Max LLM call limit reached ({record.call_count} >= {self.max_calls} calls)",
                )
                return False, f"CIRCUIT_BREAKER_OPEN: {record.tripped_reason}"

            if reserve:
                record.reserved_tokens += est
                record.call_count += 1
                record.last_call_timestamp = now
            return True, None

    def release_failed_attempt(
        self,
        session_id: str,
        reserved_tokens: int = 0,
        *,
        reason: str = "Upstream LLM call failed",
    ) -> None:
        res_tok = max(0, int(reserved_tokens))
        r = self._redis()
        if r is not None:
            try:
                key = self._redis_key(session_id)
                cur_res = int(r.hget(key, "reserved_tokens") or 0)
                state = r.hget(key, "state") or "CLOSED"
                updates: Dict[str, Any] = {"reserved_tokens": str(max(0, cur_res - res_tok))}
                if state == "HALF_OPEN":
                    updates["state"] = "OPEN"
                    updates["half_open_probe_in_flight"] = "0"
                    updates["tripped_reason"] = f"HALF_OPEN probe failed: {reason}"[:200]
                    updates["trip_timestamp"] = str(time.time())
                r.hset(key, mapping=updates)
                return
            except Exception:
                TokenSpendGovernor._redis_client = None

        with self._lock:
            record = self.get_session_record(session_id)
            record.reserved_tokens = max(0, record.reserved_tokens - res_tok)
            if record.state == CircuitState.HALF_OPEN:
                record.half_open_probe_in_flight = False
                self._trip_circuit(record, f"HALF_OPEN probe failed: {reason}")

    def record_usage(
        self,
        session_id: str,
        prompt_tokens: int,
        completion_tokens: int,
        model_name: str = "gemini-3.5-flash",
        *,
        reserved_tokens: int = 0,
        count_call: bool = True,
    ) -> Dict[str, Any]:
        p_tok = max(0, int(prompt_tokens))
        c_tok = max(0, int(completion_tokens))
        res_tok = max(0, int(reserved_tokens))
        total = p_tok + c_tok
        pricing = MODEL_COSTS_PER_1M.get(model_name, MODEL_COSTS_PER_1M["default"])
        cost = (p_tok * pricing["input"] + c_tok * pricing["output"]) / 1_000_000.0

        r = self._redis()
        if r is not None:
            try:
                key = self._redis_key(session_id)
                cur_total = int(r.hget(key, "total_tokens") or 0) + total
                cur_res = max(0, int(r.hget(key, "reserved_tokens") or 0) - res_tok)
                cur_cost = float(r.hget(key, "estimated_cost_usd") or 0.0) + cost
                cur_calls = int(r.hget(key, "call_count") or 0) + (1 if count_call else 0)
                state = r.hget(key, "state") or "CLOSED"
                updates: Dict[str, Any] = {
                    "total_tokens": str(cur_total),
                    "reserved_tokens": str(cur_res),
                    "estimated_cost_usd": str(cur_cost),
                    "call_count": str(cur_calls),
                    "last_call_timestamp": str(time.time()),
                }
                if state == "HALF_OPEN":
                    state = "CLOSED"
                    updates["state"] = "CLOSED"
                    updates["half_open_probe_in_flight"] = "0"
                if cur_total >= self.max_tokens or cur_cost >= self.max_cost_usd or cur_calls >= self.max_calls:
                    state = "OPEN"
                    updates["state"] = "OPEN"
                    updates["half_open_probe_in_flight"] = "0"
                    updates["trip_timestamp"] = str(time.time())
                    updates["tripped_reason"] = "Post-call distributed ceiling reached"
                r.hset(key, mapping=updates)
                r.expire(key, 86400)
                return {
                    "session_id": session_id,
                    "session_total_tokens": cur_total,
                    "session_cost_usd": round(cur_cost, 6),
                    "session_call_count": cur_calls,
                    "circuit_state": state,
                    "backend_mode": "redis",
                }
            except Exception:
                TokenSpendGovernor._redis_client = None

        with self._lock:
            record = self.get_session_record(session_id)
            record.reserved_tokens = max(0, record.reserved_tokens - res_tok)
            record.prompt_tokens += p_tok
            record.completion_tokens += c_tok
            record.total_tokens += total
            record.estimated_cost_usd += cost
            if count_call:
                record.call_count += 1
            record.last_call_timestamp = time.time()

            if record.state == CircuitState.HALF_OPEN:
                record.half_open_probe_in_flight = False
                record.state = CircuitState.CLOSED

            if record.total_tokens >= self.max_tokens:
                self._trip_circuit(record, f"Post-call token limit reached ({record.total_tokens} >= {self.max_tokens})")
            elif record.estimated_cost_usd >= self.max_cost_usd:
                self._trip_circuit(record, f"Post-call cost limit reached (${record.estimated_cost_usd:.4f} >= ${self.max_cost_usd:.4f})")
            elif record.call_count >= self.max_calls:
                self._trip_circuit(record, f"Post-call call count reached ({record.call_count} >= {self.max_calls})")

            return {
                "session_id": session_id,
                "session_total_tokens": record.total_tokens,
                "session_cost_usd": round(record.estimated_cost_usd, 6),
                "session_call_count": record.call_count,
                "circuit_state": record.state.value,
                "backend_mode": "in_memory_single_process",
            }

    def _trip_circuit(self, record: SessionSpendRecord, reason: str) -> None:
        record.state = CircuitState.OPEN
        record.half_open_probe_in_flight = False
        record.tripped_reason = reason
        record.trip_timestamp = time.time()
        logger.warning("[TokenSpendGovernor] TRIP! Session %s circuit opened: %s.", record.session_id, reason)


token_governor = TokenSpendGovernor()
