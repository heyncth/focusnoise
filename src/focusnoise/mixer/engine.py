import math

from ..trimmer.export import export_wav
from ..dsp.noise import make_voice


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
        if config is None:
            from .presets import MixConfig

            config = MixConfig()
        self._config = config
        self._voices = {
            name: make_voice(
                name,
                sample_rate=self.sample_rate,
                rng_mode=rng_mode,
                seed=seed,
                backend=backend,
            )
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
