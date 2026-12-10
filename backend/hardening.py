"""Public-launch hardening (A5): rate limits, security headers, body size limit.

In-memory limits are enough at this scale: there is exactly one app worker
(see the Dockerfile), so every request sees the same counters.
"""

from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

# Map tiles, glyphs and sprites come only from OpenFreeMap, with OpenStreetMap
# raster tiles as the fallback (see web/src/components/BaseMap.tsx).
TILE_HOSTS = "https://tiles.openfreemap.org https://tile.openstreetmap.org"
CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        # MapLibre sets inline styles on its canvas and controls.
        "style-src 'self' 'unsafe-inline'",
        f"img-src 'self' data: blob: {TILE_HOSTS}",
        f"connect-src 'self' {TILE_HOSTS}",
        "font-src 'self'",
        # MapLibre runs its tile parser in a blob: web worker.
        "worker-src 'self' blob:",
        "child-src blob:",
        "object-src 'none'",
        "base-uri 'self'",
        "frame-ancestors 'none'",
        "form-action 'self'",
    ]
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "geolocation=(self), camera=(), microphone=()",
}

# Bodies we accept are small JSON (sign-up, settings, Telegram updates).
MAX_BODY_BYTES = 64 * 1024

# (requests, seconds) per client IP. Chosen to be generous for one person and
# a team sharing a phone, and tight enough to stop scripted abuse.
LIMITS: dict[str, tuple[int, float]] = {
    "signup": (5, 3600),
    "signup_day": (10, 86400),  # accounts per IP per day
    "geocode": (60, 60),
    "water": (20, 60),
    "preview": (5, 3600),
    "restore": (10, 3600),
}


class RateLimiter:
    def __init__(self, limits: dict[str, tuple[int, float]] | None = None, clock=time.monotonic):
        self.limits = dict(limits or LIMITS)
        self.clock = clock
        self._hits: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, bucket: str, key: str) -> bool:
        """Record one request; False if it is over the limit (and is then not counted)."""
        count, window = self.limits[bucket]
        now = self.clock()
        with self._lock:
            if len(self._hits) > 50_000:  # bound memory under a flood
                self._hits.clear()
            q = self._hits.setdefault((bucket, key), deque())
            while q and now - q[0] >= window:
                q.popleft()
            if len(q) >= count:
                return False
            q.append(now)
            return True

    def check(self, request: Request, *buckets: str) -> None:
        ip = client_ip(request)
        for bucket in buckets:
            if not self.hit(bucket, ip):
                raise HTTPException(429, "Too many requests from this connection. Please wait a little and try again.")


def client_ip(request: Request) -> str:
    """The caller's IP. Caddy is the only way in and appends the real address
    last to X-Forwarded-For, so the last entry is the one to trust."""
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


class HardeningMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        length = request.headers.get("content-length")
        if length is not None:
            try:
                too_big = int(length) > MAX_BODY_BYTES
            except ValueError:
                return JSONResponse({"detail": "Bad Content-Length."}, status_code=400)
            if too_big:
                return JSONResponse({"detail": "Request too large."}, status_code=413)
        elif request.method in ("POST", "PUT", "PATCH") and "chunked" in request.headers.get("transfer-encoding", ""):
            return JSONResponse({"detail": "Send a Content-Length."}, status_code=411)
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response


async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    """Never send a stack trace to the caller; the error type goes to the log."""
    import logging

    logging.getLogger("heatshield.api").error("unhandled %s on %s", type(exc).__name__, request.url.path)
    return JSONResponse({"detail": "Something went wrong on our side. Please try again."}, status_code=500)
