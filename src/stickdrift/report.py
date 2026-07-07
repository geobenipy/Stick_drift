"""Human-readable and machine-readable rendering of a drift report."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from .analysis import DriftReport, Status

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
