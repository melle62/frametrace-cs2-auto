# Auto CS2 Benchmark

A [Frametrace](https://github.com/melle62/frametrace) extension. It runs the Frametrace CS2
benchmark map (`frametrace_mirage`, Steam Workshop) as many times as you ask, and Frametrace
records every run on its own: the map's four sections (90.5 s), joined end to end, with the
numbers of each. The camera cuts between sections and the title flyover aren't measured. With
each run it keeps CS2's own performance report (VProf) next to PresentMon over the same seconds.
The runs land in the captures list as one bundle.

Tick settings in its panel and it becomes a **settings queue** instead: each ticked CS2 setting
moved one step from your own value, with runs on your own settings between them (A B1 B2 B3 A
…), each run a CS2 launch of its own. Your runs become the baseline, each setting's runs a bundle
bound to it, and the queue prints what each setting costs against yours.

Version 2 of the map repeats itself, so CS2 launches once for all the runs: about 2 min a run
after the first load. With version 1 CS2 launches fresh for each run (about 2.5 min a run).
Start it and walk away.

## What it touches

Launches CS2 through Steam with two launch options for that start only (`-condebug`, which
makes CS2 write `game\csgo\console.log`, and `+map_workshop <id> frametrace_mirage`), reads `console.log`,
brings CS2's window to the front when the map is ready (as a click on it in the taskbar does),
checks that it stays in front while it measures, and closes the game window when a run ends. With settings ticked it also backs up `cs2_video.txt` (Steam
`userdata\<account>\730\local\cfg\`), changes one setting in it while CS2 is closed, and puts it
back exactly as it was: before each run on your settings, at the end, and, if the queue never
ended (a crash, a power cut), before Frametrace's next run. Without ticks it changes no settings
files. It never touches the game process: no injection, no overlay, no memory reads, no key
presses. Frametrace measures with PresentMon (Windows' event tracing), which works with VAC
running.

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
and **Start**. Under them, **Settings to test**: one checkbox per setting (frametrace PR #56
draws them as a grid; an older window puts them all in the options row). Its lines show under
it while it runs; **Stop** closes CS2, throws the run in progress away and puts
`cs2_video.txt` back. The finished runs appear in the captures list as they're saved.

From the command line:

```powershell
python -m frametrace ext run cs2-auto --runs 5
python -m frametrace ext run cs2-auto --runs 3 --aa --shadows --particles
python -m frametrace ext run cs2-auto --help
```

| Option | |
|---|---|
| `--runs N` | how many runs (5); with settings ticked, how many runs of each setting |
| `--workshop-id ID` | run another Workshop item, a test upload say (default 3849621772, for that run only) |
| `--map-name NAME` | the map's name after the Workshop ID (`frametrace_mirage`; CS2 goes back to the menu without it) |
| `--label TEXT` | a name for the bundle in the captures list |
| `--no-bundle` | leave the runs as separate rows |
| `--runs-per-launch N` | close and launch CS2 again after N runs (default: all runs in one launch). With 1, every run is a fresh launch and still has its VProf report |
| `--cooldown S` | seconds between two launches of CS2 (3; 15 until 0.4.3) |
| `--aa` `--shadows` `--textures` `--filtering` `--shaders` `--particles` `--ao` `--hdr` `--parallax` `--fsr` `--reflex` | the settings queue: test these settings (below) |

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
   frametrace_mirage`. If CS2's process doesn't appear within 20 s (Steam can ignore a launch
   that comes right after CS2 closed), Frametrace asks Steam once more.
2. The map loads and CS2 starts its profiler (`[VProf] VProfLite started.`): Frametrace starts
   PresentMon. Then the map starts itself; `FRAMETRACE map=frametrace_mirage version=2
   event=ready` is the camera taking over, 4.5 s before the start marker in version 3 (14 s in
   versions 1 and 2).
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
so the run would measure that. CS2 is started by Steam, so Windows opens it behind the window you
were in (Frametrace, or the terminal). At "ready", before the measuring starts, Frametrace
brings CS2 to the front (`Host.focus`, frametrace PR #57): it restores CS2's window if
minimized and activates it, as a click in the taskbar does. Nothing is sent to CS2: no key press, no message. Each run that needed it says
`CS2 brought to the front (… was in front).` If that doesn't work (or the Frametrace is older),
it tells you to click into CS2 before the measuring starts.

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

## The settings queue

Tick one or more settings and Start. With 3 settings and Runs at 3:

    A B1 B2 B3 | A B2 B3 B1 | A B3 B1 B2 | A        13 runs, one CS2 launch each

A is your own `cs2_video.txt`, exactly as it was. B is that file with one setting moved one
step. The settings share the runs on your settings: at most 3 settings run between two of them
(until 0.4.3 each setting had one of its own: 19 runs for the same queue). The dev PC's level
drifts about 1% in 12 minutes (2026-12-02), so each B run is measured against the A run before
and the A run after it, each weighted by how near it is: a steady drift cancels. Each round
starts with the next setting, and a queue stopped early still has every ticked setting measured
in the rounds it finished. Expect about 2.4 minutes a run.

**Which step.** One step cheaper than your value; if yours is already the cheapest the queue
allows, one step up. One config key changes per test, so every pair counts as a one-change
comparison in the shared data. Values are from the frametrace-cs2 skill's settings map:

| Checkbox | Menu name | `cs2_video.txt` key | Values, cheapest first |
|---|---|---|---|
| Anti-aliasing | Multisampling Anti-Aliasing Mode | `msaa_samples` | 0 None, 2 2X, 4 4X, 8 8X; from CMAA2 (`r_csgo_cmaa_enable` 1) the step is CMAA2 → None |
| Shadow quality | Global Shadow Quality | `videocfg_shadow_quality` | 1 Medium, 2 High, 3 Very High (never Low) |
| Texture detail | Model / Texture Detail | `videocfg_texture_detail` | 0 Low, 1 Medium, 2 High |
| Texture filtering | Texture Filtering Mode | `r_texturefilteringquality` | 0 Bilinear, 1 Trilinear, 2-5 Anisotropic 2X-16X |
| Shader detail | Shader Detail | `shaderquality` | 0 Low, 1 High |
| Particle detail | Particle Detail | `videocfg_particle_detail` | 0 Low, 1 Medium, 2 High, 3 Very High |
| Ambient occlusion | Ambient Occlusion | `videocfg_ao_detail` | 0 Disabled, 2 Medium, 3 High |
| HDR | High Dynamic Range | `videocfg_hdr_detail` | 3 Performance, -1 Quality |
| Parallax occlusion | Parallax Occlusion Mapping | `videocfg_parallax_detail` | 0 Disabled, 1 Enabled |
| FSR | FidelityFX Super Resolution | `videocfg_fsr_detail` | 4 Performance … 1 Ultra Quality, 0 Disabled |
| NVIDIA Reflex | NVIDIA Reflex Low Latency | `r_low_latency` | 0 Disabled, 1 Enabled, 2 Enabled + Boost |

Never tested, by Melvin's rules: Dynamic Shadows (its only other value is Sun Only), Global
Shadow Quality Low (from Low the setting is left out), Boost Player Contrast. A setting missing
from your file, or at a value not on its list, is left out with a line saying so.

**Each run.** CS2 must be closed. The queue puts the file back as it was, writes the one change
for a B run and reads it back, then records the run as `--runs-per-launch 1` does. After CS2
closes, Frametrace reads the settings into the run's `result.json` from the same file: if a
tested key isn't at the value the run was meant to have (Steam Cloud putting an older file back
at launch, or CS2 rewriting a value), the run is labelled `Not counted: …` and the queue stops.
The same happens when Frametrace read the settings from another file: before frametrace PR #62
it took the Workshop Tools' `cs2_video_tools.txt` when that was newer (the first queue on the
dev PC, 2026-12-03), and the line then names that file.
A failed run is run again with the same file; two in a row stop the queue.

**In the captures list.** Your runs are one bundle labelled *Your settings* (or the Name you
gave) and made the baseline; each setting's runs are a bundle labelled with its change
(*Global Shadow Quality High → Medium*), bound to the baseline. The baseline's page ranks them
for your goal, and Compare and the frametrace-cs2 skill read them like hand-made runs. All runs
are tagged `Frametrace Mirage v2`.

**At the end** (also after Stop) the file is put back, and each setting gets one line against
the A runs either side of its runs: the mean change in average FPS, 1% low and PC latency, the range
over its runs, and *within noise* (under Compare's bands: 1% average, 3% lows and latency) or
*runs disagree*:

    Against your settings, either side of each run (noise: average 1%, lows and latency 3%):
    Multisampling Anti-Aliasing Mode None → 2X MSAA, 5 runs: average -1.3% (-2.2 to -0.6), 1% low +0.1% (-1.3 to +0.9) within noise, PC latency +4.3% (+3.3 to +5.7)

(The dev PC's first queue, 2026-12-03, Mirage v2.)

### Settings queue: first runs (dev PC)

- [ ] The panel with frametrace PR #56: the checkbox grid at 100%, 125% and 150%.
- [ ] Steam Cloud doesn't put an older `cs2_video.txt` back between launches (no run labelled
      *Not counted*).
- [ ] CS2 reads the edited file at launch: a B run's GPU busy moves the way the change should
      (MSAA 4X → 2X: lower).
- [ ] `r_low_latency` is in `cs2_video.txt` (Reflex is otherwise left out), and Ambient
      Occlusion Medium is `2` in CS2's menu.
- [ ] Stop mid-queue: CS2 closes, the file is back, the lines so far are printed.
- [ ] CS2 comes to the front on its own at every launch (0.4.1): `CS2 brought to the front`,
      no click needed, also with the Frametrace window or a terminal in front.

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
