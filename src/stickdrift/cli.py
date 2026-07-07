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
    record_monitor,
)
from .analysis import DriftThresholds, Status, analyze, analyze_trend
from .report import (
    render_json,
    render_text,
    render_trend_json,
    render_trend_text,
)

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
    defaults = DriftThresholds()
    # Each sub-command only exposes the thresholds it uses; fall back to the
    # dataclass defaults for the rest.
    return DriftThresholds(
        offset_warn=getattr(args, "offset_warn", defaults.offset_warn),
        offset_fail=getattr(args, "offset_fail", defaults.offset_fail),
        noise_warn=getattr(args, "noise_warn", defaults.noise_warn),
        noise_fail=getattr(args, "noise_fail", defaults.noise_fail),
        creep_warn=getattr(args, "creep_warn", defaults.creep_warn),
        creep_fail=getattr(args, "creep_fail", defaults.creep_fail),
        drift_rate_warn=getattr(args, "drift_rate_warn", defaults.drift_rate_warn),
        drift_rate_fail=getattr(args, "drift_rate_fail", defaults.drift_rate_fail),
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


def cmd_monitor(args: argparse.Namespace) -> int:
    thresholds = _build_thresholds(args)

    try:
        if args.demo:
            # A gimbal that warms up: roll creeps ~0.03/min, yaw stays put.
            non_centering = {2}
            backend = SyntheticBackend(
                num_axes=4,
                offsets=[0.005, 0.0, -1.0, 0.0],
                creep=[0.03 / 60.0, 0.0, 0.0, 0.0],  # units per second
                noise=0.004,
                seed=args.seed,
            )
            thresholds = DriftThresholds(
                drift_rate_warn=thresholds.drift_rate_warn,
                drift_rate_fail=thresholds.drift_rate_fail,
                non_centering=non_centering,
            )
        else:
            backend = PygameBackend(index=args.index)
    except ControllerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3

    labels = None
    if args.labels:
        labels = [s.strip() for s in args.labels.split(",")]

    print(f"Controller: {backend.info.summary()}")
    print(
        f"Monitoring for {args.duration:.0f} s in {args.window:.0f} s windows. "
        "Leave the sticks untouched."
    )
    if not args.demo:
        print("Tip: let the transmitter run 2-3 min first so it reaches its "
              "working temperature.\n")

    def on_window(idx, rec):
        if args.quiet:
            return
        # Show the latest resting value per axis as each window closes.
        n_axes = rec.info.num_axes
        tail = min(len(rec.times), int(args.window * rec.rate) or len(rec.times))
        recent = rec.samples[-tail:]
        means = [
            sum(row[a] for row in recent) / len(recent) for a in range(n_axes)
        ]
        cells = " ".join(f"a{a}:{means[a]:+.4f}" for a in range(n_axes))
        elapsed = rec.times[-1]
        print(f"  [{elapsed:5.0f}s] window {idx:>2}  {cells}")

    try:
        recording = record_monitor(
            backend,
            duration=args.duration,
            rate=args.rate,
            window_seconds=args.window,
            on_window=on_window,
        )
    except ControllerError as exc:
        print(f"\nerror: {exc}", file=sys.stderr)
        return 3
    finally:
        close = getattr(backend, "close", None)
        if callable(close):
            close()

    try:
        report = analyze_trend(
            recording, window_seconds=args.window,
            thresholds=thresholds, labels=labels,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3

    print()
    if args.json:
        output = render_trend_json(report)
    else:
        output = render_trend_text(
            report, colour=not args.no_colour and sys.stdout.isatty()
        )
    print(output)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(render_trend_json(report))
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
    p_test.add_argument("-d", "--duration", type=float, default=15.0,
                        help="recording length in seconds (default: 15)")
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

    p_mon = sub.add_parser(
        "monitor",
        help="watch for drift that develops over minutes (thermal / wander)",
    )
    p_mon.add_argument("-i", "--index", type=int, default=0,
                       help="controller index from 'list' (default: 0)")
    p_mon.add_argument("-d", "--duration", type=float, default=120.0,
                       help="total monitoring time in seconds (default: 120)")
    p_mon.add_argument("-w", "--window", type=float, default=15.0,
                       help="window length in seconds (default: 15)")
    p_mon.add_argument("-r", "--rate", type=float, default=50.0,
                       help="sample rate in Hz (default: 50)")
    p_mon.add_argument("--labels", type=str, default=None,
                       help="comma-separated axis labels")
    p_mon.add_argument("--non-centering", type=str, default=None,
                       help="comma-separated axis indices to skip the centre check")
    p_mon.add_argument("--json", action="store_true", help="print JSON instead of text")
    p_mon.add_argument("-o", "--output", type=str, default=None,
                       help="also write a JSON report to this file")
    p_mon.add_argument("--demo", action="store_true",
                       help="run against a simulated warming-up controller")
    p_mon.add_argument("--seed", type=int, default=0, help="RNG seed for --demo")
    p_mon.add_argument("--quiet", action="store_true", help="suppress live output")
    p_mon.add_argument("--no-colour", action="store_true", help="disable coloured output")
    p_mon.add_argument("--drift-rate-warn", type=float, default=0.010,
                       help="warn threshold for drift in units/minute (default: 0.010)")
    p_mon.add_argument("--drift-rate-fail", type=float, default=0.030,
                       help="fail threshold for drift in units/minute (default: 0.030)")
    p_mon.set_defaults(func=cmd_monitor)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    # Prefer UTF-8 so unicode gauges render; harmless if unsupported.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8")
            except (ValueError, OSError):
                pass

    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
