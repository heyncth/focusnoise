import math

import numpy as np

from ..dsp.noise import make_voice
from ..trimmer.export import export_wav
from .presets import VOICES, MixConfig, volume_warning

try:
    from .. import _native as _native_backend
except ImportError:
    _native_backend = None

_RAMP_SECONDS = 0.020
_VOICE_INDEX = {name: index for index, name in enumerate(VOICES)}


def _validate_sample_rate(sample_rate: int) -> int:
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int):
        raise ValueError("sample_rate must be an integer in [16000, 96000]")
    if sample_rate < 16000 or sample_rate > 96000:
        raise ValueError("sample_rate must be an integer in [16000, 96000]")
    return sample_rate


def _validate_gain(label: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a finite number in [0, 1]")
    if not math.isfinite(value) or value < 0.0 or value > 1.0:
        raise ValueError(f"{label} must be a finite number in [0, 1]")
    return float(value)


def _validate_rng_options(rng_mode: str, seed: int | None) -> None:
    if rng_mode not in ("crypto", "seeded"):
        raise ValueError("rng_mode must be 'crypto' or 'seeded'")
    if rng_mode == "seeded" and (
        isinstance(seed, bool) or not isinstance(seed, int)
    ):
        raise ValueError("seed must be an integer when rng_mode is 'seeded'")


def _validate_backend(backend: str) -> None:
    if backend not in ("python", "numpy"):
        raise ValueError("backend must be 'python' or 'numpy'")


def _soft_knee(value: float) -> float:
    magnitude = abs(value)
    if magnitude <= 0.8:
        return value
    limited = 0.8 + 0.2 * math.tanh((magnitude - 0.8) / 0.2)
    if limited >= 1.0:
        limited = math.nextafter(1.0, 0.0)
    return math.copysign(limited, value)


def _ramp_curve(
    current: float,
    step: float,
    remaining: int,
    target: float,
    frames: int,
) -> tuple[np.ndarray, float, int]:
    if remaining <= 0:
        return np.full(frames, current, dtype=np.float64), current, 0
    first = min(frames, remaining)
    curve = np.empty(frames, dtype=np.float64)
    curve[:first] = current + step * np.arange(1, first + 1, dtype=np.float64)
    current = float(curve[first - 1])
    remaining -= first
    if remaining == 0:
        current = target
    if first < frames:
        curve[first:] = current
    return curve, current, remaining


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
        _validate_rng_options(rng_mode, seed)
        _validate_backend(backend)
        self._rng_mode = rng_mode
        self._seed = seed
        self._backend = backend
        if config is None:
            config = MixConfig()
        self._config = config
        self._ramp_frames = max(1, round(_RAMP_SECONDS * self.sample_rate))
        self._gain_current = [config.gains[name] for name in VOICES]
        self._gain_target = list(self._gain_current)
        self._gain_step = [0.0] * len(VOICES)
        self._gain_remaining = [0] * len(VOICES)
        self._master_current = config.master_volume
        self._master_target = config.master_volume
        self._master_step = 0.0
        self._master_remaining = 0
        self._native = None
        self._native_voice_refs = {}
        if (
            _native_backend is not None
            and self._backend == "numpy"
            and self._rng_mode == "crypto"
        ):
            self._native = _native_backend.NativeMixer(
                self.sample_rate,
                [config.gains[name] for name in VOICES],
                config.master_volume,
            )
        self._voices = {}
        for name in VOICES:
            if config.gains[name] != 0.0:
                self._ensure_voice(name)

    def _ensure_voice(self, name: str) -> None:
        if name not in self._voices:
            self._voices[name] = make_voice(
                name,
                sample_rate=self.sample_rate,
                rng_mode=self._rng_mode,
                seed=self._seed,
                backend=self._backend,
            )
            if self._native is not None:
                self._native_voice_refs[name] = self._voices[name]

    def _native_matches(self) -> bool:
        if self._native is None:
            return False
        refs = self._native_voice_refs
        if len(self._voices) != len(refs):
            return False
        for name, voice in self._voices.items():
            if refs.get(name) is not voice:
                return False
        return True

    @property
    def warnings(self) -> list[str]:
        warning = volume_warning(self._master_target)
        return [warning] if warning is not None else []

    @property
    def master_volume(self) -> float:
        return self._master_target

    def set_voice(self, name: str, gain: float) -> None:
        if name not in _VOICE_INDEX:
            raise ValueError(f"unknown voice: {name}")
        gain = _validate_gain(f"gain for {name}", gain)
        index = _VOICE_INDEX[name]
        if gain > 0.0:
            self._ensure_voice(name)
        if self._native is not None:
            self._native.set_voice(index, gain)
            current = self._native.voice_current(index)
        else:
            current = self._gain_current[index]
        self._gain_current[index] = current
        self._gain_target[index] = gain
        self._gain_step[index] = (gain - current) / self._ramp_frames
        self._gain_remaining[index] = self._ramp_frames

    def set_master_volume(self, gain: float) -> None:
        gain = _validate_gain("master_volume", gain)
        if self._native is not None:
            self._native.set_master(gain)
            current = self._native.master_current()
        else:
            current = self._master_current
        self._master_current = current
        self._master_target = gain
        self._master_step = (gain - current) / self._ramp_frames
        self._master_remaining = self._ramp_frames

    def _render_python(self, frames: int) -> list[float]:
        names = [name for name in VOICES if name in self._voices]
        indices = [_VOICE_INDEX[name] for name in names]
        blocks = [self._voices[name].render_block(frames) for name in names]
        gain_current = self._gain_current
        gain_target = self._gain_target
        gain_step = self._gain_step
        gain_remaining = self._gain_remaining
        master_current = self._master_current
        master_target = self._master_target
        master_step = self._master_step
        master_remaining = self._master_remaining
        if master_remaining == 0 and all(
            gain_remaining[index] == 0 for index in indices
        ):
            sum_gain = 0.0
            for index in indices:
                sum_gain += gain_current[index]
            mixed = [0.0] * frames
            for block_index, index in enumerate(indices):
                gain = gain_current[index]
                if gain != 0.0:
                    block = blocks[block_index]
                    mixed = [
                        value + gain * sample
                        for value, sample in zip(mixed, block)
                    ]
            if sum_gain > 1.0:
                mixed = [_soft_knee(value) for value in mixed]
            master = master_current
            out: list[float] = []
            append = out.append
            for value in mixed:
                value *= master
                if value > 1.0:
                    value = 1.0
                elif value < -1.0:
                    value = -1.0
                append(value)
            return out
        out = []
        append = out.append
        for frame in range(frames):
            sum_gain = 0.0
            mixed = 0.0
            for block_index, index in enumerate(indices):
                remaining = gain_remaining[index]
                if remaining > 0:
                    current = gain_current[index] + gain_step[index]
                    remaining -= 1
                    gain_current[index] = (
                        gain_target[index] if remaining == 0 else current
                    )
                    gain_remaining[index] = remaining
                gain = gain_current[index]
                sum_gain += gain
                if gain != 0.0:
                    mixed += gain * blocks[block_index][frame]
            if master_remaining > 0:
                master_current += master_step
                master_remaining -= 1
                if master_remaining == 0:
                    master_current = master_target
            if sum_gain > 1.0:
                mixed = _soft_knee(mixed)
            value = mixed * master_current
            if value > 1.0:
                value = 1.0
            elif value < -1.0:
                value = -1.0
            append(value)
        self._master_current = master_current
        self._master_remaining = master_remaining
        return out

    def _render_numpy(self, frames: int) -> list[float]:
        names = [name for name in VOICES if name in self._voices]
        if names:
            indices = [_VOICE_INDEX[name] for name in names]
            blocks = np.stack(
                [
                    np.asarray(
                        self._voices[name].render_block(frames),
                        dtype=np.float64,
                    )
                    for name in names
                ]
            )
            gain_curves = []
            for index in indices:
                curve, current, remaining = _ramp_curve(
                    self._gain_current[index],
                    self._gain_step[index],
                    self._gain_remaining[index],
                    self._gain_target[index],
                    frames,
                )
                self._gain_current[index] = current
                self._gain_remaining[index] = remaining
                gain_curves.append(curve)
            gains = np.stack(gain_curves)
            mixed = np.sum(gains * blocks, axis=0)
            sum_gain = np.sum(gains, axis=0)
        else:
            mixed = np.zeros(frames, dtype=np.float64)
            sum_gain = np.zeros(frames, dtype=np.float64)
        master_curve, master_current, master_remaining = _ramp_curve(
            self._master_current,
            self._master_step,
            self._master_remaining,
            self._master_target,
            frames,
        )
        self._master_current = master_current
        self._master_remaining = master_remaining
        limited = mixed.copy()
        engaged = sum_gain > 1.0
        if np.any(engaged):
            magnitudes = np.abs(mixed[engaged])
            knee = np.where(
                magnitudes <= 0.8,
                magnitudes,
                0.8 + 0.2 * np.tanh((magnitudes - 0.8) / 0.2),
            )
            knee = np.minimum(knee, np.nextafter(1.0, 0.0))
            limited[engaged] = np.copysign(knee, mixed[engaged])
        output = np.clip(limited * master_curve, -1.0, 1.0)
        return output.tolist()

    def render_block(self, frames: int) -> list[float]:
        if (
            isinstance(frames, bool)
            or not isinstance(frames, int)
            or frames <= 0
        ):
            raise ValueError("frames must be a positive integer")
        if self._backend == "numpy":
            if self._native is not None and self._native_matches():
                return self._native.render(frames)
            return self._render_numpy(frames)
        return self._render_python(frames)

    def render_wav(
        self, path, duration_s: float, fade_out_s: float = 0.0
    ) -> None:
        if (
            isinstance(duration_s, bool)
            or not isinstance(duration_s, (int, float))
            or not math.isfinite(duration_s)
            or duration_s <= 0.0
        ):
            raise ValueError("duration_s must be finite and > 0")
        if (
            isinstance(fade_out_s, bool)
            or not isinstance(fade_out_s, (int, float))
            or not math.isfinite(fade_out_s)
            or fade_out_s < 0.0
        ):
            raise ValueError("fade_out_s must be finite and >= 0")
        frames = round(duration_s * self.sample_rate)
        samples = self.render_block(frames) if frames > 0 else []
        fade_s = min(float(fade_out_s), float(duration_s))
        fade_frames = min(frames, round(fade_s * self.sample_rate))
        if fade_frames > 0:
            start = frames - fade_frames
            span = max(1, fade_frames - 1)
            for offset in range(fade_frames):
                t = offset / span
                samples[start + offset] *= math.cos(t * math.pi / 2.0)
        export_wav(samples, self.sample_rate, path)

    def render_loop_wav(
        self, path, duration_s: float, crossfade_s: float = 0.5
    ) -> None:
        if (
            isinstance(duration_s, bool)
            or not isinstance(duration_s, (int, float))
            or not math.isfinite(duration_s)
            or duration_s <= 0.0
        ):
            raise ValueError("duration_s must be finite and > 0")
        if (
            isinstance(crossfade_s, bool)
            or not isinstance(crossfade_s, (int, float))
            or not math.isfinite(crossfade_s)
            or crossfade_s < 0.0
            or crossfade_s >= duration_s
        ):
            raise ValueError(
                "crossfade_s must be finite and 0 <= crossfade_s < duration_s"
            )
        frames = round(duration_s * self.sample_rate)
        crossfade_frames = round(float(crossfade_s) * self.sample_rate)
        total = frames + crossfade_frames
        samples = self.render_block(total) if total > 0 else []
        output = samples[:frames]
        for index in range(crossfade_frames):
            t = (index + 0.5) / crossfade_frames
            output[index] = (
                samples[index] * math.sin(t * math.pi / 2.0)
                + samples[frames + index] * math.cos(t * math.pi / 2.0)
            )
        export_wav(output, self.sample_rate, path)
