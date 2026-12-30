import math
import os
import struct
import tempfile
from typing import Sequence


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
