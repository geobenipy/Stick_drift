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
)
from .analysis import (
    AxisResult,
    AxisStatistics,
    DriftReport,
    DriftThresholds,
    Status,
    analyze,
    analyze_axis,
)
from .report import render_json, render_text

__version__ = "1.0.0"

__all__ = [
    "Backend",
    "ControllerError",
    "ControllerInfo",
    "PygameBackend",
    "Recording",
    "SyntheticBackend",
    "record",
    "AxisResult",
    "AxisStatistics",
    "DriftReport",
    "DriftThresholds",
    "Status",
    "analyze",
    "analyze_axis",
    "render_json",
    "render_text",
    "__version__",
]
