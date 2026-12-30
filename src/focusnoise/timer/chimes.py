import math

_PULSE_SECONDS = 0.12
_GAP_SECONDS = 0.08
_ATTACK_SECONDS = 0.005
_RELEASE_SECONDS = 0.02
_PEAK = 0.5

_CHIME_SPECS = {
    "focus_done": (3, 880.0),
    "break_done": (2, 587.33),
}


def render_chime(kind: str, sample_rate: int = 48000) -> list[float]:
    if not isinstance(kind, str) or kind not in _CHIME_SPECS:
        raise ValueError("kind must be 'focus_done' or 'break_done'")
    if (
        isinstance(sample_rate, bool)
        or not isinstance(sample_rate, int)
        or not 16000 <= sample_rate <= 96000
    ):
        raise ValueError("sample_rate must be an integer in 16000..96000")
    pulse_count, frequency = _CHIME_SPECS[kind]
    pulse_samples = round(_PULSE_SECONDS * sample_rate)
    gap_samples = round(_GAP_SECONDS * sample_rate)
    attack_samples = max(1, round(_ATTACK_SECONDS * sample_rate))
    release_samples = max(1, round(_RELEASE_SECONDS * sample_rate))
    step = 2.0 * math.pi * frequency / sample_rate
    samples: list[float] = []
    for pulse_index in range(pulse_count):
        for i in range(pulse_samples):
            if i < attack_samples:
                envelope = i / attack_samples
            elif i >= pulse_samples - release_samples:
                envelope = (pulse_samples - 1 - i) / release_samples
            else:
                envelope = 1.0
            value = _PEAK * math.sin(step * i) * envelope
            samples.append(max(-_PEAK, min(_PEAK, value)))
        if pulse_index < pulse_count - 1:
            samples.extend([0.0] * gap_samples)
    return samples
