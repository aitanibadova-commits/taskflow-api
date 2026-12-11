"""Token-bucket rate limiting, per client IP.

In-memory and per process: fine for a single instance. With several replicas,
put the buckets in Redis instead (same algorithm, atomic Lua script).
"""

from __future__ import annotations

import math
import threading
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class TokenBucket:
    def __init__(self, rate_per_minute: int):
        self.capacity = rate_per_minute
        self.refill_per_sec = rate_per_minute / 60
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def take(self, key: str) -> tuple[bool, int, float]:
        """Returns (allowed, tokens left, seconds until the next token)."""
        now = time.monotonic()
        with self._lock:
            tokens, last = self._buckets.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.refill_per_sec)
            allowed = tokens >= 1
            if allowed:
                tokens -= 1
            self._buckets[key] = (tokens, now)
            if len(self._buckets) > 50_000:  # forget idle clients
                cutoff = now - 600
                self._buckets = {k: v for k, v in self._buckets.items() if v[1] > cutoff}
        retry = 0.0 if allowed else (1 - tokens) / self.refill_per_sec
        return allowed, int(tokens), retry


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, per_minute: int, login_per_minute: int):
        super().__init__(app)
        self.general = TokenBucket(per_minute)
        self.login = TokenBucket(login_per_minute)

    async def dispatch(self, request: Request, call_next):
        ip = request.client.host if request.client else "unknown"
        sensitive = request.url.path in ("/auth/login", "/auth/register")
        bucket = self.login if sensitive else self.general
        allowed, left, retry = bucket.take(f"{'auth' if sensitive else 'api'}:{ip}")
        if not allowed:
            return JSONResponse(
                {"detail": "too many requests"},
                status_code=429,
                headers={"Retry-After": str(math.ceil(retry)), "X-RateLimit-Limit": str(bucket.capacity),
                         "X-RateLimit-Remaining": "0"},
            )
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(bucket.capacity)
        response.headers["X-RateLimit-Remaining"] = str(left)
        return response
