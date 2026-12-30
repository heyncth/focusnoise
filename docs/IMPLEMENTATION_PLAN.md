# Implementation Plan — focusnoise

## Legend
- `[ ]` todo -> `[x]` done + verify passed -> `[~]` reframed (approach changed, reason noted under the task) -> `[-]` skipped (reason noted)
- `depends on:` blocking tasks -> `verify:` concrete command or check
- `[~]` and `[-]` are reported to the user, never applied silently.
- Commands run from the project root with the dev environment installed.

## Group A — Setup & tracer bullet (grouped)

- [ ] **Bootstrap package, tooling, and CI matrix** — REQ-001, REQ-002, REQ-003, REQ-036, US-014
  - steps: 1) `pyproject.toml` with setuptools src layout, `requires-python >=3.11`, version `1.0.0`, MIT license, required deps `numpy`/`sounddevice`/`soundfile`, dev extra `pytest`, console script `focusnoise = focusnoise.cli:main`. 2) `LICENSE` (MIT), `.gitignore`, `src/focusnoise/` skeleton with `__init__.py` exporting version only, `errors.py`. 3) `tests/test_packaging.py` metadata smoke test. 4) `.github/workflows/ci.yml` matrix 3.11–3.14 x ubuntu/windows/macos: install deps, `pytest -q`, build wheel, install wheel, import.
  - verify: `python -m pip install -e ".[dev]"` then `pytest tests/test_packaging.py -q` and `python scripts/validate_ids.py` all pass.
- [ ] **Tracer bullet: render a 1 s WAV through the CLI** — REQ-001, REQ-004, REQ-011, REQ-016, REQ-031, US-001, US-005, US-013
  - steps: minimal ugly working path: seeded white/pink generation subset, basic `MixConfig`/`NoiseMixer.render_wav` using linear gain (no smoothing/limiter yet), shared 44-byte RIFF writer in `trimmer/export.py`, `cli.py render --preset --duration --out` (seeded by default for reproducibility until B1 lands RNG modes), `tests/test_tracer.py` checking 44-byte header, 48000 frames, finite bounded samples. Replaced/extended by B1–B4; do not build full voices here.
  - depends on: Bootstrap package
  - verify: `focusnoise render --preset classic_pink --duration 1 --out tracer.wav` exits 0 and `pytest tests/test_tracer.py -q` passes.

## Group B — DSP, mixer, offline render, presets

- [ ] **RNG modes and core noise generators with spectral tests** — REQ-004, REQ-005, REQ-032, US-001
  - steps: per-voice crypto (batched `os.urandom`) and seeded (`random.Random(f"{seed}:{name}")`) RNG; white/pink (Kellet 7-state)/brown (leaky integrator) streaming generators; sample-rate validation 16000–96000; Python reference and NumPy backends; spectral test `tests/test_dsp_spectral.py` (octave slopes -3/-6 dB ±1.5 dB over 100 Hz–10 kHz), determinism and finite tests.
  - depends on: Tracer bullet
  - verify: `pytest tests/test_dsp_noise.py tests/test_dsp_spectral.py -q`.
- [ ] **Filters and shaped voices (rain, ocean, wind, fan)** — REQ-006, REQ-007, REQ-008, REQ-009, REQ-010, US-002
  - steps: `filters.py` RBJ biquads (low-pass, band-pass, high-shelf); `voices.py` wrapper for rain (pink + 4 kHz high-shelf + stochastic envelope), ocean (brown + 500 Hz low-pass + asymmetric 8–11 s swell), wind (50/50 white/pink + resonant band-pass 180–900 Hz + gain envelope), fan (60/40 brown/pink + 230 Hz low-pass + 5% 60 Hz hum); every voice stateful `render_block(frames)` clamped to `[-1, 1]`; signature tests in `tests/test_dsp_voices.py`.
  - depends on: RNG modes and core noise generators
  - verify: `pytest tests/test_dsp_noise.py tests/test_dsp_voices.py -q`.
- [ ] **Full NoiseMixer: 7 gains, 20 ms smoothing, soft-knee limiter, warnings, backends** — REQ-010, REQ-011, REQ-012, REQ-013, REQ-034, US-003
  - steps: `MixConfig` validation, `NoiseMixer` state, per-sample 20 ms linear smoothing for voice gains and master, voice clamp then sum, soft-knee only when smoothed gain sum > 1.0 (`0.8 + 0.2*tanh((|x|-0.8)/0.2)`), master multiply, `volume_warning` at `> 0.75`, Python and NumPy backends; replace tracer mixer internals; tests for ramps, limiter transfer, bounds, warnings, zero master.
  - depends on: Filters and shaped voices
  - verify: `pytest tests/test_mixer_engine.py tests/test_mixer_limiter.py -q`.
- [ ] **Offline renderers: `render_wav` fade and seam-free `render_loop_wav`** — REQ-016, REQ-034, US-005
  - steps: `render_wav` equal-power fade-out clamped to duration; `render_loop_wav` equal-power crossfade per TDD formula; atomic temp+replace writes; extend `tests/test_mixer_loop.py` and WAV header/fade tests.
  - depends on: Full NoiseMixer
  - verify: `pytest tests/test_mixer_loop.py tests/test_mixer_engine.py -q`.
- [ ] **Presets and mix JSON persistence** — REQ-014, REQ-015, US-004
  - steps: `presets.py` with 6 PRD presets and `MixConfig`; `storage.py` `save_mix`/`load_mix`/`clear_mix` with schema validation, default path at call time, atomic write, delete exact file only; tests in `tests/test_mixer_presets.py` and `tests/test_mixer_storage.py`.
  - depends on: Full NoiseMixer
  - verify: `pytest tests/test_mixer_presets.py tests/test_mixer_storage.py -q`.
- [ ] **Performance benchmark and backend tuning** — REQ-033, US-014
  - steps: `benchmarks/test_bench_mixer.py` measuring 50 blocks of 1024 frames at 48 kHz, 7 voices, both backends; warm-up; report ms/block; structural optimization if NumPy misses `<0.5 ms` (e.g., vectorized filter state). If target cannot be met, stop and raise a change request instead of relaxing it silently.
  - depends on: Full NoiseMixer
  - verify: `pytest -s benchmarks/test_bench_mixer.py` reports numbers; NumPy < 0.5 ms and pure Python <= 10 ms on reference machine (CI informational).

## Group C — Timers, chimes, playback

- [ ] **SleepTimer with fade curves and clock injection** — REQ-017, REQ-018, US-006
  - steps: validation (presets, None, custom int >= 10), monotonic anchor, injected clock, remaining/is_expired, equal-power/linear fade with default `min(60, d*0.1)`; fake-clock and 60 s stall tests in `tests/test_timers_sleep.py`.
  - depends on: Bootstrap package
  - verify: `pytest tests/test_timers_sleep.py -q`.
- [ ] **Pomodoro config, pure state machine, pause/resume, status, presets** — REQ-019, REQ-020, REQ-021, REQ-022, REQ-024, US-007, US-008
  - steps: `PomodoroConfig` validation and presets (`classic`, `deep`, `single_block`); frozen `PomodoroState` with `start`, `pause`, `resume`; pure `next_phase(state, config, now)` with zero-duration auto-skip; `remaining_seconds`, `format_status`; tests including 20+ phase cycles, pause/resume, clock jumps, invalid configs in `tests/test_timers_pomodoro.py`. Callback handling stays caller-side; library never requests OS notifications.
  - depends on: Bootstrap package
  - verify: `pytest tests/test_timers_pomodoro.py -q`.
- [ ] **Synthesized chimes** — REQ-023, US-008
  - steps: `render_chime(kind, sample_rate=48000)` with triple 880 Hz / double 587.33 Hz pulses, attack/release envelopes, validation; spectral and length tests in `tests/test_timers_chimes.py`.
  - depends on: Bootstrap package
  - verify: `pytest tests/test_timers_chimes.py -q`.
- [ ] **Audio sinks and `play_to_sink` loop** — REQ-003, REQ-018, US-006, US-014
  - steps: `AudioSink` protocol, `NullAudioSink` recorder, `SoundDeviceSink` with lazy `import sounddevice` inside `__init__`, blocking OutputStream; `play_to_sink` with optional sleep timer fade, stop at expiry, `finally sink.stop()`; headless integration test `tests/test_player.py`.
  - depends on: SleepTimer with fade curves and clock injection, Full NoiseMixer
  - verify: `pytest tests/test_player.py -q` and `python -c "import focusnoise, sys; assert 'sounddevice' not in sys.modules"`.

## Group D — Trimmer pipeline

- [ ] **Audio decode: PCM WAV stdlib + soundfile fallback** — REQ-025, REQ-026, US-009
  - steps: `DecodedAudio`; RIFF/WAVE parser for 8/16/24/32-bit PCM, channel-0 extraction, `pcm16_le` for 16-bit sources; reject float WAV/truncated/corrupt/0-byte with `UnsupportedFormatError`; `soundfile` fallback for MP3/FLAC/OGG; clear M4A-out-of-scope message; tests in `tests/test_trimmer_decode.py`.
  - depends on: Bootstrap package
  - verify: `pytest tests/test_trimmer_decode.py -q`.
- [ ] **Waveform peaks** — REQ-027, US-010
  - steps: `compute_peaks(source, num_peaks=600)` accepting path, `DecodedAudio`, or samples; bucket partitioning; empty -> `[]`; short audio -> one bucket per sample; validation; tests in `tests/test_trimmer_peaks.py`.
  - depends on: Audio decode
  - verify: `pytest tests/test_trimmer_peaks.py -q`.
- [ ] **Selection clamping and timecodes** — REQ-028, REQ-029, US-011
  - steps: `Selection`, `clamp_selection` with typed errors, clamp/swap/right-then-left expansion; `format_timecode` floor centiseconds, MM:SS.cc / HH:MM:SS.cc; randomized property tests in `tests/test_trimmer_selection.py`.
  - depends on: Bootstrap package
  - verify: `pytest tests/test_trimmer_selection.py -q`.
- [ ] **Atomic WAV export and byte-exact trim** — REQ-030, REQ-034, US-012
  - steps: shared 44-byte RIFF writer finalized; `export_wav` int16 conversion; `trim_wav` decode -> clamp -> sample indices -> raw `pcm16_le` slice for 16-bit sources, deterministic conversion otherwise; temp+replace with cleanup on failure; tests for header fields, byte parity, all source depths, stereo, error path in `tests/test_trimmer_export.py`.
  - depends on: Audio decode, Selection clamping and timecodes, Tracer bullet (RIFF writer)
  - verify: `pytest tests/test_trimmer_export.py -q`.

## Group E — Full CLI surface

- [ ] **CLI `play` and extended `render`** — REQ-003, REQ-013, REQ-031, US-013
  - steps: `play` with `--preset`/`--saved`, `--volume`, `--sleep`; `render` with `--saved`; startup safe-listening warning to stderr above 0.75; lazy sink creation; domain errors -> `error: ...` stderr, exit 1, no traceback; tests in `tests/test_cli.py`.
  - depends on: Audio sinks, Presets and mix JSON persistence, Offline renderers
  - verify: `pytest tests/test_cli.py -q`.
- [ ] **CLI `mix save|restore|clear`** — REQ-015, REQ-031, US-004, US-013
  - steps: parsed `--preset` and repeated `--gain voice=value` with optional `--master`; `restore` prints saved JSON; `clear`; finalize `play --saved` consumption; CLI tests.
  - depends on: Presets and mix JSON persistence, CLI `play` and extended `render`
  - verify: `pytest tests/test_cli.py -k mix -q`.
- [ ] **CLI `pomodoro`** — REQ-023, REQ-024, REQ-031, US-008, US-013
  - steps: `--work`, `--break`, `--long`, `--chime`; real-time loop printing `format_status`, `next_phase` polling, optional chime playback via sink, clean Ctrl+C handling; CLI help/docs behavior.
  - depends on: Pomodoro config, synthesised chimes, Audio sinks
  - verify: `pytest tests/test_cli.py -k pomodoro -q` plus short manual `focusnoise pomodoro --work 1 --break 1 --long 1` interrupted with Ctrl+C (documented in test notes).
- [ ] **CLI `trim` and `peaks`** — REQ-027, REQ-030, REQ-031, US-013
  - steps: positional input/output, `--start`/`--end` seconds converted to ms; `peaks --buckets --json` output shape `{"peaks": [...]}`; error handling; CLI tests.
  - depends on: Atomic WAV export and byte-exact trim, Waveform peaks, CLI `play` and extended `render`
  - verify: `pytest tests/test_cli.py -k "trim or peaks" -q`.

## Group F — Quality gates and release

- [ ] **Complete test suite, privacy guard, headless e2e, and coverage audit** — REQ-001, REQ-003, REQ-032, REQ-033, REQ-034, REQ-035, US-014
  - steps: `tests/test_privacy.py` AST/import guard + monkeypatched socket + lazy sounddevice subprocess check; `tests/test_e2e_headless.py`; verify every section in `docs/TESTING.md` has a corresponding test (add missing); no network imports in package source.
  - depends on: CLI `trim` and `peaks`, CLI `pomodoro`, Atomic WAV export and byte-exact trim, Performance benchmark and backend tuning
  - verify: `pytest -q` (excluding benchmarks) passes with zero skips except documented optional-codec cases; `python scripts/validate_ids.py`.
- [ ] **Packaging matrix and final verification** — REQ-002, REQ-036, US-014
  - steps: verify CI workflow config, build sdist+wheel locally, install wheel in fresh venv and import; confirm MIT license and version 1.0.0 in metadata; confirm Python 3.14 wheels resolve for all runtime deps; green CI on 3.11–3.14 x Linux/macOS/Windows; update docs only through the living-docs process if any change was needed.
  - depends on: Complete test suite, privacy guard, headless e2e, and coverage audit, Bootstrap package
  - verify: `python -m build`; fresh venv `pip install dist/*.whl` then `python -c "import focusnoise"`; GitHub Actions matrix all green (paste run URL).

## Rules for the coding agent
1. Never mark `[x]` without pasting the passing `verify:` command and result.
2. `[~]` (reframed) and `[-]` (skipped) need a written reason and a user report — never applied silently.
3. A task change that alters behavior, API, data shape, or stack requires the living-docs process in `AGENTS.md` before edits to docs.
4. Follow `docs/TDD.md` contracts and `docs/TESTING.md` cases. If an implementation choice contradicts an approved doc, stop and report before changing either.
5. Do not add dependencies or network calls. Do not change version/license without approval.
