import math
import time

import pytest

from focusnoise import MixConfig, NoiseMixer, VOICES

SAMPLE_RATE = 48000
FRAMES = 1024
WARMUP_BLOCKS = 3
TIMED_BLOCKS = 50
TARGETS_MS = {"python": 10.0, "numpy": 0.5}


def _render_block(mixer, frames=FRAMES):
    return mixer.render_block(frames)


def _measure(backend):
    config = MixConfig(
        gains={name: 0.4 for name in VOICES},
        master_volume=0.4,
    )
    mixer = NoiseMixer(
        sample_rate=SAMPLE_RATE,
        config=config,
        backend=backend,
    )
    for _ in range(WARMUP_BLOCKS):
        _render_block(mixer)
    start = time.perf_counter()
    samples = None
    for _ in range(TIMED_BLOCKS):
        samples = _render_block(mixer)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    return elapsed_ms / TIMED_BLOCKS, samples


@pytest.mark.benchmark
@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_mixer_block_performance(backend, request):
    ms_per_block, samples = _measure(backend)
    target = TARGETS_MS[backend]
    print(
        f"\n{backend}: {ms_per_block:.3f} ms/block "
        f"(target {'<' if backend == 'numpy' else '<='} {target} ms)"
    )
    assert len(samples) == FRAMES
    assert all(math.isfinite(value) for value in samples)
    assert all(-1.0 <= value <= 1.0 for value in samples)
    if request.config.getoption("strict"):
        assert ms_per_block <= target
