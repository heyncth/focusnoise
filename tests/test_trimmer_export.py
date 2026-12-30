import math
import struct

import pytest

from focusnoise import (
    InvalidSelectionError,
    UnsupportedFormatError,
    export_wav,
    trim_wav,
)
from conftest import read_wav_header


def _expected_int16(value: float) -> int:
    clamped = max(-1.0, min(1.0, value))
    return max(-32768, min(32767, int(round(clamped * 32767))))


def test_trim_16bit_mono_byte_exact_slice(make_wav, tmp_path) -> None:
    values = [(-1) ** i * (i * 37 % 30000) for i in range(4800)]
    source = make_wav([values], bits=16)
    output = tmp_path / "out.wav"
    trim_wav(source, output, 10.0, 60.0)
    header = read_wav_header(output)
    start_idx = round(10.0 * 48)
    end_idx = round(60.0 * 48)
    expected = struct.pack(f"<{end_idx - start_idx}h", *values[start_idx:end_idx])
    assert header["header_len"] == 44
    assert header["payload"] == expected
    assert header["data_len"] == len(expected)


def test_trim_full_file_reproduces_input_payload(make_wav, tmp_path) -> None:
    values = [i - 1000 for i in range(1200)]
    source = make_wav([values], bits=16, sample_rate=48000)
    output = tmp_path / "full.wav"
    trim_wav(source, output, 0, 1200 * 1000.0 / 48000)
    assert read_wav_header(output)["payload"] == read_wav_header(source)["payload"]


def test_trim_8bit_converts_to_int16(make_wav, tmp_path) -> None:
    base = [0, 64, 128, 192, 255]
    values = base * 192  # 960 frames = 20 ms
    source = make_wav([values], bits=8)
    output = tmp_path / "out.wav"
    trim_wav(source, output, 0, 1000 * len(values) / 48000)
    header = read_wav_header(output)
    assert header["data_len"] == len(values) * 2
    payload = header["payload"]
    ints = struct.unpack(f"<{len(values)}h", payload)
    floats = [(v - 128) / 128.0 for v in values]
    assert list(ints) == [_expected_int16(f) for f in floats]


def test_trim_24bit_converts_to_int16(make_wav, tmp_path) -> None:
    base = [-8388608, -838860, 0, 838860, 8388607]
    values = base * 192  # 960 frames = 20 ms
    source = make_wav([values], bits=24)
    output = tmp_path / "out.wav"
    trim_wav(source, output, 0, 1000 * len(values) / 48000)
    ints = struct.unpack(f"<{len(values)}h", read_wav_header(output)["payload"])
    floats = [v / 8388608.0 for v in values]
    assert list(ints) == [_expected_int16(f) for f in floats]


def test_trim_32bit_converts_to_int16(make_wav, tmp_path) -> None:
    base = [-2147483648, -214748364, 0, 214748364, 2147483647]
    values = base * 192  # 960 frames = 20 ms
    source = make_wav([values], bits=32)
    output = tmp_path / "out.wav"
    trim_wav(source, output, 0, 1000 * len(values) / 48000)
    ints = struct.unpack(f"<{len(values)}h", read_wav_header(output)["payload"])
    floats = [v / 2147483648.0 for v in values]
    assert list(ints) == [_expected_int16(f) for f in floats]


def test_trim_stereo_uses_channel_zero(make_wav, tmp_path) -> None:
    channel0 = [100, -200, 300, -400, 500] * 192  # 960 frames = 20 ms
    channel1 = [9999, -9999, 9999, -9999, 9999] * 192
    source = make_wav([channel0, channel1], bits=16)
    output = tmp_path / "out.wav"
    trim_wav(source, output, 0, 1000 * len(channel0) / 48000)
    header = read_wav_header(output)
    assert header["channels"] == 1
    assert header["payload"] == struct.pack(f"<{len(channel0)}h", *channel0)


def test_export_wav_header_fields(tmp_path) -> None:
    output = tmp_path / "nested" / "out.wav"
    output.parent.mkdir()
    export_wav([0.0, 0.5, -0.5], 44100, output)
    header = read_wav_header(output)
    assert header["riff"] == b"RIFF"
    assert header["wave"] == b"WAVE"
    assert header["fmt"] == b"fmt "
    assert header["fmt_size"] == 16
    assert header["audio_format"] == 1
    assert header["channels"] == 1
    assert header["sample_rate"] == 44100
    assert header["byte_rate"] == 88200
    assert header["block_align"] == 2
    assert header["bits"] == 16
    assert header["data_id"] == b"data"
    assert header["data_len"] == 6
    assert header["riff_size"] == 36 + 6
    assert header["payload"] == struct.pack("<3h", 0, 16384, -16384)


def test_export_wav_empty_samples_has_zero_data(tmp_path) -> None:
    output = tmp_path / "empty.wav"
    export_wav([], 48000, output)
    assert len(output.read_bytes()) == 44
    header = read_wav_header(output)
    assert header["data_len"] == 0
    assert header["riff_size"] == 36


def test_export_wav_rounding_and_clipping(tmp_path) -> None:
    values = [1.0, -1.0, 1.5, -1.5, 0.5 / 32767.0]
    output = tmp_path / "clip.wav"
    export_wav(values, 48000, output)
    ints = struct.unpack(
        f"<{len(values)}h", read_wav_header(output)["payload"]
    )
    assert list(ints) == [
        32767,
        -32767,
        32767,
        -32767,
        int(round(0.5)),
    ]


def test_export_wav_non_finite_raises(tmp_path) -> None:
    for bad in (float("nan"), float("inf"), float("-inf")):
        output = tmp_path / "bad.wav"
        with pytest.raises(ValueError):
            export_wav([0.0, bad], 48000, output)
        assert not output.exists()


@pytest.mark.parametrize("rate", [15999, 96001, 0, 48000.0, True, "48000"])
def test_export_wav_invalid_sample_rate_raises(tmp_path, rate) -> None:
    with pytest.raises(ValueError):
        export_wav([0.0], rate, tmp_path / "x.wav")


def test_trim_invalid_selection_leaves_no_output(make_wav, tmp_path) -> None:
    source = make_wav([[0] * 4800], bits=16)
    output = tmp_path / "out.wav"
    with pytest.raises(InvalidSelectionError):
        trim_wav(source, output, float("nan"), 10.0)
    assert not output.exists()
    # Audio shorter than min duration.
    short = make_wav([[0] * 100], bits=16)  # ~2.08 ms
    with pytest.raises(InvalidSelectionError):
        trim_wav(short, output, 0.0, 100.0)
    assert not output.exists()
    assert list(tmp_path.glob(".focusnoise-*")) == []


def test_trim_selection_too_short_expands_to_min(make_wav, tmp_path) -> None:
    source = make_wav([[0, 1] * 2400], bits=16)
    output = tmp_path / "out.wav"
    trim_wav(source, output, 50.0, 51.0)
    header = read_wav_header(output)
    assert header["data_len"] == round(10.0 * 48) * 2


def test_trim_decode_error_raises_typed_and_no_output(tmp_path) -> None:
    source = tmp_path / "corrupt.wav"
    source.write_bytes(b"RIFF\x00\x00\x00\x00WAVEjunk")
    output = tmp_path / "out.wav"
    with pytest.raises(UnsupportedFormatError):
        trim_wav(source, output, 0.0, 100.0)
    assert not output.exists()
    assert list(tmp_path.glob(".focusnoise-*")) == []


def test_trim_replace_failure_cleans_temp_file(make_wav, tmp_path, monkeypatch) -> None:
    source = make_wav([[100] * 4800], bits=16)
    output = tmp_path / "out.wav"
    output.write_bytes(b"original")

    def boom(src, dst):
        raise OSError("replace failed")

    monkeypatch.setattr("os.replace", boom)
    with pytest.raises(OSError):
        trim_wav(source, output, 0.0, 50.0)
    assert output.read_bytes() == b"original"
    assert list(tmp_path.glob(".focusnoise-*")) == []


def test_trim_never_leaves_partial_output_on_failure(make_wav, tmp_path) -> None:
    source = make_wav([[10, 20, 30, 40] * 240], bits=16)
    output = tmp_path / "out.wav"
    trim_wav(source, output, 0.0, 10.0)
    before = output.read_bytes()
    with pytest.raises(InvalidSelectionError):
        trim_wav(source, output, 5000.0, 5001.0, min_duration_ms=100000.0)
    assert output.read_bytes() == before
    assert list(tmp_path.glob(".focusnoise-*")) == []
