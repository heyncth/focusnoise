"""Selection clamping and timecode formatting."""

import math
from dataclasses import dataclass

from ..errors import InvalidSelectionError


@dataclass(frozen=True)
class Selection:
    start_ms: float
    end_ms: float


def clamp_selection(
    start_ms: float,
    end_ms: float,
    duration_ms: float,
    min_duration_ms: float = 10.0,
) -> Selection:
    if (
        isinstance(min_duration_ms, bool)
        or not isinstance(min_duration_ms, (int, float))
        or not math.isfinite(min_duration_ms)
        or min_duration_ms <= 0
    ):
        raise ValueError("min_duration_ms must be a finite positive number")

    try:
        duration = float(duration_ms)
        start = float(start_ms)
        end = float(end_ms)
    except (TypeError, ValueError) as exc:
        raise InvalidSelectionError("selection values must be numbers") from exc

    if not (math.isfinite(duration) and math.isfinite(start) and math.isfinite(end)):
        raise InvalidSelectionError("selection values must be finite")
    if duration < min_duration_ms:
        raise InvalidSelectionError(
            "audio duration is shorter than the minimum selection duration"
        )

    start = max(0.0, min(duration, start))
    end = max(0.0, min(duration, end))
    if end < start:
        start, end = end, start

    if end - start < min_duration_ms:
        if start + min_duration_ms <= duration:
            end = start + min_duration_ms
        else:
            end = duration
            start = duration - min_duration_ms

    return Selection(start_ms=start, end_ms=end)


def format_timecode(ms: float) -> str:
    try:
        value = float(ms)
    except (TypeError, ValueError) as exc:
        raise ValueError("ms must be a finite number") from exc
    if not math.isfinite(value):
        raise ValueError("ms must be a finite number")
    if value < 0:
        value = 0.0
    total_centiseconds = int(value // 10)
    centiseconds = total_centiseconds % 100
    total_seconds = total_centiseconds // 100
    seconds = total_seconds % 60
    total_minutes = total_seconds // 60
    if total_minutes < 60:
        return f"{total_minutes:02d}:{seconds:02d}.{centiseconds:02d}"
    hours = total_minutes // 60
    minutes = total_minutes % 60
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{centiseconds:02d}"
