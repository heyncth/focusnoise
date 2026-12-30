"""CLI tests.

Manual check (not automated): run
    focusnoise pomodoro --work 1 --break 1 --long 1
in a terminal, confirm the countdown status prints, then press Ctrl+C.
The process must stop without a Python traceback and exit cleanly.
"""

import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

import focusnoise.cli as cli_module
from conftest import read_wav_header, write_wav

REPO_ROOT = Path(__file__).resolve().parents[1]


def _env(home: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    src = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    return env


def run_cli(home: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "focusnoise", *args],
        capture_output=True,
        text=True,
        env=_env(home),
        timeout=120,
    )


def _wav_fixture(tmp_path: Path, frames: int = 48000, bits: int = 16):
    values = [((i * 13) % 20000) - 10000 for i in range(frames)]
    return write_wav(tmp_path / "input.wav", [values], bits=bits, sample_rate=48000)


def test_render_writes_valid_wav(tmp_path) -> None:
    out = tmp_path / "out.wav"
    result = run_cli(tmp_path, "render", "--preset", "classic_pink", "--duration", "1", "--out", str(out))
    assert result.returncode == 0, result.stderr
    assert "error" not in result.stderr.lower()
    header = read_wav_header(out)
    assert header["header_len"] == 44
    assert header["audio_format"] == 1
    assert header["channels"] == 1
    assert header["sample_rate"] == 48000
    assert header["data_len"] == 48000 * 2


def test_render_unknown_preset_exits_1_without_traceback(tmp_path) -> None:
    out = tmp_path / "out.wav"
    result = run_cli(tmp_path, "render", "--preset", "nope", "--duration", "1", "--out", str(out))
    assert result.returncode == 1
    assert result.stderr.startswith("error: ")
    assert "Traceback" not in result.stderr
    assert not out.exists()


def test_render_saved_missing_exits_1_without_traceback(tmp_path) -> None:
    out = tmp_path / "out.wav"
    result = run_cli(
        tmp_path, "render", "--saved", "--preset", "classic_pink",
        "--duration", "1", "--out", str(out),
    )
    assert result.returncode == 1
    assert result.stderr.startswith("error: ")
    assert "Traceback" not in result.stderr
    assert not out.exists()


def test_mix_save_restore_clear_roundtrip(tmp_path) -> None:
    home = tmp_path / "home"
    saved = home / ".config" / "focusnoise" / "saved_mix.json"
    result = run_cli(
        home, "mix", "save", "--preset", "rainy_focus",
        "--gain", "rain=0.8", "--master", "0.85",
    )
    assert result.returncode == 0, result.stderr
    assert saved.exists()
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert data["voices"]["rain"] == pytest.approx(0.8)
    assert data["voices"]["pink"] == pytest.approx(0.20)
    assert data["master_volume"] == pytest.approx(0.85)
    # Safe-listening warning on save above 0.75.
    assert "warning" in result.stderr.lower() or "unsafe" in result.stderr.lower()

    restored = run_cli(home, "mix", "restore")
    assert restored.returncode == 0, restored.stderr
    assert "unsafe" in restored.stderr.lower() or "warning" in restored.stderr.lower()
    restored_data = json.loads(restored.stdout)
    assert restored_data["voices"]["rain"] == pytest.approx(0.8)
    assert restored_data["master_volume"] == pytest.approx(0.85)

    render_out = tmp_path / "saved_render.wav"
    rendered = run_cli(
        home, "render", "--saved", "--duration", "0.1", "--out", str(render_out)
    )
    assert rendered.returncode == 0, rendered.stderr
    assert "unsafe" in rendered.stderr.lower() or "warning" in rendered.stderr.lower()
    assert render_out.exists()

    cleared = run_cli(home, "mix", "clear")
    assert cleared.returncode == 0, cleared.stderr
    assert not saved.exists()
    # Clearing twice is a no-op.
    assert run_cli(home, "mix", "clear").returncode == 0


def test_mix_save_without_preset_starts_zero_gains(tmp_path) -> None:
    home = tmp_path / "home"
    result = run_cli(home, "mix", "save", "--gain", "pink=0.3")
    assert result.returncode == 0, result.stderr
    data = json.loads(
        (home / ".config" / "focusnoise" / "saved_mix.json").read_text(encoding="utf-8")
    )
    assert data["voices"]["pink"] == pytest.approx(0.3)
    assert all(
        value == 0.0 for name, value in data["voices"].items() if name != "pink"
    )
    assert data["master_volume"] == pytest.approx(0.40)


@pytest.mark.parametrize(
    "extra",
    [
        ["--gain", "nope=0.5"],
        ["--gain", "pink"],
        ["--gain", "pink=abc"],
        ["--gain", "pink=1.5"],
        ["--master", "-0.1"],
        ["--preset", "missing"],
    ],
)
def test_mix_save_invalid_input_exits_1(tmp_path, extra) -> None:
    result = run_cli(tmp_path / "home", "mix", "save", *extra)
    assert result.returncode == 1
    assert result.stderr.startswith("error: ")
    assert "Traceback" not in result.stderr


def test_play_unavailable_device_reports_error(monkeypatch, capsys) -> None:
    class BrokenSink:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("no audio device")

    monkeypatch.setattr(cli_module, "SoundDeviceSink", BrokenSink)
    code = cli_module.main(["play", "--preset", "classic_pink"])
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err.startswith("error: ")
    assert "Traceback" not in captured.err


def test_play_volume_warning_and_wiring(monkeypatch, capsys) -> None:
    calls = {}

    class FakeSink:
        def __init__(self, sample_rate, blocksize=1024):
            calls["sink"] = (sample_rate, blocksize)

    def fake_play_to_sink(mixer, sink, *, sleep_timer=None, block_size=1024, clock=None):
        calls["played"] = True
        calls["config_master"] = mixer.master_volume
        calls["sleep"] = sleep_timer

    monkeypatch.setattr(cli_module, "SoundDeviceSink", FakeSink)
    monkeypatch.setattr(cli_module, "play_to_sink", fake_play_to_sink)
    code = cli_module.main(
        ["play", "--preset", "classic_pink", "--volume", "0.9", "--sleep", "5m"]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert calls["played"] is True
    assert calls["config_master"] == pytest.approx(0.9)
    assert calls["sleep"] is not None
    assert "unsafe" in captured.err.lower() or "warning" in captured.err.lower()


def test_play_invalid_sleep_exits_1(monkeypatch, capsys) -> None:
    class FakeSink:
        def __init__(self, *args, **kwargs):
            pass

    monkeypatch.setattr(cli_module, "SoundDeviceSink", FakeSink)
    for bad in ("9", "0", "abc", "-5"):
        code = cli_module.main(["play", "--sleep", bad])
        captured = capsys.readouterr()
        assert code == 1
        assert captured.err.startswith("error: ")


def test_play_invalid_volume_exits_1(monkeypatch, capsys) -> None:
    class FakeSink:
        def __init__(self, *args, **kwargs):
            pass

    monkeypatch.setattr(cli_module, "SoundDeviceSink", FakeSink)
    code = cli_module.main(["play", "--volume", "4.0"])
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err.startswith("error: ")


def test_trim_slice_writes_expected_frames(tmp_path) -> None:
    source = _wav_fixture(tmp_path, frames=48000)
    output = tmp_path / "sliced.wav"
    result = run_cli(
        tmp_path, "trim", str(source), str(output), "--start", "0.05", "--end", "0.10"
    )
    assert result.returncode == 0, result.stderr
    header = read_wav_header(output)
    # 50 ms at 48 kHz = 2400 frames
    assert header["data_len"] == 2400 * 2
    source_payload = read_wav_header(source)["payload"]
    assert header["payload"] == source_payload[2400 * 2 : 4800 * 2]


def test_trim_without_end_uses_full_duration(tmp_path) -> None:
    source = _wav_fixture(tmp_path, frames=9600)
    output = tmp_path / "full.wav"
    result = run_cli(tmp_path, "trim", str(source), str(output), "--start", "0.05")
    assert result.returncode == 0, result.stderr
    header = read_wav_header(output)
    assert header["data_len"] == (9600 - 2400) * 2


def test_trim_corrupt_input_exits_1_no_output(tmp_path) -> None:
    source = tmp_path / "bad.wav"
    source.write_bytes(b"RIFF" + b"\x00" * 8 + b"WAVEjunk")
    output = tmp_path / "out.wav"
    result = run_cli(tmp_path, "trim", str(source), str(output), "--start", "0", "--end", "1")
    assert result.returncode == 1
    assert result.stderr.startswith("error: ")
    assert "Traceback" not in result.stderr
    assert not output.exists()


def test_trim_bad_selection_exits_1_no_output(tmp_path) -> None:
    source = _wav_fixture(tmp_path, frames=4800)  # 100 ms
    output = tmp_path / "out.wav"
    result = run_cli(
        tmp_path, "trim", str(source), str(output),
        "--start", "nan", "--end", "0.3",
    )
    assert result.returncode == 1
    assert result.stderr.startswith("error: ")
    assert "Traceback" not in result.stderr
    assert not output.exists()


def test_peaks_json_and_plain_output(tmp_path) -> None:
    source = _wav_fixture(tmp_path, frames=48000)
    result = run_cli(tmp_path, "peaks", str(source), "--buckets", "4", "--json")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert set(payload) == {"peaks"}
    assert len(payload["peaks"]) == 4
    assert all(0.0 <= value <= 1.0 for value in payload["peaks"])

    plain = run_cli(tmp_path, "peaks", str(source), "--buckets", "4")
    assert plain.returncode == 0, plain.stderr
    lines = plain.stdout.strip().splitlines()
    assert len(lines) == 4
    assert [float(line) for line in lines] == pytest.approx(payload["peaks"])


def test_peaks_corrupt_input_exits_1(tmp_path) -> None:
    source = tmp_path / "bad.wav"
    source.write_bytes(b"")
    result = run_cli(tmp_path, "peaks", str(source), "--json")
    assert result.returncode == 1
    assert result.stderr.startswith("error: ")
    assert "Traceback" not in result.stderr


def test_pomodoro_starts_and_stops_cleanly(monkeypatch, capsys) -> None:
    def fake_sleep(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli_module.time, "sleep", fake_sleep)
    code = cli_module.main(["pomodoro", "--work", "1", "--break", "0", "--long", "0"])
    captured = capsys.readouterr()
    assert code == 0
    assert "Focus" in captured.out
    assert "Traceback" not in captured.err


def test_pomodoro_chime_no_device_reports_error(monkeypatch, capsys) -> None:
    class BrokenSink:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("no audio device")

    monkeypatch.setattr(cli_module, "SoundDeviceSink", BrokenSink)
    code = cli_module.main(["pomodoro", "--work", "1", "--chime"])
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err.startswith("error: ")
    assert "Traceback" not in captured.err


@pytest.mark.parametrize(
    "bad",
    [
        ["pomodoro", "--work", "0"],
        ["pomodoro", "--work", "-1"],
        ["pomodoro", "--break", "-1"],
        ["pomodoro", "--work", "nan"],
    ],
)
def test_pomodoro_invalid_config_exits_1(monkeypatch, capsys, bad) -> None:
    code = cli_module.main(bad)
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err.startswith("error: ")
    assert "Traceback" not in captured.err


def test_argparse_usage_error_exits_2(tmp_path) -> None:
    result = run_cli(tmp_path, "render", "--preset", "classic_pink")
    assert result.returncode == 2
    result = run_cli(tmp_path, "no-such-command")
    assert result.returncode == 2


def test_trim_and_peaks_help_available(tmp_path) -> None:
    for command in ("play", "render", "mix", "pomodoro", "trim", "peaks"):
        result = run_cli(tmp_path, command, "--help")
        assert result.returncode == 0, command
