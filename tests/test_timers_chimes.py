import math

import numpy as np
import pytest

from focusnoise import render_chime


def _pulse_samples(sample_rate: int) -> int:
    return round(0.12 * sample_rate)


def _gap_samples(sample_rate: int) -> int:
    return round(0.08 * sample_rate)


def test_chime_lengths_and_pulse_counts() -> None:
    sr = 48000
    pulse = _pulse_samples(sr)
    gap = _gap_samples(sr)
    focus = render_chime("focus_done", sr)
    breaking = render_chime("break_done", sr)
    assert len(focus) == 3 * pulse + 2 * gap == round(0.52 * sr)
    assert len(breaking) == 2 * pulse + gap == round(0.32 * sr)
    focus_gaps = [
        focus[pulse : pulse + gap],
        focus[2 * pulse + gap : 2 * pulse + 2 * gap],
    ]
    break_gaps = [breaking[pulse : pulse + gap]]
    assert all(all(s == 0.0 for s in segment) for segment in focus_gaps + break_gaps)
    assert focus[0] == 0.0
    assert focus[-1] == 0.0
    assert breaking[0] == 0.0
    assert breaking[-1] == 0.0


def test_chime_gap_separates_nonzero_pulses() -> None:
    sr = 48000
    pulse = _pulse_samples(sr)
    gap = _gap_samples(sr)
    focus = render_chime("focus_done", sr)
    nonzero_windows = 0
    for start in (0, pulse + gap, 2 * (pulse + gap)):
        segment = focus[start : start + pulse]
        assert max(abs(s) for s in segment) > 0.49
        nonzero_windows += 1
    assert nonzero_windows == 3
    breaking = render_chime("break_done", sr)
    for start in (0, pulse + gap):
        segment = breaking[start : start + pulse]
        assert max(abs(s) for s in segment) > 0.49


def test_chime_peak_amplitude_and_bounds() -> None:
    for kind in ("focus_done", "break_done"):
        samples = render_chime(kind)
        peak = max(abs(s) for s in samples)
        assert peak == pytest.approx(0.5, abs=1e-6)
        assert all(math.isfinite(s) for s in samples)
        assert all(-0.5 <= s <= 0.5 for s in samples)


@pytest.mark.parametrize(
    ("kind", "expected_frequency"),
    [("focus_done", 880.0), ("break_done", 587.33)],
)
def test_chime_sine_frequency(kind: str, expected_frequency: float) -> None:
    sr = 48000
    samples = render_chime(kind, sr)
    pulse = _pulse_samples(sr)
    spectrum = np.abs(np.fft.rfft(np.asarray(samples[:pulse])))
    freqs = np.fft.rfftfreq(pulse, d=1.0 / sr)
    peak_frequency = freqs[int(np.argmax(spectrum))]
    assert abs(peak_frequency - expected_frequency) <= sr / pulse


@pytest.mark.parametrize("kind", ["focus_done", "break_done"])
def test_chime_attack_and_release_envelopes(kind: str) -> None:
    sr = 48000
    samples = render_chime(kind, sr)
    pulse = _pulse_samples(sr)
    attack = round(0.005 * sr)
    release = round(0.02 * sr)
    first_pulse = samples[:pulse]
    assert abs(first_pulse[0]) == 0.0
    assert abs(first_pulse[1]) < 0.01
    assert abs(first_pulse[attack - 1]) > abs(first_pulse[0])
    assert abs(first_pulse[pulse - 1]) == 0.0
    early_release = max(
        abs(s) for s in first_pulse[pulse - release : pulse - release + attack]
    )
    late_release = max(abs(s) for s in first_pulse[pulse - attack : pulse])
    assert early_release > 3 * late_release


@pytest.mark.parametrize(
    "kind", ["bad", "", None, 1, "FOCUS_DONE"]
)
def test_invalid_chime_kind_raises(kind) -> None:
    with pytest.raises(ValueError):
        render_chime(kind)


@pytest.mark.parametrize(
    "sample_rate",
    [15999, 96001, 0, -48000, 48000.0, True, "48000", None],
)
def test_invalid_sample_rate_raises(sample_rate) -> None:
    with pytest.raises(ValueError):
        render_chime("focus_done", sample_rate)


@pytest.mark.parametrize("sample_rate", [16000, 22050, 44100, 48000, 96000])
def test_valid_sample_rates_are_finite_and_scaled(sample_rate: int) -> None:
    for kind, pulses in (("focus_done", 3), ("break_done", 2)):
        samples = render_chime(kind, sample_rate)
        pulse = _pulse_samples(sample_rate)
        gap = _gap_samples(sample_rate)
        assert len(samples) == pulses * pulse + (pulses - 1) * gap
        assert len(samples) == round((pulses * 0.12 + (pulses - 1) * 0.08) * sample_rate)
        assert all(math.isfinite(s) for s in samples)
        assert all(-0.5 <= s <= 0.5 for s in samples)
        assert max(abs(s) for s in samples) > 0.49


def test_chime_is_deterministic_and_returns_independent_lists() -> None:
    first = render_chime("focus_done")
    second = render_chime("focus_done")
    assert first == second
    assert first is not second
    first[0] = 99.0
    assert second[0] == 0.0
    assert render_chime("focus_done") == second
