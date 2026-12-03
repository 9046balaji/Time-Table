"""HTTP response security headers and cookie-auth CSRF middleware for enterprise API hardening."""

import secrets
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach standard security headers, strict API no-store caching, and cookie CSRF guard."""

    async def dispatch(self, request: Request, call_next) -> Response:
        # Enforce double-submit CSRF only when cookie-based auth is used without Bearer token
        if (
            request.method.upper() not in _SAFE_METHODS
            and not request.headers.get("authorization", "").lower().startswith("bearer ")
            and request.cookies.get("access_token")
        ):
            csrf_cookie = request.cookies.get("csrf_token") or ""
            csrf_header = request.headers.get("x-csrf-token") or ""
            if not csrf_cookie or not csrf_header or not secrets.compare_digest(csrf_cookie, csrf_header):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "CSRF validation failed: missing or mismatched X-CSRF-Token."},
                )

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
