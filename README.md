# focusnoise

Local, deterministic primitives for focus audio, timers, and lossless WAV trimming.
One offline Python package with a library and a small CLI. No network calls, no bundled audio assets, no GUI framework.

## Features

- **Noise voices:** white, pink, brown, rain, ocean, wind, fan. Seeded or crypto RNG. 16–96 kHz sample rate (default 48 kHz).
- **Mixer:** 7 voice gains and a master volume. Gain changes ramp over 20 ms. A soft-knee limiter runs when the summed gains exceed 1.0.
- **Presets and saved mixes:** `classic_pink`, `rainy_focus`, `ocean_sleep`, `windy_study`, `office_shield`, `all_max`. Save, restore, or clear a local JSON mix file.
- **Timers:** drift-free sleep timer with equal-power or linear fade, and a pure Pomodoro state machine with synthesized chimes.
- **Trimmer:** decode PCM WAV (8/16/24/32-bit) and MP3/FLAC/OGG, compute waveform peaks, clamp selections, and export 16-bit mono WAV with a 44-byte RIFF header. 16-bit mono sources are trimmed byte-exact.
- **CLI:** `play`, `render`, `mix save|restore|clear`, `pomodoro`, `trim`, `peaks`.

## Install

Requires Python >= 3.11. Runtime dependencies: `numpy`, `sounddevice`, `soundfile`.

```bash
python -m pip install .
```

For development:

```bash
python -m pip install -e ".[dev]"
```

`sounddevice` is imported lazily. Importing `focusnoise` works without an audio device.

## CLI examples

```bash
# Render a 60 s focus mix to a 16-bit mono WAV file
focusnoise render --preset classic_pink --duration 60 --out focus.wav

# Play live and stop after 30 minutes with a fade-out
focusnoise play --preset rainy_focus --sleep 30m

# Save and restore a mix
focusnoise mix save --preset rainy_focus --gain rain=0.8 --master 0.6
focusnoise mix restore
focusnoise mix clear

# Run a Pomodoro timer with chimes
focusnoise pomodoro --work 25 --break 5 --long 15 --chime

# Trim a WAV file (times are seconds)
focusnoise trim input.wav output.wav --start 0.05 --end 10.5

# Get 64 waveform peaks as JSON
focusnoise peaks input.wav --buckets 64 --json
```

## Library examples

```python
from focusnoise import PRESETS, NoiseMixer

mixer = NoiseMixer(config=PRESETS["rainy_focus"])
mixer.render_wav("focus.wav", duration_s=60.0, fade_out_s=5.0)
```

```python
from focusnoise import (
    clamp_selection,
    compute_peaks,
    format_timecode,
    trim_wav,
)

selection = clamp_selection(50, 1800, 60000)
trim_wav("input.wav", "slice.wav", selection.start_ms, selection.end_ms)
peaks = compute_peaks("slice.wav", num_peaks=64)
print(format_timecode(selection.start_ms), len(peaks))
```

```python
from focusnoise import PomodoroConfig, PomodoroState, format_status, next_phase

config = PomodoroConfig()
state = PomodoroState.start(config, now=0.0)
print(format_status(state, config, 20.0))
state = next_phase(state, config, 1500.0)
```

## Presets

| Preset | Voice gains | Master |
|---|---|---|
| `classic_pink` | pink 0.40 | 0.40 |
| `rainy_focus` | rain 0.45, pink 0.20 | 0.40 |
| `ocean_sleep` | ocean 0.50, brown 0.20 | 0.40 |
| `windy_study` | wind 0.35, pink 0.25 | 0.40 |
| `office_shield` | pink 0.50, white 0.20 | 0.40 |
| `all_max` | all 7 voices 1.0 | 0.40 |

A master volume above 0.75 sets a safe-listening warning in the API and the CLI.

## Tests

```bash
pytest -q
pytest -s benchmarks/test_bench_mixer.py
python scripts/validate_ids.py
```

## License

MIT. See `LICENSE`.
