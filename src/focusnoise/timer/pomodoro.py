import math
from dataclasses import dataclass, replace
from typing import Literal

Phase = Literal["focus", "short_break", "long_break"]


def _validate_duration(name: str, value: float, *, allow_zero: bool) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if allow_zero:
        if value < 0.0:
            raise ValueError(f"{name} must be >= 0")
    elif value <= 0.0:
        raise ValueError(f"{name} must be > 0")
    return float(value)


def _validate_now(now: float) -> float:
    if (
        isinstance(now, bool)
        or not isinstance(now, (int, float))
        or not math.isfinite(now)
    ):
        raise ValueError("now must be a finite number")
    return float(now)


@dataclass(frozen=True)
class PomodoroConfig:
    focus_min: float = 25.0
    short_break_min: float = 5.0
    long_break_min: float = 15.0
    sessions_before_long: int = 4

    def __post_init__(self) -> None:
        focus = _validate_duration(
            "focus_min", self.focus_min, allow_zero=False
        )
        short_break = _validate_duration(
            "short_break_min", self.short_break_min, allow_zero=True
        )
        long_break = _validate_duration(
            "long_break_min", self.long_break_min, allow_zero=True
        )
        sessions = self.sessions_before_long
        if (
            isinstance(sessions, bool)
            or not isinstance(sessions, int)
            or sessions < 1
        ):
            raise ValueError("sessions_before_long must be an integer >= 1")
        object.__setattr__(self, "focus_min", focus)
        object.__setattr__(self, "short_break_min", short_break)
        object.__setattr__(self, "long_break_min", long_break)


@dataclass(frozen=True)
class PomodoroState:
    phase: Phase
    cycle: int
    started_at: float
    accumulated_elapsed_s: float = 0.0
    paused: bool = False

    @classmethod
    def start(cls, config: PomodoroConfig, now: float) -> "PomodoroState":
        return cls(
            phase="focus",
            cycle=1,
            started_at=_validate_now(now),
            accumulated_elapsed_s=0.0,
            paused=False,
        )

    def pause(self, now: float) -> "PomodoroState":
        now = _validate_now(now)
        if self.paused:
            return self
        return replace(
            self,
            started_at=now,
            accumulated_elapsed_s=self.accumulated_elapsed_s
            + max(0.0, now - self.started_at),
            paused=True,
        )

    def resume(self, now: float) -> "PomodoroState":
        now = _validate_now(now)
        if not self.paused:
            return self
        return replace(self, started_at=now, paused=False)


def _phase_duration(config: PomodoroConfig, phase: Phase) -> float:
    if phase == "focus":
        return config.focus_min * 60.0
    if phase == "short_break":
        return config.short_break_min * 60.0
    if phase == "long_break":
        return config.long_break_min * 60.0
    raise ValueError(f"unknown phase: {phase}")


def remaining_seconds(
    state: PomodoroState, config: PomodoroConfig, now: float
) -> float:
    now = _validate_now(now)
    elapsed = state.accumulated_elapsed_s
    if not state.paused:
        elapsed += now - state.started_at
    return max(0.0, _phase_duration(config, state.phase) - elapsed)


def next_phase(
    state: PomodoroState, config: PomodoroConfig, now: float
) -> PomodoroState:
    now = _validate_now(now)
    if state.paused or remaining_seconds(state, config, now) > 0.0:
        return state
    phase = state.phase
    cycle = state.cycle
    while True:
        if phase == "focus":
            phase = (
                "short_break"
                if cycle < config.sessions_before_long
                else "long_break"
            )
        elif phase == "short_break":
            phase = "focus"
            cycle += 1
        elif phase == "long_break":
            phase = "focus"
            cycle = 1
        else:
            raise ValueError(f"unknown phase: {phase}")
        if _phase_duration(config, phase) > 0.0:
            break
    return PomodoroState(
        phase=phase,
        cycle=cycle,
        started_at=now,
        accumulated_elapsed_s=0.0,
        paused=False,
    )


def format_status(
    state: PomodoroState, config: PomodoroConfig, now: float
) -> str:
    seconds = math.ceil(remaining_seconds(state, config, now))
    if seconds >= 3600:
        hours, remainder = divmod(seconds, 3600)
        minutes, sec = divmod(remainder, 60)
        clock_text = f"{hours:02d}:{minutes:02d}:{sec:02d}"
    else:
        minutes, sec = divmod(seconds, 60)
        clock_text = f"{minutes:02d}:{sec:02d}"
    if state.phase == "focus":
        label = f"Focus {state.cycle}/{config.sessions_before_long}"
    elif state.phase == "short_break":
        label = "Short break"
    elif state.phase == "long_break":
        label = "Long break"
    else:
        raise ValueError(f"unknown phase: {state.phase}")
    return f"{clock_text} \u2022 {label}"


POMODORO_PRESETS = {
    "classic": PomodoroConfig(25.0, 5.0, 15.0, 4),
    "deep": PomodoroConfig(52.0, 17.0, 25.0, 4),
    "single_block": PomodoroConfig(90.0, 0.0, 0.0, 1),
}
