from __future__ import annotations

from frametrace_ext_cs2_auto import markers


def test_parse_markers_anywhere_on_the_line():
    m = markers.parse(
        "12/02 04:31:07 [Script] FRAMETRACE map=frametrace_mirage version=1 event=ready", 5.0
    )
    assert m.is_map("ready") and m.version == 1 and m.t == 5.0
    s = markers.parse("FRAMETRACE section=2 name=smoke_stack event=start", 1.0)
    assert (s.section, s.name, s.event, s.map) == ("2", "smoke_stack", "start", None)
    assert markers.parse("FRAMETRACE_DEV bots: 10 spawned", 1.0) is None
    assert markers.parse("FRAMETRACE note without an event", 1.0) is None
    assert markers.parse("Loading map frametrace_mirage", 1.0) is None
    assert not markers.parse("FRAMETRACE map=de_dust2 version=1 event=start", 0).is_map("start")
