"""Auto CS2 Benchmark: a Frametrace extension.

    python -m frametrace ext run cs2-auto --runs 5
    python -m frametrace ext run cs2-auto --runs 3 --aa --shadows

Runs the Frametrace CS2 benchmark map (frametrace_mirage, from the Steam Workshop) the given
number of times. Frametrace records the map's four sections (the camera cuts between them aren't
measured) and the numbers of each, keeps CS2's own VProf report with each run, and bundles the
runs. With settings named (--aa, --shadows, ...), it tests each of them one step from your own
value instead, against runs on your own settings in between (settingsqueue.py). Subscribe to the
map on the Workshop first, so Steam downloads it.
"""

from __future__ import annotations

import argparse

from . import markers, runner, settingsqueue, video

USAGE = "python -m frametrace ext run cs2-auto"


def run(host, argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=USAGE, description=__doc__.split("\n\n")[2].strip())
    ap.add_argument(
        "--runs", type=int, default=5,
        help="how many runs (5); with settings named, how many runs of each setting",
    )  # fmt: skip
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
        help="launch CS2 again after this many runs (default: all runs in one launch)",
    )
    ap.add_argument(
        "--cooldown", type=float, default=15, help="seconds between two launches of CS2 (15)"
    )
    tests = ap.add_argument_group(
        "settings to test",
        "each one step from your own value (one step cheaper, or up from the cheapest), "
        "against a run on your own settings before each run of it; cs2_video.txt is put back",
    )
    for s in video.SETTINGS:
        tests.add_argument(s.arg, action="store_true", help=s.menu)
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:  # --help, or a wrong option: argparse has said why
        return int(e.code or 0)
    workshop_id = args.workshop_id or markers.WORKSHOP_ID
    if not workshop_id.isdigit():
        host.say(f"A Workshop ID is a number, like {markers.WORKSHOP_ID}.")
        return 2
    if args.runs < 1:
        host.say("--runs must be 1 or more.")
        return 2
    if args.runs_per_launch is not None and args.runs_per_launch < 1:
        host.say("--runs-per-launch must be 1 or more.")
        return 2
    plan = runner.Plan(
        workshop_id=str(workshop_id),
        runs=args.runs,
        map_name=args.map_name or None,
        label=args.label,
        bundle=not args.no_bundle,
        cooldown_s=args.cooldown,
        per_launch=args.runs_per_launch,
    )
    ticked = [s for s in video.SETTINGS if getattr(args, s.arg[2:].replace("-", "_"))]
    if ticked:
        return _queue(host, plan, ticked)
    try:
        done = runner.run_all(host, plan)
    except runner.RunFailed as e:
        host.say(str(e))
        return 1
    host.say(f"Done: {len(done)} of {plan.runs} runs saved.")
    return 0 if len(done) == plan.runs else 1


def _queue(host, plan: runner.Plan, ticked: list[video.Setting]) -> int:
    """The settings queue: one CS2 launch per run, whatever CS2 launches says."""
    if plan.per_launch != 1:
        host.say("The settings queue launches CS2 for every run: it changes settings only while "
                 "CS2 is closed.")  # fmt: skip
    plan.per_launch = 1
    try:
        out = settingsqueue.run_queue(host, plan, ticked, plan.runs)
    except runner.RunFailed as e:
        host.say(str(e))
        return 1
    host.say(f"Done: {len(out.saved)} of {out.total} runs saved.")
    return 0 if len(out.saved) == out.total and out.restored else 1
