import time
from typing import Dict, Tuple, List
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class SolverRateLimiterMiddleware(BaseHTTPMiddleware):
    """
    Sliding-window token bucket rate limiter for solver trigger endpoints.
    Protects CPU/OR-Tools pools from concurrent exhaustion (RFC 6585 compliance).
    Default: max 10 solver runs per 60 seconds per IP.
    """

    def __init__(self, app, max_requests: int = 10, window_seconds: int = 60):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.requests_log: Dict[str, List[float]] = {}

    def _clean_old_requests(self, client_ip: str, now: float) -> List[float]:
        cutoff = now - self.window_seconds
        current = [t for t in self.requests_log.get(client_ip, []) if t > cutoff]
        self.requests_log[client_ip] = current
        return current

    def is_rate_limited(self, client_ip: str) -> Tuple[bool, int]:
        """Checks if client has exceeded the rate limit. Returns (is_limited, retry_after)."""
        now = time.time()
        active = self._clean_old_requests(client_ip, now)
        if len(active) >= self.max_requests:
            oldest = active[0]
            retry_after = max(1, int(self.window_seconds - (now - oldest)))
            return True, retry_after
        active.append(now)
        self.requests_log[client_ip] = active
        return False, 0

    def reset(self):
        """Clears rate limit state (useful in test teardown)."""
        self.requests_log.clear()

    async def dispatch(self, request: Request, call_next):
        # Only rate limit POST requests to solver trigger endpoints
        path = request.url.path
        if request.method == "POST" and ("/solve" in path and not path.endswith("/abort")):
            client_ip = request.client.host if request.client else "127.0.0.1"
            limited, retry_after = self.is_rate_limited(client_ip)
            if limited:
                return JSONResponse(
                    status_code=429,
                    content={
                        "type": "https://timetable.vignan.ac.in/errors/rate-limit-exceeded",
                        "title": "Too Many Requests",
                        "status": 429,
                        "code": "SOLVER_RATE_LIMIT_EXCEEDED",
                        "detail": f"Solver request rate limit exceeded ({self.max_requests} runs / {self.window_seconds}s). Retry after {retry_after} seconds.",
                        "retry_after": retry_after
                    },
                    headers={"Retry-After": str(retry_after)}
                )

        return await call_next(request)


class AuthRateLimiterMiddleware(BaseHTTPMiddleware):
    """
    Sliding-window rate limiter for authentication endpoints (/auth/login and /auth/token).
    Protects against brute-force password guessing and credential stuffing attacks.
    Default: max 10 authentication requests per 60 seconds per IP.
    """

    def __init__(self, app, max_requests: int = 10, window_seconds: int = 60):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.requests_log: Dict[str, List[float]] = {}

    def _clean_old_requests(self, client_ip: str, now: float) -> List[float]:
        cutoff = now - self.window_seconds
        current = [t for t in self.requests_log.get(client_ip, []) if t > cutoff]
        self.requests_log[client_ip] = current
        return current

    def is_rate_limited(self, client_ip: str) -> Tuple[bool, int]:
        """Checks if client has exceeded the authentication rate limit. Returns (is_limited, retry_after)."""
        now = time.time()
        active = self._clean_old_requests(client_ip, now)
        if len(active) >= self.max_requests:
            oldest = active[0]
            retry_after = max(1, int(self.window_seconds - (now - oldest)))
            return True, retry_after
        active.append(now)
        self.requests_log[client_ip] = active
        return False, 0

    def reset(self):
        """Clears authentication rate limit state (useful in test teardown)."""
        self.requests_log.clear()

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if request.method == "POST" and ("/auth/login" in path or "/auth/token" in path):
            client_ip = request.client.host if request.client else "127.0.0.1"
            limited, retry_after = self.is_rate_limited(client_ip)
            if limited:
                return JSONResponse(
                    status_code=429,
                    content={
                        "type": "https://timetable.vignan.ac.in/errors/auth-rate-limit-exceeded",
                        "title": "Too Many Authentication Requests",
                        "status": 429,
                        "code": "AUTH_RATE_LIMIT_EXCEEDED",
                        "detail": f"Too many authentication attempts ({self.max_requests} attempts / {self.window_seconds}s). Please retry after {retry_after} seconds.",
                        "retry_after": retry_after,
                    },
                    headers={"Retry-After": str(retry_after)},
                )

        return await call_next(request)

