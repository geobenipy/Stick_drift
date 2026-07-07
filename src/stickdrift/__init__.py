"""stickdrift - detect gimbal stick drift on USB FPV controllers.

Typical use::

    from stickdrift import PygameBackend, record, analyze, render_text

    backend = PygameBackend(index=0)
    recording = record(backend, duration=5.0, rate=100.0)
    report = analyze(recording)
    print(render_text(report))
"""

from .acquisition import (
    Backend,
    ControllerError,
    ControllerInfo,
    PygameBackend,
    Recording,
    SyntheticBackend,
    record,
    record_monitor,
)
from .analysis import (
    AxisResult,
    AxisStatistics,
    AxisTrend,
    DriftReport,
    DriftThresholds,
    Status,
    TrendReport,
    analyze,
    analyze_axis,
    analyze_trend,
)
from .report import (
    render_json,
    render_text,
    render_trend_json,
    render_trend_text,
)

__version__ = "1.0.0"

__all__ = [
    "Backend",
    "ControllerError",
    "ControllerInfo",
    "PygameBackend",
    "Recording",
    "SyntheticBackend",
    "record",
    "record_monitor",
    "AxisResult",
    "AxisStatistics",
    "AxisTrend",
    "DriftReport",
    "DriftThresholds",
    "Status",
    "TrendReport",
    "analyze",
    "analyze_axis",
    "analyze_trend",
    "render_json",
    "render_text",
    "render_trend_json",
    "render_trend_text",
    "__version__",
]
