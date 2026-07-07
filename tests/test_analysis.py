import math

import pytest

from stickdrift import (
    DriftThresholds,
    Status,
    SyntheticBackend,
    analyze,
    record,
)
from stickdrift.analysis import analyze_axis


def _line(n, dt, gen):
    times = [i * dt for i in range(n)]
    values = [gen(t, i) for i, t in enumerate(times)]
    return times, values


def test_clean_axis_passes():
    times, values = _line(500, 0.01, lambda t, i: 0.0)
    result = analyze_axis(0, "Roll", times, values, DriftThresholds())
    assert result.status is Status.OK
    assert result.recommended_deadzone == 0.0


def test_static_offset_fails():
    times, values = _line(500, 0.01, lambda t, i: 0.08)
    result = analyze_axis(0, "Roll", times, values, DriftThresholds())
    assert result.status is Status.FAIL
    assert result.recommended_deadzone >= 0.08


def test_offset_ignored_for_non_centering_axis():
    th = DriftThresholds(non_centering={2})
    times, values = _line(500, 0.01, lambda t, i: -1.0)
    result = analyze_axis(2, "Throttle", times, values, th)
    assert result.status is Status.OK
    assert result.centre_checked is False


def test_creep_is_detected():
    # 0.1 units/second over 5 s = 0.5 total, well past the fail limit.
    times, values = _line(500, 0.01, lambda t, i: 0.1 * t)
    result = analyze_axis(3, "Yaw", times, values, DriftThresholds())
    assert result.status is Status.FAIL
    assert any("creep" in r for r in result.reasons)
    assert result.stats.creep_slope == pytest.approx(0.1, rel=1e-3)


def test_noise_warns():
    th = DriftThresholds()
    # deterministic zig-zag with a known standard deviation between warn/fail
    amp = 0.015
    times, values = _line(500, 0.01, lambda t, i: amp * (1 if i % 2 else -1))
    result = analyze_axis(0, "Roll", times, values, th)
    assert result.status is Status.WARN


def test_end_to_end_synthetic_report():
    backend = SyntheticBackend(
        num_axes=4,
        offsets=[0.06, 0.0, -1.0, 0.0],
        noise=0.001,
        seed=1,
    )
    rec = record(backend, duration=0.5, rate=200.0)
    report = analyze(rec, thresholds=DriftThresholds(non_centering={2}))
    assert len(report.axes) == 4
    assert report.axes[0].status is Status.FAIL   # 0.06 offset
    assert report.axes[2].status is Status.OK      # throttle excluded
    assert report.status is Status.FAIL


def test_short_recording_raises():
    backend = SyntheticBackend(num_axes=2)
    rec = record(backend, duration=0.001, rate=1.0)
    with pytest.raises(ValueError):
        analyze(rec)
