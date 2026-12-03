from app.infrastructure import rate_limiter
from app.infrastructure.rate_limiter import RateLimits, SlidingWindowRateLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_allows_up_to_the_limit_then_reports_when_to_retry():
    clock = FakeClock()
    limiter = SlidingWindowRateLimiter(3, 60, clock)
    assert [limiter.hit("ip") for _ in range(3)] == [None, None, None]
    clock.now += 10
    assert limiter.hit("ip") == 50  # the oldest hit leaves the window in 50s


def test_the_window_slides_and_keys_are_independent():
    clock = FakeClock()
    limiter = SlidingWindowRateLimiter(1, 60, clock)
    assert limiter.hit("a") is None
    assert limiter.hit("b") is None
    assert limiter.hit("a") is not None
    clock.now += 60
    assert limiter.hit("a") is None


def test_a_rejected_attempt_is_not_counted():
    """Otherwise a client retrying in a loop would extend its own lockout forever."""
    clock = FakeClock()
    limiter = SlidingWindowRateLimiter(1, 60, clock)
    limiter.hit("a")
    for _ in range(5):
        limiter.hit("a")
    clock.now += 60
    assert limiter.hit("a") is None


def test_memory_stays_bounded_under_a_flood_of_distinct_keys(monkeypatch):
    monkeypatch.setattr(rate_limiter, "MAX_TRACKED_KEYS", 100)
    limiter = SlidingWindowRateLimiter(5, 60, FakeClock())
    for i in range(1000):
        limiter.hit(f"spoofed-{i}")
    assert len(limiter._hits) <= 100


def test_disabled_limits_never_block():
    limits = RateLimits(enabled=False)
    assert all(limits.check((limits.login_per_ip, "ip")) is None for _ in range(1000))


def test_blocked_peeks_without_recording_and_record_counts_only_when_told():
    clock = FakeClock()
    limiter = SlidingWindowRateLimiter(2, 60, clock)
    assert [limiter.blocked("k") for _ in range(5)] == [None] * 5  # peeking never uses up the budget
    limiter.record("k")
    clock.now += 15
    limiter.record("k")
    assert limiter.blocked("k") == 45  # the first failure leaves the window in 45s
    clock.now += 45
    assert limiter.blocked("k") is None


def test_rate_limits_blocked_and_record_are_inert_when_disabled():
    limits = RateLimits(enabled=False)
    for _ in range(100):
        limits.record((limits.login_failures_per_email, "a@x.com"))
    assert limits.blocked((limits.login_failures_per_email, "a@x.com")) is None
    assert limits.login_failures_per_email.blocked("a@x.com") is None  # nothing was recorded at all
