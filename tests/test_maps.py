"""The Map list: Workshop maps the user adds by ID and name, and how they run (measured whole)."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import frametrace_ext_cs2_auto as ext
import pytest
from frametrace_ext_cs2_auto import maps, runner
from test_runner import FakeHost, plan

DUST2_ID = "3240880604"
# Angel's CS2 FPS BENCHMARK DUST2 on the dev PC (2026-12-04 06:40), its console.log in short
DUST2 = [
    "12/04 06:40:17 [Server] BeginMatch",
    "12/04 06:40:20 [VProf] VProfLite started.",
    "12/04 06:40:20 [InputService] Cannot set convar 'cl_drawhud', missing required FCVAR flag",
    "12/04 06:40:24 [InputService] Cannot set convar 'fps_max', missing required FCVAR flag",
    "12/04 06:42:15 DISALLOWED WORKSHOP COMMANDS: showconsole",
    "12/04 06:42:27 [InputService] Cannot execute concommand 'disconnect', missing required FCVAR flag",
    "12/04 06:42:27 [Client] CL:  disconnect",
    "12/04 06:42:27 [Client] Disconnected from server: NETWORK_DISCONNECT_DISCONNECT_BY_USER",
    "12/04 06:42:27 [VProf]",
    "12/04 06:42:27 [VProf] -- Performance report --",
    "12/04 06:42:27 [VProf] Summary of 110513 frames and 124 1-second intervals.  (3459 frames excluded from analysis.)",
    "12/04 06:42:27 [VProf] FPS: Avg=895.2, P1=311.5",
    "12/04 06:42:27 [VProf]          FrameTotal   1.12   3.21   110513   1.12   3.21     3.40   6.10      124   3.40   6.10",
    "12/04 06:42:27 [VProf] VProfLite stopped.",
]  # fmt: skip


class Look:
    """A Lookups over a fake Steam library: CS2 in <tmp>/steamapps/common/cs2."""

    def __init__(self, tmp: Path):
        self.app = tmp / "steamapps" / "common" / "cs2"
        self.app.mkdir(parents=True, exist_ok=True)
        self.workshop = tmp / "steamapps" / "workshop"

    def steam_app_dir(self, appid):
        return self.app if appid == "730" else None

    def steam_root(self):
        return None


def vpk(path: Path, files: list[tuple[str, str, str]], version: int = 2) -> None:
    """A VPK directory file listing (extension, path, name) entries."""
    tree = b""
    by_ext: dict[str, dict[str, list[str]]] = {}
    for e, folder, name in files:
        by_ext.setdefault(e, {}).setdefault(folder, []).append(name)
    for e, folders in by_ext.items():
        tree += e.encode() + b"\0"
        for folder, names in folders.items():
            tree += folder.encode() + b"\0"
            for name in names:
                tree += name.encode() + b"\0" + struct.pack("<IHHIIH", 7, 0, 0, 0, 10, 0xFFFF)
            tree += b"\0"
        tree += b"\0"
    tree += b"\0"
    head = struct.pack("<III", 0x55AA1234, version, len(tree))
    head += struct.pack("<IIII", 0, 0, 0, 0) if version == 2 else b""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(head + tree)


def subscribe(look: Look, wid: str, maps_in: list[str], updated: int | None = 1769946043):
    folder = look.workshop / "content" / "730" / wid
    files = [("vpk", "maps", n) for n in maps_in] + [("txt", "maps", "readme")]
    vpk(folder / f"{wid}_dir.vpk", [*files, ("vmat_c", "materials/x", "wall")])
    (folder / f"{wid}_000.vpk").write_bytes(b"\0" * 16)
    if updated:
        (look.workshop / "appworkshop_730.acf").write_text(
            '"AppWorkshop"\n{\n\t"appid"\t\t"730"\n\t"WorkshopItemsInstalled"\n\t{\n'
            f'\t\t"{wid}"\n\t\t{{\n\t\t\t"size"\t\t"4214426"\n'
            f'\t\t\t"timeupdated"\t\t"{updated}"\n\t\t\t"manifest"\t\t"123"\n\t\t}}\n\t}}\n}}\n'
        )


def test_a_map_value_is_the_frametrace_map_or_an_id_and_a_name():
    assert maps.parse("frametrace") is maps.FRAMETRACE and maps.parse(None) is maps.FRAMETRACE
    m = maps.parse("3240880604:de_dust2")
    assert (m.workshop_id, m.name, m.builtin) == (DUST2_ID, "de_dust2", False)
    assert m.label == "de_dust2 (3240880604)" and m.value == "3240880604:de_dust2"
    for bad in ("3240880604", "dust2:de_dust2", "3240880604:de dust2", "3240880604:"):
        assert isinstance(maps.parse(bad), str), bad


def test_the_maps_in_a_vpk_directory_are_read(tmp_path):
    vpk(tmp_path / "a_dir.vpk", [("vpk", "maps", "de_dust2"), ("vmat_c", "maps/x", "no")])
    assert maps.vpk_maps(tmp_path / "a_dir.vpk") == ["de_dust2"]
    vpk(tmp_path / "b_dir.vpk", [("vpk", "maps", "a"), ("vpk", "maps", "b")], version=1)
    assert maps.vpk_maps(tmp_path / "b_dir.vpk") == ["a", "b"]
    (tmp_path / "c_dir.vpk").write_bytes(b"not a vpk at all")
    assert maps.vpk_maps(tmp_path / "c_dir.vpk") == []
    good = (tmp_path / "a_dir.vpk").read_bytes()
    (tmp_path / "d_dir.vpk").write_bytes(good[:40])  # cut short
    assert maps.vpk_maps(tmp_path / "d_dir.vpk") == []
    assert maps.vpk_maps(tmp_path / "missing_dir.vpk") == []


def test_adding_a_map_by_id_and_name(tmp_path):
    look = Look(tmp_path)
    want = {"label": "de_dust2 (3240880604)", "value": "3240880604:de_dust2"}
    assert maps.entry(look, "3240880604 de_dust2") == want  # not downloaded: taken as typed
    assert maps.entry(look, "3240880604:de_dust2") == want
    link = "https://steamcommunity.com/workshop/filedetails/?id=3240880604"
    assert maps.entry(look, f"{link} de_dust2") == want
    assert "hasn't downloaded 3240880604" in maps.entry(look, "3240880604")
    subscribe(look, DUST2_ID, ["de_dust2"])
    assert maps.entry(look, "3240880604") == want  # the name read from the download
    assert maps.entry(look, link) == want
    assert maps.entry(look, "3240880604 de_dust2_v2")["value"] == "3240880604:de_dust2_v2"
    subscribe(look, "3600000001", ["a", "b"])
    assert "several maps (a, b)" in maps.entry(look, "3600000001")
    assert "Start with the map's Workshop ID" in maps.entry(look, "de_dust2")
    assert "Frametrace map" in maps.entry(look, "3849621772 frametrace_mirage")
    assert "one map name" in maps.entry(look, "3240880604 de_dust2 de_mirage")
    assert "letters, digits" in maps.entry(look, "3240880604 dust/2")
    assert ext.add_choice(look, "--map", "3240880604 de_dust2") == want


def test_the_revision_is_the_item_s_last_update(tmp_path):
    look = Look(tmp_path)
    assert maps.revision(look, DUST2_ID) is None
    subscribe(look, DUST2_ID, ["de_dust2"])
    assert maps.revision(look, DUST2_ID) == 1769946043
    assert maps.revision(look, "3600000001") is None
    m = maps.parse("3240880604:de_dust2")
    assert maps.tag(m, 1769946043) == "de_dust2 (3240880604, 2026-02-01)"
    assert maps.tag(m, None) == "de_dust2 (3240880604)"


def whole_host(tmp_path, games):
    """A FakeHost whose CS2 sits in a Steam library (<tmp>/steamapps/common/cs2)."""
    host = FakeHost(tmp_path / "steamapps" / "common", games)
    return host


def test_a_map_measured_whole_runs_from_load_to_cs2_s_report(tmp_path):
    host = whole_host(tmp_path, [DUST2, DUST2])
    p = plan(runs=2, map_name="de_dust2", whole=True, benchmark="de_dust2 (3240880604)")
    p.workshop_id = DUST2_ID
    done = runner.run_all(host, p)
    assert len(done) == 2 and len(host.launches) == 2  # a launch per run
    assert host.launches[0] == ["-condebug", "+map_workshop", DUST2_ID, "de_dust2"]
    for cap, window in host.finished:
        assert window.sections == [] and window.end > window.start  # measured whole
        g = cap.game_report
        assert g["avg_fps"] == 895.2 and g["p1_fps"] == 311.5 and g["frames"] == 110513
        assert g["span"] == [window.start, window.end]  # the same seconds as CS2's own count
        assert g["note"] == "From map load to the map's end: the whole map, as measured"
    assert [f["benchmark"] for _, f in host.user] == ["de_dust2 (3240880604)"] * 2
    assert any("CS2's own count: 895.2 FPS average, P1 311.5 over 124 s (map load to its end)"
               in s for s in host.said)  # fmt: skip
    assert host.bundled and len(host.bundled[0][0]) == 2


def test_a_report_without_its_stop_line_still_ends_the_run(tmp_path):
    host = whole_host(tmp_path, [DUST2[:-1]])  # no "VProfLite stopped."
    p = plan(runs=1, map_name="de_dust2", whole=True)
    runner.Watch.REPORT_QUIET_S = 0.3
    try:
        done = runner.run_all(host, p)
    finally:
        runner.Watch.REPORT_QUIET_S = 2.0
    assert len(done) == 1 and host.captures[0].game_report["avg_fps"] == 895.2


def test_a_map_that_never_ends_fails_the_run(tmp_path):
    host = whole_host(tmp_path, [DUST2[:4], DUST2[:4]])  # loads, never reports
    p = plan(runs=1, map_name="de_dust2", whole=True, whole_timeout_s=0.5)
    assert runner.run_all(host, p) == []
    assert any("the map has to end by itself" in s for s in host.said)
    assert all(c.discarded for c in host.captures)


def test_a_map_that_never_loads_fails_the_run(tmp_path):
    host = whole_host(tmp_path, [["12/04 06:40:17 [Server] BeginMatch"]] * 2)
    assert runner.run_all(host, plan(runs=1, map_name="x", whole=True)) == []
    assert any("didn't load within 2 s" in s for s in host.said)


def test_run_picks_the_map_and_runs_it_whole(tmp_path, monkeypatch):
    host = whole_host(tmp_path, [])
    seen = []
    monkeypatch.setattr(runner, "run_all", lambda h, p: seen.append(p) or [])
    assert ext.run(host, ["--map", "3240880604:de_dust2"]) == 2  # not downloaded
    assert "subscribe to it on the Workshop" in host.said[-1]
    subscribe(Look(tmp_path), DUST2_ID, ["de_dust2"])
    argv = ["--map", "3240880604:de_dust2", "--warmup", "--repeats", "reload"]
    ext.run(host, argv)
    p = seen[-1]
    assert (p.workshop_id, p.map_name, p.whole) == (DUST2_ID, "de_dust2", True)
    assert p.benchmark == "de_dust2 (3240880604, 2026-02-01)"
    assert p.per_launch == 1 and not p.warmup  # the map doesn't load itself again
    assert "No warm-up run: this map doesn't load itself again." in host.said
    ext.run(host, [])
    assert not seen[-1].whole and seen[-1].workshop_id == "3849621772"
    assert seen[-1].benchmark is None
    assert ext.run(host, ["--map", "3240880604:de_dust2", "--workshop-id", "3600000000"]) == 2
    assert ext.run(host, ["--map", "dust"]) == 2


def test_the_preview_says_how_an_added_map_runs(tmp_path):
    look = Look(tmp_path)
    lines = ext.preview(look, ["--map", "3240880604:de_dust2", "--warmup"])
    assert lines[0].startswith("de_dust2 (3240880604): measured from map load")
    assert any("hasn't downloaded 3240880604" in t for t in lines)
    assert "No warm-up run: this map doesn't load itself again." in lines
    assert not any("warm-up" in t for t in lines if t.startswith("1 run") or "runs in" in t)
    subscribe(look, DUST2_ID, ["de_dust2"])
    lines = ext.preview(look, ["--map", "3240880604:de_dust2"])
    assert not any("hasn't downloaded" in t for t in lines)
    assert ext.preview(look, ["--map", "dust"])[0].startswith("--map dust:")


def test_the_manifest_s_map_list_can_be_added_to():
    manifest = json.loads((Path(ext.__file__).parent / "frametrace-extension.json").read_text())
    first = manifest["options"][0]
    assert first["arg"] == "--map" and first["default"] == maps.BUILTIN
    assert first["choices"] == [{"label": maps.BUILTIN_LABEL, "value": maps.BUILTIN}]
    assert first["add"]["label"] == "Add map"


@pytest.mark.parametrize("value", ["frametrace", "3240880604:de_dust2"])
def test_every_map_value_parses_in_run(value, tmp_path, monkeypatch):
    host = whole_host(tmp_path, [])
    subscribe(Look(tmp_path), DUST2_ID, ["de_dust2"])
    monkeypatch.setattr(runner, "run_all", lambda h, p: [])
    assert ext.run(host, ["--map", value]) != 2
