import fs from 'fs';

const content = fs.readFileSync('log.txt', 'utf8');
const lines = content.split('\n');

const stats = {
  totalLines: lines.length,
  statusCodes: {},
  slowRequests: [],
  errors: [],
  warnings: []
};

for (let i = 0; i < lines.length; i++) {
  const line = lines[i].trim();
  if (!line) continue;

  if (line.includes('"status":')) {
    const statusMatch = line.match(/"status":\s*"(\d+)"/);
    const timeMatch = line.match(/"request_time":\s*"([\d.]+)"/);
    const reqMatch = line.match(/"request":\s*"([^"]+)"/);
    if (statusMatch) {
      const status = statusMatch[1];
      stats.statusCodes[status] = (stats.statusCodes[status] || 0) + 1;
      const reqTime = timeMatch ? parseFloat(timeMatch[1]) : 0;
      const req = reqMatch ? reqMatch[1] : '';
      if (reqTime > 0.5 || status !== '200') {
        stats.slowRequests.push({ lineNum: i + 1, status, reqTime, req });
      }
    }
  }

  const uvicornMatch = line.match(/"(?:GET|POST|PUT|DELETE)\s+([^\s]+)\s+HTTP[^"]*"\s+(\d+)/);
  if (uvicornMatch) {
    const path = uvicornMatch[1];
    const status = uvicornMatch[2];
    if (status !== '200' && status !== '101') {
      stats.errors.push({ lineNum: i + 1, path, status, line });
    }
  }

  const lower = line.toLowerCase();
  if (lower.includes('error') || lower.includes('exception') || lower.includes('traceback') || lower.includes('failed') || lower.includes('fatal')) {
    if (!line.includes('0 FAILED') && !line.includes('0 client parses') && !line.includes('Auto generated')) {
      stats.errors.push({ lineNum: i + 1, line });
    }
  }

  if (lower.includes('warn') || lower.includes('sigterm') || lower.includes('closed') || lower.includes('restart')) {
    stats.warnings.push({ lineNum: i + 1, line });
  }
}

console.log('=== LOG.TXT ANALYSIS SUMMARY ===');
console.log('Total Lines:', stats.totalLines);
console.log('HTTP Status Codes (NGINX):', stats.statusCodes);

console.log('\n--- SLOW / ANOMALOUS REQUESTS (request_time > 0.5s or non-200) ---');
for (const r of stats.slowRequests) {
  console.log(`[Line ${r.lineNum}] Status: ${r.status} | Duration: ${r.reqTime.toFixed(3)}s | Request: ${r.req}`);
}

console.log('\n--- ERRORS & EXCEPTIONS DETECTED ---');
if (stats.errors.length === 0) {
  console.log('No unhandled exceptions or error lines found!');
} else {
  for (const e of stats.errors) {
    console.log(`[Line ${e.lineNum}] ${e.line}`);
  }
}

console.log('\n--- KEY WARNINGS & LIFECYCLE EVENTS ---');
for (const w of stats.warnings.slice(0, 15)) {
  console.log(`[Line ${w.lineNum}] ${w.line}`);
}
if (stats.warnings.length > 15) {
  console.log(`... and ${stats.warnings.length - 15} more lifecycle/warning events.`);
}
