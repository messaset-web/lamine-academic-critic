"""Lightweight per-client API rate limiting for the single-instance Render deployment.

Counters live in process memory. They reset on restart and are not shared across
multiple instances; use a shared store if the service is ever scaled horizontally.
"""
from collections import deque
from ipaddress import ip_address
from math import ceil
from threading import Lock
import time

from flask import jsonify, request


API_LIMITS = {
    # (window seconds, maximum requests in that window)
    "/api/critique": ((60, 5), (3600, 30)),
    "/api/literary-research": ((60, 3), (3600, 20)),
    "/api/compare": ((60, 3), (3600, 15)),
    "/api/extract-document": ((60, 8), (3600, 40)),
    "/api/grammar": ((60, 8), (3600, 40)),
    "/api/dictionary": ((60, 20), (3600, 100)),
    "/api/poet-identification": ((60, 5), (3600, 30)),
}


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window counter with atomic multi-window checks."""

    def __init__(self, rules=None, max_tracked_buckets=20000):
        self.rules = rules or API_LIMITS
        self.max_tracked_buckets = max(2, int(max_tracked_buckets))
        self._events = {}
        self._lock = Lock()
        self._checks = 0

    def check(self, endpoint, client_id, now=None):
        windows = self.rules.get(endpoint)
        if not windows:
            return None

        current = time.monotonic() if now is None else now
        keys = [(endpoint, client_id, window) for window, _ in windows]

        with self._lock:
            # Keep per-client isolation. If the bounded table is full, prune
            # expired entries before refusing only the previously unseen client.
            if not all(key in self._events for key in keys):
                if len(self._events) + len(keys) > self.max_tracked_buckets:
                    self._prune(current)
                if len(self._events) + len(keys) > self.max_tracked_buckets:
                    return {
                        "retry_after": 60,
                        "limit": min(limit for _, limit in windows),
                        "capacity_limited": True,
                    }

            buckets = []
            blocked_waits = []
            for key, (window, limit) in zip(keys, windows):
                bucket = self._events.setdefault(key, deque())
                cutoff = current - window
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                buckets.append(bucket)
                if len(bucket) >= limit:
                    blocked_waits.append(bucket[0] + window - current)

            self._checks += 1
            if self._checks % 1000 == 0:
                self._prune(current)

            if blocked_waits:
                return {
                    "retry_after": max(1, ceil(max(blocked_waits))),
                    "limit": min(limit for _, limit in windows),
                }

            for bucket in buckets:
                bucket.append(current)

        return None

    def _prune(self, current):
        """Bound memory by removing expired buckets for inactive client keys."""
        for key, bucket in list(self._events.items()):
            window = key[2]
            cutoff = current - window
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if not bucket:
                self._events.pop(key, None)


rate_limiter = SlidingWindowRateLimiter()


def _client_identity():
    """Use Cloudflare's edge-supplied client IP on Render; never trust raw XFF."""
    forwarded = request.headers.get("CF-Connecting-IP", "").strip()
    if forwarded:
        try:
            return ip_address(forwarded).compressed
        except ValueError:
            pass

    # Safe fallback: remote_addr may identify the Render proxy rather than each
    # visitor, but avoids accepting a caller-forged X-Forwarded-For value.
    return request.remote_addr or "unknown"


def register_api_rate_limits(blueprint):
    """Install the API limits as an app-wide hook via an already registered blueprint."""
    @blueprint.before_app_request
    def enforce_api_rate_limit():
        rule = API_LIMITS.get(request.path)
        if rule is None:
            return None

        result = rate_limiter.check(request.path, _client_identity())
        if result is None:
            return None

        response = jsonify({
            "error": "وصلت إلى الحد المؤقت للطلبات. انتظر قليلاً ثم حاول مجدداً.",
            "retry_after_seconds": result["retry_after"],
        })
        response.status_code = 429
        response.headers["Retry-After"] = str(result["retry_after"])
        response.headers["Cache-Control"] = "no-store"
        return response
