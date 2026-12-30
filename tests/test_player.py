import math
import subprocess
import sys

import numpy as np
import pytest

from focusnoise import (
    PRESETS,
    AudioSink,
    NoiseMixer,
    NullAudioSink,
    SleepTimer,
    SoundDeviceSink,
    play_to_sink,
)


class _Clock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _FakeMixer:
    def __init__(self, value: float = 0.5) -> None:
        self.value = value
        self.calls: list[int] = []

    def render_block(self, frames: int) -> list[float]:
        self.calls.append(frames)
        return [self.value] * frames


class _SinkError(RuntimeError):
    pass


class _FakeSink:
    def __init__(self, fail_after: int | None = None) -> None:
        self.blocks: list[list[float]] = []
        self.start_count = 0
        self.stop_count = 0
        self.fail_after = fail_after

    def start(self) -> None:
        self.start_count += 1

    def write(self, samples) -> None:
        if self.fail_after is not None and len(self.blocks) >= self.fail_after:
            raise _SinkError("write failed")
        self.blocks.append(list(samples))

    def stop(self) -> None:
        self.stop_count += 1


class _AdvancingSink:
    def __init__(self, clock: _Clock, advance: float) -> None:
        self.clock = clock
        self.advance = advance
        self.blocks: list[list[float]] = []
        self.write_times: list[float] = []
        self.start_count = 0
        self.stop_count = 0

    def start(self) -> None:
        self.start_count += 1

    def write(self, samples) -> None:
        self.write_times.append(self.clock())
        self.blocks.append(list(samples))
        self.clock.advance(self.advance)

    def stop(self) -> None:
        self.stop_count += 1


class _StartFailingSink(_FakeSink):
    def start(self) -> None:
        self.start_count += 1
        raise _SinkError("start failed")


class _AutoClock:
    def __init__(self, step: float) -> None:
        self.now = 0.0
        self.step = step

    def __call__(self) -> float:
        self.now += self.step
        return self.now


def test_null_audio_sink_records_and_counts() -> None:
    sink = NullAudioSink()
    assert sink.blocks == []
    assert sink.start_count == 0
    assert sink.stop_count == 0
    assert isinstance(sink, AudioSink)
    sink.start()
    source = [0.25, -0.5]
    sink.write(source)
    source[0] = 99.0
    assert sink.blocks == [[0.25, -0.5]]
    sink.stop()
    assert sink.start_count == 1
    assert sink.stop_count == 1


def test_play_to_sink_requires_positive_integer_block_size() -> None:
    for bad in (0, -1, 1.5, True, "1024", None):
        sink = NullAudioSink()
        with pytest.raises(ValueError):
            play_to_sink(_FakeMixer(), sink, block_size=bad)
        assert sink.start_count == 0
        assert sink.stop_count == 0


def test_play_to_sink_rejects_non_callable_clock() -> None:
    with pytest.raises(ValueError):
        play_to_sink(_FakeMixer(), NullAudioSink(), clock=None)


def test_play_to_sink_runs_until_exception_and_always_stops() -> None:
    mixer = _FakeMixer()
    sink = _FakeSink(fail_after=3)
    with pytest.raises(_SinkError, match="write failed"):
        play_to_sink(mixer, sink, block_size=16)
    assert mixer.calls == [16, 16, 16, 16]
    assert len(sink.blocks) == 3
    assert sink.start_count == 1
    assert sink.stop_count == 1


def test_play_to_sink_stops_when_start_raises() -> None:
    sink = _StartFailingSink()
    with pytest.raises(_SinkError, match="start failed"):
        play_to_sink(_FakeMixer(), sink, block_size=8)
    assert sink.start_count == 1
    assert sink.stop_count == 1


def test_play_to_sink_skips_writes_for_already_expired_timer() -> None:
    clock = _Clock()
    timer = SleepTimer(10, fade_s=1.0, clock=clock)
    timer.start()
    clock.advance(11.0)
    sink = NullAudioSink()
    play_to_sink(_FakeMixer(), sink, sleep_timer=timer, block_size=16, clock=clock)
    assert sink.blocks == []
    assert sink.start_count == 1
    assert sink.stop_count == 1


def test_play_to_sink_fades_and_stops_at_expiry_with_fake_clock() -> None:
    clock = _Clock()
    timer = SleepTimer(10, fade_s=2.0, clock=clock)
    mixer = _FakeMixer(0.5)
    sink = _AdvancingSink(clock, advance=0.125)
    play_to_sink(
        mixer, sink, sleep_timer=timer, block_size=16, clock=clock
    )
    assert sink.start_count == 1
    assert sink.stop_count == 1
    assert len(sink.blocks) == 80
    assert all(time < 10.0 for time in sink.write_times)
    assert len(sink.write_times) == len(sink.blocks)
    assert mixer.calls == [16] * 80
    assert all(len(block) == 16 for block in sink.blocks)
    assert sink.blocks[0] == [0.5] * 16
    assert sink.blocks[63][0] == pytest.approx(0.5)
    assert sink.blocks[64][0] == pytest.approx(0.5)
    assert sink.blocks[72][0] == pytest.approx(0.5 * math.cos(0.25 * math.pi))
    assert sink.blocks[-1][0] == pytest.approx(
        0.5 * math.cos(0.46875 * math.pi)
    )
    assert max(abs(x) for x in sink.blocks[-1]) < 0.1
    assert timer.is_expired()


def test_play_to_sink_does_not_restart_an_already_started_timer() -> None:
    clock = _Clock()
    timer = SleepTimer(10, fade_s=2.0, clock=clock)
    timer.start()
    clock.advance(9.5)
    sink = _AdvancingSink(clock, advance=0.125)
    play_to_sink(
        _FakeMixer(0.5), sink, sleep_timer=timer, block_size=8, clock=clock
    )
    assert len(sink.blocks) == 4
    assert timer.started_at == 0.0
    assert sink.blocks[0][0] == pytest.approx(0.5 * math.cos(0.375 * math.pi))
    assert sink.stop_count == 1


def test_play_to_sink_with_null_sink_mixer_timer_and_auto_clock() -> None:
    clock = _AutoClock(step=0.05)
    timer = SleepTimer(10, fade_s=2.0, clock=clock)
    mixer = NoiseMixer(
        sample_rate=48000,
        config=PRESETS["classic_pink"],
        rng_mode="seeded",
        seed=7,
    )
    sink = NullAudioSink()
    play_to_sink(
        mixer, sink, sleep_timer=timer, block_size=1024, clock=clock
    )
    assert sink.start_count == 1
    assert sink.stop_count == 1
    assert sink.blocks
    assert all(len(block) == 1024 for block in sink.blocks)
    assert all(math.isfinite(x) for block in sink.blocks for x in block)
    first_peak = max(abs(x) for x in sink.blocks[0])
    last_peak = max(abs(x) for x in sink.blocks[-1])
    assert first_peak > 0.0
    assert last_peak < first_peak
    assert timer.is_expired()


def _install_fake_sounddevice(monkeypatch, fail_open: bool = False):
    calls = []

    class FakeStream:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.started = 0
            self.stopped = 0
            self.closed = 0
            self.writes: list[np.ndarray] = []

        def start(self) -> None:
            self.started += 1

        def write(self, data) -> None:
            self.writes.append(data)

        def stop(self) -> None:
            self.stopped += 1

        def close(self) -> None:
            self.closed += 1

    class FakeSD:
        @staticmethod
        def OutputStream(**kwargs):
            calls.append(kwargs)
            if fail_open:
                raise OSError("no audio device")
            return FakeStream(**kwargs)

    monkeypatch.setitem(sys.modules, "sounddevice", FakeSD)
    return calls


def test_sounddevice_sink_is_lazy_imported_in_fresh_process() -> None:
    code = (
        "import sys, focusnoise; "
        "assert 'sounddevice' not in sys.modules; "
        "assert 'SoundDeviceSink' in dir(focusnoise)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_sounddevice_sink_opens_stream_with_expected_arguments(monkeypatch) -> None:
    calls = _install_fake_sounddevice(monkeypatch)
    sink = SoundDeviceSink(44100, blocksize=512)
    assert calls == [
        {
            "samplerate": 44100,
            "channels": 1,
            "dtype": "float32",
            "blocksize": 512,
        }
    ]
    assert sink.sample_rate == 44100
    assert sink.blocksize == 512
    sink.start()
    sink.write([0.1, -0.2, 0.3])
    data = sink.stream.writes[0]
    assert isinstance(data, np.ndarray)
    assert data.dtype == np.float32
    assert data.shape == (3,)
    assert np.allclose(data, np.asarray([0.1, -0.2, 0.3], dtype=np.float32))
    sink.stop()
    sink.stop()
    assert sink.stream.started == 1
    assert sink.stream.stopped == 1
    assert sink.stream.closed == 1


def test_sounddevice_sink_stop_works_without_close(monkeypatch) -> None:
    class MinimalStream:
        def __init__(self, **kwargs) -> None:
            self.stopped = 0

        def start(self) -> None:
            pass

        def write(self, data) -> None:
            pass

        def stop(self) -> None:
            self.stopped += 1

    class FakeSD:
        @staticmethod
        def OutputStream(**kwargs):
            return MinimalStream(**kwargs)

    monkeypatch.setitem(sys.modules, "sounddevice", FakeSD)
    sink = SoundDeviceSink(48000)
    sink.stop()
    assert sink.stream.stopped == 1


def test_sounddevice_sink_validates_arguments_before_opening(monkeypatch) -> None:
    calls = _install_fake_sounddevice(monkeypatch)
    for bad_rate in (15999, 96001, 48000.0, True, "48000"):
        with pytest.raises(ValueError):
            SoundDeviceSink(bad_rate)
    for bad_blocksize in (0, -1, 1024.0, True, "1024"):
        with pytest.raises(ValueError):
            SoundDeviceSink(48000, blocksize=bad_blocksize)
    assert calls == []


def test_sounddevice_sink_propagates_open_error(monkeypatch) -> None:
    _install_fake_sounddevice(monkeypatch, fail_open=True)
    with pytest.raises(OSError, match="no audio device"):
        SoundDeviceSink(48000)
