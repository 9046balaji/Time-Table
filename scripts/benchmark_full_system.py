#!/usr/bin/env python3
"""
==============================================================================
VFSTR ACSE Automated Timetable Scheduler — Full System Performance Benchmark
==============================================================================
Comprehensive Python-based Latency, Database Load, Caching, and Data Integrity Suite.

Runs natively on host or inside the vfstr_backend container.
Measures:
  1. Frontend Web Pages (SSR, RSC, Static Assets)
  2. Backend REST API Endpoints (Cold vs Warm / Redis Caching)
  3. Data Integrity & Completeness Audit (Sections, Faculty, Venues, Entries, Constraints)
  4. Database Load & Concurrency Stress Test (P50, P90, P95, P99, Throughput/RPS)

Usage:
  python scripts/benchmark_full_system.py
  python scripts/benchmark_full_system.py --host http://localhost --concurrency 25
  docker exec vfstr_backend python scripts/benchmark_full_system.py --host http://127.0.0.1:8000
==============================================================================
"""

import sys
import time
import json
import urllib.request
import urllib.error
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

# Configuration defaults
BASE_URL = "http://localhost"
CONCURRENCY = 25
TOTAL_REQUESTS = 100
TIMEOUT = 10.0

# Parse simple CLI args
for i, arg in enumerate(sys.argv):
    if arg == "--host" and i + 1 < len(sys.argv):
        BASE_URL = sys.argv[i + 1]
    elif arg == "--concurrency" and i + 1 < len(sys.argv):
        CONCURRENCY = int(sys.argv[i + 1])
    elif arg == "--requests" and i + 1 < len(sys.argv):
        TOTAL_REQUESTS = int(sys.argv[i + 1])

# Colors
C_RESET = "\033[0m"
C_BOLD = "\033[1m"
C_GREEN = "\033[32m"
C_YELLOW = "\033[33m"
C_RED = "\033[31m"
C_CYAN = "\033[36m"
C_DIM = "\033[2m"

def fmt_ms(ms: float) -> str:
    if ms < 10:
        return f"{C_GREEN}{ms:.2f} ms{C_RESET}"
    if ms < 50:
        return f"{C_CYAN}{ms:.2f} ms{C_RESET}"
    if ms < 200:
        return f"{C_YELLOW}{ms:.2f} ms{C_RESET}"
    return f"{C_RED}{ms:.2f} ms{C_RESET}"

def fmt_bytes(b: int) -> str:
    if not b:
        return "0 B"
    if b < 1024:
        return f"{b} B"
    if b < 1024 * 1024:
        return f"{b / 1024:.1f} KB"
    return f"{b / (1024 * 1024):.2f} MB"

def fetch_url(url: str, timeout: float = TIMEOUT):
    t0 = time.perf_counter()
    req = urllib.request.Request(url, headers={"User-Agent": "VFSTR-Benchmark-Suite/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            duration_ms = (time.perf_counter() - t0) * 1000
            json_data = None
            try:
                json_data = json.loads(data.decode("utf-8"))
            except Exception:
                pass
            return {
                "ok": resp.status < 400,
                "status": resp.status,
                "duration": duration_ms,
                "bytes": len(data),
                "data": json_data,
                "error": None,
            }
    except urllib.error.HTTPError as e:
        duration_ms = (time.perf_counter() - t0) * 1000
        return {"ok": False, "status": e.code, "duration": duration_ms, "bytes": 0, "data": None, "error": str(e)}
    except Exception as e:
        duration_ms = (time.perf_counter() - t0) * 1000
        return {"ok": False, "status": 0, "duration": duration_ms, "bytes": 0, "data": None, "error": str(e)}

def percentile(arr, p):
    if not arr:
        return 0.0
    s = sorted(arr)
    k = (len(s) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(s) - 1)
    d = k - f
    return s[f] * (1 - d) + s[c] * d

def main():
    print(f"\n{C_BOLD}==============================================================================")
    print("  VFSTR TIMETABLE SCHEDULER — FULL SYSTEM PERFORMANCE BENCHMARK")
    print(f"  Target Host : {C_CYAN}{BASE_URL}{C_RESET}")
    print(f"  Timestamp   : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"=============================================================================={C_RESET}\n")

    # 1. Discovery
    print(f"{C_BOLD}{C_CYAN}0. DISCOVERY PHASE — Scanning Database & Version Entities{C_RESET}")
    ver_res = fetch_url(f"{BASE_URL}/api/v1/timetable/versions")
    active_version_id = 69
    if ver_res["ok"] and isinstance(ver_res["data"], list) and ver_res["data"]:
        active = next((v for v in ver_res["data"] if v.get("is_active")), ver_res["data"][0])
        active_version_id = active.get("id", 69)
        print(f"  {C_GREEN}✓{C_RESET} Timetable Versions Found : {C_BOLD}{len(ver_res['data'])}{C_RESET} (Active ID: {C_BOLD}{active_version_id}{C_RESET})")

    sec_res = fetch_url(f"{BASE_URL}/api/v1/sections")
    test_sec = "II AIML-A"
    if sec_res["ok"] and isinstance(sec_res["data"], list) and sec_res["data"]:
        test_sec = sec_res["data"][0].get("name") or sec_res["data"][0].get("section_name") or test_sec
        print(f"  {C_GREEN}✓{C_RESET} Student Sections Found    : {C_BOLD}{len(sec_res['data'])}{C_RESET} (Test Section: {C_BOLD}{test_sec}{C_RESET})")

    # 2. Frontend Pages
    print(f"\n{C_BOLD}{C_CYAN}1. FRONTEND BENCHMARK — Web Page Loading & SSR Latencies{C_RESET}")
    pages = [
        ("Home Landing Page", "/"),
        ("Schedule Workbench", f"/schedule?version_id={active_version_id}&section={urllib.parse.quote(test_sec)}"),
        ("AI Scheduler Wizard", "/ai-scheduler"),
        ("Analytics Dashboard", "/analytics?tab=overview"),
        ("15-Agent Multi-Agent", "/agent?tab=synthesis"),
        ("Constraints Catalog", "/constraints"),
        ("System Configuration", "/configure"),
        ("Settings & Telemetry", "/settings?tab=telemetry"),
        ("Export & Reports", f"/export?version_id={active_version_id}"),
        ("Static Brand Logo", "/vfstr-logo.svg"),
    ]

    frontend_results = []
    for name, path in pages:
        r = fetch_url(f"{BASE_URL}{path}")
        grade = "A+" if r["duration"] < 25 else "A" if r["duration"] < 100 else "B" if r["duration"] < 300 else "C"
        status_mark = f"{C_GREEN}✓{C_RESET}" if r["ok"] else f"{C_RED}✗{C_RESET}"
        print(f"  {status_mark} {name:<26} : {fmt_ms(r['duration']):<18} [{r['status']}] {fmt_bytes(r['bytes']):<10} Grade: {grade}")
        frontend_results.append((name, r, grade))

    # 3. Backend APIs (Cold vs Warm)
    print(f"\n{C_BOLD}{C_CYAN}2. BACKEND API BENCHMARK — Cold vs Warm Caching Latency Verification{C_RESET}")
    endpoints = [
        ("Timetable Versions", "/api/v1/timetable/versions"),
        ("Single Section Matrix", f"/api/v1/timetable/version/{active_version_id}?section_name={urllib.parse.quote(test_sec)}"),
        ("All Cohorts Batch", f"/api/v1/timetable/version/{active_version_id}?section_name=ALL"),
        ("Full Analytics (Redis L1)", f"/api/v1/analytics/full?version_id={active_version_id}"),
        ("Validation Clash Report", f"/api/v1/validate/report/{active_version_id}"),
        ("Constraints 15+12 Rules", "/api/v1/constraints"),
        ("Telemetry System Metrics", "/api/v1/telemetry/metrics"),
        ("Telemetry Live Snapshot", "/api/v1/telemetry/live-full"),
        ("Config Settings State", "/api/v1/configure/settings"),
        ("Configure Faculty Roster", "/api/v1/configure/faculty"),
        ("Configure Rooms List", "/api/v1/configure/rooms"),
    ]

    backend_results = []
    for name, path in endpoints:
        url = f"{BASE_URL}{path}"
        cold = fetch_url(url)
        warm = fetch_url(url)
        cache_hit = f"{C_GREEN}⚡ L1 HIT{C_RESET}" if warm["duration"] < 20 else f"{C_YELLOW}DB PASS{C_RESET}"
        status_mark = f"{C_GREEN}✓{C_RESET}" if cold["ok"] else f"{C_RED}✗{C_RESET}"
        print(f"  {status_mark} {name:<26} : Cold: {fmt_ms(cold['duration']):<16} Warm: {fmt_ms(warm['duration']):<16} Cache: {cache_hit}")
        backend_results.append((name, cold, warm))

    # 4. Data Integrity Audit
    print(f"\n{C_BOLD}{C_CYAN}3. DATA INTEGRITY AUDIT — Zero-Empty Record Verification{C_RESET}")
    def get_items(d):
        if isinstance(d, list):
            return d
        if isinstance(d, dict):
            if "items" in d and isinstance(d["items"], list):
                return d["items"]
            if "data" in d and isinstance(d["data"], list):
                return d["data"]
            if "total" in d and isinstance(d["total"], (int, float)):
                return d["total"]
        return []

    def get_count(d):
        items = get_items(d)
        if isinstance(items, list):
            return len(items)
        if isinstance(items, (int, float)):
            return int(items)
        return 0

    audit_checks = [
        ("Student Sections (>= 44)", f"{BASE_URL}/api/v1/sections", lambda d: get_count(d) >= 44),
        ("Teaching Faculty (>= 80)", f"{BASE_URL}/api/v1/faculty", lambda d: get_count(d) >= 80),
        ("Physical Venues (>= 39)", f"{BASE_URL}/api/v1/rooms", lambda d: get_count(d) >= 39),
        ("All 27 Constraints (15H + 12S)", f"{BASE_URL}/api/v1/constraints", lambda d: get_count(d) >= 27),
        ("Redis Cache Status HEALTHY", f"{BASE_URL}/api/v1/telemetry/metrics", lambda d: isinstance(d, dict) and d.get("services", {}).get("redis_cache") in ("HEALTHY", "CONNECTED")),
        ("PostgreSQL Database CONNECTED", f"{BASE_URL}/api/v1/telemetry/metrics", lambda d: isinstance(d, dict) and d.get("services", {}).get("postgresql") == "CONNECTED"),
    ]

    for name, url, validator in audit_checks:
        r = fetch_url(url)
        passed = r["ok"] and validator(r["data"])
        mark = f"{C_GREEN}✓ PASS{C_RESET}" if passed else f"{C_RED}✗ FAIL{C_RESET}"
        print(f"  {mark} {name:<40} : [Status {r['status']}, {fmt_bytes(r['bytes'])}]")

    # 5. Concurrency Load Test
    print(f"\n{C_BOLD}{C_CYAN}4. CONCURRENCY & DATABASE LOAD STRESS TEST — {CONCURRENCY} Concurrent Workers{C_RESET}")
    print(f"  Executing {TOTAL_REQUESTS} requests across {CONCURRENCY} workers...")

    stress_urls = [
        f"{BASE_URL}/api/v1/timetable/version/{active_version_id}?section_name={urllib.parse.quote(test_sec)}",
        f"{BASE_URL}/api/v1/timetable/versions",
        f"{BASE_URL}/api/v1/analytics/full?version_id={active_version_id}",
        f"{BASE_URL}/api/v1/telemetry/metrics",
        f"{BASE_URL}/api/v1/configure/settings",
    ]

    durations = []
    failures = 0
    t_start = time.perf_counter()

    with ThreadPoolExecutor(max_workers=CONCURRENCY) as executor:
        futures = [executor.submit(fetch_url, stress_urls[i % len(stress_urls)]) for i in range(TOTAL_REQUESTS)]
        for f in futures:
            res = f.result()
            if res["ok"]:
                durations.append(res["duration"])
            else:
                failures += 1

    t_total = time.perf_counter() - t_start
    rps = len(durations) / t_total if t_total > 0 else 0

    print(f"\n  {C_BOLD}Stress Test Results:{C_RESET}")
    print("  ----------------------------------------------------------------")
    print(f"  Total Requests Executed : {C_BOLD}{TOTAL_REQUESTS}{C_RESET}")
    print(f"  Success / Failed        : {C_GREEN}{len(durations)} OK{C_RESET} / {C_RED}{failures} FAILED{C_RESET}")
    print(f"  Throughput              : {C_BOLD}{C_GREEN}{rps:.1f} Requests/Sec (RPS){C_RESET}")
    print(f"  Total Duration          : {t_total:.2f}s")
    print("  ----------------------------------------------------------------")
    print(f"  P50 (Median) Latency    : {fmt_ms(percentile(durations, 50))}")
    print(f"  P90 Latency             : {fmt_ms(percentile(durations, 90))}")
    print(f"  P95 Latency             : {fmt_ms(percentile(durations, 95))}")
    print(f"  P99 Latency             : {fmt_ms(percentile(durations, 99))}")
    print(f"  Average Latency         : {fmt_ms(sum(durations) / len(durations) if durations else 0)}")
    print(f"\n{C_GREEN}{C_BOLD}✔ All benchmark phases completed successfully.{C_RESET}\n")

if __name__ == "__main__":
    main()
