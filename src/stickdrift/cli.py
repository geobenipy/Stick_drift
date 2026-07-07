"""Command-line interface for the stickdrift framework."""

from __future__ import annotations

import argparse
import sys
import time
from typing import List, Optional

from . import __version__
from .acquisition import (
    ControllerError,
    PygameBackend,
    SyntheticBackend,
    record,
)
from .analysis import DriftThresholds, Status, analyze
from .report import render_json, render_text

_EXIT = {Status.OK: 0, Status.WARN: 1, Status.FAIL: 2}


def _countdown(seconds: int) -> None:
    print("\nLet go of both sticks and keep your hands off the controller.")
    for remaining in range(seconds, 0, -1):
        print(f"  Recording starts in {remaining}...", end="\r", flush=True)
        time.sleep(1)
    print("  Recording now - do not touch the sticks.        ")


def _progress(fraction: float) -> None:
    width = 30
    filled = int(round(width * fraction))
    bar = "#" * filled + "-" * (width - filled)
    print(f"  [{bar}] {fraction * 100:3.0f}%", end="\r", flush=True)


def _build_thresholds(args: argparse.Namespace) -> DriftThresholds:
    non_centering = set()
    if args.non_centering:
        for token in args.non_centering.split(","):
            token = token.strip()
            if token:
                non_centering.add(int(token))
    return DriftThresholds(
        offset_warn=args.offset_warn,
        offset_fail=args.offset_fail,
        noise_warn=args.noise_warn,
        noise_fail=args.noise_fail,
        creep_warn=args.creep_warn,
        creep_fail=args.creep_fail,
        non_centering=non_centering,
    )


def cmd_list(args: argparse.Namespace) -> int:
    try:
        controllers = PygameBackend.list_controllers()
    except ControllerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    if not controllers:
        print("No USB controllers detected.")
        return 3
    print("Connected controllers:")
    for info in controllers:
        print(f"  {info.summary()}")
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    thresholds = _build_thresholds(args)

    try:
        if args.demo:
            # A plausible worn gimbal: roll rests off-centre, yaw creeps.
            backend = SyntheticBackend(
                num_axes=4,
                offsets=[0.035, 0.004, -1.0, 0.0],
                creep=[0.0, 0.0, 0.0, 0.006],
                noise=0.004,
                seed=args.seed,
            )
            thresholds = DriftThresholds(
                offset_warn=thresholds.offset_warn,
                offset_fail=thresholds.offset_fail,
                noise_warn=thresholds.noise_warn,
                noise_fail=thresholds.noise_fail,
                creep_warn=thresholds.creep_warn,
                creep_fail=thresholds.creep_fail,
                non_centering={2},  # throttle rests at the bottom
            )
        else:
            backend = PygameBackend(index=args.index)
    except ControllerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3

    print(f"Controller: {backend.info.summary()}")

    if not args.demo and not args.no_countdown:
        _countdown(args.countdown)

    try:
        recording = record(
            backend,
            duration=args.duration,
            rate=args.rate,
            on_progress=None if args.quiet else _progress,
        )
    except ControllerError as exc:
        print(f"\nerror: {exc}", file=sys.stderr)
        return 3
    finally:
        close = getattr(backend, "close", None)
        if callable(close):
            close()

    if not args.quiet:
        print()  # finish the progress line

    labels = None
    if args.labels:
        labels = [s.strip() for s in args.labels.split(",")]

    report = analyze(recording, thresholds=thresholds, labels=labels)

    if args.json:
        output = render_json(report)
    else:
        output = render_text(report, colour=not args.no_colour and sys.stdout.isatty())
    print(output)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(render_json(report))
        if not args.quiet:
            print(f"\nJSON report written to {args.output}")

    return _EXIT[report.status]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stickdrift",
        description="Detect gimbal stick drift on a USB-connected FPV controller.",
    )
    parser.add_argument("--version", action="version", version=f"stickdrift {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="list connected USB controllers")
    p_list.set_defaults(func=cmd_list)

    p_test = sub.add_parser("test", help="run a drift test and print a report")
    p_test.add_argument("-i", "--index", type=int, default=0,
                        help="controller index from 'list' (default: 0)")
    p_test.add_argument("-d", "--duration", type=float, default=5.0,
                        help="recording length in seconds (default: 5)")
    p_test.add_argument("-r", "--rate", type=float, default=100.0,
                        help="sample rate in Hz (default: 100)")
    p_test.add_argument("--countdown", type=int, default=3,
                        help="countdown before recording (default: 3)")
    p_test.add_argument("--no-countdown", action="store_true",
                        help="skip the countdown")
    p_test.add_argument("--labels", type=str, default=None,
                        help="comma-separated axis labels, e.g. 'Roll,Pitch,Thr,Yaw'")
    p_test.add_argument("--non-centering", type=str, default=None,
                        help="comma-separated axis indices to skip the centre check "
                             "(e.g. '2' for a bottom-resting throttle)")
    p_test.add_argument("--json", action="store_true", help="print JSON instead of text")
    p_test.add_argument("-o", "--output", type=str, default=None,
                        help="also write a JSON report to this file")
    p_test.add_argument("--demo", action="store_true",
                        help="run against a simulated worn controller (no hardware)")
    p_test.add_argument("--seed", type=int, default=0, help="RNG seed for --demo")
    p_test.add_argument("--quiet", action="store_true", help="suppress progress output")
    p_test.add_argument("--no-colour", action="store_true", help="disable coloured output")

    p_test.add_argument("--offset-warn", type=float, default=0.020)
    p_test.add_argument("--offset-fail", type=float, default=0.050)
    p_test.add_argument("--noise-warn", type=float, default=0.010)
    p_test.add_argument("--noise-fail", type=float, default=0.030)
    p_test.add_argument("--creep-warn", type=float, default=0.020)
    p_test.add_argument("--creep-fail", type=float, default=0.050)
    p_test.set_defaults(func=cmd_test)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
