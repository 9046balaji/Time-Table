"""Bounded analytics HTTP metrics with a process-local fallback and Redis aggregation."""

import asyncio
import math
from collections import defaultdict, deque
from contextvars import ContextVar
from datetime import date, datetime, timedelta, timezone
from statistics import median
from time import perf_counter
from typing import Any

from sqlalchemy import event

from app.core.database import engine


_SAMPLES: deque[dict[str, Any]] = deque(maxlen=1000)
_PATH_COUNTS: dict[str, int] = defaultdict(int)
_ACTIVE_REQUEST: ContextVar[dict[str, Any] | None] = ContextVar("analytics_request_metrics", default=None)
_METRIC_WRITE_TASKS: set[asyncio.Task[None]] = set()
_KNOWN_ROUTES = frozenset({
    "overview", "space", "faculty", "curriculum", "welfare", "solver",
    "full", "compare", "audit-runs", "root",
})
_ROUTE_LABELS = tuple(
    [f"/api/v1/analytics/{route}" for route in sorted(_KNOWN_ROUTES - {"audit-runs"})]
    + ["/api/v1/analytics/audit-runs/{version_id}", "/api/v1/analytics/other"]
)
_LATENCY_BUCKETS_MS = (5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000)
_RESPONSE_SIZE_BUCKETS_BYTES = (1024, 4096, 16384, 65536, 262144, 1048576, 4194304)
_QUERY_COUNT_BUCKETS = (1, 2, 5, 10, 20, 50, 100)
_SHARED_KEY_PREFIX = "metrics:analytics:request:v1:utc-day:"
_SHARED_KEY_TTL_SECONDS = 8 * 24 * 60 * 60
_SHARED_WRITE_TIMEOUT_SECONDS = 0.05
_SHARED_READ_TIMEOUT_SECONDS = 0.1


def _record_sql_query(*_args: Any, **_kwargs: Any) -> None:
    request = _ACTIVE_REQUEST.get()
    if request is not None:
        request["query_count"] += 1


if not event.contains(engine.sync_engine, "before_cursor_execute", _record_sql_query):
    event.listen(engine.sync_engine, "before_cursor_execute", _record_sql_query)


def record_analytics_cache_result(result: str) -> None:
    """Record bounded cache outcomes for the active analytics request only."""
    request = _ACTIVE_REQUEST.get()
    if request is not None and result in {"redis_hit", "memory_hit", "miss"}:
        request["cache"][result] += 1


def _route_label(path: str) -> str:
    parts = path.rstrip("/").split("/")
    if len(parts) >= 5 and parts[3] == "analytics" and parts[4] == "audit-runs":
        return "/api/v1/analytics/audit-runs/{version_id}"
    if len(parts) >= 4 and parts[3] == "analytics":
        tail = parts[4] if len(parts) > 4 else ""
        return f"/api/v1/analytics/{tail if tail in _KNOWN_ROUTES else 'other'}"
    return "/api/v1/analytics/other"


def _histogram(values: list[float], buckets: tuple[int, ...], unit: str) -> dict[str, Any]:
    """Return a bounded, cumulative histogram snapshot suitable for serialization."""
    ordered_buckets: list[dict[str, int | str]] = [
        {"le": boundary, "count": sum(value <= boundary for value in values)}
        for boundary in buckets
    ]
    ordered_buckets.append({"le": "+Inf", "count": len(values)})
    return {
        "unit": unit,
        "buckets": ordered_buckets,
        "count": len(values),
        "sum": round(sum(values), 3),
    }


def _metric_day_keys(today: date | None = None) -> list[str]:
    """Return the current and preceding six UTC-day Redis keys, oldest first."""
    current_day = today or datetime.now(timezone.utc).date()
    return [
        _SHARED_KEY_PREFIX + (current_day - timedelta(days=offset)).isoformat()
        for offset in reversed(range(7))
    ]


def _metric_field(route: str, metric: str, bucket: str) -> str:
    """Create a field using only an allowlisted route and fixed metric labels."""
    safe_route = route if route in _ROUTE_LABELS else "/api/v1/analytics/other"
    return f"{safe_route}|{metric}|{bucket}"


def _counter_updates(sample: dict[str, Any]) -> dict[str, int]:
    """Map one event to a finite set of Redis hash counters."""
    route = sample.get("route")
    if route not in _ROUTE_LABELS:
        route = "/api/v1/analytics/other"

    latency_ms = max(0, int(round(float(sample.get("latency_ms", 0)))))
    response_bytes = max(0, int(sample.get("response_bytes", 0)))
    query_count = max(0, int(sample.get("query_count", 0)))
    status_code = int(sample.get("status_code", 500))
    status_class = f"{status_code // 100}xx" if 100 <= status_code <= 599 else "other"
    values: dict[tuple[str, str], int] = {
        ("requests", "total"): 1,
        ("latency_sum", "ms"): latency_ms,
        ("response_sum", "bytes"): response_bytes,
        ("query_sum", "count"): query_count,
        ("status", status_class): 1,
    }
    for name, value, boundaries in (
        ("latency_le_ms", latency_ms, _LATENCY_BUCKETS_MS),
        ("response_le_bytes", response_bytes, _RESPONSE_SIZE_BUCKETS_BYTES),
        ("queries_le", query_count, _QUERY_COUNT_BUCKETS),
    ):
        for boundary in boundaries:
            if value <= boundary:
                values[(name, str(boundary))] = 1
        values[(name, "inf")] = 1

    cache = sample.get("cache", {})
    for cache_result in ("redis_hit", "memory_hit", "miss"):
        count = max(0, int(cache.get(cache_result, 0))) if isinstance(cache, dict) else 0
        if count:
            values[("cache", cache_result)] = count

    return {
        _metric_field(route, metric, bucket): amount
        for (metric, bucket), amount in values.items()
    }


def _schedule_shared_write(sample: dict[str, Any]) -> None:
    """Schedule a bounded best-effort Redis write after request data is captured."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # Middleware may be exercised without a running loop in a host shutdown edge.
        return
    task = loop.create_task(_persist_shared_sample(dict(sample)))
    _METRIC_WRITE_TASKS.add(task)
    task.add_done_callback(_METRIC_WRITE_TASKS.discard)


async def _persist_shared_sample(sample: dict[str, Any]) -> None:
    """Write one sample to shared daily counters without affecting the request."""
    try:
        from app.core.redis_cache import RedisCacheManager

        client = RedisCacheManager.get_client()
        if client is None:
            return
        key = _SHARED_KEY_PREFIX + datetime.now(timezone.utc).date().isoformat()
        pipeline = client.pipeline(transaction=True)
        for field, amount in _counter_updates(sample).items():
            pipeline.hincrby(key, field, amount)
        pipeline.expire(key, _SHARED_KEY_TTL_SECONDS)
        await asyncio.wait_for(pipeline.execute(), timeout=_SHARED_WRITE_TIMEOUT_SECONDS)
    except Exception:
        # Telemetry is best-effort; Redis failure must never alter request results.
        return


async def flush_shared_metric_writes() -> None:
    """Wait for currently scheduled metric writes; intended for tests and shutdown hooks."""
    tasks = tuple(_METRIC_WRITE_TASKS)
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


class AnalyticsRequestMetricsMiddleware:
    """Capture bounded-cardinality latency, status and response-size samples."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope.get("type") != "http" or not path.startswith("/api/v1/analytics"):
            await self.app(scope, receive, send)
            return

        route = _route_label(path)
        started = perf_counter()
        size_bytes = 0
        status_code = 500
        request_metrics: dict[str, Any] = {
            "query_count": 0,
            "cache": {"redis_hit": 0, "memory_hit": 0, "miss": 0},
        }
        token = _ACTIVE_REQUEST.set(request_metrics)

        async def measured_send(message):
            nonlocal size_bytes, status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
            elif message["type"] == "http.response.body":
                size_bytes += len(message.get("body", b""))
            await send(message)

        try:
            await self.app(scope, receive, measured_send)
        finally:
            sample = {
                "route": route,
                "status_code": status_code,
                "latency_ms": (perf_counter() - started) * 1000,
                "response_bytes": size_bytes,
                "query_count": request_metrics["query_count"],
                "cache": request_metrics["cache"],
            }
            _PATH_COUNTS[route] += 1
            _SAMPLES.append(sample)
            _ACTIVE_REQUEST.reset(token)
            _schedule_shared_write(sample)


def get_analytics_request_metrics() -> dict[str, Any]:
    """Return bounded process-local metrics used when shared Redis is unavailable."""
    result: dict[str, Any] = {}
    for route, request_count in sorted(_PATH_COUNTS.items()):
        samples = [sample for sample in _SAMPLES if sample["route"] == route]
        latencies = sorted(sample["latency_ms"] for sample in samples)
        sizes = [sample["response_bytes"] for sample in samples]
        queries = [sample["query_count"] for sample in samples]
        cache = {key: sum(sample["cache"][key] for sample in samples) for key in ("redis_hit", "memory_hit", "miss")}
        if not latencies:
            continue
        result[route] = {
            "request_count_since_process_start": request_count,
            "rolling_sample_count": len(samples),
            "window": "latest_1000_process_samples",
            "latency_histogram": _histogram(latencies, _LATENCY_BUCKETS_MS, "ms"),
            "latency_ms_p50": round(median(latencies), 2),
            "latency_ms_p95": round(latencies[min(len(latencies) - 1, int((len(latencies) - 1) * 0.95))], 2),
            "percentile_method": "exact_process_sample",
            "response_size_histogram": _histogram(sizes, _RESPONSE_SIZE_BUCKETS_BYTES, "bytes"),
            "response_bytes_mean": round(sum(sizes) / len(sizes), 1),
            "database_query_histogram": _histogram(queries, _QUERY_COUNT_BUCKETS, "queries_per_request"),
            "database_queries_mean": round(sum(queries) / len(samples), 2),
            "cache_outcomes": cache,
            "cache_hit_rate": round((cache["redis_hit"] + cache["memory_hit"]) / sum(cache.values()), 4) if sum(cache.values()) else None,
            "status_codes": {
                str(code): sum(1 for sample in samples if sample["status_code"] == code)
                for code in sorted({sample["status_code"] for sample in samples})
            },
        }
    return {
        "scope": "process_local_fallback_latest_1000_samples",
        "snapshot_at": datetime.now(timezone.utc).isoformat(),
        "routes": result,
    }


def _hash_count(values: dict[str, Any], route: str, metric: str, bucket: str) -> int:
    value = values.get(_metric_field(route, metric, bucket), 0)
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _shared_histogram(
    values: dict[str, Any], route: str, metric: str, boundaries: tuple[int, ...], unit: str, count: int, total: int
) -> dict[str, Any]:
    buckets: list[dict[str, int | str]] = [
        {"le": boundary, "count": _hash_count(values, route, metric, str(boundary))}
        for boundary in boundaries
    ]
    buckets.append({"le": "+Inf", "count": _hash_count(values, route, metric, "inf")})
    # Do not allow malformed Redis state to create non-monotonic buckets or exceed its count.
    previous = 0
    for bucket in buckets:
        bucket["count"] = min(count, max(previous, bucket["count"]))
        previous = bucket["count"]
    buckets[-1]["count"] = count
    return {"unit": unit, "buckets": buckets, "count": count, "sum": total}


def _bucket_percentile(histogram: dict[str, Any], percentile: float) -> float:
    """Return the configured bucket upper bound; overflow uses the largest bound."""
    count = histogram["count"]
    if count <= 0:
        return 0.0
    target = max(1, math.ceil(count * percentile))
    for bucket in histogram["buckets"]:
        if bucket["count"] >= target:
            upper = bucket["le"]
            if upper == "+Inf":
                return float(histogram["buckets"][-2]["le"])
            return float(upper)
    return 0.0


def _shared_route_snapshot(values: dict[str, Any], route: str) -> dict[str, Any] | None:
    count = _hash_count(values, route, "requests", "total")
    if count <= 0:
        return None

    latency = _shared_histogram(
        values, route, "latency_le_ms", _LATENCY_BUCKETS_MS, "ms", count,
        _hash_count(values, route, "latency_sum", "ms"),
    )
    response = _shared_histogram(
        values, route, "response_le_bytes", _RESPONSE_SIZE_BUCKETS_BYTES, "bytes", count,
        _hash_count(values, route, "response_sum", "bytes"),
    )
    queries = _shared_histogram(
        values, route, "queries_le", _QUERY_COUNT_BUCKETS, "queries_per_request", count,
        _hash_count(values, route, "query_sum", "count"),
    )
    cache = {
        name: _hash_count(values, route, "cache", name)
        for name in ("redis_hit", "memory_hit", "miss")
    }
    cache_total = sum(cache.values())
    return {
        "request_count_in_window": count,
        "rolling_sample_count": count,
        "window": "latest_7_utc_days_shared_across_workers",
        "latency_histogram": latency,
        "latency_ms_p50": _bucket_percentile(latency, 0.5),
        "latency_ms_p95": _bucket_percentile(latency, 0.95),
        "percentile_method": "fixed_histogram_bucket_upper_bound",
        "response_size_histogram": response,
        "response_bytes_mean": round(response["sum"] / count, 1),
        "database_query_histogram": queries,
        "database_queries_mean": round(queries["sum"] / count, 2),
        "cache_outcomes": cache,
        "cache_hit_rate": round((cache["redis_hit"] + cache["memory_hit"]) / cache_total, 4) if cache_total else None,
        "status_codes": {
            status_class: _hash_count(values, route, "status", status_class)
            for status_class in ("1xx", "2xx", "3xx", "4xx", "5xx", "other")
            if _hash_count(values, route, "status", status_class)
        },
    }


async def get_analytics_request_metrics_shared() -> dict[str, Any]:
    """Return seven-day Redis aggregates, falling back to the current process safely."""
    try:
        from app.core.redis_cache import RedisCacheManager

        client = RedisCacheManager.get_client()
        if client is None:
            raise RuntimeError("shared telemetry Redis client unavailable")
        keys = _metric_day_keys()
        pipeline = client.pipeline(transaction=False)
        for key in keys:
            pipeline.hgetall(key)
        hashes = await asyncio.wait_for(pipeline.execute(), timeout=_SHARED_READ_TIMEOUT_SECONDS)
        totals: dict[str, int] = defaultdict(int)
        for record in hashes or []:
            if not isinstance(record, dict):
                continue
            for field, value in record.items():
                try:
                    # Accept only known route/field shapes; never expose arbitrary Redis fields.
                    route, metric, bucket = str(field).rsplit("|", 2)
                    if route not in _ROUTE_LABELS:
                        continue
                    safe_field = _metric_field(route, metric, bucket)
                    totals[safe_field] += max(0, int(value))
                except (TypeError, ValueError):
                    continue
        routes = {
            route: snapshot
            for route in _ROUTE_LABELS
            if (snapshot := _shared_route_snapshot(totals, route)) is not None
        }
        if routes:
            return {
                "scope": "shared_redis_rolling_7d",
                "snapshot_at": datetime.now(timezone.utc).isoformat(),
                "routes": routes,
            }
    except Exception:
        # Redis is an optional aggregation layer; local metrics remain usable.
        pass
    fallback = get_analytics_request_metrics()
    fallback["fallback_reason"] = "shared_redis_unavailable_or_empty"
    return fallback
