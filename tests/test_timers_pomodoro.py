from dataclasses import FrozenInstanceError, replace

import pytest

from focusnoise import (
    POMODORO_PRESETS,
    PomodoroConfig,
    PomodoroState,
    format_status,
    next_phase,
    remaining_seconds,
)


def test_config_defaults_and_presets() -> None:
    config = PomodoroConfig()
    assert config.focus_min == 25.0
    assert config.short_break_min == 5.0
    assert config.long_break_min == 15.0
    assert config.sessions_before_long == 4
    assert set(POMODORO_PRESETS) == {"classic", "deep", "single_block"}
    assert POMODORO_PRESETS["classic"] == PomodoroConfig(25, 5, 15, 4)
    assert POMODORO_PRESETS["deep"] == PomodoroConfig(52, 17, 25, 4)
    assert POMODORO_PRESETS["single_block"] == PomodoroConfig(90, 0, 0, 1)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"focus_min": 0},
        {"focus_min": -1},
        {"focus_min": float("nan")},
        {"focus_min": float("inf")},
        {"focus_min": -float("inf")},
        {"focus_min": True},
        {"focus_min": "25"},
        {"short_break_min": -0.1},
        {"short_break_min": float("nan")},
        {"short_break_min": float("inf")},
        {"short_break_min": True},
        {"long_break_min": -1},
        {"long_break_min": float("nan")},
        {"long_break_min": float("inf")},
        {"long_break_min": True},
        {"sessions_before_long": 0},
        {"sessions_before_long": -1},
        {"sessions_before_long": 4.0},
        {"sessions_before_long": True},
        {"sessions_before_long": "4"},
    ],
)
def test_invalid_config_values_raise_value_error(kwargs) -> None:
    with pytest.raises(ValueError):
        PomodoroConfig(**kwargs)


def test_zero_break_durations_and_fractional_values_are_valid() -> None:
    config = PomodoroConfig(1.5, 0, 0, 1)
    assert config.focus_min == 1.5
    assert config.short_break_min == 0.0
    assert config.long_break_min == 0.0
    assert config.sessions_before_long == 1


def test_state_is_frozen() -> None:
    state = PomodoroState.start(PomodoroConfig(), 0.0)
    with pytest.raises(FrozenInstanceError):
        state.phase = "short_break"


@pytest.mark.parametrize("now", [float("nan"), float("inf"), True, "0"])
def test_start_rejects_non_finite_or_bad_now(now) -> None:
    with pytest.raises(ValueError):
        PomodoroState.start(PomodoroConfig(), now)


def test_start_state_and_remaining_formula() -> None:
    config = PomodoroConfig()
    state = PomodoroState.start(config, 100.0)
    assert state == PomodoroState(
        phase="focus",
        cycle=1,
        started_at=100.0,
        accumulated_elapsed_s=0.0,
        paused=False,
    )
    assert remaining_seconds(state, config, 100.0) == pytest.approx(1500.0)
    assert remaining_seconds(state, config, 100.0 + 24 * 60 + 12) == pytest.approx(48.0)
    assert remaining_seconds(state, config, 100.0 + 5000.0) == 0.0


def test_full_cycle_and_wrap_around() -> None:
    config = POMODORO_PRESETS["classic"]
    now = 0.0
    state = PomodoroState.start(config, now)
    expected = [
        ("short_break", 1),
        ("focus", 2),
        ("short_break", 2),
        ("focus", 3),
        ("short_break", 3),
        ("focus", 4),
        ("long_break", 4),
        ("focus", 1),
    ]
    for index in range(24):
        phase, cycle = expected[index % len(expected)]
        duration = (
            config.focus_min * 60
            if state.phase == "focus"
            else config.short_break_min * 60
            if state.phase == "short_break"
            else config.long_break_min * 60
        )
        now += duration
        assert next_phase(state, config, now - 0.001) is state
        new_state = next_phase(state, config, now)
        assert new_state.phase == phase
        assert new_state.cycle == cycle
        assert new_state.started_at == now
        assert new_state.accumulated_elapsed_s == 0.0
        assert new_state.paused is False
        state = new_state


def test_next_phase_returns_same_state_while_running_or_paused() -> None:
    config = PomodoroConfig()
    state = PomodoroState.start(config, 0.0)
    assert next_phase(state, config, 1.0) is state
    assert next_phase(state, config, 1499.999) is state
    paused = state.pause(100.0)
    assert next_phase(paused, config, 10_000.0) is paused


def test_single_block_skips_zero_duration_breaks() -> None:
    config = POMODORO_PRESETS["single_block"]
    state = PomodoroState.start(config, 0.0)
    result = next_phase(state, config, 5400.0)
    assert result == PomodoroState(
        phase="focus",
        cycle=1,
        started_at=5400.0,
        accumulated_elapsed_s=0.0,
        paused=False,
    )


def test_zero_short_break_skips_to_next_cycle_but_long_break_waits() -> None:
    config = PomodoroConfig(1, 0, 2, 2)
    state = PomodoroState.start(config, 0.0)
    after_focus1 = next_phase(state, config, 60.0)
    assert after_focus1.phase == "focus"
    assert after_focus1.cycle == 2
    after_focus2 = next_phase(after_focus1, config, 120.0)
    assert after_focus2.phase == "long_break"
    assert after_focus2.cycle == 2
    after_long = next_phase(after_focus2, config, 120.0 + 120.0)
    assert after_long.phase == "focus"
    assert after_long.cycle == 1
    assert after_long.started_at == 240.0


def test_pause_and_resume_accumulate_elapsed_without_drift() -> None:
    config = PomodoroConfig()
    state = PomodoroState.start(config, 100.0)
    assert remaining_seconds(state, config, 110.0) == pytest.approx(1490.0)
    paused = state.pause(110.0)
    assert paused.paused is True
    assert paused.started_at == 110.0
    assert paused.accumulated_elapsed_s == pytest.approx(10.0)
    assert remaining_seconds(paused, config, 1000.0) == pytest.approx(1490.0)
    assert paused.pause(500.0) is paused
    resumed = paused.resume(200.0)
    assert resumed.paused is False
    assert resumed.started_at == 200.0
    assert resumed.accumulated_elapsed_s == pytest.approx(10.0)
    assert remaining_seconds(resumed, config, 205.0) == pytest.approx(1485.0)
    assert resumed.resume(300.0) is resumed


def test_pause_clamps_negative_delta_to_zero() -> None:
    state = PomodoroState.start(PomodoroConfig(), 100.0)
    paused = state.pause(90.0)
    assert paused.accumulated_elapsed_s == 0.0
    assert paused.started_at == 90.0
    assert paused.paused is True


def test_clock_jumps_and_remaining_clamp() -> None:
    config = PomodoroConfig(10, 1, 2, 2)
    state = PomodoroState.start(config, 0.0)
    assert remaining_seconds(state, config, 300.0) == pytest.approx(300.0)
    assert remaining_seconds(state, config, 600.0) == 0.0
    jumped = next_phase(state, config, 600.0)
    assert jumped.phase == "short_break"
    assert jumped.cycle == 1
    assert jumped.started_at == 600.0


def test_format_status_examples_and_ceiling() -> None:
    config = PomodoroConfig()
    focus2 = PomodoroState(phase="focus", cycle=2, started_at=0.0)
    assert format_status(focus2, config, 48.0) == "24:12 • Focus 2/4"
    assert format_status(focus2, config, 48.2) == "24:12 • Focus 2/4"
    short = PomodoroState(phase="short_break", cycle=1, started_at=0.0)
    assert format_status(short, config, 0.0) == "05:00 • Short break"
    long = PomodoroState(phase="long_break", cycle=4, started_at=0.0)
    assert format_status(long, config, 0.0) == "15:00 • Long break"
    expired = replace(focus2, started_at=0.0)
    assert format_status(expired, config, 5000.0) == "00:00 • Focus 2/4"


def test_format_status_uses_hours_at_one_hour_or_more() -> None:
    config = POMODORO_PRESETS["single_block"]
    state = PomodoroState.start(config, 0.0)
    assert format_status(state, config, 0.0) == "01:30:00 • Focus 1/1"
    long = PomodoroState(
        phase="focus", cycle=1, started_at=0.0, accumulated_elapsed_s=0.0
    )
    assert format_status(long, PomodoroConfig(120, 0, 0, 1), 0.0) == (
        "02:00:00 • Focus 1/1"
    )
    boundary = PomodoroState(
        phase="focus",
        cycle=1,
        started_at=0.0,
        accumulated_elapsed_s=0.0,
    )
    assert format_status(boundary, PomodoroConfig(60, 0, 0, 1), 0.2) == (
        "01:00:00 • Focus 1/1"
    )


def test_functions_are_pure_and_do_not_mutate_inputs() -> None:
    config = PomodoroConfig()
    state = PomodoroState.start(config, 0.0)
    paused = state.pause(10.0)
    before_state = replace(state)
    before_paused = replace(paused)
    before_config = replace(config)
    assert remaining_seconds(state, config, 20.0) == remaining_seconds(
        state, config, 20.0
    )
    assert next_phase(state, config, 1500.0) == next_phase(
        state, config, 1500.0
    )
    assert format_status(state, config, 20.0) == format_status(
        state, config, 20.0
    )
    assert state == before_state
    assert paused == before_paused
    assert config == before_config
