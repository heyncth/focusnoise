import math
import os
import struct

from ..trimmer.export import export_wav


class _WhiteNoise:
    def render_block(self, frames: int) -> list[float]:
        values = struct.unpack(f"<{frames}H", os.urandom(frames * 2))
        return [max(-1.0, min(1.0, value / 32767.5 - 1.0)) for value in values]


class _PinkNoise:
    def __init__(self) -> None:
        self._b0 = 0.0
        self._b1 = 0.0
        self._b2 = 0.0
        self._b3 = 0.0
        self._b4 = 0.0
        self._b5 = 0.0
        self._b6 = 0.0

    def render_block(self, frames: int) -> list[float]:
        values = struct.unpack(f"<{frames}H", os.urandom(frames * 2))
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
        for value in values:
            white = value / 32767.5 - 1.0
            b0 = 0.99886 * b0 + white * 0.0555179
            b1 = 0.99332 * b1 + white * 0.0750759
            b2 = 0.96900 * b2 + white * 0.1538520
            b3 = 0.86650 * b3 + white * 0.3104856
            b4 = 0.55000 * b4 + white * 0.5329522
            b5 = -0.7616 * b5 - white * 0.0168980
            pink = b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362
            b6 = white * 0.115926
            out.append(max(-1.0, min(1.0, pink)))
        self._b0, self._b1, self._b2, self._b3, self._b4, self._b5, self._b6 = (
            b0,
            b1,
            b2,
            b3,
            b4,
            b5,
            b6,
        )
        return out


def _make_voice(name: str):
    if name == "white":
        return _WhiteNoise()
    if name == "pink":
        return _PinkNoise()
    raise ValueError(f"voice not supported yet: {name}")


def _validate_sample_rate(sample_rate: int) -> int:
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int):
        raise ValueError("sample_rate must be an integer in [16000, 96000]")
    if sample_rate < 16000 or sample_rate > 96000:
        raise ValueError("sample_rate must be an integer in [16000, 96000]")
    return sample_rate


class NoiseMixer:
    def __init__(
        self,
        sample_rate: int = 48000,
        config=None,
        rng_mode: str = "crypto",
        seed: int | None = None,
        backend: str = "numpy",
    ) -> None:
        self.sample_rate = _validate_sample_rate(sample_rate)
        if rng_mode != "crypto":
            raise ValueError("rng_mode must be 'crypto'")
        if backend not in ("python", "numpy"):
            raise ValueError("backend must be 'python' or 'numpy'")
        if config is None:
            from .presets import MixConfig

            config = MixConfig()
        self._config = config
        self._voices = {
            name: _make_voice(name)
            for name, gain in config.gains.items()
            if gain != 0.0
        }

    @property
    def master_volume(self) -> float:
        return self._config.master_volume

    def render_block(self, frames: int) -> list[float]:
        if isinstance(frames, bool) or not isinstance(frames, int) or frames <= 0:
            raise ValueError("frames must be a positive integer")
        voices = {
            name: voice.render_block(frames) for name, voice in self._voices.items()
        }
        out = [0.0] * frames
        gains = self._config.gains
        for name, block in voices.items():
            gain = gains[name]
            for index, sample in enumerate(block):
                out[index] += sample * gain
        master = self._config.master_volume
        if master != 1.0:
            out = [sample * master for sample in out]
        return out

    def render_wav(self, path, duration_s: float, fade_out_s: float = 0.0) -> None:
        if not math.isfinite(duration_s) or duration_s <= 0.0:
            raise ValueError("duration_s must be finite and > 0")
        if not math.isfinite(fade_out_s) or fade_out_s < 0.0:
            raise ValueError("fade_out_s must be finite and >= 0")
        frames = round(duration_s * self.sample_rate)
        samples = self.render_block(frames) if frames > 0 else []
        fade_s = min(fade_out_s, duration_s)
        fade_frames = min(frames, round(fade_s * self.sample_rate))
        if fade_frames > 0:
            start = frames - fade_frames
            span = max(1, fade_frames - 1)
            for offset in range(fade_frames):
                t = offset / span
                samples[start + offset] *= math.cos(t * math.pi / 2.0)
        export_wav(samples, self.sample_rate, path)
