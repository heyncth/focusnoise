import struct

import pytest


def _encode_samples(channel_samples, bits: int) -> bytes:
    out = bytearray()
    for value in channel_samples:
        if bits == 8:
            out.append(int(value) & 0xFF)
        elif bits == 16:
            out += struct.pack("<h", int(value))
        elif bits == 24:
            out += int(value).to_bytes(3, "little", signed=True)
        elif bits == 32:
            out += struct.pack("<i", int(value))
        else:
            raise ValueError(bits)
    return bytes(out)


def write_wav(
    path,
    channels_samples,
    bits: int = 16,
    sample_rate: int = 48000,
    format_tag: int = 1,
):
    """Write a simple PCM WAV. ``channels_samples`` is one list per channel."""
    channel_count = len(channels_samples)
    frames = len(channels_samples[0])
    frame_bytes = bits // 8
    interleaved = bytearray()
    if format_tag == 3:
        for frame in range(frames):
            for channel in channels_samples:
                interleaved += struct.pack("<f", float(channel[frame]))
        frame_bytes = 4
    else:
        for frame in range(frames):
            for channel in channels_samples:
                chunk = _encode_samples([channel[frame]], bits)
                interleaved += chunk
        frame_bytes = (bits // 8) * channel_count
    data = bytes(interleaved)
    block_align = frame_bytes
    byte_rate = sample_rate * block_align
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + len(data),
        b"WAVE",
        b"fmt ",
        16,
        format_tag,
        channel_count,
        sample_rate,
        byte_rate,
        block_align,
        bits,
        b"data",
        len(data),
    )
    path.write_bytes(header + data)
    return path


def read_wav_header(path):
    raw = path.read_bytes()
    fields = struct.unpack("<4sI4s4sIHHIIHH4sI", raw[:44])
    return {
        "riff": fields[0],
        "riff_size": fields[1],
        "wave": fields[2],
        "fmt": fields[3],
        "fmt_size": fields[4],
        "audio_format": fields[5],
        "channels": fields[6],
        "sample_rate": fields[7],
        "byte_rate": fields[8],
        "block_align": fields[9],
        "bits": fields[10],
        "data_id": fields[11],
        "data_len": fields[12],
        "payload": raw[44:],
        "header_len": 44,
    }


@pytest.fixture
def make_wav(tmp_path):
    counter = {"n": 0}

    def _make(channels_samples, bits=16, sample_rate=48000, format_tag=1):
        counter["n"] += 1
        return write_wav(
            tmp_path / f"sample{counter['n']}.wav",
            channels_samples,
            bits=bits,
            sample_rate=sample_rate,
            format_tag=format_tag,
        )

    return _make
