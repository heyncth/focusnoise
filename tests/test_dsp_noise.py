import math

import pytest

from focusnoise import MixConfig, NoiseMixer


def _mixer(voice: str, **kwargs) -> NoiseMixer:
    return NoiseMixer(
        config=MixConfig(gains={voice: 1.0}, master_volume=1.0),
        **kwargs,
    )


def _render(voice: str, frames: int = 1024, **kwargs) -> list[float]:
    return _mixer(voice, **kwargs).render_block(frames)


@pytest.mark.parametrize("voice", ["white", "pink", "brown"])
def test_crypto_voices_are_finite_bounded_and_nonzero(voice: str) -> None:
    samples = _render(voice, frames=4096)

    assert len(samples) == 4096
    assert all(math.isfinite(sample) for sample in samples)
    assert all(-1.0 <= sample <= 1.0 for sample in samples)
    assert any(sample != 0.0 for sample in samples)


@pytest.mark.parametrize("voice", ["white", "pink", "brown"])
def test_crypto_voices_differ_between_instances(voice: str) -> None:
    assert _render(voice, frames=1024) != _render(voice, frames=1024)


@pytest.mark.parametrize("voice", ["white", "pink", "brown"])
@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_seeded_modes_are_deterministic_per_voice(
    voice: str, backend: str
) -> None:
    first = _render(
        voice, frames=2048, rng_mode="seeded", seed=42, backend=backend
    )
    second = _render(
        voice, frames=2048, rng_mode="seeded", seed=42, backend=backend
    )
    other = _render(
        voice, frames=2048, rng_mode="seeded", seed=43, backend=backend
    )

    assert first == second
    assert first != other


def test_seeded_streams_are_distinct_per_voice() -> None:
    outputs = {
        voice: _render(
            voice, frames=512, rng_mode="seeded", seed=7, backend="python"
        )
        for voice in ("white", "pink", "brown")
    }

    assert len({tuple(values) for values in outputs.values()}) == 3


@pytest.mark.parametrize("voice", ["white", "pink", "brown"])
@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_seeded_blocks_equal_one_continuous_render(
    voice: str, backend: str
) -> None:
    mixer = _mixer(voice, rng_mode="seeded", seed=99, backend=backend)
    split = mixer.render_block(257) + mixer.render_block(700)
    continuous = _render(
        voice, frames=957, rng_mode="seeded", seed=99, backend=backend
    )

    assert split == continuous


@pytest.mark.parametrize("rate", [16000, 44100, 48000, 96000])
def test_supported_sample_rates(rate: int) -> None:
    mixer = NoiseMixer(
        sample_rate=rate,
        config=MixConfig(gains={"pink": 0.4, "brown": 0.2}, master_volume=0.4),
        rng_mode="seeded",
        seed=5,
    )
    block = mixer.render_block(512)

    assert len(block) == 512
    assert all(math.isfinite(sample) for sample in block)
    assert all(-1.0 <= sample <= 1.0 for sample in block)


@pytest.mark.parametrize("rate", [8000, 128000, 0, -48000, 48000.0, True, "48000"])
def test_invalid_sample_rates_raise(rate) -> None:
    with pytest.raises(ValueError):
        NoiseMixer(sample_rate=rate)


@pytest.mark.parametrize("frames", [0, -1, 1.5, True, "10"])
def test_invalid_block_size_raises(frames) -> None:
    with pytest.raises(ValueError):
        _mixer("white").render_block(frames)


@pytest.mark.parametrize("voice", ["white", "pink", "brown"])
@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_backends_return_exact_block_length(voice: str, backend: str) -> None:
    samples = _render(
        voice, frames=333, rng_mode="seeded", seed=1, backend=backend
    )

    assert isinstance(samples, list)
    assert len(samples) == 333
    assert all(isinstance(sample, float) for sample in samples)


def test_invalid_rng_mode_backend_and_seed_raise() -> None:
    with pytest.raises(ValueError):
        _mixer("white", rng_mode="magic")

    with pytest.raises(ValueError):
        _mixer("white", backend="cuda")

    for seed in (None, True, 1.0, "42"):
        with pytest.raises(ValueError):
            _mixer("white", rng_mode="seeded", seed=seed)
