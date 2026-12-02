"""The run loop: launch CS2 on the benchmark map, record the measured part, close it, again.

Each run is a fresh launch, because the map runs once when it loads and Frametrace can't send
CS2 console commands (no -netconport: it isn't anti-cheat safe). One run takes about 2.5 min
with loading.

    1. CS2 must be closed. Follow game/csgo/console.log from its current end.
    2. steam -applaunch 730 -condebug +map_workshop <id>
    3. "ready" (the camera takes over): start a marked recording.
    4. "start" ... sections ... "end": note each marker's time on the capture clock. CS2 must
       stay the window in front: in the background it slows itself down (to about 40 FPS).
    5. Finish the recording with that window: Frametrace keeps only the frames inside it and
       works out each section's numbers.
    6. Close CS2 with a normal window close, wait, cool down, next run. A failed run is thrown
       away and run again, so the bundle still has the runs asked for.

At the end the runs are bundled, so the captures list shows them as one row of N runs.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path

from frametrace.extension import ExtensionError, Section, Window

from . import markers

APP_ID = "730"
EXE = "cs2.exe"
LOG = Path("game") / "csgo" / "console.log"


class RunFailed(RuntimeError):
    """This run went wrong; the next one may not."""


class Stop(RunFailed):
    """No further run would go differently: the queue stops."""


class Stuck(Stop):
    """CS2 won't close: no further run can start."""


def in_front(host) -> str | None:
    """The program in front when it isn't CS2, or None when CS2 is, or when it can't be told
    (no window in front, or a Frametrace from before Host.foreground)."""
    foreground = getattr(host, "foreground", None)
    front = foreground() if foreground else None
    return front if front and front.lower() != EXE else None


@dataclass
class Plan:
    workshop_id: str
    runs: int = 5
    map_name: str | None = markers.MAP  # CS2 goes back to the menu without it (2026-12-02)
    load_timeout_s: float = 300  # launch to "ready": loading, a Workshop download, shaders
    start_timeout_s: float = 60  # "ready" to "start" (14 s on version 1)
    marker_timeout_s: float = 120  # longest gap between two markers once the run started
    close_timeout_s: float = 90
    cooldown_s: float = 15
    label: str | None = None
    bundle: bool = True
    max_failures: int = 2  # failed runs in a row before the queue stops
    retries: int = 2  # failed runs that are run again, in all

    def launch_args(self) -> list[str]:
        args = ["-condebug", "+map_workshop", self.workshop_id]
        return args + [self.map_name] if self.map_name else args


@dataclass
class Done:
    folder: Path
    result: dict
    version: int | None
    marker_lag_s: list[float] = field(default_factory=list)


def cs2_log(host) -> Path:
    folder = host.steam_app_dir(APP_ID)
    if folder is None:
        raise RunFailed("CS2 isn't installed in any Steam library Frametrace can find.")
    return folder / LOG


class Watch:
    """The map's markers as CS2 writes them, and whether CS2 is still running."""

    CHECK_S = 2.0  # how often to check that CS2 still runs

    def __init__(self, host, log_path: Path):
        self.host = host
        self.tail = host.tail(log_path)
        self.seen_running = False
        self.measuring = False  # from "start": CS2 must be in front
        self._checked = 0.0

    def _alive(self) -> None:
        now = time.monotonic()
        if now - self._checked < self.CHECK_S:
            return
        self._checked = now
        if self.host.running(EXE):
            self.seen_running = True
        elif self.seen_running:
            raise RunFailed("CS2 closed during the run.")
        if self.measuring:
            self.check_front()

    def check_front(self) -> None:
        front = in_front(self.host)
        if front:
            raise RunFailed(
                f"CS2 wasn't the window in front ({front} was), and in the background CS2 "
                "slows itself down. Leave CS2 in front until the runs finish."
            )

    def next(self, want, timeout: float, what: str) -> markers.Marker:
        """The next marker want() accepts; every other marker goes to self.other."""
        deadline = time.monotonic() + timeout
        while True:
            self._alive()
            left = deadline - time.monotonic()
            if left <= 0:
                raise RunFailed(f"No {what} from the map within {timeout:.0f} s.")
            line = self.tail.next_line(min(left, 1.0))
            if line is None:
                continue
            m = markers.parse(line.text, line.t)
            if m is None:
                continue
            if want(m):
                return m


def one_run(host, plan: Plan, log_path: Path) -> Done:
    """Launch, record and close one run. CS2 is closed again afterwards, whatever happened."""
    if host.running(EXE):
        raise Stuck("CS2 is still running from the run before.")
    watch = Watch(host, log_path)
    host.steam_launch(APP_ID, plan.launch_args())
    cap = None
    try:
        ready = watch.next(
            lambda m: m.is_map("ready") or m.is_map("start"), plan.load_timeout_s, "ready marker"
        )
        if ready.event == "start":
            raise Stop(
                "The map started without a ready marker: it's an older build. "
                "Update the Workshop item (version 1 or later)."
            )
        cap = host.capture(EXE, benchmark=f"Frametrace Mirage v{ready.version or 0}")
        try:
            cap.start()
        except ExtensionError as e:
            raise RunFailed(f"The recording didn't start: {e}") from e
        front = in_front(host)
        if front:
            host.say(f"CS2 isn't the window in front ({front} is): click into CS2 before the "
                     "measuring starts, or this run is thrown away.")  # fmt: skip
        start = watch.next(lambda m: m.is_map("start"), plan.start_timeout_s, "start marker")
        watch.measuring = True
        watch.check_front()
        open_: dict[str, markers.Marker] = {}
        sections: list[Section] = []

        def section(m: markers.Marker) -> bool:
            if m.is_map("end"):
                return True
            if m.section and m.event == "start":
                open_[m.section] = m
            elif m.section and m.event == "end" and m.section in open_:
                s = open_.pop(m.section)
                sections.append(Section(m.section, s.name, s.t, m.t))
            return False

        end = watch.next(section, plan.marker_timeout_s, "next marker")
        if not sections:
            raise RunFailed("The map marked no sections.")
        try:
            folder, result = cap.finish(Window(start.t, end.t, sections))
        except ExtensionError as e:
            cap = None  # finish() already stopped it
            raise RunFailed(f"The capture failed: {e}") from e
        cap = None
        return Done(folder, result, ready.version)
    finally:
        if cap is not None:
            cap.discard()
        if not host.close(EXE, plan.close_timeout_s):
            raise Stuck(
                f"CS2 didn't close within {plan.close_timeout_s:.0f} s. Close it, then run again."
            )


def run_all(host, plan: Plan) -> list[Done]:
    if host.running(EXE):
        raise RunFailed("Close CS2 first: every run starts it fresh.")
    log_path = cs2_log(host)
    try:
        host.presentmon_exe()  # PresentMon is there and may record, before CS2 starts
    except (ExtensionError, OSError) as e:
        raise RunFailed(str(e)) from e
    done: list[Done] = []
    failures = 0  # in a row
    retries = plan.retries
    while len(done) < plan.runs:
        host.check()
        n = len(done) + 1
        again = " again" if failures else ""
        host.say(f"Run {n} of {plan.runs}{again}: starting CS2.")
        try:
            d = one_run(host, plan, log_path)
        except RunFailed as e:
            failures += 1
            host.say(f"Run {n} failed: {e}")
            if isinstance(e, Stop):
                break
            if failures >= plan.max_failures:
                host.say(f"Stopping after {failures} failed runs in a row.")
                break
            if retries <= 0:
                host.say(f"Stopping: {plan.retries} failed runs were run again already.")
                break
            retries -= 1
        else:
            failures = 0
            done.append(d)
            host.say(f"Run {n}: {line(d.result)}")
        if len(done) < plan.runs:
            host.sleep(plan.cooldown_s)
    if done and plan.bundle and len(done) > 1:
        host.bundle([d.folder for d in done], label=plan.label)
    elif done and plan.label:
        host.save_user([d.folder for d in done], label=plan.label)
    if len(done) > 1:
        for text in spread(done):
            host.say(text)
    return done


# --- what the console says ----------------------------------------------------------------


def line(result: dict) -> str:
    st = result["analysis"]["stats"]
    parts = [f"{st['avg_fps']:.1f} FPS average", f"1% low {st['p1_fps']:.1f}"]
    parts += [
        f"{s['name']} {s['avg_fps']:.1f}" for s in result.get("sections") or [] if s.get("frames")
    ]
    return ", ".join(parts)


def _pct(values: list[float]) -> float:
    mean = statistics.fmean(values)
    return 100 * (max(values) - min(values)) / mean if mean else 0.0


def spread(done: list[Done]) -> list[str]:
    """How far apart the runs are: (max - min) / mean, the number that says whether the map
    is repeatable enough to measure one setting's cost (Compare's noise band is 1% for the
    average and 3% for 1% lows). Each section's length shows how evenly the markers came."""
    stats = [d.result["analysis"]["stats"] for d in done]
    avg = _pct([s["avg_fps"] for s in stats])
    low = _pct([s["p1_fps"] for s in stats])
    low01 = _pct([s["p01_fps"] for s in stats])
    head = f"Spread over {len(done)} runs: average {avg:.1f}%, 1% low {low:.1f}%"
    out = [f"{head}, 0.1% low {low01:.1f}%"]
    by_id: dict[str, list[dict]] = {}
    for d in done:
        for s in d.result.get("sections") or []:
            if s.get("frames"):
                by_id.setdefault(s["id"], []).append(s)
    for sid, secs in by_id.items():
        if len(secs) != len(done):
            continue
        lengths = [s["end_s"] - s["start_s"] for s in secs]
        out.append(
            f"  section {sid} {secs[0]['name']}: "
            f"average {_pct([s['avg_fps'] for s in secs]):.1f}%, "
            f"1% low {_pct([s['p1_fps'] for s in secs]):.1f}%, "
            f"{statistics.fmean(lengths):.2f} s long "
            f"(runs differ by {max(lengths) - min(lengths):.3f} s)"
        )
    return out
