# Tech Stack

## Overview

`focusnoise` is a single Python package (src layout) exposing a library and a `focusnoise` CLI. Core DSP runs locally in Python with NumPy for array math; `sounddevice` provides optional-device live playback behind a lazy import; `soundfile` adds compressed-format decoding. Everything else uses the Python standard library. CI runs on GitHub Actions across Python 3.11–3.14 on Linux, macOS, and Windows.

## Choices

| Area | Choice | Rationale | Rejected alternatives |
|------|--------|-----------|-----------------------|
| Language / runtime | Python >=3.11 (tested 3.11–3.14) | Modern typing, `tomllib`-era tooling; 3.10 reached EOL 2026-10-01 | Python 3.10 (EOL, no security fixes) |
| Package layout | `src/focusnoise`, PEP 621 `pyproject.toml`, setuptools build backend | Standard installable layout; no custom build code | Flat layout (accidental imports from repo root); poetry/hatch specific tooling |
| Runtime deps | `numpy`, `sounddevice`, `soundfile` (required) | Required by approved dependency decision; NumPy for block math, sounddevice for playback, soundfile for MP3/FLAC/OGG | Stdlib-only core + optional extras (rejected: required deps chosen); scipy (not needed for v1.0) |
| Audio I/O | `sounddevice` OutputStream, lazy imported inside `player/sounddevice.py` | Cross-platform PortAudio bindings; lazy import keeps headless import/tests device-free | PyAudio (build friction); winsound (Windows-only); sd.play one-shot (no streaming) |
| DSP | Direct-form biquads + Kellet pink + leaky brown; pure-Python reference path + NumPy backend; optional compiled C helper (`_native.c`) for crypto-mode NumPy mixing | Deterministic pure-Python reference for golden tests; NumPy/native path for throughput target; pure-Python fallback when helper unavailable | scipy.signal (extra dependency, not used); C-only backend (portability risk; helper is optional) |
| Decode | stdlib `wave`/`struct` for PCM WAV; `soundfile` for MP3/FLAC/OGG | Zero extra work for PCM WAV; soundfile wheels bundle libsndfile | ffmpeg shell-out (external binary); M4A support (libsndfile does not decode M4A/AAC) |
| Persistence | JSON file at `~/.config/focusnoise/saved_mix.json` (overridable) | Human-readable, stdlib `json`, local-only | SQLite (overkill for one config); platform-specific config dirs (PRD path fixed) |
| CLI | stdlib `argparse` subcommands | No CLI dependency; stable error/exit behavior | click/typer (extra dependency for small surface) |
| Tests | `pytest` (dev-only); `numpy.fft` for spectral checks; `time.perf_counter` benchmarks | Simple, no plugin dependency; NumPy already runtime | unittest only (less fixtures/parametrize ergonomics); pytest-benchmark (not needed) |
| CI | GitHub Actions matrix: Python 3.11, 3.12, 3.13, 3.14 × ubuntu-latest, windows-latest, macos-latest | Covers approved packaging matrix | Local-only checks (no matrix coverage) |
| License | MIT | Approved; permissive, simple | Proprietary / GPL |

## Decision references

Significant decisions and their rejected alternatives are recorded in `docs/DECISIONS_LOG.md` (created in G3).

## Version constraints

- `requires-python = ">=3.11"`.
- Runtime: `numpy`, `sounddevice`, `soundfile`. Dev extra: `pytest`.
- Exact version floors are set in the bootstrap task from current PyPI releases that ship wheels for Python 3.11–3.14 on all three CI OSes. No upper pins in v1.0.
- The optional compiled helper `focusnoise._native` is built from `src/focusnoise/_native.c` via setuptools when a C compiler is available; it adds no runtime dependency. Without it, the package uses the pure-Python/NumPy paths.
- WAV output format is fixed: 16-bit signed little-endian mono PCM, 44-byte RIFF header.
