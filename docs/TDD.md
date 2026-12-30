# Technical Design — focusnoise

## Architecture

```text
focusnoise/
├── __init__.py          # public exports only
├── dsp/
│   ├── noise.py         # White/Pink/Brown generators (seeded or crypto RNG)
│   ├── filters.py       # RBJ biquad: low-pass, band-pass, high-shelf; DC blocker
│   ├── voices.py        # Rain, Ocean, Wind, Fan/HVAC voice wrappers
│   └── limiter.py       # soft-knee ceiling + volume_warning()
├── mixer/
│   ├── engine.py        # NoiseMixer: 7 gains, smoothing, render_block/wav/loop
│   ├── presets.py       # PRESETS, MixConfig, VOICES
│   └── storage.py       # save_mix / load_mix / clear_mix, default path
├── timer/
│   ├── sleep.py         # SleepTimer with monotonic anchor + fade envelopes
│   ├── pomodoro.py      # PomodoroConfig, PomodoroState, next_phase, remaining_seconds,
│   │                    #   pause/resume, format_status, POMODORO_PRESETS
│   └── chimes.py        # render_chime(kind, sample_rate)
├── trimmer/
│   ├── decode.py        # PCM WAV reader + soundfile fallback, DecodedAudio
│   ├── peaks.py         # compute_peaks
│   ├── selection.py     # Selection, clamp_selection, format_timecode
│   └── export.py        # trim_wav, export_wav, 44-byte RIFF writer
├── player/
│   ├── base.py          # AudioSink protocol, play_to_sink
│   ├── sounddevice.py   # SoundDeviceSink (lazy sounddevice import)
│   └── null.py          # NullAudioSink for tests/benchmarks
├── _native.c            # optional compiled crypto-mode mixer helper
├── errors.py            # FocusNoiseError, UnsupportedFormatError, InvalidSelectionError
└── cli.py               # argparse entry point `focusnoise`
```

Flow inside one block:

```text
voice[i].render_block(frames) -> clamp to [-1,1]
      |                                  (7 voices)
      v
per sample: sum_g = sum(smoothed_gain_i)
            x = sum(smoothed_gain_i * voice_i)
            y = soft_knee(x) if sum_g > 1.0 else x
            out = y * smoothed_master * fade_gain
```

`backend="python"` (reference loops) and `backend="numpy"` (vectorized path) implement the same contract. `backend` defaults to `"numpy"`. Seeded output is deterministic within a backend; golden spectral tests run on `"python"`. When `backend="numpy"` and `rng_mode="crypto"`, `NoiseMixer` may use the optional compiled `focusnoise._native.NativeMixer` helper if it is available and its voice objects have not been replaced; otherwise it falls back to the NumPy path. Seeded mode always uses the deterministic reference voices.

## Public API contracts

All names below are exported from `focusnoise`. Types use Python 3.11 syntax.

### Noise and mixer

```python
VOICES = ("white", "pink", "brown", "rain", "ocean", "wind", "fan")

@dataclass(frozen=True)
class MixConfig:
    gains: Mapping[str, float] = ...   # partial maps filled with 0.0; unknown voice -> ValueError
    master_volume: float = 0.40        # finite, 0.0..1.0

PRESETS: dict[str, MixConfig]
# classic_pink: pink 0.40
# rainy_focus: rain 0.45, pink 0.20
# ocean_sleep: ocean 0.50, brown 0.20
# windy_study: wind 0.35, pink 0.25
# office_shield: pink 0.50, white 0.20
# all_max: all 7 voices 1.0
# every preset uses master_volume 0.40

class NoiseMixer:
    def __init__(self, sample_rate=48000, config: MixConfig | None = None,
                 rng_mode: str = "crypto", seed: int | None = None,
                 backend: str = "numpy") -> None: ...
    @property
    def warnings(self) -> list[str]: ...            # non-empty when master_volume > 0.75
    @property
    def master_volume(self) -> float: ...
    def set_voice(self, name: str, gain: float) -> None: ...   # ValueError on bad name/range
    def set_master_volume(self, gain: float) -> None: ...      # ramped like voice gains
    def render_block(self, frames: int) -> list[float]: ...    # length == frames, values finite
    def render_wav(self, path, duration_s: float, fade_out_s: float = 0.0) -> None: ...
    def render_loop_wav(self, path, duration_s: float, crossfade_s: float = 0.5) -> None: ...

def volume_warning(master_volume: float) -> str | None: ...
def save_mix(config: MixConfig, path=None) -> Path: ...
def load_mix(path=None) -> MixConfig: ...
def clear_mix(path=None) -> None: ...
```

Rules:
- `sample_rate` integer 16000–96000 (inclusive); default 48000. `ValueError` otherwise.
- `rng_mode` in `{"crypto", "seeded"}`. In seeded mode, `seed` is required (int) and each voice derives its RNG from `f"{seed}:{name}"` via `random.Random`. `backend` in `{"python", "numpy"}`. The optional compiled helper applies only to `backend="numpy"` with `rng_mode="crypto"` and falls back to NumPy if unavailable or if voices are replaced; the public contract is identical across all paths.
- Voice output is clamped to `[-1.0, 1.0]` at the voice boundary; this keeps `|x| <= sum_gains` before limiting.
- Gains smooth linearly over 20 ms (960 frames at 48 kHz), per sample. At construction, smoothed gains equal target gains (no startup ramp). `set_voice`/`set_master_volume` always set the target; the next rendered block ramps from the current smoothed value.
- Soft-knee ceiling: engaged per sample when `sum_g > 1.0`; for `|x| <= 0.8` output is `x`; otherwise `sign(x) * (0.8 + 0.2 * tanh((|x| - 0.8) / 0.2))`. Master volume is applied after the limiter and is never > 1.0, so final `|out| < 1.0`.
- `render_block` raises `ValueError` for `frames <= 0` or non-int.
- `render_wav`: renders `round(duration_s * sample_rate)` frames; `duration_s` finite > 0; `fade_out_s` finite >= 0; if `fade_out_s > duration_s` it is clamped to `duration_s`. Fade curve is equal-power: `gain(t) = cos(t * pi / 2)` where `t` runs 0..1 across the last `fade_out_s` seconds. Writes 16-bit mono WAV via the shared RIFF writer. Sample conversion for synthesis: `int(round(clamp(x, -1, 1) * 32767))`.
- `render_loop_wav`: renders `L = round(duration_s * sample_rate)` frames plus `C = round(crossfade_s * sample_rate)` extra frames. Requires finite `duration_s > 0`, finite `crossfade_s` with `0 <= crossfade_s < duration_s`; else `ValueError`. Output length is `L`. For `i < C`, `out[i] = s[i] * sin(t*pi/2) + s[L+i] * cos(t*pi/2)` with `t = (i + 0.5) / C`; for `i >= C`, `out[i] = s[i]`. `crossfade_s == 0` writes `s[0:L]` unchanged.
- `volume_warning(v)` returns `None` for finite `v <= 0.75`; otherwise a short safe-listening string. `warnings` recomputes from the current target master volume.

### Persistence

JSON schema (version 1):

```json
{
  "version": 1,
  "voices": {"white": 0.0, "pink": 0.4, "brown": 0.0, "rain": 0.0, "ocean": 0.0, "wind": 0.0, "fan": 0.0},
  "master_volume": 0.4
}
```

- Default path: `Path.home() / ".config" / "focusnoise" / "saved_mix.json"`, resolved at call time.
- `save_mix` validates config, creates parent directories, writes UTF-8 JSON to a temp file in the target directory, then `os.replace`s it. Returns the written path.
- `load_mix` reads and validates: version must be 1, `voices` a mapping of known voices numeric `0..1`, `master_volume` numeric `0..1`. Missing/unreadable file raises `FileNotFoundError`/`OSError`; bad JSON/schema/values raises `ValueError`. Never modifies the file.
- `clear_mix` unlinks only the target file (default or custom); missing file is a no-op. Never touches any other path.

### Sleep timer

```python
class SleepTimer:
    def __init__(self, duration_s=None, *, fade_s: float | None = None,
                 fade_curve: str = "equal_power", clock: Callable[[], float] = time.monotonic): ...
    def start(self) -> None: ...                       # anchors started_at = clock()
    def remaining_seconds(self) -> float | None: ...   # None when duration_s is None
    def is_expired(self) -> bool: ...
    def fade_gain(self) -> float: ...                  # 1.0 .. 0.0
```

- `duration_s`: `None` (off), or a preset `300/900/1800/3600/7200`, or custom `int` >= 10 (bool rejected). Anything else raises `ValueError`.
- `fade_s` default `min(60.0, duration_s * 0.1)`; validate finite, `0 <= fade_s <= duration_s`. `fade_curve` in `{"equal_power", "linear"}`.
- `start()` sets `started_at = clock()`. Before `start()`: `remaining_seconds()` returns `duration_s` (or `None`), `is_expired()` is `False`, `fade_gain()` is `1.0`.
- After start: `elapsed = clock() - started_at`; `remaining_seconds()` = `max(0.0, duration_s - elapsed)`; `is_expired()` = `elapsed >= duration_s`.
- `fade_gain()`: 1.0 before the fade window; in the last `fade_s` seconds, progress `t = (elapsed - (duration_s - fade_s)) / fade_s` clamped to `[0, 1]`; gain = `cos(t * pi / 2)` for `equal_power`, `1 - t` for `linear`; 0.0 at/after expiry. `fade_s == 0` means gain jumps to 0.0 at expiry.

### Pomodoro

```python
Phase = Literal["focus", "short_break", "long_break"]

@dataclass(frozen=True)
class PomodoroConfig:
    focus_min: float = 25.0
    short_break_min: float = 5.0
    long_break_min: float = 15.0
    sessions_before_long: int = 4

@dataclass(frozen=True)
class PomodoroState:
    phase: Phase
    cycle: int                     # 1-based focus cycle number
    started_at: float
    accumulated_elapsed_s: float = 0.0
    paused: bool = False
    @classmethod
    def start(cls, config: PomodoroConfig, now: float) -> "PomodoroState": ...
    def pause(self, now: float) -> "PomodoroState": ...
    def resume(self, now: float) -> "PomodoroState": ...

POMODORO_PRESETS: dict[str, PomodoroConfig]
# "classic": 25/5/15, 4 sessions
# "deep": 52/17/25, 4 sessions
# "single_block": 90/0/0, 1 session

def next_phase(state: PomodoroState, config: PomodoroConfig, now: float) -> PomodoroState: ...
def remaining_seconds(state: PomodoroState, config: PomodoroConfig, now: float) -> float: ...
def format_status(state: PomodoroState, config: PomodoroConfig, now: float) -> str: ...
def render_chime(kind: str, sample_rate: int = 48000) -> list[float]: ...
```

`[ASSUMPTION: POMODORO_PRESETS keys are "classic", "deep", "single_block"; Deep uses sessions_before_long=4.]`

Rules:
- `PomodoroConfig.__post_init__` raises `ValueError` for non-finite or negative durations, `focus_min <= 0`, `sessions_before_long` not an int `>= 1`, or booleans. Break durations may be 0 (Single Block).
- Phase duration: `focus_min * 60`, `short_break_min * 60`, `long_break_min * 60`.
- `PomodoroState.start(config, now)` returns focus, cycle 1, `started_at=now`, `accumulated_elapsed_s=0`, unpaused. Validate `now` finite.
- Elapsed for unpaused state: `(now - started_at) + accumulated_elapsed_s`. For paused state: `accumulated_elapsed_s`. `remaining_seconds` = `max(0.0, phase_duration - elapsed)`.
- `pause(now)`: no-op if already paused; else accumulates `now - started_at` (not below 0), sets `started_at=now`, `paused=True`.
- `resume(now)`: no-op if not paused; else sets `started_at=now`, `paused=False`, keeps accumulated elapsed.
- `next_phase(state, config, now)` is pure. Returns `state` unchanged when paused or when `remaining_seconds(...) > 0`. On expiry:
  - focus: next is `short_break` when `cycle < sessions_before_long`, else `long_break`; cycle unchanged.
  - break: next is `focus`; cycle becomes 1 after a `long_break`, else `cycle + 1`.
  - Any resulting phase with duration 0 is immediately transitioned again using the same rules. Focus duration is always > 0 by config validation, so the loop terminates.
  - New state: `started_at=now`, `accumulated_elapsed_s=0`, `paused=False`.
- `format_status`: remaining seconds rounded up (`math.ceil`) as `MM:SS` (minutes zero-padded, may exceed 99; use `HH:MM:SS` when >= 1 hour), separator `" • "`, then `"Focus {cycle}/{sessions_before_long}"`, `"Short break"`, or `"Long break"`.
- `render_chime(kind, sample_rate=48000)`: `kind` in `{"focus_done", "break_done"}`, else `ValueError`. `sample_rate` integer 16000–96000. `focus_done`: 3 pulses at 880 Hz; `break_done`: 2 pulses at 587.33 Hz. Each pulse: 0.12 s sine, 0.08 s silence after it; 5 ms linear attack, 20 ms linear release; peak amplitude 0.5. Returns mono floats in `[-0.5, 0.5]`. Duration: `focus_done` 0.52 s, `break_done` 0.32 s (pulse + gap per pulse, final gap included).

### Trimmer

```python
class FocusNoiseError(Exception): ...
class UnsupportedFormatError(FocusNoiseError): ...
class InvalidSelectionError(FocusNoiseError): ...

@dataclass
class DecodedAudio:
    sample_rate: int
    samples: list[float]                 # channel 0, normalized to [-1.0, 1.0]
    pcm16_le: bytes | None = None        # channel-0 16-bit LE payload when source depth is 16-bit

@dataclass(frozen=True)
class Selection:
    start_ms: float
    end_ms: float

def compute_peaks(source, num_peaks: int = 600) -> list[float]: ...
def clamp_selection(start_ms: float, end_ms: float, duration_ms: float,
                    min_duration_ms: float = 10.0) -> Selection: ...
def format_timecode(ms: float) -> str: ...
def trim_wav(input_path, output_path, start_ms: float, end_ms: float,
             min_duration_ms: float = 10.0) -> None: ...
def export_wav(pcm_samples, sample_rate: int, output_path) -> None: ...
```

Decode rules (`decode.py`, internal `decode_file(path) -> DecodedAudio`):
- Stdlib path handles RIFF/WAVE PCM format tag 1 only: 8-bit unsigned, 16/24/32-bit signed little-endian; any channel count, channel 0 extracted. 32-bit float (tag 3) and compressed/non-PCM WAV raise `UnsupportedFormatError`.
- Non-WAV input (or WAV the stdlib path rejects) is attempted with `soundfile` (`mp3`, `flac`, `ogg`); samples come back as channel 0 floats. M4A/AAC is not supported by libsndfile and raises `UnsupportedFormatError` with a message naming M4A as out of scope.
- 0-byte files, truncated headers/data, unsupported formats, and read failures raise `UnsupportedFormatError`. Channel-0 extraction from stereo keeps only even frames.
- Normalization: 8-bit `(v - 128) / 128.0`; 16-bit `v / 32768.0`; 24-bit `v / 8388608.0`; 32-bit `v / 2147483648.0`. For 16-bit sources, `pcm16_le` holds raw channel-0 sample bytes (contiguous for mono, de-interleaved for stereo) for byte-exact export.

`compute_peaks`:
- `source` may be a path (`str`/`os.PathLike`), a `DecodedAudio`, or a sequence of float samples. Decode paths via `decode_file`.
- `num_peaks` must be an int > 0 (bool rejected); else `ValueError`.
- Empty samples -> `[]`. If `n < num_peaks`, return one bucket per sample (`n` buckets, no padding).
- If `n >= num_peaks`: bucket `i` covers indices `[floor(i*n/num_peaks), floor((i+1)*n/num_peaks))`; value is `min(1.0, max(abs(sample)))` for the bucket.

`clamp_selection`:
- `min_duration_ms` must be finite > 0, else `ValueError`.
- If `duration_ms`, `start_ms`, or `end_ms` is not finite, or `duration_ms < min_duration_ms`, raise `InvalidSelectionError`.
- Clamp both endpoints into `[0, duration_ms]`. If `end_ms < start_ms`, swap.
- If `end - start < min_duration_ms`: if `start + min_duration_ms <= duration_ms`, set `end = start + min_duration_ms`; else set `end = duration_ms`, `start = duration_ms - min_duration_ms`.
- Result always satisfies `0 <= start < end <= duration_ms` and `end - start >= min_duration_ms`.

`format_timecode(ms)`: non-finite raises `ValueError`; negative clamps to 0; total centiseconds = `int(ms // 10)` (floor); `< 1 h` -> `MM:SS.cc`; `>= 1 h` -> `HH:MM:SS.cc`; hours zero-padded to 2, can exceed 99.

`trim_wav`:
- Decode input, compute `duration_ms = len(samples) * 1000.0 / sample_rate`, clamp selection with `min_duration_ms`, convert to sample indices: `start_idx = floor(sel.start_ms * fs / 1000 + 0.5)`, `end_idx = floor(sel.end_ms * fs / 1000 + 0.5)`; ensure `0 <= start_idx < end_idx <= n`.
- If `pcm16_le is not None`: slice `pcm16_le[start_idx*2 : end_idx*2]` and write it unchanged.
- Else convert `samples[start_idx:end_idx]` to int16: `int(round(clamp(x, -1, 1) * 32767))`; pack little-endian.
- Write via the shared RIFF writer to a temp file beside `output_path`, then `os.replace`. On any error, remove the temp file and raise the typed error; never leave a partial output at `output_path`.
- Typed errors: decode failures -> `UnsupportedFormatError`; selection failures -> `InvalidSelectionError`.

`export_wav(pcm_samples, sample_rate, output_path)`:
- Validate `sample_rate` int in 16000–96000, samples finite (non-finite raises `ValueError`), clamp to `[-1.0, 1.0]`, convert with the same int16 formula, write atomically via the shared RIFF writer. Empty samples produce a valid header with data size 0.

Shared RIFF writer (44-byte header, no extra chunks):
`RIFF`, little-endian uint32 size = `36 + data_len`, `WAVE`, `fmt `, uint32 16, uint16 1 (PCM), uint16 1 (mono), uint32 sample_rate, uint32 byte_rate = sample_rate * 2, uint16 block_align = 2, uint16 bits = 16, `data`, uint32 data_len. `data_len > 0xFFFFFFFF - 36` raises `ValueError`.

### Player

```python
class AudioSink(Protocol):
    def start(self) -> None: ...
    def write(self, samples: Sequence[float]) -> None: ...
    def stop(self) -> None: ...

class NullAudioSink:      # records blocks, start/stop counts; never touches hardware
class SoundDeviceSink:    # lazy `import sounddevice` in __init__; OutputStream float32 mono
def play_to_sink(mixer: NoiseMixer, sink: AudioSink, *, sleep_timer: SleepTimer | None = None,
                 block_size: int = 1024, clock: Callable[[], float] = time.monotonic) -> None: ...
```

- `SoundDeviceSink(sample_rate, blocksize=1024)` opens an `OutputStream(samplerate=sample_rate, channels=1, dtype="float32", blocksize=blocksize)`; `write` converts samples to `numpy.float32` and writes synchronously.
- `play_to_sink`: `sink.start()`; loop renders `mixer.render_block(block_size)`; if `sleep_timer` is given, starts it if not started, multiplies every sample by `sleep_timer.fade_gain()`, writes the block, and stops when `sleep_timer.is_expired()`; otherwise runs until interrupted. `finally: sink.stop()` always runs.

### CLI

`focusnoise` subcommands (`argparse`, prog `focusnoise`):

| Command | Flags | Behavior |
|---|---|---|
| `play` | `--preset` (default `classic_pink`), `--volume` (float 0..1), `--sleep` (`<n>m` or integer seconds >= 10), `--saved` | Loads saved mix instead of preset when `--saved`; `--volume` overrides master; `SleepTimer` when `--sleep`; plays via `SoundDeviceSink`; prints warning to stderr when master > 0.75 |
| `render` | `--preset` (default `classic_pink`), `--duration` (float seconds, required), `--out` (required), `--saved` | Writes WAV via `render_wav`; `--saved` overrides preset |
| `mix save` | `--preset`, repeated `--gain voice=value`, `--master` | Starts from preset (or all-zero gains with master 0.40), applies overrides, validates, saves |
| `mix restore` | — | Loads saved mix and prints its JSON object to stdout |
| `mix clear` | — | Calls `clear_mix` |
| `pomodoro` | `--work` (default 25), `--break` (default 5), `--long` (default 15), `--chime` | Builds `PomodoroConfig(work, break, long, 4)`; real-time loop printing status via `format_status`; plays `render_chime` via `SoundDeviceSink` on phase change when `--chime` is set; runs until interrupted; prints warning on stderr when `--work` etc. invalid |
| `trim` | positional `input`, `output`, `--start` seconds, `--end` seconds | Converts seconds to ms and calls `trim_wav` |
| `peaks` | positional `input`, `--buckets` (default 600), `--json` | Prints `{"peaks": [...]}` with `--json`, else one value per line |

- CLI errors: argparse usage errors exit 2; domain errors print `error: <message>` to stderr and exit 1 without a traceback. Success exits 0.

## Data flow

### Render/play mix (FLOW-001)
1. `MixConfig` or `--saved` mix is validated by `NoiseMixer`.
2. Each `render_block` pulls `frames` from 7 voice generators, applies smoothing, sums, runs the soft-knee ceiling when `sum_g > 1.0`, multiplies by smoothed master, and returns floats.
3. WAV path fades and writes via the 44-byte RIFF writer. Live path hands blocks to `SoundDeviceSink`.
4. With a sleep timer, `play_to_sink` multiplies each block by `sleep_timer.fade_gain()` and stops the sink after expiry.

### Persistence (FLOW-002)
CLI/helper builds `MixConfig` -> `save_mix` validates, writes temp JSON, replaces target. `load_mix` parses/validates JSON to `MixConfig`; `clear_mix` unlinks the exact target path.

### Pomodoro (FLOW-003)
`PomodoroConfig` validation -> `PomodoroState.start(config, now)` -> caller polls `remaining_seconds`/`format_status` -> on expiry calls `next_phase(state, config, now)` -> zero-duration phases skipped -> optional `on_phase_change(old, new)` callback and `render_chime`. Pause/resume mutate only accumulated elapsed and `paused`.

### Trim (FLOW-004)
`decode_file` -> channel-0 `DecodedAudio` -> `compute_peaks` and/or `clamp_selection` -> `trim_wav` converts ms to sample indices -> raw `pcm16_le` slice for 16-bit sources, otherwise float-to-int16 conversion -> shared RIFF writer -> atomic replace.

## Component boundaries

- **dsp** owns raw sample generation, filters, limiter math; must not read/write files, timers, or audio devices.
- **mixer** owns voice instances, gain state, smoothing, offline rendering, presets, persistence; must not own sleep timing or sink loops.
- **timer** owns monotonic timing math, state transitions, chime synthesis; must not touch mixers, files, or audio devices. Chime playback belongs to callers.
- **trimmer** owns decoding, peaks, selection math, WAV writing; must not know about noise synthesis or timers.
- **player** owns sink abstraction and block playback loop; must not synthesize audio or compute timers. `sounddevice` is imported only in `player/sounddevice.py`.
- **cli** is a thin adapter over public APIs; no DSP logic.

## Safety & security design

- No auth or accounts. Trust boundary is local input files and caller-supplied parameters.
- Offline invariant: `focusnoise` imports no socket/HTTP modules and makes no network calls. `sounddevice`/`soundfile`/`numpy` are used purely locally.
- Lazy `sounddevice`: importing `focusnoise` never imports `sounddevice`; headless environments fail only when live playback is requested, with a clear error.
- Input validation: all gains, volumes, sample rates, counts, durations, and file paths are validated at API boundaries. Trimmer rejects malformed/truncated/unsupported audio with typed errors; no partial output files.
- File writes (`mix` JSON, WAV) use a temp file in the target directory plus `os.replace`; failures remove the temp file.
- `clear_mix` deletes only the exact saved-mix path. Custom paths are never combined with the default path.
- Volume safety: warning surface at `master_volume > 0.75`; no automatic OS notifications or permission requests.
- No `eval`, `pickle`, or dynamic code loading. JSON parsing is validated structurally.

## Key technical decisions

- **Required deps, lazy audio import:** NumPy, sounddevice, soundfile are core dependencies; `sounddevice` still lazy to keep import and CI headless-safe. Rejected: optional extras tiers (user chose required deps).
- **Voice output clamp then soft-knee bus:** voices bounded to `[-1, 1]`; soft-knee only when summed gains exceed 1.0 so low-level mixes stay linear. Rejected: always-on tanh bus (colors low-level mixes), hard clip (distortion).
- **Pure-Python reference + NumPy backend:** reference backend yields stable deterministic goldens for spectral tests; NumPy backend targets throughput. Rejected: single implementation (cannot separate correctness oracle from optimization), scipy dependency (deferred).
- **Byte-exact scope:** byte-exact trim guaranteed only for 16-bit PCM sources via raw `pcm16_le` slicing; other depths convert deterministically to 16-bit; stereo uses channel 0. Rejected: restricting trim to 16-bit only (PRD requires 8/24/32 decode), re-encoding all sources from floats (breaks byte-exact).
- **Selection normalization:** clamp endpoints, swap inversion, expand short span right then left; raise `InvalidSelectionError` only when duration is non-finite or below `min_duration_ms`. Rejected: snapping an unknown "active edge" (ambiguous for API callers), raising on every out-of-range value (hostile slider UX).
- **Zero-duration phase skip in `next_phase`:** Single Block 90/0/0 advances straight to a fresh focus phase; config validation forbids `focus_min <= 0`. Rejected: returning a 0-length break and requiring callers to call `next_phase` twice (error-prone), allowing zero focus (infinite skip loop).
- **Monotonic clock injection:** `SleepTimer` accepts a `clock` callable; pomodoro functions take `now` explicitly. Rejected: `time.sleep`-driven counters (drift under stalls).
- **Atomic local writes:** temp file + `os.replace` for JSON and WAV. Rejected: direct write (partial files on failure).
- **M4A dropped:** soundfile/libsndfile cannot decode M4A/AAC; v1.0 supports MP3/FLAC/OGG (Vorbis/Opus). Rejected: ffmpeg/audioread dependency (weight and licensing).

## Failure modes

| Failure | Impact | Mitigation |
|---|---|---|
| Corrupt/truncated/unsupported audio file | Trim/peaks produce wrong output or crash | Explicit header/data validation; `UnsupportedFormatError`; atomic output; no partial file |
| Audio device missing or busy | Live play/chime fails | Lazy import; clear error at sink creation/write; offline render and timers unaffected; `NullAudioSink` for tests |
| Malformed saved mix JSON | Load fails or corrupt config | Schema + range validation; `ValueError`; file untouched; save writes via temp+replace |
| Clock stall or large jump | Timer drift or missed ticks | Monotonic formulas using `now`; zero cumulative drift; pause via accumulated elapsed |
| Loud mix exceeding full scale | Clipping or blow-up | Voice clamp, soft-knee ceiling when `sum_g > 1.0`, master <= 1.0; tests assert `|y| <= 1.0` and finite |
| Huge audio file in trimmer | High memory use | Full channel-0 samples loaded in v1.0; documented limit; streaming trim deferred |

## Risks & open questions

- **NumPy performance target (< 0.5 ms per 7-voice 1024-frame block):** recursive filters are the hot path; NumPy alone may not reach it. Mitigation: benchmark early; pure-Python <= 10 ms is the fallback hard target and CI benchmark is informational. User-approved change request: optional compiled `focusnoise._native` helper for crypto-mode NumPy mixing, with fallback to NumPy when the helper is unavailable; targets in REQ-033 are unchanged and no runtime dependency is added.
- **Python 3.14 wheels:** `numpy`, `sounddevice`, `soundfile` must ship 3.14 wheels on all three CI OSes. Mitigation: verify during bootstrap; if missing, raise a change request on REQ-036 rather than silently narrowing the matrix.
- **Voice parameter tuning:** filter cutoffs/Q/LFO values in the implementation table are starting points; spectral accuracy and musical plausibility tests may adjust them within the PRD ranges.
- **Open assumption:** `POMODORO_PRESETS` key names and Deep session count (4 sessions) are tagged above and need confirmation at Gate 1b.
