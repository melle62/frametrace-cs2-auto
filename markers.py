"""The Frametrace CS2 benchmark map's console markers.

The map prints one line per event with cs_script's Console.Log, in a fixed key=value format.
console.log may put something in front of a line, so "FRAMETRACE " (with the space) is matched
anywhere; development builds also print FRAMETRACE_DEV lines, which don't match.

    FRAMETRACE map=frametrace_mirage version=1 event=ready      the camera takes over
    FRAMETRACE map=frametrace_mirage version=1 event=start     the measured run starts
    FRAMETRACE section=1 name=long_sightlines event=start
    FRAMETRACE section=1 event=end
    FRAMETRACE map=frametrace_mirage version=1 event=end       the measured run ends

"ready" comes 4.5 s before "start" in version 3 (the title card on a still frame, then 2 s of
shot 1); 14 s in versions 1 and 2 (a 9 s title flyover, then 5 s of movement). PresentMon
records from the map load, so neither is needed for the recording.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAP = "frametrace_mirage"
WORKSHOP_ID = "3849621772"  # Frametrace CS2 Benchmark – Mirage, published 2026-12-02
PREFIX = "FRAMETRACE "
_FIELD = re.compile(r"([A-Za-z_]+)=(\S+)")


@dataclass(frozen=True)
class Marker:
    t: float  # when Frametrace read the line, on the capture clock
    fields: dict

    @property
    def event(self) -> str:
        return self.fields.get("event", "")

    @property
    def map(self) -> str | None:
        return self.fields.get("map")

    @property
    def version(self) -> int | None:
        v = self.fields.get("version", "")
        return int(v) if v.isdigit() else None

    @property
    def section(self) -> str | None:
        return self.fields.get("section")

    @property
    def name(self) -> str:
        return self.fields.get("name", "")

    def is_map(self, event: str) -> bool:
        return self.map == MAP and self.event == event


def parse(text: str, t: float) -> Marker | None:
    """The marker on a console.log line, or None."""
    i = text.find(PREFIX)
    if i < 0:
        return None
    fields = dict(_FIELD.findall(text[i + len(PREFIX) :]))
    return Marker(t, fields) if fields.get("event") else None
