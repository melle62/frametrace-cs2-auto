# Auto CS2 Benchmark

A [Frametrace](https://github.com/melle62/frametrace) extension. It runs the Frametrace CS2
benchmark map (`frametrace_mirage`, Steam Workshop) as many times as you ask, launching CS2 fresh
for each run, and Frametrace records every run on its own: the map's four sections (90.5 s),
joined end to end, with the numbers of each. The camera cuts between sections and the title and
end cards aren't measured. The runs land in the captures list as one bundle.

Start it and walk away: one run takes about 2.5 min with loading.

## What it touches

Launches CS2 through Steam with two launch options for that start only (`-condebug`, which
makes CS2 write `game\csgo\console.log`, and `+map_workshop <id> frametrace_mirage`), reads `console.log`, and
closes the game window when a run ends. It changes no settings files and never touches the game
process: no injection, no overlay, no memory reads, no key presses. Frametrace measures with
PresentMon (Windows' event tracing), which works with VAC running.

The map itself hides the HUD while it measures (`cl_drawhud 0`, on again for the title and end
cards and after the run) and turns on `sv_cheats` on its own local server; it changes nothing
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
| `--cooldown S` | seconds between runs (15) |

CS2 must be closed when you start. Ctrl+C stops: the run in progress is thrown away and CS2 is
closed. Each run is tagged with the benchmark `Frametrace Mirage v<map version>`, so the
captures list gives the map's runs their own base. The report written for each run asks for
the goal the Frametrace window is set to.

At the end it prints how far apart the runs are, overall and per section: (max - min) / mean
for the average and the lows, and how long each section was in each run. Compare's noise bands
are 1% for the average and 3% for 1% lows, so a map that repeats well stays inside them.

## How a run works

1. Follow `console.log` from its current end, then `steam -applaunch 730 -condebug
   +map_workshop 3849621772 frametrace_mirage`.
2. The map loads and starts itself. At `FRAMETRACE map=frametrace_mirage version=1 event=ready`
   (the camera takes over, 14 s before anything is measured) Frametrace starts PresentMon.
3. `event=start`, each `section=<n> ... event=start` / `event=end`, then `event=end`: each line
   is stamped on the counter PresentMon stamps frames with, so the cut is exact.
4. Frametrace keeps the frames inside the sections (the 1.5 s after each camera cut, which the
   map leaves unmeasured, stays out), analyzes them and each section, and saves the run.
5. CS2 is closed with a normal window close (`taskkill` without `/F`), then a cool-down.

A run fails, and is thrown away, if the map doesn't reach "ready" within 5 min, a marker is
more than 2 min late, or CS2 closes during the run. Two failed runs in a row stop the queue; so
does a CS2 that won't close.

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
- [ ] The runs show in the Frametrace window as one bundle, tagged `Frametrace Mirage v1`.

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
