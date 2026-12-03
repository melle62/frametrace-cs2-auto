"""The Capture planner: which setups run, in what order, in how many CS2 launches, how long.

A setup is the user's cs2_video.txt with some values written over it. The baseline (A) is the
user's own file, or that file with the baseline values the planner sets. Each test (B1, B2, ...)
is the baseline with one setting at one test value, so every B run compares to an A run as a
one-change pair. Settings change only while CS2 is closed, so a launch runs one setup:

    Rounds   A B1 B2 B3 | A B2 B3 B1 | ... | A   a launch per run; each round starts with the
                                                next setting, at most `every` settings between
                                                two A runs
    Blocks   A A A | B1 B1 B1 | B2 B2 B2 | A A A  a setup's runs in a row: a launch each
                                                (Restart CS2) or one launch, the map loading
                                                itself again between them (Reload map)

Runs in one launch save the launch (about 37 s each) but aren't alike: on the dev PC
(2026-12-03, 11 launches of 3 runs) the first run after a launch was 0.9% faster than its
launch's mean, the second 0.25% and the third 0.65% slower, in every launch (CPU time: sections
1, 2 and 4). So each run is compared with baseline runs at the same place in their launch
(settingsqueue.reference), which needs the blocks the same size. A warm-up run after each launch
is run and not recorded; it takes out the first, fastest run, not the slide after it.

Melvin's rules (AGENTS.md) hold here as in video.py: Global Shadow Quality has no Low and
Dynamic Shadows isn't offered, so neither a baseline nor a test can pick them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import video

ORDERS = ("rounds", "blocks")
REPEATS = ("restart", "reload")
A_LABEL = "Your settings"  # the baseline bundle's label unless the run is given a name
# how long things take, measured on the dev PC (2026-12-03, map version 3, 11 launches of 3
# runs): a run with its load or reload and its analysis 106 s apart, and 37 s more for each
# launch (closing CS2, the cooldown, Steam's launch to the map loading)
LAUNCH_S = 37
RUN_S = 106
CAPTURE_MB = 18  # a run's folder: PresentMon's CSV at ~640 FPS is ~17.4 MB
ORDER_CHARS = 160  # the order line is cut here


@dataclass(frozen=True)
class Setup:
    short: str  # "A", "B1": the order line's name
    label: str  # its bundle's label in the captures list
    writes: dict[str, str]  # keys (without "setting.") written over the user's file
    expect: dict[str, str]  # what each run's result.json must show CS2 ran with
    setting: video.Setting | None = None  # None: the baseline
    a: video.Choice | None = None
    b: video.Choice | None = None

    @property
    def is_base(self) -> bool:
        return self.setting is None


@dataclass(frozen=True)
class Launch:
    setup: Setup
    runs: int  # recorded in this launch, the map loading itself again between them
    warmup: bool = False  # one more run first, not recorded


@dataclass
class Options:
    runs: int = 3  # of each setup
    order: str = "rounds"
    repeats: str = "restart"
    every: int = 3  # settings between two baseline runs (or blocks)
    warmup: bool = False
    per_launch: int | None = None  # most runs in one launch with Reload map (None: a block's)
    label: str | None = None
    base: dict[str, str] = field(default_factory=dict)  # setting arg -> its baseline value
    tests: dict[str, list[str]] = field(default_factory=dict)  # setting arg -> test values


@dataclass
class Plan:
    base: Setup
    tests: list[Setup]
    launches: list[Launch]
    notes: list[str]  # settings or values left out, and why
    options: Options
    touches_file: bool  # False: the user's file is never backed up or changed
    base_words: list[str] = field(default_factory=list)  # each planned setting's baseline value

    @property
    def runnable(self) -> bool:
        """False when settings were planned but none of them can run (all left out)."""
        o = self.options
        return bool(self.tests or self.base.writes or not (o.tests or o.base))

    @property
    def runs(self) -> int:
        return sum(launch.runs for launch in self.launches)

    @property
    def seconds(self) -> float:
        return sum(
            LAUNCH_S + (launch.runs + (1 if launch.warmup else 0)) * RUN_S
            for launch in self.launches
        )

    def summary(self) -> str:
        n, k = self.runs, len(self.launches)
        warm = ", each launch after a warm-up run" if self.options.warmup else ""
        return (f"{n} run{'s' if n != 1 else ''} in {k} CS2 launch{'es' if k != 1 else ''}"
                f"{warm}, {_duration(self.seconds)}")  # fmt: skip

    def disk(self) -> str:
        gb = self.runs * CAPTURE_MB / 1000
        return f"about {gb:.1f} GB of captures" if gb >= 0.1 else ""

    def order_line(self) -> str:
        """The setups in run order: "A B1 B2 | A B2 B1 | A" (a launch each), "A×3" for runs in
        one launch, a bar before each baseline."""
        parts: list[str] = []
        for i, launch in enumerate(self.launches):
            word = launch.setup.short + (f"×{launch.runs}" if launch.runs > 1 else "")
            if launch.setup.is_base and i:
                prev = self.launches[i - 1].setup
                if not prev.is_base:
                    parts.append("|")
            parts.append(word)
        text = " ".join(parts)
        return text if len(text) <= ORDER_CHARS else text[: ORDER_CHARS - 1].rstrip() + "…"

    def lines(self) -> list[str]:
        """What the plan is, for the window's preview and the run's first lines."""
        out = [f"Baseline (A): {', '.join(self.base_words) or 'your settings'}"]
        out += [f"{t.short}: {t.label}" for t in self.tests]
        if self.tests:
            out.append(f"Order: {self.order_line()}")
        disk = self.disk()
        out.append(self.summary() + (f" ({disk})" if self.runs >= 50 else "") + ".")
        if self.tests and self.options.order == "rounds" and self.options.repeats == "reload":
            out.append("Rounds change the setup every run, so every run is a launch of its "
                       "own: Reload map applies to Blocks.")  # fmt: skip
        if not self.runnable:
            out = ["Nothing to run as planned: every value is left out (below)."]
        return out + self.notes


def _duration(seconds: float) -> str:
    """About how long: minutes up to an hour and a half, then hours and minutes."""
    minutes = max(1, round(seconds / 60))
    if minutes < 90:
        return f"about {minutes} min"
    return f"about {minutes // 60} h {minutes % 60:02d} min"


def _setting(arg: str) -> video.Setting | None:
    return next((s for s in video.SETTINGS if s.arg == arg), None)


YOURS = video.Choice("", "yours", ())  # a value the planner can't see (no file to read)


def build(pairs: dict[str, str] | None, opts: Options) -> Plan:
    """The plan from the user's cs2_video.txt (video.read; None when there's none to read: the
    preview still shows the order and the time) and the planner's options."""
    values = video.plain(pairs) if pairs is not None else {}
    notes: list[str] = []
    base: dict[str, video.Choice] = {}  # each setting in play at its baseline value
    writes: dict[str, str] = {}  # the baseline's values over the user's file
    changed_words: list[str] = []

    def mine(s: video.Setting) -> video.Choice | None:
        if pairs is None:
            return YOURS
        if s.key not in values:
            notes.append(f"{s.label}: not in your {video.FILE}, left as it is.")
            return None
        c = video.current(s, values)
        if c is None:
            low = " (Shadow quality Low is never run)" if s.key == "videocfg_shadow_quality" else ""
            notes.append(f"{s.label}: your value {values[s.key]} isn't one the planner offers"
                         f"{low}, left as it is.")  # fmt: skip
        return c

    for s in video.SETTINGS:
        if s.arg not in opts.base and s.arg not in opts.tests:
            continue
        own = mine(s)
        if own is None:
            continue
        want = opts.base.get(s.arg)
        c = video.choice(s, want) if want else own
        if c is None:
            notes.append(f"{s.label}: {want} isn't one of its values, left as it is.")
            c = own
        base[s.arg] = c
        if c is not own and c.value != own.value:
            writes.update(video.changes(own, c) if own is not YOURS else dict(c.keys))
            changed_words.append(f"{s.label} {c.word}")

    a_expect = {k: v for c in base.values() for k, v in c.keys}
    a_label = opts.label or (
        A_LABEL + (", with " + ", ".join(changed_words) if changed_words else "")
    )
    a = Setup("A", a_label, writes, a_expect)

    tests: list[Setup] = []
    for s in video.SETTINGS:
        picks = opts.tests.get(s.arg)
        if not picks or s.arg not in base:
            continue
        frm = base[s.arg]
        for pick in picks:
            if pick == video.STEP:
                if frm is YOURS:
                    to = None
                    notes.append(f"{s.label}: one step from your value, once your "
                                 f"{video.FILE} can be read.")  # fmt: skip
                else:
                    to = video.step(s, frm)
            else:
                to = video.choice(s, pick)
                if to is None:
                    notes.append(f"{s.label}: {pick} isn't one of its values, left out.")
            if to is None:
                continue
            if frm is not YOURS and to.value == frm.value:
                notes.append(f"{s.label} {to.word}: that's the baseline's value, left out.")
                continue
            if any(t.setting == s and t.b == to for t in tests):
                continue  # "One step" and the value it is, picked both
            change = dict(to.keys) if frm is YOURS else video.changes(frm, to)
            tests.append(Setup(
                f"B{len(tests) + 1}", f"{s.menu} {frm.word} → {to.word}",
                {**writes, **change}, {**a_expect, **dict(to.keys)}, s, frm, to,
            ))  # fmt: skip
    words = [
        f"{s.label} {base[s.arg].word}" + ("" if s.arg in opts.base else " (yours)")
        for s in video.SETTINGS if s.arg in base and base[s.arg] is not YOURS
    ]  # fmt: skip
    return Plan(a, tests, launches(a, tests, opts), notes, opts, bool(writes or tests), words)


def rounds(tests: list, n: int, every: int) -> list:
    """Rounds: an A (None), then up to `every` tests, again, then a last A. Each round starts
    with the next test, so none is always the one right after A."""
    out: list = []
    k = len(tests)
    for r in range(n):
        turn = tests[r % k :] + tests[: r % k]
        for i in range(0, k, every):
            out += [None, *turn[i : i + every]]
    return out + [None]


def launches(a: Setup, tests: list[Setup], opts: Options) -> list[Launch]:
    runs, every = max(1, opts.runs), max(1, opts.every)
    if not tests:
        blocks = [(a, runs)]
    elif opts.order == "rounds":
        blocks = [(t or a, 1) for t in rounds(tests, runs, every)]
    else:
        blocks = [(a, runs)]
        for i, t in enumerate(tests):
            blocks.append((t, runs))
            if (i + 1) % every == 0 or i + 1 == len(tests):
                blocks.append((a, runs))
    out: list[Launch] = []
    for setup, n in blocks:
        if opts.repeats == "reload":
            size = min(n, opts.per_launch or n)
            while n > 0:
                out.append(Launch(setup, min(size, n), opts.warmup))
                n -= size
        else:
            out += [Launch(setup, 1, opts.warmup)] * n
    return out
