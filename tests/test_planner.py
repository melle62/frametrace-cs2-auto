"""The Capture planner: setups, order, launches and time, and the window's preview of them."""

from __future__ import annotations

from pathlib import Path

import frametrace_ext_cs2_auto as ext
from frametrace_ext_cs2_auto import planner, video
from test_settingsqueue import VIDEO

PAIRS = video.read(VIDEO)  # MSAA 4X, Shadows High, Textures High, Shader Low, ...


def build(**kw) -> planner.Plan:
    return planner.build(PAIRS, planner.Options(**kw))


def test_rounds_share_the_baseline_runs_a_launch_each():
    p = build(runs=2, tests={"--aa": ["2"], "--shadows": ["1"]})
    assert p.order_line() == "A B1 B2 | A B2 B1 | A"
    assert p.runs == len(p.launches) == 7
    assert [t.label for t in p.tests] == ["Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA",
                                          "Global Shadow Quality High → Medium"]  # fmt: skip
    assert p.seconds == 7 * (planner.LAUNCH_S + planner.RUN_S)  # 143 s a run, as measured
    assert p.summary() == "7 runs in 7 CS2 launches, about 17 min"


def test_blocks_restart_or_reload_between_a_setup_s_runs():
    restart = build(runs=2, order="blocks", every=1, tests={"--aa": ["2"], "--shadows": ["1"]})
    assert restart.order_line() == "A A B1 B1 | A A B2 B2 | A A"
    assert restart.runs == len(restart.launches) == 10
    reload = build(runs=3, order="blocks", repeats="reload", tests={"--aa": ["2", "8"]})
    assert reload.order_line() == "A×3 B1×3 B2×3 | A×3"
    assert len(reload.launches) == 4 and reload.runs == 12
    one = planner.LAUNCH_S + 3 * planner.RUN_S
    assert reload.seconds == 4 * one
    assert one == 355  # 11 launches of 3 took 64.6 min on the dev PC (2026-12-03): 65.1 here
    warm = build(runs=3, order="blocks", repeats="reload", warmup=True, tests={"--aa": ["2"]})
    assert all(launch.warmup for launch in warm.launches)
    assert warm.seconds == 3 * (one + planner.RUN_S)
    assert "each launch after a warm-up run" in warm.summary()
    capped = build(runs=3, order="blocks", repeats="reload", per_launch=2, tests={"--aa": ["2"]})
    assert [launch.runs for launch in capped.launches] == [2, 1, 2, 1, 2, 1]


def test_rounds_with_reload_say_every_run_is_a_launch():
    p = build(runs=1, repeats="reload", tests={"--aa": ["2"]})
    assert len(p.launches) == 3
    assert any("Reload map applies to Blocks" in line for line in p.lines())


def test_baseline_values_and_test_values():
    p = build(base={"--aa": "2", "--shaders": "1"}, tests={"--aa": ["cmaa", "4", "step", "0"]})
    assert p.base.label == ("Your settings, with Anti-aliasing 2X MSAA, Shader detail High")
    assert p.base.writes == {"msaa_samples": "2", "shaderquality": "1"}
    assert p.base.expect["msaa_samples"] == "2" and p.base.expect["r_csgo_cmaa_enable"] == "0"
    labels = [t.label for t in p.tests]
    assert labels == [
        "Multisampling Anti-Aliasing Mode 2X MSAA → CMAA2",  # two keys: MSAA off, CMAA2 on
        "Multisampling Anti-Aliasing Mode 2X MSAA → 4X MSAA",
        "Multisampling Anti-Aliasing Mode 2X MSAA → None",  # one step from 2X, and None: once
    ]
    cmaa = p.tests[0]
    assert cmaa.writes == {"msaa_samples": "0", "shaderquality": "1", "r_csgo_cmaa_enable": "1"}
    assert p.tests[1].writes == {"msaa_samples": "4", "shaderquality": "1"}  # one key from A
    assert p.lines()[0] == "Baseline (A): Anti-aliasing 2X MSAA, Shader detail High"
    p = build(base={"--shaders": "1"}, tests={"--aa": ["2"]})
    assert p.lines()[0] == "Baseline (A): Anti-aliasing 4X MSAA (yours), Shader detail High"


def test_a_value_like_the_baseline_s_is_left_out():
    p = build(tests={"--aa": ["4"], "--shadows": ["2", "3"]})
    assert [t.label for t in p.tests] == ["Global Shadow Quality High → Very High"]
    assert "Anti-aliasing 4X MSAA: that's the baseline's value, left out." in p.notes
    assert not build(tests={"--aa": ["4"]}).runnable
    assert build().runnable  # nothing planned: runs on the user's own settings


def test_melvin_s_shadow_rules_hold_in_the_planner():
    shadows = next(s for s in video.SETTINGS if s.arg == "--shadows")
    assert [c.word for c in video.choices(shadows)] == ["Medium", "High", "Very High"]
    assert not any("dynamic" in s.key for s in video.SETTINGS)
    bad = ext.options(ext.parser().parse_args(["--shadows", "0"]))
    assert isinstance(bad, str) and "0 isn't one of" in bad
    bad = ext.options(ext.parser().parse_args(["--shadows-base", "0"]))
    assert isinstance(bad, str) and "--shadows-base" in bad


class Look:
    def __init__(self, root: Path | None):
        self.root = root

    def steam_root(self):
        return self.root


def _steam(tmp_path: Path) -> Path:
    cfg = tmp_path / "steam" / "userdata" / "1" / "730" / "local" / "cfg"
    cfg.mkdir(parents=True)
    (cfg / "cs2_video.txt").write_bytes(VIDEO.encode())
    return tmp_path / "steam"


def test_the_window_s_preview_reads_the_user_s_file(tmp_path):
    lines = ext.preview(Look(_steam(tmp_path)), ["--runs", "2", "--aa", "2", "--shadows", "step"])
    assert lines == [
        "Baseline (A): Anti-aliasing 4X MSAA (yours), Shadow quality High (yours)",
        "B1: Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA",
        "B2: Global Shadow Quality High → Medium",
        "Order: A B1 B2 | A B2 B1 | A",
        "7 runs in 7 CS2 launches, about 17 min.",
    ]
    assert ext.preview(Look(_steam(tmp_path / "b")), []) == [
        "Baseline (A): your settings", "3 runs in 3 CS2 launches, about 7 min."]  # fmt: skip


def test_the_preview_without_a_file_or_with_wrong_options(tmp_path):
    lines = ext.preview(Look(None), ["--aa", "2,step"])
    assert lines[1] == "B1: Multisampling Anti-Aliasing Mode yours → 2X MSAA"
    assert "Anti-aliasing: one step from your value, once your cs2_video.txt can be read." in lines
    assert lines[-1] == "No cs2_video.txt to read yet: CS2 writes it when it first starts."
    assert ext.preview(Look(None), ["--aa", "16"])[0].startswith("--aa: 16 isn't one of")
    assert ext.preview(Look(None), ["--nope"]) == [
        "These options don't parse: see python -m frametrace ext run cs2-auto --help."
    ]


def test_long_plans_say_hours_and_their_disk():
    p = build(runs=5, order="blocks", repeats="reload",
              tests={s.arg: ["step"] for s in video.SETTINGS})  # fmt: skip
    assert len(p.tests) == 10  # parallax isn't in this file
    assert p.runs == 5 * (10 + 5)  # a baseline block first, after every 3 tests and at the end
    assert p.summary() == "75 runs in 15 CS2 launches, about 2 h 22 min"
    assert p.lines()[-1 - len(p.notes)].endswith("(about 1.4 GB of captures).")
