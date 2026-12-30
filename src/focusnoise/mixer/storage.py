import json
import os
import tempfile
from pathlib import Path

from .presets import VOICES, MixConfig

_DEFAULT_RELATIVE_PATH = Path(".config") / "focusnoise" / "saved_mix.json"
_REQUIRED_KEYS = {"version", "voices", "master_volume"}


def _default_path() -> Path:
    return Path.home() / _DEFAULT_RELATIVE_PATH


def _resolve_path(path) -> Path:
    return _default_path() if path is None else Path(path)


def save_mix(config: MixConfig, path=None) -> Path:
    if not isinstance(config, MixConfig):
        raise ValueError("config must be a MixConfig")
    validated = MixConfig(
        gains=config.gains, master_volume=config.master_volume
    )
    payload = {
        "version": 1,
        "voices": dict(validated.gains),
        "master_volume": validated.master_volume,
    }
    encoded = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    target = _resolve_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(
        prefix=".focusnoise-", suffix=".tmp", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
        os.replace(temp_path, target)
    except BaseException:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise
    return target


def load_mix(path=None) -> MixConfig:
    target = _resolve_path(path)
    text = target.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid saved mix JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("saved mix must be a JSON object")
    if set(data) != _REQUIRED_KEYS:
        raise ValueError("saved mix has missing or unexpected fields")
    version = data["version"]
    if isinstance(version, bool) or not isinstance(version, int) or version != 1:
        raise ValueError("unsupported saved mix version")
    voices = data["voices"]
    if not isinstance(voices, dict):
        raise ValueError("saved mix voices must be a mapping")
    missing = set(VOICES) - set(voices)
    unknown = set(voices) - set(VOICES)
    if missing or unknown:
        raise ValueError("saved mix voices must contain exactly known voices")
    try:
        return MixConfig(gains=voices, master_volume=data["master_volume"])
    except ValueError as exc:
        raise ValueError(f"invalid saved mix: {exc}") from exc


def clear_mix(path=None) -> None:
    try:
        _resolve_path(path).unlink()
    except FileNotFoundError:
        pass
