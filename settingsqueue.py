"""Running a Capture plan (planner.py): each setup's runs, the file written before each launch.

    A B1 B2 B3 A   one round of three tests in Rounds; Blocks run each setup's runs in a row

A is the user's own cs2_video.txt, or that file with the planner's baseline values; each test is
A with one setting at one test value. The file is written while CS2 is closed, before each launch.
Each B run is measured against the A runs before and after it, weighted by how far each is (a
slow drift of the PC, about 1% in 12 minutes on the dev PC, cancels out); A runs in a row count
as their mean. A plan stopped early still has every test measured in the runs it finished.

    1. Back up cs2_video.txt (host.backup), when the plan changes any setting. Frametrace puts it
       back when the run ends, and before the next run if this one never ends (a crash).
    2. Before each launch: put the file back as it was (host.restore, then back it up again) and
       write the setup's values (host.edit_keyvalues). Read it back to be sure.
    3. Record the launch's runs (runner.record_launch). Then check, in each run's result.json,
       which Frametrace reads from the same file after CS2 has closed, that CS2 kept every value
       the plan set. If it didn't (Steam Cloud putting an older file back, or CS2 rewriting a
       value), the run is labelled "Not counted" and the plan stops.
    4. Bind the runs as the captures list does: A's runs are the baseline bundle, each test's
       runs a bundle labelled with its one change, all bound to the baseline, so the baseline
       page, Compare and the frametrace-cs2 skill read them as hand-made runs.
    5. At the end (also after Stop): put the file back, then print each test's cost against the
       A runs either side of its runs, with the noise band in mind.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, replace
from pathlib import Path

from . import planner, runner, video

BETWEEN = 3  # most settings run between two runs on the user's settings (the planner's default)
A_LABEL = planner.A_LABEL
# Compare's noise bands (AGENTS.md "Numbers to know"): outside them a difference is real
BANDS = (
    ("avg_fps", "average", 1.0),
    ("p1_fps", "1% low", 3.0),
    ("pc_latency_ms", "PC latency", 3.0),
)


@dataclass
class Saved:
    n: int  # its place in the plan
    setup: planner.Setup
    done: runner.Done


def steps(tests: list, rounds: int) -> list:
    """Rounds' order (planner.rounds) with at most BETWEEN settings between two A runs."""
    return planner.rounds(tests, rounds, BETWEEN)


def _a_group(saved: list[Saved], j: int, way: int) -> list[int]:
    """The A runs in a row nearest to run j, before it (way -1) or after it (way 1)."""
    i = j + way
    while 0 <= i < len(saved) and not saved[i].setup.is_base:
        i += way
    group = []
    while 0 <= i < len(saved) and saved[i].setup.is_base:
        group.append(i)
        i += way
    return group


def _mean_at(saved: list[Saved], group: list[int], key: str) -> tuple[float, float] | None:
    found = [(i, v) for i in group if (v := _stat(saved[i].done, key))]
    if not found:
        return None
    return statistics.fmean(i for i, _ in found), statistics.fmean(v for _, v in found)


def _same_place(saved: list[Saved], j: int, way: int) -> int | None:
    """The nearest A run before (way -1) or after (way 1) run j at the same place in its CS2
    launch (the first run after the launch, the second, ...)."""
    loop = saved[j].done.loop
    i = j + way
    while 0 <= i < len(saved):
        if saved[i].setup.is_base and saved[i].done.loop == loop:
            return i
        i += way
    return None


def reference(saved: list[Saved], j: int, key: str) -> float | None:
    """The A runs' number at B run j's place, from the A runs before and after it, each weighted
    by how near it is, so a steady drift cancels.

    Runs in one launch differ by their place in it: on the dev PC (2026-12-03, 11 launches of 3
    runs) the first was 0.9% faster than its launch's mean, the second 0.25% and the third
    0.65% slower, every launch. So j is measured against the A runs at the same place in their
    launches; where there are none on either side, against the A runs in a row nearest it (a
    block counts as its mean at its middle); one side if the other is missing."""
    ia, ib = _same_place(saved, j, -1), _same_place(saved, j, 1)
    if ia is not None or ib is not None:
        a = (ia, _stat(saved[ia].done, key)) if ia is not None else None
        b = (ib, _stat(saved[ib].done, key)) if ib is not None else None
    else:
        a = _mean_at(saved, _a_group(saved, j, -1), key)
        b = _mean_at(saved, _a_group(saved, j, 1), key)
    if a and b and a[1] and b[1]:
        (ia, va), (ib, vb) = a, b
        return va + (vb - va) * (j - ia) / (ib - ia)
    return next((v for _, v in (a, b) if v), None) if (a or b) else None


def read_from(result: dict) -> str | None:
    """The file name Frametrace read the run's settings from ("cs2_video.txt"), if it says."""
    source = str((result.get("game_settings") or {}).get("source") or "").split(" + ")[0]
    return source.replace("\\", "/").rsplit("/", 1)[-1].strip() or None


def kept(result: dict, expected: dict[str, str]) -> str | None:
    """What CS2 didn't keep, from the run's result.json settings, or None. A key Frametrace
    didn't read can't be checked and passes. Settings read from another file than
    cs2_video.txt (before frametrace#62, the Workshop Tools' cs2_video_tools.txt) say nothing
    about the run."""
    name = read_from(result)
    if name and name.lower() != video.FILE:
        return f"Frametrace read the settings from {name}, not {video.FILE}"
    gs = result.get("game_settings") or {}
    seen = {str(k): str(v) for k, v in (gs.get("settings") or [])}
    for key, want in expected.items():
        if key in seen and not video.same(seen[key], want):
            return f"{key} was {seen[key]}, not {want}"
    return None


def checked(result: dict, expected: dict[str, str]) -> bool:
    gs = result.get("game_settings") or {}
    return any(k in expected for k, _ in (gs.get("settings") or []))


def put_back(host, path: Path, original: bytes) -> None:
    """The user's own file, exactly as it was, still backed up for the next change."""
    host.restore()
    host.backup(path)
    if path.read_bytes() != original:
        raise runner.Stop(f"{video.FILE} couldn't be put back as it was before a run.")


def change(host, path: Path, pairs: dict[str, str], writes: dict[str, str]) -> None:
    """Write a setup's values (keys without "setting.") over the file, spelled as it spells
    them, and read them back."""
    spelled = {video.spelling(pairs, k): v for k, v in writes.items()}
    host.edit_keyvalues(path, spelled)
    now = video.read(path.read_text(encoding="utf-8", errors="replace"))
    for key, want in spelled.items():
        if now.get(key) is None or not video.same(now[key], want):
            raise runner.Stop(f"{video.FILE} didn't take {key} {want} (it reads {now.get(key)}).")


def organize(host, saved: list[Saved], setup: planner.Setup) -> None:
    """A's runs as the baseline (a bundle once there are two), a test's runs as a bundle
    labelled with its one change, every one bound to the baseline."""
    base = next((s.done.folder.name for s in saved if s.setup.is_base), None)
    folders = sorted((s.done.folder for s in saved if s.setup is setup), key=lambda f: f.name)
    host.save_user(
        folders,
        bundle=folders[0].name if len(folders) > 1 else None,
        label=setup.label,
        baseline=base,
    )


def _stat(done: runner.Done, key: str) -> float | None:
    """A run's number from result.json: frame stats, or PC latency (under "display")."""
    an = done.result.get("analysis") or {}
    v = (an.get("stats") or {}).get(key, (an.get("display") or {}).get(key))
    return float(v) if isinstance(v, (int, float)) and v > 0 else None


def costs(saved: list[Saved], tests: list[planner.Setup]) -> list[str]:
    """Each test against the A runs either side of each of its runs (reference), so a drift
    through the plan cancels out."""
    lines = []
    for t in tests:
        diffs: dict[str, list[float]] = {k: [] for k, _, _ in BANDS}
        for j, s in enumerate(saved):
            if s.setup is not t:
                continue
            for key, found in diffs.items():
                b = _stat(s.done, key)
                ref = reference(saved, j, key)
                if b and ref:
                    found.append(100 * (b / ref - 1))
        n = len(diffs["avg_fps"])
        if not n:
            continue
        parts = []
        for key, name, band in BANDS:
            d = diffs[key]
            if not d:
                continue
            mean = statistics.fmean(d)
            text = f"{name} {mean:+.1f}%"
            if len(d) > 1:
                text += f" ({min(d):+.1f} to {max(d):+.1f})"
            if abs(mean) < band:
                text += " within noise"
            elif len(d) > 1 and not all((x > 0) == (mean > 0) for x in d):
                text += " runs disagree"
            parts.append(text)
        runs = f"{n} run{'s' if n > 1 else ''}"
        lines.append(f"{t.label}, {runs}: " + ", ".join(parts))
    if lines:
        lines.insert(0, "Against the baseline, either side of each run at the same place in "
                        "its launch (noise: average 1%, lows and latency 3%):")  # fmt: skip
    return lines


@dataclass
class Outcome:
    saved: list[Saved]
    total: int
    restored: bool


LAUNCH_WAITS = (60, 180)  # seconds before trying again after Steam didn't start CS2


class Journal:
    """The plan's record in the captures folder (plans/<start> <name>.md), written again after
    every launch: the plan, each run with its numbers, the costs, and every line the run said,
    so a plan that ran unattended (or stopped, or crashed) can be read afterwards."""

    def __init__(self, host, cp: planner.Plan, title: str):
        self.host = host
        self.cp = cp
        root = getattr(host, "captures_root", None)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        name = "".join(c for c in title if c.isalnum() or c in " -_.,").strip()[:60]
        self.path = Path(root) / "plans" / f"{stamp} {name}.md" if root else None
        self.started = time.strftime("%Y-%m-%d %H:%M")
        self.title = title
        self.lines: list[str] = []
        self.costs: list[str] = []
        self.said = host.say
        host.say = self.say  # everything the run says goes in the record too

    def say(self, text: str) -> None:
        self.lines.append(f"{time.strftime('%H:%M:%S')}  {text}")
        self.said(text)

    def write(self, saved: list[Saved], end: str = "") -> None:
        if self.path is None:
            return
        cp = self.cp
        out = [f"# Capture plan: {self.title}", "",
               f"Started {self.started}. Auto CS2 Benchmark's Capture planner.", "",
               "## Plan", ""]  # fmt: skip
        out += [f"- {line}" for line in cp.lines()]
        out += ["", "## Runs", "",
                "| # | Run | Setup | Place in launch | Average FPS | 1% low | PC latency | Hitch time |",
                "|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for s in saved:
            st = s.done.result.get("analysis", {}).get("stats", {})
            lat = s.done.result.get("analysis", {}).get("display", {}).get("pc_latency_ms")
            out.append(
                f"| {s.n} | {s.done.folder.name} | {s.setup.short} | {s.done.loop} | "
                f"{st.get('avg_fps', 0):.1f} | {st.get('p1_fps', 0):.1f} | "
                f"{f'{lat:.2f} ms' if lat else '–'} | {st.get('spike_time_pct', 0):.2f}% |"
            )
        if self.costs:
            out += ["", "## Against the baseline", ""] + [f"- {c}" for c in self.costs]
        if end:
            out += ["", f"**{end}**"]
        out += ["", "## Log", "", "```"] + self.lines + ["```", ""]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text("\n".join(out), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            self.path = None  # a record that can't be written never stops the plan

    def close(self) -> None:
        self.host.say = self.said


def run_queue(host, plan: runner.Plan, settings: list[video.Setting], rounds: int) -> Outcome:
    """The settings queue before the planner: each setting one step from the user's value, in
    rounds, a launch per run."""
    opts = planner.Options(runs=rounds, every=BETWEEN, label=plan.label,
                           tests={s.arg: [video.STEP] for s in settings})  # fmt: skip
    return run_plan(host, plan, opts)


def run_plan(host, plan: runner.Plan, opts: planner.Options) -> Outcome:
    """Run a Capture plan to the end, or until it's stopped; the user's file is put back."""
    log_path = runner.ready(host)
    path, accounts = video.find(host.steam_root())
    if path is None:
        raise runner.RunFailed(
            f"No {video.FILE} under Steam's userdata folder. Start CS2 once and close it, so it "
            "writes one."
        )
    original = path.read_bytes()
    pairs = video.read(original.decode("utf-8", errors="replace"))
    cp = planner.build(pairs, opts)
    journal = Journal(host, cp, opts.label or cp.base.label)
    try:
        return _run(host, plan, cp, journal, path, accounts, original, pairs, log_path)
    finally:
        journal.close()


def _run(host, plan, cp, journal, path, accounts, original, pairs, log_path) -> Outcome:
    for note in cp.notes:
        host.say(note)
    if not cp.runnable:
        raise runner.RunFailed("Nothing to run as planned: every value is left out.")
    total = cp.runs
    host.say(f"Capture plan: {cp.summary()}.")
    host.say(f"  A: {cp.base.label}")
    for t in cp.tests:
        host.say(f"  {t.short}: {t.label}")
    if cp.tests:
        host.say(f"  Order: {cp.order_line()}")
    if cp.touches_file:
        newest = f" (the newest of {accounts} Steam accounts)" if accounts > 1 else ""
        host.backup(path)
        host.say(f"{video.FILE}{newest} is backed up and put back at the end.")
    saved: list[Saved] = []
    failures, retries = 0, plan.retries + len(cp.launches) // 10
    unchecked = False
    restored = not cp.touches_file
    todo = list(cp.launches)
    n = 1  # the next run's place in the plan
    stop = False
    build = None  # CS2's build on the plan's first run
    if journal.path:
        host.say(f"The plan's record: {journal.path}")
    try:
        while todo and not stop:
            host.check()
            launch = todo[0]
            setup = launch.setup
            if host.running(runner.EXE):  # Steam started it late, after a launch it ignored
                host.say("CS2 is running before the launch: closing it first.")
                if not host.close(runner.EXE, plan.close_timeout_s):
                    raise runner.Stuck("CS2 is running and didn't close: the plan changes "
                                       "settings only while it's closed.")  # fmt: skip
            if cp.touches_file:
                put_back(host, path, original)
                if setup.writes:
                    change(host, path, pairs, setup.writes)
            what = setup.label if not setup.is_base else (
                "the baseline" if setup.writes else "your settings")  # fmt: skip
            again = " again" if failures else ""
            runs = f"Run {n}" if launch.runs == 1 else f"Runs {n}-{n + launch.runs - 1}"
            host.say(f"{runs} of {total}{again}: {what}.")
            lplan = replace(plan, warmup=launch.warmup, per_launch=launch.runs)
            done, error = runner.record_launch(host, lplan, log_path, n, launch.runs)
            for d in done:
                problem = kept(d.result, setup.expect)
                now = (d.result.get("game") or {}).get("build")
                build = build or now
                if not problem and now and now != build:
                    problem = f"CS2 updated during the plan (build {build} → {now})"
                    host.save_user([d.folder], label=f"Not counted: {problem}")
                    host.say(f"Run {n}: {problem}. Runs on two builds don't compare, so the plan "
                             "stops here; start it again for a new baseline.")  # fmt: skip
                    stop = True
                    break
                if problem:
                    host.save_user([d.folder], label=f"Not counted: {problem}")
                    if problem.startswith("Frametrace read"):
                        host.say(f"Run {n}: {problem}, so the plan can't check the run. Update "
                                 "Frametrace (it reads cs2_video.txt since PR #62). Stopping; "
                                 "that run is labelled Not counted.")  # fmt: skip
                    else:
                        host.say(
                            f"Run {n}: CS2 didn't run with the settings the plan wrote "
                            f"({problem}). Steam Cloud may put an older cs2_video.txt back, or "
                            "CS2 rewrote the value. Stopping; that run is labelled Not counted."
                        )
                    stop = True
                    break
                if not unchecked and setup.expect and not checked(d.result, setup.expect):
                    unchecked = True
                    host.say("Frametrace didn't read the run's settings, so the plan can't "
                             "check that CS2 kept them.")  # fmt: skip
                saved.append(Saved(n, setup, d))
                organize(host, saved, setup)
                host.say(f"Run {n}: {runner.line(d.result)}")
                n += 1
            journal.write(saved)
            if stop:
                break
            left = launch.runs - len(done)
            if error is None and left == 0:
                failures = 0
                todo.pop(0)
            elif error is None:  # the map didn't load itself again: the rest in a new launch
                failures = 0
                todo[0] = replace(launch, runs=left)
            else:
                failures = 0 if done else failures
                failures += 1
                host.say(f"Run {n} failed: {error}")
                if isinstance(error, runner.Stop):
                    break
                steam = isinstance(error, runner.LaunchFailed)
                if failures >= plan.max_failures + (1 if steam else 0):
                    host.say(f"Stopping after {failures} failed runs in a row.")
                    break
                if retries <= 0:
                    host.say("Stopping: too many failed runs were run again already.")
                    break
                retries -= 1
                todo[0] = replace(launch, runs=left)
                if steam:  # Steam busy or updating CS2: give it time
                    wait = LAUNCH_WAITS[min(failures, len(LAUNCH_WAITS)) - 1]
                    host.say(f"Waiting {wait} s for Steam before trying again.")
                    host.sleep(wait)
            if todo:
                host.sleep(plan.cooldown_s)
    finally:
        if cp.touches_file:
            host.restore()
            try:
                restored = path.read_bytes() == original
            except OSError:
                restored = False
            if restored:
                host.say(f"{video.FILE} is back as it was.")
            else:
                host.say(f"{video.FILE} couldn't be put back yet: Frametrace tries again before "
                         "its next run.")  # fmt: skip
        journal.costs = costs(saved, cp.tests)
        for text in journal.costs:
            host.say(text)
        if not cp.tests and len(saved) > 1:
            for text in runner.spread([s.done for s in saved]):
                host.say(text)
        end = f"{len(saved)} of {total} runs saved" + (
            f"; {video.FILE} is back as it was." if cp.touches_file and restored else "."
        )
        journal.write(saved, end)
        if journal.path:
            host.say(f"The plan's record: {journal.path}")
    return Outcome(saved, total, restored)
