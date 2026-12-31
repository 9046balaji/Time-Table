# Integrate with the v1 API

Use the [Redoc reference](generated/api.html) for request bodies, parameters and response schemas. The interactive reference includes its own scripts. The [OpenAPI JSON](generated/contract.json) works offline. The contract documents HTTP routes. It does not describe every authorization check or WebSocket message.

## Sign in and verify scope

Use an approved test account and set `API_ORIGIN` to the trusted HTTPS origin without a trailing slash. Run this example in PowerShell. Keep session objects out of console transcripts.

```powershell
$base = "$env:API_ORIGIN/api/v1"
$credential = Get-Credential
$body = @{
  username = $credential.UserName
  password = $credential.GetNetworkCredential().Password
} | ConvertTo-Json
$login = Invoke-RestMethod "$base/auth/login" -Method Post -ContentType application/json -Body $body
$headers = @{Authorization = "Bearer $($login.access_token)"}
try {
  $me = Invoke-RestMethod "$base/auth/me" -Headers $headers
  $me | Select-Object institution_id, role
} finally {
  Invoke-RestMethod "$base/auth/logout" -Method Post -Headers $headers | Out-Null
  Remove-Variable credential,body,login,headers
}
```

Login accepts JSON fields `username` and `password`. The response includes `access_token`, `role` and `institution_id`. Compare the identity response with the intended membership before performing a write. The [login handler](https://github.com/9046balaji/Time-Table/blob/main/backend/app/api/v1/auth.py) issues a 24-hour token. Revocation or membership changes can end access earlier. Form-based clients can use `POST /auth/token`.

## Choose an operation

Paths below follow `/api/v1`. Substitute identifiers returned by the server. Keep the original session open when adapting the example.

| Task | Operation | Decision |
| --- | --- | --- |
| Register a tenant | `POST /institutions` | Platform administrator only. Expect 201 and retain the returned identifier. |
| Check setup | `GET /institutions/{institution_id}/readiness` | Resolve configuration gaps in the authorized institution. |
| Check academic time | `GET /institutions/{institution_id}/timegrid` | Compare periods against the intended shift before importing assignments. |
| Prepare master data | Browse the configure operations in Redoc | Resolve faculty, rooms, subjects and sections within the same scope. |
| Submit availability | `POST /self-service/faculty/me/submit` | Use the linked faculty identity. Confirmation and review are separate actions. |
| Start scheduling | `POST /solve` | Expect 202. Save the run identifier before polling. |
| Inspect a run | `GET /solve/{run_id}/status` | Use the returned run identifier. |
| Cancel a durable job | `POST /solve/jobs/{job_id}/cancel` | Read `GET /solve/jobs/{job_id}` again to confirm the terminal state. |
| Review repair | `POST /agent/sessions/{session_id}/repair-suggestion` | Check the session's current state before applying a decision. |
| Publish | `POST /timetable/versions/{version_id}/publish` | Institutional administrators or timetable committee under the role guard. Check [release rules](scheduling-engine.md#publication). |

## Submit one scoped solve

Use this example only with permission to generate in a disposable institution. Run it inside the authenticated block before logout. Obtain the year identifier and shift code from that institution. The request validator rejects null values even where the generated types allow them.

```powershell
$payload = @{
  academic_year_id = [int]$env:TEST_YEAR_ID
  shift_code = $env:TEST_SHIFT
} | ConvertTo-Json
$key = [guid]::NewGuid().ToString()
$jobHeaders = $headers.Clone()
$jobHeaders['Idempotency-Key'] = $key
$job = Invoke-RestMethod "$base/solve" -Method Post -Headers $jobHeaders -ContentType application/json -Body $payload
Invoke-RestMethod "$base/solve/jobs/$($job.run_id)" -Headers $headers |
  Select-Object run_id, status, cancel_requested
```

An accepted job can still be queued. The [durable payload](https://github.com/9046balaji/Time-Table/blob/main/backend/app/services/durable_solve_jobs.py#L477-L510) exposes the job identifier as `run_id`. Keep the same key for a transport retry of the same request. A new generation needs a new key. A missing or blank key results in 422. Resolve a readiness conflict before submitting again.

## Handle errors and upgrades

- **401** — Authenticate again. Never retry a credential loop automatically.
- **403** — Verify role, department, ownership and membership. Changing a header cannot grant access.
- **404** — Verify the identifier within the current scope.
- **409** — Read the newest state. Reconcile edits before retrying.
- **422** — Locate the failing field in the validation detail and correct its type or value.
- **503** — Check readiness and the revocation store. Honor a retry delay when present.

Use the documented path spelling, including `/timetable` and the shift deletion path `/configure/shifts/code/{shift_code}`. A hidden alias can still work without appearing in the schema. Compare the previous release contract and exercise affected clients before retiring an alias.

## Contract warnings and compatibility (2026-12-31)

| Tool | Rule | Count | Disposition |
| --- | --- | --- | --- |
| Redocly | `info-license` | 1 | Justified: proprietary SaaS API; no OSS license declared. |
| Redocly | `no-ambiguous-paths` | 2 | Verified runtime behavior: `/api/v1/solve/jobs/{job_id}`, `/api/v1/solve/{run_id}/abort`, and `/api/v1/solve/{run_id}/status` all have **two** segments after `/api/v1/solve` (three including `solve`); FastAPI registers literal `jobs` before parameterized `{run_id}`, and `abort` uses `POST` while `jobs`/`status` use `GET`. Paths retained to preserve client compatibility. |
| Redocly | `operation-4xx-response` | 6 | Probe/webhook routes without declared `4XX` schemas: `/api/v1/agent/substitute/confirm-whatsapp`, `/api/v1/agent/substitute/webhook`, `/api/v1/health`, `/health`, `/ready`, `/ready/jobs`. |
| Spectral | `info-contact` | 1 | Justified: no approved public support email configured yet. |

Comparing `generated/contract.json` (`552` operations, `413` paths) with the local pre-update baseline (`550` operations) via `scripts/check_openapi_compat.py` reports 4 removed or renamed paths (the unprefixed `DELETE` shift routes under `/configure/shifts/{shift_code}` and `/shifts/{shift_code}` moved under `/code/{shift_code}`, and trailing slashes were trimmed on `/timetable` and `/validate`) and 6 added paths (the two `/code/` routes plus `/health`, `/ready`, `/ready/jobs`, and `/api/v1/health`). No Git-tagged release OpenAPI baseline exists yet.

## Verified eight-role isolation matrix

Tested live over HTTP against an isolated two-institution stack (`SYNTH_A` = `901`, `SYNTH_B` = `902`):

| Role | Tenant | Login | `/auth/me` | Readiness `901` | Readiness `902` |
| --- | --- | --- | --- | --- | --- |
| `SUPER_ADMIN` | `901` | 200 | 200 | 200 | 200 |
| `ADMIN` | `901` | 200 | 200 | 200 | 403 |
| `INSTITUTION_ADMIN` | `901` | 200 | 200 | 200 | 403 |
| `HOD` | `901` | 200 | 200 | 200 | 403 |
| `DEPT_COORDINATOR` | `901` | 200 | 200 | 200 | 403 |
| `RESOURCE_MANAGER` | `901` | 200 | 200 | 200 | 403 |
| `FACULTY` | `901` | 200 | 200 | 200 | 403 |
| `STUDENT` | `901` | 200 | 200 | 200 | 403 |
| `INSTITUTION_ADMIN` | `902` | 200 | 200 | 403 | 200 |

Logout revocation check: `POST /auth/logout` returned `200`, and a subsequent `GET /auth/me` with the same bearer token returned `401`.
