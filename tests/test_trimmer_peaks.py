import math

import pytest

from focusnoise import DecodedAudio, compute_peaks, trim_wav


def test_peaks_known_impulse_hits_correct_bucket() -> None:
    samples = [0.0] * 100
    samples[37] = -0.8
    samples[50] = 0.5
    peaks = compute_peaks(samples, num_peaks=10)
    assert len(peaks) == 10
    assert peaks[3] == pytest.approx(0.8)  # bucket 3 covers [30, 40)
    assert peaks[5] == pytest.approx(0.5)
    assert all(0.0 <= p <= 1.0 for p in peaks)
    assert peaks.count(0.0) == 8


def test_peaks_empty_samples_and_empty_file(make_wav) -> None:
    assert compute_peaks([], num_peaks=10) == []
    path = make_wav([[]], bits=16)
    assert compute_peaks(path, num_peaks=10) == []


def test_peaks_shorter_than_num_peaks_returns_one_per_sample() -> None:
    samples = [0.0, -0.25, 1.5, 0.5]
    peaks = compute_peaks(samples, num_peaks=600)
    assert peaks == [0.0, 0.25, 1.0, 0.5]
    assert len(peaks) == len(samples)


@pytest.mark.parametrize("bad", [0, -1, 1.5, True, False, "10", None])
def test_peaks_invalid_num_peaks_raises(bad) -> None:
    with pytest.raises(ValueError):
        compute_peaks([0.1, 0.2], num_peaks=bad)


def test_peaks_accepts_path_decoded_audio_and_samples(make_wav) -> None:
    values = [-100, 200, 300, -400, 50, 60, 70, 80]
    path = make_wav([values], bits=16)
    decoded = DecodedAudio(
        sample_rate=48000, samples=[v / 32768.0 for v in values]
    )
    floats = [v / 32768.0 for v in values]
    from_path = compute_peaks(path, num_peaks=4)
    from_audio = compute_peaks(decoded, num_peaks=4)
    from_list = compute_peaks(floats, num_peaks=4)
    assert from_path == pytest.approx(from_audio)
    assert from_path == pytest.approx(from_list)
    assert from_path[0] == pytest.approx(200 / 32768.0)
    assert from_path[1] == pytest.approx(400 / 32768.0)
    assert from_path[2] == pytest.approx(60 / 32768.0)
    assert from_path[3] == pytest.approx(80 / 32768.0)


def test_peaks_bucket_edges_partition_all_samples() -> None:
    import random

    rng = random.Random(1234)
    for n in (1, 2, 7, 64, 100, 601, 1000):
        for num_peaks in (1, 2, 3, 10, 50, 600):
            samples = [rng.uniform(-1.0, 1.0) for _ in range(n)]
            peaks = compute_peaks(samples, num_peaks=num_peaks)
            if n < num_peaks:
                assert len(peaks) == n
                continue
            assert len(peaks) == num_peaks
            for i, peak in enumerate(peaks):
                start = math.floor(i * n / num_peaks)
                end = math.floor((i + 1) * n / num_peaks)
                expected = min(1.0, max(abs(s) for s in samples[start:end]))
                assert peak == pytest.approx(expected)
                assert 0.0 <= peak <= 1.0


def test_peaks_after_trim_wav(make_wav, tmp_path) -> None:
    values = [1000 * (i % 3) for i in range(4800)]
    source = make_wav([values], bits=16)
    output = tmp_path / "trimmed.wav"
    trim_wav(source, output, 0, 50)
    peaks = compute_peaks(output, num_peaks=20)
    assert len(peaks) == 20
    assert all(0.0 <= p <= 1.0 for p in peaks)
