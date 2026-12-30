# User Flows

## FLOW-001 — Render or play a focus mix
**Trigger:** User picks a preset or saved mix and asks to render offline or play live.
**Maps to:** REQ-011, REQ-013, REQ-014, REQ-016, REQ-017, REQ-018

**Steps:**
1. User selects a preset name, or loads the saved mix with `--saved`, and optionally adjusts voice gains and master volume.
2. `NoiseMixer` loads `MixConfig`, validates ranges, and surfaces a safe-listening warning when `master_volume > 0.75`.
3. Offline path: `render_wav` renders `duration_s` with fade-out, or `render_loop_wav` renders with a 0.5 s seam crossfade, then writes 16-bit mono WAV.
4. Live path: the mixer streams `render_block(frames)` into the `sounddevice` sink; gain changes ramp over 20 ms; soft-knee limiting engages when `sum(voice_gains) > 1.0`.
5. If a sleep timer is set, its monotonic anchor starts with playback; near expiry the fade-out curve brings gain to 0.0 and stops the sink.

**Error / edge paths:**
- Unknown preset or invalid gain value: reject with a clear error before writing output or opening the sink.
- No audio device: live play fails with a clear error; offline render still works.
- `master_volume = 0.0`: valid, output silence.
- Unwritable output path: error reported; no partial file claimed as valid.

**States:** idle -> mixing -> fading (sleep timer) -> stopped.

## FLOW-002 — Save, restore, or clear a mix
**Trigger:** User runs `mix save`, `mix restore`, or `mix clear`, or calls the library helpers.
**Maps to:** REQ-014, REQ-015, REQ-031

**Steps:**
1. Save: user supplies a preset or explicit `voice=value` gains and optional `--master`; library validates values and writes JSON to the target path (default `~/.config/focusnoise/saved_mix.json`), creating parent directories.
2. Restore: `load_mix` reads the JSON, validates schema and ranges, and returns a `MixConfig`; the CLI prints the saved mix as JSON.
3. Clear: `clear_mix` deletes only the saved mix file at the chosen path.

**Error / edge paths:**
- Missing saved file on restore: typed error; nothing created.
- Malformed JSON or out-of-range values: typed error; existing file left untouched.
- `clear_mix` with no saved file: succeeds idempotently; unrelated files in the config directory stay untouched.
- Custom path: used for all three operations; default path is never touched.

**States:** none saved -> saved -> missing (after clear).

## FLOW-003 — Run a Pomodoro cycle
**Trigger:** User starts a pomodoro from the CLI or constructs `PomodoroState.start(config, now)`.
**Maps to:** REQ-019, REQ-020, REQ-021, REQ-022, REQ-023, REQ-024

**Steps:**
1. Config is built from Classic (25/5/15, 4 sessions), Deep (52/17/25), Single Block (90/0/0), or custom durations; validation raises `ValueError` on non-positive focus or invalid values.
2. Focus phase starts with `started_at = now`; remaining time is computed from monotonic elapsed time, not ticks.
3. On focus completion, `next_phase(state, config, now)` returns `short_break`, or `long_break` on cycle `sessions_before_long`; break completion returns `focus` and resets the cycle after a long break.
4. Zero-duration phases (Single Block breaks) are skipped inside `next_phase`.
5. On each transition, optional `on_phase_change` callback fires and the caller may play `render_chime("focus_done")` or `render_chime("break_done")`; status titles use `format_status(state, now)`.

**Error / edge paths:**
- Clock stalls or jumps (+300 s, +3600 s): remaining time and expiry stay correct; zero cumulative drift.
- Pause while running: elapsed time is accumulated; paused state never reports expired; resume continues from the same remaining time.
- `on_phase_change = None`: no callback and no OS notification permission request.
- Chimes cannot play (no audio device): timer state stays valid; caller handles the playback error.

**States:** focus running/paused -> short_break running/paused -> focus running/paused -> long_break running/paused -> focus running/paused (cycle reset).

## FLOW-004 — Inspect waveform and trim audio
**Trigger:** User loads an audio file to view peaks and export a trimmed clip.
**Maps to:** REQ-025, REQ-026, REQ-027, REQ-028, REQ-029, REQ-030, REQ-034

**Steps:**
1. `decode` reads PCM WAV (8/16/24/32-bit) or, via `soundfile`, MP3/FLAC/OGG; channel 0 becomes mono samples; unsupported input raises `UnsupportedFormatError`.
2. `compute_peaks(source, num_peaks=600)` returns max-absolute-amplitude buckets normalized to `[0.0, 1.0]`; the CLI prints a JSON object when `--json` is set.
3. User supplies `start_ms`/`end_ms`; `clamp_selection` raises `InvalidSelectionError` if duration is non-finite or `< min_duration_ms`, otherwise clamps, swaps inverted ranges, and expands spans under 10 ms.
4. UI or CLI formats endpoints as `MM:SS.cc` or `HH:MM:SS.cc`.
5. `trim_wav` (or `export_wav`) converts clamped milliseconds to sample indices and writes a 44-byte RIFF, 16-bit signed LE mono WAV. Payload bytes match the source exactly for 16-bit mono PCM; other depths convert deterministically; stereo uses channel 0.

**Error / edge paths:**
- Empty audio: peaks return `[]`; trim raises `InvalidSelectionError`.
- Audio shorter than `num_peaks` samples: one bucket per sample, no zero padding.
- `end < start`: endpoints swap before other checks.
- Duration `< 10 ms`: selection rejected; no output file written.
- 0-byte, truncated, or M4A input: `UnsupportedFormatError`; no output file written.
- 32-bit float WAV submitted to the stdlib decoder: `UnsupportedFormatError`, since the stdlib path is PCM integer only.

**States:** decoded -> peaks computed -> selection valid -> exported.
