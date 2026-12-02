"""Auto CS2 Benchmark: a Frametrace extension.

    python -m frametrace ext run cs2-auto --workshop-id 1234567890 --runs 5

Runs the Frametrace CS2 benchmark map (frametrace_mirage, from the Steam Workshop) the given
number of times. Every run is a fresh CS2 launch; Frametrace records the map's four sections
(the camera cuts between them aren't measured) and the numbers of each, and bundles the runs.
The Workshop ID is remembered after the first use.
"""

from __future__ import annotations

import argparse

from . import runner

USAGE = "python -m frametrace ext run cs2-auto"


def run(host, argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=USAGE, description=__doc__.split("\n\n")[2].strip())
    ap.add_argument("--runs", type=int, default=5, help="how many runs (5)")
    ap.add_argument("--workshop-id", help="the map's Steam Workshop ID (remembered)")
    ap.add_argument("--map-name", help="add the map's name after the ID, if CS2 needs it")
    ap.add_argument("--label", help="a name for the bundle of runs in the captures list")
    ap.add_argument("--no-bundle", action="store_true", help="leave the runs as separate rows")
    ap.add_argument("--cooldown", type=float, default=15, help="seconds between runs (15)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:  # --help, or a wrong option: argparse has said why
        return int(e.code or 0)
    config = runner.load_config(host)
    workshop_id = args.workshop_id or config.get("workshop_id")
    if not workshop_id or not str(workshop_id).isdigit():
        host.say("Give the map's Workshop ID once: --workshop-id <number>.")
        return 2
    if args.workshop_id and args.workshop_id != config.get("workshop_id"):
        runner.save_config(host, {**config, "workshop_id": args.workshop_id})
    if args.runs < 1:
        host.say("--runs must be 1 or more.")
        return 2
    plan = runner.Plan(
        workshop_id=str(workshop_id),
        runs=args.runs,
        map_name=args.map_name,
        label=args.label,
        bundle=not args.no_bundle,
        cooldown_s=args.cooldown,
    )
    try:
        done = runner.run_all(host, plan)
    except runner.RunFailed as e:
        host.say(str(e))
        return 1
    host.say(f"Done: {len(done)} of {plan.runs} runs saved.")
    return 0 if len(done) == plan.runs else 1
