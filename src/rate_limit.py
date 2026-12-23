"""A small in-memory sliding-window rate limiter.

Each client IP gets a list of timestamps for its recent requests.
On every new request we drop timestamps older than the window, then
allow the request only if fewer than ``max_requests`` remain.

Trade-off (also noted in the README): this lives in one process's
memory, so it resets on restart and does not work across multiple
server instances. For a single-instance student project that is
fine; a bigger deployment would move this to Redis or similar.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Callable


class RateLimiter:
    """Sliding-window limiter keyed by client IP (or any string)."""

    def __init__(
        self,
        max_requests: int = 30,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        # max_requests <= 0 means "limiting disabled", which is handy
        # for local testing.
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, float]:
        """Record a request for ``key`` if allowed.

        Returns ``(allowed, retry_after_seconds)``. When the request
        is blocked, ``retry_after_seconds`` is how long until the
        oldest request in the window falls out of it.
        """
        if self.max_requests <= 0:
            return True, 0.0

        now = self._clock()
        cutoff = now - self.window_seconds

        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= cutoff:
                hits.popleft()

            if len(hits) >= self.max_requests:
                retry_after = max(0.0, hits[0] + self.window_seconds - now)
                return False, retry_after

            hits.append(now)
            return True, 0.0

    def reset(self) -> None:
        """Forget all recorded requests (mainly useful in tests)."""
        with self._lock:
            self._hits.clear()
