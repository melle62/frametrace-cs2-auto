# Auto CS2 Benchmark

A [Frametrace](https://github.com/melle62/frametrace) extension. It runs the Frametrace CS2
benchmark map (`frametrace_mirage`, Steam Workshop) as many times as you ask, and Frametrace
records every run on its own: the map's four sections (90.5 s), joined end to end, with the
numbers of each. The camera cuts between sections and the title flyover aren't measured. With
each run it keeps CS2's own performance report (VProf) next to PresentMon over the same seconds.
The runs land in the captures list as one bundle.

Version 2 of the map repeats itself, so CS2 launches once for all the runs: about 2 min a run
after the first load. With version 1 CS2 launches fresh for each run (about 2.5 min a run).
Start it and walk away.

## What it touches

Launches CS2 through Steam with two launch options for that start only (`-condebug`, which
makes CS2 write `game\csgo\console.log`, and `+map_workshop <id> frametrace_mirage`), reads `console.log`,
checks which program's window is in front while it measures, and closes the game window when a
run ends. It changes no settings files and never touches the game
process: no injection, no overlay, no memory reads, no key presses. Frametrace measures with
PresentMon (Windows' event tracing), which works with VAC running.

The map itself hides the HUD while it measures (`cl_drawhud 0`, on again for the title card and
after the run) and turns on `sv_cheats` on its own local server; it changes nothing
else.

## Install

Needs Frametrace with the extension API (`python -m frametrace ext` answers), Steam and CS2, and
the map: subscribe to
[Frametrace CS2 Benchmark – Mirage](https://steamcommunity.com/sharedfiles/filedetails/?id=3849621772)
(Workshop ID 3849621772) once, so Steam downloads it.

```powershell
git clone https://github.com/melle62/frametrace-cs2-auto
python -m frametrace ext install frametrace-cs2-auto
```

## Run

In the Frametrace window (with frametrace PR #54): click **Counter-Strike 2** in the captures
list. Auto CS2 Benchmark's panel is at the top of its page: **Runs**, **CS2 launches** (*One per
run*, the default since the 2026-12-02 sessions, or *One for all*), a **Name** for the bundle,
and **Start**. Its lines show under it while it runs; **Stop** closes CS2 and throws the run in
progress away. The finished runs appear in the captures list as one bundle.

From the command line:

```powershell
python -m frametrace ext run cs2-auto --runs 5
python -m frametrace ext run cs2-auto --help
```

| Option | |
|---|---|
| `--runs N` | how many runs (5) |
| `--workshop-id ID` | run another Workshop item, a test upload say (default 3849621772, for that run only) |
| `--map-name NAME` | the map's name after the Workshop ID (`frametrace_mirage`; CS2 goes back to the menu without it) |
| `--label TEXT` | a name for the bundle in the captures list |
| `--no-bundle` | leave the runs as separate rows |
| `--runs-per-launch N` | close and launch CS2 again after N runs (default: all runs in one launch). With 1, every run is a fresh launch and still has its VProf report |
| `--cooldown S` | seconds between two launches of CS2 (15) |

CS2 must be closed when you start. Ctrl+C stops: the run in progress is thrown away and CS2 is
closed. Each run is tagged with the benchmark `Frametrace Mirage v<map version>`, so the
captures list gives the map's runs their own base. The report written for each run asks for
the goal the Frametrace window is set to.

At the end it prints how far apart the runs are, overall and per section: (max - min) / mean
for the average and the lows, and how long each section was in each run. Compare's noise bands
are 1% for the average and 3% for 1% lows, so a map that repeats well stays inside them.

## How a run works

1. Follow `console.log` from its current end (on a thread of its own, so every line is stamped
   when CS2 writes it), then `steam -applaunch 730 -condebug +map_workshop 3849621772
   frametrace_mirage`.
2. The map loads and CS2 starts its profiler (`[VProf] VProfLite started.`): Frametrace starts
   PresentMon. Then the map starts itself; `FRAMETRACE map=frametrace_mirage version=2
   event=ready` is the camera taking over, 14 s before anything is measured.
3. `event=start`, each `section=<n> ... event=start` / `event=end`, then `event=end`: each line
   is stamped on the counter PresentMon stamps frames with, so the cut is exact.
4. Version 2 loads itself again at `event=end`. As the map unloads CS2 prints its VProf report
   (frames, `FPS: Avg=…, P1=…` and the time per frame of each part of the engine). Frametrace
   stops the recording, which is quick, and starts the next one before the map has loaded
   again; the next run starts by itself.
5. After the last run CS2 is closed with a normal window close (`taskkill` without `/F`). Only
   then are the recordings analyzed, so no analysis takes CPU time from a run: Frametrace keeps
   the frames inside the sections (the 1.5 s after each camera cut, which the map leaves
   unmeasured, stays out), works out each section, and saves CS2's report with the run
   (`result.json` `game_report`) next to PresentMon's numbers over the same seconds.

Version 1 of the map doesn't reload, so with it each run is a launch of its own, without a VProf
report (CS2 prints none when it quits), and a 15 s cool-down between launches.

**CS2's report covers the whole map**: from loading to the end marker, so the title flyover and
the camera cuts are in it. A Workshop map may not run `vprof_reset` (CS2 answers `DISALLOWED
WORKSHOP COMMANDS`), so it can't be limited to the sections. That's why Frametrace compares it
with PresentMon over exactly the seconds it covers, from `VProfLite started.` to the report. P1
in the report is 1000 / P99 frame time, the same as Frametrace's 1% low. In the console each run
says `CS2's own count`, and the result lines add `VProf … PresentMon … over the same … s`; the
first run after a launch is marked, and the summary compares it with the later runs.

Leave CS2 in front while it measures: in the background CS2 slows itself down (to about 40 FPS),
so the run would measure that. At "ready" it tells you when another window is in front, and you
have until the measuring starts to click into CS2.

A run fails, and is thrown away, if the map doesn't reach "ready" within 5 min, a marker is
more than 2 min late, CS2 closes during the run, or CS2 isn't the window in front at any check
once the measuring starts (every 2 s). A failed run is run again, so the bundle still has the
runs you asked for, up to 2 times in all. Two failed runs in a row stop the queue; so does a CS2
that won't close, or a map build older than version 1. With version 2, the runs recorded before
a failure are kept and CS2 is launched again for the rest. Needs Frametrace with
`Capture.stop()` (melle62/frametrace#52); an older one is told to update. Checking the window in
front needs `Host.foreground()`; without it, it runs without that check.

## First runs (dev PC, 2026-12-02)

5 runs, 7800X3D and RTX 4070 Ti SUPER, Melvin's own CS2 settings.

- [x] The launch line loads the map without any menu, with the map's name after the ID
      (`+map_workshop 3849621772 frametrace_mirage`). With the ID alone, CS2 starts loading
      and goes back to the main menu.
- [x] CS2 writes `console.log` with `-condebug`, and every marker came through.
- [x] Marker timing: the sections measured 24.98, 24.97, 20.01 and 20.52 s (the map's 25, 25,
      20 and 20.5 s), and the runs differed by 0.024-0.088 s.
- [x] `taskkill` without `/F` closes CS2: 5 of 5 runs saved.
- [ ] Repeatability: runs 1, 2, 3 and 5 were 611.0-618.4 FPS average (1.2% apart) and
      190.4-194.7 FPS 1% low (2.2%). Run 4 was 635.6 and 197.8, about 3% faster in every
      section, so all five spread 4.0% and 3.8%. Open: why run 4 was faster.
- [ ] The runs show in the Frametrace window as one bundle, tagged `Frametrace Mirage v1`.
- [x] CS2's VProf report: printed on `disconnect` and on a map reload, never when CS2 quits
      (so version 1's runs have none). `vprof_reset` after the map has loaded limits it, but a
      Workshop map may not run it. The map's script can reload the map (tested in tools mode).
- [x] Version 2: all runs in one launch, each with its VProf report. CS2's average and
      PresentMon's over the same seconds agree within 0.1% in 15 runs; CS2's P1 jumps around
      (196-223) where PresentMon's stays within 199-208, so the 1% low stays PresentMon's.
- [ ] Repeatability in one launch: three sessions of 5 spread 2.2%, 1.5% and 1.4%. The runs get
      slower through a launch: the first is 0.9-1.8% faster than the later ones, and the CPU's
      time per frame grows (1.232 to 1.260 ms) while the GPU's stays at 1.05 ms. The CPU clock
      stays at about 4,760 MHz the whole time (logged once a second), so it isn't heat: CS2
      itself gets slower over map reloads. Next: 5 runs with `--runs-per-launch 1` to compare.
- [x] A run with CS2 behind another window is caught. In the third session run 1 had CS2 in the
      background and saved 40.6 FPS next to 613.6-634.0; the runner now throws such a run away
      and runs it again.
- [ ] Repeatability, sessions 2 and 3: one run in five is again 2-3% faster (632.6 and 634.0
      FPS against 611-619). An `nvidia-smi` log of session 3 shows the same GPU clocks in every
      run (2745 MHz core, 10501 MHz memory, P0, 52-54 °C), but from about the start marker the
      fast run kept the GPU about 63% busy against 72% and drew 4-5 W less: less work per frame,
      not a faster GPU. Next: the present mode per section.

## Next

Settings A/B: a baseline bundle, then one bundle per changed setting (written to
`cs2_video.txt` while CS2 is closed, backed up and put back by Frametrace), interleaved
A/B/A/B, labelled with their change. The list of settings comes from the frametrace-cs2 skill.

## Develop

```powershell
pip install -e <path to frametrace> pytest ruff
python -m pytest tests
ruff check .
```

The repo root is the extension package (`__init__.py` with `run(host, argv)`); the tests load
it as Frametrace does, under the name `frametrace_ext_cs2_auto`. Stdlib only, Python 3.10. The
extension API is described in Frametrace's
[`docs/extensions.md`](https://github.com/melle62/frametrace/blob/main/docs/extensions.md).
