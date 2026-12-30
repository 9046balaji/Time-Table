# APIs & OpenAPI Validation

**Evidence:** `repo://backend/app/api/v1/router.py#L1-L111`, `.doc-tools/openapi.generated.json`
**Scope:** Offline FastAPI `app.openapi()` export using in-memory SQLite (no live DB or Redis required).

## Offline OpenAPI 3.1.0 Export (`backend/main.py`)

- **OpenAPI version:** `3.1.0`
- **API info version:** `1.0.0`
- **Mounted modules:** **29** router modules in `backend/app/api/v1/` (excluding `__init__.py` & `router.py`)
- **Exported paths:** **415** (includes `/health`, `/api/v1/health`, `/ready`, `/ready/jobs`)
- **Exported HTTP operations:** **554**
- **Documented tags:** **33**
- **Breaking-change check (`scripts/check_openapi_compat.py`):** **`compatible: true`**, `breaking_changes: []`

Router mounting in `backend/app/api/v1/router.py` attaches `establish_tenant_context` across protected tenant routes and `require_roles(...)` on administrative routes (`/master-data`, `/constraints` admin, `/configure`, `/import/excel`). `backend/main.py` (`_custom_openapi()`) populates `servers`, `tags`, and `components.securitySchemes.OAuth2PasswordBearer` without changing runtime authentication or authorization.

## Authentication & Request Pattern

Protected routes require a bearer JWT issued by `/api/v1/auth/token` (or `/api/v1/auth/login`). Tenant scope is derived exclusively from authenticated membership (`institution_id`), never from untrusted client headers alone.

```bash
# 1. Obtain access token (do not hardcode credentials in scripts)
curl -sf -X POST "http://localhost/api/v1/auth/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=${API_USER}&password=${API_PASSWORD}"

# 2. Call a tenant-scoped endpoint
curl -sf "http://localhost/api/v1/timetable" \
  -H "Authorization: Bearer ${ACCESS_TOKEN}"
```

Domain errors are formatted via `rfc7807_domain_exception_handler` in `backend/main.py`. Unauthenticated requests return `401`; unauthorized department/role/tenant requests return `403`; Redis revocation outage returns `503`.

## Canonical vs. Legacy Routes

| Canonical Route (OpenAPI) | Legacy Runtime Alias (`include_in_schema=False`) | Reason |
| --- | --- | --- |
| `DELETE /api/v1/configure/shifts/code/{shift_code}` | `DELETE /api/v1/configure/shifts/{shift_code}` | Avoids path collision with `PUT /shifts/{shift_id}` |
| `DELETE /api/v1/shifts/code/{shift_code}` | `DELETE /api/v1/shifts/{shift_code}` | Direct-alias parity for backward compatibility |
| `GET /api/v1/timetable` | `GET /api/v1/timetable/` | Removes trailing-slash OpenAPI error |
| `GET /api/v1/validate` | `GET /api/v1/validate/` | Removes trailing-slash OpenAPI error |

## Automated Validation Results (Final Verified Closure)

### Redocly CLI `2.99.0` (Primary Validator & Renderer)

- **Initial baseline:** `27` errors, `79` warnings (`106` total)
- **Final:** **`0` errors**, **`8` warnings** (`REDOCLY_EXIT=0`, validated in `212ms`, HTML bundle `883 KiB` in `809ms`)
  - Resolved: `security-defined` (`22 → 0`), `tag-description` (`33 → 0`), `no-identical-paths` (`2 → 0`), `no-path-trailing-slash` (`2 → 0`), `no-empty-servers` (`1 → 0`), `no-illogical-composition-keywords` (`2 → 0`, fixed `FacultyResponse.created_at`/`updated_at` in `backend/app/schemas/configure.py`), `operation-4xx-response` (`77 → 6`)
  - Evidence-backed remaining warnings (`8`):
    - `operation-4xx-response` (`6`): public zero-parameter endpoints where no 4xx body is forced
    - `info-license` (`1`): no root `LICENSE` file exists (none fabricated)
    - `no-ambiguous-paths` (`1`): `/api/v1/solve/{run_id}/status` vs `/api/v1/solve/jobs/{job_id}` (valid FastAPI static-before-param order)

### Spectral CLI `6.17.1` (OAS Style Benchmark)

- **Initial baseline:** `871` findings (`2` errors, `869` warnings)
- **Final:** **`0` errors**, **`1` warning** (`info-contact: 1` — no contact email fabricated)

## Backward Compatibility Verification (Live `TestClient`)

Canonical `DELETE /api/v1/configure/shifts/code/{shift_code}` replaces the conflicting `DELETE /shifts/{shift_code}` path in OpenAPI (`frontend/src/lib/api.ts` updated). Legacy runtime aliases remain mounted with `include_in_schema=False` and were verified via FastAPI `TestClient` (`8/8 PASS`):

- `GET /health` & `GET /api/v1/health` → `200 OK`
- `DELETE /api/v1/configure/shifts/code/MORNING` & legacy `DELETE /api/v1/configure/shifts/MORNING` → `401 Unauthorized` (fail-closed, not `404`)
- `GET /api/v1/timetable` & legacy `GET /api/v1/timetable/` → `401 Unauthorized`
- `GET /api/v1/validate` & legacy `GET /api/v1/validate/` → `401 Unauthorized`
- `scripts/check_openapi_compat.py --runtime-routes` → **`compatible: true`**, `removed_breaking: []`, `removed_from_schema_but_live: 4`

Back to [Overview](index.md).
