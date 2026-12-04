"""CS2's own performance report (VProf), as it prints it to the console when a map unloads.

CS2 starts its light profiler when a map loads ("[VProf] VProfLite started.") and prints a
summary when the map unloads, on `disconnect` or a map reload but not when the game quits
(checked on the dev PC, 2026-12-02):

    [VProf] -- Performance report --
    [VProf] Summary of 81782 frames and 125 1-second intervals.  (1245 frames excluded from analysis.)
    [VProf] FPS: Avg=657.2, P1=210.9
    [VProf]
    [VProf]                      All frames         Active frames       1s max (all)      1s max (active)
    [VProf]                        Avg    P99        N    Avg    P99      P50    P95        N    P50    P95
    [VProf] ------------------- ------ ------   ------ ------ ------   ------ ------   ------ ------ ------
    [VProf]          FrameTotal   1.52   4.74    81782   1.52   4.74     4.96   8.43      125   4.96   8.43
    [VProf]   Server Simulation   0.14   1.87     7964   1.43   2.71     1.99   3.78      125   1.99   3.78
    ...
    [VProf] VProfLite stopped.

Times are milliseconds per frame. "All frames" averages over every frame; "Active frames" only
over the frames where that part ran (the server runs 64 ticks a second, not every frame). The
"1s max" columns are the slowest frame of each second: its median and P95 over the seconds.
P1 is 1000 / P99 of FrameTotal, the same as Frametrace's 1% low (p1_fps).

A Workshop map may not run vprof_reset, so the report covers the whole map: from loading to
the reload (version 2 of the benchmark map reloads at its end marker).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

TAG = "[VProf]"
STARTED = "VProfLite started."
STOPPED = "VProfLite stopped."
HEADER = "-- Performance report --"
_SUMMARY = re.compile(
    r"Summary of (\d+) frames and (\d+) 1-second intervals\.(?:\s+\((\d+) frames excluded)?"
)
_FPS = re.compile(r"FPS: Avg=([\d.]+), P1=([\d.]+)")
_NUM = re.compile(r"^-?\d+(?:\.\d+)?$")
COLUMNS = (
    "avg_ms",
    "p99_ms",
    "active_frames",
    "active_avg_ms",
    "active_p99_ms",
    "max_1s_p50_ms",
    "max_1s_p95_ms",
    "active_seconds",
    "active_max_1s_p50_ms",
    "active_max_1s_p95_ms",
)
INTEGER = {"active_frames", "active_seconds"}


def text(line: str) -> str | None:
    """What follows "[VProf]" on a console line, or None when it isn't a VProf line."""
    i = line.find(TAG)
    return None if i < 0 else line[i + len(TAG) :].strip()


NOTE = "From map load to the end marker: flyover, scenes and camera cuts"
WHOLE_NOTE = "From map load to the map's end: the whole map, as measured"


@dataclass
class Report:
    t: float  # when the report's first line was read, on the capture clock (the map unloading)
    frames: int | None = None
    seconds: int | None = None
    excluded_frames: int | None = None
    avg_fps: float | None = None
    p1_fps: float | None = None
    timings: list[dict] = field(default_factory=list)

    def game_report(self, started: float | None, note: str = NOTE) -> dict:
        """The report as Frametrace saves it with the run (result.json "game_report"). started:
        when the profiler started (the map loading), on the capture clock."""
        out: dict = {"source": "CS2 VProf", "note": note}
        if started is not None and started < self.t:
            out["span"] = [started, self.t]
        for key in ("frames", "seconds", "excluded_frames", "avg_fps", "p1_fps"):
            value = getattr(self, key)
            if value is not None:
                out[key] = value
        out["timings"] = self.timings
        return out


def parse(lines: list[str], t: float) -> Report | None:
    """The report in these console lines (VProf's or not), or None when there's none."""
    report = None
    for line in lines:
        body = text(line)
        if body is None:
            continue
        if body.startswith(HEADER):
            report = Report(t)
            continue
        if report is None:
            continue
        m = _SUMMARY.search(body)
        if m:
            report.frames, report.seconds = int(m.group(1)), int(m.group(2))
            report.excluded_frames = int(m.group(3)) if m.group(3) else None
            continue
        m = _FPS.search(body)
        if m:
            report.avg_fps, report.p1_fps = float(m.group(1)), float(m.group(2))
            continue
        row = _row(body)
        if row:
            report.timings.append(row)
    return report if report and (report.frames or report.timings) else None


def _row(body: str) -> dict | None:
    """One timing row: a name (it may have spaces) and ten numbers."""
    parts = body.split()
    if len(parts) < len(COLUMNS) + 1 or not all(_NUM.match(p) for p in parts[-len(COLUMNS) :]):
        return None
    name = " ".join(parts[: -len(COLUMNS)])
    if not name or name.startswith("-"):
        return None
    row: dict = {"name": name}
    for key, value in zip(COLUMNS, parts[-len(COLUMNS) :]):
        row[key] = int(float(value)) if key in INTEGER else float(value)
    return row
