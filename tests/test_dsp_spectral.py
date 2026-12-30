import math

import numpy as np
import pytest

from focusnoise import MixConfig, NoiseMixer

SAMPLE_RATE = 48000
SECONDS = 30
BAND_EDGES = (100.0, 200.0, 400.0, 800.0, 1600.0, 3200.0, 6400.0, 10000.0)


def _render_long(voice: str, seed: int = 42) -> list[float]:
    mixer = NoiseMixer(
        sample_rate=SAMPLE_RATE,
        config=MixConfig(gains={voice: 1.0}, master_volume=1.0),
        rng_mode="seeded",
        seed=seed,
        backend="python",
    )
    return mixer.render_block(SAMPLE_RATE * SECONDS)


def _octave_band_levels(samples: list[float]) -> tuple[np.ndarray, np.ndarray]:
    values = np.asarray(samples, dtype=np.float64)
    values = values - values.mean()
    window = np.hanning(len(values))
    spectrum = np.fft.rfft(values * window)
    psd = (np.abs(spectrum) ** 2) / (SAMPLE_RATE * np.sum(window**2))
    freqs = np.fft.rfftfreq(len(values), 1.0 / SAMPLE_RATE)

    levels = []
    centers = []
    for low, high in zip(BAND_EDGES, BAND_EDGES[1:]):
        mask = (freqs >= low) & (freqs < high)
        assert mask.any()
        levels.append(10.0 * math.log10(float(psd[mask].mean())))
        centers.append(math.sqrt(low * high))
    return np.asarray(centers), np.asarray(levels)


@pytest.mark.parametrize(("voice", "target_slope"), [("pink", -3.0), ("brown", -6.0)])
def test_spectral_slope_matches_target(voice: str, target_slope: float) -> None:
    centers, levels = _octave_band_levels(_render_long(voice))
    log_centers = np.log2(centers)
    slope, _ = np.polyfit(log_centers, levels, 1)

    assert abs(slope - target_slope) <= 1.5

    # Full octave bands spanning 100 Hz–6.4 kHz; the final 6.4–10 kHz band is partial.
    octave_slopes = np.diff(levels[:6])
    assert np.all(np.abs(octave_slopes - target_slope) <= 1.5), octave_slopes


@pytest.mark.parametrize("voice", ["pink", "brown"])
def test_sixty_seconds_stream_stays_finite_and_clamped(voice: str) -> None:
    mixer = NoiseMixer(
        sample_rate=SAMPLE_RATE,
        config=MixConfig(gains={voice: 1.0}, master_volume=1.0),
        rng_mode="seeded",
        seed=7,
        backend="python",
    )
    samples = mixer.render_block(SAMPLE_RATE * 60)

    assert len(samples) == SAMPLE_RATE * 60
    assert all(math.isfinite(sample) for sample in samples)
    assert all(-1.0 <= sample <= 1.0 for sample in samples)
    assert any(sample != 0.0 for sample in samples)


@pytest.mark.parametrize("voice", ["pink", "brown"])
@pytest.mark.parametrize("rate", [16000, 96000])
def test_filter_state_stays_stable(voice: str, rate: int) -> None:
    mixer = NoiseMixer(
        sample_rate=rate,
        config=MixConfig(gains={voice: 1.0}, master_volume=1.0),
        rng_mode="seeded",
        seed=123,
        backend="python",
    )
    samples = mixer.render_block(100_000)

    assert len(samples) == 100_000
    assert all(math.isfinite(sample) for sample in samples)
    assert all(-1.0 <= sample <= 1.0 for sample in samples)
    assert any(sample != 0.0 for sample in samples)
