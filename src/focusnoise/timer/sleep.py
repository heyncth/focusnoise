import math
import time


class SleepTimer:
    def __init__(
        self,
        duration_s=None,
        *,
        fade_s: float | None = None,
        fade_curve: str = "equal_power",
        clock=time.monotonic,
    ) -> None:
        if duration_s is not None:
            if (
                isinstance(duration_s, bool)
                or not isinstance(duration_s, int)
                or duration_s < 10
            ):
                raise ValueError(
                    "duration_s must be None or an integer >= 10"
                )
            duration_s = int(duration_s)
        if fade_curve not in ("equal_power", "linear"):
            raise ValueError(
                "fade_curve must be 'equal_power' or 'linear'"
            )
        if not callable(clock):
            raise ValueError("clock must be callable")
        if fade_s is None:
            fade_s = (
                min(60.0, duration_s * 0.1)
                if duration_s is not None
                else 0.0
            )
        else:
            if (
                isinstance(fade_s, bool)
                or not isinstance(fade_s, (int, float))
                or not math.isfinite(fade_s)
                or fade_s < 0.0
            ):
                raise ValueError("fade_s must be finite and >= 0")
            fade_s = float(fade_s)
            if duration_s is not None and fade_s > duration_s:
                raise ValueError("fade_s must be <= duration_s")
        self.duration_s = duration_s
        self.fade_s = float(fade_s)
        self.fade_curve = fade_curve
        self._clock = clock
        self.started_at = None

    def _elapsed(self) -> float:
        if self.started_at is None:
            raise RuntimeError("timer has not started")
        return self._clock() - self.started_at

    def start(self) -> None:
        self.started_at = self._clock()

    def remaining_seconds(self) -> float | None:
        if self.duration_s is None:
            return None
        if self.started_at is None:
            return self.duration_s
        return max(0.0, self.duration_s - self._elapsed())

    def is_expired(self) -> bool:
        if self.duration_s is None or self.started_at is None:
            return False
        return self._elapsed() >= self.duration_s

    def fade_gain(self) -> float:
        if (
            self.duration_s is None
            or self.started_at is None
            or self.fade_s == 0.0
        ):
            return 0.0 if self.is_expired() else 1.0
        elapsed = self._elapsed()
        duration = self.duration_s
        if elapsed >= duration:
            return 0.0
        fade = self.fade_s
        start = duration - fade
        if elapsed <= start:
            return 1.0
        t = min(1.0, max(0.0, (elapsed - start) / fade))
        if t >= 1.0:
            return 0.0
        if self.fade_curve == "equal_power":
            return math.cos(t * math.pi / 2.0)
        return 1.0 - t
