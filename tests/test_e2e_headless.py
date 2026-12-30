import math

import pytest

from focusnoise import (
    PRESETS,
    NoiseMixer,
    NullAudioSink,
    SleepTimer,
    compute_peaks,
    play_to_sink,
)
from focusnoise.trimmer.decode import decode_file
from conftest import read_wav_header


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class _AdvancingNullSink(NullAudioSink):
    def __init__(self, clock: _Clock, step: float) -> None:
        super().__init__()
        self.clock = clock
        self.step = step

    def write(self, samples) -> None:
        super().write(samples)
        self.clock.advance(self.step)


class _ClockProxy(_Clock):
    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_mixer_null_sink_and_sleep_timer_headless_flow() -> None:
    clock = _ClockProxy()
    timer = SleepTimer(10, fade_s=1.0, clock=clock)
    mixer = NoiseMixer(
        sample_rate=48000,
        config=PRESETS["classic_pink"],
        rng_mode="seeded",
        seed=42,
    )
    sink = _AdvancingNullSink(clock, step=0.25)
    play_to_sink(mixer, sink, sleep_timer=timer, block_size=1024, clock=clock)

    assert sink.start_count == 1
    assert sink.stop_count == 1
    assert len(sink.blocks) == 40
    assert all(len(block) == 1024 for block in sink.blocks)
    assert all(math.isfinite(x) for block in sink.blocks for x in block)
    assert all(abs(x) <= 1.0 for block in sink.blocks for x in block)
    assert timer.is_expired()
    assert timer.fade_gain() == 0.0
    pre_fade_peak = max(abs(x) for x in sink.blocks[35])
    last_peak = max(abs(x) for x in sink.blocks[-1])
    assert pre_fade_peak > 0.0
    assert last_peak < pre_fade_peak * 0.5


def test_render_loop_wav_decode_and_peaks_without_audio_device(tmp_path) -> None:
    path = tmp_path / "loop.wav"
    mixer = NoiseMixer(
        sample_rate=48000,
        config=PRESETS["rainy_focus"],
        rng_mode="seeded",
        seed=8,
    )
    mixer.render_loop_wav(path, 2.0, crossfade_s=0.5)

    header = read_wav_header(path)
    assert header["header_len"] == 44
    assert header["sample_rate"] == 48000
    assert header["channels"] == 1
    assert header["bits"] == 16
    assert header["data_len"] == 2 * 48000 * 2

    audio = decode_file(path)
    assert audio.sample_rate == 48000
    assert len(audio.samples) == 2 * 48000

    peaks = compute_peaks(audio, num_peaks=64)
    assert len(peaks) == 64
    assert all(math.isfinite(p) and 0.0 <= p <= 1.0 for p in peaks)
    assert compute_peaks(path, num_peaks=64) == pytest.approx(peaks)
