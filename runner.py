"""The run loop: launch CS2 on the benchmark map and record runs until there are enough.

Version 2 of the map (2026-12-02) repeats itself: at its end marker it loads itself again, which
makes CS2 print its VProf report (vprof.py) and starts the next run. So one CS2 launch gives
every run:

    1. CS2 must be closed. Follow game/csgo/console.log from its current end, on a thread of its
       own, so each line is stamped when CS2 writes it.
    2. steam -applaunch 730 -condebug +map_workshop <id> frametrace_mirage
    3. "VProfLite started." (the map loading): start a marked recording, so it covers every
       second CS2's report will cover. Without that line: at "ready".
    4. "ready" (the camera takes over), "start" ... sections ... "end": note each marker's time
       on the capture clock. CS2 must stay the window in front: in the background it slows
       itself down (to about 40 FPS).
    5. The map reloads and CS2 prints its report. Stop the recording (quick) and start the next
       one at once, before the map has loaded again.
    6. After the last run, close CS2 with a normal window close. Only then analyze the
       recordings, so no analysis takes CPU time from a run: Frametrace keeps the frames inside
       each window, works out each section's numbers and keeps CS2's report next to PresentMon
       over the same seconds.

A Workshop map the user added to the Map list (maps.py) prints no markers: each run is a launch of
its own, measured whole from "VProfLite started." (the map loading) to CS2's report (the map
unloading at its end), the seconds CS2's own numbers cover (whole_session).

Version 1 of the map doesn't reload, so each run is a launch of its own. A failed run is thrown
away; CS2 is closed and launched again for the runs still missing, so the bundle still has the
runs asked for. Frametrace can't send CS2 console commands (no -netconport: it isn't anti-cheat
safe), so the repeat has to come from the map.

At the end the runs are bundled, so the captures list shows them as one row of N runs.
"""

from __future__ import annotations

import queue
import statistics
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from frametrace.extension import ExtensionError, Section, Stopped, Window

from . import markers, vprof

APP_ID = "730"
EXE = "cs2.exe"
LOG = Path("game") / "csgo" / "console.log"
REPEATS = 2  # the first map version that loads itself again at its end marker


class RunFailed(RuntimeError):
    """This run went wrong; the next one may not."""


class Stop(RunFailed):
    """No further run would go differently: the queue stops."""


class LaunchFailed(RunFailed):
    """Steam didn't start CS2: busy, updating it, or signed out. Worth a longer wait."""


class Stuck(Stop):
    """CS2 won't close: no further run can start."""


def in_front(host) -> str | None:
    """The program in front when it isn't CS2, or None when CS2 is, or when it can't be told
    (no window in front, or a Frametrace from before Host.foreground)."""
    foreground = getattr(host, "foreground", None)
    front = foreground() if foreground else None
    return front if front and front.lower() != EXE else None


FOCUS_TRIES = 3


def to_front(host) -> str | None:
    """Bring CS2's window to the front when another window is: CS2 is started by Steam, so
    Windows opens it behind the window you were in (dev PC, 2026-12-02). Frametrace activates
    it as a click in the taskbar would, nothing sent to CS2 (Host.focus). Returns the program
    still in front, or None when CS2 is; a Frametrace without focus() leaves it to the user."""
    front = in_front(host)
    focus = getattr(host, "focus", None)
    tries = 0
    while front and focus and tries < FOCUS_TRIES:
        tries += 1
        focus(EXE)
        host.sleep(0.2)
        front = in_front(host)
    return front


@dataclass
class Plan:
    workshop_id: str
    runs: int = 5
    map_name: str | None = markers.MAP  # CS2 goes back to the menu without it (2026-12-02)
    load_timeout_s: float = 300  # launch to "ready": loading, a Workshop download, shaders
    start_timeout_s: float = 60  # "ready" to "start" (4.5 s in map version 3, 14 s before)
    marker_timeout_s: float = 120  # longest gap between two markers once the run started
    report_timeout_s: float = 20  # "end" to CS2's report (it prints as the map unloads)
    next_timeout_s: float = 90  # "end" to the next run's "ready" when the map reloads (~10 s)
    close_timeout_s: float = 90
    # between two launches: 15 s until 2026-12-03, when a run took 157 s; Steam ignoring a launch
    # that comes too soon is caught by the launch check instead
    cooldown_s: float = 3
    launch_check_s: float = 20  # Steam's launch to CS2's process; then it's asked once more
    per_launch: int | None = None  # runs per CS2 launch with a map that repeats (None: all)
    warmup: bool = False  # after each launch, one run that isn't recorded (a map that repeats)
    label: str | None = None
    bundle: bool = True
    max_failures: int = 2  # failed runs in a row before the queue stops
    retries: int = 2  # failed runs that are run again, in all
    whole: bool = False  # a map without Frametrace's markers: measured from load to its end
    benchmark: str | None = None  # the runs' benchmark tag (a whole map's); None: from markers
    whole_timeout_s: float = 900  # a whole map's load to its report: the longest run there is

    def launch_args(self) -> list[str]:
        args = ["-condebug", "+map_workshop", self.workshop_id]
        return args + [self.map_name] if self.map_name else args


@dataclass
class Recorded:
    """A run recorded and stopped; it's analyzed once CS2 has closed."""

    n: int  # its place among the runs asked for
    cap: object
    window: Window
    version: int
    loop: int  # 1: the first run after CS2 launched
    report: vprof.Report | None = None
    vprof_started: float | None = None  # when CS2 started the profiler its report covers
    benchmark: str | None = None  # its tag when it isn't the Frametrace map's
    whole: bool = False  # measured from the map loading to its report

    def game_report(self) -> dict | None:
        if not self.report:
            return None
        note = vprof.WHOLE_NOTE if self.whole else vprof.NOTE
        return self.report.game_report(self.vprof_started, note)


@dataclass
class Done:
    folder: Path
    result: dict
    version: int | None
    loop: int = 1
    marker_lag_s: list[float] = field(default_factory=list)


def cs2_log(host) -> Path:
    folder = host.steam_app_dir(APP_ID)
    if folder is None:
        raise RunFailed("CS2 isn't installed in any Steam library Frametrace can find.")
    return folder / LOG


class Feed:
    """console.log's new lines, read on a thread of their own: each is stamped when CS2 writes
    it, also while the runner is busy (stopping one recording and starting the next)."""

    def __init__(self, host, path: Path):
        self._tail = host.tail(path)
        self._lines: queue.Queue = queue.Queue()
        self._closed = threading.Event()
        self._error: BaseException | None = None
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        try:
            while not self._closed.is_set():
                line = self._tail.next_line(0.2)
                if line is not None:
                    self._lines.put(line)
        except (Stopped, OSError) as e:  # the user stopped the run, or the log is unreadable
            self._error = e
            self._lines.put(None)

    def get(self, timeout: float):
        """The next line, or None after timeout seconds without one."""
        try:
            line = self._lines.get(timeout=max(timeout, 0.0))
        except queue.Empty:
            return None
        if line is None:
            self._lines.put(None)  # every later call raises too
            raise self._error or Stopped()
        return line

    def close(self) -> None:
        self._closed.set()
        self._thread.join(timeout=2)


class Watch:
    """The map's markers and CS2's profiler lines as CS2 writes them, whether CS2 is still
    running and, while a run is measured, whether it's the window in front."""

    CHECK_S = 2.0  # how often to check that CS2 still runs (and is in front)

    def __init__(self, host, log_path: Path):
        self.host = host
        self.feed = Feed(host, log_path)
        self.seen_running = False
        self.measuring = False  # from "start" to "end": CS2 must be in front
        self.vprof_started: float | None = None  # the last "VProfLite started.", capture clock
        self.on_vprof_start = None  # called when CS2 starts its profiler (a map loading)
        self.reports: deque[vprof.Report] = deque()
        self._pending: deque[markers.Marker] = deque()  # markers read while waiting for a report
        self._report: list[str] | None = None  # the report CS2 is printing
        self._report_t = 0.0
        self._report_last = 0.0  # time.monotonic() of the report's last line
        self._checked = 0.0

    def close(self) -> None:
        self.feed.close()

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

    def _read(self, timeout: float) -> markers.Marker | None:
        """The next line: a marker is returned, a profiler line is taken in."""
        line = self.feed.get(timeout)
        if line is None:
            return None
        body = vprof.text(line.text)
        if body is None:
            return markers.parse(line.text, line.t)
        if body.startswith(vprof.HEADER):
            self._report, self._report_t = [line.text], line.t
            self._report_last = time.monotonic()
        elif body.startswith(vprof.STOPPED):
            self._end_report()
        elif body.startswith(vprof.STARTED):
            self.vprof_started = line.t
            if self.on_vprof_start:
                self.on_vprof_start()
        elif self._report is not None:
            self._report.append(line.text)
            self._report_last = time.monotonic()
        return None

    REPORT_QUIET_S = 2.0  # a report with no line for this long is complete

    def _end_report(self) -> None:
        """The report CS2 has printed is complete ("VProfLite stopped.", or it went quiet)."""
        if self._report is not None:
            report = vprof.parse(self._report, self._report_t)
            if report:
                self.reports.append(report)
        self._report = None

    def next(self, want, timeout: float, what: str) -> markers.Marker:
        """The next marker want() accepts; the others are passed over."""
        while self._pending:
            m = self._pending.popleft()
            if want(m):
                return m
        deadline = time.monotonic() + timeout
        while True:
            self._alive()
            left = deadline - time.monotonic()
            if left <= 0:
                raise RunFailed(f"No {what} from the map within {timeout:.0f} s.")
            m = self._read(min(left, 1.0))
            if m is not None and want(m):
                return m

    def profiler(self, timeout: float) -> float:
        """When CS2 started its profiler (a map loading), on the capture clock; waits for it.
        Markers that come meanwhile are kept for next()."""
        deadline = time.monotonic() + timeout
        while self.vprof_started is None:
            self._alive()
            left = deadline - time.monotonic()
            if left <= 0:
                raise RunFailed(f"The map didn't load within {timeout:.0f} s.")
            m = self._read(min(left, 1.0))
            if m is not None:
                self._pending.append(m)
        return self.vprof_started

    def report(self, timeout: float) -> vprof.Report | None:
        """CS2's report on the run that just ended (it prints as the map unloads), or None after
        timeout seconds without one. Markers that come meanwhile are kept for next()."""
        deadline = time.monotonic() + timeout
        while not self.reports:
            self._alive()
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            m = self._read(min(left, 0.5))
            if m is not None:
                self._pending.append(m)
            quiet = time.monotonic() - self._report_last
            if self._report is not None and quiet >= self.REPORT_QUIET_S:
                self._end_report()  # no "VProfLite stopped." line: what was printed is the report
        return self.reports.popleft()


def _start(host):
    cap = host.capture(EXE)  # tagged with the map's version once it's known (run_all)
    if not hasattr(cap, "stop"):
        raise Stop(
            "This Auto CS2 Benchmark needs a newer Frametrace (recordings that stop and are "
            "analyzed later): run git pull in your Frametrace folder."
        )
    try:
        cap.start()
    except ExtensionError as e:
        raise RunFailed(f"The recording didn't start: {e}") from e
    return cap


def _sections(watch: Watch, plan: Plan) -> tuple[markers.Marker, list[Section]]:
    """The run's sections, up to the map's end marker."""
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
    return end, sections


def whole_session(host, plan: Plan, log_path: Path, out: list[Recorded], n: int) -> None:
    """Launch CS2 on a map without Frametrace's markers and record one run into out, measured
    whole: from CS2 starting its profiler as the map loads to its report as the map unloads at
    its end (Angel's Dust2 disconnects to the main menu). CS2 must be in front all the while.
    CS2 is closed again afterwards, whatever happened."""
    if host.running(EXE):
        raise Stuck("CS2 is still running from the run before.")
    watch = Watch(host, log_path)
    cap = None

    def begin() -> None:
        nonlocal cap
        if cap is None:
            cap = _start(host)

    watch.on_vprof_start = begin  # recording from the moment the map loads
    launch(host, plan)
    try:
        started = watch.profiler(plan.load_timeout_s)
        was = in_front(host)
        front = to_front(host)
        if was and not front:
            host.say(f"CS2 brought to the front ({was} was in front).")
        watch.measuring = True  # measured from the map loading: CS2 must stay in front
        watch.check_front()
        report = watch.report(plan.whole_timeout_s)
        watch.measuring = False
        watch.on_vprof_start = None
        if report is None:
            raise RunFailed(
                f"No report from CS2 within {plan.whole_timeout_s:.0f} s of the map loading: "
                "the map has to end by itself (disconnect or load again) for CS2 to print it."
            )
        try:
            cap.stop()
        except ExtensionError as e:
            raise RunFailed(f"The recording didn't stop: {e}") from e
        out.append(Recorded(n, cap, Window(started, report.t, []), 0, 1, report, started,
                            plan.benchmark, whole=True))  # fmt: skip
        cap = None
        host.say(f"Run {n}: recorded. {own_count(report, whole=True)}")
    finally:
        watch.on_vprof_start = None
        watch.close()
        if cap is not None:
            cap.discard()
        if not host.close(EXE, plan.close_timeout_s):
            raise Stuck(
                f"CS2 didn't close within {plan.close_timeout_s:.0f} s. Close it, then run again."
            )


def session(host, plan: Plan, log_path: Path, wanted: int, out: list[Recorded], n0: int) -> None:
    """Launch CS2 once and record up to `wanted` runs into out: every one of them when the map
    repeats itself (version 2), one with version 1 or a map measured whole (plan.whole). With
    plan.warmup the first run after the launch is run and not recorded. CS2 is closed again
    afterwards, whatever happened; the runs recorded before a failure are kept. n0: the first
    run's number."""
    if plan.whole:
        whole_session(host, plan, log_path, out, n0)
        return
    if host.running(EXE):
        raise Stuck("CS2 is still running from the run before.")
    watch = Watch(host, log_path)
    cap = None
    warming = plan.warmup

    def begin() -> None:  # a recording for the next run, if there's none yet
        nonlocal cap
        if cap is None:
            cap = _start(host)

    watch.on_vprof_start = None if warming else begin
    launch(host, plan)
    try:
        recorded = 0
        loop = 0
        while recorded < wanted:
            loop += 1
            ready = watch.next(
                lambda m: m.is_map("ready") or m.is_map("start"),
                plan.load_timeout_s if loop == 1 else plan.next_timeout_s,
                "ready marker",
            )
            if ready.event == "start":
                raise Stop(
                    "The map started without a ready marker: it's an older build. "
                    "Update the Workshop item (version 1 or later)."
                )
            version = ready.version or 0
            if warming and version < REPEATS:
                host.say(f"Map version {version} doesn't load itself again: no warm-up run.")
                warming = False
            if not warming:
                begin()  # no profiler line before "ready": record from here
            was = in_front(host)
            front = to_front(host)
            if was and not front:
                host.say(f"CS2 brought to the front ({was} was in front).")
            elif front and not warming:
                host.say(f"CS2 isn't the window in front ({front} is): click into CS2 before "
                         "the measuring starts, or this run is thrown away.")  # fmt: skip
            start = watch.next(lambda m: m.is_map("start"), plan.start_timeout_s, "start marker")
            watch.measuring = not warming  # a warm-up isn't measured: the front doesn't matter
            if not warming:
                watch.check_front()
            end, sections = _sections(watch, plan)
            watch.measuring = False
            if warming:
                if watch.report(plan.report_timeout_s) is None:
                    raise RunFailed("The map didn't load itself again after the warm-up run.")
                warming = False
                watch.vprof_started = None
                watch.on_vprof_start = begin
                begin()  # before the map has loaded again, so the recording covers its loading
                host.say("Warm-up run done (not recorded).")
                continue
            if not sections:
                raise RunFailed("The map marked no sections.")
            more = version >= REPEATS and recorded + 1 < wanted
            if not more:
                watch.on_vprof_start = None  # the map may load again: no recording for it
            report = watch.report(plan.report_timeout_s) if version >= REPEATS else None
            started = (
                watch.vprof_started
            )  # this map's profiler start (also when it came after "ready")
            try:
                cap.stop()
            except ExtensionError as e:
                raise RunFailed(f"The recording didn't stop: {e}") from e
            n = n0 + recorded
            out.append(Recorded(n, cap, Window(start.t, end.t, sections), version, loop, report,
                                started))  # fmt: skip
            cap = None
            watch.vprof_started = None
            recorded += 1
            host.say(f"Run {n}: recorded" + (f". {own_count(report)}" if report else "."))
            if not more:
                break
            if report is None:  # no report: the map didn't load again, so no next run comes
                host.say("The map didn't load itself again: CS2 is launched again instead.")
                break
            begin()  # before the map has loaded again, so the recording covers its loading
    finally:
        watch.on_vprof_start = None
        watch.close()
        if cap is not None:
            cap.discard()
        if not host.close(EXE, plan.close_timeout_s):
            raise Stuck(
                f"CS2 didn't close within {plan.close_timeout_s:.0f} s. Close it, then run again."
            )


def started(host, plan: Plan) -> bool:
    """CS2's process appeared within plan.launch_check_s of the launch."""
    waited = 0.0
    while not host.running(EXE):
        if waited >= plan.launch_check_s:
            return False
        host.sleep(0.5)
        waited += 0.5
    return True


def launch(host, plan: Plan) -> None:
    """Start CS2 through Steam. Steam can ignore a launch that comes right after CS2 closed (it
    hasn't seen it go yet), so a launch CS2 doesn't follow is asked once more."""
    host.steam_launch(APP_ID, plan.launch_args())
    if started(host, plan):
        return
    host.say("Steam didn't start CS2: asking again.")
    host.steam_launch(APP_ID, plan.launch_args())
    if not started(host, plan):
        raise LaunchFailed("Steam didn't start CS2, twice. Is Steam running and signed in?")


def ready(host) -> Path:
    """CS2 is closed and PresentMon may record, before anything starts. Returns console.log."""
    if host.running(EXE):
        raise RunFailed("Close CS2 first: every run starts it fresh.")
    log_path = cs2_log(host)
    try:
        host.presentmon_exe()
    except (ExtensionError, OSError) as e:
        raise RunFailed(str(e)) from e
    return log_path


def tag(r: Recorded) -> str:
    return r.benchmark or f"Frametrace Mirage v{r.version}"


def record_launch(
    host, plan: Plan, log_path: Path, n0: int, wanted: int
) -> tuple[list[Done], RunFailed | None]:
    """One CS2 launch of `wanted` runs (the Capture planner's step), each analyzed once CS2 has
    closed. Returns the runs saved and what went wrong, if anything: the runs before a failure
    are kept. CS2 that won't close (Stuck) throws them all away and is raised."""
    recorded: list[Recorded] = []
    error: RunFailed | None = None
    try:
        session(host, plan, log_path, wanted, recorded, n0)
    except Stuck:
        for r in recorded:
            r.cap.discard()
        raise
    except RunFailed as e:
        error = e
    done: list[Done] = []
    for r in recorded:
        try:
            folder, result = r.cap.finish(r.window, game_report=r.game_report())
        except ExtensionError as e:
            error = error or RunFailed(f"The capture failed: {e}")
            continue
        host.save_user([folder], benchmark=tag(r))
        result.setdefault("user", {})["benchmark"] = tag(r)
        done.append(Done(folder, result, r.version, r.loop))
    return done, error


def record_one(host, plan: Plan, log_path: Path, n: int) -> Done:
    """One run in a CS2 launch of its own. Raises RunFailed when it went wrong."""
    done, error = record_launch(host, plan, log_path, n, 1)
    if error:
        raise error
    return done[0]


def run_all(host, plan: Plan) -> list[Done]:
    log_path = ready(host)
    done: list[Done] = []
    failures = 0  # in a row
    retries = plan.retries
    stop = False

    def failed(n: int, why: str, final: bool = False) -> bool:
        """Count a failed run; True when the queue stops."""
        nonlocal failures, retries
        failures += 1
        host.say(f"Run {n} failed: {why}")
        if final:
            return True
        if failures >= plan.max_failures:
            host.say(f"Stopping after {failures} failed runs in a row.")
            return True
        if retries <= 0:
            host.say(f"Stopping: {plan.retries} failed runs were run again already.")
            return True
        retries -= 1
        return False

    while len(done) < plan.runs and not stop:
        recorded: list[Recorded] = []
        while len(done) + len(recorded) < plan.runs and not stop:
            host.check()
            n = len(done) + len(recorded) + 1
            again = " again" if failures else ""
            host.say(f"Run {n} of {plan.runs}{again}: starting CS2.")
            before = len(recorded)
            try:
                wanted = plan.runs - n + 1
                if plan.per_launch:
                    wanted = min(wanted, plan.per_launch)
                session(host, plan, log_path, wanted, recorded, n)
            except RunFailed as e:
                if len(recorded) > before:
                    failures = 0  # the runs before it went well
                stop = failed(len(done) + len(recorded) + 1, str(e), isinstance(e, Stop))
            else:
                if len(recorded) > before:
                    failures = 0
            if len(done) + len(recorded) < plan.runs and not stop:
                host.sleep(plan.cooldown_s)
        if recorded:
            many = "s" if len(recorded) > 1 else ""
            host.say(f"CS2 is closed. Analyzing {len(recorded)} run{many}.")
        for r in recorded:
            try:
                folder, result = r.cap.finish(r.window, game_report=r.game_report())
            except ExtensionError as e:
                stop = failed(r.n, f"The capture failed: {e}") or stop
                continue
            failures = 0
            host.save_user([folder], benchmark=tag(r))
            result.setdefault("user", {})["benchmark"] = tag(r)
            done.append(Done(folder, result, r.version, r.loop))
            first = " (first run after the launch)" if r.loop == 1 and r.version >= REPEATS else ""
            host.say(f"Run {len(done)}{first}: {line(result)}")
    if done and plan.bundle and len(done) > 1:
        host.bundle([d.folder for d in done], label=plan.label)
    elif done and plan.label:
        host.save_user([d.folder for d in done], label=plan.label)
    if len(done) > 1:
        for text in spread(done):
            host.say(text)
    return done


# --- what the console says ----------------------------------------------------------------


def own_count(report: vprof.Report, whole: bool = False) -> str:
    secs = f" over {report.seconds} s" if report.seconds else ""
    fps = (
        f"{report.avg_fps:.1f} FPS average, P1 {report.p1_fps:.1f}"
        if report.avg_fps is not None and report.p1_fps is not None
        else "no FPS line"
    )
    span = "map load to its end" if whole else "map load to end marker"
    return f"CS2's own count: {fps}{secs} ({span})"


def line(result: dict) -> str:
    st = result["analysis"]["stats"]
    parts = [f"{st['avg_fps']:.1f} FPS average", f"1% low {st['p1_fps']:.1f}"]
    parts += [
        f"{s['name']} {s['avg_fps']:.1f}" for s in result.get("sections") or [] if s.get("frames")
    ]
    text = ", ".join(parts)
    g = result.get("game_report") or {}
    pm = g.get("presentmon")
    if g.get("avg_fps") is not None and pm:
        span = g.get("span_s") or [0, 0]
        text += (
            f" | VProf {g['avg_fps']:.1f} / P1 {g.get('p1_fps', 0):.1f}, PresentMon "
            f"{pm['avg_fps']:.1f} / P1 {pm['p1_fps']:.1f} over the same {span[1] - span[0]:.0f} s"
        )
    return text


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
    games = [(d.result.get("game_report") or {}) for d in done]
    if all(g.get("avg_fps") is not None and g.get("p1_fps") is not None for g in games):
        out.append(
            f"  CS2's own count (VProf, each whole map): average "
            f"{_pct([g['avg_fps'] for g in games]):.1f}%, P1 {_pct([g['p1_fps'] for g in games]):.1f}%"
        )
    first = [d.result["analysis"]["stats"]["avg_fps"] for d in done if d.loop == 1]
    later = [d.result["analysis"]["stats"]["avg_fps"] for d in done if d.loop > 1]
    if first and later:
        a, b = statistics.fmean(first), statistics.fmean(later)
        out.append(
            f"First run after a launch: {a:.1f} FPS average ({len(first)}), later runs "
            f"{b:.1f} ({len(later)}): {100 * (a - b) / b:+.1f}%"
        )
    return out
