"""The settings queue: each ticked CS2 setting against the user's own settings, run by run.

    A B1 B2 B3 A   one round with three settings; as many rounds as Runs asks for, then a last A

A is the user's own cs2_video.txt, exactly as it was. B is that file with one setting moved one
step (video.plan). Every run is a CS2 launch of its own, and the file is written while CS2 is
closed. The settings share the runs on the user's settings between them: at most BETWEEN of
them run between two A runs, so 3 settings x 3 runs take 13 runs (19 when each setting had an
A run of its own, until 2026-12-03). Each B run is measured against the A run before and the A
run after it, weighted by how far each is (a slow drift of the PC, about 1% in 12 minutes on the
dev PC, cancels out). The settings take turns being first in a round, and a queue stopped early
still has every setting measured in the rounds it finished.

    1. Back up cs2_video.txt (host.backup). Frametrace puts it back when the run ends, and
       before the next run if this one never ends (a crash, a power cut).
    2. Before each run: put the file back as it was (host.restore, then back it up again) and,
       for a B run, change its one key (host.edit_keyvalues). Read it back to be sure.
    3. Record the run (runner.record_one). Then check, in the run's result.json, which
       Frametrace reads from the same file after CS2 has closed, that CS2 kept every tested key
       at the value it ran with. If it didn't (Steam Cloud putting an older file back, or CS2
       rewriting a value), the run is labelled "Not counted" and the queue stops.
    4. Bind the runs as the captures list does: A's runs are the baseline bundle, each test's B
       runs a bundle labelled with its one change, all bound to the baseline, so the baseline
       page, Compare and the frametrace-cs2 skill read them as hand-made runs.
    5. At the end (also after Stop): put the file back, then print each setting's cost against
       the A runs either side of its B runs, with the noise band in mind.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from pathlib import Path

from . import runner, video

MIN_PER_RUN = 2.4  # dev PC, 2026-12-03: 157 s a run with a 15 s cooldown, now 3 s
BETWEEN = 3  # most settings run between two runs on the user's settings
A_LABEL = "Your settings"  # the baseline bundle's label unless the run is given a name
# Compare's noise bands (AGENTS.md "Numbers to know"): outside them a difference is real
BANDS = (
    ("avg_fps", "average", 1.0),
    ("p1_fps", "1% low", 3.0),
    ("pc_latency_ms", "PC latency", 3.0),
)


@dataclass
class Saved:
    n: int  # its place in the queue
    test: video.Test | None  # None: the user's own settings (A)
    done: runner.Done


def steps(tests: list[video.Test], rounds: int) -> list[video.Test | None]:
    """The queue's order: an A run, then up to BETWEEN settings, again, then a last A. Each round
    starts with the next setting, so none is always the one right after A."""
    out: list[video.Test | None] = []
    k = len(tests)
    for r in range(rounds):
        turn = tests[r % k :] + tests[: r % k]
        for i in range(0, k, BETWEEN):
            out += [None, *turn[i : i + BETWEEN]]
    return out + [None]


def reference(saved: list[Saved], j: int, key: str) -> float | None:
    """The A runs' number at B run j's place: the A run before and the A run after it, each
    weighted by how near it is, so a steady drift cancels; one of them if the other is
    missing."""
    before = next((i for i in range(j - 1, -1, -1) if saved[i].test is None), None)
    after = next((i for i in range(j + 1, len(saved)) if saved[i].test is None), None)
    a = _stat(saved[before].done, key) if before is not None else None
    b = _stat(saved[after].done, key) if after is not None else None
    if a and b:
        return a + (b - a) * (j - before) / (after - before)
    return a or b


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


def change(host, path: Path, test: video.Test) -> None:
    host.edit_keyvalues(path, {test.spelled: test.b})
    now = video.read(path.read_text(encoding="utf-8", errors="replace")).get(test.spelled)
    if now is None or not video.same(now, test.b):
        raise runner.Stop(f"{video.FILE} didn't take {test.key} {test.b} (it reads {now}).")


def organize(host, saved: list[Saved], test: video.Test | None, a_label: str) -> None:
    """A's runs as the baseline (a bundle once there are two), a test's runs as a bundle
    labelled with its one change, every one bound to the baseline."""
    base = next(s.done.folder.name for s in saved if s.test is None)
    folders = sorted((s.done.folder for s in saved if s.test is test), key=lambda f: f.name)
    host.save_user(
        folders,
        bundle=folders[0].name if len(folders) > 1 else None,
        label=test.label if test else a_label,
        baseline=base,
    )


def _stat(done: runner.Done, key: str) -> float | None:
    """A run's number from result.json: frame stats, or PC latency (under "display")."""
    an = done.result.get("analysis") or {}
    v = (an.get("stats") or {}).get(key, (an.get("display") or {}).get(key))
    return float(v) if isinstance(v, (int, float)) and v > 0 else None


def costs(saved: list[Saved], tests: list[video.Test]) -> list[str]:
    """Each test against the A runs either side of each of its B runs (reference), so a drift
    through the queue cancels out."""
    lines = []
    for t in tests:
        diffs: dict[str, list[float]] = {k: [] for k, _, _ in BANDS}
        for j, s in enumerate(saved):
            if s.test is not t:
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
        lines.insert(0, "Against your settings, either side of each run (noise: average 1%, "
                        "lows and latency 3%):")  # fmt: skip
    return lines


@dataclass
class Outcome:
    saved: list[Saved]
    total: int
    restored: bool


def run_queue(host, plan: runner.Plan, settings: list[video.Setting], rounds: int) -> Outcome:
    log_path = runner.ready(host)
    path, accounts = video.find(host.steam_root())
    if path is None:
        raise runner.RunFailed(
            f"No {video.FILE} under Steam's userdata folder. Start CS2 once and close it, so it "
            "writes one."
        )
    original = path.read_bytes()
    pairs = video.read(original.decode("utf-8", errors="replace"))
    tests: list[video.Test] = []
    for s in settings:
        t = video.plan(s, pairs)
        if isinstance(t, str):
            host.say(t)
        else:
            tests.append(t)
    if not tests:
        raise runner.RunFailed("None of the ticked settings can be tested from your settings.")
    order = steps(tests, rounds)
    newest = f" (the newest of {accounts} Steam accounts)" if accounts > 1 else ""
    host.backup(path)
    host.say(
        f"Settings queue: {len(tests)} setting{'s' if len(tests) > 1 else ''}, {rounds} run"
        f"{'s' if rounds > 1 else ''} each, with runs on your settings between them: "
        f"{len(order)} runs, about {round(len(order) * MIN_PER_RUN)} min. {video.FILE}{newest} "
        "is backed up and put back at the end."
    )
    for t in tests:
        host.say(f"  {t.label}")
    a_values = {t.key: t.a for t in tests}
    a_label = plan.label or A_LABEL
    saved: list[Saved] = []
    failures, retries = 0, plan.retries + len(order) // 10
    unchecked = False
    restored = False
    try:
        i = 0
        while i < len(order):
            host.check()
            test, n = order[i], i + 1
            if host.running(runner.EXE):
                raise runner.Stuck("CS2 is running: the queue changes settings only while it's "
                                   "closed.")  # fmt: skip
            put_back(host, path, original)
            if test is not None:
                change(host, path, test)
            what = test.label if test else "your settings"
            host.say(f"Run {n} of {len(order)}{' again' if failures else ''}: {what}.")
            try:
                done = runner.record_one(host, plan, log_path, n)
            except runner.RunFailed as e:
                failures += 1
                host.say(f"Run {n} failed: {e}")
                if isinstance(e, runner.Stop):
                    break
                if failures >= plan.max_failures:
                    host.say(f"Stopping after {failures} failed runs in a row.")
                    break
                if retries <= 0:
                    host.say("Stopping: too many failed runs were run again already.")
                    break
                retries -= 1
                host.sleep(plan.cooldown_s)
                continue
            failures = 0
            expected = dict(a_values)
            if test is not None:
                expected[test.key] = test.b
            problem = kept(done.result, expected)
            if problem:
                host.save_user([done.folder], label=f"Not counted: {problem}")
                if problem.startswith("Frametrace read"):
                    host.say(f"Run {n}: {problem}, so the queue can't check the run. Update "
                             "Frametrace (it reads cs2_video.txt since PR #62). Stopping; that "
                             "run is labelled Not counted.")  # fmt: skip
                else:
                    host.say(
                        f"Run {n}: CS2 didn't run with the settings the queue wrote ({problem}). "
                        "Steam Cloud may put an older cs2_video.txt back, or CS2 rewrote the "
                        "value. Stopping; that run is labelled Not counted."
                    )
                break
            if not unchecked and not checked(done.result, expected):
                unchecked = True
                host.say("Frametrace didn't read the run's settings, so the queue can't check "
                         "that CS2 kept them.")  # fmt: skip
            saved.append(Saved(n, test, done))
            organize(host, saved, test, a_label)
            host.say(f"Run {n}: {runner.line(done.result)}")
            i += 1
            if i < len(order):
                host.sleep(plan.cooldown_s)
    finally:
        host.restore()
        try:
            restored = path.read_bytes() == original
        except OSError:
            restored = False
        if restored:
            host.say(f"{video.FILE} is back as it was.")
        else:
            host.say(f"{video.FILE} couldn't be put back yet: Frametrace tries again before its "
                     "next run.")  # fmt: skip
        for text in costs(saved, tests):
            host.say(text)
    return Outcome(saved, len(order), restored)
