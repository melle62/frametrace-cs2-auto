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

    def steam_root(self):
        return self.steam

    def backup(self, path):
        self.real.backup(path)

    def restore(self):
        return self.real.restore()

    def edit_keyvalues(self, path, changes):
        self.real.edit_keyvalues(path, changes)

    def steam_launch(self, appid, args):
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
    assert said[0].startswith("Settings queue: 2 settings, 2 runs each, with runs on your "
                              "settings between them: 7 runs, about 17 min.")  # fmt: skip
    assert "Run 2 of 7: Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA." in said
    assert "Run 1 of 7: your settings." in said
    end = said[said.index("cs2_video.txt is back as it was.") :]
    assert end[1].startswith("Against your settings, either side of each run")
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
    assert host.said[0] == ("The settings queue launches CS2 for every run: it changes settings "
                            "only while CS2 is closed.")  # fmt: skip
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
    assert host.said[-1].startswith("Multisampling Anti-Aliasing Mode 4X MSAA → 2X MSAA, 1 run: "
                                    "average +5.0%, 1% low")  # fmt: skip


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
    assert host.said[-1] == "None of the ticked settings can be tested from your settings."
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


def test_the_manifest_offers_every_setting_as_a_checkbox():
    manifest = json.loads((ROOT / "frametrace-extension.json").read_text(encoding="utf-8"))
    flags = [o for o in manifest["options"] if o["kind"] == "flag"]
    assert [(o["arg"], o["label"]) for o in flags] == [(s.arg, s.label) for s in video.SETTINGS]
    assert {o.get("group") for o in flags} == {"Settings to test"}
    assert "cs2_video.txt" in manifest["access"]
    extension.Manifest.read(ROOT)  # Frametrace accepts it
    argv = extension.argv_for(extension.Manifest.read(ROOT).options, {"--aa": True, "--ao": True})
    assert argv[-2:] == ["--aa", "--ao"]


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
