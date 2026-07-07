"""Human-readable and machine-readable rendering of a drift report."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

from .analysis import DriftReport, Status, TrendReport

_SYMBOL = {Status.OK: "PASS", Status.WARN: "WARN", Status.FAIL: "FAIL"}


def _bar(value: float, limit: float, width: int = 20) -> str:
    """A tiny text gauge showing ``value`` relative to its fail ``limit``."""

    if limit <= 0:
        return " " * width
    filled = min(width, int(round(width * min(value / limit, 1.0))))
    return "#" * filled + "-" * (width - filled)


def render_text(report: DriftReport, colour: bool = False) -> str:
    lines = []
    lines.append("=" * 62)
    lines.append("  STICK DRIFT REPORT")
    lines.append("=" * 62)
    lines.append(f"  Controller : {report.controller}")
    lines.append(f"  GUID       : {report.guid}")
    lines.append(f"  Duration   : {report.duration:.2f} s")
    lines.append(f"  Sample rate: {report.rate:.1f} Hz")
    lines.append(f"  Timestamp  : {datetime.now(timezone.utc).isoformat()}")
    lines.append("-" * 62)

    for axis in report.axes:
        s = axis.stats
        lines.append(f"  {_SYMBOL[axis.status]}  {axis.label}")
        lines.append(
            f"       offset {s.mean:+.4f} | noise {s.std:.4f} | "
            f"creep {s.creep_total:+.4f} | p2p {s.peak_to_peak:.4f}"
        )
        th = report.thresholds
        lines.append(
            f"       noise [{_bar(s.std, th.noise_fail)}] "
            f"{s.std / th.noise_fail * 100:5.0f}% of fail"
        )
        if axis.recommended_deadzone > 0:
            lines.append(
                f"       suggested deadzone: "
                f"{axis.recommended_deadzone * 100:.1f}%"
            )
        for reason in axis.reasons:
            lines.append(f"       - {reason}")
        lines.append("")

    lines.append("-" * 62)
    lines.append(f"  OVERALL: {_SYMBOL[report.status]}")
    lines.append("=" * 62)

    text = "\n".join(lines)
    if colour:
        text = _colourise(text, report.status)
    return text


def _colourise(text: str, overall: Status) -> str:
    codes = {"PASS": "\033[32m", "WARN": "\033[33m", "FAIL": "\033[31m"}
    reset = "\033[0m"
    for key, code in codes.items():
        text = text.replace(key, f"{code}{key}{reset}")
    return text


def render_json(report: DriftReport, indent: int = 2) -> str:
    payload = report.to_dict()
    payload["generated_at"] = datetime.now(timezone.utc).isoformat()
    return json.dumps(payload, indent=indent)


_SPARK_UNICODE = "▁▂▃▄▅▆▇█"
_SPARK_ASCII = ".:-=+*#@"


def _spark_charset() -> str:
    """Pick a sparkline ramp the current console can actually render."""

    encoding = getattr(sys.stdout, "encoding", None) or "ascii"
    try:
        _SPARK_UNICODE.encode(encoding)
        return _SPARK_UNICODE
    except (UnicodeEncodeError, LookupError):
        return _SPARK_ASCII


def _sparkline(values, lo=None, hi=None) -> str:
    """Render a series as a sparkline, scaled to its own range."""

    if not values:
        return ""
    ramp = _spark_charset()
    lo = min(values) if lo is None else lo
    hi = max(values) if hi is None else hi
    span = hi - lo
    if span <= 1e-12:
        return ramp[0] * len(values)
    out = []
    for v in values:
        idx = int(round((v - lo) / span * (len(ramp) - 1)))
        idx = max(0, min(len(ramp) - 1, idx))
        out.append(ramp[idx])
    return "".join(out)


def render_trend_text(report: TrendReport, colour: bool = False) -> str:
    lines = []
    lines.append("=" * 62)
    lines.append("  STICK DRIFT - LONG-RUN TREND REPORT")
    lines.append("=" * 62)
    lines.append(f"  Controller : {report.controller}")
    lines.append(f"  GUID       : {report.guid}")
    lines.append(f"  Duration   : {report.duration:.1f} s "
                 f"({report.duration / 60:.1f} min)")
    lines.append(f"  Window     : {report.window_seconds:.0f} s"
                 f"  |  sample rate {report.rate:.1f} Hz")
    lines.append(f"  Timestamp  : {datetime.now(timezone.utc).isoformat()}")
    lines.append("-" * 62)

    for axis in report.axes:
        spark = _sparkline(axis.window_means)
        lines.append(f"  {_SYMBOL[axis.status]}  {axis.label}")
        lines.append(
            f"       resting value {spark}  "
            f"[{axis.window_means[0]:+.4f} -> {axis.window_means[-1]:+.4f}]"
        )
        lines.append(
            f"       drift rate {axis.drift_rate:+.4f}/min | "
            f"developed {axis.developed_drift:+.4f} | "
            f"avg noise {axis.mean_noise:.4f}"
        )
        for reason in axis.reasons:
            lines.append(f"       - {reason}")
        lines.append("")

    lines.append("-" * 62)
    lines.append(f"  OVERALL: {_SYMBOL[report.status]}")
    lines.append("=" * 62)

    text = "\n".join(lines)
    if colour:
        text = _colourise(text, report.status)
    return text


def render_trend_json(report: TrendReport, indent: int = 2) -> str:
    payload = report.to_dict()
    payload["generated_at"] = datetime.now(timezone.utc).isoformat()
    return json.dumps(payload, indent=indent)
