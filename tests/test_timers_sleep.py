import math

import pytest

from focusnoise import SleepTimer


class _FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.mark.parametrize(
    "duration",
    [None, 10, 300, 900, 1800, 3600, 7200, 86400],
)
def test_valid_durations_and_default_fades(duration) -> None:
    timer = SleepTimer(duration)
    assert timer.duration_s == duration
    if duration is None:
        assert timer.fade_s == 0.0
    else:
        assert timer.fade_s == pytest.approx(min(60.0, duration * 0.1))
    assert timer.fade_curve == "equal_power"


@pytest.mark.parametrize(
    "duration",
    [9, -1, 10.5, 10.0, 300.0, True, False, float("nan"), float("inf"), "60"],
)
def test_invalid_durations_raise(duration) -> None:
    with pytest.raises(ValueError):
        SleepTimer(duration)


def test_fade_and_curve_validation() -> None:
    timer = SleepTimer(300, fade_s=5)
    assert timer.fade_s == 5.0
    assert SleepTimer(300, fade_s=0).fade_s == 0.0
    assert SleepTimer(300, fade_s=300).fade_s == 300.0
    for bad in (-1, -0.1, 300.1, float("nan"), float("inf"), True, "5"):
        with pytest.raises(ValueError):
            SleepTimer(300, fade_s=bad)
    for curve in ("equal_power", "linear"):
        assert SleepTimer(300, fade_curve=curve).fade_curve == curve
    for curve in ("cosine", "", None, 1):
        with pytest.raises(ValueError):
            SleepTimer(300, fade_curve=curve)


def test_no_timer_is_off_forever() -> None:
    clock = _FakeClock(100.0)
    timer = SleepTimer(None, clock=clock)
    assert timer.remaining_seconds() is None
    assert timer.is_expired() is False
    assert timer.fade_gain() == 1.0
    timer.start()
    clock.advance(1_000_000.0)
    assert timer.remaining_seconds() is None
    assert timer.is_expired() is False
    assert timer.fade_gain() == 1.0


def test_clock_anchor_remaining_and_expiry() -> None:
    clock = _FakeClock(50.0)
    timer = SleepTimer(300, clock=clock)
    assert timer.remaining_seconds() == 300
    assert timer.is_expired() is False
    assert timer.fade_gain() == 1.0

    timer.start()
    assert timer.started_at == 50.0
    assert timer.remaining_seconds() == 300
    assert timer.is_expired() is False
    assert timer.fade_gain() == 1.0

    clock.advance(123.25)
    assert timer.remaining_seconds() == pytest.approx(176.75)
    assert timer.is_expired() is False

    clock.advance(176.75)
    assert timer.remaining_seconds() == 0.0
    assert timer.is_expired() is True
    assert timer.fade_gain() == 0.0

    clock.advance(10.0)
    assert timer.remaining_seconds() == 0.0
    assert timer.is_expired() is True
    assert timer.fade_gain() == 0.0


def test_start_resets_anchor_from_current_clock() -> None:
    clock = _FakeClock(10.0)
    timer = SleepTimer(30, clock=clock)
    timer.start()
    clock.advance(20.0)
    assert timer.remaining_seconds() == pytest.approx(10.0)
    timer.start()
    assert timer.remaining_seconds() == pytest.approx(30.0)
    assert timer.is_expired() is False


def test_no_drift_over_ten_thousand_clock_advances() -> None:
    clock = _FakeClock(0.0)
    timer = SleepTimer(300, clock=clock)
    timer.start()
    for _ in range(10_000):
        clock.advance(0.025)
        expected = max(0.0, 300.0 - clock.now)
        assert timer.remaining_seconds() == pytest.approx(expected, abs=1e-12)
        assert timer.is_expired() is (clock.now >= 300.0)


def test_default_equal_power_fade_curve() -> None:
    clock = _FakeClock(0.0)
    timer = SleepTimer(300, clock=clock)
    timer.start()
    clock.now = 269.999
    assert timer.fade_gain() == 1.0
    clock.now = 270.0
    assert timer.fade_gain() == pytest.approx(1.0)
    clock.now = 285.0
    assert timer.fade_gain() == pytest.approx(math.cos(math.pi / 4.0))
    clock.now = 299.5
    expected = math.cos(((299.5 - 270.0) / 30.0) * math.pi / 2.0)
    assert timer.fade_gain() == pytest.approx(expected)
    clock.now = 300.0
    assert timer.fade_gain() == 0.0


def test_linear_fade_curve() -> None:
    clock = _FakeClock(0.0)
    timer = SleepTimer(300, fade_s=60, fade_curve="linear", clock=clock)
    timer.start()
    clock.now = 239.999
    assert timer.fade_gain() == 1.0
    clock.now = 240.0
    assert timer.fade_gain() == pytest.approx(1.0)
    clock.now = 270.0
    assert timer.fade_gain() == pytest.approx(0.5)
    clock.now = 299.0
    assert timer.fade_gain() == pytest.approx(1.0 / 60.0)
    clock.now = 300.0
    assert timer.fade_gain() == 0.0
    clock.now = 1000.0
    assert timer.fade_gain() == 0.0


def test_fade_gain_is_monotonic_non_increasing() -> None:
    for curve in ("equal_power", "linear"):
        clock = _FakeClock(0.0)
        timer = SleepTimer(60, fade_curve=curve, clock=clock)
        timer.start()
        previous = 1.0
        for step in range(601):
            clock.now = step * 0.1
            gain = timer.fade_gain()
            assert 0.0 <= gain <= 1.0
            assert gain <= previous + 1e-15
            previous = gain
        assert previous == 0.0


def test_zero_fade_jumps_to_zero_at_expiry() -> None:
    clock = _FakeClock(0.0)
    timer = SleepTimer(30, fade_s=0, clock=clock)
    timer.start()
    clock.now = 29.999
    assert timer.fade_gain() == 1.0
    clock.now = 30.0
    assert timer.fade_gain() == 0.0
    assert timer.is_expired() is True


def test_sixty_second_stall_expires_immediately() -> None:
    clock = _FakeClock(0.0)
    timer = SleepTimer(300, clock=clock)
    timer.start()
    clock.now = 265.0
    assert timer.fade_gain() == 1.0
    clock.now = 325.0
    assert timer.is_expired() is True
    assert timer.remaining_seconds() == 0.0
    assert timer.fade_gain() == 0.0
    clock.now = 2000.0
    assert timer.is_expired() is True
    assert timer.fade_gain() == 0.0
