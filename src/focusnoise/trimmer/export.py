import math
import os
import struct
import tempfile
from typing import Sequence

from .decode import decode_file
from .selection import clamp_selection


def _validate_sample_rate(sample_rate: int) -> int:
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int):
        raise ValueError("sample_rate must be an integer in [16000, 96000]")
    if sample_rate < 16000 or sample_rate > 96000:
        raise ValueError("sample_rate must be an integer in [16000, 96000]")
    return sample_rate


def _pcm16_bytes(samples: Sequence[float]) -> bytes:
    ints: list[int] = []
    for sample in samples:
        if not math.isfinite(sample):
            raise ValueError("samples must be finite")
        value = max(-1.0, min(1.0, float(sample)))
        ints.append(max(-32768, min(32767, int(round(value * 32767)))))
    if not ints:
        return b""
    return struct.pack(f"<{len(ints)}h", *ints)


def _riff_bytes(data: bytes, sample_rate: int) -> bytes:
    data_len = len(data)
    if data_len > 0xFFFFFFFF - 36:
        raise ValueError("WAV data exceeds RIFF size limit")
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_len,
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        sample_rate,
        sample_rate * 2,
        2,
        16,
        b"data",
        data_len,
    )
    return header + data


def _atomic_write(output_path, payload: bytes) -> None:
    path = os.fspath(output_path)
    directory = os.path.dirname(os.path.abspath(path))
    fd, temp_path = tempfile.mkstemp(prefix=".focusnoise-", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
        os.replace(temp_path, path)
    except BaseException:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise


def export_wav(pcm_samples: Sequence[float], sample_rate: int, output_path) -> None:
    rate = _validate_sample_rate(sample_rate)
    data = _pcm16_bytes(pcm_samples)
    _atomic_write(output_path, _riff_bytes(data, rate))


def trim_wav(
    input_path,
    output_path,
    start_ms: float,
    end_ms: float,
    min_duration_ms: float = 10.0,
) -> None:
    audio = decode_file(input_path)
    sample_rate = audio.sample_rate
    samples = audio.samples
    duration_ms = len(samples) * 1000.0 / sample_rate
    selection = clamp_selection(start_ms, end_ms, duration_ms, min_duration_ms)

    start_idx = math.floor(selection.start_ms * sample_rate / 1000.0 + 0.5)
    end_idx = math.floor(selection.end_ms * sample_rate / 1000.0 + 0.5)
    count = len(samples)
    start_idx = max(0, min(start_idx, count - 1))
    end_idx = max(start_idx + 1, min(end_idx, count))

    if audio.pcm16_le is not None:
        data = audio.pcm16_le[start_idx * 2 : end_idx * 2]
    else:
        data = _pcm16_bytes(samples[start_idx:end_idx])

    _atomic_write(output_path, _riff_bytes(data, sample_rate))
