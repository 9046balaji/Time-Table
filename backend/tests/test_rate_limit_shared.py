"""No-database tests for shared auth rate-limit semantics."""

import time

from starlette.requests import Request
from starlette.responses import Response

from app.core.rate_limit import AuthRateLimiterMiddleware


class SharedRedisStub:
    """Minimal Redis eval stub shared by middleware instances in unit tests."""

    def __init__(self):
        self.keys = {}

    async def eval(self, script, key_count, *args):
        assert key_count == 2
        failure_key, pending_key, *values = args
        now_ms = time.monotonic() * 1000

        failures = self.keys.setdefault(failure_key, {})
        pending = self.keys.setdefault(pending_key, {})
        if "ZREMRANGEBYSCORE" not in script:
            request_id, is_failure, window_ms = values
            pending.pop(request_id, None)
            if int(is_failure):
                failures[request_id] = now_ms
                self.keys[failure_key] = {
                    name: stamp for name, stamp in failures.items()
                    if stamp > now_ms - int(window_ms)
                }
            return 1

        window_ms, limit, member, in_flight_limit = values
        window_ms, limit, in_flight_limit = int(window_ms), int(limit), int(in_flight_limit)
        failures = {name: stamp for name, stamp in failures.items() if stamp > now_ms - window_ms}
        pending = {name: stamp for name, stamp in pending.items() if stamp > now_ms - window_ms}
        self.keys[failure_key] = failures
        self.keys[pending_key] = pending
        if len(failures) >= limit:
            oldest = min(failures.values())
            retry = max(1, int((oldest + window_ms - now_ms + 999) // 1000))
            return [0, retry]
        if len(pending) >= in_flight_limit:
            return [0, 1]
        pending[member] = now_ms
        return [1, 0]


def _request(ip: str) -> Request:
    return Request(
        scope={
            "type": "http",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/auth/login",
            "query_string": b"",
            "headers": [(b"x-real-ip", ip.encode("ascii"))],
            "client": ("172.18.0.2", 80),
            "server": ("test", 80),
        }
    )


async def test_auth_failure_limit_is_shared_across_middleware_instances(monkeypatch):
    from app.core.redis_cache import RedisCacheManager

    shared_redis = SharedRedisStub()
    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(lambda: shared_redis))
    first_worker = AuthRateLimiterMiddleware(None, max_requests=2, window_seconds=60)
    second_worker = AuthRateLimiterMiddleware(None, max_requests=2, window_seconds=60)

    async def fail_auth(request):
        return Response(status_code=401)

    assert (await first_worker.dispatch(_request("203.0.113.8"), fail_auth)).status_code == 401
    assert (await first_worker.dispatch(_request("203.0.113.8"), fail_auth)).status_code == 401

    blocked = await second_worker.dispatch(_request("203.0.113.8"), fail_auth)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.headers["content-type"].startswith("application/json")
    assert blocked.body

    # A different source IP receives an independent budget.
    independent = await second_worker.dispatch(_request("203.0.113.9"), fail_auth)
    assert independent.status_code == 401


async def test_successful_logins_release_nat_reservations(monkeypatch):
    from app.core.redis_cache import RedisCacheManager

    shared_redis = SharedRedisStub()
    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(lambda: shared_redis))
    limiter = AuthRateLimiterMiddleware(None, max_requests=2, window_seconds=60)

    async def success(request):
        return Response(status_code=200)

    async def fail_auth(request):
        return Response(status_code=401)

    # Many ordinary successful users can share a NAT IP without spending
    # the failure budget.
    for _ in range(12):
        response = await limiter.dispatch(_request("203.0.113.10"), success)
        assert response.status_code == 200

    assert (await limiter.dispatch(_request("203.0.113.10"), fail_auth)).status_code == 401
    assert (await limiter.dispatch(_request("203.0.113.10"), fail_auth)).status_code == 401
    assert (await limiter.dispatch(_request("203.0.113.10"), fail_auth)).status_code == 429


async def test_concurrent_successes_behind_nat_do_not_spend_failure_budget(monkeypatch):
    import asyncio

    from app.core.redis_cache import RedisCacheManager

    shared_redis = SharedRedisStub()
    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(lambda: shared_redis))
    limiter = AuthRateLimiterMiddleware(None, max_requests=2, window_seconds=60)

    async def success(request):
        await asyncio.sleep(0)
        return Response(status_code=200)

    responses = await asyncio.gather(*(
        limiter.dispatch(_request("203.0.113.11"), success) for _ in range(40)
    ))
    assert all(response.status_code == 200 for response in responses)
