# Auto CS2 Benchmark

A [Frametrace](https://github.com/melle62/frametrace) extension. It runs the Frametrace CS2
benchmark map (`frametrace_mirage`, Steam Workshop) as many times as you ask, and Frametrace
records every run on its own: the map's four sections (90.5 s), joined end to end, with the
numbers of each. The camera cuts between sections and the title flyover aren't measured. With
each run it keeps CS2's own performance report (VProf) next to PresentMon over the same seconds.
The runs land in the captures list as one bundle.

Its **Capture planner** tests CS2 settings for you: pick test values for the settings you want
(one step from yours, or any of the menu's values, several at a time), and a baseline to test
them against (your own settings, or other values). Choose the order (rounds or blocks), whether
CS2 restarts or the map reloads between a setup's runs, and a warm-up run after each launch. The
panel shows the plan and how long it takes before you press Start. Your baseline runs become
the baseline in the captures list, each test's runs a bundle bound to it, and it prints what
each test costs against the baseline.

It can also run **another Workshop map** you add to its Map list by the map's Workshop ID and
name, such as Angel's CS2 FPS BENCHMARK DUST2 (`3240880604 de_dust2`). Such a map prints none of
the Frametrace map's markers, so each run is measured whole: from the map loading to CS2's report
as the map ends (see [Other Workshop maps](#other-workshop-maps)).

The Frametrace map (version 2 and later) repeats itself, so one CS2 launch can give many runs: a launch
costs about 37 s, a run about 106 s with map version 3. Start it and walk away: while it runs
Windows doesn't sleep (frametrace PR #64), and the plan's record is written beside the captures
as it goes.

## What it touches

Launches CS2 through Steam with two launch options for that start only (`-condebug`, which
makes CS2 write `game\csgo\console.log`, and `+map_workshop <id> frametrace_mirage`, or the
Workshop map you added), reads `console.log` (and, for a map you add, the Workshop item's folder
and `appworkshop_730.acf`: is it downloaded, its map name, when it was last updated), brings CS2's window to the front when the map is ready (as a click on it in the
taskbar does), checks that it stays in front while it measures, and closes the game window when
a run ends. With settings planned it also backs up `cs2_video.txt` (Steam
`userdata\<account>\730\local\cfg\`), writes the planned values in it while CS2 is closed, and
puts it back exactly as it was: before each launch, at the end, and, if the plan never ended (a
crash, a power cut), before Frametrace's next run. With nothing planned it changes no settings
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

Needs Frametrace with frametrace PR #63 (grouped fields, tables, several values, a preview);
an older one refuses this version's options.
The Map list's **Add map** and **Remove** need frametrace PR #67; an older Frametrace shows the
list with the Frametrace map only (the command line's `--map` works either way).

In the Frametrace window: click **Counter-Strike 2** in the captures list. Auto CS2
Benchmark's panel is at the top of its page:

- **Map**: *Frametrace Mirage*, or a Workshop map you added. **Add map** asks for its Workshop
  ID and name, like `3240880604 de_dust2` (with the map downloaded, the ID alone will do: the
  name is read from the item). **Remove** takes the map that's picked out of the list.
- **Name**: a name for the baseline's bundle (or, with nothing planned, for the runs).
- **Capture planner**: **Runs per setup**, **Order** (*Rounds* or *Blocks*), **Between runs**
  (*Restart CS2* or *Reload map*), **Tests per baseline**, **Warm-up run after each launch**.
- **Settings**: a row per setting. **Baseline**: *Yours*, or a value of its own. **Test values**:
  tick *One step* or any of the menu's values; leave it at `–` to keep the setting out.
- **The plan**, under it: the baseline's values, each test, the order, the runs, the CS2
  launches and about how long, read from your `cs2_video.txt` and redrawn as you change
  anything. Then **Start**.

Its lines show under it while it runs; **Stop** closes CS2, throws the run in progress away and
puts `cs2_video.txt` back. The finished runs appear in the captures list as they're saved.

From the command line:

```powershell
python -m frametrace ext run cs2-auto --runs 5 --repeats reload
python -m frametrace ext run cs2-auto --runs 3 --aa 2,4 --shadows --particles
python -m frametrace ext run cs2-auto --aa cmaa,2 --aa-base 0 --order blocks --repeats reload --warmup
python -m frametrace ext run cs2-auto --help
```

| Option | |
|---|---|
| `--map frametrace\|ID:NAME` | the map: the Frametrace map (default), or a Workshop map by its ID and name, `3240880604:de_dust2`, measured whole |
| `--runs N` | runs of each setup (3): the baseline's and each test's |
| `--order rounds\|blocks` | *rounds*: a baseline run, then one run of each test, again (default); *blocks*: each setup's runs in a row |
| `--repeats restart\|reload` | *restart*: CS2 launched for every run (default); *reload*: a setup's runs in one launch, the map loading itself again between them |
| `--every N` | tests between two baselines (3) |
| `--warmup` | after each launch, one run that isn't recorded |
| `--aa VALUES` … `--reflex VALUES` | test values, comma-separated (the table below); `step`, or the option alone, is one step from the baseline's value |
| `--aa-base VALUE` … `--reflex-base VALUE` | the baseline's value of a setting, instead of yours |
| `--workshop-id ID` | run another Workshop item, a test upload say (default 3849621772, for that run only) |
| `--map-name NAME` | the map's name after the Workshop ID (`frametrace_mirage`; CS2 goes back to the menu without it) |
| `--label TEXT` | a name for the baseline's bundle, or for the runs |
| `--no-bundle` | leave the runs as separate rows (with nothing planned) |
| `--runs-per-launch N` | the most runs in one launch with *reload* (implies it; 1 is *restart*) |
| `--cooldown S` | seconds between two launches of CS2 (3; 15 until 0.4.3) |

CS2 must be closed when you start. Ctrl+C stops: the run in progress is thrown away and CS2 is
closed. Each run is tagged with the benchmark `Frametrace Mirage v<map version>`, so the
captures list gives the map's runs their own base. The report written for each run asks for
the goal the Frametrace window is set to.

At the end it prints how far apart the runs are, overall and per section: (max - min) / mean
for the average and the lows, and how long each section was in each run. Compare's noise bands
are 1% for the average and 3% for 1% lows, so a map that repeats well stays inside them.

## Other Workshop maps

Any Workshop map that starts and ends by itself can run: add it to the Map list (or give
`--map ID:NAME`). Subscribe to it on the Workshop first, so Steam downloads it; Start says so if
it isn't there yet. The name is the one CS2 loads, after the ID in `map_workshop`: CS2 goes back
to the main menu without it. A Workshop item is kept as `<ID>_dir.vpk`, so the name isn't the
file's; with only the ID typed, it's read from the VPK's directory (`maps/<name>.vpk`).

Such a map prints none of the Frametrace map's markers, so each run is measured **whole**: from
`VProfLite started.` (CS2 starting its profiler as the map loads) to CS2's report as the map
unloads at its end. Those are the seconds CS2's own VProf numbers cover, so the two counts sit
side by side as with the Frametrace map. There are no sections, the map's own intro and end
screen are in the measurement, and each run is a CS2 launch of its own: *Reload map* and the
warm-up run don't apply (the plan says so). A map that doesn't end by itself fails its run
after 15 minutes.

Its runs are tagged `<name> (<ID>, <date of the item's last update>)`, read from
`appworkshop_730.acf`, so runs from before and after the author updates the map have different
benchmarks and Compare warns before comparing them.

Checked on the dev PC (2026-12-04, by hand): Angel's DUST2 (`3240880604`, map `de_dust2`) loads
from the launch line, starts by itself, and disconnects to the main menu at its end, which
prints CS2's report: 127 s from map load to the report, `FPS: Avg=895.2, P1=311.5`. Every setting
it tries to change is refused by CS2 (`fps_max`, `cl_drawhud`, `cl_showfps`, `r_drawviewmodel`:
"missing required FCVAR flag"), so your own settings stand. Not run through this extension yet.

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

## The Capture planner

A **setup** is your `cs2_video.txt` with some values written over it. The **baseline** (A) is
your own file, or that file with the baseline values you picked. Each **test** (B1, B2, …) is
the baseline with one setting at one test value, so every test run against a baseline run is a
one-change pair for the shared data. Settings change only while CS2 is closed, so a CS2 launch
runs one setup. With 3 tests and Runs per setup at 3:

    Rounds             A B1 B2 B3 | A B2 B3 B1 | A B3 B1 B2 | A    13 runs, 13 launches, ~31 min
    Blocks, restart    A A A B1 B1 B1 B2 B2 B2 B3 B3 B3 | A A A    15 runs, 15 launches, ~36 min
    Blocks, reload     A×3 B1×3 B2×3 B3×3 | A×3                     15 runs,  5 launches, ~30 min

**Rounds** (the default) spread each test over the whole plan and start each round with the
next test, so a plan stopped early still has every test measured in the rounds it finished.
Every run is a launch of its own, since the setup changes every run (*Reload map* applies to
Blocks only). **Blocks** run a setup's runs in a row; with *Reload map* they share one launch,
which saves the launch's 37 s for each run after the first. Runs in one launch aren't alike,
though: in the dev PC's first plan (2026-12-03, 11 launches of 3 runs) the first run after a
launch was 0.9% faster than its launch's mean, the second 0.25% and the third 0.65% slower, in
every launch, within 0.2-0.4%. It's CPU time, in the sections with smoke and close quarters. The
**warm-up run** (run, not recorded) leaves out the first, fastest run, not the slide after it.
**Tests per baseline** is how many tests run between two baselines (3); fewer means more
baseline runs, each test nearer one.

So each test run is measured against the baseline runs before and after it **at the same place
in their launch** (the first run after a launch against the first, and so on), each weighted by
how near it is, so a steady drift cancels too (the dev PC's level drifts about 1% in 12 minutes,
2026-12-02). Keep a plan's blocks the same size for that, as the planner makes them. Where no
baseline run sits at that place (a launch run again after a failure), the baseline runs in a
row nearest it count, as their mean at their middle. In that first plan this tightened the
tests' ranges about twofold (CMAA2: -0.7 to +0.9% became -0.3 to +0.4%), the means unchanged.

**Test values.** *One step* is one step cheaper than the baseline's value, or one step up from
the cheapest (from CMAA2: CMAA2 off). Or tick any of the menu's values, several at a time: each
is a test of its own. A value the baseline already has is left out with a line saying so.
Anti-aliasing has CMAA2 (MSAA None with `r_csgo_cmaa_enable` 1), so going between MSAA and
CMAA2 writes two keys; None ↔ CMAA2 and None ↔ MSAA are one. Values are from the frametrace-cs2
skill's settings map:

| Row | Menu name | `cs2_video.txt` key | Values, cheapest first |
|---|---|---|---|
| Anti-aliasing | Multisampling Anti-Aliasing Mode | `msaa_samples` | 0 None, cmaa CMAA2, 2 2X, 4 4X, 8 8X |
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

Never offered, by Melvin's rules: Dynamic Shadows (its only other value is Sun Only), Global
Shadow Quality Low (a file at Low leaves the setting out), Boost Player Contrast. A setting
missing from your file, or at a value not on its list, is left out with a line saying so.

**The plan** shows under the panel before Start, read from your file and redrawn as you change
anything: the baseline's values (*(yours)* where they're yours), each test, the order (`A×3` is
three runs in one launch, a bar before each baseline), the runs, the CS2 launches and about how
long (37 s a launch and 106 s a run, measured on the dev PC with map version 3: the first plan
took 64.6 min against 65 planned), the disk the captures take for plans of 50 runs or more
(~18 MB a run), and what was left out and why. Run, it prints the same before the first
launch.

**Each launch.** CS2 must be closed. The plan puts the file back as it was, writes the setup's
values and reads them back, launches CS2 and records the launch's runs. After CS2 closes,
Frametrace reads the settings into each run's `result.json` from the same file: if a planned key
isn't at the value the run was meant to have (Steam Cloud putting an older file back at launch,
or CS2 rewriting a value), the run is labelled `Not counted: …` and the plan stops. The same
happens when Frametrace read the settings from another file (the Workshop Tools'
`cs2_video_tools.txt`, before frametrace PR #62), and the line then names that file. A failed
launch keeps the runs it finished and runs the rest again with the same file; two failures in a
row stop the plan. When Steam doesn't start CS2 (busy, or updating it), the plan waits 60 s, then
180 s, before trying again, and stops after three such launches in a row. A CS2 that Steam
started late, after a launch it ignored, is closed before the next launch. **When CS2 updates
during a plan** (a new build in a run's `result.json`), the run is labelled `Not counted: CS2
updated during the plan …` and the plan stops: runs on two builds don't compare.

**In the captures list.** The baseline's runs are one bundle labelled *Your settings* (*Your
settings, with Anti-aliasing 2X MSAA* with baseline values, or the Name you gave) and made the
baseline; each test's runs are a bundle labelled with its change (*Global Shadow Quality High →
Medium*), bound to the baseline. The baseline's page ranks them for your goal, and Compare and
the frametrace-cs2 skill read them like hand-made runs. All runs are tagged
`Frametrace Mirage v<map version>`.

**At the end** (also after Stop) the file is put back, and each test gets one line against the
baseline runs either side of its runs: the mean change in average FPS, 1% low and PC latency,
the range over its runs, and *within noise* (under Compare's bands: 1% average, 3% lows and
latency) or *runs disagree*. From the dev PC's first plan (2026-12-03, Mirage v3, 3 runs each,
blocks of 3 in one launch, the baseline MSAA None, Shadows Medium, Textures Low, Filtering 4X):

    Against the baseline, either side of each run at the same place in its launch (noise: average 1%, lows and latency 3%):
    Multisampling Anti-Aliasing Mode None → CMAA2, 3 runs: average +0.0% (-0.3 to +0.4) within noise, 1% low +0.5% (-0.1 to +1.1) within noise, PC latency +2.7% (+1.1 to +5.4) within noise
    Global Shadow Quality Medium → High, 3 runs: average -1.2% (-2.0 to -0.7), 1% low +1.1% (-1.2 to +2.6) within noise, PC latency +0.5% (-1.7 to +3.0) within noise
    Texture Filtering Mode Anisotropic 4X → Bilinear, 3 runs: average +1.4% (+0.6 to +1.9), 1% low +3.2% (+1.8 to +4.7), PC latency -2.3% (-4.2 to -1.2) within noise
    Ambient Occlusion Disabled → Medium, 3 runs: average -1.1% (-1.6 to -0.8), 1% low -1.3% (-2.3 to -0.7) within noise, PC latency +0.8% (-1.1 to +3.6) within noise

(Texture detail Low → Medium -0.3%, Particle detail Low → Medium +0.1% and Parallax occlusion
Disabled → Enabled -0.1% were within noise.)

**The plan's record.** `captures\plans\<start> <name>.md`, written again after every launch:
the plan, a row per run (its folder, setup, place in its launch, average, 1% low, PC latency,
hitch time), the cost lines, how it ended, and every line the run said. A plan that ran while
you were away, or stopped, or crashed, can be read there afterwards; the window shows only the
last 14 lines. The captures list ignores the folder.

### Unattended plans

- Windows doesn't sleep or turn the display off while the plan runs (frametrace PR #64), but a
  screen saver or a lock on idle still comes and takes CS2 out of the front: those runs are
  thrown away. Turn them off for the day.
- Notifications and other windows that take the front do the same: Do Not Disturb on, and
  close the Grok Bot window (it draws ~224 frames/s).
- Steam updating CS2 mid-plan stops it (above). Steam's *Downloads › Only auto-update games
  between* can keep updates to the night.
- A run's folder is ~18 MB (PresentMon's CSV): 200 runs need ~3.6 GB free.

### Capture planner: first runs (dev PC)

- [ ] The panel with frametrace PR #63 at 100%, 125% and 150%: the table's columns line up,
      the plan sits under it with Start beside it, and it changes as you pick values.
- [ ] Ticking several test values: the menu opens again after each tick; a click outside
      closes it.
- [x] Blocks with *Reload map*: 33 runs in 11 launches in 64.6 min against 65 planned
      (2026-12-03, 0.5.0).
- [ ] A warm-up run: `Warm-up run done (not recorded).` once per launch, then the block's runs.
- [ ] The plan's record in `captures\plans\` after a plan, and after a Stop.
- [ ] A plan longer than the PC's sleep timer runs through with frametrace PR #64.
- [ ] A baseline value of its own (Shader detail High, say): the baseline's runs show it in
      their settings, and the file is back as it was at the end.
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
