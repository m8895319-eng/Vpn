"""Simple in-memory sliding-window rate limiter (per key)."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, cost: float = 1.0) -> bool:
        """Return True if the request is allowed, False if the limit is hit."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) + cost > self.limit:
                return False
            for _ in range(int(cost)):
                q.append(now)
            # opportunistic cleanup to avoid unbounded growth
            if len(self._hits) > 10_000:
                for k in list(self._hits):
                    if not self._hits[k] or now - self._hits[k][-1] > self.window:
                        del self._hits[k]
            return True

    def retry_after(self, key: str) -> int:
        with self._lock:
            q = self._hits.get(key)
            if not q:
                return 0
            elapsed = time.monotonic() - q[0]
            return max(1, int(self.window - elapsed) + 1)


class LoginRateLimiter(RateLimiter):
    """Limits failed login attempts per IP (successful logins reset the counter)."""

    def __init__(self, limit: int, window_seconds: float = 900):
        super().__init__(limit, window_seconds)

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)
