"""Auto CS2 Benchmark: a Frametrace extension.

    python -m frametrace ext run cs2-auto --runs 5
    python -m frametrace ext run cs2-auto --runs 3 --aa 2,4 --shadows --order blocks

Runs the Frametrace CS2 benchmark map (frametrace_mirage, from the Steam Workshop), or a Workshop
map you add to the Map list (--map 3240880604:de_dust2), and records every run on its own.
Frametrace records the Frametrace map's four sections (the camera cuts between them
aren't measured) and the numbers of each, keeps CS2's own VProf report with each run, and
bundles the runs. With settings to test (--aa 2,4, --shadows, ...) its Capture planner
(planner.py) runs each test value against a baseline, your own settings or the baseline values
you set (--aa-base 2), in rounds or blocks, a CS2 restart or a map reload between runs, with a
warm-up run after each launch if you like; your cs2_video.txt is put back at the end. Subscribe
to the map on the Workshop first, so Steam downloads it.

preview(look, argv) gives the window the plan before Start: the setups, their order, the CS2
launches and how long it takes. add_choice(look, arg, text) reads a map the user adds to the
Map list: its Workshop ID and name (maps.py).

A map other than Frametrace's prints none of its markers, so it is measured whole, from map
load to CS2's report as the map ends, one CS2 launch per run, without a warm-up run.
"""

from __future__ import annotations

import argparse
import contextlib
import io

from . import maps, markers, planner, runner, settingsqueue, video

USAGE = "python -m frametrace ext run cs2-auto"


def _words(s: video.Setting) -> str:
    return ", ".join(f"{c.value} {c.word}" for c in video.choices(s))


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog=USAGE, description=__doc__.split("\n\n")[2].strip())
    ap.add_argument(
        "--map",
        default=maps.BUILTIN,
        help=f"the map: {maps.BUILTIN} (the Frametrace CS2 benchmark map, the default) or a "
             "Workshop map by its ID and name, 3240880604:de_dust2: measured from map load to "
             "its end, a CS2 launch per run",
    )  # fmt: skip
    ap.add_argument("--runs", type=int, default=3, help="runs of each setup (3)")
    ap.add_argument(
        "--order", choices=planner.ORDERS, default="rounds",
        help="rounds: a baseline run, then one run of each test, again (a launch per run); "
             "blocks: each setup's runs in a row (rounds)",
    )  # fmt: skip
    ap.add_argument(
        "--repeats", choices=planner.REPEATS,
        help="restart: CS2 is launched again for every run (the default); reload: a block's "
             "runs in one launch, the map loading itself again between them",
    )  # fmt: skip
    ap.add_argument("--every", type=int, default=3, help="tests between two baselines (3)")
    ap.add_argument("--warmup", action="store_true", help="a run after each launch, unrecorded")
    ap.add_argument(
        "--workshop-id",
        help=f"run another Workshop item, a test upload say (default {markers.WORKSHOP_ID})",
    )
    ap.add_argument(
        "--map-name",
        default=markers.MAP,
        help=f"the map's name after the Workshop ID ({markers.MAP}; an empty string leaves it out)",
    )
    ap.add_argument("--label", help="a name for the bundle of runs in the captures list")
    ap.add_argument("--no-bundle", action="store_true", help="leave the runs as separate rows")
    ap.add_argument(
        "--runs-per-launch",
        type=int,
        help="the most runs in one CS2 launch (implies --repeats reload; 1 is --repeats restart)",
    )
    ap.add_argument(
        "--cooldown", type=float, default=3, help="seconds between two launches of CS2 (3)"
    )
    tests = ap.add_argument_group(
        "settings to test",
        f"values to test against the baseline, comma-separated; without values, one step from "
        f"the baseline's value ({video.STEP}). cs2_video.txt is put back at the end",
    )
    for s in video.SETTINGS:
        tests.add_argument(s.arg, nargs="?", const=video.STEP, metavar="VALUES",
                           help=f"{s.menu}: {_words(s)}")  # fmt: skip
    base = ap.add_argument_group(
        "baseline values", "the baseline's value of a setting, if not yours"
    )
    for s in video.SETTINGS:
        base.add_argument(s.arg + "-base", metavar="VALUE", help=f"{s.menu}: {_words(s)}")
    return ap


def options(args) -> planner.Options | str:
    """The planner's options from the parsed arguments, or what's wrong with them."""
    if args.runs < 1:
        return "--runs must be 1 or more."
    if args.every < 1:
        return "--every must be 1 or more."
    if args.runs_per_launch is not None and args.runs_per_launch < 1:
        return "--runs-per-launch must be 1 or more."
    repeats = args.repeats or (
        "reload" if args.runs_per_launch and args.runs_per_launch > 1 else "restart"
    )
    opts = planner.Options(
        runs=args.runs, order=args.order, repeats=repeats, every=args.every,
        warmup=args.warmup, per_launch=args.runs_per_launch, label=args.label,
    )  # fmt: skip
    for s in video.SETTINGS:
        name = s.arg[2:].replace("-", "_")
        known = {c.value for c in video.choices(s)}
        picks = getattr(args, name)
        if picks:
            values = [v.strip() for v in picks.split(",") if v.strip()]
            wrong = [v for v in values if v not in known and v != video.STEP]
            if wrong:
                return f"{s.arg}: {', '.join(wrong)} isn't one of {_words(s)} or {video.STEP}."
            opts.tests[s.arg] = values
        own = getattr(args, name + "_base")
        if own:
            if own not in known:
                return f"{s.arg}-base: {own} isn't one of {_words(s)}."
            opts.base[s.arg] = own
    return opts


WHOLE = "measured from map load to CS2's report as it ends, a CS2 launch per run"


def pick(args) -> maps.Map | str:
    """The map to run, or what's wrong: --map, or --workshop-id (a test upload of the
    Frametrace map, with --map-name)."""
    m = maps.parse(args.map)
    if isinstance(m, str):
        return m
    if args.workshop_id:
        if not m.builtin:
            return "Give --map or --workshop-id, not both."
        if not args.workshop_id.isdigit():
            return f"A Workshop ID is a number, like {markers.WORKSHOP_ID}."
    return m


def whole_options(opts: planner.Options) -> tuple[planner.Options, list[str]]:
    """A map measured whole doesn't load itself again: a launch per run, no warm-up run."""
    notes = []
    if opts.warmup:
        notes.append("No warm-up run: this map doesn't load itself again.")
    if opts.repeats == "reload" or (opts.per_launch or 1) > 1:
        notes.append("Restart CS2 between runs: this map doesn't load itself again.")
    opts.warmup, opts.repeats, opts.per_launch = False, "restart", None
    return opts, notes


def add_choice(look, arg: str, text: str) -> dict | str:
    """A map the user adds to the Map list, from its Workshop ID and name (maps.entry)."""
    if arg != "--map":
        return {"label": text, "value": text}
    return maps.entry(look, text)


def preview(look, argv: list[str]) -> list[str]:
    """The plan for these options, for the window before Start: read from the user's
    cs2_video.txt, nothing changed."""
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            args = parser().parse_args(argv)
        except SystemExit:
            return [f"These options don't parse: see {USAGE} --help."]
    m = pick(args)
    if isinstance(m, str):
        return [m]
    opts = options(args)
    if isinstance(opts, str):
        return [opts]
    head: list[str] = []
    if not m.builtin:
        opts, notes = whole_options(opts)
        head.append(f"{m.label}: {WHOLE}. Times are worked out for the Frametrace map's runs.")
        if maps.downloaded(look, m.workshop_id) is False:
            head.append(
                f"Steam hasn't downloaded {m.workshop_id} yet: subscribe to it on the Workshop."
            )
        head += notes
    path, _ = video.find(look.steam_root())
    pairs = None
    if path is not None:
        try:
            pairs = video.read(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pairs = None
    cp = planner.build(pairs, opts)
    lines = head + cp.lines()
    if pairs is None and cp.touches_file:
        lines.append(f"No {video.FILE} to read yet: CS2 writes it when it first starts.")
    return lines


def run(host, argv: list[str]) -> int:
    try:
        args = parser().parse_args(argv)
    except SystemExit as e:  # --help, or a wrong option: argparse has said why
        return int(e.code or 0)
    m = pick(args)
    if isinstance(m, str):
        host.say(m)
        return 2
    opts = options(args)
    if isinstance(opts, str):
        host.say(opts)
        return 2
    benchmark = None
    if m.builtin:
        workshop_id, map_name = args.workshop_id or m.workshop_id, args.map_name or None
    else:
        workshop_id, map_name = m.workshop_id, m.name
        if maps.downloaded(host, m.workshop_id) is False:
            host.say(f"Steam hasn't downloaded {m.label} yet: subscribe to it on the Workshop "
                     f"({maps.PAGE.format(m.workshop_id)}), then start again.")  # fmt: skip
            return 2
        opts, notes = whole_options(opts)
        for note in notes:
            host.say(note)
        benchmark = maps.tag(m, maps.revision(host, m.workshop_id))
        host.say(f"{m.label}: {WHOLE}. Its runs are tagged {benchmark}.")
    plan = runner.Plan(
        workshop_id=str(workshop_id),
        runs=opts.runs,
        map_name=map_name,
        label=args.label,
        bundle=not args.no_bundle,
        cooldown_s=args.cooldown,
        per_launch=1 if opts.repeats == "restart" else args.runs_per_launch,
        warmup=opts.warmup,
        whole=not m.builtin,
        benchmark=benchmark,
    )
    if opts.tests or opts.base:
        try:
            out = settingsqueue.run_plan(host, plan, opts)
        except runner.RunFailed as e:
            host.say(str(e))
            return 1
        host.say(f"Done: {len(out.saved)} of {out.total} runs saved.")
        return 0 if len(out.saved) == out.total and out.restored else 1
    host.say(f"Capture plan: {planner.build(None, opts).summary()}.")
    try:
        done = runner.run_all(host, plan)
    except runner.RunFailed as e:
        host.say(str(e))
        return 1
    host.say(f"Done: {len(done)} of {plan.runs} runs saved.")
    return 0 if len(done) == plan.runs else 1
