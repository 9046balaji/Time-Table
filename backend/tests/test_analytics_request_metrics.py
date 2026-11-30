from app.core import analytics_request_metrics
from app.core.analytics_request_metrics import AnalyticsRequestMetricsMiddleware
from app.core.redis_cache import RedisCacheManager
import json
from datetime import date


class _FakeRedisPipeline:
    def __init__(self, client, transaction=True):
        self.client = client
        self.commands = []

    def hincrby(self, key, field, amount):
        self.commands.append(("hincrby", key, field, amount))
        return self

    def expire(self, key, ttl):
        self.commands.append(("expire", key, ttl))
        return self

    def hgetall(self, key):
        self.commands.append(("hgetall", key))
        return self

    async def execute(self):
        results = []
        for command in self.commands:
            if command[0] == "hincrby":
                _, key, field, amount = command
                bucket = self.client.hashes.setdefault(key, {})
                bucket[field] = int(bucket.get(field, 0)) + amount
                results.append(bucket[field])
            elif command[0] == "expire":
                _, key, ttl = command
                self.client.ttls[key] = ttl
                results.append(True)
            else:
                _, key = command
                results.append(dict(self.client.hashes.get(key, {})))
        return results


class _FakeRedis:
    def __init__(self):
        self.hashes = {}
        self.ttls = {}

    def pipeline(self, transaction=True):
        return _FakeRedisPipeline(self, transaction=transaction)


async def test_analytics_metrics_middleware_keeps_version_ids_out_of_labels(monkeypatch):
    analytics_request_metrics._SAMPLES.clear()
    analytics_request_metrics._PATH_COUNTS.clear()
    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(lambda: None))

    async def endpoint(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok", "more_body": False})

    captured = []
    async def send(message):
        captured.append(message)

    middleware = AnalyticsRequestMetricsMiddleware(endpoint)
    await middleware(
        {"type": "http", "path": "/api/v1/analytics/audit-runs/12345", "method": "GET"},
        lambda: None,
        send,
    )
    await analytics_request_metrics.flush_shared_metric_writes()

    metrics = analytics_request_metrics.get_analytics_request_metrics()
    route = metrics["routes"]["/api/v1/analytics/audit-runs/{version_id}"]
    assert route["rolling_sample_count"] == 1
    assert route["response_bytes_mean"] == 2
    assert "12345" not in str(metrics)
    assert metrics["scope"] == "process_local_fallback_latest_1000_samples"
    assert json.loads(json.dumps(metrics))["snapshot_at"]
    assert len(captured) == 2


async def test_analytics_metrics_include_bounded_query_and_cache_observations(monkeypatch):
    analytics_request_metrics._SAMPLES.clear()
    analytics_request_metrics._PATH_COUNTS.clear()
    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(lambda: None))

    async def endpoint(scope, receive, send):
        analytics_request_metrics._record_sql_query()
        analytics_request_metrics._record_sql_query()
        analytics_request_metrics.record_analytics_cache_result("redis_hit")
        analytics_request_metrics.record_analytics_cache_result("miss")
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok", "more_body": False})

    async def send(_message):
        return None

    middleware = AnalyticsRequestMetricsMiddleware(endpoint)
    await middleware(
        {"type": "http", "path": "/api/v1/analytics/full", "method": "GET"},
        lambda: None,
        send,
    )
    await analytics_request_metrics.flush_shared_metric_writes()

    route = analytics_request_metrics.get_analytics_request_metrics()["routes"]["/api/v1/analytics/full"]
    assert route["database_queries_mean"] == 2
    assert route["cache_outcomes"] == {"redis_hit": 1, "memory_hit": 0, "miss": 1}
    assert route["cache_hit_rate"] == 0.5
    assert route["latency_histogram"]["unit"] == "ms"
    assert route["latency_histogram"]["count"] == 1
    assert route["latency_histogram"]["buckets"][-1] == {"le": "+Inf", "count": 1}
    assert route["response_size_histogram"]["unit"] == "bytes"
    assert route["database_query_histogram"]["buckets"][-1] == {"le": "+Inf", "count": 1}


def test_analytics_metrics_use_fixed_buckets_and_allowlisted_route_labels():
    assert analytics_request_metrics._histogram([2, 8, 11], (5, 10), "ms") == {
        "unit": "ms",
        "buckets": [
            {"le": 5, "count": 1},
            {"le": 10, "count": 2},
            {"le": "+Inf", "count": 3},
        ],
        "count": 3,
        "sum": 21,
    }
    assert analytics_request_metrics._route_label("/api/v1/analytics/full") == "/api/v1/analytics/full"
    assert analytics_request_metrics._route_label("/api/v1/analytics/private-tenant-42") == "/api/v1/analytics/other"


async def test_shared_analytics_metrics_aggregate_multiple_workers_without_identifiers(monkeypatch):
    analytics_request_metrics._SAMPLES.clear()
    analytics_request_metrics._PATH_COUNTS.clear()
    fake_redis = _FakeRedis()
    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(lambda: fake_redis))

    async def request(version_id):
        async def endpoint(scope, receive, send):
            analytics_request_metrics._record_sql_query()
            analytics_request_metrics._record_sql_query()
            analytics_request_metrics.record_analytics_cache_result("redis_hit")
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok", "more_body": False})

        async def send(_message):
            return None

        middleware = AnalyticsRequestMetricsMiddleware(endpoint)
        await middleware(
            {"type": "http", "path": f"/api/v1/analytics/audit-runs/{version_id}", "method": "GET"},
            lambda: None,
            send,
        )

    await request("12345")
    await request("98765")
    await analytics_request_metrics.flush_shared_metric_writes()

    metrics = await analytics_request_metrics.get_analytics_request_metrics_shared()
    route = metrics["routes"]["/api/v1/analytics/audit-runs/{version_id}"]
    assert metrics["scope"] == "shared_redis_rolling_7d"
    assert route["rolling_sample_count"] == 2
    assert route["status_codes"] == {"2xx": 2}
    assert route["database_query_histogram"]["count"] == 2
    assert route["database_query_histogram"]["sum"] == 4
    assert route["cache_outcomes"] == {"redis_hit": 2, "memory_hit": 0, "miss": 0}
    assert route["percentile_method"] == "fixed_histogram_bucket_upper_bound"
    assert "12345" not in str(metrics)
    assert "98765" not in str(fake_redis.hashes)
    assert all(ttl == 8 * 24 * 60 * 60 for ttl in fake_redis.ttls.values())


async def test_shared_analytics_metrics_fall_back_if_redis_fails(monkeypatch):
    analytics_request_metrics._SAMPLES.clear()
    analytics_request_metrics._PATH_COUNTS.clear()
    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(lambda: None))

    async def endpoint(scope, receive, send):
        await send({"type": "http.response.start", "status": 503, "headers": []})
        await send({"type": "http.response.body", "body": b"unavailable", "more_body": False})

    async def send(_message):
        return None

    await AnalyticsRequestMetricsMiddleware(endpoint)(
        {"type": "http", "path": "/api/v1/analytics/full", "method": "GET"},
        lambda: None,
        send,
    )
    await analytics_request_metrics.flush_shared_metric_writes()

    fallback = await analytics_request_metrics.get_analytics_request_metrics_shared()
    assert fallback["scope"] == "process_local_fallback_latest_1000_samples"
    assert fallback["fallback_reason"] == "shared_redis_unavailable_or_empty"
    assert fallback["routes"]["/api/v1/analytics/full"]["status_codes"] == {"503": 1}


def test_shared_metrics_query_exact_seven_utc_date_keys():
    keys = analytics_request_metrics._metric_day_keys(date(2026, 11, 29))
    assert len(keys) == 7
    assert keys[0].endswith("2026-11-23")
    assert keys[-1].endswith("2026-11-29")
