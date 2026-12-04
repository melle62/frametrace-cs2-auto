"""The run loop against a fake CS2 that writes the map's markers to a real console.log."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import frametrace_ext_cs2_auto as ext
import pytest
from frametrace.extension import ExtensionError, LogTail, Stopped
from frametrace_ext_cs2_auto import runner

SECTIONS = [("1", "long_sightlines"), ("2", "smoke_stack"), ("3", "firefight"),
            ("4", "close_quarters")]  # fmt: skip
STEP = 0.02  # seconds between the fake game's lines


def script(version=1, ready=True, sections=SECTIONS, end=True):
    lines = ["Loading map frametrace_mirage", "FRAMETRACE_DEV bots: ok"]
    if ready:
        lines.append(f"FRAMETRACE map=frametrace_mirage version={version} event=ready")
    lines.append(f"FRAMETRACE map=frametrace_mirage version={version} event=start")
    for sid, name in sections:
        lines += [
            f"FRAMETRACE section={sid} name={name} event=start",
            f"FRAMETRACE section={sid} event=end",
        ]
    if end:
        lines.append(f"FRAMETRACE map=frametrace_mirage version={version} event=end")
    return lines


class FakeCapture:
    def __init__(self, host, process, benchmark):
        self.host, self.process, self.benchmark = host, process, benchmark
        self.started = self.discarded = self.stopped = False
        self.game_alive_at_finish = None
        self.game_report = None

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def finish(self, window, game_report=None):
        self.game_alive_at_finish = self.host.alive
        self.game_report = game_report
        if self.host.fail_analysis:
            self.host.fail_analysis = False
            raise ExtensionError("No game found")
        n = len(self.host.finished)
        folder = self.host.root / f"20261202-04{n:02d}00-cs2"
        folder.mkdir(parents=True)
        secs = [{"id": s.id, "name": s.name, "start_s": s.start - window.start,
                 "end_s": s.end - window.start, "frames": 100, "avg_fps": 400.0 + n,
                 "p1_fps": 250.0} for s in window.sections]  # fmt: skip
        result = {"analysis": {"stats": {"avg_fps": 400.0 + n, "p1_fps": 250.0, "p01_fps": 180.0}},
                  "sections": secs}  # fmt: skip
        if game_report:  # as Frametrace saves it, with PresentMon over the same seconds
            g = {k: v for k, v in game_report.items() if k != "span"}
            if game_report.get("span"):
                a, b = game_report["span"]
                g["span_s"] = [0.0, b - a]
                g["presentmon"] = {"frames": 100, "avg_fps": 650.0, "p1_fps": 209.0}
            result["game_report"] = g
        self.host.finished.append((self, window))
        return folder, result

    def discard(self):
        self.discarded = True


class FakeHost:
    """The parts of frametrace.extension.Host the runner uses, with CS2 played by a thread."""

    def __init__(self, tmp: Path, games: list[list[str] | None], closes=True):
        self.root = tmp / "captures"
        self.data_dir = tmp / "data"
        self.cs2 = tmp / "cs2"
        (self.cs2 / "game" / "csgo").mkdir(parents=True)
        self.log = self.cs2 / "game" / "csgo" / "console.log"
        self.log.write_text(
            "from an older session\nFRAMETRACE map=frametrace_mirage version=1 event=end\n"
        )
        self.games = list(games)
        self.closes = closes
        self.fail_analysis = False
        self.alive = False
        self.fronts: list[str | None] = []  # the window in front for each launch; then cs2.exe
        self.front: str | None = None
        self.generation = 0
        self.stopping = threading.Event()
        self.said: list[str] = []
        self.launches: list[list[str]] = []
        self.captures: list[FakeCapture] = []
        self.finished: list = []
        self.bundled: list = []
        self.user: list = []

    def say(self, text):
        self.said.append(text)

    def check(self):
        if self.stopping.is_set():
            raise Stopped

    def sleep(self, s):
        self.check()

    def steam_app_dir(self, appid):
        return self.cs2 if appid == "730" else None

    def tail(self, path):
        return LogTail(path, self.stopping)

    def running(self, name):
        return [1234] if self.alive else []

    def close(self, name, timeout):
        if self.closes:
            self.alive = False
            self.generation += 1  # the closed game writes nothing more
        return self.closes

    def foreground(self):
        return self.front

    def steam_launch(self, appid, args):
        self.launches.append(args)
        self.alive = True
        self.front = self.fronts.pop(0) if self.fronts else "cs2.exe"
        lines = self.games.pop(0)
        mine = self.generation

        def play():
            with open(self.log, "w") as f:  # CS2 starts the file again
                for text in lines or []:
                    time.sleep(STEP)
                    if self.generation != mine:
                        return
                    f.write(text + "\n")
                    f.flush()

        threading.Thread(target=play, daemon=True).start()

    def presentmon_exe(self):
        return Path("PresentMon.exe")

    def capture(self, process, benchmark=None):
        c = FakeCapture(self, process, benchmark)
        self.captures.append(c)
        return c

    def bundle(self, folders, label=None):
        self.bundled.append((folders, label))
        return folders[0].name

    def save_user(self, folders, **fields):
        self.user.append((folders, fields))


REPORT = """\
12/02 18:32:25 [VProf] -- Performance report --
12/02 18:32:25 [VProf] Summary of 81782 frames and 125 1-second intervals.  (1245 frames excluded from analysis.)
12/02 18:32:25 [VProf] FPS: Avg=657.2, P1=210.9
12/02 18:32:25 [VProf]
12/02 18:32:25 [VProf]          FrameTotal   1.52   4.74    81782   1.52   4.74     4.96   8.43      125   4.96   8.43
12/02 18:32:25 [VProf]   Server Simulation   0.14   1.87     7964   1.43   2.71     1.99   3.78      125   1.99   3.78
12/02 18:32:25 [VProf]
12/02 18:32:25 [HostStateManager] CHostStateMgr::QueueNewRequest( Loading (frametrace_mirage), 5 )
12/02 18:32:25 [VProf] VProfLite stopped.""".splitlines()


def script_v2(loops=2, report=True, last_ends=True):
    """Version 2: the map loads itself again at its end marker; CS2 prints its report then."""
    lines = ["Loading map frametrace_mirage"]
    for k in range(loops):
        lines += ["12/02 18:30:19 [VProf] VProfLite started."]
        run = script(version=2, end=last_ends or k < loops - 1)[2:]
        lines += run
        if report and (last_ends or k < loops - 1):
            lines += REPORT
    return lines


def plan(**kw):
    return runner.Plan(workshop_id="3600000000", cooldown_s=0, load_timeout_s=2,
                       start_timeout_s=2, marker_timeout_s=2, report_timeout_s=1,
                       next_timeout_s=2, **kw)  # fmt: skip


def test_three_runs_are_recorded_and_bundled(tmp_path):
    host = FakeHost(tmp_path, [script()] * 3)
    done = runner.run_all(host, plan(runs=3, label="Repeat"))
    assert len(done) == 3
    assert host.launches == [["-condebug", "+map_workshop", "3600000000", "frametrace_mirage"]] * 3
    assert [f["benchmark"] for _, f in host.user] == ["Frametrace Mirage v1"] * 3
    assert all(c.game_alive_at_finish is False for c in host.captures)  # analyzed after closing
    for cap, window in host.finished:
        assert cap.started and not cap.discarded
        assert [(s.id, s.name) for s in window.sections] == SECTIONS
        assert window.start < window.sections[0].start <= window.sections[-1].end <= window.end
    assert host.bundled == [([d.folder for d in done], "Repeat")]
    assert host.said[0] == "Run 1 of 3: starting CS2."
    assert any(s.startswith("Run 2: 401.0 FPS average, 1% low 250.0, long_sightlines 401.0")
               for s in host.said)  # fmt: skip
    spread = next(s for s in host.said if s.startswith("Spread over 3 runs"))
    assert "average 0.5%" in spread and "1% low 0.0%" in spread
    assert any(s.startswith("  section 4 close_quarters") for s in host.said)
    assert not host.alive


def test_a_map_that_never_loads_stops_after_two_failures(tmp_path):
    host = FakeHost(tmp_path, [None, None, script()])
    assert runner.run_all(host, plan(runs=3)) == []
    assert host.said[-1] == "Stopping after 2 failed runs in a row."
    assert "No ready marker from the map within 2 s." in host.said[1]
    assert host.captures == []  # nothing recorded: PresentMon starts on "ready"
    assert not host.alive  # CS2 closed after each failed run


def test_an_older_map_build_is_refused(tmp_path):
    host = FakeHost(tmp_path, [script(version=0, ready=False)])
    assert runner.run_all(host, plan(runs=1)) == []
    assert "older build" in host.said[1]


def test_a_run_cut_short_is_thrown_away_and_run_again(tmp_path):
    host = FakeHost(tmp_path, [script(end=False), script(), script()])
    done = runner.run_all(host, plan(runs=2))
    assert len(done) == 2
    assert host.captures[0].discarded and not host.captures[1].discarded
    assert host.said[:3] == [
        "Run 1 of 2: starting CS2.",
        "Run 1 failed: No next marker from the map within 2 s.",
        "Run 1 of 2 again: starting CS2.",
    ]
    assert host.bundled == [([d.folder for d in done], None)]


def test_failed_runs_are_run_again_only_twice_in_all(tmp_path):
    games = [script(end=False), script(), script(end=False), script(), script(end=False), script()]
    host = FakeHost(tmp_path, games)
    done = runner.run_all(host, plan(runs=3))
    assert len(done) == 2 and len(host.launches) == 5
    assert "Stopping: 2 failed runs were run again already." in host.said


def test_cs2_closing_mid_run_fails_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.Watch, "CHECK_S", 0.0)
    host = FakeHost(tmp_path, [script()])
    real = host.steam_launch

    def launch_then_crash(appid, args):
        real(appid, args)
        threading.Timer(4 * STEP, lambda: setattr(host, "alive", False)).start()

    host.games.append(script())
    host.steam_launch = launch_then_crash
    assert runner.run_all(host, plan(runs=1)) == []
    assert host.said[1] == "Run 1 failed: CS2 closed during the run."
    assert host.said[-1] == "Stopping after 2 failed runs in a row."


def test_cs2_that_wont_close_stops_the_queue(tmp_path):
    host = FakeHost(tmp_path, [script()] * 3, closes=False)
    done = runner.run_all(host, plan(runs=3))
    assert len(done) == 1  # the run it recorded before CS2 wouldn't close is kept
    assert "didn't close" in host.said[2] and len(host.launches) == 1


def test_cs2_must_be_closed_first(tmp_path):
    host = FakeHost(tmp_path, [])
    host.alive = True
    with pytest.raises(runner.RunFailed, match="Close CS2 first"):
        runner.run_all(host, plan())


def test_the_published_map_runs_unless_told_otherwise(tmp_path, monkeypatch):
    host = FakeHost(tmp_path, [])
    seen = []
    monkeypatch.setattr(runner, "run_all", lambda h, p: seen.append(p) or [])
    ext.run(host, [])
    ext.run(host, ["--workshop-id", "3600000000", "--runs", "2", "--map-name", "frametrace_mirage"])
    ext.run(host, [])  # a test upload isn't remembered
    ext.run(host, ["--map-name", ""])  # the ID alone
    assert [p.workshop_id for p in seen] == ["3849621772", "3600000000", "3849621772", "3849621772"]
    assert seen[0].launch_args() == [
        "-condebug",
        "+map_workshop",
        "3849621772",
        "frametrace_mirage",
    ]
    assert seen[3].launch_args() == ["-condebug", "+map_workshop", "3849621772"]
    assert ext.run(host, ["--workshop-id", "abc"]) == 2
    assert host.said[-1] == "A Workshop ID is a number, like 3849621772."
    assert seen[1].launch_args() == [
        "-condebug",
        "+map_workshop",
        "3600000000",
        "frametrace_mirage",
    ]
    assert ext.run(host, ["--help"]) == 0


def test_a_failed_analysis_fails_only_that_run(tmp_path):
    host = FakeHost(tmp_path, [script()] * 3)
    host.fail_analysis = True
    done = runner.run_all(host, plan(runs=2))
    assert len(done) == 2 and len(host.launches) == 3
    assert "Run 1 failed: The capture failed: No game found" in host.said
    assert not host.captures[0].discarded  # finish() had stopped it already


def test_cs2_in_the_background_when_measuring_starts_is_run_again(tmp_path):
    """Dev PC, 2026-12-02: a run with CS2 behind the console measured 40.6 FPS against ~620."""
    host = FakeHost(tmp_path, [script()] * 3)
    host.fronts = ["WindowsTerminal.exe"]
    done = runner.run_all(host, plan(runs=2))
    assert len(done) == 2 and host.captures[0].discarded
    assert host.said[1] == (
        "CS2 isn't the window in front (WindowsTerminal.exe is): click into CS2 before the "
        "measuring starts, or this run is thrown away."
    )
    assert host.said[2].startswith(
        "Run 1 failed: CS2 wasn't the window in front (WindowsTerminal.exe was)"
    )
    assert host.said[3] == "Run 1 of 2 again: starting CS2."


def test_cs2_clicked_before_measuring_starts_counts(tmp_path):
    host = FakeHost(tmp_path, [script()])
    host.fronts = ["WindowsTerminal.exe"]
    real = host.say

    def say_then_click(text):  # the user clicks into CS2 when asked to (a timer raced the check)
        real(text)
        if "click into CS2" in text:
            host.front = "cs2.exe"

    host.say = say_then_click
    assert len(runner.run_all(host, plan(runs=1))) == 1
    assert "click into CS2" in host.said[1]


def test_cs2_leaving_the_front_mid_run_fails_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.Watch, "CHECK_S", 0.0)
    host = FakeHost(tmp_path, [script()] * 2)
    real = host.steam_launch
    first = []

    def launch_then_alt_tab(appid, args):
        real(appid, args)
        if not first:
            first.append(1)
            threading.Timer(6 * STEP, lambda: setattr(host, "front", "explorer.exe")).start()

    host.steam_launch = launch_then_alt_tab
    done = runner.run_all(host, plan(runs=1))
    assert len(done) == 1 and host.captures[0].discarded
    assert "(explorer.exe was)" in host.said[1]


def test_an_older_frametrace_without_foreground_still_runs(tmp_path):
    host = FakeHost(tmp_path, [script()])
    host.foreground = None  # Host before foreground(): nothing to check against
    assert len(runner.run_all(host, plan(runs=1))) == 1


def test_version_2_runs_every_run_in_one_launch_with_cs2_s_report(tmp_path):
    host = FakeHost(tmp_path, [script_v2(loops=4)])
    done = runner.run_all(host, plan(runs=3))
    assert len(done) == 3 and len(host.launches) == 1
    assert len(host.captures) == 3  # the map's 4th load (it reloads after run 3) isn't recorded
    assert all(c.stopped and c.game_alive_at_finish is False for c in host.captures)
    assert [d.loop for d in done] == [1, 2, 3]
    for c in host.captures:
        g = c.game_report
        assert g["source"] == "CS2 VProf" and g["avg_fps"] == 657.2 and g["p1_fps"] == 210.9
        assert g["frames"] == 81782 and g["seconds"] == 125 and g["excluded_frames"] == 1245
        a, b = g["span"]
        assert 0 < b - a < 5  # from "VProfLite started." to the report, on the capture clock
        assert g["timings"][1]["name"] == "Server Simulation"
        assert g["timings"][1]["active_frames"] == 7964
    assert "Run 1: recorded. CS2's own count: 657.2 FPS average, P1 210.9 over 125 s" in (
        " ".join(host.said)
    )
    assert any(s.startswith("Run 1 (first run after the launch): 400.0 FPS average")
               for s in host.said)  # fmt: skip
    assert any("VProf 657.2 / P1 210.9, PresentMon 650.0 / P1 209.0" in s for s in host.said)
    assert any(s.startswith("  CS2's own count (VProf, each whole map): average 0.0%")
               for s in host.said)  # fmt: skip
    assert any(s.startswith("First run after a launch: 400.0 FPS average (1), later runs 401.5")
               for s in host.said)  # fmt: skip
    assert [f["benchmark"] for _, f in host.user] == ["Frametrace Mirage v2"] * 3
    assert host.bundled == [([d.folder for d in done], None)]
    assert not host.alive


def test_version_2_keeps_the_runs_before_a_failure_and_launches_again(tmp_path):
    host = FakeHost(tmp_path, [script_v2(loops=2, last_ends=False), script_v2(loops=2)])
    done = runner.run_all(host, plan(runs=3))
    assert len(done) == 3 and len(host.launches) == 2
    assert [d.loop for d in done] == [1, 1, 2]
    assert host.captures[1].discarded and not host.captures[0].discarded
    assert "Run 2 failed: No next marker from the map within 2 s." in host.said
    assert "Run 2 of 3 again: starting CS2." in host.said


def test_version_2_without_a_report_launches_again(tmp_path):
    """No report: the map didn't load itself again, so no next run would come."""
    host = FakeHost(tmp_path, [script_v2(loops=1, report=False), script_v2(loops=1)])
    done = runner.run_all(host, plan(runs=2))
    assert len(done) == 2 and len(host.launches) == 2
    assert "The map didn't load itself again: CS2 is launched again instead." in host.said
    assert host.captures[0].game_report is None and host.captures[1].game_report


def test_an_older_frametrace_without_stop_is_told_to_update(tmp_path):
    host = FakeHost(tmp_path, [script()])
    host.capture = lambda process, benchmark=None: object()  # a Capture without stop()
    assert runner.run_all(host, plan(runs=2)) == []
    assert "needs a newer Frametrace" in host.said[1] and not host.alive


def test_runs_per_launch_launches_cs2_again_and_keeps_each_report(tmp_path):
    host = FakeHost(tmp_path, [script_v2(loops=3)] * 3)
    done = runner.run_all(host, plan(runs=3, per_launch=1))
    assert len(done) == 3 and len(host.launches) == 3
    assert [d.loop for d in done] == [1, 1, 1]
    assert all(c.game_report and c.game_report.get("span") for c in host.captures)
    assert not any(s.startswith("First run after a launch") for s in host.said)


def test_a_profiler_start_after_ready_still_counts(tmp_path):
    """Dev PC, 2026-12-02: with CS2 behind the terminal while loading, CS2 started its profiler
    after "ready", and the run lost its comparison with PresentMon."""
    lines = script_v2(loops=1)
    i = lines.index("12/02 18:30:19 [VProf] VProfLite started.")
    lines.insert(i + 2, lines.pop(i))  # after the ready marker
    host = FakeHost(tmp_path, [lines])
    assert len(runner.run_all(host, plan(runs=1))) == 1
    assert host.captures[0].game_report.get("span")


def test_runs_per_launch_option(tmp_path, monkeypatch):
    host = FakeHost(tmp_path, [])
    seen = []
    monkeypatch.setattr(runner, "run_all", lambda h, p: seen.append(p) or [])
    ext.run(host, ["--runs-per-launch", "1"])
    ext.run(host, ["--runs-per-launch", "2"])  # Reload map, two runs a launch at most
    ext.run(host, [])  # Restart CS2: a launch per run
    ext.run(host, ["--repeats", "reload"])  # every run in one launch
    assert [p.per_launch for p in seen] == [1, 2, 1, None]
    assert ext.run(host, ["--runs-per-launch", "0"]) == 2


def test_the_manifest_s_window_options_are_arguments_run_accepts(tmp_path, monkeypatch):
    """What the Frametrace window passes from the manifest's options parses here."""
    import json

    manifest = json.loads((Path(ext.__file__).parent / "frametrace-extension.json").read_text())
    from frametrace_ext_cs2_auto import settingsqueue

    host = FakeHost(tmp_path, [])
    seen, planned = [], []
    monkeypatch.setattr(runner, "run_all", lambda h, p: seen.append(p) or [])
    monkeypatch.setattr(settingsqueue, "run_plan",
                        lambda h, p, opts: planned.append(opts) or
                        settingsqueue.Outcome([], 0, True))  # fmt: skip
    for o in manifest["options"]:
        if o["kind"] == "int":
            argv = [o["arg"], str(o["default"])]
        elif o["kind"] in ("choice", "multi"):
            argv = [o["arg"], [c["value"] for c in o["choices"] if c["value"]][-1]]
        elif o["kind"] == "flag":
            argv = [o["arg"]]
        else:
            argv = [o["arg"], "MSAA 4x"]
        assert ext.run(host, argv) != 2, o["arg"]  # 2: argparse or the planner refused it
    assert not seen[0].whole  # --map frametrace, the list's own choice
    assert seen[1].label == "MSAA 4x" and seen[2].runs == 3
    assert seen[4].per_launch is None  # Reload map: a block's runs in one launch
    assert seen[6].warmup
    table = [o for o in manifest["options"] if o.get("group") == "Settings"]
    assert len(planned) == len(table)  # each baseline value and each test value plans
    assert planned[0].base == {"--aa": "8"} and planned[1].tests == {"--aa": ["8"]}


class FocusHost(FakeHost):
    """A Frametrace with Host.focus: CS2 opens behind another window and is brought forward."""

    def __init__(self, *a, works=True, **kw):
        super().__init__(*a, **kw)
        self.works = works
        self.focused: list[str] = []

    def focus(self, name):
        self.focused.append(name)
        if self.works:
            self.front = "cs2.exe"
        return self.works


def test_cs2_opening_behind_another_window_is_brought_to_the_front(tmp_path):
    """Dev PC, 2026-12-02: every launch opened CS2 behind the window Start was clicked in."""
    host = FocusHost(tmp_path, [script()] * 2)
    host.fronts = ["Frametrace.exe", "Frametrace.exe"]
    done = runner.run_all(host, plan(runs=2, per_launch=1))
    assert len(done) == 2 and not any(c.discarded for c in host.captures)
    assert host.focused == ["cs2.exe", "cs2.exe"]
    assert host.said.count("CS2 brought to the front (Frametrace.exe was in front).") == 2
    assert not any("click into CS2" in s for s in host.said)


def test_cs2_already_in_front_is_left_alone(tmp_path):
    host = FocusHost(tmp_path, [script()])
    assert len(runner.run_all(host, plan(runs=1))) == 1
    assert host.focused == [] and not any("front" in s for s in host.said)


def test_when_focus_doesn_t_work_the_user_is_asked_to_click(tmp_path):
    host = FocusHost(tmp_path, [script()] * 3, works=False)
    host.fronts = ["Frametrace.exe"]
    done = runner.run_all(host, plan(runs=1))
    assert len(done) == 1 and host.captures[0].discarded  # as before focus existed
    assert host.focused == ["cs2.exe"] * runner.FOCUS_TRIES
    assert host.said[1].startswith("CS2 isn't the window in front (Frametrace.exe is): click")


class DeafSteam(FakeHost):
    """Steam ignores the first `ignored` launches (CS2 had only just closed)."""

    def __init__(self, *a, ignored=1, **kw):
        super().__init__(*a, **kw)
        self.ignored = ignored

    def steam_launch(self, appid, args):
        if self.ignored:
            self.ignored -= 1
            self.launches.append(args)
            return
        super().steam_launch(appid, args)


def test_a_launch_steam_ignores_is_asked_again(tmp_path):
    """With a 3 s cooldown (15 s until 2026-12-03), Steam may not have seen CS2 close yet."""
    host = DeafSteam(tmp_path, [script()])
    done = runner.run_all(host, plan(runs=1))
    assert len(done) == 1 and len(host.launches) == 2
    assert "Steam didn't start CS2: asking again." in host.said


def test_steam_ignoring_two_launches_fails_the_run_quickly(tmp_path):
    host = DeafSteam(tmp_path, [script()], ignored=4)
    done = runner.run_all(host, plan(runs=1))
    assert done == [] and len(host.launches) == 4  # tried again once, as any failed run
    assert any("Steam didn't start CS2, twice" in s for s in host.said)


def test_the_cooldown_between_launches_is_three_seconds():
    assert runner.Plan(workshop_id="1").cooldown_s == 3


def test_a_warm_up_run_is_run_and_not_recorded(tmp_path):
    host = FakeHost(tmp_path, [script_v2(loops=3)])
    done = runner.run_all(host, plan(runs=2, warmup=True))
    assert len(done) == 2 and len(host.launches) == 1
    assert len(host.captures) == 2  # none for the warm-up
    assert "Warm-up run done (not recorded)." in host.said
    assert [d.loop for d in done] == [2, 3]
    assert all(c.game_report for c, _ in host.finished)  # each with CS2's report of its own


def test_a_map_that_doesn_t_repeat_has_no_warm_up(tmp_path):
    host = FakeHost(tmp_path, [script()])
    done = runner.run_all(host, plan(runs=1, warmup=True))
    assert len(done) == 1
    assert "Map version 1 doesn't load itself again: no warm-up run." in host.said
