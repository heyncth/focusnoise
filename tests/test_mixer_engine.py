import math
import struct

import numpy as np
import pytest

from focusnoise import VOICES, MixConfig, NoiseMixer, volume_warning
from focusnoise.dsp.noise import make_voice


def _reference_voice(
    name: str,
    frames: int,
    *,
    seed: int = 42,
    backend: str = "python",
) -> np.ndarray:
    voice = make_voice(
        name,
        sample_rate=48000,
        rng_mode="seeded",
        seed=seed,
        backend=backend,
    )
    return np.asarray(voice.render_block(frames), dtype=np.float64)


@pytest.mark.parametrize(
    "make_config",
    [
        lambda: MixConfig(gains={"bogus": 0.5}),
        lambda: MixConfig(gains={"white": -0.1}),
        lambda: MixConfig(gains={"white": 1.1}),
        lambda: MixConfig(gains={"white": float("nan")}),
        lambda: MixConfig(gains={"white": float("inf")}),
        lambda: MixConfig(master_volume=-0.1),
        lambda: MixConfig(master_volume=1.1),
        lambda: MixConfig(master_volume=float("nan")),
        lambda: MixConfig(gains={"white": True}),
        lambda: MixConfig(master_volume=True),
    ],
)
def test_mix_config_rejects_invalid_values(make_config) -> None:
    with pytest.raises(ValueError):
        NoiseMixer(config=make_config())


def test_setters_reject_invalid_values() -> None:
    mixer = NoiseMixer(config=MixConfig(gains={"white": 0.5}))

    for name in ("bogus", "", "WHITE"):
        with pytest.raises(ValueError):
            mixer.set_voice(name, 0.5)
    for gain in (-0.1, 1.1, float("nan"), float("inf"), True, "0.5"):
        with pytest.raises(ValueError):
            mixer.set_voice("white", gain)
    for gain in (-0.1, 1.1, float("nan"), float("inf"), True, "0.5"):
        with pytest.raises(ValueError):
            mixer.set_master_volume(gain)


@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_voice_gain_change_ramps_linearly_over_twenty_ms(
    backend: str,
) -> None:
    frames = 2000
    mixer = NoiseMixer(
        config=MixConfig(gains={}, master_volume=1.0),
        rng_mode="seeded",
        seed=42,
        backend=backend,
    )
    reference = _reference_voice(
        "white", frames, seed=42, backend=backend
    )
    mixer.set_voice("white", 1.0)
    block = np.asarray(mixer.render_block(frames))

    ramp = np.minimum(1.0, (np.arange(frames) + 1) / 960.0)
    np.testing.assert_allclose(block, reference * ramp, atol=1e-12)


def test_initial_gains_have_no_startup_ramp() -> None:
    frames = 512
    mixer = NoiseMixer(
        config=MixConfig(gains={"white": 1.0}, master_volume=1.0),
        rng_mode="seeded",
        seed=42,
        backend="python",
    )
    expected = _reference_voice("white", frames)

    np.testing.assert_array_equal(
        np.asarray(mixer.render_block(frames)), expected
    )


@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_master_volume_change_ramps_linearly_over_twenty_ms(
    backend: str,
) -> None:
    frames = 2000
    mixer = NoiseMixer(
        config=MixConfig(gains={"white": 1.0}, master_volume=0.0),
        rng_mode="seeded",
        seed=42,
        backend=backend,
    )
    reference = _reference_voice(
        "white", frames, seed=42, backend=backend
    )
    mixer.set_master_volume(1.0)
    block = np.asarray(mixer.render_block(frames))

    ramp = np.minimum(1.0, (np.arange(frames) + 1) / 960.0)
    np.testing.assert_allclose(block, reference * ramp, atol=1e-12)
    assert mixer.master_volume == 1.0


def test_gain_sum_at_or_below_one_stays_linear() -> None:
    frames = 4096
    gains = {name: 0.1 for name in VOICES}
    mixer = NoiseMixer(
        config=MixConfig(gains=gains, master_volume=1.0),
        rng_mode="seeded",
        seed=42,
        backend="python",
    )
    expected = np.zeros(frames, dtype=np.float64)
    for name in VOICES:
        expected += 0.1 * _reference_voice(name, frames, seed=42)
    block = np.asarray(mixer.render_block(frames))

    assert np.all(np.isfinite(block))
    np.testing.assert_allclose(block, expected, atol=1e-12)
    assert np.any(np.abs(block) > 0.0)


def test_zero_master_yields_all_zero_blocks() -> None:
    mixer = NoiseMixer(
        config=MixConfig(
            gains={name: 1.0 for name in VOICES}, master_volume=0.0
        ),
        rng_mode="seeded",
        seed=42,
        backend="python",
    )
    block = mixer.render_block(2048)

    assert len(block) == 2048
    assert all(sample == 0.0 for sample in block)


def test_warnings_track_master_target() -> None:
    assert volume_warning(0.0) is None
    assert volume_warning(0.75) is None
    assert volume_warning(0.7500001)
    assert volume_warning(0.9)

    mixer = NoiseMixer(config=MixConfig(master_volume=0.75))
    assert mixer.warnings == []

    mixer.set_master_volume(0.76)
    assert mixer.warnings
    assert mixer.master_volume == 0.76

    mixer.set_master_volume(0.75)
    assert mixer.warnings == []


def test_render_wav_header_and_fade(tmp_path) -> None:
    out = tmp_path / "mix.wav"
    mixer = NoiseMixer(
        config=MixConfig(gains={"white": 0.5}, master_volume=0.5),
        rng_mode="seeded",
        seed=42,
        backend="python",
    )
    mixer.render_wav(out, 1.05, fade_out_s=0.2)
    payload = out.read_bytes()
    frames = 50400

    assert len(payload) == 44 + frames * 2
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
        frames * 2,
    )
    pcm = struct.unpack(f"<{frames}h", payload[44:])
    assert min(pcm) >= -32768
    assert max(pcm) <= 32767
    assert abs(pcm[-1]) <= 1
    assert any(sample != 0 for sample in pcm)


def _pcm16(samples) -> list[int]:
    return [
        max(-32768, min(32767, int(round(max(-1.0, min(1.0, x)) * 32767))))
        for x in samples
    ]


def _wav_pcm(path) -> list[int]:
    payload = path.read_bytes()
    frames = (len(payload) - 44) // 2
    return list(struct.unpack(f"<{frames}h", payload[44:]))


def test_render_wav_fade_curve_is_equal_power(tmp_path) -> None:
    frames = 2400
    fade_frames = 480
    config = MixConfig(gains={"white": 0.5}, master_volume=0.5)
    reference = NoiseMixer(
        config=config,
        rng_mode="seeded",
        seed=42,
        backend="python",
    ).render_block(frames)
    start = frames - fade_frames
    span = fade_frames - 1
    for offset in range(fade_frames):
        t = offset / span
        reference[start + offset] *= math.cos(t * math.pi / 2.0)
    out = tmp_path / "fade.wav"
    NoiseMixer(
        config=config,
        rng_mode="seeded",
        seed=42,
        backend="python",
    ).render_wav(out, 0.05, fade_out_s=0.01)

    assert _wav_pcm(out) == _pcm16(reference)


def test_render_wav_fade_clamps_to_duration(tmp_path) -> None:
    config = MixConfig(gains={"white": 0.5}, master_volume=0.5)
    clamped = tmp_path / "clamped.wav"
    exact = tmp_path / "exact.wav"
    NoiseMixer(
        config=config, rng_mode="seeded", seed=42, backend="python"
    ).render_wav(clamped, 0.05, fade_out_s=1.0)
    NoiseMixer(
        config=config, rng_mode="seeded", seed=42, backend="python"
    ).render_wav(exact, 0.05, fade_out_s=0.05)

    assert clamped.read_bytes() == exact.read_bytes()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"duration_s": 0.0},
        {"duration_s": -1.0},
        {"duration_s": float("nan")},
        {"duration_s": float("inf")},
        {"duration_s": True},
        {"duration_s": "1.0"},
        {"duration_s": 1.0, "fade_out_s": -1.0},
        {"duration_s": 1.0, "fade_out_s": float("nan")},
        {"duration_s": 1.0, "fade_out_s": float("inf")},
        {"duration_s": 1.0, "fade_out_s": True},
        {"duration_s": 1.0, "fade_out_s": "0.1"},
    ],
)
def test_render_wav_rejects_invalid_duration_or_fade(tmp_path, kwargs) -> None:
    mixer = NoiseMixer(config=MixConfig(gains={"white": 0.5}))
    with pytest.raises(ValueError):
        mixer.render_wav(tmp_path / "out.wav", **kwargs)
