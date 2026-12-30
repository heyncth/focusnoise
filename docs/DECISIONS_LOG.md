# Decisions Log — focusnoise

## D-001 — Runtime dependencies required; lazy sounddevice
- **Date:** 2026-12-30
- **Decision:** `numpy`, `sounddevice`, and `soundfile` are required runtime dependencies (option A, no stdlib-only core limit). `sounddevice` is lazy-imported so headless import and tests need no audio device.
- **Status:** active
- **Alternatives:** stdlib-only core with optional extras tiers; delayed packaging of sounddevice.
- **Reason:** Audio synthesis, playback, and compressed decode are core product features; required deps simplify install and keep one supported path.
- **Trade-offs:** Heavier base install; contributors without audio hardware still install sounddevice (harmless because lazy).
- **Constraints:** Must work headless in CI; Python >=3.11.
- **Evidence:** `docs/TECH_STACK.md`, `docs/TDD.md` (REQ-003)
- **Approved by:** user (round 1)

## D-002 — Drop M4A/AAC decoding from v1.0
- **Date:** 2026-12-30
- **Decision:** v1.0 decode supports PCM WAV, MP3, FLAC, and OGG (Vorbis/Opus). M4A/AAC raises `UnsupportedFormatError` with an out-of-scope message.
- **Status:** active
- **Alternatives:** add ffmpeg or audioread dependency for AAC; retain M4A in PRD text without an implementation path.
- **Reason:** soundfile/libsndfile does not decode M4A/AAC; verified before spec lock.
- **Trade-offs:** Users with M4A libraries must transcode first; one common format excluded.
- **Constraints:** Keep install lightweight, licensing simple, no external binaries.
- **Evidence:** `docs/PRD.md` (REQ-026, Non-Goals/Out of Scope), commit `761407e`
- **Approved by:** user (round 1)

## D-003 — Byte-exact trim only for 16-bit mono sources
- **Date:** 2026-12-30
- **Decision:** `trim_wav` preserves payload bytes exactly only when the source is 16-bit mono PCM. 8/24/32-bit PCM converts deterministically to 16-bit; stereo extracts channel 0.
- **Status:** active
- **Alternatives:** restrict trimmer to 16-bit input only; convert all depths through float samples and re-quantize.
- **Reason:** 16-bit mono is the high-value lossless case; other depths need decoding per PRD, and re-encoding floats would break byte parity.
- **Trade-offs:** Higher-depth and stereo sources are not bit-preserved beyond channel 0; documented limits.
- **Constraints:** Output format fixed at 16-bit signed LE mono, 44-byte RIFF.
- **Evidence:** `docs/TDD.md` (REQ-025, REQ-030, REQ-034)
- **Approved by:** user (round 1)

## D-004 — Public API surface resolutions
- **Date:** 2026-12-30
- **Decision:** `next_phase(state, config, now)` takes required `now`; `trim_wav` is high-level and `export_wav` low-level; top-level `remaining_seconds`; `compute_peaks` accepts path or decoded audio; `render_chime(kind="focus_done"|"break_done", sample_rate=48000)`; both `render_wav` and `render_loop_wav` public.
- **Status:** active
- **Alternatives:** implicit clock reads; single ambiguous trimmer entry point; rendering only via mixer methods.
- **Reason:** Pure transitions are testable and drift-free; explicit `now` and split trim functions match testability and caller needs.
- **Trade-offs:** More public names and explicit time arguments for callers.
- **Constraints:** Must match the PRD CLI/library boundaries.
- **Evidence:** `docs/TDD.md` (Public API contracts)
- **Approved by:** user (round 1)

## D-005 — Selection clamping semantics
- **Date:** 2026-12-30
- **Decision:** `clamp_selection` raises `InvalidSelectionError` only when duration is non-finite or `< min_duration_ms`. Otherwise it clamps ends to `[0, duration]`, swaps inverted endpoints, and expands a too-short span right if it fits, else left.
- **Status:** active
- **Alternatives:** raise on every out-of-range endpoint; snap to a presumed active slider edge (ambiguous for API callers).
- **Reason:** Gives one deterministic valid selection for UI/caller use while rejecting impossible durations.
- **Trade-offs:** Invalid user input can be silently normalized; callers wanting strict errors must validate themselves.
- **Constraints:** Must always return `0 <= start < end <= duration` with span >= `min_duration_ms`.
- **Evidence:** `docs/TDD.md` (REQ-028), `docs/TESTING.md`
- **Approved by:** user (round 1)

## D-006 — Zero-duration pomodoro phases auto-skipped
- **Date:** 2026-12-30
- **Decision:** During `next_phase`, any resulting phase with duration <= 0 is immediately transitioned again. `PomodoroConfig` forbids `focus_min <= 0`; break durations may be 0. Single Block (90/0/0) advances straight to a fresh focus phase.
- **Status:** active
- **Alternatives:** allow zero-length breaks and require callers to call `next_phase` twice; allow zero focus (causes an infinite skip loop).
- **Reason:** Prevents visible zero-length phases and keeps transition pure and terminating.
- **Trade-offs:** Callers do not observe the skipped break (no chime/callback for it); documented.
- **Constraints:** Focus always positive; sessions count integer >= 1.
- **Evidence:** `docs/TDD.md` (REQ-019, REQ-022)
- **Approved by:** user (round 1)

## D-007 — Limiter placement and soft-knee curve
- **Date:** 2026-12-30
- **Decision:** Voices clamp to `[-1, 1]`; mixer applies soft-knee ceiling only when smoothed gain sum > 1.0, before master volume. Curve is linear up to 0.8, then `sign(x) * (0.8 + 0.2 * tanh((|x| - 0.8) / 0.2))`. Guarantees `|y| <= 1.0` (strictly below 1 after master <= 1).
- **Status:** active
- **Alternatives:** always-on tanh saturation bus (colors quiet mixes); hard clip (harsh distortion).
- **Reason:** Preserves transparent low-level mixes and bounds summed voices without hard clipping; master cannot amplify beyond full scale.
- **Trade-offs:** Extra branch/state in render path; knee behavior only audited when sum exceeds 1.
- **Constraints:** Gain changes ramp linearly over 20 ms in the render path; master also ramps.
- **Evidence:** `docs/TDD.md` (REQ-012, REQ-034), `docs/PRD.md` (REQ-012)
- **Approved by:** user (round 1)

## D-008 — Python floor and CI matrix
- **Date:** 2026-12-30
- **Decision:** Support Python >=3.11, test 3.11–3.14 on Linux/macOS/Windows in GitHub Actions, MIT license.
- **Status:** active
- **Alternatives:** Python 3.10 support (EOL 2026-10-01); fewer OSes; local-only CI.
- **Reason:** Modern typing; avoids supporting an EOL runtime; matrix matches PRD packaging claim.
- **Trade-offs:** Three-OS, four-version CI cost; must confirm dependency wheels for 3.14.
- **Constraints:** Exact dependency floors set at bootstrap from releases with wheels on all matrix targets.
- **Evidence:** `docs/TECH_STACK.md`, `docs/TDD.md` (REQ-002, REQ-036)
- **Approved by:** user (round 1)

## D-009 — Performance targets and backend strategy
- **Date:** 2026-12-30
- **Decision:** Mixing 7 voices for a 1024-frame block at 48 kHz must take `<= 10 ms` in pure Python and `< 0.5 ms` in NumPy on the reference machine. CI benchmark is informational. No scipy dependency added silently.
- **Status:** active
- **Alternatives:** scipy.signal from day one (extra dependency); only one backend; no numeric target.
- **Reason:** Pure Python provides a deterministic reference for goldens; NumPy targets real-time headroom. Benchmark is reported inventory-style.
- **Trade-offs:** Recursive filters in NumPy may miss the target; if missed, a change request is required before altering threshold or adding scipy.
- **Constraints:** Must keep contract identical across backends; CI cannot fail on machine-speed variance.
- **Evidence:** `docs/TDD.md` (REQ-033, Risks), `docs/TESTING.md`
- **Approved by:** user (round 1)

## D-010 — Atomic local file writes
- **Date:** 2026-12-30
- **Decision:** Mix JSON and WAV exports write to a temp file in the target directory then `os.replace`; failures clean up temp files. `clear_mix` deletes only the exact saved-mix path.
- **Status:** active
- **Alternatives:** direct writes (partial/corrupt files on failure); deleting config directory.
- **Reason:** Prevents partially written configs or corrupted audio output; limits data loss.
- **Trade-offs:** Small temp-file overhead and need for same-directory write permission.
- **Constraints:** Must preserve no-partial-output guarantee on invalid input and I/O failure.
- **Evidence:** `docs/TDD.md` (Persistence, trimmer, Failure modes), `docs/TESTING.md`
- **Approved by:** user (round 1)

## D-011 — Optional compiled helper for crypto NumPy mixing
- **Date:** 2026-12-30
- **Decision:** Use an optional C extension (`focusnoise._native`, source `src/focusnoise/_native.c`, built via `setup.py` when a compiler is available) for `backend="numpy"` in `rng_mode="crypto"`. Seeded and pure-Python paths remain unchanged. If the helper is unavailable or voice objects are replaced, fall back to the NumPy path. Performance targets in D-009/REQ-033 stay unchanged.
- **Status:** active
- **Alternatives:** scipy.signal dependency (prototype ~1.85 ms/block, not used); relax the `<0.5 ms` target (rejected); pure NumPy (measured ~8.5 ms/block, missed target).
- **Reason:** User approved a change request after NumPy missed the target; compiled path measured ~0.216 ms/block in the benchmark.
- **Trade-offs:** Target needs a compiler at build time; without one the package still installs and falls back to slower NumPy. Wheels become platform-specific when the extension builds.
- **Constraints:** Identical public contract and bounded output; optional extension only; no new runtime dependency; no audio assets or online access.
- **Evidence:** `docs/TECH_STACK.md`, `docs/TDD.md`, `docs/TESTING.md`, `tests/test_mixer_native.py`, `benchmarks/test_bench_mixer.py`
- **Approved by:** user (round 1)
