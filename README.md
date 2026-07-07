# stickdrift

A small, dependency-light framework for detecting **gimbal stick drift** on
FPV drone transmitters connected over USB. Plug the controller in, run one
command, and get a clear pass/warn/fail report per axis together with a
suggested deadzone.

FPV radios (RadioMaster, TBS, FrSky, Flysky, ...) and flight controllers in
"USB joystick" mode enumerate as ordinary HID gamepads, so no vendor tooling
is required.

## What it measures

Stick drift comes in two timescales, and the tool has a mode for each.

**Instant drift** (`stickdrift test`) — with the sticks released, it reports
three symptoms that are visible immediately:

| Metric        | Meaning                                              |
|---------------|------------------------------------------------------|
| **offset**    | how far the released stick rests from true centre    |
| **noise**     | short-term jitter (standard deviation) while at rest |
| **creep**     | linear drift over the recording window               |

**Developing drift** (`stickdrift monitor`) — some faults only appear over
minutes: the electronics warm up (thermal drift, common on potentiometer
gimbals), or a worn gimbal slowly wanders. This mode records for minutes,
splits the recording into time windows, and reports a **drift rate in
units/minute** plus a per-axis trend, so you can see whether the resting
value grows over time.

All values are normalised to the axis' full travel (`0.02` = 2%). The centre
check is skipped for non-self-centring axes such as throttle.

### Measurement protocol

For a meaningful result, treat it like a bench measurement:

1. Put the transmitter into USB Joystick / Game Controller mode.
2. For developing/thermal drift, **let it run 2–3 minutes first** so it
   reaches its working temperature, then start `monitor`.
3. Release both sticks and do not touch the controller during the recording.
4. A longer run gives a cleaner drift-rate estimate; very short runs can
   extrapolate ordinary noise into an apparent trend.

## Install

```bash
pip install -e .
```

The only runtime dependency is `pygame` (used to read the controller).

## Usage

List connected controllers:

```bash
stickdrift list
```

Run an instant drift test on the first controller (15 s by default):

```bash
stickdrift test
```

Watch for drift that develops over time (2 minutes in 15 s windows by default):

```bash
stickdrift monitor
```

Useful options:

```bash
stickdrift test -i 1 -d 30 --non-centering 2       # controller 1, 30 s, throttle on axis 2
stickdrift test --labels "Roll,Pitch,Thr,Yaw"       # nicer axis names
stickdrift test -o report.json                       # save a JSON report
stickdrift test --demo                               # simulated worn gimbal, no hardware

stickdrift monitor -d 300 -w 30                      # 5 min run, 30 s windows
stickdrift monitor --demo -d 12 -w 3                 # simulated warm-up, no hardware
```

The process exit code is `0` for PASS, `1` for WARN and `2` for FAIL, so it
drops straight into CI or a QA checklist.

## Library API

```python
from stickdrift import PygameBackend, record, analyze, render_text

backend = PygameBackend(index=0)
recording = record(backend, duration=15.0, rate=100.0)
report = analyze(recording)
print(render_text(report))
print(report.status)          # Status.OK / WARN / FAIL
```

Long-run trend analysis works the same way:

```python
from stickdrift import PygameBackend, record_monitor, analyze_trend, render_trend_text

backend = PygameBackend(index=0)
recording = record_monitor(backend, duration=300.0, rate=50.0, window_seconds=30.0)
report = analyze_trend(recording, window_seconds=30.0)
print(render_trend_text(report))
for axis in report.axes:
    print(axis.label, axis.drift_rate, "units/min")
```

Every threshold lives in `DriftThresholds` and can be overridden per project.

## How it works

1. **Acquisition** (`acquisition.py`) samples each axis at a fixed rate through
   a self-correcting timer. `record_monitor` keeps one continuous timeline and
   fires a callback at each window boundary for the live view. A
   `SyntheticBackend` provides reproducible ground truth for tests and the
   `--demo` modes.
2. **Analysis** (`analysis.py`) computes mean, standard deviation, peak-to-peak
   and a least-squares creep slope per axis for the instant report, and a
   windowed drift rate (units/minute) for the long-run trend.
3. **Reporting** (`report.py`) renders a readable text summary or a JSON
   document for archiving.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

## License

MIT
