import ast
import socket
import subprocess
import sys
from pathlib import Path

import pytest

import focusnoise
from focusnoise import (
    PRESETS,
    MixConfig,
    NoiseMixer,
    NullAudioSink,
    PomodoroConfig,
    PomodoroState,
    SleepTimer,
    clamp_selection,
    clear_mix,
    compute_peaks,
    export_wav,
    format_timecode,
    load_mix,
    next_phase,
    play_to_sink,
    remaining_seconds,
    render_chime,
    save_mix,
    trim_wav,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = REPO_ROOT / "src" / "focusnoise"
FORBIDDEN_MODULES = {
    "socket",
    "http",
    "urllib",
    "requests",
    "httpx",
    "aiohttp",
    "webbrowser",
    "ftplib",
}
FORBIDDEN_SOURCE_TOKENS = (
    "urlopen",
    "requests.",
    "http://",
    "https://",
    "plyer",
    "notify-send",
    "osascript",
    "win10toast",
)
MEDIA_EXTENSIONS = {
    ".wav",
    ".wave",
    ".mp3",
    ".flac",
    ".ogg",
    ".oga",
    ".opus",
    ".m4a",
    ".aac",
    ".mp4",
    ".aiff",
    ".aif",
}


def _python_sources():
    return sorted(PACKAGE_ROOT.rglob("*.py"))


def test_no_forbidden_network_imports_in_package_source() -> None:
    for path in _python_sources():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    assert root not in FORBIDDEN_MODULES, f"{path}: import {alias.name}"
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    root = node.module.split(".")[0]
                    assert root not in FORBIDDEN_MODULES, f"{path}: from {node.module}"
                else:
                    for alias in node.names:
                        assert alias.name not in FORBIDDEN_MODULES, (
                            f"{path}: relative import {alias.name}"
                        )


def test_no_network_or_notification_tokens_in_package_source() -> None:
    for path in _python_sources():
        text = path.read_text(encoding="utf-8")
        for token in FORBIDDEN_SOURCE_TOKENS:
            assert token not in text, f"{path}: forbidden token {token!r}"


def test_no_bundled_audio_assets() -> None:
    for path in PACKAGE_ROOT.rglob("*"):
        if path.is_file():
            assert path.suffix.lower() not in MEDIA_EXTENSIONS, f"bundled asset: {path}"


def test_no_os_notification_imports() -> None:
    for path in _python_sources():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                lowered = name.lower()
                assert "notif" not in lowered, f"{path}: imports {name}"
                assert "win10toast" not in lowered
                assert "plyer" not in lowered


def test_monkeypatched_socket_is_never_used(tmp_path, monkeypatch) -> None:
    calls = []

    def blocked(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("network socket use is forbidden")

    monkeypatch.setattr(socket, "socket", blocked)
    if hasattr(socket, "create_connection"):
        monkeypatch.setattr(socket, "create_connection", blocked)

    mixer = NoiseMixer(
        config=PRESETS["rainy_focus"], rng_mode="seeded", seed=11
    )
    block = mixer.render_block(256)
    assert len(block) == 256

    clock_value = {"now": 0.0}

    def fake_clock():
        return clock_value["now"]

    timer = SleepTimer(10, fade_s=1.0, clock=fake_clock)
    timer.start()
    clock_value["now"] = 2.0
    assert timer.remaining_seconds() == pytest.approx(8.0)
    assert timer.fade_gain() == pytest.approx(1.0)
    mixer2 = NoiseMixer(config=PRESETS["classic_pink"], rng_mode="seeded", seed=3)

    class AdvancingNull(NullAudioSink):
        def write(self, samples):
            super().write(samples)
            clock_value["now"] += 0.1

    advancing = AdvancingNull()
    play_to_sink(mixer2, advancing, sleep_timer=timer, block_size=128, clock=fake_clock)
    assert advancing.stop_count == 1
    assert advancing.blocks

    config = PomodoroConfig(focus_min=1, short_break_min=1, long_break_min=1, sessions_before_long=2)
    state = PomodoroState.start(config, 0.0)
    assert remaining_seconds(state, config, 0.5) == pytest.approx(59.5)
    later = next_phase(state, config, 60.0)
    assert later.phase == "short_break"
    assert "Focus" in focusnoise.format_status(state, config, 0.0)
    chime = render_chime("focus_done")
    assert chime

    source = tmp_path / "input.wav"
    export_wav([0.1, -0.2, 0.3] * 400, 48000, source)
    trimmed = tmp_path / "trimmed.wav"
    trim_wav(source, trimmed, 0.0, 10.0)
    peaks = compute_peaks(trimmed, num_peaks=8)
    assert len(peaks) == 8
    selection = clamp_selection(0.0, 5.0, 100.0)
    assert selection.end_ms == 10.0
    assert format_timecode(0) == "00:00.00"

    saved = tmp_path / "saved_mix.json"
    save_mix(MixConfig(gains={"pink": 0.2}, master_volume=0.4), path=saved)
    loaded = load_mix(path=saved)
    assert loaded.gains["pink"] == pytest.approx(0.2)
    clear_mix(path=saved)
    assert not saved.exists()

    assert calls == []


def test_import_does_not_load_sounddevice_and_no_network_modules() -> None:
    code = (
        "import sys\n"
        "import focusnoise\n"
        "assert 'sounddevice' not in sys.modules\n"
        "for name in ('socket', 'http', 'urllib', 'requests', 'httpx', 'aiohttp'):\n"
        "    assert name not in sys.modules, name\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env={**_base_env(), "PYTHONPATH": str(REPO_ROOT / "src")},
        timeout=60,
    )
    assert result.returncode == 0, result.stderr


def _base_env() -> dict:
    import os

    return dict(os.environ)
