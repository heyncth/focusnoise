import argparse
import json
import sys
import time

from .errors import FocusNoiseError
from .mixer import PRESETS, VOICES, MixConfig, NoiseMixer, clear_mix, load_mix, save_mix, volume_warning
from .player import SoundDeviceSink, play_to_sink
from .timer import (
    PomodoroConfig,
    PomodoroState,
    SleepTimer,
    format_status,
    next_phase,
    render_chime,
)
from .trimmer import compute_peaks, trim_wav


class _DomainError(Exception):
    pass


def _parse_sleep(value: str) -> int:
    text = value.strip().lower()
    if text.endswith("m"):
        minutes_text = text[:-1]
        try:
            minutes = int(minutes_text)
        except ValueError as exc:
            raise _DomainError(f"invalid --sleep value: {value}") from exc
        seconds = minutes * 60
    else:
        try:
            seconds = int(text)
        except ValueError as exc:
            raise _DomainError(f"invalid --sleep value: {value}") from exc
    if seconds < 10:
        raise _DomainError("--sleep must be at least 10 seconds")
    return seconds


def _parse_gains(pairs: list[str]) -> dict[str, float]:
    gains: dict[str, float] = {}
    for pair in pairs:
        if "=" not in pair:
            raise _DomainError(f"invalid --gain value (expected voice=value): {pair}")
        name, _, raw_value = pair.partition("=")
        name = name.strip()
        if name not in VOICES:
            raise _DomainError(f"unknown voice: {name}")
        try:
            value = float(raw_value)
        except ValueError as exc:
            raise _DomainError(f"invalid gain value for {name}: {raw_value}") from exc
        gains[name] = value
    return gains


def _mix_config(preset: str | None = None, *, use_saved: bool = False, volume: float | None = None):
    if use_saved:
        config = load_mix()
    else:
        preset_name = preset or "classic_pink"
        base = PRESETS.get(preset_name)
        if base is None:
            raise _DomainError(f"unknown preset: {preset_name}")
        config = base
    if volume is not None:
        config = MixConfig(gains=config.gains, master_volume=volume)
    return config


def _emit_warning(config: MixConfig) -> None:
    warning = volume_warning(config.master_volume)
    if warning:
        print(warning, file=sys.stderr)


def _cmd_play(args) -> int:
    config = _mix_config(args.preset, use_saved=args.saved, volume=args.volume)
    _emit_warning(config)
    timer = None
    if args.sleep is not None:
        timer = SleepTimer(_parse_sleep(args.sleep))
    mixer = NoiseMixer(config=config)
    sink = SoundDeviceSink(48000)
    try:
        play_to_sink(mixer, sink, sleep_timer=timer)
    except KeyboardInterrupt:
        pass
    return 0


def _cmd_render(args) -> int:
    config = _mix_config(args.preset, use_saved=args.saved)
    _emit_warning(config)
    mixer = NoiseMixer(config=config)
    mixer.render_wav(args.out, args.duration)
    return 0


def _cmd_mix_save(args) -> int:
    if args.preset is not None:
        base = PRESETS.get(args.preset)
        if base is None:
            raise _DomainError(f"unknown preset: {args.preset}")
        gains = dict(base.gains)
        master = base.master_volume
    else:
        gains = {name: 0.0 for name in VOICES}
        master = 0.40
    if args.gain:
        gains.update(_parse_gains(args.gain))
    if args.master is not None:
        master = args.master
    config = MixConfig(gains=gains, master_volume=master)
    _emit_warning(config)
    path = save_mix(config)
    print(str(path))
    return 0


def _cmd_mix_restore(_args) -> int:
    config = load_mix()
    _emit_warning(config)
    payload = {
        "version": 1,
        "voices": dict(config.gains),
        "master_volume": config.master_volume,
    }
    print(json.dumps(payload))
    return 0


def _cmd_mix_clear(_args) -> int:
    clear_mix()
    return 0


def _play_chime(sink, kind: str, sample_rate: int = 48000) -> None:
    samples = render_chime(kind, sample_rate)
    sink.write(samples)


def _cmd_pomodoro(args) -> int:
    config = PomodoroConfig(
        focus_min=args.work,
        short_break_min=args.break_time,
        long_break_min=args.long,
        sessions_before_long=4,
    )
    sink = None
    if args.chime:
        sink = SoundDeviceSink(48000)
        sink.start()
    try:
        now = time.monotonic()
        state = PomodoroState.start(config, now)
        last_text = None
        while True:
            now = time.monotonic()
            text = format_status(state, config, now)
            if text != last_text:
                sys.stdout.write("\r" + text)
                sys.stdout.flush()
                last_text = text
            new_state = next_phase(state, config, now)
            if new_state != state:
                old_phase = state.phase
                state = new_state
                last_text = None
                if sink is not None:
                    kind = "focus_done" if old_phase == "focus" else "break_done"
                    _play_chime(sink, kind)
            time.sleep(0.05)
    except KeyboardInterrupt:
        sys.stdout.write("\n")
        sys.stdout.flush()
        return 0
    finally:
        if sink is not None:
            sink.stop()


def _cmd_trim(args) -> int:
    start_ms = args.start * 1000.0
    if args.end is None:
        from .trimmer import decode_file

        audio = decode_file(args.input)
        end_ms = len(audio.samples) * 1000.0 / audio.sample_rate
    else:
        end_ms = args.end * 1000.0
    trim_wav(args.input, args.output, start_ms, end_ms)
    return 0


def _cmd_peaks(args) -> int:
    peaks = compute_peaks(args.input, num_peaks=args.buckets)
    if args.json:
        print(json.dumps({"peaks": peaks}))
    else:
        for value in peaks:
            print(value)
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="focusnoise")
    subparsers = parser.add_subparsers(dest="command", required=True)

    play = subparsers.add_parser("play", help="Play a focus mix live")
    play.add_argument("--preset", default="classic_pink")
    play.add_argument("--volume", type=float, default=None)
    play.add_argument("--sleep", default=None)
    play.add_argument("--saved", action="store_true")
    play.set_defaults(func=_cmd_play)

    render = subparsers.add_parser("render", help="Render a mix to a WAV file")
    render.add_argument("--preset", default="classic_pink")
    render.add_argument("--duration", type=float, required=True)
    render.add_argument("--out", required=True)
    render.add_argument("--saved", action="store_true")
    render.set_defaults(func=_cmd_render)

    mix = subparsers.add_parser("mix", help="Save, restore, or clear a mix")
    mix_subparsers = mix.add_subparsers(dest="mix_command", required=True)

    mix_save = mix_subparsers.add_parser("save", help="Save a mix")
    mix_save.add_argument("--preset", default=None)
    mix_save.add_argument("--gain", action="append", default=[])
    mix_save.add_argument("--master", type=float, default=None)
    mix_save.set_defaults(func=_cmd_mix_save)

    mix_restore = mix_subparsers.add_parser("restore", help="Print the saved mix")
    mix_restore.set_defaults(func=_cmd_mix_restore)

    mix_clear = mix_subparsers.add_parser("clear", help="Delete the saved mix")
    mix_clear.set_defaults(func=_cmd_mix_clear)

    pomodoro = subparsers.add_parser("pomodoro", help="Run a pomodoro timer")
    pomodoro.add_argument("--work", type=float, default=25.0)
    pomodoro.add_argument("--break", dest="break_time", type=float, default=5.0)
    pomodoro.add_argument("--long", type=float, default=15.0)
    pomodoro.add_argument("--chime", action="store_true")
    pomodoro.set_defaults(func=_cmd_pomodoro)

    trim = subparsers.add_parser("trim", help="Trim a WAV file")
    trim.add_argument("input")
    trim.add_argument("output")
    trim.add_argument("--start", type=float, default=0.0)
    trim.add_argument("--end", type=float, default=None)
    trim.set_defaults(func=_cmd_trim)

    peaks = subparsers.add_parser("peaks", help="Extract waveform peaks")
    peaks.add_argument("input")
    peaks.add_argument("--buckets", type=int, default=600)
    peaks.add_argument("--json", action="store_true")
    peaks.set_defaults(func=_cmd_peaks)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (FocusNoiseError, _DomainError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # audio device and other boundary failures
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
