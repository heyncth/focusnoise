"""Waveform peak extraction."""

import os
from collections.abc import Sequence

from .decode import DecodedAudio, decode_file


def compute_peaks(source, num_peaks: int = 600) -> list[float]:
    if isinstance(num_peaks, bool) or not isinstance(num_peaks, int) or num_peaks <= 0:
        raise ValueError("num_peaks must be a positive integer")

    if isinstance(source, (str, os.PathLike)):
        samples = decode_file(source).samples
    elif isinstance(source, DecodedAudio):
        samples = source.samples
    else:
        if not isinstance(source, Sequence):
            raise TypeError("source must be a path, DecodedAudio, or sample sequence")
        samples = list(source)

    n = len(samples)
    if n == 0:
        return []
    if n < num_peaks:
        return [min(1.0, abs(float(value))) for value in samples]

    peaks: list[float] = []
    for bucket in range(num_peaks):
        start = (bucket * n) // num_peaks
        end = ((bucket + 1) * n) // num_peaks
        peak = 0.0
        for value in samples[start:end]:
            magnitude = abs(float(value))
            if magnitude > peak:
                peak = magnitude
        peaks.append(min(1.0, peak))
    return peaks
