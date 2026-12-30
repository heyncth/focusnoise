# User Stories

## Story index

| ID | Title | Maps to |
|----|-------|---------|
| US-001 | Generate deterministic core noise | REQ-004, REQ-005 |
| US-002 | Shape environmental voices | REQ-006, REQ-007, REQ-008, REQ-009 |
| US-003 | Blend and limit a live mix | REQ-010, REQ-011, REQ-012, REQ-013 |
| US-004 | Use presets and persist mixes | REQ-014, REQ-015 |
| US-005 | Render offline WAV files | REQ-016 |
| US-006 | Set a fade-out sleep timer | REQ-017, REQ-018 |
| US-007 | Run a drift-free pomodoro | REQ-019, REQ-020, REQ-021, REQ-022 |
| US-008 | Hear chimes and expose status | REQ-023, REQ-024 |
| US-009 | Decode WAV and compressed audio | REQ-025, REQ-026 |
| US-010 | Extract waveform peaks | REQ-027 |
| US-011 | Clamp selection and format timecodes | REQ-028, REQ-029 |
| US-012 | Trim and export lossless WAV | REQ-030 |
| US-013 | Drive everything from the CLI | REQ-031 |
| US-014 | Verify quality, privacy, and packaging | REQ-001, REQ-002, REQ-003, REQ-032, REQ-033, REQ-034, REQ-035, REQ-036 |

## Stories

### US-001 — Generate deterministic core noise
**Maps to:** REQ-004, REQ-005

**As an** audio/ML engineer **I want** white, pink, and brown noise with reproducible seeds **so that** test fixtures and masking beds are repeatable.

**Acceptance criteria:**
- [ ] Given `rng_mode="seeded"` and seed 42, when white/pink/brown are rendered twice, then both sample sequences are identical.
- [ ] Given default `rng_mode`, when white noise is rendered, then it uses the crypto source and samples lie in `[-1.0, 1.0]`.
- [ ] Given 48 kHz default or any rate in 16000–96000, when noise renders, then sample rate is respected and pink/brown octave-band slopes hit `-3 dB/oct` and `-6 dB/oct` within ±1.5 dB over 100 Hz–10 kHz.
- [ ] Given a seeded voice, when `render_block(frames)` is called repeatedly, then output equals one continuous render of the same total frames (stateful streaming).

**Notes / edge cases:** Out-of-range sample rates raise `ValueError`.

### US-002 — Shape environmental voices
**Maps to:** REQ-006, REQ-007, REQ-008, REQ-009

**As a** focus-app builder **I want** rain, ocean, wind, and fan voices **so that** I can offer realistic soundscapes without sample assets.

**Acceptance criteria:**
- [ ] Given each voice, when rendered for several blocks, then output stays finite and within nominal full scale before mixing.
- [ ] Given rain, then pink noise is high-shelf boosted and the envelope jitters slowly.
- [ ] Given ocean, then a low-passed brown signal is modulated by an asymmetric swell with period 8–11 s.
- [ ] Given wind, then a resonant band-pass center moves smoothly between ~180 Hz and ~900 Hz with a slow gain envelope.
- [ ] Given fan/HVAC, then a low-passed brown/pink blend (~200–260 Hz) carries steady rumble and optional low-frequency hum.
- [ ] Given identical seed and config, when any voice renders twice, then output matches exactly.

### US-003 — Blend and limit a live mix
**Maps to:** REQ-010, REQ-011, REQ-012, REQ-013

**As a** developer **I want** smooth live gain changes and a safe ceiling **so that** slider moves never click and loud mixes never clip.

**Acceptance criteria:**
- [ ] Given a mixer with seven voice gains and `master_volume`, when gains are changed, then the next block interpolates linearly over the 20 ms smoothing window with no step discontinuity.
- [ ] Given `sum(voice_gains) <= 1.0`, when mixing, then the soft-knee limiter is not engaged.
- [ ] Given `all_max` (sum 7.0), when mixing, then output satisfies `abs(y) < 1.0`, stays finite, and the soft-knee curve is linear at `abs(x) <= 0.8` with `sign(x) * (0.8 + 0.2 * tanh((abs(x) - 0.8) / 0.2))` above.
- [ ] Given `master_volume > 0.75`, when the mixer is created, then a non-blocking warning appears in API metadata and the CLI prints it at startup.
- [ ] Given `master_volume = 0.0`, when rendering, then output is all zeros.

### US-004 — Use presets and persist mixes
**Maps to:** REQ-014, REQ-015

**As an** automation user **I want** built-in presets and local mix persistence **so that** I can reuse my preferred blend across sessions.

**Acceptance criteria:**
- [ ] Given `PRESETS`, then `classic_pink`, `rainy_focus`, `ocean_sleep`, `windy_study`, `office_shield`, and `all_max` exist with the specified gains and `master_volume` defaults.
- [ ] Given a mixer config, when `save_mix` runs with default path, then valid JSON is written to `~/.config/focusnoise/saved_mix.json`.
- [ ] Given a saved file, when `load_mix` reads it, then voice gains and master volume match the saved values.
- [ ] Given a saved file plus unrelated files in the config dir, when `clear_mix` runs, then only the saved mix file is deleted.
- [ ] Given a missing or malformed saved file, when `load_mix` runs, then it raises a typed error without deleting or overwriting anything.

### US-005 — Render offline WAV files
**Maps to:** REQ-016

**As a** TUI/desktop app builder **I want** offline WAV renders and seamless loops **so that** I can ship generated sound beds without bundled assets.

**Acceptance criteria:**
- [ ] Given a preset, duration, optional fade-out, and output path, when `render_wav` runs, then a 16-bit mono PCM WAV with an exact 44-byte RIFF header is written at the mixer sample rate.
- [ ] Given `render_loop_wav(path, duration_s, crossfade_s=0.5)`, then the loop seam is crossfaded so that no abrupt discontinuity occurs at the wrap point.
- [ ] Given duration and fade-out, then the last sample approaches 0.0 and samples stay finite with `abs(y) <= 1.0`.
- [ ] Given an unwritable output path, then a typed file/OS error propagates and no partial file is left claimed as valid.

### US-006 — Set a fade-out sleep timer
**Maps to:** REQ-017, REQ-018

**As a** user falling asleep **I want** playback to fade out and stop **so that** the audio ends cleanly without my intervention.

**Acceptance criteria:**
- [ ] Given preset durations 5m/15m/30m/60m/120m, `None`, or custom integer seconds >= 10, then the timer accepts valid values and rejects custom values < 10.
- [ ] Given a monotonic start time, when `remaining_seconds()` and `is_expired()` are queried, then results derive from the monotonic clock with no tick counter.
- [ ] Given duration `d`, when the fade starts, then the fade length is `min(60.0, d * 0.1)` seconds and the curve is `equal_power` or `linear`.
- [ ] Given the timer expires, then gain reaches 0.0 and the sink stop callback runs exactly once.
- [ ] Given a simulated 60 s stall or clock jump, then expiry follows wall/monotonic time, not missed ticks.

### US-007 — Run a drift-free pomodoro
**Maps to:** REQ-019, REQ-020, REQ-021, REQ-022

**As a** developer **I want** a pure, timestamp-based pomodoro state machine **so that** suspended laptops and throttled loops never drift my focus blocks.

**Acceptance criteria:**
- [ ] Given a focus phase, when `next_phase(state, config, now)` runs, then cycles `1..sessions_before_long-1` go to `short_break`; cycle `sessions_before_long` goes to `long_break`; then `focus` resumes and the cycle resets after a long break.
- [ ] Given Single Block (90/0/0), when focus completes, then zero-duration breaks are auto-skipped and a new focus phase starts at `now`.
- [ ] Given Classic, Deep, or Single Block presets, then durations and session counts match; custom positive durations are accepted.
- [ ] Given `focus_min <= 0`, negative/non-finite durations, or invalid session counts, when `PomodoroConfig` is built, then `ValueError` is raised.
- [ ] Given elapsed time `(now - started_at) + accumulated_elapsed_s`, then `remaining_seconds(state, now)` equals `max(0.0, phase_duration - elapsed)` and never goes negative.
- [ ] Given pause then resume, then accumulated elapsed is preserved and a paused state never reports expired.
- [ ] Given simulated clock jumps of +300 s and +3600 s, then transitions use `now` and introduce zero cumulative drift.

### US-008 — Hear chimes and expose status
**Maps to:** REQ-023, REQ-024

**As a** CLI user **I want** synthesized chimes and a compact status string **so that** I know when phases change without opening a GUI.

**Acceptance criteria:**
- [ ] Given `kind="focus_done"`, then `render_chime` returns a triple pulse at 880 Hz with short attack/release envelopes and finite samples.
- [ ] Given `kind="break_done"`, then it returns a double pulse at 587.33 Hz with short attack/release envelopes.
- [ ] Given an unsupported chime kind, then `ValueError` is raised.
- [ ] Given a state and `now`, then `format_status(state, now)` returns a compact string like `24:12 • Focus 2/4`.
- [ ] Given `on_phase_change` is set, then it fires once on each phase transition; when unset, no OS notification is requested.

### US-009 — Decode WAV and compressed audio
**Maps to:** REQ-025, REQ-026

**As a** user trimming recordings **I want** PCM WAV plus MP3/FLAC/OGG input **so that** I can feed common audio files into the trimmer.

**Acceptance criteria:**
- [ ] Given 8-bit, 16-bit, 24-bit, or 32-bit PCM WAV, when decoded, then channel 0 is extracted as mono samples with correct full-scale scaling.
- [ ] Given a stereo WAV, then only channel 0 is used.
- [ ] Given MP3, FLAC, or OGG (Vorbis/Opus), when decoded, then samples are returned via `soundfile`.
- [ ] Given M4A/AAC, then decoding raises `UnsupportedFormatError` stating M4A is out of scope.
- [ ] Given a 0-byte, truncated, or unrecognized file, then `UnsupportedFormatError` is raised with no partial data returned.

### US-010 — Extract waveform peaks
**Maps to:** REQ-027

**As a** UI builder **I want** amplitude peaks per bucket **so that** I can draw a waveform quickly.

**Acceptance criteria:**
- [ ] Given decoded audio or a file path and `num_peaks=600`, then `compute_peaks` returns 600 values in `[0.0, 1.0]`, each the maximum absolute amplitude in its bucket.
- [ ] Given empty audio, then `[]` is returned.
- [ ] Given audio shorter than `num_peaks` samples, then the result has one bucket per sample with no zero padding.
- [ ] Given an all-zero signal, then every bucket is 0.0; given a known impulse, then the bucket containing it peaks at that normalized amplitude.

### US-011 — Clamp selection and format timecodes
**Maps to:** REQ-028, REQ-029

**As a** user dragging trim handles **I want** selection bounds always valid **so that** exported trims never invert or collapse below 10 ms.

**Acceptance criteria:**
- [ ] Given `duration_ms` non-finite or `< min_duration_ms`, then `InvalidSelectionError` is raised.
- [ ] Given valid duration and out-of-range endpoints, then both clamp to `[0, duration_ms]`.
- [ ] Given `end_ms < start_ms`, then endpoints swap before span checks.
- [ ] Given a span shorter than `min_duration_ms`, then the span expands right if it fits, else left, and the result satisfies `0 <= start < end <= duration` with span `>= min_duration_ms`.
- [ ] Given a value, then timecode formats as `MM:SS.cc` below one hour and `HH:MM:SS.cc` at or above one hour, truncated/rounded consistently to centiseconds.

### US-012 — Trim and export lossless WAV
**Maps to:** REQ-030

**As an** audio engineer **I want** trimmed 16-bit mono WAV output **so that** slices are lossless for 16-bit sources and deterministic for others.

**Acceptance criteria:**
- [ ] Given a 16-bit mono PCM WAV and millisecond range, when `trim_wav` exports, then output payload bytes equal the matching source PCM bytes exactly and the header is a 44-byte RIFF/WAVE header.
- [ ] Given 8-bit, 24-bit, or 32-bit sources, then samples convert deterministically to 16-bit signed little-endian mono.
- [ ] Given a stereo source, then channel 0 is sliced and exported mono.
- [ ] Given `export_wav(pcm_samples, sample_rate, output_path)`, then it writes the same 16-bit mono 44-byte-header WAV without re-encoding loss.
- [ ] Given an invalid range or unsupported input format, then `InvalidSelectionError` or `UnsupportedFormatError` is raised, respectively, and no invalid output file is left behind.

### US-013 — Drive everything from the CLI
**Maps to:** REQ-031

**As a** terminal user **I want** a `focusnoise` CLI **so that** I can use all features without writing Python.

**Acceptance criteria:**
- [ ] Given `focusnoise play --preset office_shield --volume 0.4 --sleep 30m`, then the mix plays through `sounddevice` and fades out at expiry; `--saved` loads the saved mix instead of a preset.
- [ ] Given `focusnoise render --preset rainy_focus --duration 60 --out rain.wav`, then a 60 s WAV is written; `--saved` is accepted.
- [ ] Given `mix save --preset`, or `--gain voice=value` pairs with optional `--master`, then JSON is saved; `mix restore` prints the saved mix JSON; `mix clear` deletes the file.
- [ ] Given `focusnoise pomodoro --work 25 --break 5 --long 15 --chime`, then a pomodoro session runs with chimes on phase changes.
- [ ] Given `focusnoise trim input.wav out.wav --start 1.25 --end 8.50`, then seconds convert to milliseconds and the trimmed WAV is written.
- [ ] Given `focusnoise peaks input.wav --buckets 600 --json`, then a JSON object containing the peaks array is printed.
- [ ] Given invalid arguments, then the CLI exits nonzero with a clear error message and no traceback spam.
- [ ] Given `--volume` above 0.75, then the safe-listening warning is printed at startup.

### US-014 — Verify quality, privacy, and packaging
**Maps to:** REQ-001, REQ-002, REQ-003, REQ-032, REQ-033, REQ-034, REQ-035, REQ-036

**As a** maintainer **I want** automated quality gates **so that** releases stay accurate, offline, reproducible, and installable.

**Acceptance criteria:**
- [ ] Given the test suite, then spectral accuracy, seeded determinism, timer clock-stall accuracy, trimmer edge cases, and headless playback with `NullAudioSink` pass.
- [ ] Given a 7-voice 1024-frame block at 48 kHz, then the benchmark records pure-Python <= 10 ms on the dev reference machine and NumPy < 0.5 ms; CI reports it informationally.
- [ ] Given any rendered audio, then no NaN/Inf appears and `abs(y) <= 1.0`; WAV outputs have exact 44-byte headers and byte-exact 16-bit mono trim parity.
- [ ] Given the package source, then an AST/import guard finds zero socket/HTTP/network imports or calls.
- [ ] Given `import focusnoise` in a headless environment with no audio device, then it succeeds; `sounddevice` is imported only when a live playback sink is opened.
- [ ] Given CI, then the wheel installs and imports on Python 3.11–3.14 on Linux, macOS, and Windows, and the package reports MIT license and version 1.0.0.
- [ ] Given package metadata, then `numpy`, `sounddevice`, and `soundfile` are required dependencies and `pytest` is dev-only.
