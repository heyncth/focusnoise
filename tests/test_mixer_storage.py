import json
import os
from pathlib import Path

import pytest

from focusnoise import (
    PRESETS,
    VOICES,
    MixConfig,
    clear_mix,
    load_mix,
    save_mix,
)
from focusnoise.mixer import storage


def _payload() -> dict:
    return {
        "version": 1,
        "voices": {name: 0.0 for name in VOICES} | {"pink": 0.4},
        "master_volume": 0.4,
    }


def _encoded(payload: dict | None = None) -> bytes:
    return json.dumps(_payload() if payload is None else payload).encode("utf-8")


def _with(**updates) -> bytes:
    data = _payload()
    data.update(updates)
    return _encoded(data)


def _voices_with(name: str, value) -> bytes:
    data = _payload()
    data["voices"][name] = value
    return _encoded(data)


def test_save_mix_custom_path_creates_parents_and_schema(tmp_path) -> None:
    config = MixConfig(gains={"rain": 0.3, "pink": 0.1}, master_volume=0.55)
    target = tmp_path / "nested" / "dir" / "mix.json"
    result = save_mix(config, target)

    assert result == target
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data == {
        "version": 1,
        "voices": {
            "white": 0.0,
            "pink": 0.1,
            "brown": 0.0,
            "rain": 0.3,
            "ocean": 0.0,
            "wind": 0.0,
            "fan": 0.0,
        },
        "master_volume": 0.55,
    }


@pytest.mark.parametrize(
    "config",
    [
        MixConfig(),
        MixConfig(gains={"fan": 1.0, "ocean": 0.25}, master_volume=1.0),
        PRESETS["rainy_focus"],
        PRESETS["all_max"],
    ],
)
def test_save_load_round_trips_exactly(tmp_path, config) -> None:
    target = tmp_path / "mix.json"
    saved = save_mix(config, target)
    loaded = load_mix(saved)

    assert loaded == config
    assert loaded.gains == config.gains
    assert loaded.master_volume == config.master_volume
    assert isinstance(loaded.gains, dict)
    assert set(loaded.gains) == set(VOICES)


def test_save_mix_rejects_non_config(tmp_path) -> None:
    target = tmp_path / "missing" / "mix.json"
    with pytest.raises(ValueError):
        save_mix({"version": 1}, target)
    assert not target.parent.exists()


def test_default_path_is_resolved_at_call_time(tmp_path, monkeypatch) -> None:
    home_one = tmp_path / "home_one"
    home_two = tmp_path / "home_two"
    monkeypatch.setattr(
        Path, "home", classmethod(lambda cls: home_one)
    )
    config_one = MixConfig(gains={"pink": 0.1}, master_volume=0.2)
    first = save_mix(config_one)
    assert first == home_one / ".config" / "focusnoise" / "saved_mix.json"
    assert first.exists()
    assert load_mix() == config_one

    monkeypatch.setattr(
        Path, "home", classmethod(lambda cls: home_two)
    )
    config_two = MixConfig(gains={"rain": 0.7}, master_volume=0.8)
    second = save_mix(config_two)
    assert second == home_two / ".config" / "focusnoise" / "saved_mix.json"
    assert second.exists()
    assert first.exists()
    assert load_mix() == config_two

    clear_mix()
    assert not second.exists()
    assert first.exists()
    monkeypatch.setattr(
        Path, "home", classmethod(lambda cls: home_one)
    )
    assert load_mix() == config_one


def test_missing_file_raises_file_not_found(tmp_path, monkeypatch) -> None:
    with pytest.raises(FileNotFoundError):
        load_mix(tmp_path / "absent.json")

    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    with pytest.raises(FileNotFoundError):
        load_mix()
    monkeypatch.undo()
    clear_mix(tmp_path / "absent.json")


def test_clear_mix_deletes_exact_file_and_leaves_siblings(tmp_path) -> None:
    target = tmp_path / "saved_mix.json"
    sibling = tmp_path / "keep.json"
    sibling.write_text("keep", encoding="utf-8")
    save_mix(MixConfig(gains={"pink": 0.4}), target)

    clear_mix(target)

    assert not target.exists()
    assert sibling.read_text(encoding="utf-8") == "keep"
    clear_mix(target)
    assert sibling.read_text(encoding="utf-8") == "keep"


BAD_PAYLOADS = [
    b"{not json",
    b"[]",
    b'"text"',
    b"null",
    b"\xff\xfe\x00",
    _with(version=2),
    _with(version="1"),
    _with(version=True),
    _with(version=1.0),
    _with(version=None),
    _encoded({k: v for k, v in _payload().items() if k != "version"}),
    _with(extra=True),
    _with(voices=[]),
    _with(voices="pink"),
    _encoded(
        {
            **_payload(),
            "voices": {
                k: v for k, v in _payload()["voices"].items() if k != "pink"
            },
        }
    ),
    _encoded(
        {
            **_payload(),
            "voices": {**_payload()["voices"], "bogus": 0.0},
        }
    ),
    _encoded({k: v for k, v in _payload().items() if k != "voices"}),
    _encoded({k: v for k, v in _payload().items() if k != "master_volume"}),
    _with(master_volume=-0.01),
    _with(master_volume=1.01),
    _with(master_volume="0.4"),
    _with(master_volume=True),
    _with(master_volume=None),
    _with(master_volume=float("nan")),
    _with(master_volume=float("inf")),
    _voices_with("white", -0.01),
    _voices_with("white", 1.01),
    _voices_with("white", "0.5"),
    _voices_with("white", True),
    _voices_with("white", None),
    _voices_with("white", float("nan")),
    _voices_with("white", float("inf")),
]


@pytest.mark.parametrize("raw", BAD_PAYLOADS)
def test_load_mix_rejects_bad_payload_and_leaves_file_untouched(
    tmp_path, raw: bytes
) -> None:
    target = tmp_path / "bad.json"
    target.write_bytes(raw)
    before = target.read_bytes()

    with pytest.raises(ValueError):
        load_mix(target)

    assert target.read_bytes() == before


def test_save_failure_preserves_target_and_removes_temp(
    tmp_path, monkeypatch
) -> None:
    target = tmp_path / "mix.json"
    save_mix(MixConfig(gains={"pink": 0.4}), target)
    original = target.read_bytes()

    def fail_replace(source, destination):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(storage.os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated replace failure"):
        save_mix(MixConfig(gains={"rain": 0.5}), target)

    assert target.read_bytes() == original
    assert not any(
        name.startswith(".focusnoise-") for name in os.listdir(tmp_path)
    )
