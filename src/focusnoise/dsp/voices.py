import math

from .filters import BandPass, HighShelf, LowPass
from .noise import _BrownNoise, _PinkNoise, _RandomSource, _WhiteNoise

_TWO_PI = 2.0 * math.pi


def _clamp(value: float) -> float:
    if value > 1.0:
        return 1.0
    if value < -1.0:
        return -1.0
    return value


def _first_uniform(source: _RandomSource) -> float:
    values = source.draw(1)
    return float(values[0])


class _RainVoice:
    def __init__(
        self, name: str, sample_rate: int, rng_mode: str, seed, backend: str
    ) -> None:
        self._pink = _PinkNoise(name, rng_mode, seed, backend)
        self._shelf = HighShelf(sample_rate, 4000.0, 4.0)
        self._jitter = _RandomSource(name, rng_mode, seed, backend)
        self._control_frames = max(1, round(0.35 * sample_rate))
        self._until_control = 0
        self._target = 1.0
        self._envelope = 1.0
        self._smooth = 1.0 - math.exp(-1.0 / (0.5 * sample_rate))

    def render_block(self, frames: int) -> list[float]:
        out: list[float] = []
        remaining = frames
        while remaining > 0:
            if self._until_control <= 0:
                self._target = 0.86 + 0.14 * _first_uniform(self._jitter)
                self._until_control = self._control_frames
            take = min(remaining, self._until_control)
            shaped = self._shelf.process(self._pink.render_block(take))
            envelope = self._envelope
            target = self._target
            smooth = self._smooth
            for sample in shaped:
                envelope += (target - envelope) * smooth
                out.append(_clamp(sample * envelope))
            self._envelope = envelope
            remaining -= take
            self._until_control -= take
        return out


class _OceanVoice:
    PERIOD_S = 9.5
    RISE_FRACTION = 0.38
    FLOOR = 0.25

    def __init__(
        self, name: str, sample_rate: int, rng_mode: str, seed, backend: str
    ) -> None:
        self._brown = _BrownNoise(name, rng_mode, seed, backend)
        self._low_pass = LowPass(sample_rate, 500.0)
        self._phase = 0.0
        self._phase_step = 1.0 / (self.PERIOD_S * sample_rate)

    def render_block(self, frames: int) -> list[float]:
        filtered = self._low_pass.process(self._brown.render_block(frames))
        out: list[float] = []
        phase = self._phase
        step = self._phase_step
        rise = self.RISE_FRACTION
        for sample in filtered:
            if phase < rise:
                swell = 0.5 - 0.5 * math.cos(math.pi * phase / rise)
            else:
                swell = 0.5 + 0.5 * math.cos(
                    math.pi * (phase - rise) / (1.0 - rise)
                )
            envelope = self.FLOOR + (1.0 - self.FLOOR) * swell
            out.append(_clamp(sample * envelope))
            phase += step
            if phase >= 1.0:
                phase -= 1.0
        self._phase = phase
        return out


class _WindVoice:
    CENTER_LOW = 180.0
    CENTER_HIGH = 900.0
    CENTER_PERIOD_S = 14.0
    GAIN_PERIOD_S = 8.5
    Q = 3.2
    SCALE = 4.0

    def __init__(
        self, name: str, sample_rate: int, rng_mode: str, seed, backend: str
    ) -> None:
        self._white = _WhiteNoise(name, rng_mode, seed, backend)
        self._pink = _PinkNoise(name, rng_mode, seed, backend)
        self._band = BandPass(sample_rate, self.CENTER_LOW, self.Q)
        self._control_frames = max(1, round(0.004 * sample_rate))
        self._until_control = 0
        self._center_phase = 0.0
        self._gain_phase = 0.0
        self._center_step = 1.0 / (self.CENTER_PERIOD_S * sample_rate)
        self._gain_step = 1.0 / (self.GAIN_PERIOD_S * sample_rate)

    def render_block(self, frames: int) -> list[float]:
        out: list[float] = []
        remaining = frames
        while remaining > 0:
            if self._until_control <= 0:
                lfo = 0.5 - 0.5 * math.cos(_TWO_PI * self._center_phase)
                center = self.CENTER_LOW * (
                    self.CENTER_HIGH / self.CENTER_LOW
                ) ** lfo
                self._band.set_cutoff(center, self.Q)
                self._until_control = self._control_frames
            take = min(remaining, self._until_control)
            white = self._white.render_block(take)
            pink = self._pink.render_block(take)
            mix = [0.5 * (w + p) for w, p in zip(white, pink)]
            filtered = self._band.process(mix)
            center_phase = self._center_phase
            gain_phase = self._gain_phase
            for sample in filtered:
                gain = 0.55 + 0.45 * (
                    0.5 - 0.5 * math.cos(_TWO_PI * gain_phase)
                )
                out.append(_clamp(sample * gain * self.SCALE))
                center_phase += self._center_step
                if center_phase >= 1.0:
                    center_phase -= 1.0
                gain_phase += self._gain_step
                if gain_phase >= 1.0:
                    gain_phase -= 1.0
            self._center_phase = center_phase
            self._gain_phase = gain_phase
            remaining -= take
            self._until_control -= take
        return out


class _FanVoice:
    BROWN_GAIN = 0.6
    PINK_GAIN = 0.4
    HUM_AMPLITUDE = 0.05
    SCALE = 1.0

    def __init__(
        self, name: str, sample_rate: int, rng_mode: str, seed, backend: str
    ) -> None:
        self._brown = _BrownNoise(name, rng_mode, seed, backend)
        self._pink = _PinkNoise(name, rng_mode, seed, backend)
        self._low_pass = LowPass(sample_rate, 230.0)
        self._hum_phase = 0.0
        self._hum_step = _TWO_PI * 60.0 / sample_rate

    def render_block(self, frames: int) -> list[float]:
        brown = self._brown.render_block(frames)
        pink = self._pink.render_block(frames)
        blend = [
            self.BROWN_GAIN * b + self.PINK_GAIN * p
            for b, p in zip(brown, pink)
        ]
        filtered = self._low_pass.process(blend)
        out: list[float] = []
        phase = self._hum_phase
        step = self._hum_step
        for sample in filtered:
            hum = self.HUM_AMPLITUDE * math.sin(phase)
            out.append(_clamp(sample * self.SCALE + hum))
            phase += step
            if phase >= _TWO_PI:
                phase -= _TWO_PI
        self._hum_phase = phase
        return out


_VOICES = {
    "rain": _RainVoice,
    "ocean": _OceanVoice,
    "wind": _WindVoice,
    "fan": _FanVoice,
}


def make_shaped_voice(
    name: str,
    *,
    sample_rate: int,
    rng_mode: str = "crypto",
    seed=None,
    backend: str = "numpy",
):
    voice_type = _VOICES.get(name)
    if voice_type is None:
        raise ValueError(f"unknown shaped voice: {name}")
    return voice_type(name, sample_rate, rng_mode, seed, backend)
