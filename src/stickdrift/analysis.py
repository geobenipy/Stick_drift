"""Stick-drift detection and per-axis statistics.

All axis values are in pygame's normalised range [-1.0, 1.0], so a metric of
0.02 corresponds to 1% of an axis' full travel. Two independent symptoms are
evaluated for every axis:

* **Centre offset** – how far the released stick rests from the true centre.
  Only meaningful for self-centring axes (roll, pitch, yaw); a throttle stick
  rests at an extreme, so it can be excluded from this check.
* **Instability** – how much the reading moves *while the stick is at rest*.
  This is split into short-term ``noise`` (standard deviation) and slow
  ``creep`` (a linear trend over the recording). Both apply to every axis,
  because a healthy potentiometer is quiet and stationary regardless of where
  it rests.

The thresholds below are conservative defaults gathered from typical Hall and
potentiometer gimbals; they are plain data and meant to be tuned per project.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Sequence, Set


class Status(Enum):
    """Verdict for a single axis or for the whole controller."""

    OK = "OK"
    WARN = "WARN"
    FAIL = "FAIL"

    @property
    def rank(self) -> int:
        return {"OK": 0, "WARN": 1, "FAIL": 2}[self.value]


@dataclass(frozen=True)
class DriftThresholds:
    """Pass/warn/fail boundaries, all in normalised axis units."""

    offset_warn: float = 0.020
    offset_fail: float = 0.050
    noise_warn: float = 0.010
    noise_fail: float = 0.030
    creep_warn: float = 0.020
    creep_fail: float = 0.050
    # Axes whose resting centre should not be checked (e.g. throttle).
    non_centering: Set[int] = field(default_factory=set)


@dataclass
class AxisStatistics:
    """Descriptive statistics of one axis while the stick was at rest."""

    index: int
    n: int
    mean: float
    std: float
    minimum: float
    maximum: float
    peak_to_peak: float
    creep_slope: float  # units per second
    creep_total: float  # slope projected over the whole recording

    def to_dict(self) -> Dict[str, float]:
        return {
            "index": self.index,
            "n": self.n,
            "mean": self.mean,
            "std": self.std,
            "min": self.minimum,
            "max": self.maximum,
            "peak_to_peak": self.peak_to_peak,
            "creep_slope": self.creep_slope,
            "creep_total": self.creep_total,
        }


@dataclass
class AxisResult:
    """Statistics plus verdict and recommended deadzone for one axis."""

    label: str
    stats: AxisStatistics
    status: Status
    reasons: List[str]
    recommended_deadzone: float
    centre_checked: bool

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "status": self.status.value,
            "reasons": self.reasons,
            "recommended_deadzone": self.recommended_deadzone,
            "centre_checked": self.centre_checked,
            "stats": self.stats.to_dict(),
        }


@dataclass
class DriftReport:
    """Aggregated result across every axis."""

    controller: str
    guid: str
    duration: float
    rate: float
    thresholds: DriftThresholds
    axes: List[AxisResult]

    @property
    def status(self) -> Status:
        worst = Status.OK
        for axis in self.axes:
            if axis.status.rank > worst.rank:
                worst = axis.status
        return worst

    def to_dict(self) -> dict:
        return {
            "controller": self.controller,
            "guid": self.guid,
            "duration_s": self.duration,
            "sample_rate_hz": self.rate,
            "overall_status": self.status.value,
            "thresholds": {
                "offset_warn": self.thresholds.offset_warn,
                "offset_fail": self.thresholds.offset_fail,
                "noise_warn": self.thresholds.noise_warn,
                "noise_fail": self.thresholds.noise_fail,
                "creep_warn": self.thresholds.creep_warn,
                "creep_fail": self.thresholds.creep_fail,
                "non_centering": sorted(self.thresholds.non_centering),
            },
            "axes": [axis.to_dict() for axis in self.axes],
        }


# Guessed labels for the common AETR channel order. Purely cosmetic: the axis
# index is authoritative, the label is only there to make reports readable.
DEFAULT_LABELS = ("Roll (A)", "Pitch (E)", "Throttle (T)", "Yaw (R)")


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _std(values: Sequence[float], mean: float) -> float:
    if len(values) < 2:
        return 0.0
    var = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    return math.sqrt(var)


def _linfit_slope(times: Sequence[float], values: Sequence[float]) -> float:
    """Least-squares slope of ``values`` against ``times`` (units per second)."""

    n = len(values)
    if n < 2:
        return 0.0
    t_mean = _mean(times)
    v_mean = _mean(values)
    denom = sum((t - t_mean) ** 2 for t in times)
    if denom == 0.0:
        return 0.0
    num = sum((t - t_mean) * (v - v_mean) for t, v in zip(times, values))
    return num / denom


def analyze_axis(
    index: int,
    label: str,
    times: Sequence[float],
    values: Sequence[float],
    thresholds: DriftThresholds,
) -> AxisResult:
    """Score a single axis against the thresholds."""

    if len(values) < 2:
        raise ValueError("need at least two samples to analyse an axis")

    mean = _mean(values)
    std = _std(values, mean)
    minimum = min(values)
    maximum = max(values)
    slope = _linfit_slope(times, values)
    span = times[-1] - times[0] if len(times) >= 2 else 0.0

    stats = AxisStatistics(
        index=index,
        n=len(values),
        mean=mean,
        std=std,
        minimum=minimum,
        maximum=maximum,
        peak_to_peak=maximum - minimum,
        creep_slope=slope,
        creep_total=slope * span,
    )

    reasons: List[str] = []
    status = Status.OK

    def escalate(new: Status) -> None:
        nonlocal status
        if new.rank > status.rank:
            status = new

    centre_checked = index not in thresholds.non_centering
    offset = abs(mean)
    if centre_checked:
        if offset >= thresholds.offset_fail:
            escalate(Status.FAIL)
            reasons.append(f"centre offset {offset:.4f} exceeds fail limit")
        elif offset >= thresholds.offset_warn:
            escalate(Status.WARN)
            reasons.append(f"centre offset {offset:.4f} exceeds warn limit")

    if std >= thresholds.noise_fail:
        escalate(Status.FAIL)
        reasons.append(f"noise {std:.4f} exceeds fail limit")
    elif std >= thresholds.noise_warn:
        escalate(Status.WARN)
        reasons.append(f"noise {std:.4f} exceeds warn limit")

    creep = abs(stats.creep_total)
    if creep >= thresholds.creep_fail:
        escalate(Status.FAIL)
        reasons.append(f"creep {creep:.4f} over {span:.1f}s exceeds fail limit")
    elif creep >= thresholds.creep_warn:
        escalate(Status.WARN)
        reasons.append(f"creep {creep:.4f} over {span:.1f}s exceeds warn limit")

    if not reasons:
        reasons.append("within tolerance")

    # A deadzone that covers the offset plus a few sigma of noise removes the
    # visible drift without eating more travel than necessary.
    deadzone = 0.0
    if centre_checked:
        deadzone = offset + 3.0 * std
    recommended = math.ceil(deadzone * 1000) / 1000  # round up to 0.1%

    return AxisResult(
        label=label,
        stats=stats,
        status=status,
        reasons=reasons,
        recommended_deadzone=recommended,
        centre_checked=centre_checked,
    )


def analyze(recording, thresholds: Optional[DriftThresholds] = None,
            labels: Optional[Sequence[str]] = None) -> DriftReport:
    """Analyse every axis of a :class:`~stickdrift.acquisition.Recording`."""

    thresholds = thresholds or DriftThresholds()
    if len(recording.samples) < 2:
        raise ValueError(
            "recording is too short to analyse; increase the test duration"
        )

    n_axes = recording.info.num_axes
    results: List[AxisResult] = []
    for i in range(n_axes):
        if labels and i < len(labels):
            label = labels[i]
        elif i < len(DEFAULT_LABELS):
            label = DEFAULT_LABELS[i]
        else:
            label = f"Axis {i}"
        results.append(
            analyze_axis(i, label, recording.times, recording.axis(i), thresholds)
        )

    return DriftReport(
        controller=recording.info.name,
        guid=recording.info.guid,
        duration=recording.duration,
        rate=recording.rate,
        thresholds=thresholds,
        axes=results,
    )
