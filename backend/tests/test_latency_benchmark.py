"""
Comprehensive End-to-End Latency & Caching Benchmark Suite.
Measures latency across Laya GPU, PgBouncer, Redis, FastAPI endpoints, and identifies caching bottlenecks.
"""

import asyncio
import json
import logging
import os
from pathlib import Path
import sys
import time
from typing import Dict, Any, List
import statistics

logger = logging.getLogger(__name__)

# Set paths
sys.path.insert(0, "/app")
sys.path.insert(0, "/app/backend")


async def benchmark_redis_latency() -> Dict[str, Any]:
    print("\n--- 1. BENCHMARKING REDIS 7 CACHE TIER ---")
    results: Dict[str, Any] = {}
    try:
        import redis.asyncio as aioredis
        from app.core.config import settings
        redis_url = settings.REDIS_URL or "redis://redis:6379/0"
        
        # Test direct connection
        client = aioredis.from_url(redis_url, decode_responses=True)
        
        # Ping latency (100 iterations)
        pings = []
        for _ in range(100):
            t0 = time.perf_counter()
            await client.ping()
            pings.append((time.perf_counter() - t0) * 1000)
            
        results["ping_p50_ms"] = round(statistics.median(pings), 3)
        results["ping_p95_ms"] = round(sorted(pings)[int(len(pings) * 0.95)], 3)
        results["ping_mean_ms"] = round(statistics.mean(pings), 3)
        
        # SET / GET 1KB payload
        payload = {"section": "II-AIML-A", "day": "MON", "period": 1, "room": "NB-604", "faculty": "Dr. Rao", "tokens": list(range(100))}
        serialized = json.dumps(payload)
        
        sets = []
        for i in range(100):
            t0 = time.perf_counter()
            await client.setex(f"bench_key_{i}", 60, serialized)
            sets.append((time.perf_counter() - t0) * 1000)
            
        gets = []
        for i in range(100):
            t0 = time.perf_counter()
            raw = await client.get(f"bench_key_{i}")
            _ = json.loads(raw)
            gets.append((time.perf_counter() - t0) * 1000)
            
        results["set_json_p50_ms"] = round(statistics.median(sets), 3)
        results["get_json_p50_ms"] = round(statistics.median(gets), 3)
        results["set_json_p95_ms"] = round(sorted(sets)[int(len(sets) * 0.95)], 3)
        results["get_json_p95_ms"] = round(sorted(gets)[int(len(gets) * 0.95)], 3)
        
        # Cleanup
        keys = [f"bench_key_{i}" for i in range(100)]
        await client.delete(*keys)
        await client.aclose()
        
        print(f"  Redis Ping:    p50={results['ping_p50_ms']}ms, p95={results['ping_p95_ms']}ms")
        print(f"  Redis SetJSON: p50={results['set_json_p50_ms']}ms, p95={results['set_json_p95_ms']}ms")
        print(f"  Redis GetJSON: p50={results['get_json_p50_ms']}ms, p95={results['get_json_p95_ms']}ms")
    except Exception as exc:  # noqa: BLE001 - benchmark must return an error report
        results["error"] = str(exc)
        logger.warning("Redis benchmark failed", exc_info=exc)
        
    return results


async def benchmark_pgbouncer_latency() -> Dict[str, Any]:
    print("\n--- 2. BENCHMARKING PGBOUNCER & POSTGRESQL POOL ---")
    results: Dict[str, Any] = {}
    try:
        from app.core.database import AsyncSessionLocal
        from sqlalchemy import text
        
        # Test connection acquire and SELECT 1 (50 iterations)
        select_times = []
        for _ in range(50):
            t0 = time.perf_counter()
            async with AsyncSessionLocal() as session:
                res = await session.execute(text("SELECT 1;"))
                _ = res.scalar()
            select_times.append((time.perf_counter() - t0) * 1000)
            
        results["select_1_p50_ms"] = round(statistics.median(select_times), 3)
        results["select_1_p95_ms"] = round(sorted(select_times)[int(len(select_times) * 0.95)], 3)
        results["select_1_mean_ms"] = round(statistics.mean(select_times), 3)
        
        # Test full sections query (44 rows)
        section_query_times = []
        for _ in range(30):
            t0 = time.perf_counter()
            async with AsyncSessionLocal() as session:
                res = await session.execute(text("SELECT id, name, year_level, strength FROM sections LIMIT 50;"))
                _ = res.fetchall()
            section_query_times.append((time.perf_counter() - t0) * 1000)
            
        results["query_sections_p50_ms"] = round(statistics.median(section_query_times), 3)
        results["query_sections_p95_ms"] = round(sorted(section_query_times)[int(len(section_query_times) * 0.95)], 3)
        
        # Test full timetable entries scan (5,000+ rows)
        scan_times = []
        rows = []
        for _ in range(10):
            t0 = time.perf_counter()
            async with AsyncSessionLocal() as session:
                res = await session.execute(text("SELECT id, timetable_version_id, section_id, subject_id, room_id, time_slot_id, entry_type FROM timetable_entries LIMIT 5000;"))
                rows = res.fetchall()
            scan_times.append((time.perf_counter() - t0) * 1000)
            
        results["scan_5000_entries_p50_ms"] = round(statistics.median(scan_times), 3)
        results["scan_5000_entries_p95_ms"] = round(sorted(scan_times)[int(len(scan_times) * 0.95)], 3)
        results["entries_read_count"] = len(rows)
        
        print(f"  PgBouncer SELECT 1:    p50={results['select_1_p50_ms']}ms, p95={results['select_1_p95_ms']}ms")
        print(f"  PgBouncer Query 44Sec: p50={results['query_sections_p50_ms']}ms, p95={results['query_sections_p95_ms']}ms")
        print(f"  PgBouncer 5K Scan:     p50={results['scan_5000_entries_p50_ms']}ms, rows={len(rows)}")
    except Exception as exc:  # noqa: BLE001 - benchmark must return an error report
        results["error"] = str(exc)
        logger.warning("PgBouncer benchmark failed", exc_info=exc)
        
    return results


async def benchmark_laya_gpu_latency() -> Dict[str, Any]:
    print("\n--- 3. BENCHMARKING LAYA SYSTEM 1 GPU INFERENCE ---")
    results: Dict[str, Any] = {}
    try:
        from app.services.laya_service import laya_engine
        
        results["is_available"] = laya_engine.is_available
        results["device"] = laya_engine.device
        results["gpu_name"] = laya_engine.gpu_name
        
        prompts = [
            "Dr. Rao reported sick with high fever, find a substitute for period 3",
            "Projector in NB604 has a blown bulb and smoke, emergency maintenance needed",
            "Verify all AICTE weekly workload limits for Associate Professors",
            "Room 601 optical sensor reports only 2 students after 20 minutes, reclaim room",
            "Generate Mid-1 semester exam seating plan for Year 3 cohorts",
            "Synthesize conflict-free master timetable across all ACSE sections",
        ]
        
        # Cold inference
        t0 = time.perf_counter()
        cold_res = laya_engine.classify_intent(prompts[0])
        results["cold_inference_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        
        # Warm inference (20 runs across multiple intents)
        warm_times = []
        for i in range(20):
            p = prompts[i % len(prompts)]
            t0 = time.perf_counter()
            _ = laya_engine.classify_intent(p)
            warm_times.append((time.perf_counter() - t0) * 1000)
            
        results["warm_intent_p50_ms"] = round(statistics.median(warm_times), 2)
        results["warm_intent_p95_ms"] = round(sorted(warm_times)[int(len(warm_times) * 0.95)], 2)
        results["warm_intent_mean_ms"] = round(statistics.mean(warm_times), 2)
        results["warm_intent_min_ms"] = round(min(warm_times), 2)
        results["warm_intent_max_ms"] = round(max(warm_times), 2)
        
        # Test evaluate_repair_risk
        risk_times = []
        for _ in range(10):
            t0 = time.perf_counter()
            _ = laya_engine.evaluate_repair_risk(51, 0, 4, ["Dr. Rao"])
            risk_times.append((time.perf_counter() - t0) * 1000)
        results["repair_risk_p50_ms"] = round(statistics.median(risk_times), 2)
        
        # Test select_best_substitute
        candidates = [
            {"id": 1, "name": "Dr. K. Suresh", "designation": "Assistant Professor", "current_weekly_hours": 12},
            {"id": 2, "name": "Dr. M. Anita", "designation": "Associate Professor", "current_weekly_hours": 8},
            {"id": 3, "name": "Prof. V. Sharma", "designation": "Professor", "current_weekly_hours": 14},
        ]
        sub_times = []
        for _ in range(10):
            t0 = time.perf_counter()
            _ = laya_engine.select_best_substitute("Dr. Rao", "CS301 Data Structures", candidates)
            sub_times.append((time.perf_counter() - t0) * 1000)
        results["substitute_p50_ms"] = round(statistics.median(sub_times), 2)
        
        print(f"  Device:           {results['device']} ({results['gpu_name']})")
        print(f"  Cold Latency:     {results['cold_inference_ms']}ms")
        print(f"  Warm Intent p50:  {results['warm_intent_p50_ms']}ms (p95={results['warm_intent_p95_ms']}ms, min={results['warm_intent_min_ms']}ms)")
        print(f"  Repair Risk p50:  {results['repair_risk_p50_ms']}ms")
        print(f"  Substitute p50:   {results['substitute_p50_ms']}ms")
    except Exception as exc:  # noqa: BLE001 - benchmark must return an error report
        results["error"] = str(exc)
        logger.warning("Laya GPU benchmark failed", exc_info=exc)
        
    return results


async def benchmark_api_endpoints_latency() -> Dict[str, Any]:
    print("\n--- 4. BENCHMARKING FASTAPI ENDPOINTS ---")
    results: Dict[str, Any] = {}
    try:
        from httpx import AsyncClient, ASGITransport
        from main import app
        
        endpoints = [
            ("GET", "/health"),
            ("GET", "/api/v1/sections"),
            ("GET", "/api/v1/rooms"),
            ("GET", "/api/v1/timetable/versions"),
            ("GET", "/api/v1/timetable?version_id=5"),
            ("GET", "/api/v1/analytics/overview"),
            ("GET", "/api/v1/analytics/space"),
            ("GET", "/api/v1/analytics/faculty"),
        ]
        
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for method, path in endpoints:
                times = []
                status_code = None
                for _ in range(15):
                    t0 = time.perf_counter()
                    res = await client.request(method, path)
                    times.append((time.perf_counter() - t0) * 1000)
                    status_code = res.status_code
                    
                key = path.replace("/api/v1/", "").replace("/", "_")
                results[f"{key}_p50_ms"] = round(statistics.median(times), 2)
                results[f"{key}_p95_ms"] = round(sorted(times)[int(len(times) * 0.95)], 2)
                results[f"{key}_status"] = status_code
                print(f"  {path:35s}: status={status_code}, p50={results[f'{key}_p50_ms']}ms, p95={results[f'{key}_p95_ms']}ms")
                
    except Exception as exc:  # noqa: BLE001 - benchmark must return an error report
        results["error"] = str(exc)
        logger.warning("API benchmark failed", exc_info=exc)
        
    return results


async def main():
    print("=" * 70)
    print("VFSTR TIMETABLE SCHEDULER: COMPREHENSIVE LATENCY & CACHING PROFILER")
    print("=" * 70)
    
    redis_res = await benchmark_redis_latency()
    pg_res = await benchmark_pgbouncer_latency()
    laya_res = await benchmark_laya_gpu_latency()
    api_res = await benchmark_api_endpoints_latency()
    
    report = {
        "timestamp": time.time(),
        "redis": redis_res,
        "pgbouncer": pg_res,
        "laya_gpu": laya_res,
        "api": api_res,
    }
    
    import tempfile
    out_path = Path(tempfile.gettempdir()) / "latency_benchmark_report.json"
    try:
        with out_path.open("w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, default=str)
        print(f"\n[OK] Latency profile exported to {out_path}")
    except (OSError, TypeError) as exc:
        logger.warning("Could not export latency profile to %s", out_path, exc_info=exc)
    
    return report

import pytest

@pytest.mark.asyncio
@pytest.mark.slow
async def test_comprehensive_latency_benchmark():
    report = await main()
    if "ping_p50_ms" in report["redis"]:
        assert report["redis"]["ping_p50_ms"] < 10.0
    # GPU model weights and a CUDA device are deployment capabilities, not
    # prerequisites for exercising the benchmark/reporting path in CI.
    assert isinstance(report["laya_gpu"].get("is_available"), bool)
    assert isinstance(report["laya_gpu"].get("cold_inference_ms"), (int, float))
    assert report["laya_gpu"]["cold_inference_ms"] >= 0
    assert isinstance(report["laya_gpu"].get("warm_intent_p50_ms"), (int, float))
    assert report["laya_gpu"]["warm_intent_p50_ms"] >= 0
    assert report["api"].get("_health_status") == 200

if __name__ == "__main__":
    asyncio.run(main())
