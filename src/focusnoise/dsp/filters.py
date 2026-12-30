import math
from dataclasses import dataclass


def _validate(sample_rate: int, cutoff: float, q: float) -> None:
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int):
        raise ValueError("sample_rate must be an integer")
    if not 16000 <= sample_rate <= 96000:
        raise ValueError("sample_rate must be in [16000, 96000]")
    if not math.isfinite(cutoff) or cutoff <= 0.0 or cutoff >= sample_rate / 2.0:
        raise ValueError("cutoff must be finite and below Nyquist")
    if not math.isfinite(q) or q <= 0.0:
        raise ValueError("q must be finite and > 0")


@dataclass(frozen=True)
class BiquadCoefficients:
    b0: float
    b1: float
    b2: float
    a1: float
    a2: float


def low_pass_coefficients(
    sample_rate: int, cutoff: float, q: float = 0.7071067811865476
) -> BiquadCoefficients:
    _validate(sample_rate, cutoff, q)
    omega = 2.0 * math.pi * cutoff / sample_rate
    cosine = math.cos(omega)
    alpha = math.sin(omega) / (2.0 * q)
    a0 = 1.0 + alpha
    return BiquadCoefficients(
        (1.0 - cosine) / (2.0 * a0),
        (1.0 - cosine) / a0,
        (1.0 - cosine) / (2.0 * a0),
        -2.0 * cosine / a0,
        (1.0 - alpha) / a0,
    )


def band_pass_coefficients(
    sample_rate: int, cutoff: float, q: float = 0.7071067811865476
) -> BiquadCoefficients:
    _validate(sample_rate, cutoff, q)
    omega = 2.0 * math.pi * cutoff / sample_rate
    cosine = math.cos(omega)
    alpha = math.sin(omega) / (2.0 * q)
    a0 = 1.0 + alpha
    return BiquadCoefficients(
        alpha / a0,
        0.0,
        -alpha / a0,
        -2.0 * cosine / a0,
        (1.0 - alpha) / a0,
    )


def high_shelf_coefficients(
    sample_rate: int, cutoff: float, gain_db: float, slope: float = 1.0
) -> BiquadCoefficients:
    _validate(sample_rate, cutoff, slope)
    if not math.isfinite(gain_db):
        raise ValueError("gain_db must be finite")
    omega = 2.0 * math.pi * cutoff / sample_rate
    cosine = math.cos(omega)
    sine = math.sin(omega)
    amplitude = 10.0 ** (gain_db / 40.0)
    alpha = sine / 2.0 * math.sqrt(
        (amplitude + 1.0 / amplitude) * (1.0 / slope - 1.0) + 2.0
    )
    two_sqrt_a_alpha = 2.0 * math.sqrt(amplitude) * alpha
    a0 = (
        (amplitude + 1.0)
        - (amplitude - 1.0) * cosine
        + two_sqrt_a_alpha
    )
    return BiquadCoefficients(
        amplitude
        * ((amplitude + 1.0) + (amplitude - 1.0) * cosine + two_sqrt_a_alpha)
        / a0,
        -2.0
        * amplitude
        * ((amplitude - 1.0) + (amplitude + 1.0) * cosine)
        / a0,
        amplitude
        * ((amplitude + 1.0) + (amplitude - 1.0) * cosine - two_sqrt_a_alpha)
        / a0,
        2.0 * ((amplitude - 1.0) - (amplitude + 1.0) * cosine) / a0,
        (
            (amplitude + 1.0)
            - (amplitude - 1.0) * cosine
            - two_sqrt_a_alpha
        )
        / a0,
    )


class Biquad:
    def __init__(self, coefficients: BiquadCoefficients) -> None:
        self._coefficients = coefficients
        self._z1 = 0.0
        self._z2 = 0.0

    def set_coefficients(self, coefficients: BiquadCoefficients) -> None:
        self._coefficients = coefficients

    def process(self, samples: list[float]) -> list[float]:
        b0 = self._coefficients.b0
        b1 = self._coefficients.b1
        b2 = self._coefficients.b2
        a1 = self._coefficients.a1
        a2 = self._coefficients.a2
        z1 = self._z1
        z2 = self._z2
        out: list[float] = []
        append = out.append
        for x in samples:
            y = b0 * x + z1
            z1 = b1 * x - a1 * y + z2
            z2 = b2 * x - a2 * y
            append(y)
        self._z1 = z1
        self._z2 = z2
        return out


class LowPass(Biquad):
    def __init__(
        self,
        sample_rate: int,
        cutoff: float,
        q: float = 0.7071067811865476,
    ) -> None:
        super().__init__(low_pass_coefficients(sample_rate, cutoff, q))


class BandPass(Biquad):
    def __init__(
        self,
        sample_rate: int,
        cutoff: float,
        q: float = 0.7071067811865476,
    ) -> None:
        self.sample_rate = sample_rate
        super().__init__(band_pass_coefficients(sample_rate, cutoff, q))

    def set_cutoff(
        self, cutoff: float, q: float = 0.7071067811865476
    ) -> None:
        self.set_coefficients(
            band_pass_coefficients(self.sample_rate, cutoff, q)
        )


class HighShelf(Biquad):
    def __init__(
        self,
        sample_rate: int,
        cutoff: float,
        gain_db: float,
        slope: float = 1.0,
    ) -> None:
        super().__init__(
            high_shelf_coefficients(sample_rate, cutoff, gain_db, slope)
        )
