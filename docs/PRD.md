# PRD — focusnoise

**Version:** 1.0.0 target (MVP foundation)

## Problem

Python builders need local, deterministic primitives for focus audio, timers, and lossless audio trimming. Existing options force cloud calls, bundled sample packs, GUI coupling, or separate libraries. `focusnoise` provides all three in one offline Python package with mathematically synthesized audio and testable state machines.

## Goals

- Generate 7 blendable noise voices offline with deterministic seeding and real-time-safe gain changes.
- Provide drift-free sleep and pomodoro timers anchored to monotonic time and driven by pure state transitions.
- Extract waveform peaks and export byte-exact 16-bit mono WAV slices from WAV input.
- Ship a single CLI that exposes play, render, mix persistence, pomodoro, trim, and peaks.
- Pass spectral, timer-drift, audio-integrity, offline/privacy, and cross-platform packaging checks.

## Non-Goals

- No bundled WAV/MP3 sample packs, no streaming, no cloud calls, no account system.
- No bundled GUI framework. The library exposes callbacks, iterators, and peak arrays; a CLI is included.
- No MP3/AAC encoding in v1.0.
- No automatic OS notification popups. Callers opt in via their own callback.
- No M4A/AAC decoding in v1.0.
- No stereo-preserving trim in v1.0.

## Users & Context

- **Python CLI/TUI and desktop app builders** shipping focus apps, Pomodoro utilities, and study dashboards. They need a library with clean APIs and a small CLI.
- **Audio and ML engineers** needing reproducible masking noise beds or deterministic mono WAV slicing for tests and pipelines.
- **Automation and developer-workflow users** pairing terminal focus blocks with background soundscapes and timers.

Users run on Windows, macOS, and Linux with Python 3.11–3.14. Everything runs locally with no network access.

## Requirements

| ID | Requirement | Priority (P0/P1/P2) | Risk (high/med/low) |
|----|-------------|----------------------|----------------------|
| REQ-001 | Package `focusnoise` v1.0.0 provides a Python library and CLI. Execution is local-only: no network calls and no bundled audio assets. | P0 | low |
| REQ-002 | Support Python >=3.11 across 3.11–3.14 on Linux, macOS, and Windows. Ship under MIT license. | P0 | low |
| REQ-003 | Runtime dependencies are `numpy`, `sounddevice`, and `soundfile`. `sounddevice` is lazy-imported so importing `focusnoise` and running headless tests require no audio device. | P0 | med |
| REQ-004 | White noise outputs uniform samples in `[-1.0, 1.0]`. `rng_mode="crypto"` is default; `rng_mode="seeded"` is deterministic for a given seed. | P0 | low |
| REQ-005 | Pink noise uses the Paul Kellet 7-state filter (-3 dB/octave). Brown noise uses the leaky integrator (-6 dB/octave). Sample rate defaults to 48000 Hz and supports 16000–96000 Hz. Voices are nominally normalized to `[-1.0, 1.0]`. | P0 | med |
| REQ-006 | Rain voice shapes pink noise with a gentle high-shelf boost and slow stochastic envelope jitter. | P0 | med |
| REQ-007 | Ocean voice shapes brown noise through a low-pass filter modulated by a slow asymmetric swell LFO (period ~8–11 s). | P0 | med |
| REQ-008 | Wind voice filters a white/pink blend through a resonant band-pass whose center wanders smoothly between ~180 Hz and ~900 Hz with a slow gain envelope. | P0 | med |
| REQ-009 | Fan/HVAC voice low-passes a brown/pink blend (~200–260 Hz cutoff) with steady low rumble and optional low-frequency hum. | P0 | med |
| REQ-010 | Every voice is a stateful streaming generator with `render_block(frames) -> samples`. | P0 | med |
| REQ-011 | `NoiseMixer` owns 7 voice gains (`0.0`–`1.0`) and `master_volume` (`0.0`–`1.0`, default `0.40`). Gain updates interpolate linearly over a 20 ms smoothing window inside the render path. | P0 | med |
| REQ-012 | When `sum(voice_gains) > 1.0`, the mix bus applies a soft-knee ceiling before master volume: linear for `abs(x) <= 0.8`; above 0.8, `sign(x) * (0.8 + 0.2 * tanh((abs(x) - 0.8) / 0.2))`. Output satisfies `abs(y) < 1.0`. | P0 | med |
| REQ-013 | When `master_volume > 0.75`, API metadata exposes a non-blocking warning and the CLI prints a safe-listening notice at startup. | P1 | low |
| REQ-014 | Provide built-in presets: `classic_pink`, `rainy_focus`, `ocean_sleep`, `windy_study`, `office_shield`, `all_max` with the PRD-specified voice gains and master volume. | P0 | low |
| REQ-015 | `save_mix`, `load_mix`, and `clear_mix` persist mix JSON locally. Default path is `~/.config/focusnoise/saved_mix.json`. `clear_mix` deletes only that file. | P1 | low |
| REQ-016 | Public offline renderers `render_wav(path, duration_s, fade_out_s=...)` and `render_loop_wav(path, duration_s, crossfade_s=0.5)` write seam-free 16-bit mono PCM WAV with a 44-byte RIFF header. | P0 | med |
| REQ-017 | `SleepTimer` supports presets 5m/15m/30m/60m/120m or `None` (off), plus custom integer seconds >= 10. Timing starts when playback starts and is anchored to `time.monotonic()`. `remaining_seconds()` and `is_expired()` use no tick counting. | P0 | med |
| REQ-018 | Sleep fade-out defaults to `min(60.0, duration * 0.1)` seconds with `fade_curve="equal_power"` or `"linear"`. It reaches 0.0 and stops the sink cleanly at expiry. | P0 | med |
| REQ-019 | Pomodoro transitions are pure via `next_phase(state, config, now)` with `now` required. `focus -> short_break` for cycles `1..sessions_before_long-1`; `focus -> long_break` at cycle `sessions_before_long`; breaks return to `focus`, resetting the cycle after a long break. Phases with duration <= 0 seconds are auto-skipped. | P0 | high |
| REQ-020 | `PomodoroConfig` validates on construction and raises `ValueError` for non-finite or negative durations, for `focus_min <= 0`, and for invalid session counts. Break durations may be 0 (Single Block). | P0 | med |
| REQ-021 | `remaining_seconds(state, now)` is `max(0.0, phase_duration_s - ((now - started_at) + accumulated_elapsed_s))`. `pause()`/`resume()` accumulate elapsed time instead of decrementing counters. A paused state never reports expired. | P0 | high |
| REQ-022 | Provide presets Classic (25/5/15, 4 sessions), Deep (52/17/25), and Single Block (90/0/0), plus custom positive durations. | P0 | low |
| REQ-023 | `render_chime(kind="focus_done" \| "break_done", sample_rate=48000)` returns sine chime samples with short attack/release envelopes: triple pulse at 880 Hz for focus done, double pulse at 587.33 Hz for break done. | P1 | low |
| REQ-024 | `on_phase_change` is an optional callback. The library never requests OS notification permissions. `format_status(state, now)` returns a compact title string such as `24:12 • Focus 2/4`. | P1 | low |
| REQ-025 | Stdlib WAV decode supports 8-bit, 16-bit, 24-bit, and 32-bit PCM and extracts channel 0 as mono. Unsupported or corrupt input raises `UnsupportedFormatError`. | P0 | med |
| REQ-026 | `soundfile` decode extends input support to MP3, FLAC, and OGG (Vorbis/Opus). M4A/AAC is out of scope. | P1 | med |
| REQ-027 | `compute_peaks(source, num_peaks=600)` accepts a file path or decoded audio and returns per-bucket maximum absolute amplitude normalized to `[0.0, 1.0]`. Empty audio returns `[]`. Audio shorter than `num_peaks` samples returns one bucket per sample with no zero padding. | P0 | med |
| REQ-028 | `clamp_selection(start_ms, end_ms, duration_ms, min_duration_ms=10.0)` raises `InvalidSelectionError` when duration is non-finite or `< min_duration_ms`. Otherwise it clamps both ends to `[0, duration]`, swaps inverted ranges, then expands a too-short span to the right if it fits, else to the left. | P0 | high |
| REQ-029 | Selection timecodes format as `MM:SS.cc` under one hour and `HH:MM:SS.cc` at or above one hour. | P1 | low |
| REQ-030 | `trim_wav(input_path, output_path, start_ms, end_ms)` is the high-level trimmer. `export_wav(pcm_samples, sample_rate, output_path)` is the low-level writer. Output is 16-bit signed little-endian mono PCM with a 44-byte RIFF header. For 16-bit mono PCM sources the payload is byte-exact; 8/24/32-bit sources convert deterministically to 16-bit; stereo uses channel 0. Invalid input raises `UnsupportedFormatError` or `InvalidSelectionError`. | P0 | high |
| REQ-031 | CLI `focusnoise` supports: `play --preset --volume --sleep [--saved]`; `render --preset --duration --out [--saved]`; `mix save [--preset \| --gain voice=value ...] [--master V]`, `mix restore`, `mix clear`; `pomodoro --work --break --long --chime`; `trim input.wav out.wav --start --end` (seconds); `peaks input.wav --buckets --json` (JSON object). | P0 | med |
| REQ-032 | Pink noise measures `-3 dB/oct` ±1.5 dB and brown noise `-6 dB/oct` ±1.5 dB across 100 Hz–10 kHz octave bands. | P0 | high |
| REQ-033 | Mixing 7 voices for a 1024-frame block at 48 kHz takes <= 10 ms in pure Python on the reference dev machine. The NumPy path takes < 0.5 ms. CI benchmark reports are informational. | P0 | high |
| REQ-034 | Audio output contains no NaN/Inf and satisfies `abs(y) <= 1.0`. WAV output has an exact 44-byte RIFF header and byte-exact slice parity for 16-bit mono sources. | P0 | high |
| REQ-035 | `focusnoise` source contains no network imports or calls (no socket/HTTP). | P0 | low |
| REQ-036 | Built wheel installs and `import focusnoise` works on Python 3.11, 3.12, 3.13, and 3.14 on Linux, macOS, and Windows. | P0 | med |

## Core Flows

Full steps live in `docs/USER_FLOWS.md`.

- **FLOW-001 — Render or play a focus mix:** choose preset or saved mix, blend voices, render WAV or play live, optionally fade out via sleep timer.
- **FLOW-002 — Save, restore, or clear a mix:** persist current gains and master volume as JSON, read it back, or delete the saved file only.
- **FLOW-003 — Run a Pomodoro cycle:** configure presets, start focus, receive phase transition callbacks and chimes, pause/resume, repeat through long break.
- **FLOW-004 — Inspect waveform and trim audio:** decode audio, compute 600 peaks, clamp selection to >= 10 ms, export lossless 16-bit mono WAV.

## Constraints

- Python >=3.11; runtime deps `numpy`, `sounddevice`, `soundfile`; `pytest` is dev-only.
- Audio sample rate 16–96 kHz; default 48 kHz. Internal voice math is mono.
- WAV export is always 16-bit signed little-endian mono PCM with a 44-byte RIFF header.
- Everything runs offline. CI runs on GitHub Actions over Python 3.11–3.14 on Linux, macOS, and Windows.
- License: MIT. Version target: 1.0.0. No database; mix persistence is a single local JSON file.

## Out of Scope

- Bundled sample packs, network streaming, cloud sync, accounts.
- GUI framework in the package.
- MP3/AAC encoding and M4A/AAC decoding.
- Automatic OS notifications.
- Stereo-preserving trim, sample-exact integer-index trim API, binaural/isochronic tone voice, terminal spectrum visualizer, and other v1.1+ roadmap items.
- Python 3.10 support (end-of-life 2026-10-01).
