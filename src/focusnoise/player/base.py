import time
from typing import Callable, Protocol, Sequence, runtime_checkable

from ..mixer.engine import NoiseMixer
from ..timer.sleep import SleepTimer


@runtime_checkable
class AudioSink(Protocol):
    def start(self) -> None: ...

    def write(self, samples: Sequence[float]) -> None: ...

    def stop(self) -> None: ...


def play_to_sink(
    mixer: NoiseMixer,
    sink: AudioSink,
    *,
    sleep_timer: SleepTimer | None = None,
    block_size: int = 1024,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    if (
        isinstance(block_size, bool)
        or not isinstance(block_size, int)
        or block_size <= 0
    ):
        raise ValueError("block_size must be a positive integer")
    if not callable(clock):
        raise ValueError("clock must be callable")
    try:
        sink.start()
        if sleep_timer is not None and sleep_timer.started_at is None:
            sleep_timer.start()
        while True:
            if sleep_timer is not None and sleep_timer.is_expired():
                break
            block = mixer.render_block(block_size)
            if sleep_timer is not None:
                gain = sleep_timer.fade_gain()
                if gain != 1.0:
                    block = [sample * gain for sample in block]
            sink.write(block)
            if sleep_timer is not None and sleep_timer.is_expired():
                break
    finally:
        sink.stop()
