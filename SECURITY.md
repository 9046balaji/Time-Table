# Security Policy

## Reporting a Vulnerability

Please report suspected security vulnerabilities privately to the repository security maintainers rather than opening a public issue. Include:
- Affected component, endpoint, or container image
- Steps to reproduce or minimal proof-of-concept
- Expected vs. actual security impact

Do not attach live institutional data, credentials, or production tokens.

## Security Architecture & Controls

- **Multi-tenant isolation:** PostgreSQL Row-Level Security (RLS), scoped foreign keys, and restricted non-superuser runtime role (`timetable_app`).
- **Authentication & RBAC:** JWT validation with revocation boundary (`issued_at_ms <= user_revoked_at`), cookie CSRF double-submit guard, and explicit role/ownership enforcement.
- **Upload safety:** `.xlsx` uploads enforce 15 MB compressed cap, OOXML magic-byte check, ZIP-bomb bounds (entry count, single/total uncompressed limits, compression ratio, path-traversal, and encryption rejection).
- **Edge & response headers:** `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/`, and `Content-Security-Policy-Report-Only` in Nginx.
- **Log hygiene:** `_SensitiveDataRedactionFilter` redacts Bearer tokens, passwords, secrets, API keys, and DSN credentials.
- **Residual risks & exception expiry:** Unfixed advisories must be tracked in `RESIDUAL_RISK_REGISTER_V32.json` (never silently suppressed). Exceptions require an explicit owner, timestamp, rationale, and non-expired ISO expiry date enforced by `scripts/check_saas_completion.py`.

## Related Operational Documentation

- [FINAL_SECURITY_REMEDIATION_REPORT.md](docs/FINAL_SECURITY_REMEDIATION_REPORT.md)
- [FINAL_DATABASE_MIGRATION_RUNBOOK.md](docs/FINAL_DATABASE_MIGRATION_RUNBOOK.md)
- [PRODUCTION_CONFIGURATION_CONTRACT.md](docs/PRODUCTION_CONFIGURATION_CONTRACT.md)
