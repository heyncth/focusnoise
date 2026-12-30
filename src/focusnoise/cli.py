import argparse
import sys

from .errors import FocusNoiseError
from .mixer import PRESETS, NoiseMixer


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="focusnoise")
    subparsers = parser.add_subparsers(dest="command", required=True)

    render = subparsers.add_parser("render", help="Render a mix to a WAV file")
    render.add_argument("--preset", default="classic_pink")
    render.add_argument("--duration", type=float, required=True)
    render.add_argument("--out", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "render":
            preset = PRESETS.get(args.preset)
            if preset is None:
                raise ValueError(f"unknown preset: {args.preset}")
            mixer = NoiseMixer(config=preset)
            mixer.render_wav(args.out, args.duration)
        return 0
    except (FocusNoiseError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
