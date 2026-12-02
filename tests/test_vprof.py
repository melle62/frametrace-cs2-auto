"""CS2's VProf report as the dev PC printed it (2026-12-02, after `disconnect`)."""

from __future__ import annotations

import pytest
from frametrace_ext_cs2_auto import vprof

LOG = """\
12/02 18:32:25 [Client] Disconnected from server: NETWORK_DISCONNECT_DISCONNECT_BY_USER
12/02 18:32:25 [VProf] 
12/02 18:32:25 [VProf] -- Performance report --
12/02 18:32:25 [VProf] Summary of 81782 frames and 125 1-second intervals.  (1245 frames excluded from analysis.)
12/02 18:32:25 [VProf] FPS: Avg=657.2, P1=210.9
12/02 18:32:25 [VProf] 
12/02 18:32:25 [VProf]                      All frames         Active frames       1s max (all)      1s max (active)  
12/02 18:32:25 [VProf]                        Avg    P99        N    Avg    P99      P50    P95        N    P50    P95
12/02 18:32:25 [VProf] ------------------- ------ ------   ------ ------ ------   ------ ------   ------ ------ ------
12/02 18:32:25 [VProf]          FrameTotal   1.52   4.74    81782   1.52   4.74     4.96   8.43      125   4.96   8.43
12/02 18:32:25 [VProf]    Client Rendering   0.93   1.31    81782   0.93   1.31     1.33   2.45      125   1.33   2.45
12/02 18:32:25 [VProf]      Frame Boundary   0.66   0.98    81782   0.66   0.98     0.99   2.01      125   0.99   2.01
12/02 18:32:25 [VProf]   Server Simulation   0.14   1.87     7964   1.43   2.71     1.99   3.78      125   1.99   3.78
12/02 18:32:25 [VProf]          FileSystem   0.00   0.00      130   0.57   1.03     0.00   0.79       37   0.66   0.94
12/02 18:32:25 [VProf] 
12/02 18:32:25 [Client] No engine network summary data available -- running in loopback mode
12/02 18:32:25 [VProf] VProfLite stopped.""".splitlines()


def test_the_dev_pc_s_report_is_read_whole():
    r = vprof.parse(LOG, 12.5)
    assert (r.frames, r.seconds, r.excluded_frames) == (81782, 125, 1245)
    assert (r.avg_fps, r.p1_fps) == (657.2, 210.9)
    assert [t["name"] for t in r.timings] == [
        "FrameTotal", "Client Rendering", "Frame Boundary", "Server Simulation", "FileSystem",
    ]  # fmt: skip
    total, server, files = r.timings[0], r.timings[3], r.timings[4]
    assert total == {
        "name": "FrameTotal", "avg_ms": 1.52, "p99_ms": 4.74, "active_frames": 81782,
        "active_avg_ms": 1.52, "active_p99_ms": 4.74, "max_1s_p50_ms": 4.96,
        "max_1s_p95_ms": 8.43, "active_seconds": 125, "active_max_1s_p50_ms": 4.96,
        "active_max_1s_p95_ms": 8.43,
    }  # fmt: skip
    assert server["active_frames"] == 7964 and server["active_avg_ms"] == 1.43  # 64 ticks a second
    assert files["active_seconds"] == 37
    assert 1000 / total["p99_ms"] == pytest.approx(r.p1_fps, abs=0.1)  # P1 is 1000 / P99


def test_its_game_report_covers_the_profiler_s_seconds():
    r = vprof.parse(LOG, 130.0)
    g = r.game_report(started=5.0)
    assert g["span"] == [5.0, 130.0] and g["source"] == "CS2 VProf" and len(g["note"]) <= 80
    assert "span" not in r.game_report(started=None)
    assert "span" not in r.game_report(started=131.0)  # a start after the report isn't its own


def test_no_report_and_other_lines():
    assert vprof.parse(["[Client] nothing here", "[VProf] VProfLite started."], 1.0) is None
    assert vprof.text("12/02 18:30:19 [VProf] VProfLite started.") == vprof.STARTED
    assert vprof.text("FRAMETRACE map=frametrace_mirage version=2 event=ready") is None
