"""The maps Auto CS2 Benchmark runs: the Frametrace CS2 benchmark map, and any Workshop map the
user adds to the Map list by its ID and name (Melvin, 2026-12-04).

The window keeps the user's maps (manifest option --map with "add"); each is a value
"<Workshop ID>:<map name>", and add_choice() reads what the user typed into one. A map that isn't
Frametrace's prints none of its markers, so it is measured whole: from CS2's profiler starting as
the map loads ("VProfLite started.") to CS2's report as the map unloads at its end, the same span
CS2's own VProf numbers cover. It must start by itself and end by itself (disconnect or reload).
Angel's CS2 FPS BENCHMARK DUST2 (3240880604, de_dust2) does both, checked on the dev PC
2026-12-04: 127 s from map load to the report, and every setting the map tries to change
(fps_max, cl_drawhud, cl_showfps) is refused by CS2.

Steam keeps a Workshop item in <library>/steamapps/workshop/content/730/<id>/ as a VPK named
after the ID (3240880604_dir.vpk), so the map's name isn't the file's: when the user gives
only the ID, it is read from the VPK's directory (maps/<name>.vpk inside it).
appworkshop_730.acf beside it has the item's "timeupdated": the revision, put in the benchmark
tag so runs from before and after the author's update are never compared.
"""

from __future__ import annotations

import re
import struct
import time
from dataclasses import dataclass
from pathlib import Path

from . import markers

BUILTIN = "frametrace"  # the --map value of the Frametrace CS2 benchmark map
BUILTIN_LABEL = "Frametrace Mirage"
_NAME = re.compile(r"[A-Za-z0-9_.\-]{1,64}")
_URL_ID = re.compile(r"[?&]id=(\d+)")
APP_ID = "730"
PAGE = "https://steamcommunity.com/sharedfiles/filedetails/?id={}"


@dataclass(frozen=True)
class Map:
    workshop_id: str
    name: str

    @property
    def builtin(self) -> bool:
        return self.workshop_id == markers.WORKSHOP_ID and self.name == markers.MAP

    @property
    def label(self) -> str:
        return BUILTIN_LABEL if self.builtin else f"{self.name} ({self.workshop_id})"

    @property
    def value(self) -> str:
        return BUILTIN if self.builtin else f"{self.workshop_id}:{self.name}"


FRAMETRACE = Map(markers.WORKSHOP_ID, markers.MAP)


def parse(value: str | None) -> Map | str:
    """The map a --map value names, or what's wrong with it."""
    value = (value or "").strip()
    if value in ("", BUILTIN):
        return FRAMETRACE
    wid, _, name = value.partition(":")
    if not wid.isdigit() or not _NAME.fullmatch(name):
        return (f"--map {value}: give {BUILTIN}, or a Workshop ID and the map's name, "
                "3240880604:de_dust2.")  # fmt: skip
    return Map(wid, name)


def workshop_dir(look) -> Path | None:
    """<library>/steamapps/workshop for the library CS2 is installed in."""
    app = look.steam_app_dir(APP_ID)
    return app.parent.parent / "workshop" if app else None


def content_dir(look, workshop_id: str) -> Path | None:
    folder = workshop_dir(look)
    return folder / "content" / APP_ID / workshop_id if folder else None


def downloaded(look, workshop_id: str) -> bool | None:
    """Whether Steam has the item; None when CS2 can't be found."""
    folder = content_dir(look, workshop_id)
    return None if folder is None else folder.is_dir()


def vpk_maps(path: Path) -> list[str]:
    """The maps in a VPK directory file (maps/<name>.vpk entries), or [] when it can't be read.

    VPK version 1 and 2: a header, then the directory tree, every string NUL-terminated:
    extension, then path, then file name, then 18 bytes of entry and its preload bytes; an
    empty string ends each level."""
    try:
        data = path.read_bytes()[: 4 << 20]
    except OSError:
        return []
    if len(data) < 12:
        return []
    sig, version, tree = struct.unpack_from("<III", data)
    if sig != 0x55AA1234 or version not in (1, 2):
        return []
    pos = 12 if version == 1 else 28
    end = min(len(data), pos + tree)

    def text() -> str:
        nonlocal pos
        i = data.index(b"\0", pos, end)
        s = data[pos:i].decode("utf-8", errors="replace")
        pos = i + 1
        return s

    out: list[str] = []
    try:
        while (ext := text()) != "":
            while (folder := text()) != "":
                while (name := text()) != "":
                    _crc, preload = struct.unpack_from("<IH", data, pos)
                    pos += 18 + preload
                    folder_ = folder.strip().replace("\\", "/").strip("/")
                    if ext in ("vpk", "vmap_c") and folder_ == "maps" and _NAME.fullmatch(name):
                        out.append(name)
    except (ValueError, struct.error):  # cut short or not a VPK after all
        pass
    return list(dict.fromkeys(out))


def names(look, workshop_id: str) -> list[str]:
    """The map names in a downloaded Workshop item, read from its VPK directory."""
    folder = content_dir(look, workshop_id)
    if folder is None or not folder.is_dir():
        return []
    found: list[str] = []
    for vpk in sorted(folder.glob("*_dir.vpk")) or sorted(folder.glob("*.vpk")):
        found += vpk_maps(vpk)
    return list(dict.fromkeys(found))


def revision(look, workshop_id: str) -> int | None:
    """The item's "timeupdated" (Unix time) from appworkshop_730.acf: when its author last
    updated what Steam downloaded."""
    folder = workshop_dir(look)
    if folder is None:
        return None
    try:
        text = (folder / f"appworkshop_{APP_ID}.acf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    installed = text.find('"WorkshopItemsInstalled"')
    if installed < 0:
        return None
    m = re.search(
        rf'"{re.escape(workshop_id)}"\s*\{{[^{{}}]*?"timeupdated"\s*"(\d+)"', text[installed:]
    )
    return int(m.group(1)) if m else None


def tag(m: Map, updated: int | None) -> str:
    """The runs' benchmark tag: the map, its Workshop ID and the revision's date."""
    if updated:
        day = time.strftime("%Y-%m-%d", time.gmtime(updated))
        return f"{m.name} ({m.workshop_id}, {day})"
    return f"{m.name} ({m.workshop_id})"


def entry(look, text: str) -> dict | str:
    """A Map-list choice from what the user typed: a Workshop ID or the item's page link, and
    the map's name (read from the download when left out), or what's wrong with it."""
    words = text.replace(":", " ").split()
    wid = None
    rest = []
    for w in words:
        found = _URL_ID.search(w)
        if wid is None and found:
            wid = found.group(1)
        elif wid is None and w.isdigit():
            wid = w
        elif not w.lower().startswith(("http", "steamcommunity", "www.")):
            rest.append(w)
    example = "like 3240880604 de_dust2"
    if wid is None:
        return f"Start with the map's Workshop ID (the number in its page's link), {example}."
    if wid == markers.WORKSHOP_ID:
        return f"That's the Frametrace map: it's in the list already as {BUILTIN_LABEL}."
    if len(rest) > 1:
        return f"Give the Workshop ID and one map name, {example}."
    if rest:
        if not _NAME.fullmatch(rest[0]):
            return "A map name is letters, digits, _ . and - (the name after maps/ in the item)."
        return {"label": Map(wid, rest[0]).label, "value": Map(wid, rest[0]).value}
    if downloaded(look, wid) is False:
        return (f"Steam hasn't downloaded {wid} yet: subscribe to it on the Workshop "
                f"({PAGE.format(wid)}), or add the map's name after the ID, "
                f"{example}.")  # fmt: skip
    found = names(look, wid)
    if len(found) == 1:
        return {"label": Map(wid, found[0]).label, "value": Map(wid, found[0]).value}
    if len(found) > 1:
        return f"{wid} has several maps ({', '.join(found)}): add the one to run after the ID."
    return f"Add the map's name after the ID, {example}."
