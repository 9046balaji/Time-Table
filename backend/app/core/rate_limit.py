import asyncio
import hashlib
import ipaddress
import logging
import secrets
import time
from typing import Dict, Tuple, List
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)


def get_client_ip(request: Request) -> str:
    """
    Use Nginx's overwritten X-Real-IP header or the direct peer address.

    The application is only exposed through the internal Compose network. Nginx
    replaces X-Real-IP with its TCP peer address. X-Forwarded-For is deliberately
    ignored because it may contain client-supplied values when proxies append it.
    """
    real_ip = request.headers.get("x-real-ip")
    if real_ip and real_ip.strip():
        try:
            return ipaddress.ip_address(real_ip.strip()).compressed
        except ValueError:
            pass
    return request.client.host if request.client else "127.0.0.1"


class SolverRateLimiterMiddleware(BaseHTTPMiddleware):
    """
    Sliding-window token bucket rate limiter for solver trigger endpoints.
    Protects CPU/OR-Tools pools from concurrent exhaustion (RFC 6585 compliance).
    Default: max 10 solver runs per 60 seconds per IP.
    """

    def __init__(self, app, max_requests: int = 10, window_seconds: int = 60):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.requests_log: Dict[str, List[float]] = {}

    def _clean_old_requests(self, client_ip: str, now: float) -> List[float]:
        cutoff = now - self.window_seconds
        current = [t for t in self.requests_log.get(client_ip, []) if t > cutoff]
        self.requests_log[client_ip] = current
        return current

    def is_rate_limited(self, client_ip: str) -> Tuple[bool, int]:
        """Checks if client has exceeded the rate limit. Returns (is_limited, retry_after)."""
        now = time.time()
        active = self._clean_old_requests(client_ip, now)
        if len(active) >= self.max_requests:
            oldest = active[0]
            retry_after = max(1, int(self.window_seconds - (now - oldest)))
            return True, retry_after
        active.append(now)
        self.requests_log[client_ip] = active
        return False, 0

    def reset(self):
        """Clears rate limit state (useful in test teardown)."""
        self.requests_log.clear()

    async def dispatch(self, request: Request, call_next):
        # Only rate limit POST requests to solver trigger endpoints
        path = request.url.path
        if request.method == "POST" and ("/solve" in path and not path.endswith("/abort")):
            client_ip = get_client_ip(request)
            tenant_id = getattr(request.state, "institution_id", None) or request.headers.get("x-institution-id")
            bucket_key = f"tenant:{tenant_id}:{client_ip}" if tenant_id else client_ip
            limited, retry_after = self.is_rate_limited(bucket_key)
            if limited:
                return JSONResponse(
                    status_code=429,
                    content={
                        "type": "urn:timetable:errors:rate-limit-exceeded",
                        "title": "Too Many Requests",
                        "status": 429,
                        "code": "SOLVER_RATE_LIMIT_EXCEEDED",
                        "detail": f"Solver request rate limit exceeded ({self.max_requests} runs / {self.window_seconds}s). Retry after {retry_after} seconds.",
                        "retry_after": retry_after
                    },
                    headers={"Retry-After": str(retry_after)}
                )

        return await call_next(request)

class AuthRateLimiterMiddleware(BaseHTTPMiddleware):
    """
    Shared sliding-window limit for failed authentication attempts.

    Redis atomically coordinates API processes. Successful authentication does
    not consume a failure slot, which avoids penalizing legitimate users behind
    a shared NAT. A process-local fallback preserves availability if Redis is
    unavailable, with the documented limitation that it is not cross-process.
    """

    _RESERVE_SCRIPT = """
    local clock = redis.call('TIME')
    local now_ms = tonumber(clock[1]) * 1000 + math.floor(tonumber(clock[2]) / 1000)
    local window_ms = tonumber(ARGV[1])
    local failure_limit = tonumber(ARGV[2])
    local in_flight_limit = tonumber(ARGV[4])
    redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now_ms - window_ms)
    redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', now_ms - window_ms)
    local failures = redis.call('ZCARD', KEYS[1])
    if failures >= failure_limit then
        local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
        local retry = math.max(1, math.ceil((tonumber(oldest[2]) + window_ms - now_ms) / 1000))
        return {0, retry}
    end
    if redis.call('ZCARD', KEYS[2]) >= in_flight_limit then
        return {0, 1}
    end
    redis.call('ZADD', KEYS[2], now_ms, ARGV[3])
    redis.call('PEXPIRE', KEYS[2], window_ms)
    return {1, 0}
    """
    _FINALIZE_SCRIPT = """
    local clock = redis.call('TIME')
    local now_ms = tonumber(clock[1]) * 1000 + math.floor(tonumber(clock[2]) / 1000)
    local window_ms = tonumber(ARGV[3])
    redis.call('ZREM', KEYS[2], ARGV[1])
    if ARGV[2] == '1' then
        redis.call('ZADD', KEYS[1], now_ms, ARGV[1])
        redis.call('PEXPIRE', KEYS[1], window_ms)
    end
    return 1
    """

    def __init__(self, app, max_requests: int = 20, window_seconds: int = 60, max_in_flight: int = 200):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_in_flight = max_in_flight
        # Retained for direct unit-test/manual failure recording compatibility.
        self.requests_log: Dict[str, List[float]] = {}
        self._pending: Dict[str, Dict[str, float]] = {}
        self._local_lock = asyncio.Lock()

    def _clean_old_requests(self, client_ip: str, now: float) -> List[float]:
        cutoff = now - self.window_seconds
        current = [t for t in self.requests_log.get(client_ip, []) if t > cutoff]
        self.requests_log[client_ip] = current
        return current

    def is_rate_limited(self, client_ip: str) -> Tuple[bool, int]:
        """Checks if client has exceeded the authentication rate limit. Returns (is_limited, retry_after)."""
        now = time.monotonic()
        active = self._clean_old_requests(client_ip, now)
        if len(active) >= self.max_requests:
            oldest = active[0]
            retry_after = max(1, int(self.window_seconds - (now - oldest)))
            return True, retry_after
        active.append(now)
        self.requests_log[client_ip] = active
        return False, 0

    def reset(self):
        """Clears authentication rate limit state (useful in test teardown)."""
        self.requests_log.clear()
        self._pending.clear()

    @staticmethod
    def _redis_keys(client_ip: str) -> Tuple[str, str]:
        digest = hashlib.sha256(client_ip.encode("utf-8")).hexdigest()
        prefix = f"auth:rate-limit:v1:{digest}"
        return f"{prefix}:failures", f"{prefix}:in-flight"

    @staticmethod
    def _redis_client():
        # Reuse the application's Redis pool rather than create a second pool.
        from app.core.redis_cache import RedisCacheManager

        return RedisCacheManager.get_client()

    async def _local_reserve(self, client_ip: str, request_id: str) -> Tuple[bool, int]:
        async with self._local_lock:
            now = time.monotonic()
            active = self._clean_old_requests(client_ip, now)
            pending = self._pending.setdefault(client_ip, {})
            cutoff = now - self.window_seconds
            pending = {key: stamp for key, stamp in pending.items() if stamp > cutoff}
            self._pending[client_ip] = pending
            if len(active) >= self.max_requests:
                oldest = active[0]
                retry = max(1, int(self.window_seconds - (now - oldest) + 0.999))
                return True, retry
            if len(pending) >= self.max_in_flight:
                return True, 1
            pending[request_id] = now
            return False, 0

    async def _reserve(self, client_ip: str, request_id: str) -> Tuple[bool, int, str]:
        try:
            redis = self._redis_client()
            if redis is not None:
                failure_key, in_flight_key = self._redis_keys(client_ip)
                allowed, retry = await redis.eval(
                    self._RESERVE_SCRIPT,
                    2,
                    failure_key,
                    in_flight_key,
                    self.window_seconds * 1000,
                    self.max_requests,
                    request_id,
                    self.max_in_flight,
                )
                return not bool(int(allowed)), int(retry), "redis"
        except Exception as exc:
            logger.warning("Shared auth rate limiter unavailable; using process-local fallback: %s", type(exc).__name__)

        limited, retry = await self._local_reserve(client_ip, request_id)
        return limited, retry, "local"

    async def _finalize(self, client_ip: str, request_id: str, status_code: int, backend: str) -> None:
        if backend == "redis":
            try:
                redis = self._redis_client()
                if redis is not None:
                    failure_key, in_flight_key = self._redis_keys(client_ip)
                    await redis.eval(
                        self._FINALIZE_SCRIPT,
                        2,
                        failure_key,
                        in_flight_key,
                        request_id,
                        int(status_code == 401),
                        self.window_seconds * 1000,
                    )
            except Exception as exc:
                logger.warning("Could not release successful auth rate-limit reservation: %s", type(exc).__name__)
            return

        async with self._local_lock:
            pending = self._pending.get(client_ip, {})
            stamp = pending.pop(request_id, None)
            if stamp is not None and status_code == 401:
                self.requests_log.setdefault(client_ip, []).append(time.monotonic())

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if request.method == "POST" and ("/auth/login" in path or "/auth/token" in path):
            client_ip = get_client_ip(request)
            request_id = secrets.token_urlsafe(18)
            limited, retry_after, backend = await self._reserve(client_ip, request_id)
            if limited:
                return JSONResponse(
                    status_code=429,
                    content={
                        "type": "urn:timetable:errors:auth-rate-limit-exceeded",
                        "title": "Too Many Authentication Requests",
                        "status": 429,
                        "code": "AUTH_RATE_LIMIT_EXCEEDED",
                        "detail": f"Too many authentication attempts ({self.max_requests} attempts / {self.window_seconds}s). Please retry after {retry_after} seconds.",
                        "retry_after": retry_after,
                    },
                    headers={"Retry-After": str(retry_after)},
                )
            try:
                response = await call_next(request)
            except Exception:
                await self._finalize(client_ip, request_id, 500, backend)
                raise
            await self._finalize(client_ip, request_id, response.status_code, backend)
            return response

        return await call_next(request)

