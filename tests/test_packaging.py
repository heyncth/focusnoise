import re
import subprocess
import sys
from importlib import metadata

import focusnoise
from focusnoise.errors import (
    FocusNoiseError,
    InvalidSelectionError,
    UnsupportedFormatError,
)


def _requirement_names(requirements: list[str]) -> set[str]:
    return {
        re.match(r"[A-Za-z0-9._-]+", requirement).group(0).lower()
        for requirement in requirements
    }


def test_version_and_package_import() -> None:
    assert focusnoise.__version__ == "1.0.0"
    assert metadata.version("focusnoise") == "1.0.0"


def test_runtime_and_dev_dependencies() -> None:
    requirements = metadata.requires("focusnoise") or []
    runtime = [requirement for requirement in requirements if "extra ==" not in requirement.lower()]
    dev = [requirement for requirement in requirements if "extra ==" in requirement.lower()]

    assert _requirement_names(runtime) == {"numpy", "sounddevice", "soundfile"}
    assert _requirement_names(dev) == {"pytest"}


def test_console_script_metadata() -> None:
    entry_points = metadata.distribution("focusnoise").entry_points
    scripts = {
        entry_point.name: entry_point.value
        for entry_point in entry_points
        if entry_point.group == "console_scripts"
    }

    assert scripts["focusnoise"] == "focusnoise.cli:main"


def test_license_is_mit() -> None:
    dist = metadata.distribution("focusnoise")
    assert dist.metadata["License-Expression"] == "MIT"
    assert "LICENSE" in (dist.metadata.get_all("License-File") or [])


def test_error_hierarchy() -> None:
    assert issubclass(UnsupportedFormatError, FocusNoiseError)
    assert issubclass(InvalidSelectionError, FocusNoiseError)


def test_import_does_not_load_sounddevice() -> None:
    code = "import sys, focusnoise; assert 'sounddevice' not in sys.modules"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
