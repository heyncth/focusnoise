# Testing Plan — focusnoise

## Strategy

- **Unit (pytest):** most coverage. DSP voices/filters/limiter, mixer smoothing and presets, clock-injected timers, pure pomodoro transitions, chime synthesis, decode/peaks/selection/export math, persistence. Deterministic and headless: no audio device, no network, no reliance on wall time.
- **Integration:** `play_to_sink` with `NullAudioSink` and a `NoiseMixer`; storage round-trip through real temp files; CLI subprocess tests on real temp WAV/JSON paths; AST guard over package source; packaged build import check.
- **End-to-end / platform:** GitHub Actions matrix installs the built wheel and imports `focusnoise` on Python 3.11–3.14 across Linux, macOS, Windows. No hardware playback is required in CI.
- **Test layout:** `tests/test_dsp_*.py`, `tests/test_mixer_*.py` (including `tests/test_mixer_native.py` for the optional native path and fallback), `tests/test_timers_*.py`, `tests/test_trimmer_*.py`, `tests/test_player.py`, `tests/test_cli.py`, `tests/test_privacy.py`, `tests/test_packaging.py`, plus `benchmarks/test_bench_mixer.py` (informational, marked `benchmark`).
- **Shared fixtures (`tests/conftest.py`):** deterministic 16-bit/24-bit/8-bit/32-bit mono/stereo WAV builders, seeded `NoiseMixer` factory, fake clock class, temp-directory paths. All tests use `tmp_path`; none write to the user home directory.

Command for the full suite: `pytest -q`. Benchmarks: `pytest -s benchmarks/`. Single area: `pytest tests/<file>`.

## Critical coverage

### Noise generators and determinism
**Linked:** REQ-004, REQ-005, REQ-010
**Cases:**
- White samples are finite and within `[-1.0, 1.0]` over 1 s at 48 kHz.
- Seeded white noise with identical seed and fresh instances yields identical blocks; different seeds differ.
- Crypto mode yields different output across fresh instances (statistical check, not exact).
- Seeded per-voice streams are distinct within one mixer (no shared RNG state).
- Sample rates 16000, 44100, 48000, 96000 instantiate and render finite blocks; invalid rates raise `ValueError`.
- `render_block` returns exactly `frames` floats; `frames <= 0` raises `ValueError`.
- Seeded Python and NumPy backends each satisfy the block contract; Python backend goldens are stable.

**Layer:** unit  
**Command:** `pytest tests/test_dsp_noise.py tests/test_dsp_voices.py`

### Spectral slope accuracy
**Linked:** REQ-005, REQ-032
**Cases:**
- Seeded pink noise, averaged over enough samples (>= 30 s at 48 kHz), octave-band power fits `-3 dB/oct`; each octave slope `100 Hz–10 kHz` within ±1.5 dB of `-3.0 dB/oct`. Implemented with a NumPy FFT and octave-band integration inside the test.
- Seeded brown noise meets `-6 dB/oct ± 1.5 dB` over the same bands.
- Pink/brown outputs stay finite after 60 s of streaming, and bounded by the voice clamp.
- Filter state remains stable at 16 kHz and 96 kHz (no NaN/Inf, no runaway after 10^5 samples).

**Layer:** unit  
**Command:** `pytest tests/test_dsp_spectral.py`

### Pitch/signature accuracy for shaped voices
**Linked:** REQ-006, REQ-007, REQ-008, REQ-009
**Cases:**
- Rain: high-frequency energy above 4 kHz exceeds pink alone; finite, bounded, deterministic when seeded.
- Ocean: swell envelope exhibits a slow modulation near 8–11 s; low-frequency dominance after 500 Hz low-pass; asymmetric rise/fall present in envelope measurements.
- Wind: spectral centroid wanders between ~180 Hz and ~900 Hz over 20 s; output bounded.
- Fan/HVAC: energy concentrated below ~260 Hz; 60 Hz hum component detectable in seeded spectrum; bounded.
- Voice wrapper signature tests may be skipped if implementation exposes voices only through `NoiseMixer`; mixer-level measurements cover the same claims.

**Layer:** unit  
**Command:** `pytest tests/test_dsp_voices.py`

### Mixer gains, smoothing, limiter, warnings
**Linked:** REQ-011, REQ-012, REQ-013, REQ-034
**Cases:**
- Invalid voice name, gain `< 0`, gain `> 1`, NaN/Inf gain, and float `master_volume` outside `0..1` raise `ValueError`.
- Gain change 0.0 -> 1.0 does not jump: output over the first 20 ms rises linearly; after 20 ms full gain applies. (Use a DC or known synthetic voice stub or max-amplitude measurement.)
- Same 20 ms ramp for `master_volume`.
- With `sum(voice_gains) <= 1.0` (e.g. all 0.1), limiter path is linear: output equals summed scaled voices (no knee applied).
- With `sum(voice_gains) > 1.0` (all 1.0), output is finite, bounded, and strictly `abs(y) < 1.0` for an input hitting ±1 each voice.
- Soft-knee transfer matches `0.8 + 0.2 * tanh((abs(x) - 0.8) / 0.2)` with sign preserved for sample magnitudes 0.7, 0.8, 0.81, 1.0, 7.0.
- `master_volume = 0.0` yields all-zero blocks regardless of voice gains.
- `warnings` is empty at `master_volume <= 0.75` and non-empty above; warning updates after `set_master_volume`; `volume_warning` boundary at exactly 0.75 returns `None`.
- `render_wav` output header is exactly 44 bytes, fields as specified, data length matches frames; `fade_out_s` end samples approach 0; invalid duration/fade raise `ValueError`.

**Layer:** unit  
**Command:** `pytest tests/test_mixer_engine.py tests/test_mixer_limiter.py`

### Presets and mix persistence
**Linked:** REQ-014, REQ-015
**Cases:**
- Every preset in the PRD list exists with exact voice gains and `master_volume == 0.40`; `all_max` sets all 7 voices to 1.0.
- `MixConfig` accepts partial maps filled with 0.0; rejects unknown voice names and out-of-range values.
- `save_mix` with custom `path` creates parent dirs, returns path, writes version-1 JSON containing all 7 voice keys.
- `load_mix(save_mix(cfg))` round-trips exactly; default path is `~/.config/focusnoise/saved_mix.json` computed at call time (monkeypatch `HOME`/`USERPROFILE` via `Path.home` patch).
- Missing file raises `FileNotFoundError`; malformed JSON, wrong version, missing/unknown voice, out-of-range value, non-numeric value all raise `ValueError` and leave the file bytes untouched.
- `clear_mix` deletes the exact saved file, is idempotent when absent, and leaves sibling files in the same directory intact.
- Save failure path (simulated replace error) leaves no leftover temp file.

**Layer:** unit / integration (real temp files)  
**Command:** `pytest tests/test_mixer_presets.py tests/test_mixer_storage.py`

### Loop seam crossfade
**Linked:** REQ-016
**Cases:**
- Output frame count equals `round(duration_s * sample_rate)`; `crossfade_s=0` writes first `L` frames unchanged.
- With `crossfade_s > 0`, output equals the equal-power blend formula sample-for-sample (checked via deterministic seeded renderer / exposed helper).
- Seam continuity: boundary between last and first output samples does not exceed max internal adjacent-sample jump by more than a small factor for in-window samples; no click at sample 0.
- `crossfade_s >= duration_s`, negative, NaN, or non-finite durations raise `ValueError`.
- Header is 44-byte RIFF, 16-bit mono PCM, 48 kHz.

**Layer:** unit  
**Command:** `pytest tests/test_mixer_loop.py`

### Sleep timer and fade
**Linked:** REQ-017, REQ-018
**Cases:**
- Allowed presets 300/900/1800/3600/7200, `None`, and integer custom `>= 10` accepted; 9, 10.5, negative, bool, NaN, Inf raise `ValueError`.
- Fake clock: `remaining_seconds` and `is_expired` before `start()`, at start, mid-way, at expiry, and after expiry; no drift over 10,000 clock advances.
- Fade defaults: `min(60.0, duration * 0.1)`; explicit `fade_s`; `fade_s == 0` jump at expiry; `fade_s > duration` raises `ValueError`.
- Equal-power gain follows `cos(t * pi / 2)`, linear follows `1 - t`, both hit 1.0 before fade window and 0.0 at/after expiry; gain is monotonic non-increasing.
- Wrap in a 60 s simulated process stall (clock jumps past expiry): `is_expired()` becomes true and `fade_gain()` returns 0.0 immediately without drift.
- `play_to_sink` with a fake sink and fake clock stops writing at expiry, calls `sink.stop()` exactly once, and never writes after expiry; exception in sink still calls `stop()`.

**Layer:** unit  
**Command:** `pytest tests/test_timers_sleep.py tests/test_player.py`

### Pomodoro state machine
**Linked:** REQ-019, REQ-020, REQ-021, REQ-022, REQ-024
**Cases:**
- Config validation: valid defaults/presets; rejects `focus_min <= 0`, negative breaks, NaN/Inf, zero/non-int/bool `sessions_before_long`.
- Presets: classic 25/5/15/4, deep 52/17/25/4, single_block 90/0/0/1.
- Full cycle: 4 focus/short-break pairs then long break, then cycle resets to 1; total transitions and cycle labels verified across 20+ phases, including wrap-around.
- `next_phase` returns state unchanged while not expired and while paused.
- Zero-duration breaks (single_block) are skipped automatically; result is a fresh focus phase at `started_at=now`, cycle reset as per long-break rule.
- `pause()` freezes `remaining_seconds` while the clock advances; `resume()` continues from accumulated elapsed with no lost or double-counted time; paused never expires; repeated pause/resume are no-ops.
- `remaining_seconds` clamps at 0 and never negative; clock jump behavior deterministic.
- `format_status` examples: `24:12 • Focus 2/4`, `05:00 • Short break`, `15:00 • Long break`; uses ceil seconds; `>= 1 h` format uses `HH:MM:SS`; separator is ` • `.
- Function purity: same inputs produce equal outputs; inputs are frozen dataclasses and not mutated.

**Layer:** unit  
**Command:** `pytest tests/test_timers_pomodoro.py`

### Chimes
**Linked:** REQ-023
**Cases:**
- `focus_done` length and pulse count: 3 pulses at 880 Hz; `break_done`: 2 pulses at 587.33 Hz; silence gaps of 0.08 s between/after pulses.
- Peak amplitude 0.5 ± 1e-6; 5 ms attack and 20 ms release envelope present (first/last pulse samples near zero).
- Unknown kind or bad sample rate raises `ValueError`.
- Output finite, deterministic, waveform fits within `[-0.5, 0.5]`.

**Layer:** unit  
**Command:** `pytest tests/test_timers_chimes.py`

### Audio decode
**Linked:** REQ-025, REQ-026
**Cases:**
- 8-bit unsigned mono: `(v - 128) / 128.0`; 16-bit signed mono: `v / 32768.0`; 24-bit signed mono; 32-bit signed mono — each sample verified against hand-built WAV.
- Stereo 16-bit source extracts channel 0 and `pcm16_le` contains channel-0 bytes only.
- 16-bit `pcm16_le` equals the raw data chunk slice for mono inputs.
- Corrupt/truncated/empty files, wrong RIFF/WAVE magic, zero channels, zero sample rate, unsupported WAV format tags (including 32-bit float) raise `UnsupportedFormatError`.
- MP3/FLAC/OGG fixtures (generated with `soundfile` at test time) decode through the soundfile fallback. If the installed libsndfile lacks an encoder (e.g., MP3 write), the corresponding decode case skips with a reason; WAV fallback path is always tested.
- M4A/AAC input raises `UnsupportedFormatError` mentioning M4A (test uses a minimal invalid/unsupported header, not a real AAC fixture).
- Trimmer never leaves a partial output file on decode failure.

**Layer:** unit / integration (temp files)  
**Command:** `pytest tests/test_trimmer_decode.py`

### Peaks
**Linked:** REQ-027
**Cases:**
- Known impulse sample yields bucket max 1.0 at the correct bucket; all buckets stay within `[0.0, 1.0]`.
- Empty samples -> `[]`; file with zero audio frames -> `[]`.
- Fewer samples than `num_peaks` -> list length equals sample count, values equal `min(1.0, abs(sample))`, no zero padding.
- `num_peaks` invalid (0, negative, float, bool) raises `ValueError`.
- Accepts a file path, a `DecodedAudio`, and a plain float sample list with identical results for the same data.
- Bucket edges match `floor(i*n/num_peaks)` partitioning; every sample maps to exactly one bucket.

**Layer:** unit  
**Command:** `pytest tests/test_trimmer_peaks.py`

### Selection and timecodes
**Linked:** REQ-028, REQ-029
**Cases:**
- Normal in-range selection unchanged.
- Inverted range swaps to ascending.
- Out-of-bounds clamp to `[0, duration]`.
- Too-short span expands right when it fits; expands left when at the right boundary; exact spans untouched.
- Non-finite values or `duration_ms < min_duration_ms` raise `InvalidSelectionError`; bad `min_duration_ms` raises `ValueError`.
- Post-condition property check over randomized cases: `0 <= start < end <= duration` and `end - start >= min_duration_ms`.
- Timecodes: `0 -> 00:00.00`, `999 -> 00:00.99`, `59999 -> 00:59.99`, `60000 -> 01:00.00`, `3599999 -> 59:59.99`, `3600000 -> 01:00:00.00`; negative clamps to `00:00.00`; floats floor to centiseconds; NaN raises `ValueError`.

**Layer:** unit  
**Command:** `pytest tests/test_trimmer_selection.py`

### Trim and export integrity
**Linked:** REQ-030, REQ-034
**Cases:**
- 16-bit mono: `pcm16_le` slice in output is byte-identical to raw input payload at sample indices; full-file trim reproduces input audio bytes.
- 8/24/32-bit: output samples match deterministic conversion to int16; output header correct; stereo uses channel 0.
- Rounding boundaries: sample values whose scaled form ends in .5 match `int(round(...))` behavior; clipping at ±1.0 maps to ±32767 without overflow.
- Every output has exactly 44-byte header and `data_len = frames * 2`; `sample_rate` preserved; `byte_rate = sample_rate * 2`; `block_align = 2`; `bits = 16`; `audio_format = 1`; `channels = 1`.
- `export_wav` on empty samples produces a valid 0-frame WAV; non-finite sample raises `ValueError`.
- Invalid selection raises `InvalidSelectionError` and does not create/replace output; decode error raises `UnsupportedFormatError`, no temp files remain.
- Exact 10 ms selection boundary accepted; 1 ms short selection on a long file expands to 10 ms.

**Layer:** unit / integration (temp files)  
**Command:** `pytest tests/test_trimmer_export.py`

### CLI
**Linked:** REQ-031
**Cases (subprocess `python -m focusnoise` or installed console entry point):**
- `render --preset classic_pink --duration 1 --out file.wav` exits 0 and writes a valid WAV with expected frame count.
- `render --saved` uses saved mix; missing saved mix prints `error: ...` to stderr and exits 1 without traceback.
- `mix save --preset rainy_focus --gain rain=0.8 --master 0.85`, `mix restore` prints JSON containing updated gains and shows warning on save/render when master > 0.75; `mix clear` removes the file.
- `play` with an injected unavailable audio device (sounddevice missing/failure) prints clear `error: ...` and exits 1; no traceback.
- `trim in.wav out.wav --start 0.05 --end 0.10` writes correct 50 ms slice; bad selection or corrupt input exits 1 with `error:` prefix.
- `peaks in.wav --buckets 4 --json` prints a single JSON object with `{"peaks": [4 values]}`; without `--json` prints one value per line.
- `pomodoro --work 1 --break 0 --long 0` starts; sending Ctrl+C exits cleanly; `--chime` with no audio device reports error without traceback. (TTY timing kept short; unit tests cover state machine.)
- Invalid arguments exit code 2 (argparse); all domain failures exit 1.
- No command path emits a Python traceback for expected errors.

**Layer:** integration  
**Command:** `pytest tests/test_cli.py`

### Offline/privacy guard
**Linked:** REQ-001, REQ-035
**Cases:**
- AST walk over all `src/focusnoise/**/*.py` finds no import of `socket`, `http`, `urllib`, `requests`, `httpx`, `aiohttp`, `webbrowser`, or `ftplib`.
- Source scan finds no `urlopen`, `requests.`, `http://`, `https://` in production package code.
- Monkeypatched `socket.socket` that raises on construction is installed before exercising `NoiseMixer`, timers, trimmer, and storage; nothing triggers it.
- Source contains no bundled audio assets (only `.py` files plus packaging metadata).
- `import focusnoise` does not import `sounddevice` (check `sys.modules` in a fresh subprocess); `sounddevice` only imports when `SoundDeviceSink` is constructed.
- No code calls OS notification APIs (source grep for `plyer`, `notify-send`, `osascript`, `win10toast`, `notification` packages).

**Layer:** unit  
**Command:** `pytest tests/test_privacy.py`

### End-to-end headless flow
**Linked:** REQ-003, REQ-011, REQ-016, REQ-017
**Cases:**
- `NoiseMixer` + `NullAudioSink` + `SleepTimer(fake clock)` runs for simulated duration, writes blocks, fades to zero, stops once.
- Render 2 s loop WAV, decode it, compute 64 peaks: length 64, all finite in `[0, 1]`, no audio device needed.

**Layer:** integration  
**Command:** `pytest tests/test_e2e_headless.py`

### Performance benchmark (informational in CI)
**Linked:** REQ-033
**Cases:**
- Warm up 3 blocks then time 50 blocks of 7-voice `render_block(1024)` at 48 kHz for each backend; report ms/block.
- Always assert block length, finite values, and values in `[-1.0, 1.0]`; when `--strict` is requested locally, also assert the timing targets. CI records numbers without failing on the 0.5 ms/<10 ms targets. Targets printed for tracking.
- NumPy path (crypto mode may use the optional compiled `focusnoise._native` helper; falls back to NumPy when unavailable) expected `< 0.5 ms`/block; pure-Python expected `<= 10 ms`/block on the reference dev machine. A miss is raised as a risk/change request, not silently relaxed.

**Layer:** benchmark  
**Command:** `pytest -s benchmarks/test_bench_mixer.py`

### Packaging
**Linked:** REQ-002, REQ-036
**Cases:**
- `python -m build` produces sdist and wheel; wheel contains `focusnoise` package and console script entry point `focusnoise`.
- Fresh venv `pip install <wheel>` then `python -c "import focusnoise"` succeeds.
- CI matrix: OS Linux/macOS/Windows x Python 3.11/3.12/3.13/3.14; installs deps, runs `pytest -q` (excluding benchmark), builds wheel, imports it.
- `LICENSE` file is MIT and included in the wheel metadata; version is `1.0.0`.

**Layer:** e2e / CI  
**Command:** `python -m build`, `pytest tests/test_packaging.py` (local metadata checks); matrix runs on push/PR.

## Out of scope for tests

- Real audio hardware playback quality/latency and device hot-swap behavior; `sounddevice` is mocked or exercised only at the sink boundary. Hardware can only be verified manually.
- Auditory/perceptual listening tests for voice plausibility; spectral and envelope measurements are proxies.
- Real M4A/AAC files (unsupported by design) and real MP3/OGG decode when the local libsndfile build lacks those codecs (skipped with reason; CI should install a full libsndfile when available).
- GUI/terminal visualization and any TUI; not part of v1.0.
- Cross-platform path separator edge cases beyond CI's native OS runs; no emulated filesystem.
- Fuzzing or malicious multi-gigabyte inputs; large-file streaming trim is out of scope.
