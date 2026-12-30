import math

import pytest

from focusnoise import MixConfig, NoiseMixer
from focusnoise.mixer import engine


class _ConstantVoice:
    def render_block(self, frames: int) -> list[float]:
        return [1.0] * frames


def test_crypto_numpy_uses_native_and_falls_back_when_voice_replaced() -> None:
    if engine._native_backend is None:
        pytest.skip("native extension not built")
    mixer = NoiseMixer(
        config=MixConfig(gains={"white": 1.0}, master_volume=1.0)
    )
    assert mixer._native is not None
    block = mixer.render_block(256)
    assert len(block) == 256
    assert all(math.isfinite(value) and -1.0 <= value <= 1.0 for value in block)
    mixer._voices["white"] = _ConstantVoice()
    assert mixer.render_block(4) == [1.0] * 4


def test_native_crypto_ramps_voice_and_master(monkeypatch) -> None:
    if engine._native_backend is None:
        pytest.skip("native extension not built")
    mixer = NoiseMixer(
        config=MixConfig(gains={"white": 0.0}, master_volume=0.5)
    )
    mixer.set_voice("white", 1.0)
    mixer.set_master_volume(1.0)
    block = mixer.render_block(2000)
    assert len(block) == 2000
    assert all(math.isfinite(value) and -1.0 <= value <= 1.0 for value in block)
    assert mixer._native.voice_current(0) == 1.0
    assert mixer._native.master_current() == 1.0

    monkeypatch.setattr(engine, "_native_backend", None)
    fallback = NoiseMixer(config=MixConfig(gains={"white": 1.0}))
    assert fallback._native is None
    assert len(fallback.render_block(40)) == 40
