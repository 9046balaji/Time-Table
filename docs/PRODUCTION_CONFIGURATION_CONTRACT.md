# Production configuration contract

This contract describes values that production Compose must receive from the deployment environment or its secret store. `docker-compose.prod.yml` only wires the values into containers; it does not start or provision the external Laya or WAHA services.

## Required deployment values

| Variable | Required by | Contract |
|---|---|---|
| `ALLOWED_ORIGINS` | API | JSON array containing only the production browser origins, for example `["https://timetable.example.edu"]`. Do not reuse a localhost-only development value. |
| `MCP_ALLOWED_HOSTS` | API | Comma-separated exact hostnames and ports trusted by the MCP DNS-rebinding guard. Do not use wildcards. |
| `NEXT_PUBLIC_API_URL` | Frontend build | Public API origin/path embedded in the frontend image. Must identify the deployment's actual API endpoint. |
| `NEXT_PUBLIC_WS_URL` | Frontend build | Public WebSocket origin/path embedded in the frontend image. Must match the deployment's actual WebSocket endpoint. |
| `LAYA_SERVICE_URL` | API and Celery worker | URL reachable from both containers. Production Compose has no `laya_gpu` service, so the previous implicit `http://laya_gpu:8001` value is invalid unless that service is separately provided on the same network. |
| `WAHA_BASE_URL` | API and Celery worker | URL of the externally operated WAHA gateway. Production Compose intentionally does not declare a WAHA container. |
| `WAHA_API_KEY_PLAIN` | API and Celery worker | Plain client key matching the external gateway's configured API key. Supply through the deployment secret store. |
| `WAHA_WEBHOOK_HMAC_KEY` | API and Celery worker | Shared secret used to verify external gateway webhooks. Supply through the deployment secret store. |
| `WAHA_SESSION` | API and Celery worker | Gateway session name. Defaults to `default`. |
| `WHATSAPP_GATEWAY_MODE` | API and Celery worker | Defaults to `waha`; the gateway must be externally reachable and authenticated before enabling production dispatch. |

Production Compose also requires PostgreSQL, restricted application DB, Redis, and JWT secrets. Because `TIMETABLE_APP_PASSWORD` and `REDIS_PASSWORD` are embedded in connection URLs, supply URL-safe passwords containing only ASCII letters, digits, `_`, and `-` unless URL encoding is added to connection construction. If the optional reconciler is enabled, credentials embedded in `TIMETABLE_DISPATCH_RECONCILER_DATABASE_URL` must also be URL-encoded. `GEMINI_API_KEY` is optional; without it, Gemini remains disabled. It must never be entered in the database-backed Settings page.

Alternate notification integrations are optional pass-throughs: Meta WhatsApp requires both `META_WHATSAPP_TOKEN` and `META_WHATSAPP_PHONE_ID`; SendGrid requires both `SENDGRID_API_KEY` and `NOTIFICATION_FROM_EMAIL`. If absent, dispatcher code reports simulated/unavailable delivery rather than claiming delivery. `FRONTEND_BASE_URL` is an optional authenticated analytics link base. These are process environment values, not database settings.

## Operational limits

- Do not run production Compose with the development `ALLOWED_ORIGINS` value from a local example environment.
- The API and worker must use the same Laya endpoint, WAHA endpoint, session, and signing configuration so inference and asynchronous notifications behave consistently.
- A WAHA URL or credential being present does not prove delivery. Before enabling production dispatch, verify the external gateway identity, TLS, network route, key match, webhook signature, and delivery/readback behavior in an approved non-production environment.
- The checked-in `docker/nginx/nginx.conf` currently has its HTTPS server block commented out, while production Compose publishes port 443. The stack therefore does not currently terminate TLS on that port. Configure and validate TLS at this Nginx instance or an explicitly documented trusted upstream before production traffic; do not treat the port mapping alone as TLS readiness.
- Changing runtime values requires recreating the affected containers. `NEXT_PUBLIC_*` values are required production build arguments and require rebuilding the frontend image.
- This change does not deploy or restart services, change live environment credentials, or provision external services.

## Static validation

To validate interpolation and Compose syntax without printing resolved settings, provide non-production dummy values for every required variable and run:

```powershell
docker compose -f docker-compose.prod.yml config --quiet
```

Do not paste resolved Compose output into tickets or logs because it can contain interpolated credentials.
