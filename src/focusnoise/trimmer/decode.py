"""Audio decoding: stdlib PCM WAV reader plus optional soundfile fallback."""

import os
import struct
from dataclasses import dataclass
from pathlib import Path

from ..errors import UnsupportedFormatError


@dataclass
class DecodedAudio:
    sample_rate: int
    samples: list[float]  # channel 0, normalized to [-1.0, 1.0]
    pcm16_le: bytes | None = None


def _fail(path, reason: str) -> UnsupportedFormatError:
    return UnsupportedFormatError(f"Cannot decode {path}: {reason}")


def _parse_wav(data: bytes, path) -> DecodedAudio:
    if len(data) < 12:
        raise _fail(path, "file is too short for a RIFF/WAVE header")
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise _fail(path, "not a RIFF/WAVE file")

    fmt: tuple[int, int, int, int] | None = None
    pcm_data: bytes | None = None
    offset = 12
    total = len(data)
    while offset + 8 <= total:
        chunk_id = data[offset : offset + 4]
        (chunk_size,) = struct.unpack_from("<I", data, offset + 4)
        body_start = offset + 8
        body_end = body_start + chunk_size
        if body_end > total:
            raise _fail(path, f"truncated {chunk_id!r} chunk")
        if chunk_id == b"fmt ":
            if chunk_size < 16:
                raise _fail(path, "fmt chunk is too short")
            (
                format_tag,
                channels,
                sample_rate,
                _byte_rate,
                _block_align,
                bits,
            ) = struct.unpack_from("<HHIIHH", data, body_start)
            fmt = (format_tag, channels, sample_rate, bits)
        elif chunk_id == b"data":
            pcm_data = data[body_start:body_end]
        offset = body_end + (chunk_size & 1)

    if fmt is None:
        raise _fail(path, "missing fmt chunk")
    if pcm_data is None:
        raise _fail(path, "missing data chunk")

    format_tag, channels, sample_rate, bits = fmt
    if format_tag != 1:
        raise _fail(path, f"unsupported WAV format tag {format_tag}")
    if channels <= 0:
        raise _fail(path, "channel count must be positive")
    if sample_rate <= 0:
        raise _fail(path, "sample rate must be positive")
    if bits not in (8, 16, 24, 32):
        raise _fail(path, f"unsupported PCM bit depth {bits}")

    bytes_per_sample = bits // 8
    frame_size = bytes_per_sample * channels
    if len(pcm_data) % frame_size != 0:
        raise _fail(path, "data chunk is not a whole number of frames")
    frame_count = len(pcm_data) // frame_size

    samples: list[float] = []
    pcm16_le: bytes | None = None
    if bits == 16:
        raw = bytearray()
        for frame in range(frame_count):
            base = frame * frame_size
            chunk = pcm_data[base : base + 2]
            raw.extend(chunk)
            (value,) = struct.unpack_from("<h", chunk)
            samples.append(value / 32768.0)
        pcm16_le = bytes(raw)
    elif bits == 8:
        for frame in range(frame_count):
            value = pcm_data[frame * frame_size]
            samples.append((value - 128) / 128.0)
    elif bits == 24:
        for frame in range(frame_count):
            base = frame * frame_size
            value = int.from_bytes(pcm_data[base : base + 3], "little", signed=True)
            samples.append(value / 8388608.0)
    else:  # 32-bit signed
        for frame in range(frame_count):
            base = frame * frame_size
            (value,) = struct.unpack_from("<i", pcm_data, base)
            samples.append(value / 2147483648.0)

    return DecodedAudio(sample_rate=sample_rate, samples=samples, pcm16_le=pcm16_le)


def _decode_with_soundfile(path) -> DecodedAudio:
    try:
        import soundfile as sf
    except Exception as exc:  # pragma: no cover - depends on environment
        raise _fail(path, f"soundfile is unavailable ({exc})") from exc
    try:
        info = sf.info(os.fspath(path))
        frames = int(info.frames)
        channels = int(info.channels)
        sample_rate = int(info.samplerate)
        if channels <= 0 or sample_rate <= 0:
            raise _fail(path, "invalid audio stream metadata")
        if frames <= 0:
            return DecodedAudio(sample_rate=sample_rate, samples=[])
        import numpy as np

        array, _ = sf.read(
            os.fspath(path), dtype="float64", always_2d=True, frames=frames
        )
    except UnsupportedFormatError:
        raise
    except Exception as exc:
        if not isinstance(exc, Exception):  # pragma: no cover
            raise
        raise _fail(
            path,
            f"unsupported or corrupt audio ({exc}); M4A/AAC is out of scope in v1.0",
        ) from exc
    if array.ndim != 2 or array.shape[0] == 0:
        return DecodedAudio(sample_rate=sample_rate, samples=[])
    channel_zero = array[:, 0]
    # Verify finiteness on the decoded samples.
    finite = np.isfinite(channel_zero)
    if not bool(finite.all()):
        raise _fail(path, "decoded audio contains non-finite samples")
    return DecodedAudio(sample_rate=sample_rate, samples=[float(v) for v in channel_zero])


def decode_file(path) -> DecodedAudio:
    """Decode ``path`` into mono channel-0 samples.

    RIFF/WAVE PCM files are parsed with the stdlib reader only. Other inputs
    are attempted with the optional ``soundfile`` backend.
    """
    source = Path(os.fspath(path))
    try:
        data = source.read_bytes()
    except OSError as exc:
        raise _fail(path, f"read failed ({exc})") from exc
    if len(data) == 0:
        raise _fail(path, "file is empty")
    if len(data) >= 4 and data[:4] == b"RIFF":
        return _parse_wav(data, path)
    return _decode_with_soundfile(path)
