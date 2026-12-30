import math
import struct
import subprocess
import sys

from focusnoise import MixConfig, NoiseMixer


def test_tracer_render_cli_writes_riff_wav(tmp_path) -> None:
    out = tmp_path / "tracer.wav"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "focusnoise.cli",
            "render",
            "--preset",
            "classic_pink",
            "--duration",
            "1",
            "--out",
            str(out),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    payload = out.read_bytes()
    assert len(payload) == 44 + 48000 * 2
    (
        riff,
        riff_size,
        wave,
        fmt,
        fmt_size,
        audio_format,
        channels,
        sample_rate,
        byte_rate,
        block_align,
        bits,
        data_id,
        data_size,
    ) = struct.unpack("<4sI4s4sIHHIIHH4sI", payload[:44])
    assert (riff, wave, fmt, data_id) == (b"RIFF", b"WAVE", b"fmt ", b"data")
    assert riff_size == 36 + data_size
    assert (fmt_size, audio_format, channels, sample_rate) == (16, 1, 1, 48000)
    assert (byte_rate, block_align, bits, data_size) == (96000, 2, 16, 48000 * 2)
    samples = struct.unpack("<48000h", payload[44:])
    assert min(samples) >= -32768
    assert max(samples) <= 32767
    assert any(sample != 0 for sample in samples)


def test_tracer_mixer_block_is_finite_and_bounded() -> None:
    mixer = NoiseMixer(config=MixConfig(gains={"pink": 0.4}))
    block = mixer.render_block(4096)

    assert len(block) == 4096
    assert all(math.isfinite(sample) for sample in block)
    assert all(-1.0 <= sample <= 1.0 for sample in block)
