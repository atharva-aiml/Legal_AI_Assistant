"""In-process sliding-window rate limiting.

One uvicorn worker per instance (Dockerfile), so a per-process limiter is a
real per-instance limit. With N Cloud Run instances an attacker gets up to N
times each budget — still bounded, and no Redis to run. If the backend ever
goes multi-worker or scales wide, move these counters to a shared store."""

import threading
import time
from collections import deque
from collections.abc import Callable

# Hard ceiling on tracked keys per limiter, so a flood of distinct keys
# (spoofed IPs, random emails) can't grow memory without bound.
MAX_TRACKED_KEYS = 10_000


class SlidingWindowRateLimiter:
    def __init__(self, limit: int, window_seconds: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.limit = limit
        self.window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()  # sync handlers run on FastAPI's threadpool

    def hit(self, key: str) -> float | None:
        """Records one attempt for `key`. Returns None if it's allowed, or the
        number of seconds until the next attempt would be (attempt not recorded)."""
        with self._lock:
            now = self._clock()
            hits = self._live_hits(key, now)
            if len(hits) >= self.limit:
                return max(hits[0] + self.window - now, 0.0)
            hits.append(now)
            return None

    def blocked(self, key: str) -> float | None:
        """Like hit(), without recording anything — for budgets that only
        count some outcomes (e.g. failed logins), recorded later via record()."""
        with self._lock:
            now = self._clock()
            hits = self._live_hits(key, now)
            return max(hits[0] + self.window - now, 0.0) if len(hits) >= self.limit else None

    def record(self, key: str) -> None:
        with self._lock:
            now = self._clock()
            self._live_hits(key, now).append(now)

    def _live_hits(self, key: str, now: float) -> deque[float]:
        """The key's attempts still inside the window (caller holds the lock)."""
        hits = self._hits.get(key)
        if hits is None:
            if len(self._hits) >= MAX_TRACKED_KEYS:
                self._evict(now)
            hits = self._hits[key] = deque()
        cutoff = now - self.window
        while hits and hits[0] <= cutoff:
            hits.popleft()
        return hits

    def _evict(self, now: float) -> None:
        cutoff = now - self.window
        for key in [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]:
            del self._hits[key]
        # Still full of live keys: drop the oldest-inserted half.
        if len(self._hits) >= MAX_TRACKED_KEYS:
            for key in list(self._hits)[: MAX_TRACKED_KEYS // 2]:
                del self._hits[key]


class RateLimits:
    """Every limit the API enforces, in one place. Budgets are generous for a
    human using the app and tight for a script hammering it."""

    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled
        # Whole /api surface, per client IP — a backstop against floods.
        self.api_per_ip = SlidingWindowRateLimiter(600, 60)
        # Login brute force. Every attempt counts per IP (one IP spraying many
        # accounts). Only FAILED attempts count per account — tightly per
        # (IP, account), loosely per account alone (many IPs on one account).
        # Counting every attempt per account let anyone lock a Lawyer out with
        # ten bad guesses; now that takes a sustained 50 failures an hour from
        # several IPs, while a guesser still gets at most ~50 tries an hour.
        self.login_per_ip = SlidingWindowRateLimiter(20, 5 * 60)
        self.login_failures_per_ip_and_email = SlidingWindowRateLimiter(10, 15 * 60)
        self.login_failures_per_email = SlidingWindowRateLimiter(50, 60 * 60)
        self.register_per_ip = SlidingWindowRateLimiter(20, 60 * 60)
        self.email_check_per_ip = SlidingWindowRateLimiter(30, 60)
        # A stolen session shouldn't be able to brute-force the current password.
        self.change_password_per_lawyer = SlidingWindowRateLimiter(5, 15 * 60)
        # Each chat question is a paid/quota'd LLM call over a whole Matter.
        self.chat_per_lawyer = SlidingWindowRateLimiter(10, 60)
        self.upload_per_lawyer = SlidingWindowRateLimiter(30, 60)

    def check(self, *checks: tuple[SlidingWindowRateLimiter, str]) -> float | None:
        """Applies each (limiter, key); returns seconds-to-wait for the first
        one exceeded, or None when all allow it."""
        if not self.enabled:
            return None
        for limiter, key in checks:
            retry_after = limiter.hit(key)
            if retry_after is not None:
                return retry_after
        return None

    def blocked(self, *checks: tuple[SlidingWindowRateLimiter, str]) -> float | None:
        """check() without recording — seconds-to-wait for the first exhausted budget, or None."""
        if not self.enabled:
            return None
        for limiter, key in checks:
            retry_after = limiter.blocked(key)
            if retry_after is not None:
                return retry_after
        return None

    def record(self, *checks: tuple[SlidingWindowRateLimiter, str]) -> None:
        if self.enabled:
            for limiter, key in checks:
                limiter.record(key)
