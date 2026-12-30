import os
import random
import struct

import numpy as np

_RNG_MODES = ("crypto", "seeded")
_BACKENDS = ("python", "numpy")
_BROWN_LEAK = 0.01
_BROWN_SCALE = 4.95
_PINK_SCALE = 0.15


def _validate_rng(rng_mode: str, seed: int | None) -> None:
    if rng_mode not in _RNG_MODES:
        raise ValueError("rng_mode must be 'crypto' or 'seeded'")
    if rng_mode == "seeded" and (
        isinstance(seed, bool) or not isinstance(seed, int)
    ):
        raise ValueError("seed must be an integer when rng_mode is 'seeded'")


def _validate_backend(backend: str) -> None:
    if backend not in _BACKENDS:
        raise ValueError("backend must be 'python' or 'numpy'")


class _RandomSource:
    def __init__(
        self, name: str, rng_mode: str, seed: int | None, backend: str
    ) -> None:
        self._rng_mode = rng_mode
        self._backend = backend
        self._rng = (
            random.Random(f"{seed}:{name}") if rng_mode == "seeded" else None
        )

    def draw(self, frames: int):
        if self._rng is not None:
            values = [self._rng.uniform(-1.0, 1.0) for _ in range(frames)]
            if self._backend == "numpy":
                return np.asarray(values, dtype=np.float64)
            return values

        raw = os.urandom(frames * 2)
        if self._backend == "numpy":
            return (
                np.frombuffer(raw, dtype="<u2").astype(np.float64) / 32767.5 - 1.0
            )
        integers = struct.unpack(f"<{frames}H", raw)
        return [value / 32767.5 - 1.0 for value in integers]


class _WhiteNoise:
    def __init__(
        self, name: str, rng_mode: str, seed: int | None, backend: str
    ) -> None:
        self._source = _RandomSource(name, rng_mode, seed, backend)

    def render_block(self, frames: int) -> list[float]:
        values = self._source.draw(frames)
        if isinstance(values, np.ndarray):
            return np.clip(values, -1.0, 1.0).tolist()
        return [max(-1.0, min(1.0, value)) for value in values]


class _PinkNoise:
    def __init__(
        self, name: str, rng_mode: str, seed: int | None, backend: str
    ) -> None:
        self._source = _RandomSource(name, rng_mode, seed, backend)
        self._b0 = 0.0
        self._b1 = 0.0
        self._b2 = 0.0
        self._b3 = 0.0
        self._b4 = 0.0
        self._b5 = 0.0
        self._b6 = 0.0

    def render_block(self, frames: int) -> list[float]:
        values = self._source.draw(frames)
        if isinstance(values, np.ndarray):
            values = values.tolist()
        b0, b1, b2, b3, b4, b5, b6 = (
            self._b0,
            self._b1,
            self._b2,
            self._b3,
            self._b4,
            self._b5,
            self._b6,
        )
        out: list[float] = []
        append = out.append
        for white in values:
            b0 = 0.99886 * b0 + white * 0.0555179
            b1 = 0.99332 * b1 + white * 0.0750759
            b2 = 0.96900 * b2 + white * 0.1538520
            b3 = 0.86650 * b3 + white * 0.3104856
            b4 = 0.55000 * b4 + white * 0.5329522
            b5 = -0.7616 * b5 - white * 0.0168980
            pink = b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362
            b6 = white * 0.115926
            append(max(-1.0, min(1.0, pink * _PINK_SCALE)))
        (
            self._b0,
            self._b1,
            self._b2,
            self._b3,
            self._b4,
            self._b5,
            self._b6,
        ) = (b0, b1, b2, b3, b4, b5, b6)
        return out


class _BrownNoise:
    def __init__(
        self, name: str, rng_mode: str, seed: int | None, backend: str
    ) -> None:
        self._source = _RandomSource(name, rng_mode, seed, backend)
        self._state = 0.0

    def render_block(self, frames: int) -> list[float]:
        values = self._source.draw(frames)
        if isinstance(values, np.ndarray):
            values = values.tolist()
        state = self._state
        out: list[float] = []
        append = out.append
        for white in values:
            state = (state + _BROWN_LEAK * white) / (1.0 + _BROWN_LEAK)
            append(max(-1.0, min(1.0, state * _BROWN_SCALE)))
        self._state = state
        return out


def make_voice(
    name: str,
    *,
    sample_rate: int = 48000,
    rng_mode: str = "crypto",
    seed: int | None = None,
    backend: str = "numpy",
):
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int):
        raise ValueError("sample_rate must be an integer in [16000, 96000]")
    if not 16000 <= sample_rate <= 96000:
        raise ValueError("sample_rate must be an integer in [16000, 96000]")
    _validate_rng(rng_mode, seed)
    _validate_backend(backend)
    if name == "white":
        return _WhiteNoise(name, rng_mode, seed, backend)
    if name == "pink":
        return _PinkNoise(name, rng_mode, seed, backend)
    if name == "brown":
        return _BrownNoise(name, rng_mode, seed, backend)
    if name in ("rain", "ocean", "wind", "fan"):
        from .voices import make_shaped_voice

        return make_shaped_voice(
            name,
            sample_rate=sample_rate,
            rng_mode=rng_mode,
            seed=seed,
            backend=backend,
        )
    raise ValueError(f"voice not supported yet: {name}")
