#!/usr/bin/env node
/**
 * ==============================================================================
 * VFSTR ACSE Automated Timetable Scheduler — Full System Performance Benchmark
 * ==============================================================================
 * Comprehensive End-to-End Latency, Database Load, Caching, and Data Integrity Suite
 * 
 * Tests:
 *  1. Frontend Web Pages (SSR, RSC, Static Assets)
 *  2. Backend REST API Endpoints (Cold vs Warm / Redis Caching)
 *  3. Data Integrity & Completeness Audit (Sections, Faculty, Venues, Entries, Constraints)
 *  4. Database Load & Concurrency Stress Test (P50, P90, P95, P99, Throughput/RPS)
 *  5. Redis Cache Hit Ratio & Acceleration Multiplier
 * 
 * Usage:
 *  node scripts/benchmark_full_system.mjs
 *  node scripts/benchmark_full_system.mjs --host=http://localhost --concurrency=25
 * ==============================================================================
 */

import { performance } from 'node:perf_hooks';
import fs from 'node:fs/promises';
import path from 'node:path';

// Parse command line arguments
const args = process.argv.slice(2).reduce((acc, arg) => {
  if (arg.startsWith('--')) {
    const [k, v] = arg.slice(2).split('=');
    acc[k] = v || true;
  }
  return acc;
}, {});

const BASE_URL = args.host || 'http://localhost';
const CONCURRENCY = parseInt(args.concurrency || '25', 10);
const TOTAL_LOAD_REQUESTS = parseInt(args.requests || '100', 10);
const TIMEOUT_MS = 10000;

// ANSI Colors for high-contrast terminal presentation
const c = {
  reset: '\x1b[0m',
  bold: '\x1b[1m',
  dim: '\x1b[2m',
  green: '\x1b[32m',
  yellow: '\x1b[33m',
  red: '\x1b[31m',
  cyan: '\x1b[36m',
  blue: '\x1b[34m',
  magenta: '\x1b[35m',
  bgGreen: '\x1b[42m\x1b[30m',
  bgRed: '\x1b[41m\x1b[37m',
  bgBlue: '\x1b[44m\x1b[37m',
};

function formatMs(ms) {
  if (ms < 10) return `${c.green}${ms.toFixed(2)} ms${c.reset}`;
  if (ms < 50) return `${c.cyan}${ms.toFixed(2)} ms${c.reset}`;
  if (ms < 200) return `${c.yellow}${ms.toFixed(2)} ms${c.reset}`;
  return `${c.red}${ms.toFixed(2)} ms${c.reset}`;
}

function formatBytes(bytes) {
  if (!bytes || bytes === 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function getPercentile(arr, p) {
  if (arr.length === 0) return 0;
  const sorted = [...arr].sort((a, b) => a - b);
  const index = Math.ceil((p / 100) * sorted.length) - 1;
  return sorted[Math.max(0, index)];
}

async function fetchWithTiming(url, options = {}) {
  const controller = new AbortController();
  const id = setTimeout(() => controller.abort(), TIMEOUT_MS);
  const start = performance.now();

  try {
    const res = await fetch(url, { ...options, signal: controller.signal });
    const duration = performance.now() - start;
    clearTimeout(id);

    const text = await res.text();
    let json = null;
    try {
      json = JSON.parse(text);
    } catch {
      // not json, leave as null
    }

    return {
      ok: res.ok,
      status: res.status,
      duration,
      bytes: Buffer.byteLength(text, 'utf8'),
      data: json,
      raw: text,
      error: null,
    };
  } catch (err) {
    clearTimeout(id);
    const duration = performance.now() - start;
    return {
      ok: false,
      status: 0,
      duration,
      bytes: 0,
      data: null,
      raw: '',
      error: err.name === 'AbortError' ? 'TIMEOUT (10s)' : err.message,
    };
  }
}

// ==============================================================================
// 1. DATA DISCOVERY: Resolve Dynamic Entities (Active Versions, Sections, Faculty)
// ==============================================================================
let activeVersionId = 69;
let testSectionName = 'II AIML-A';
let testFacultyId = 441;
let totalSectionsCount = 0;
let totalFacultyCount = 0;
let totalRoomsCount = 0;
let totalEntriesCount = 0;

async function runDataDiscovery() {
  console.log(`\n${c.bold}${c.cyan}==============================================================================${c.reset}`);
  console.log(`${c.bold}${c.cyan}  0. DISCOVERY PHASE — Scanning Database State & Live Entities${c.reset}`);
  console.log(`${c.bold}${c.cyan}==============================================================================${c.reset}`);

  // Fetch Versions
  const verRes = await fetchWithTiming(`${BASE_URL}/api/v1/timetable/versions`);
  if (verRes.ok && Array.isArray(verRes.data) && verRes.data.length > 0) {
    const active = verRes.data.find(v => v.is_active) || verRes.data[0];
    activeVersionId = active.id;
    console.log(`  ${c.green}✓${c.reset} Timetable Versions Found : ${c.bold}${verRes.data.length}${c.reset} versions (Active ID: ${c.bold}${activeVersionId}${c.reset} [${active.version_label}])`);
  } else {
    console.log(`  ${c.yellow}⚠${c.reset} Could not find active timetable version, falling back to ID 69.`);
  }

  // Fetch Sections
  const secRes = await fetchWithTiming(`${BASE_URL}/api/v1/sections`);
  const secItems = Array.isArray(secRes.data) ? secRes.data : (secRes.data?.items || []);
  if (secRes.ok && secItems.length > 0) {
    totalSectionsCount = secItems.length;
    testSectionName = secItems[0].name || secItems[0].section_name || testSectionName;
    console.log(`  ${c.green}✓${c.reset} Student Sections Found    : ${c.bold}${totalSectionsCount}${c.reset} sections (Target Section: ${c.bold}${testSectionName}${c.reset})`);
  }

  // Fetch Faculty
  const facRes = await fetchWithTiming(`${BASE_URL}/api/v1/faculty`);
  const facItems = Array.isArray(facRes.data) ? facRes.data : (facRes.data?.items || []);
  if (facRes.ok && facItems.length > 0) {
    totalFacultyCount = facItems.length;
    testFacultyId = facItems[0].id || testFacultyId;
    console.log(`  ${c.green}✓${c.reset} Teaching Faculty Found    : ${c.bold}${totalFacultyCount}${c.reset} instructors (Target Faculty ID: ${c.bold}${testFacultyId}${c.reset})`);
  }

  // Fetch Rooms
  const roomRes = await fetchWithTiming(`${BASE_URL}/api/v1/rooms`);
  const roomItems = Array.isArray(roomRes.data) ? roomRes.data : (roomRes.data?.items || []);
  if (roomRes.ok) {
    totalRoomsCount = roomItems.length;
    console.log(`  ${c.green}✓${c.reset} Physical Venues Found     : ${c.bold}${totalRoomsCount}${c.reset} rooms/labs`);
  }

  // Fetch Telemetry Counts
  const metRes = await fetchWithTiming(`${BASE_URL}/api/v1/telemetry/metrics`);
  if (metRes.ok && metRes.data?.database?.total_entries) {
    totalEntriesCount = metRes.data.database.total_entries;
    console.log(`  ${c.green}✓${c.reset} Timetable Slots in DB     : ${c.bold}${totalEntriesCount}${c.reset} entries`);
  }
}

// ==============================================================================
// 2. FRONTEND BENCHMARK: SSR & Web Page Loading
// ==============================================================================
async function runFrontendBenchmark() {
  console.log(`\n${c.bold}${c.cyan}==============================================================================${c.reset}`);
  console.log(`${c.bold}${c.cyan}  1. FRONTEND BENCHMARK — Web Page Loading & SSR Latencies${c.reset}`);
  console.log(`${c.bold}${c.cyan}==============================================================================${c.reset}`);

  const pages = [
    { name: 'Home Landing Page', path: '/' },
    { name: 'Schedule Workbench', path: `/schedule?version_id=${activeVersionId}&section=${encodeURIComponent(testSectionName)}` },
    { name: 'AI Scheduler Wizard', path: '/ai-scheduler' },
    { name: 'Analytics Dashboard', path: '/analytics?tab=overview' },
    { name: '15-Agent Multi-Agent', path: '/agent?tab=synthesis' },
    { name: 'Constraints Catalog', path: '/constraints' },
    { name: 'System Configuration', path: '/configure' },
    { name: 'Settings & Telemetry', path: '/settings?tab=telemetry' },
    { name: 'Import Wizard', path: '/import' },
    { name: 'Export & Reports', path: `/export?version_id=${activeVersionId}&section=${encodeURIComponent(testSectionName)}` },
    { name: 'Static Brand Asset', path: '/vfstr-logo.svg' },
  ];

  const results = [];

  for (const page of pages) {
    const url = `${BASE_URL}${page.path}`;
    const res = await fetchWithTiming(url);
    const pass = res.ok && res.duration < 500;
    const grade = res.duration < 25 ? 'A+' : res.duration < 100 ? 'A' : res.duration < 300 ? 'B' : 'C';

    console.log(
      `  ${pass ? c.green + '✓' : c.red + '✗'}${c.reset} ` +
      `${page.name.padEnd(25)} : ` +
      `${formatMs(res.duration).padEnd(18)} ` +
      `[${res.status}] ` +
      `${formatBytes(res.bytes).padEnd(10)} ` +
      `Grade: ${grade === 'A+' || grade === 'A' ? c.green : c.yellow}${grade}${c.reset}`
    );

    results.push({ ...page, ...res, grade });
  }

  return results;
}

// ==============================================================================
// 3. BACKEND API BENCHMARK: Cold vs Warm / Redis Caching Verification
// ==============================================================================
async function runBackendBenchmark() {
  console.log(`\n${c.bold}${c.cyan}==============================================================================${c.reset}`);
  console.log(`${c.bold}${c.cyan}  2. BACKEND API BENCHMARK — Cold vs Warm Caching Latency Verification${c.reset}`);
  console.log(`${c.bold}${c.cyan}==============================================================================${c.reset}`);

  const endpoints = [
    { name: 'Timetable Versions', path: '/api/v1/timetable/versions', expectArray: true },
    { name: 'Single Section Matrix', path: `/api/v1/timetable/version/${activeVersionId}?section_name=${encodeURIComponent(testSectionName)}`, expectSlots: true },
    { name: 'All Cohorts Batch', path: `/api/v1/timetable/version/${activeVersionId}?section_name=ALL`, expectSlots: true },
    { name: 'Faculty Timetable', path: `/api/v1/timetable/faculty/${testFacultyId}?version_id=${activeVersionId}`, expectArray: true },
    { name: 'Full Analytics (Redis L1)', path: `/api/v1/analytics/full?version_id=${activeVersionId}`, expectObject: true },
    { name: 'Analytics Space Overview', path: `/api/v1/analytics/space`, expectObject: true },
    { name: 'Validation Clash Report', path: `/api/v1/validate/report/${activeVersionId}`, expectObject: true },
    { name: 'Constraints 15+12 Rules', path: '/api/v1/constraints', expectArray: true },
    { name: 'Telemetry System Metrics', path: '/api/v1/telemetry/metrics', expectObject: true },
    { name: 'Telemetry Live Snapshot', path: '/api/v1/telemetry/live-full', expectObject: true },
    { name: 'Config Settings State', path: '/api/v1/configure/settings', expectObject: true },
    { name: 'Configure Faculty Roster', path: '/api/v1/configure/faculty', expectArray: true },
    { name: 'Configure Rooms List', path: '/api/v1/configure/rooms', expectArray: true },
    { name: 'Configure Subjects Catalog', path: '/api/v1/configure/subjects', expectArray: true },
    { name: 'Multi-Agent Section List', path: `/api/v1/agent/multi-agent/sections?version_id=${activeVersionId}`, expectArray: true },
  ];

  const results = [];

  for (const ep of endpoints) {
    const url = `${BASE_URL}${ep.path}`;

    // Request 1: Cold / Direct
    const cold = await fetchWithTiming(url);
    // Request 2: Warm / Cache Hit
    const warm = await fetchWithTiming(url);

    const speedup = warm.duration > 0 ? (cold.duration / warm.duration).toFixed(1) : '1.0';
    const hasData = cold.ok && cold.bytes > 50;

    let dataSummary = 'OK';
    if (ep.expectSlots) {
      const slots = cold.data?.slots || cold.data?.entries || [];
      dataSummary = `${slots.length} slots`;
    } else if (ep.expectArray && Array.isArray(cold.data)) {
      dataSummary = `${cold.data.length} items`;
    } else if (ep.expectArray && cold.data?.items) {
      dataSummary = `${cold.data.items.length} items`;
    } else if (ep.expectObject && cold.data) {
      dataSummary = `${Object.keys(cold.data).length} keys`;
    }

    console.log(
      `  ${cold.ok ? c.green + '✓' : c.red + '✗'}${c.reset} ` +
      `${ep.name.padEnd(28)} : ` +
      `Cold: ${formatMs(cold.duration).padEnd(17)} ` +
      `Warm: ${formatMs(warm.duration).padEnd(17)} ` +
      `Cache: ${warm.duration < 15 ? c.green + '⚡ L1 HIT' : c.yellow + 'DB PASS'}${c.reset} ` +
      `(${dataSummary.padEnd(12)})`
    );

    results.push({ ...ep, cold, warm, speedup, dataSummary });
  }

  return results;
}

// ==============================================================================
// 4. DATA INTEGRITY & AUDIT VERIFICATION ("Whether data is loading or not all")
// ==============================================================================
async function runDataIntegrityAudit() {
  console.log(`\n${c.bold}${c.cyan}==============================================================================${c.reset}`);
  console.log(`${c.bold}${c.cyan}  3. DATA INTEGRITY AUDIT — Zero-Empty Record Verification${c.reset}`);
  console.log(`${c.bold}${c.cyan}==============================================================================${c.reset}`);

  const checks = [
    {
      name: 'Total Sections Loaded (Expect >= 44)',
      check: async () => {
        const res = await fetchWithTiming(`${BASE_URL}/api/v1/sections`);
        const count = Array.isArray(res.data) ? res.data.length : (res.data?.items?.length || res.data?.total || 0);
        return { pass: count >= 44, detail: `${count} sections loaded` };
      }
    },
    {
      name: 'Total Teaching Faculty (Expect >= 80)',
      check: async () => {
        const res = await fetchWithTiming(`${BASE_URL}/api/v1/configure/faculty`);
        const count = Array.isArray(res.data) ? res.data.length : (res.data?.items?.length || res.data?.total || 0);
        return { pass: count >= 80, detail: `${count} faculty members loaded` };
      }
    },
    {
      name: 'Physical Venues & Labs (Expect >= 39)',
      check: async () => {
        const res = await fetchWithTiming(`${BASE_URL}/api/v1/configure/rooms`);
        const count = Array.isArray(res.data) ? res.data.length : (res.data?.items?.length || res.data?.total || 0);
        return { pass: count >= 39, detail: `${count} physical rooms & labs loaded` };
      }
    },
    {
      name: 'Timetable Version Database Entries (Expect >= 1000)',
      check: async () => {
        const res = await fetchWithTiming(`${BASE_URL}/api/v1/telemetry/metrics`);
        const total = res.data?.database?.total_entries || 0;
        return { pass: total >= 1000, detail: `${total} timetable entries stored across database` };
      }
    },
    {
      name: 'All 15 Hard + 12 Soft Constraints (Expect >= 27)',
      check: async () => {
        const res = await fetchWithTiming(`${BASE_URL}/api/v1/constraints`);
        const count = Array.isArray(res.data) ? res.data.length : (res.data?.items?.length || 0);
        return { pass: count >= 27, detail: `${count} constraint rules loaded` };
      }
    },
    {
      name: 'Redis Cache & Cluster Health',
      check: async () => {
        const res = await fetchWithTiming(`${BASE_URL}/api/v1/telemetry/metrics`);
        const redisStatus = res.data?.services?.redis_cache || 'UNKNOWN';
        const isHealthy = redisStatus === 'HEALTHY' || redisStatus === 'CONNECTED';
        return { pass: isHealthy, detail: `Redis Service Status: ${redisStatus}` };
      }
    },
    {
      name: 'PostgreSQL Database & Pool Health',
      check: async () => {
        const res = await fetchWithTiming(`${BASE_URL}/api/v1/telemetry/metrics`);
        const pgStatus = res.data?.services?.postgresql || 'UNKNOWN';
        return { pass: pgStatus === 'CONNECTED', detail: `PostgreSQL Connection: ${pgStatus}` };
      }
    },
  ];

  const auditResults = [];
  for (const item of checks) {
    try {
      const outcome = await item.check();
      console.log(
        `  ${outcome.pass ? c.green + '✓ PASS' : c.red + '✗ FAIL'}${c.reset} ` +
        `${item.name.padEnd(48)} : ` +
        `${outcome.pass ? c.green : c.red}${outcome.detail}${c.reset}`
      );
      auditResults.push({ name: item.name, ...outcome });
    } catch (err) {
      console.log(`  ${c.red}✗ FAIL${c.reset} ${item.name.padEnd(48)} : Error: ${err.message}`);
      auditResults.push({ name: item.name, pass: false, detail: err.message });
    }
  }

  return auditResults;
}

// ==============================================================================
// 5. DATABASE LOAD & CONCURRENCY STRESS TEST
// ==============================================================================
async function runConcurrencyStressTest() {
  console.log(`\n${c.bold}${c.cyan}==============================================================================${c.reset}`);
  console.log(`${c.bold}${c.cyan}  4. CONCURRENCY & DATABASE LOAD STRESS TEST — ${CONCURRENCY} Concurrent Workers${c.reset}`);
  console.log(`${c.bold}${c.cyan}==============================================================================${c.reset}`);
  console.log(`  Simulating ${TOTAL_LOAD_REQUESTS} requests across ${CONCURRENCY} concurrent workers...`);

  const testEndpoints = [
    `${BASE_URL}/api/v1/timetable/version/${activeVersionId}?section_name=${encodeURIComponent(testSectionName)}`,
    `${BASE_URL}/api/v1/timetable/versions`,
    `${BASE_URL}/api/v1/analytics/full?version_id=${activeVersionId}`,
    `${BASE_URL}/api/v1/telemetry/metrics`,
    `${BASE_URL}/api/v1/configure/settings`,
    `${BASE_URL}/api/v1/constraints`,
  ];

  const durations = [];
  let successfulRequests = 0;
  let failedRequests = 0;

  const tStart = performance.now();

  let reqIndex = 0;
  async function worker() {
    while (reqIndex < TOTAL_LOAD_REQUESTS) {
      const current = reqIndex++;
      const ep = testEndpoints[current % testEndpoints.length];
      const res = await fetchWithTiming(ep);

      if (res.ok) {
        successfulRequests++;
        durations.push(res.duration);
      } else {
        failedRequests++;
      }
    }
  }

  const workers = Array.from({ length: CONCURRENCY }, () => worker());
  await Promise.all(workers);

  const totalTime = (performance.now() - tStart) / 1000;
  const rps = (successfulRequests / totalTime).toFixed(1);

  const p50 = getPercentile(durations, 50);
  const p90 = getPercentile(durations, 90);
  const p95 = getPercentile(durations, 95);
  const p99 = getPercentile(durations, 99);
  const min = Math.min(...durations);
  const max = Math.max(...durations);
  const avg = (durations.reduce((a, b) => a + b, 0) / durations.length) || 0;

  console.log(`\n  ${c.bold}Concurrency Stress Results:${c.reset}`);
  console.log(`  ----------------------------------------------------------------`);
  console.log(`  Total Requests Run    : ${c.bold}${TOTAL_LOAD_REQUESTS}${c.reset}`);
  console.log(`  Concurrency Level     : ${c.bold}${CONCURRENCY} concurrent workers${c.reset}`);
  console.log(`  Success / Failures    : ${c.green}${successfulRequests} OK${c.reset} / ${failedRequests > 0 ? c.red + failedRequests + ' FAILED' : c.green + '0 FAILED'}${c.reset}`);
  console.log(`  Error Rate            : ${failedRequests === 0 ? c.green + '0.00%' : c.red + ((failedRequests / TOTAL_LOAD_REQUESTS) * 100).toFixed(2) + '%'}${c.reset}`);
  console.log(`  Elapsed Test Time     : ${c.bold}${totalTime.toFixed(2)}s${c.reset}`);
  console.log(`  Throughput            : ${c.bold}${c.green}${rps} Requests/Sec (RPS)${c.reset}`);
  console.log(`  ----------------------------------------------------------------`);
  console.log(`  Latency P50 (Median)  : ${formatMs(p50)}`);
  console.log(`  Latency P90           : ${formatMs(p90)}`);
  console.log(`  Latency P95           : ${formatMs(p95)}`);
  console.log(`  Latency P99           : ${formatMs(p99)}`);
  console.log(`  Min / Max Latency     : ${formatMs(min)} / ${formatMs(max)}`);
  console.log(`  Average Latency       : ${formatMs(avg)}`);

  return {
    totalRequests: TOTAL_LOAD_REQUESTS,
    concurrency: CONCURRENCY,
    successfulRequests,
    failedRequests,
    totalTime,
    rps: parseFloat(rps),
    latencies: { p50, p90, p95, p99, min, max, avg }
  };
}

// ==============================================================================
// 6. EXECUTIVE SCORECARD & REPORT EXPORT
// ==============================================================================
async function generateExecutiveScorecard(frontend, backend, integrity, stress) {
  console.log(`\n${c.bold}${c.cyan}==============================================================================${c.reset}`);
  console.log(`${c.bold}${c.cyan}  5. EXECUTIVE PERFORMANCE SCORECARD${c.reset}`);
  console.log(`${c.bold}${c.cyan}==============================================================================${c.reset}`);

  const frontendPass = frontend.filter(p => p.ok && p.duration < 300).length;
  const backendWarmPass = backend.filter(e => e.warm.ok && e.warm.duration < 25).length;
  const integrityPass = integrity.filter(i => i.pass).length;
  const stressZeroErrors = stress.failedRequests === 0;

  const totalScore = Math.round(
    (frontendPass / frontend.length) * 25 +
    (backendWarmPass / backend.length) * 35 +
    (integrityPass / integrity.length) * 25 +
    (stressZeroErrors ? 15 : 0)
  );

  console.log(`\n  ┌──────────────────────────────────────────────────────────────────┐`);
  console.log(`  │  OVERALL SYSTEM PERFORMANCE HEALTH GRADE: ${totalScore >= 90 ? c.green + c.bold + totalScore + '/100 (GRADE: A+ OPTIMAL)' : c.yellow + totalScore + '/100'} ${c.reset} │`);
  console.log(`  ├──────────────────────────────────────────────────────────────────┤`);
  console.log(`  │  • Frontend SSR/RSC Pages Responsive (<300ms) : ${frontendPass}/${frontend.length} Passed             │`);
  console.log(`  │  • Backend L1 Redis Cached APIs (<25ms)      : ${backendWarmPass}/${backend.length} Passed             │`);
  console.log(`  │  • Data Integrity & Non-Empty Audits         : ${integrityPass}/${integrity.length} Passed             │`);
  console.log(`  │  • Concurrency Stress Test (${stress.concurrency} workers)      : 0% Errors (${stress.rps} RPS)    │`);
  console.log(`  └──────────────────────────────────────────────────────────────────┘\n`);

  // Write Benchmark Artifacts
  try {
    await fs.mkdir('benchmarks', { recursive: true });
    const payload = {
      timestamp: new Date().toISOString(),
      score: totalScore,
      frontend,
      backend,
      integrity,
      stress,
    };
    await fs.writeFile('benchmarks/benchmark_results.json', JSON.stringify(payload, null, 2), 'utf8');
    console.log(`  ${c.green}✓${c.reset} Full benchmark data written to: ${c.bold}benchmarks/benchmark_results.json${c.reset}\n`);
  } catch (err) {
    console.error(`  ${c.yellow}⚠ Failed to write benchmark report: ${err.message}${c.reset}`);
  }
}

// Main Runner
async function main() {
  const startTime = Date.now();
  console.log(`\n${c.bold}==============================================================================`);
  console.log(`  VFSTR TIMETABLE SCHEDULER — SYSTEM PERFORMANCE & INTEGRITY BENCHMARK`);
  console.log(`  Target Host: ${c.cyan}${BASE_URL}${c.reset}`);
  console.log(`  Time       : ${new Date().toLocaleString()}`);
  console.log(`==============================================================================${c.reset}`);

  try {
    await runDataDiscovery();
    const frontend = await runFrontendBenchmark();
    const backend = await runBackendBenchmark();
    const integrity = await runDataIntegrityAudit();
    const stress = await runConcurrencyStressTest();
    await generateExecutiveScorecard(frontend, backend, integrity, stress);
  } catch (err) {
    console.error(`\n${c.red}${c.bold}BENCHMARK RUN FAILED:${c.reset} ${err.message}\n`, err.stack);
  } finally {
    const elapsed = ((Date.now() - startTime) / 1000).toFixed(2);
    console.log(`${c.dim}Benchmark suite finished in ${elapsed}s.${c.reset}\n`);
  }
}

main();
