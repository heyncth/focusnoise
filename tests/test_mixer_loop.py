import math
import os
import struct

import numpy as np
import pytest

from focusnoise import MixConfig, NoiseMixer


def _read_pcm(path) -> tuple[list[int], bytes]:
    payload = path.read_bytes()
    frames = (len(payload) - 44) // 2
    return list(struct.unpack(f"<{frames}h", payload[44:])), payload


def _to_pcm(samples) -> list[int]:
    return [
        max(-32768, min(32767, int(round(max(-1.0, min(1.0, x)) * 32767))))
        for x in samples
    ]


def _mixer(config, backend="python"):
    return NoiseMixer(
        config=config,
        rng_mode="seeded",
        seed=42,
        backend=backend,
    )


def test_loop_header_and_length(tmp_path) -> None:
    out = tmp_path / "loop.wav"
    mixer = _mixer(MixConfig(gains={"white": 0.5}, master_volume=0.5))
    mixer.render_loop_wav(out, 0.1, crossfade_s=0.02)
    pcm, payload = _read_pcm(out)

    assert len(pcm) == 4800
    assert len(payload) == 44 + 4800 * 2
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
    assert (byte_rate, block_align, bits, data_size) == (
        96000,
        2,
        16,
        4800 * 2,
    )


@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_loop_crossfade_matches_formula_sample_for_sample(
    tmp_path, backend: str
) -> None:
    config = MixConfig(gains={"white": 0.5, "pink": 0.3}, master_volume=0.5)
    frames = 4800
    crossfade = 960
    stream = _mixer(config, backend=backend).render_block(frames + crossfade)
    expected = list(stream[:frames])
    for index in range(crossfade):
        t = (index + 0.5) / crossfade
        expected[index] = (
            stream[index] * math.sin(t * math.pi / 2.0)
            + stream[frames + index] * math.cos(t * math.pi / 2.0)
        )
    out = tmp_path / "loop.wav"
    _mixer(config, backend=backend).render_loop_wav(out, 0.1, crossfade_s=0.02)
    pcm, _ = _read_pcm(out)

    assert pcm == _to_pcm(expected)


def test_zero_crossfade_writes_first_frames_unchanged(tmp_path) -> None:
    config = MixConfig(gains={"white": 0.5, "pink": 0.3}, master_volume=0.5)
    direct = tmp_path / "direct.wav"
    loop = tmp_path / "loop.wav"
    _mixer(config).render_wav(direct, 0.1, fade_out_s=0.0)
    _mixer(config).render_loop_wav(loop, 0.1, crossfade_s=0.0)

    assert loop.read_bytes() == direct.read_bytes()
    assert len(_read_pcm(loop)[0]) == 4800


def test_loop_boundary_is_as_smooth_as_neighboring_samples(tmp_path) -> None:
    out = tmp_path / "seam.wav"
    mixer = _mixer(
        MixConfig(gains={"white": 0.6, "pink": 0.4}, master_volume=0.8),
        backend="numpy",
    )
    mixer.render_loop_wav(out, 1.0, crossfade_s=0.1)
    pcm, _ = _read_pcm(out)
    y = np.asarray(pcm, dtype=np.float64) / 32767.0
    crossfade = 4800

    window = np.concatenate([y[:crossfade], y[-crossfade:]])
    max_jump = float(np.max(np.abs(np.diff(window))))
    boundary_jump = abs(y[0] - y[-1])
    first_jump = abs(y[1] - y[0])

    assert len(y) == 48000
    assert np.all(np.isfinite(y))
    assert boundary_jump <= 3.0 * max_jump + 1e-9
    assert first_jump <= 3.0 * max_jump + 1e-9
    assert abs(y[0]) <= float(np.max(np.abs(window))) + 1e-9


@pytest.mark.parametrize(
    "kwargs",
    [
        {"duration_s": 0.0},
        {"duration_s": -1.0},
        {"duration_s": float("nan")},
        {"duration_s": float("inf")},
        {"duration_s": True},
        {"duration_s": "1.0"},
        {"duration_s": 1.0, "crossfade_s": -0.1},
        {"duration_s": 1.0, "crossfade_s": 1.0},
        {"duration_s": 1.0, "crossfade_s": 1.5},
        {"duration_s": 1.0, "crossfade_s": float("nan")},
        {"duration_s": 1.0, "crossfade_s": float("inf")},
        {"duration_s": 1.0, "crossfade_s": True},
        {"duration_s": 1.0, "crossfade_s": "0.5"},
    ],
)
def test_loop_rejects_invalid_timing(tmp_path, kwargs) -> None:
    out = tmp_path / "invalid.wav"
    mixer = _mixer(MixConfig(gains={"white": 0.5}))
    with pytest.raises(ValueError):
        mixer.render_loop_wav(out, **kwargs)
    assert not out.exists()


def test_loop_write_failure_leaves_no_partial_or_temp_files(
    tmp_path, monkeypatch
) -> None:
    def fail_replace(src, dst):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(
        "focusnoise.trimmer.export.os.replace", fail_replace
    )
    out = tmp_path / "loop.wav"
    mixer = _mixer(MixConfig(gains={"white": 0.5}))
    with pytest.raises(OSError, match="simulated replace failure"):
        mixer.render_loop_wav(out, 0.05, crossfade_s=0.01)

    assert not out.exists()
    assert not any(
        name.startswith(".focusnoise-") for name in os.listdir(tmp_path)
    )
