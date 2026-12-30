import struct

import pytest

from focusnoise import DecodedAudio, UnsupportedFormatError
from focusnoise.trimmer.decode import decode_file


def test_decode_8bit_unsigned_mono(make_wav) -> None:
    path = make_wav([[0, 64, 128, 192, 255]], bits=8)
    audio = decode_file(path)
    assert isinstance(audio, DecodedAudio)
    assert audio.sample_rate == 48000
    assert audio.samples == pytest.approx([-1.0, -0.5, 0.0, 0.5, 127 / 128])
    assert audio.pcm16_le is None


def test_decode_16bit_signed_mono_and_raw_payload(make_wav) -> None:
    values = [-32768, -1, 0, 1, 32767]
    path = make_wav([values], bits=16)
    audio = decode_file(path)
    assert audio.samples == pytest.approx([v / 32768.0 for v in values])
    raw = path.read_bytes()
    assert audio.pcm16_le == raw[44:]
    assert len(audio.pcm16_le) == len(values) * 2


def test_decode_24bit_signed_mono(make_wav) -> None:
    values = [-8388608, -1, 0, 1, 8388607]
    path = make_wav([values], bits=24)
    audio = decode_file(path)
    assert audio.samples == pytest.approx([v / 8388608.0 for v in values])
    assert audio.pcm16_le is None


def test_decode_32bit_signed_mono(make_wav) -> None:
    values = [-2147483648, -1, 0, 1, 2147483647]
    path = make_wav([values], bits=32)
    audio = decode_file(path)
    assert audio.samples == pytest.approx([v / 2147483648.0 for v in values])
    assert audio.pcm16_le is None


def test_decode_stereo_extracts_channel_zero(make_wav) -> None:
    path = make_wav([[100, 200, 300], [-100, -200, -300]], bits=16)
    audio = decode_file(path)
    assert audio.samples == pytest.approx([100 / 32768.0, 200 / 32768.0, 300 / 32768.0])
    assert audio.pcm16_le == struct.pack("<3h", 100, 200, 300)


def test_decode_empty_data_chunk_gives_no_samples(tmp_path) -> None:
    body = (
        struct.pack("<4sI4s", b"RIFF", 36, b"WAVE")
        + struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, 48000, 96000, 2, 16)
        + struct.pack("<4sI", b"data", 0)
    )
    path = tmp_path / "empty.wav"
    path.write_bytes(body)
    audio = decode_file(path)
    assert audio.samples == []
    assert audio.pcm16_le == b""


@pytest.mark.parametrize("bits", [16, 24])
def test_decode_preserves_sample_rate(make_wav, bits) -> None:
    path = make_wav([[0, 1, 2, 3]], bits=bits, sample_rate=44100)
    assert decode_file(path).sample_rate == 44100


def test_decode_0_byte_file_raises(tmp_path) -> None:
    path = tmp_path / "zero.wav"
    path.write_bytes(b"")
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)


def test_decode_wrong_magic_raises(tmp_path) -> None:
    path = tmp_path / "junk.bin"
    path.write_bytes(b"not an audio file at all" * 10)
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)


def test_decode_non_riff_with_riff_prefix_incomplete_raises(tmp_path) -> None:
    path = tmp_path / "short.wav"
    path.write_bytes(b"RIFF")
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)


def test_decode_truncated_header_raises(tmp_path) -> None:
    path = tmp_path / "trunc.wav"
    path.write_bytes(b"RIFF" + struct.pack("<I", 100) + b"WAVE")
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)


def test_decode_truncated_data_raises(tmp_path) -> None:
    raw = bytearray(
        struct.pack("<4sI4s", b"RIFF", 36 + 8, b"WAVE")
        + struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, 48000, 96000, 2, 16)
        + struct.pack("<4sI", b"data", 8)
        + b"\x00\x00\x00\x00"
    )
    path = tmp_path / "truncated.wav"
    path.write_bytes(bytes(raw))
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)


def test_decode_missing_data_chunk_raises(tmp_path) -> None:
    raw = struct.pack("<4sI4s", b"RIFF", 28, b"WAVE") + struct.pack(
        "<4sIHHIIHH", b"fmt ", 16, 1, 1, 48000, 96000, 2, 16
    )
    path = tmp_path / "nodata.wav"
    path.write_bytes(raw)
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)


def test_decode_missing_fmt_chunk_raises(tmp_path) -> None:
    raw = (
        struct.pack("<4sI4s", b"RIFF", 36, b"WAVE")
        + struct.pack("<4sI", b"data", 4)
        + b"\x00\x00\x00\x00"
    )
    path = tmp_path / "nofmt.wav"
    path.write_bytes(raw)
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)


def test_decode_zero_channels_raises(tmp_path) -> None:
    raw = (
        struct.pack("<4sI4s", b"RIFF", 36, b"WAVE")
        + struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 0, 48000, 0, 0, 16)
        + struct.pack("<4sI", b"data", 0)
    )
    path = tmp_path / "zeroch.wav"
    path.write_bytes(raw)
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)


def test_decode_zero_sample_rate_raises(tmp_path) -> None:
    raw = (
        struct.pack("<4sI4s", b"RIFF", 36, b"WAVE")
        + struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, 0, 0, 2, 16)
        + struct.pack("<4sI", b"data", 0)
    )
    path = tmp_path / "zerosr.wav"
    path.write_bytes(raw)
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)


def test_decode_float_wav_raises(make_wav) -> None:
    path = make_wav([[0.0, 0.5, -0.5]], bits=32, format_tag=3)
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)


def test_decode_compressed_wav_format_tag_raises(tmp_path) -> None:
    raw = (
        struct.pack("<4sI4s", b"RIFF", 36, b"WAVE")
        + struct.pack("<4sIHHIIHH", b"fmt ", 16, 2, 1, 48000, 96000, 2, 16)
        + struct.pack("<4sI", b"data", 0)
    )
    path = tmp_path / "compressed.wav"
    path.write_bytes(raw)
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)


def test_decode_unsupported_bit_depth_raises(tmp_path) -> None:
    raw = (
        struct.pack("<4sI4s", b"RIFF", 36, b"WAVE")
        + struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, 48000, 96000, 2, 12)
        + struct.pack("<4sI", b"data", 0)
    )
    path = tmp_path / "twelve.wav"
    path.write_bytes(raw)
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)


def test_decode_m4a_header_raises_with_scope_message(tmp_path) -> None:
    path = tmp_path / "audio.m4a"
    path.write_bytes(b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 32)
    with pytest.raises(UnsupportedFormatError) as excinfo:
        decode_file(path)
    assert "M4A" in str(excinfo.value)


def test_decode_nonexistent_file_raises_typed_error(tmp_path) -> None:
    with pytest.raises(UnsupportedFormatError):
        decode_file(tmp_path / "missing.wav")


def _soundfile_write(path, samples, sample_rate, fmt):
    try:
        import soundfile as sf
    except Exception:
        pytest.skip("soundfile is unavailable")
    try:
        sf.write(str(path), samples, sample_rate, format=fmt)
    except Exception as exc:
        pytest.skip(f"soundfile cannot write {fmt}: {exc}")


@pytest.mark.parametrize(
    ("fmt", "suffix"),
    [("FLAC", ".flac"), ("OGG", ".ogg"), ("MP3", ".mp3")],
)
def test_decode_soundfile_fallback(tmp_path, fmt, suffix) -> None:
    samples = [0.0, 0.25, -0.25, 0.5, -0.5] * 400
    path = tmp_path / f"tone{suffix}"
    _soundfile_write(path, samples, 48000, fmt)
    audio = decode_file(path)
    assert audio.sample_rate == 48000
    assert len(audio.samples) > 0
    assert audio.pcm16_le is None
    assert all(-1.0 <= s <= 1.0 for s in audio.samples)
    # Lossy codecs may ring; lossless FLAC must round-trip closely.
    if fmt == "FLAC":
        assert len(audio.samples) == len(samples)
        assert audio.samples[:5] == pytest.approx(samples[:5], abs=1e-4)


def test_decode_wav_fallback_path_via_soundfile_rejects_bad_riff(tmp_path) -> None:
    # A RIFF file with a corrupt fmt chunk must raise and never silently fall back.
    raw = (
        struct.pack("<4sI4s", b"RIFF", 36, b"WAVE")
        + struct.pack("<4sI", b"fmt ", 4)
        + b"\x00\x00\x00\x00"
        + struct.pack("<4sI", b"data", 0)
    )
    path = tmp_path / "badfmt.wav"
    path.write_bytes(raw)
    with pytest.raises(UnsupportedFormatError):
        decode_file(path)
