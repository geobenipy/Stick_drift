# stickdrift

A small, dependency-light framework for detecting **gimbal stick drift** on
FPV drone transmitters connected over USB. Plug the controller in, run one
command, and get a clear pass/warn/fail report per axis together with a
suggested deadzone.

FPV radios (RadioMaster, TBS, FrSky, Flysky, ...) and flight controllers in
"USB joystick" mode enumerate as ordinary HID gamepads, so no vendor tooling
is required.

## What it measures

For every axis, with the sticks released, the tool reports three independent
symptoms of a worn or failing gimbal:

| Metric        | Meaning                                              |
|---------------|------------------------------------------------------|
| **offset**    | how far the released stick rests from true centre    |
| **noise**     | short-term jitter (standard deviation) while at rest |
| **creep**     | slow linear drift over the whole recording           |

All values are normalised to the axis' full travel (`0.02` = 2%). The centre
check is skipped for non-self-centring axes such as throttle.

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

Run a 5-second drift test on the first controller:

```bash
stickdrift test
```

Useful options:

```bash
stickdrift test -i 1 -d 10 --non-centering 2      # controller 1, 10 s, throttle on axis 2
stickdrift test --labels "Roll,Pitch,Thr,Yaw"      # nicer axis names
stickdrift test -o report.json                      # save a JSON report
stickdrift test --demo                              # simulated worn gimbal, no hardware
```

The process exit code is `0` for PASS, `1` for WARN and `2` for FAIL, so it
drops straight into CI or a QA checklist.

## Library API

```python
from stickdrift import PygameBackend, record, analyze, render_text

backend = PygameBackend(index=0)
recording = record(backend, duration=5.0, rate=100.0)
report = analyze(recording)
print(render_text(report))
print(report.status)          # Status.OK / WARN / FAIL
```

Every threshold lives in `DriftThresholds` and can be overridden per project.

## How it works

1. **Acquisition** (`acquisition.py`) samples each axis at a fixed rate through
   a self-correcting timer. A `SyntheticBackend` provides reproducible ground
   truth for tests and the `--demo` mode.
2. **Analysis** (`analysis.py`) computes mean, standard deviation, peak-to-peak
   and a least-squares creep slope per axis, then classifies each against the
   thresholds.
3. **Reporting** (`report.py`) renders a readable text summary or a JSON
   document for archiving.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

## License

MIT
