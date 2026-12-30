import math

import numpy as np
import pytest

from focusnoise import MixConfig, NoiseMixer

SAMPLE_RATE = 48000
SHAPED_VOICES = ("rain", "ocean", "wind", "fan")


def _mixer(voice: str, **kwargs) -> NoiseMixer:
    return NoiseMixer(
        sample_rate=kwargs.pop("sample_rate", SAMPLE_RATE),
        config=MixConfig(gains={voice: 1.0}, master_volume=1.0),
        **kwargs,
    )


def _render(voice: str, seconds: float = 1.0, **kwargs) -> np.ndarray:
    frames = round(kwargs.pop("sample_rate", SAMPLE_RATE) * seconds)
    mixer = _mixer(voice, **kwargs)
    return np.asarray(mixer.render_block(frames), dtype=np.float64)


def _psd(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    centered = samples - samples.mean()
    window = np.hanning(len(centered))
    spectrum = np.fft.rfft(centered * window)
    power = (np.abs(spectrum) ** 2) / (SAMPLE_RATE * np.sum(window**2))
    freqs = np.fft.rfftfreq(len(centered), 1.0 / SAMPLE_RATE)
    return freqs, power


@pytest.mark.parametrize("voice", SHAPED_VOICES)
@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_shaped_voice_is_seeded_deterministic_and_bounded(
    voice: str, backend: str
) -> None:
    first = _render(
        voice, 0.5, rng_mode="seeded", seed=42, backend=backend
    )
    second = _render(
        voice, 0.5, rng_mode="seeded", seed=42, backend=backend
    )
    other = _render(
        voice, 0.5, rng_mode="seeded", seed=43, backend=backend
    )

    assert len(first) == SAMPLE_RATE // 2
    assert np.isfinite(first).all()
    assert np.all(np.abs(first) <= 1.0)
    assert np.any(first != 0.0)
    assert np.array_equal(first, second)
    assert not np.array_equal(first, other)


@pytest.mark.parametrize("voice", SHAPED_VOICES)
def test_shaped_voice_crypto_is_bounded_and_fresh(voice: str) -> None:
    first = _render(voice, 0.25)
    second = _render(voice, 0.25)

    assert np.isfinite(first).all()
    assert np.all(np.abs(first) <= 1.0)
    assert np.any(first != 0.0)
    assert not np.array_equal(first, second)


@pytest.mark.parametrize("voice", SHAPED_VOICES)
@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_shaped_voice_blocks_equal_continuous_render(
    voice: str, backend: str
) -> None:
    mixer = _mixer(voice, rng_mode="seeded", seed=9, backend=backend)
    split = mixer.render_block(1234) + mixer.render_block(4321)
    continuous = _render(
        voice,
        5555 / SAMPLE_RATE,
        rng_mode="seeded",
        seed=9,
        backend=backend,
    )

    assert np.array_equal(np.asarray(split), continuous)


@pytest.mark.parametrize("voice", SHAPED_VOICES)
@pytest.mark.parametrize("rate", [16000, 96000])
def test_shaped_voice_renders_at_rate_extremes(voice: str, rate: int) -> None:
    samples = _render(
        voice,
        0.2,
        sample_rate=rate,
        rng_mode="seeded",
        seed=3,
        backend="python",
    )

    assert len(samples) == round(rate * 0.2)
    assert np.isfinite(samples).all()
    assert np.all(np.abs(samples) <= 1.0)
    assert np.any(samples != 0.0)


def test_rain_boosts_high_frequencies_over_pink() -> None:
    pink = _render("pink", 10.0, rng_mode="seeded", seed=42)
    rain = _render("rain", 10.0, rng_mode="seeded", seed=42)

    pink_freqs, pink_power = _psd(pink)
    rain_freqs, rain_power = _psd(rain)
    pink_high = pink_power[
        (pink_freqs >= 4000.0) & (pink_freqs < 10000.0)
    ].mean()
    rain_high = rain_power[
        (rain_freqs >= 4000.0) & (rain_freqs < 10000.0)
    ].mean()

    assert np.isfinite(rain).all()
    assert np.all(np.abs(rain) <= 1.0)
    assert rain_high > pink_high * 1.5


def test_ocean_has_asymmetric_slow_swell_and_low_frequency_dominance() -> None:
    ocean = _render("ocean", 20.0, rng_mode="seeded", seed=42)
    freqs, power = _psd(ocean)
    audible = freqs >= 20.0
    low_share = power[audible & (freqs < 500.0)].sum() / power[audible].sum()
    frame_s = 0.25
    frame = round(frame_s * SAMPLE_RATE)
    usable = ocean[: len(ocean) // frame * frame].reshape(-1, frame)
    envelope = np.sqrt(np.mean(usable**2, axis=1))
    smooth = np.convolve(envelope, np.ones(4) / 4.0, mode="same")

    env_freqs = np.fft.rfftfreq(len(envelope), d=frame_s)
    env_power = np.abs(
        np.fft.rfft((envelope - envelope.mean()) * np.hanning(len(envelope)))
    ) ** 2
    swell_band = (env_freqs >= 1.0 / 11.0) & (env_freqs <= 1.0 / 8.0)
    period_s = 1.0 / env_freqs[swell_band][np.argmax(env_power[swell_band])]

    peaks = [
        index
        for index in range(1, len(smooth) - 1)
        if smooth[index] > smooth[index - 1]
        and smooth[index] >= smooth[index + 1]
        and smooth[index] > 0.75 * smooth.max()
    ]
    troughs = [
        index
        for index in range(1, len(smooth) - 1)
        if smooth[index] < smooth[index - 1]
        and smooth[index] <= smooth[index + 1]
        and smooth[index] < 0.5 * smooth.max()
    ]
    peaks = _merge_extrema(peaks, smooth, frame_s, choose_max=True)
    troughs = _merge_extrema(troughs, smooth, frame_s, choose_max=False)
    rises = [
        (peak - previous) * frame_s
        for peak in peaks
        for previous in troughs
        if previous < peak
    ]
    rises = [min(value for value in rises if value > 0)] if rises else []
    falls = [
        (following - peak) * frame_s
        for peak in peaks
        for following in troughs
        if following > peak
    ]
    falls = [min(value for value in falls if value > 0)] if falls else []

    assert low_share > 0.85
    assert 8.0 <= period_s <= 11.0
    assert np.all(np.abs(ocean) <= 1.0)
    assert rises and falls
    assert np.mean(falls) > np.mean(rises) + 0.5


def test_wind_spectral_centroid_wanders_over_twenty_seconds() -> None:
    wind = _render("wind", 20.0, rng_mode="seeded", seed=42)
    window = int(0.5 * SAMPLE_RATE)
    hop = int(0.25 * SAMPLE_RATE)
    hann = np.hanning(window)
    frequencies = np.fft.rfftfreq(window, 1.0 / SAMPLE_RATE)
    band = (frequencies >= 80.0) & (frequencies <= 5000.0)
    centroids = []
    for start in range(0, len(wind) - window, hop):
        segment = wind[start : start + window]
        power = np.abs(
            np.fft.rfft((segment - segment.mean()) * hann)
        ) ** 2
        centroids.append(
            float(
                (frequencies[band] * power[band]).sum()
                / power[band].sum()
            )
        )

    assert np.isfinite(wind).all()
    assert np.all(np.abs(wind) <= 1.0)
    assert min(centroids) < 400.0
    assert max(centroids) > 750.0
    assert max(centroids) - min(centroids) > 400.0


def test_fan_is_low_frequency_with_detectable_sixty_hz_hum() -> None:
    fan = _render("fan", 20.0, rng_mode="seeded", seed=42)
    freqs, power = _psd(fan)
    audible = freqs >= 20.0
    below_260 = (
        power[audible & (freqs < 260.0)].sum() / power[audible].sum()
    )
    hum_index = np.argmin(np.abs(freqs - 60.0))
    local = (
        (freqs >= 55.0)
        & (freqs <= 65.0)
        & (np.abs(freqs - 60.0) > 0.2)
    )
    hum_peak = power[hum_index]
    background = np.median(power[local])

    assert np.isfinite(fan).all()
    assert np.all(np.abs(fan) <= 1.0)
    assert below_260 > 0.85
    assert hum_peak > background * 4.0


def _merge_extrema(
    indices: list[int],
    smooth: np.ndarray,
    frame_s: float,
    *,
    choose_max: bool,
) -> list[int]:
    merged: list[int] = []
    for index in indices:
        if merged and (index - merged[-1]) * frame_s <= 3.0:
            if choose_max and smooth[index] > smooth[merged[-1]]:
                merged[-1] = index
            elif not choose_max and smooth[index] < smooth[merged[-1]]:
                merged[-1] = index
        else:
            merged.append(index)
    return merged
