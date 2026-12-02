"""CS2's video settings the settings queue tests, and the file CS2 keeps them in.

CS2 keeps its video settings in Steam's `userdata\\<account>\\730\\local\\cfg\\cs2_video.txt`, a
Valve KeyValues file with one `"setting.<key>" "<value>"` line per setting. Frametrace reads the
same file into each run's result.json (`game_settings`), with the `setting.` left out, which is
how the queue checks afterwards that CS2 kept the value it ran with.

Each setting is a ladder of the values CS2's menu offers, cheapest first, from the frametrace-cs2
skill's settings map. A test changes one setting one step: one step cheaper than the user's own
value, or, when that is already the cheapest the queue allows, one step up. One key changes per
test, so every pair counts as a one-change comparison for the shared data.

Melvin's rules (AGENTS.md): Dynamic Shadows is never tested (its only other value is "Sun
Only"), Global Shadow Quality never goes to Low (Medium is the lowest on its ladder), and Boost
Player Contrast (a convar, not in this file) is left alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

FILE = "cs2_video.txt"
PREFIX = "setting."
CMAA = "r_csgo_cmaa_enable"  # CMAA2: MSAA "None" with this on, one key of its own
_PAIR = re.compile(r'^\s*"((?:[^"\\]|\\.)*)"\s+"((?:[^"\\]|\\.)*)"', re.MULTILINE)


@dataclass(frozen=True)
class Setting:
    arg: str  # its checkbox: "--aa"
    label: str  # the checkbox's text: "Anti-aliasing"
    menu: str  # CS2's menu name, in the runs' labels: "Multisampling Anti-Aliasing Mode"
    key: str  # in cs2_video.txt, without "setting.": "msaa_samples"
    ladder: tuple[tuple[str, str], ...]  # (value, menu word), cheapest first


SETTINGS: tuple[Setting, ...] = (
    Setting("--aa", "Anti-aliasing", "Multisampling Anti-Aliasing Mode", "msaa_samples",
            (("0", "None"), ("2", "2X MSAA"), ("4", "4X MSAA"), ("8", "8X MSAA"))),
    Setting("--shadows", "Shadow quality", "Global Shadow Quality", "videocfg_shadow_quality",
            (("1", "Medium"), ("2", "High"), ("3", "Very High"))),  # never Low (0)
    Setting("--textures", "Texture detail", "Model / Texture Detail", "videocfg_texture_detail",
            (("0", "Low"), ("1", "Medium"), ("2", "High"))),
    Setting("--filtering", "Texture filtering", "Texture Filtering Mode",
            "r_texturefilteringquality",
            (("0", "Bilinear"), ("1", "Trilinear"), ("2", "Anisotropic 2X"),
             ("3", "Anisotropic 4X"), ("4", "Anisotropic 8X"), ("5", "Anisotropic 16X"))),
    Setting("--shaders", "Shader detail", "Shader Detail", "shaderquality",
            (("0", "Low"), ("1", "High"))),
    Setting("--particles", "Particle detail", "Particle Detail", "videocfg_particle_detail",
            (("0", "Low"), ("1", "Medium"), ("2", "High"), ("3", "Very High"))),
    Setting("--ao", "Ambient occlusion", "Ambient Occlusion", "videocfg_ao_detail",
            (("0", "Disabled"), ("2", "Medium"), ("3", "High"))),
    Setting("--hdr", "HDR", "High Dynamic Range", "videocfg_hdr_detail",
            (("3", "Performance"), ("-1", "Quality"))),
    Setting("--parallax", "Parallax occlusion", "Parallax Occlusion Mapping",
            "videocfg_parallax_detail", (("0", "Disabled"), ("1", "Enabled"))),
    Setting("--fsr", "FSR", "FidelityFX Super Resolution", "videocfg_fsr_detail",
            (("4", "Performance"), ("3", "Balanced"), ("2", "Quality"), ("1", "Ultra Quality"),
             ("0", "Disabled"))),
    Setting("--reflex", "NVIDIA Reflex", "NVIDIA Reflex Low Latency", "r_low_latency",
            (("0", "Disabled"), ("1", "Enabled"), ("2", "Enabled + Boost"))),
)  # fmt: skip


@dataclass(frozen=True)
class Test:
    """One setting changed one step from the user's own value."""

    setting: Setting
    key: str  # the key it changes, without "setting."
    spelled: str  # the key as cs2_video.txt spells it
    a: str  # the user's value
    b: str  # the value it tests
    a_word: str
    b_word: str

    @property
    def label(self) -> str:
        """The B runs' label in the captures list: "Global Shadow Quality High → Medium"."""
        return f"{self.setting.menu} {self.a_word} → {self.b_word}"


def same(a: str, b: str) -> bool:
    """Equal as CS2 means them: "2" and "2.000000" are the same value."""
    try:
        return float(a) == float(b)
    except ValueError:
        return a.strip() == b.strip()


def find(steam_root: Path | None) -> tuple[Path | None, int]:
    """cs2_video.txt of the Steam account that played last (the newest file, as Frametrace's
    reader picks it), and how many accounts have one."""
    if steam_root is None:
        return None, 0
    found = []
    try:
        for p in (Path(steam_root) / "userdata").glob(f"*/730/local/cfg/{FILE}"):
            try:
                found.append((p.stat().st_mtime, p))
            except OSError:
                pass
    except OSError:
        return None, 0
    return (max(found)[1] if found else None), len(found)


def read(text: str) -> dict[str, str]:
    """Every "key" "value" pair in a KeyValues file, by the key as the file spells it."""
    return {k: v for k, v in _PAIR.findall(text)}


def spelling(pairs: dict[str, str], key: str) -> str:
    """How the file spells a key: "setting.msaa_samples" in CS2's files."""
    if PREFIX + key in pairs:
        return PREFIX + key
    if key in pairs:
        return key
    return PREFIX + key if any(k.startswith(PREFIX) for k in pairs) else key


def plain(pairs: dict[str, str]) -> dict[str, str]:
    """The pairs by key without "setting.", as result.json lists them."""
    out = {k: v for k, v in pairs.items() if not k.startswith(PREFIX)}
    out.update({k[len(PREFIX) :]: v for k, v in pairs.items() if k.startswith(PREFIX)})
    return out


def plan(setting: Setting, pairs: dict[str, str]) -> Test | str:
    """The test for one setting from the user's file, or why it can't be tested."""
    values = plain(pairs)
    key, ladder = setting.key, setting.ladder
    if (
        key == "msaa_samples"
        and same(values.get(key, ""), "0")
        and same(values.get(CMAA, "0"), "1")
    ):
        # CMAA2 is on: the one-key step from it is CMAA2 off (None)
        return Test(setting, CMAA, spelling(pairs, CMAA), values[CMAA], "0", "CMAA2", "None")
    if key not in values:
        return f"{setting.label}: not in your {FILE}, left out."
    mine = values[key]
    at = next((i for i, (v, _) in enumerate(ladder) if same(v, mine)), None)
    if at is None:
        low = " (the queue never tests from Low)" if key == "videocfg_shadow_quality" else ""
        return f"{setting.label}: your value {mine} isn't one the queue tests{low}, left out."
    b = ladder[at - 1] if at > 0 else ladder[1]
    return Test(setting, key, spelling(pairs, key), mine, b[0], ladder[at][1], b[1])
