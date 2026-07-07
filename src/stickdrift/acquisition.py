"""Reading axis data from a USB game controller.

FPV transmitters (RadioMaster, TBS, FrSky, Flysky, ...) and Betaflight in
"USB joystick" mode all enumerate as standard HID gamepads. We read their
gimbal axes through pygame's joystick API, which normalises every axis to the
range [-1.0, 1.0] with 0.0 at the mechanical centre.

The module is deliberately backend-agnostic: the analysis code only depends on
the small :class:`Backend` protocol below, so the same pipeline can run against
real hardware (:class:`PygameBackend`) or a reproducible simulator
(:class:`SyntheticBackend`) used by the tests and the ``--demo`` mode.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import List, Optional, Protocol, Sequence, Tuple


class ControllerError(RuntimeError):
    """Raised when a controller cannot be found or read."""


@dataclass(frozen=True)
class ControllerInfo:
    """Static description of a connected controller."""

    index: int
    name: str
    guid: str
    num_axes: int
    num_buttons: int

    def summary(self) -> str:
        return (
            f"[{self.index}] {self.name} "
            f"({self.num_axes} axes, {self.num_buttons} buttons)"
        )


class Backend(Protocol):
    """Minimal interface an acquisition source has to provide."""

    @property
    def info(self) -> ControllerInfo: ...

    def read(self) -> Tuple[float, ...]:
        """Return the current value of every axis, each in [-1.0, 1.0]."""


class PygameBackend:
    """Read a physical controller through pygame's joystick subsystem."""

    def __init__(self, index: int = 0) -> None:
        try:
            import pygame  # imported lazily so the package stays importable
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise ControllerError(
                "pygame is required to talk to a physical controller. "
                "Install it with 'pip install pygame'."
            ) from exc

        self._pygame = pygame
        pygame.init()
        pygame.joystick.init()

        count = pygame.joystick.get_count()
        if count == 0:
            raise ControllerError(
                "No USB controller detected. Plug the transmitter in, make "
                "sure it is in USB Joystick / Game Controller mode, then retry."
            )
        if not 0 <= index < count:
            raise ControllerError(
                f"Controller index {index} is out of range (found {count})."
            )

        self._joystick = pygame.joystick.Joystick(index)
        self._joystick.init()
        self._info = ControllerInfo(
            index=index,
            name=self._joystick.get_name(),
            guid=self._joystick.get_guid(),
            num_axes=self._joystick.get_numaxes(),
            num_buttons=self._joystick.get_numbuttons(),
        )

    @property
    def info(self) -> ControllerInfo:
        return self._info

    def read(self) -> Tuple[float, ...]:
        # pygame only updates axis state after the event queue is pumped.
        self._pygame.event.pump()
        return tuple(
            self._joystick.get_axis(i) for i in range(self._info.num_axes)
        )

    def close(self) -> None:
        self._pygame.joystick.quit()
        self._pygame.quit()

    @staticmethod
    def list_controllers() -> List[ControllerInfo]:
        """Enumerate every connected controller without keeping it open."""
        try:
            import pygame
        except ImportError as exc:  # pragma: no cover
            raise ControllerError(
                "pygame is required. Install it with 'pip install pygame'."
            ) from exc

        pygame.init()
        pygame.joystick.init()
        found = []
        for i in range(pygame.joystick.get_count()):
            js = pygame.joystick.Joystick(i)
            js.init()
            found.append(
                ControllerInfo(
                    index=i,
                    name=js.get_name(),
                    guid=js.get_guid(),
                    num_axes=js.get_numaxes(),
                    num_buttons=js.get_numbuttons(),
                )
            )
            js.quit()
        pygame.joystick.quit()
        pygame.quit()
        return found


class SyntheticBackend:
    """A software controller with configurable, reproducible drift.

    Useful for demos, CI and validating the detector against a known ground
    truth. Each axis is described by a resting offset, gaussian noise and a
    linear creep so that every failure mode has a controllable counterpart.
    """

    def __init__(
        self,
        num_axes: int = 4,
        offsets: Optional[Sequence[float]] = None,
        noise: float = 0.002,
        creep: Optional[Sequence[float]] = None,
        seed: int = 0,
        name: str = "Synthetic Controller",
    ) -> None:
        self._num_axes = num_axes
        self._offsets = list(offsets) if offsets is not None else [0.0] * num_axes
        self._creep = list(creep) if creep is not None else [0.0] * num_axes
        self._noise = noise
        self._rng = random.Random(seed)
        self._start = time.perf_counter()
        self._info = ControllerInfo(
            index=0,
            name=name,
            guid="synthetic-0000",
            num_axes=num_axes,
            num_buttons=0,
        )

    @property
    def info(self) -> ControllerInfo:
        return self._info

    def read(self) -> Tuple[float, ...]:
        elapsed = time.perf_counter() - self._start
        values = []
        for axis in range(self._num_axes):
            base = self._offsets[axis] + self._creep[axis] * elapsed
            base += self._rng.gauss(0.0, self._noise)
            values.append(max(-1.0, min(1.0, base)))
        return tuple(values)


@dataclass
class Recording:
    """A time series of synchronous axis samples."""

    info: ControllerInfo
    times: List[float] = field(default_factory=list)
    samples: List[Tuple[float, ...]] = field(default_factory=list)

    @property
    def duration(self) -> float:
        if len(self.times) < 2:
            return 0.0
        return self.times[-1] - self.times[0]

    @property
    def rate(self) -> float:
        if self.duration <= 0:
            return 0.0
        return (len(self.times) - 1) / self.duration

    def axis(self, index: int) -> List[float]:
        return [row[index] for row in self.samples]


def record(
    backend: Backend,
    duration: float,
    rate: float = 100.0,
    on_progress=None,
) -> Recording:
    """Sample every axis of ``backend`` for ``duration`` seconds.

    ``rate`` is the target samples-per-second. The loop is self-correcting: it
    sleeps until the next scheduled tick instead of a fixed delay, so a slow
    read does not drag the effective sample rate down over time.
    """

    if duration <= 0:
        raise ValueError("duration must be positive")
    if rate <= 0:
        raise ValueError("rate must be positive")

    info = backend.info
    rec = Recording(info=info)
    interval = 1.0 / rate
    start = time.perf_counter()
    next_tick = start
    n_target = max(1, int(round(duration * rate)))

    for i in range(n_target):
        now = time.perf_counter()
        if now < next_tick:
            time.sleep(next_tick - now)
        stamp = time.perf_counter()
        try:
            values = backend.read()
        except Exception as exc:  # pragma: no cover - hardware dependent
            raise ControllerError(f"Lost contact with the controller: {exc}") from exc

        rec.times.append(stamp - start)
        rec.samples.append(values)
        if on_progress is not None:
            on_progress((i + 1) / n_target)
        next_tick += interval

    return rec


def record_monitor(
    backend: Backend,
    duration: float,
    rate: float = 100.0,
    window_seconds: float = 15.0,
    on_window=None,
) -> Recording:
    """Sample continuously and fire ``on_window`` at each window boundary.

    Same sampling loop as :func:`record`, but keeps one uninterrupted timeline
    and calls ``on_window(window_index, recording)`` every ``window_seconds``
    so a caller can show a live view of how the drift is developing. The full
    :class:`Recording` is returned for the final analysis.
    """

    if duration <= 0:
        raise ValueError("duration must be positive")
    if rate <= 0:
        raise ValueError("rate must be positive")
    if window_seconds <= 0:
        raise ValueError("window_seconds must be positive")

    rec = Recording(info=backend.info)
    interval = 1.0 / rate
    start = time.perf_counter()
    next_tick = start
    n_target = max(1, int(round(duration * rate)))
    next_edge = window_seconds
    window_index = 0

    for _ in range(n_target):
        now = time.perf_counter()
        if now < next_tick:
            time.sleep(next_tick - now)
        stamp = time.perf_counter()
        try:
            values = backend.read()
        except Exception as exc:  # pragma: no cover - hardware dependent
            raise ControllerError(f"Lost contact with the controller: {exc}") from exc

        elapsed = stamp - start
        rec.times.append(elapsed)
        rec.samples.append(values)

        if elapsed >= next_edge:
            window_index += 1
            if on_window is not None:
                on_window(window_index, rec)
            while elapsed >= next_edge:
                next_edge += window_seconds
        next_tick += interval

    return rec
