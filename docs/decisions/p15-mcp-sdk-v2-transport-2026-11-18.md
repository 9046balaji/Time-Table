# ADR P15: Additive MCP SDK v2 transport

- **Status:** Implemented in source; isolated SDK/client acceptance passed; routed Linux/PostgreSQL acceptance and deployment remain pending.
- **Date:** 2026-11-18
- **Scope:** Official Model Context Protocol transport for bounded timetable agent tools.
- **Database schema:** No schema or Alembic change is proposed.

## Context

The existing `/api/v1/agent/mcp/rpc` handler is a custom JSON-RPC 2.0 dispatcher. It supports a bounded `tools/list` and `tools/call` shape, but it is not an MCP Streamable HTTP transport and does not implement protocol negotiation, `server/discover`, the 2026-07-28 per-request metadata, or the standard routing headers. It must remain available for existing callers.

The former production requirements pinned Pydantic 2.9.0 and Uvicorn 0.30.0 and did not declare the MCP SDK. The official Python SDK v2 line supports the 2026-07-28 protocol and legacy handshake-era clients. `mcp==2.3.0` requires Pydantic 2.12 or newer, Uvicorn 0.31.1 or newer, `httpx2>=2.10.0`, `sse-starlette>=3.0.0`, OpenTelemetry API, and matching exact `mcp-types==2.3.0`. The complete backend requirements were resolved and installed in an external disposable Python 3.11 virtual environment with the exact pins below; the `heart` environment and live containers were not changed.

The existing `agent_router` is included by the protected API router with `establish_tenant_context`. A Starlette `Mount` of the SDK app will not execute FastAPI router dependencies. Therefore the mounted endpoint must enforce the same bearer-token, membership, and tenant-context rules at its ASGI boundary. Tenant identity must come only from verified membership, never from MCP arguments or caller-supplied headers.

The SDK's mounted app does not run its own lifespan. The parent FastAPI lifespan must enter and close the SDK session manager. The current host lifespan also performs database readiness and SQLite-only development bootstrap; those responsibilities must be retained.

## Decision

1. Keep `/api/v1/agent/mcp/rpc` and its current request/response behavior backward-compatible.
2. Add an official SDK v2 Streamable HTTP endpoint at `/api/v1/agent/mcp/v2/`.
3. Implement the MCP server in a dedicated module, separate from the legacy JSON-RPC dispatcher. Register only executable, currently authorized tools. Do not advertise writes, schedule publication, formal proofs, or accreditation claims through this endpoint.
4. Put a fail-closed ASGI authentication and tenant wrapper in front of the mounted SDK app. Reuse existing token and membership validation. Bind the authenticated `institution_id` for the request lifetime and always reset context on exit. Keep every data access tenant-scoped.
5. Use the SDK's 2026-07-28 stateless path and standard per-request metadata/routing headers. Configure the SDK's transport host/DNS security explicitly; do not disable it globally.
6. Enter the SDK session manager exactly once from the existing FastAPI lifespan and preserve current database startup/shutdown behavior.
7. Do not modify database models, migrations, or live database state for P15. A later persistence feature requires its own owner-approved contract and ADR.

## Dependency plan

The implementation change must first pass a clean Python 3.11 dependency resolution. Candidate declarations are:

- `mcp==2.3.0`
- `pydantic==2.12.5`
- `uvicorn[standard]==0.35.0`
- `starlette==0.38.6` (keeps the FastAPI 0.115.0 compatibility range)
- `sse-starlette==3.0.3` (compatible with the pinned Starlette while satisfying the SDK)
- SDK transitive dependencies, including `httpx2>=2.10.0`, `opentelemetry-api>=1.28.0`, `typing-extensions>=4.13.0`, `typing-inspection>=0.4.1`, and `anyio>=4.9`, are resolved by pip
- `mcp-types==2.3.0` is required transitively by the SDK and must not be independently versioned.
- Retain existing `httpx==0.27.2` unless resolver evidence requires a separately reviewed change; the SDK v2 transport uses the distinct `httpx2` package.

These exact direct pins are recorded in `backend/requirements.txt`. `docker-compose.yml` passes the explicit `MCP_ALLOWED_HOSTS` setting to the backend, with safe local defaults and the documented production host. The live backend image was not rebuilt or restarted during source implementation.

## Security and compatibility requirements

- Missing, invalid, expired, revoked, or inactive-member credentials fail closed before the SDK handles a request.
- Foreign-tenant resource identifiers return the same not-found behavior as existing API routes.
- The verified tenant identity is request-scoped; no mutable global tenant state is allowed.
- Preserve authorization boundaries for each exposed tool, plus existing CORS, request logging, and rate limiting.
- Allow only explicitly required MCP headers through cross-origin requests and configure trusted Host/DNS-rebinding protections.
- Do not return tool exceptions, credentials, or raw internal database details to MCP clients.
- The legacy RPC endpoint remains covered by its existing contract tests.

## Verification plan

1. Resolve and install the dependency set in an isolated environment without changing the active `heart` environment. Confirm FastAPI 0.115.0, its Starlette range, SQLAlchemy, Celery, and the MCP SDK coexist.
2. Run Pydantic-sensitive model, API, auth, serialization, and migration tests after the dependency update.
3. Add a protocol test using the official SDK `Client` against the mounted ASGI application. Verify `server/discover`, 2026-07-28 negotiation, tool listing/calling, header/body agreement, JSON-RPC errors, notification behavior, and no legacy `initialize` on the modern path.
4. Add auth/tenant tests for missing/invalid/revoked tokens, cross-tenant reads, attempts to select a tenant through tool arguments, and correct context cleanup after exceptions.
5. Retain the existing legacy `ping`, request-envelope, tool-call, and tenant-scoping regressions.
6. Run authenticated PostgreSQL/worker acceptance only in the project's disposable database router; preserve the live database and `laya_gpu`.
7. Build or restart only an isolated backend test image after all source tests pass. Do not rebuild or restart the live backend as part of P15.

## Runtime risks

- Pydantic 2.9 to 2.12+ can change model validation, coercion, and serialization across unrelated backend code. A focused MCP test pass is insufficient; run the integrated backend suite and review any changed API contracts.
- Uvicorn's standard extras include platform-specific optional wheels. Verify the Python 3.11 x64 Linux container and Conda/Windows resolver independently.
- `pydantic-core` is a platform/Python-ABI wheel; install the compatible wheel for each test/deployment environment rather than copying a virtual environment between operating systems.
- `httpx2` is a distinct SDK dependency and does not replace application imports of `httpx`.
- The mounted-app lifespan and auth wrapper are security-critical. Missing either can cause every request to fail or bypass existing router dependency enforcement.
- No timetable generation acceptance is implied by MCP protocol tests; P08 remains its separate gate.

## Consequences

- P15 gains a versioned, SDK-backed protocol surface without breaking existing clients or changing persistence.
- The backend dependency stack moves forward and requires broad regression verification before image rollout.
- The legacy endpoint remains custom and must not be described as a compliant MCP transport.
- Full P15 closure requires the official client, tenant-auth, and isolated PostgreSQL acceptance tests to pass; the ADR alone is not implementation evidence.

## Implemented source and evidence (2026-11-18)

- Added `backend/app/services/mcp_v2_server.py`, exposing only `detect_room_clashes` and `validate_candidate_conflicts` through the official SDK. Each HTTP request is revalidated with the existing active-membership/revocation authority, bound to that verified institution, and reset in a `finally` block.
- Mounted at `/api/v1/agent/mcp/v2/`; parent FastAPI lifespan enters the SDK session manager. The legacy `/api/v1/agent/mcp/rpc` dispatcher remains unchanged.
- DNS-rebinding protection is enabled. Trusted hosts come from `MCP_ALLOWED_HOSTS`; browser origins come from `ALLOWED_ORIGINS`. The endpoint is omitted in older local environments without SDK v2, while production backend requirements pin the SDK.
- Complete backend requirements installed successfully in `C:\\Temp\\p15-sdk-venv` using a separate temporary requirements file; `pip check` reported no broken requirements. No files in the active Conda environment were changed.
- Focused local acceptance with that environment: official SDK `Client(mode="auto")` negotiated `2026-07-28`, discovered and listed exactly the two bounded tools, called the candidate checker, rejected missing/invalid bearer credentials, ignored caller-supplied `institution_id` in favor of authenticated tenant 901, and confirmed tenant context restoration. MCP v2 transport and legacy contract suites passed together.
- Related Pydantic-sensitive auth/security suites passed under Pydantic 2.12.5. These local tests do not replace the routed Linux/PostgreSQL test run or the integrated backend suite required before deployment.

## References

- [Official Python SDK v2 release](https://github.com/modelcontextprotocol/python-sdk/releases)
- [Official SDK ASGI mounting guidance](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/run/asgi.md)
- [Official SDK dependency metadata](https://github.com/modelcontextprotocol/python-sdk/blob/main/pyproject.toml)
- [MCP 2026-07-28 specification release](https://blog.modelcontextprotocol.io/posts/2026-07-28/)
