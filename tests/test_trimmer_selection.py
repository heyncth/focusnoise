import math
import random

import pytest

from focusnoise import InvalidSelectionError, Selection, clamp_selection, format_timecode


def test_selection_normal_in_range_unchanged() -> None:
    sel = clamp_selection(100.0, 500.0, 1000.0)
    assert sel == Selection(start_ms=100.0, end_ms=500.0)


def test_selection_inverted_range_swaps() -> None:
    sel = clamp_selection(500.0, 100.0, 1000.0)
    assert sel == Selection(start_ms=100.0, end_ms=500.0)


def test_selection_out_of_bounds_clamps() -> None:
    assert clamp_selection(-50.0, 2000.0, 1000.0) == Selection(0.0, 1000.0)
    assert clamp_selection(-50.0, 100.0, 1000.0) == Selection(0.0, 100.0)


def test_selection_short_span_expands_right_when_it_fits() -> None:
    sel = clamp_selection(100.0, 105.0, 1000.0)
    assert sel == Selection(100.0, 110.0)


def test_selection_short_span_expands_left_at_right_boundary() -> None:
    sel = clamp_selection(995.0, 1000.0, 1000.0)
    assert sel == Selection(990.0, 1000.0)


def test_selection_exact_min_span_untouched() -> None:
    sel = clamp_selection(100.0, 110.0, 1000.0)
    assert sel == Selection(100.0, 110.0)


def test_selection_expands_after_inversion_and_clamp() -> None:
    sel = clamp_selection(105.0, 102.0, 1000.0)
    assert sel == Selection(102.0, 112.0)


def test_selection_exact_10ms_accepted() -> None:
    sel = clamp_selection(0.0, 10.0, 1000.0)
    assert sel.end_ms - sel.start_ms == pytest.approx(10.0)


@pytest.mark.parametrize(
    ("start", "end", "duration"),
    [
        (float("nan"), 100.0, 1000.0),
        (0.0, float("inf"), 1000.0),
        (0.0, 100.0, float("nan")),
        (0.0, 100.0, float("inf")),
        (0.0, 100.0, 5.0),
        (0.0, 100.0, 9.999),
    ],
)
def test_selection_invalid_raises(start, end, duration) -> None:
    with pytest.raises(InvalidSelectionError):
        clamp_selection(start, end, duration)


@pytest.mark.parametrize(
    "bad_min",
    [0, -1, float("nan"), float("inf"), True, False, "10", None],
)
def test_selection_bad_min_duration_raises_value_error(bad_min) -> None:
    with pytest.raises(ValueError):
        clamp_selection(0.0, 100.0, 1000.0, min_duration_ms=bad_min)


def test_selection_property_randomized() -> None:
    rng = random.Random(2026)
    for _ in range(500):
        duration = rng.uniform(10.0, 5000.0)
        start = rng.uniform(-200.0, duration + 200.0)
        end = rng.uniform(-200.0, duration + 200.0)
        min_duration = rng.uniform(0.1, min(duration, 100.0))
        sel = clamp_selection(start, end, duration, min_duration_ms=min_duration)
        assert 0.0 <= sel.start_ms < sel.end_ms <= duration
        assert sel.end_ms - sel.start_ms >= min_duration - 1e-9
        assert isinstance(sel, Selection)


@pytest.mark.parametrize(
    ("ms", "expected"),
    [
        (0, "00:00.00"),
        (999, "00:00.99"),
        (59999, "00:59.99"),
        (60000, "01:00.00"),
        (3599999, "59:59.99"),
        (3600000, "01:00:00.00"),
        (100, "00:00.10"),
        (9.9, "00:00.00"),
        (-500, "00:00.00"),
        (3661000, "01:01:01.00"),
    ],
)
def test_format_timecode(ms, expected) -> None:
    assert format_timecode(ms) == expected


def test_format_timecode_large_hours() -> None:
    assert format_timecode(3600000 * 100) == "100:00:00.00"


def test_format_timecode_nan_raises() -> None:
    with pytest.raises(ValueError):
        format_timecode(float("nan"))
    with pytest.raises(ValueError):
        format_timecode(float("inf"))


def test_format_timecode_floors_centiseconds() -> None:
    assert format_timecode(19.9) == "00:00.01"
    assert format_timecode(19.999) == "00:00.01"
    assert format_timecode(20.0) == "00:00.02"
