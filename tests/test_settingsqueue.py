"""The settings queue against a fake CS2, with Frametrace's own backup, edit and restore."""

from __future__ import annotations

import json
import os
from pathlib import Path

import frametrace_ext_cs2_auto as ext
import pytest
from frametrace import extension
from frametrace.extension import Stopped
from frametrace_ext_cs2_auto import runner, settingsqueue, video
from test_runner import FakeCapture, FakeHost, plan, script

ROOT = Path(ext.__file__).parent
VIDEO = """\
"video.cfg"
{
\t"Version"\t\t"14"
\t"VendorID"\t\t"4318"
\t"setting.cpu_level"\t\t"3"
\t"setting.defaultres"\t\t"1920"
\t"setting.msaa_samples"\t\t"4"
\t"setting.r_csgo_cmaa_enable"\t\t"0"
\t"setting.videocfg_shadow_quality"\t\t"2"
\t"setting.videocfg_dynamic_shadows"\t\t"1"
\t"setting.videocfg_texture_detail"\t\t"2"
\t"setting.r_texturefilteringquality"\t\t"5"
\t"setting.shaderquality"\t\t"0"
\t"setting.videocfg_particle_detail"\t\t"0"
\t"setting.videocfg_ao_detail"\t\t"0"
\t"setting.videocfg_hdr_detail"\t\t"-1"
\t"setting.videocfg_fsr_detail"\t\t"0"
\t"setting.r_low_latency"\t\t"1"
\t"Autoconfig"\t\t"2"
}
""".replace("\n", "\r\n")  # as CS2 writes it on Windows
BY_ARG = {s.arg: s for s in video.SETTINGS}


def settings_of(text: str) -> dict[str, str]:
    return video.plain(video.read(text))


class QueueCapture(FakeCapture):
    """Saves what Frametrace would: numbers from the settings CS2 ran with (a drift of 1 FPS
    per launch, MSAA 2X 5% faster with 4% less PC latency, Shadows Medium 2% faster), and the
    settings read from cs2_video.txt once CS2 has closed."""

    def finish(self, window, game_report=None):
        h = self.host
        ran = h.ran_with[-1]
        fps = 640.0 + len(h.ran_with)
        fps *= 1.05 if ran["msaa_samples"] == "2" else 1.0
        fps *= 1.02 if ran["videocfg_shadow_quality"] == "1" else 1.0
        folder = h.root / f"20261202-22{len(h.finished):02d}00-cs2"
        folder.mkdir(parents=True)
        latency = 6.0 * (0.96 if ran["msaa_samples"] == "2" else 1.0)
        result = {  # where Frametrace saves them (report.build_result, analyze.Analysis)
            "analysis": {"stats": {"avg_fps": fps, "p1_fps": 200.0, "p01_fps": 150.0},
                         "display": {"pc_latency_ms": latency}},
            "game": {"build": h.build},
            "game_settings": {"reader": "Source 2 video config",
                              "source": str(h.read_file).replace(str(h.steam), "Steam"),
                              "settings": [[k, v] for k, v in settings_of(
                                  h.read_file.read_text(encoding="utf-8")).items()]},
        }  # fmt: skip
        h.finished.append((self, window))
        return folder, result


class QueueHost(FakeHost):
    """FakeHost with Steam's userdata folder and Frametrace's real file handling."""

    def __init__(self, tmp: Path, games, video_text=VIDEO, **kw):
        super().__init__(tmp, games, **kw)
        self.steam = tmp / "steam"
        cfg = self.steam / "userdata" / "123456" / "730" / "local" / "cfg"
        cfg.mkdir(parents=True)
        self.video = cfg / "cs2_video.txt"
        self.video.write_bytes(video_text.encode())
        self.read_file = self.video  # the file Frametrace's reader takes the settings from
        manifest = extension.Manifest.read(ROOT)
        self.real = extension.Host(manifest, data_root=tmp / "extension-data")
        self.ran_with: list[dict[str, str]] = []  # cs2_video.txt as each launch read it
        self.cloud = False  # Steam Cloud puts the original file back at each launch
        self.stop_after = None  # the user presses Stop after this many launches
        self.build = "27045800"  # CS2's build the runs record
        self.captures_root = self.root
        self.marks: list[int] = []  # runs finished before each launch

    def steam_root(self):
        return self.steam

    def backup(self, path):
        self.real.backup(path)

    def restore(self):
        return self.real.restore()

    def edit_keyvalues(self, path, changes):
        self.real.edit_keyvalues(path, changes)

    def steam_launch(self, appid, args):
        self.marks.append(len(self.finished))
        if self.cloud:
            self.video.write_bytes(VIDEO.encode())
        self.ran_with.append(settings_of(self.video.read_text(encoding="utf-8")))
        if self.stop_after is not None and len(self.ran_with) > self.stop_after:
            self.stopping.set()
        super().steam_launch(appid, args)

    def capture(self, process, benchmark=None):
        c = QueueCapture(self, process, benchmark)
        self.captures.append(c)
        return c

    def user_fields(self) -> dict[str, dict]:
        """Each run's user fields after every save_user call, as result.json would hold them."""
        out: dict[str, dict] = {}
        for folders, fields in self.user:
            for f in folders:
                u = out.setdefault(f.name, {})
                for k, v in fields.items():
                    if v:
                        u[k] = v
                    else:
                        u.pop(k, None)
        return out


def test_each_setting_steps_once_from_the_user_s_value():
    pairs = video.read(VIDEO)
    plans = {s.arg: video.plan(s, pairs) for s in video.SETTINGS}
    got = {a: (t.key, t.a, t.b, t.label) for a, t in plans.items() if not isinstance(t, str)}
    assert got["--aa"] == ("msaa_samples", "4", "2",
                           "Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA")  # fmt: skip
    assert got["--shadows"][1:3] == ("2", "1")  # High → Medium
    assert got["--filtering"][1:3] == ("5", "4")  # 16X → 8X
    assert got["--shaders"][1:3] == ("0", "1")  # at the cheapest: one step up
    assert got["--particles"][1:3] == ("0", "1")
    assert got["--ao"][1:3] == ("0", "2")
    assert got["--hdr"][1:4] == ("-1", "3", "High Dynamic Range Quality → Performance")
    assert got["--fsr"][1:4] == ("0", "1", "FidelityFX Super Resolution Disabled → Ultra Quality")
    assert got["--reflex"][1:3] == ("1", "0")
    assert all(t.spelled == "setting." + t.key for t in plans.values() if not isinstance(t, str))
    assert plans["--parallax"] == "Parallax occlusion: not in your cs2_video.txt, left out."


def test_anti_aliasing_steps_with_one_key():
    none = video.read(VIDEO.replace('msaa_samples"\t\t"4', 'msaa_samples"\t\t"0'))
    t = video.plan(BY_ARG["--aa"], none)
    assert (t.key, t.a, t.b, t.b_word) == ("msaa_samples", "0", "2", "2X MSAA")  # up from None
    cmaa = video.read(VIDEO.replace('msaa_samples"\t\t"4', 'msaa_samples"\t\t"0')
                      .replace('cmaa_enable"\t\t"0', 'cmaa_enable"\t\t"1'))  # fmt: skip
    t = video.plan(BY_ARG["--aa"], cmaa)
    assert (t.key, t.a, t.b) == ("r_csgo_cmaa_enable", "1", "0")
    assert t.label == "Multisampling Anti-Aliasing Mode CMAA2 → None"


def test_melvin_s_rules_hold_for_every_value():
    """Never Dynamic Shadows (its other value is Sun Only), never Shadow Quality Low, never
    Boost Player Contrast."""
    keys = {s.key for s in video.SETTINGS}
    assert "videocfg_dynamic_shadows" not in keys and "r_player_visibility_mode" not in keys
    shadows = BY_ARG["--shadows"]
    for v in ("0", "1", "2", "3"):
        t = video.plan(shadows, video.read(VIDEO.replace('quality"\t\t"2', f'quality"\t\t"{v}')))
        if v == "0":
            assert t == ("Shadow quality: your value 0 isn't one the queue tests (the queue never "
                         "tests from Low), left out.")  # fmt: skip
        else:
            assert t.b != "0"
    assert all(len(s.ladder) >= 2 for s in video.SETTINGS)


def test_find_takes_the_account_that_played_last(tmp_path):
    assert video.find(None) == (None, 0)
    assert video.find(tmp_path) == (None, 0)
    old = tmp_path / "userdata" / "1" / "730" / "local" / "cfg" / "cs2_video.txt"
    new = tmp_path / "userdata" / "2" / "730" / "local" / "cfg" / "cs2_video.txt"
    for p, t in ((old, 1000), (new, 2000)):
        p.parent.mkdir(parents=True)
        p.write_text(VIDEO)
        os.utime(p, (t, t))
    assert video.find(tmp_path) == (new, 2)


def test_the_queue_shares_baseline_runs_binds_them_and_puts_the_file_back(tmp_path):
    host = QueueHost(tmp_path, [script()] * 7)
    ticked = [BY_ARG["--aa"], BY_ARG["--shadows"]]
    out = settingsqueue.run_queue(host, plan(per_launch=1), ticked, 2)
    assert out.total == 7 and len(out.saved) == 7 and out.restored  # 9 with an A per setting
    assert host.video.read_bytes() == VIDEO.encode()  # exactly as it was, CRLF and all
    assert host.real.restore() == []  # nothing left in Frametrace's journal
    ran = [(r["msaa_samples"], r["videocfg_shadow_quality"]) for r in host.ran_with]
    a, msaa, shadows = ("4", "2"), ("2", "2"), ("4", "1")
    assert ran == [a, msaa, shadows, a, shadows, msaa, a]  # round 2 starts with the other one
    assert all(r["videocfg_dynamic_shadows"] == "1" for r in host.ran_with)  # untouched
    assert len(host.launches) == 7  # one CS2 launch per run

    names = [Path(f"20261202-22{i:02d}00-cs2").name for i in range(7)]
    fields = host.user_fields()
    base = names[0]
    for n in (names[0], names[3], names[6]):
        assert fields[n] == {"benchmark": "Frametrace Mirage v1", "bundle": base,
                             "label": "Your settings", "baseline": base}  # fmt: skip
    for n in (names[1], names[5]):
        assert fields[n]["label"] == "Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA"
        assert fields[n]["bundle"] == names[1] and fields[n]["baseline"] == base
    for n in (names[2], names[4]):
        assert fields[n]["label"] == "Global Shadow Quality High → Medium"
        assert fields[n]["bundle"] == names[2] and fields[n]["baseline"] == base

    said = host.said
    assert said[:5] == [
        "Capture plan: 7 runs in 7 CS2 launches, about 17 min.",
        "  A: Your settings",
        "  B1: Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA",
        "  B2: Global Shadow Quality High → Medium",
        "  Order: A B1 B2 | A B2 B1 | A",
    ]
    assert "Run 2 of 7: Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA." in said
    assert "Run 1 of 7: your settings." in said
    end = said[said.index("cs2_video.txt is back as it was.") :]
    assert end[1].startswith("Against the baseline, either side of each run")
    # the drift (1 FPS a launch) cancels against the A runs either side, weighted by distance,
    # also for a run two places from one of them: exactly +5.0% and +2.0%
    assert end[2] == ("Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA, 2 runs: average "
                      "+5.0% (+5.0 to +5.0), 1% low +0.0% (+0.0 to +0.0) within noise, "
                      "PC latency -4.0% (-4.0 to -4.0)")  # fmt: skip
    assert end[3].startswith("Global Shadow Quality High → Medium, 2 runs: average +2.0% "
                             "(+2.0 to +2.0)")  # fmt: skip


def test_the_order_puts_at_most_three_settings_between_baseline_runs():
    tests = list("abcdefg")  # seven settings, as Test objects would be
    order = settingsqueue.steps(tests, 2)
    text = "".join(t or "A" for t in order)
    assert text == "AabcAdefAgAbcdAefgAaA"  # round 2 starts with b
    gaps = [len(g) for g in text.split("A")[1:-1]]
    assert max(gaps) == settingsqueue.BETWEEN and len(order) == 21  # 29 with an A per setting
    assert "".join(t or "A" for t in settingsqueue.steps(["x"], 3)) == "AxAxAxA"  # as before


def test_the_extension_runs_the_queue_from_its_checkboxes(tmp_path):
    host = QueueHost(tmp_path, [script()] * 3)
    code = ext.run(host, ["--runs", "1", "--aa", "--label", "Dev PC 2026-12-02"])
    assert code == 0
    assert host.said[0] == "Capture plan: 3 runs in 3 CS2 launches, about 7 min."
    assert host.said[-1] == "Done: 3 of 3 runs saved."
    assert host.user_fields()["20261202-220000-cs2"]["label"] == "Dev PC 2026-12-02"
    assert host.video.read_bytes() == VIDEO.encode()


def test_a_failed_run_is_run_again_with_the_same_settings(tmp_path):
    host = QueueHost(tmp_path, [script(), None, script(), script()])
    out = settingsqueue.run_queue(host, plan(per_launch=1), [BY_ARG["--aa"]], 1)
    assert len(out.saved) == 3
    assert [r["msaa_samples"] for r in host.ran_with] == ["4", "2", "2", "4"]
    assert any(s.startswith("Run 2 failed: No ready marker") for s in host.said)
    assert "Run 2 of 3 again: Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA." in host.said


def test_stop_mid_queue_puts_the_file_back_and_says_what_it_has(tmp_path):
    host = QueueHost(tmp_path, [script()] * 9)
    host.stop_after = 3  # Stop while the 4th run is on
    with pytest.raises(Stopped):
        settingsqueue.run_queue(host, plan(per_launch=1), [BY_ARG["--aa"]], 4)
    assert host.video.read_bytes() == VIDEO.encode()
    assert "cs2_video.txt is back as it was." in host.said
    assert host.said[-2].startswith("Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA, 1 run: "
                                    "average +5.0%, 1% low")  # fmt: skip
    assert host.said[-1].startswith("The plan's record: ")  # what was run, even when stopped
    record = Path(host.said[-1].split(": ", 1)[1]).read_text(encoding="utf-8")
    assert "**3 of 9 runs saved; cs2_video.txt is back as it was.**" in record


def test_cs2_not_keeping_the_value_stops_the_queue(tmp_path):
    """Steam Cloud putting an older cs2_video.txt back at launch: the B run measured A."""
    host = QueueHost(tmp_path, [script()] * 3)
    host.cloud = True
    out = settingsqueue.run_queue(host, plan(per_launch=1), [BY_ARG["--aa"]], 1)
    assert len(out.saved) == 1 and out.restored
    second = host.user_fields()["20261202-220100-cs2"]
    assert second["label"] == "Not counted: msaa_samples was 4, not 2"
    assert "baseline" not in second and "bundle" not in second
    assert any("Steam Cloud may put an older cs2_video.txt back" in s for s in host.said)
    assert len(host.launches) == 2


def test_nothing_to_test_changes_nothing(tmp_path):
    low = VIDEO.replace('shadow_quality"\t\t"2', 'shadow_quality"\t\t"0')
    host = QueueHost(tmp_path, [], video_text=low)
    assert ext.run(host, ["--shadows", "--parallax"]) == 1
    assert ("Shadow quality: your value 0 isn't one the planner offers (Shadow quality Low is "
            "never run), left as it is.") in host.said  # fmt: skip
    assert "Parallax occlusion: not in your cs2_video.txt, left as it is." in host.said
    assert host.said[-1] == "Nothing to run as planned: every value is left out."
    assert host.launches == [] and host.video.read_bytes() == low.encode()
    assert not (tmp_path / "extension-data" / "cs2-auto" / "backups.json").exists()


def test_no_video_file_says_how_to_get_one(tmp_path):
    host = QueueHost(tmp_path, [])
    host.video.unlink()
    assert ext.run(host, ["--aa"]) == 1
    assert "Start CS2 once and close it" in host.said[-1]


def test_cs2_running_stops_before_anything_changes(tmp_path):
    host = QueueHost(tmp_path, [])
    host.alive = True
    with pytest.raises(runner.RunFailed, match="Close CS2 first"):
        settingsqueue.run_queue(host, plan(per_launch=1), [BY_ARG["--aa"]], 1)
    assert host.video.read_bytes() == VIDEO.encode()


def test_the_manifest_s_planner_offers_every_setting_and_value():
    """The window's Capture planner: a row per setting, its baseline (yours, or a value) and its
    test values (one step, or any of the menu's values); no Shadow quality Low, no Dynamic
    Shadows."""
    manifest = json.loads((ROOT / "frametrace-extension.json").read_text(encoding="utf-8"))
    table = [o for o in manifest["options"] if o.get("group") == "Settings"]
    assert [o["row"] for o in table[::2]] == [s.label for s in video.SETTINGS]
    for s, (base, tests) in zip(video.SETTINGS, zip(table[::2], table[1::2])):
        values = [(c.word, c.value) for c in video.choices(s)]
        assert (base["arg"], base["kind"], base["column"]) == (s.arg + "-base", "choice",
                                                               "Baseline")  # fmt: skip
        assert [(c["label"], c["value"]) for c in base["choices"]] == [("Yours", None), *values]
        assert (tests["arg"], tests["kind"], tests["column"]) == (s.arg, "multi", "Test values")
        assert [(c["label"], c["value"]) for c in tests["choices"]] == [("One step", "step"),
                                                                        *values]  # fmt: skip
    shadows = next(o for o in table if o["arg"] == "--shadows")
    assert "Low" not in [c["label"] for c in shadows["choices"]]
    assert not any("dynamic" in o["arg"] for o in manifest["options"])
    planner_opts = [o["arg"] for o in manifest["options"] if o.get("group") == "Capture planner"]
    assert planner_opts == ["--runs", "--order", "--repeats", "--every", "--warmup"]
    assert "cs2_video.txt" in manifest["access"]
    options = extension.Manifest.read(ROOT).options  # Frametrace accepts it
    argv = extension.argv_for(options, {"--aa": ["2", "step"], "--ao-base": "2", "--ao": True})
    assert argv == ["--map", "frametrace", "--runs", "3", "--order", "rounds", "--repeats",
                    "restart", "--every", "3", "--aa", "step,2", "--ao-base", "2"]  # fmt: skip
    assert ext.options(ext.parser().parse_args(argv)).tests == {"--aa": ["step", "2"]}


def test_settings_read_from_another_file_stop_the_queue_and_name_it(tmp_path):
    """Dev PC, 2026-12-03: Frametrace read the Workshop Tools' cs2_video_tools.txt (MSAA 4X)
    instead of cs2_video.txt (None), so run 1 failed the check (fixed in frametrace#62)."""
    host = QueueHost(tmp_path, [script()] * 3)
    tools = host.video.with_name("cs2_video_tools.txt")
    tools.write_bytes(VIDEO.encode())
    host.read_file = tools
    out = settingsqueue.run_queue(host, plan(per_launch=1), [BY_ARG["--aa"]], 1)
    assert out.saved == [] and out.restored and len(host.launches) == 1
    first = host.user_fields()["20261202-220000-cs2"]
    assert first["label"] == ("Not counted: Frametrace read the settings from "
                              "cs2_video_tools.txt, not cs2_video.txt")  # fmt: skip
    assert any("Update Frametrace (it reads cs2_video.txt since PR #62)" in s for s in host.said)
    assert not any("Steam Cloud" in s for s in host.said)


def test_read_from_takes_the_video_file_s_name():
    assert settingsqueue.read_from({}) is None
    gs = {"source": r"c:\steam\userdata\<account>\730\local\cfg\cs2_video.txt + "
                    "cs2_machine_convars.vcfg, cs2_user_convars_0_slot0.vcfg"}  # fmt: skip
    assert settingsqueue.read_from({"game_settings": gs}) == "cs2_video.txt"
    assert settingsqueue.read_from({"game_settings": {"source": "/x/cfg/cs2_video.txt"}}) == (
        "cs2_video.txt"
    )


def test_blocks_reload_the_map_after_a_warm_up_on_a_baseline_of_its_own(tmp_path):
    """The Capture planner (Melvin, 2026-12-03): a baseline of MSAA 2X instead of his 4X,
    Shadows Medium against it, two runs each in blocks, one launch a block with a warm-up run
    first."""
    from frametrace_ext_cs2_auto import planner
    from test_runner import script_v2

    host = QueueHost(tmp_path, [script_v2(loops=3)] * 3)
    opts = planner.Options(runs=2, order="blocks", repeats="reload", warmup=True,
                           base={"--aa": "2"}, tests={"--shadows": ["1"]})  # fmt: skip
    out = settingsqueue.run_plan(host, plan(), opts)
    assert out.total == 6 and len(out.saved) == 6 and out.restored
    assert host.video.read_bytes() == VIDEO.encode()
    ran = [(r["msaa_samples"], r["videocfg_shadow_quality"]) for r in host.ran_with]
    assert ran == [("2", "2"), ("2", "1"), ("2", "2")]  # a launch a block
    assert len(host.captures) == 6  # the warm-up runs aren't recorded
    assert host.said.count("Warm-up run done (not recorded).") == 3
    assert host.said[:4] == [
        "Capture plan: 6 runs in 3 CS2 launches, each launch after a warm-up run, about 18 min.",
        "  A: Your settings, with Anti-aliasing 2X MSAA",
        "  B1: Global Shadow Quality High → Medium",
        "  Order: A×2 B1×2 | A×2",
    ]
    assert "Runs 3-4 of 6: Global Shadow Quality High → Medium." in host.said
    fields = host.user_fields()
    names = sorted(fields)
    assert {fields[n]["label"] for n in names[:2] + names[4:]} == {
        "Your settings, with Anti-aliasing 2X MSAA"
    }
    assert {fields[n]["baseline"] for n in names} == {names[0]}
    # the drift (1 FPS a launch) cancels against the blocks either side, each its mean
    assert any(s.startswith("Global Shadow Quality High → Medium, 2 runs: average +2.0%")
               for s in host.said)  # fmt: skip


def test_cmaa2_from_msaa_writes_both_keys(tmp_path):
    host = QueueHost(tmp_path, [script()] * 3)
    from frametrace_ext_cs2_auto import planner

    out = settingsqueue.run_plan(host, plan(), planner.Options(runs=1, tests={"--aa": ["cmaa"]}))
    assert len(out.saved) == 3 and out.restored
    b = host.ran_with[1]
    assert (b["msaa_samples"], b["r_csgo_cmaa_enable"]) == ("0", "1")
    assert "Run 2 of 3: Multisampling Anti-Aliasing Mode 4X MSAA → CMAA2." in host.said


def test_a_launch_that_fails_mid_block_keeps_its_runs_and_runs_the_rest_again(tmp_path):
    from frametrace_ext_cs2_auto import planner
    from test_runner import script_v2

    host = QueueHost(tmp_path, [script_v2(loops=2, last_ends=False), script_v2(loops=1)])
    opts = planner.Options(runs=2, repeats="reload", base={"--aa": "2"})
    out = settingsqueue.run_plan(host, plan(), opts)
    assert len(out.saved) == 2 and len(host.launches) == 2 and out.restored
    assert any(s.startswith("Run 2 failed: No next marker") for s in host.said)
    assert "Run 2 of 2 again: the baseline." in host.said
    assert all(r["msaa_samples"] == "2" for r in host.ran_with)


class PlaceCapture(QueueCapture):
    """A run's average also depends on its place in its launch, as on the dev PC (2026-12-03,
    11 launches of 3): +0.9%, -0.25%, -0.65% against the launch's mean."""

    def finish(self, window, game_report=None):
        h = self.host
        place = len(h.finished) - h.marks[-1]
        folder, result = super().finish(window, game_report)
        result["analysis"]["stats"]["avg_fps"] *= (1.009, 0.9975, 0.9935)[place]
        return folder, result


def test_runs_compare_with_baseline_runs_at_the_same_place_in_their_launch(tmp_path):
    from frametrace_ext_cs2_auto import planner
    from test_runner import script_v2

    host = QueueHost(tmp_path, [script_v2(loops=3)] * 3)
    host.capture = lambda process, benchmark=None: host.captures.append(
        PlaceCapture(host, process, benchmark)) or host.captures[-1]  # fmt: skip
    opts = planner.Options(runs=3, order="blocks", repeats="reload", tests={"--shadows": ["1"]})
    out = settingsqueue.run_plan(host, plan(), opts)
    assert len(out.saved) == 9 and [s.done.loop for s in out.saved] == [1, 2, 3] * 3
    line = next(s for s in host.said if s.startswith("Global Shadow Quality High → Medium"))
    assert "average +2.0% (+2.0 to +2.0)" in line  # each run against its own place: exact
    # against the blocks' means the first run of a launch would read +3.4%, the third +0.6%


def test_the_plan_s_record_is_written_beside_the_captures(tmp_path):
    from frametrace_ext_cs2_auto import planner

    host = QueueHost(tmp_path, [script()] * 3)
    opts = planner.Options(runs=1, label="Day plan", tests={"--aa": ["2"]})
    out = settingsqueue.run_plan(host, plan(), opts)
    assert len(out.saved) == 3
    records = list((host.root / "plans").glob("*.md"))
    assert len(records) == 1 and records[0].name.endswith(" Day plan.md")
    text = records[0].read_text(encoding="utf-8")
    assert text.startswith("# Capture plan: Day plan")
    assert "- B1: Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA" in text
    assert text.count("| 20261202-22") == 3  # a row per run
    assert "## Against the baseline" in text and "average +5.0%" in text
    assert "**3 of 3 runs saved; cs2_video.txt is back as it was.**" in text
    assert "Run 2 of 3: Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA." in text  # the log
    assert host.said[-1] == f"The plan's record: {records[0]}"
    assert not list((host.root / "plans").glob("*.tmp"))


def test_a_cs2_update_during_the_plan_stops_it(tmp_path):
    host = QueueHost(tmp_path, [script()] * 3)
    real = host.steam_launch

    def update_after_two(appid, args):
        if len(host.ran_with) == 2:
            host.build = "27100000"  # Steam updated CS2 before the third launch
        real(appid, args)

    host.steam_launch = update_after_two
    out = settingsqueue.run_queue(host, plan(), [BY_ARG["--aa"]], 1)
    assert len(out.saved) == 2 and out.restored
    assert any("CS2 updated during the plan (build 27045800 → 27100000)" in s for s in host.said)
    labels = [f["label"] for _, f in host.user if f.get("label", "").startswith("Not counted")]
    assert labels == ["Not counted: CS2 updated during the plan (build 27045800 → 27100000)"]


def test_cs2_that_steam_started_late_is_closed_before_the_launch(tmp_path):
    host = QueueHost(tmp_path, [script()] * 3)
    real = host.close
    closes = []

    def close_then_steam_starts_it(name, timeout):
        closes.append(name)
        ok = real(name, timeout)
        if len(closes) == 1:
            host.alive = True  # a launch Steam ignored, carried out late
        return ok

    host.close = close_then_steam_starts_it
    out = settingsqueue.run_queue(host, plan(), [BY_ARG["--aa"]], 1)
    assert len(out.saved) == 3
    assert host.said.count("CS2 is running before the launch: closing it first.") == 1


def test_steam_failing_to_start_cs2_is_given_time(tmp_path):
    from test_runner import DeafSteam

    class Deaf(DeafSteam, QueueHost):
        pass

    host = Deaf(tmp_path, [script()] * 3, ignored=4)  # two launches fail, twice each
    slept: list[float] = []
    host.sleep = lambda s: slept.append(s) or host.check()
    out = settingsqueue.run_queue(host, plan(), [BY_ARG["--aa"]], 1)
    assert len(out.saved) == 3 and out.restored
    assert host.said.count("Waiting 60 s for Steam before trying again.") == 1
    assert host.said.count("Waiting 180 s for Steam before trying again.") == 1
    assert 60 in slept and 180 in slept
    # a third failure in a row would stop it, as two of any other kind do
