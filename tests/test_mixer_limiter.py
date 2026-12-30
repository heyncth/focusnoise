import math

import numpy as np
import pytest

from focusnoise import VOICES, MixConfig, NoiseMixer
from focusnoise.mixer.engine import _soft_knee


class _ConstantVoice:
    def __init__(self, values: list[float]) -> None:
        self._values = values

    def render_block(self, frames: int) -> list[float]:
        return [
            self._values[index % len(self._values)] for index in range(frames)
        ]


@pytest.mark.parametrize("magnitude", [0.7, 0.8, 0.81, 1.0, 7.0])
@pytest.mark.parametrize("sign", [1.0, -1.0])
def test_soft_knee_matches_formula_with_sign_preserved(
    magnitude: float, sign: float
) -> None:
    value = sign * magnitude
    result = _soft_knee(value)
    if magnitude <= 0.8:
        expected_magnitude = magnitude
    else:
        expected_magnitude = 0.8 + 0.2 * math.tanh(
            (magnitude - 0.8) / 0.2
        )
    assert math.isfinite(result)
    assert result * sign >= 0.0
    assert math.isclose(abs(result), expected_magnitude, rel_tol=1e-12)
    assert abs(result) <= 1.0
    if magnitude > 0.8:
        assert abs(result) < 1.0


@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_limiter_engages_only_when_smoothed_gain_sum_exceeds_one(
    backend: str,
) -> None:
    linear_mixer = NoiseMixer(
        config=MixConfig(gains={"white": 1.0}, master_volume=1.0),
        rng_mode="seeded",
        seed=1,
        backend=backend,
    )
    linear_mixer._voices["white"] = _ConstantVoice([1.0])
    assert linear_mixer.render_block(32) == [1.0] * 32

    limited_mixer = NoiseMixer(
        config=MixConfig(
            gains={"white": 1.0, "pink": 0.1}, master_volume=1.0
        ),
        rng_mode="seeded",
        seed=1,
        backend=backend,
    )
    limited_mixer._voices["white"] = _ConstantVoice([1.0])
    limited_mixer._voices["pink"] = _ConstantVoice([0.0])
    result = limited_mixer.render_block(32)
    expected = _soft_knee(1.0)

    assert all(sample == pytest.approx(expected) for sample in result)
    assert all(abs(sample) < 1.0 for sample in result)


@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_all_voices_at_full_gain_stay_strictly_below_one(backend: str) -> None:
    mixer = NoiseMixer(
        config=MixConfig(
            gains={name: 1.0 for name in VOICES}, master_volume=1.0
        ),
        rng_mode="seeded",
        seed=42,
        backend=backend,
    )
    pattern = [1.0, -1.0, 1.0, -1.0]
    for name in VOICES:
        mixer._voices[name] = _ConstantVoice(pattern)
    result = np.asarray(mixer.render_block(5000))

    assert np.all(np.isfinite(result))
    assert np.all(np.abs(result) < 1.0)
    assert np.all(np.abs(result) > 0.99)


def test_limiter_does_not_reduce_below_knee() -> None:
    assert _soft_knee(0.8) == 0.8
    assert _soft_knee(0.81) > 0.8
    assert _soft_knee(-0.81) < -0.8


def test_zero_master_overrides_limiter_and_voices() -> None:
    mixer = NoiseMixer(
        config=MixConfig(
            gains={name: 1.0 for name in VOICES}, master_volume=0.0
        ),
        rng_mode="seeded",
        seed=42,
        backend="numpy",
    )
    for name in VOICES:
        mixer._voices[name] = _ConstantVoice([1.0, -1.0])
    assert mixer.render_block(256) == [0.0] * 256
