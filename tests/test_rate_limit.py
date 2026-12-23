"""Unit tests for the sliding-window rate limiter (fake clock, no sleeping)."""

from src.rate_limit import RateLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_allows_up_to_the_limit_then_blocks():
    limiter = RateLimiter(max_requests=3, window_seconds=60, clock=FakeClock())
    assert limiter.check("1.2.3.4")[0] is True
    assert limiter.check("1.2.3.4")[0] is True
    assert limiter.check("1.2.3.4")[0] is True

    allowed, retry_after = limiter.check("1.2.3.4")
    assert allowed is False
    assert 0 < retry_after <= 60


def test_window_slides_and_allows_again():
    clock = FakeClock()
    limiter = RateLimiter(max_requests=2, window_seconds=60, clock=clock)
    assert limiter.check("ip")[0] is True
    clock.advance(30)
    assert limiter.check("ip")[0] is True
    assert limiter.check("ip")[0] is False

    # After the oldest request leaves the window, one slot frees up.
    clock.advance(31)
    assert limiter.check("ip")[0] is True


def test_limits_are_per_key():
    limiter = RateLimiter(max_requests=1, window_seconds=60, clock=FakeClock())
    assert limiter.check("ip-a")[0] is True
    assert limiter.check("ip-a")[0] is False
    assert limiter.check("ip-b")[0] is True


def test_zero_limit_disables_limiting():
    limiter = RateLimiter(max_requests=0, window_seconds=60, clock=FakeClock())
    for _ in range(50):
        assert limiter.check("ip")[0] is True
