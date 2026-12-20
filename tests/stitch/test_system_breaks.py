"""The person's system breaks (`overrides["breaks"]`) over the systems the stitcher reads:
"new system here" (true) and "these staves play with the system above" (false), applied after
every automatic join and split, refused with a reason where the bars contradict them."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from mini import page, rest  # noqa: E402
from test_parts import CLEF, MOZART, played, staff  # noqa: E402

from scorista.export import musicxml  # noqa: E402
from scorista.stitch import build_score  # noqa: E402

CLEFS = "GGCF"


def breaks(*choices, k=0):
    return {"breaks": [dict(page=k, staff=sid, value=value) for sid, value in choices]}


def each_cell_once(score):
    """No music lost or doubled: every cell of the layout has one bar of one part's staff."""
    places = [
        (part, number, bar + i)
        for part, number, bar, count in score.cells.values()
        for i in range(count)
    ]
    assert len(places) == len(set(places))
    assert not any("read twice" in f["detail"] for f in score["flags"])


def families():
    """A full quartet, then two families that play together but that the page reader boxed
    as two systems of its own (it did not doubt them, so the stitcher keeps them apart)."""
    full = [[staff(CLEFS, r, "a", first=True) for r in range(4)]]
    reduced = [[staff(CLEFS, r, "b") for r in (0, 1)], [staff(CLEFS, r, "c") for r in (2, 3)]]
    layout, events, text = page(full + reduced, widths={0: 180})
    for s in layout["systems"]:
        s["by"] = "model"
    return layout, events, text


def two_systems(lower_bars=3, lower_width=200):
    """A full quartet and below it two of its staves, each boxed by the page reader."""
    full = [staff(CLEFS, r, "a", first=True) for r in range(4)]
    lower = [staff(CLEFS, r, "b", bars=lower_bars) for r in (2, 3)]
    layout, events, text = page([full, lower], widths={1: lower_width})
    for s in layout["systems"]:
        s["by"] = "model"
    return layout, events, text


def numbered(doc):
    """The same page with bar indices in its layout (as ground truth carries them)."""
    layout, events, text = doc
    starts, at = {}, 0
    for si, system in enumerate(layout["systems"]):
        starts[si] = at
        at += sum(1 for c in layout["cells"] if c["staff"] == system["staves"][0]["id"])
    for c in layout["cells"]:
        si, _, ci = c["id"].split("c", 1)[1].split(".")
        c["bar"]["index"] = starts[int(si)] + int(ci)
    return layout, events, text


def test_families_the_page_reader_boxed_apart_play_together():
    doc = families()
    auto = build_score([doc])
    assert len(auto["bars"]) == 9 and auto.breaks == []
    score = build_score([doc], overrides=breaks(("p0st2.0", False)))
    assert len(score["bars"]) == 6
    assert [len(s["staves"]) for s in score.systems] == [4, 4]
    assert score.breaks == [dict(page=0, staff="p0st2.0", value=False, applied=True, reason=None)]
    assert score.staff_systems[0, "p0st2.0"] == score.staff_systems[0, "p0st1.0"] == "p0sy1"
    assert score.staff_systems[0, "p0st0.0"] == "p0sy0"
    joined = score.systems[1]["joined"]
    assert (joined["kind"], joined["layout_systems"]) == ("joined", ["p0sy1", "p0sy2"])
    assert all("-" not in bars for bars in played(score).values())
    each_cell_once(score)
    # The same music as when the stitcher joins them itself (a system the reader doubted).
    for s in doc[0]["systems"]:
        s["by"] = "rule"
    assert played(score) == played(build_score([doc]))


def test_new_system_where_one_box_holds_two_quartet_systems():
    doc = page([[staff(CLEFS * 2, r, "a", first=r < 4) for r in range(8)]])
    auto = build_score([doc])
    assert len(auto["parts"]) == 8 and len(auto["bars"]) == 3
    score = build_score([doc], overrides=breaks(("p0st0.4", True)))
    assert len(score["parts"]) == 4 and len(score["bars"]) == 6
    assert [s["system"] for s in score.systems] == ["p0sy0", "p0sy0/p0st0.4"]
    assert score.staff_systems[0, "p0st0.7"] == "p0sy0/p0st0.4"
    assert [s["joined"]["kind"] for s in score.systems] == ["split", "split"]
    # The fifth staff is the first violin again, three bars later.
    assert score.cells[0, "p0c0.4.0"] == ("P1", 1, 3, 1)
    assert all("-" not in bars for bars in played(score).values())
    assert not any("repeat the clefs" in f["detail"] for f in score["flags"])
    each_cell_once(score)


def test_confirming_what_is_read_and_the_latest_choice_change_nothing():
    doc = families()
    auto = musicxml(build_score([doc]))
    for choice in (
        breaks(("p0st2.0", True)),  # already a new system
        breaks(("p0st1.1", False)),  # already in the system above's company
        breaks(("p0st2.0", False), ("p0st2.0", True)),  # the latest choice for a staff wins
    ):
        score = build_score([doc], overrides=choice)
        assert musicxml(score) == auto
        assert all(b["applied"] for b in score.breaks)


@pytest.mark.parametrize("layout_count", [1, 2])
def test_a_family_resting_under_one_multibar_rest_can_join(layout_count):
    """The staff below rests for two bars under one multi-bar rest: one barline fewer, at one
    of the system's, so it stands over the same bars."""
    full = [[staff(MOZART, r, "a", first=True) for r in range(11)]]
    cells = [
        {"events": [rest("w0", 0, 2, whole_bars=2)], "signs": [CLEF["F"]], "count": layout_count},
        {"events": [rest("w1", 0, 1)], "signs": []},
    ]
    below = [[{"part": None, "name": None, "cells": cells}]]
    layout, events, text = page(full + below, widths={1: 300})  # two cells over the width
    layout["systems"][1]["barlines"][1]["crossings"][0]["x"] = 400  # after the rest's 2 bars
    for s in layout["systems"]:
        s["by"] = "model"
    doc = (layout, events, text)
    assert len(build_score([doc])["bars"]) == 6
    score = build_score([doc], overrides=breaks(("p0st1.0", False)))
    assert len(score["bars"]) == 3 and score.breaks[0]["applied"]
    each_cell_once(score)


@pytest.mark.parametrize("bars, border", [(1, 400), (2, 200), (3, 400)])
def test_join_refuses_a_rest_with_wrong_count_or_wrong_internal_barline(bars, border):
    above = [staff(CLEFS, r, "a", first=True) for r in range(4)]
    cells = [
        {"events": [rest("w0", 0, bars, whole_bars=bars)], "signs": [CLEF["F"]]},
        {"events": [rest("w1", 0, 1)], "signs": []},
    ]
    doc = page([above, [{"part": None, "name": None, "cells": cells}]], widths={1: 300})
    layout, _, _ = doc
    layout["systems"][1]["barlines"][1]["crossings"][0]["x"] = border
    for s in layout["systems"]:
        s["by"] = "model"
    score = build_score([doc], overrides=breaks(("p0st1.0", False)))
    assert not score.breaks[0]["applied"]
    assert played(score) == played(build_score([doc]))


@pytest.mark.parametrize(
    ("doc", "choice", "reason", "bar"),
    [
        (families, ("p0st0.0", False), "No system stands above this staff on the page.", 0),
        (
            lambda: two_systems(lower_bars=2),
            ("p0st1.0", False),
            "The system above has 3 bars and these staves have 2.",
            3,
        ),
        (
            lambda: two_systems(lower_width=180),
            ("p0st1.0", False),
            "The barlines of these staves do not line up with those of the system above.",
            3,
        ),
        (
            lambda: numbered(two_systems()),
            ("p0st1.0", False),
            "These staves are numbered as other bars than the system above.",
            3,
        ),
        (
            lambda: numbered(two_systems()),
            ("p0st0.2", True),
            "These staves are numbered as the same bars as the staves above.",
            0,
        ),
        (families, ("nope", True), "This staff is no longer on the page.", None),
    ],
    ids=["first-staff", "bar-count", "barlines", "numbered-join", "numbered-split", "gone"],
)
def test_a_choice_the_bars_contradict_changes_nothing_and_says_why(doc, choice, reason, bar):
    doc = doc()
    auto = build_score([doc])
    score = build_score([doc], overrides=breaks(choice))
    assert score.breaks == [
        dict(page=0, staff=choice[0], value=choice[1], applied=False, reason=reason)
    ]
    assert score.systems == auto.systems and played(score) == played(auto)
    flags = [f for f in score["flags"] if "could not use your system change" in f["detail"]]
    if bar is None:
        assert flags == []  # nothing on the page to show it at
    else:
        assert [(f["kind"], f["part"], f["bar"]) for f in flags] == [("parts", None, bar)]
        words = "On page 1, the app could not use your system change."
        assert flags[0]["detail"] == f"{words} {reason}"


def test_only_the_refused_choice_is_left_out():
    """A join that the bars refuse does not undo a valid new system on the same page."""
    doc = two_systems(lower_bars=2)
    score = build_score([doc], overrides=breaks(("p0st0.2", True), ("p0st1.0", False)))
    assert [b["applied"] for b in score.breaks] == [True, False]
    assert [[st["staff_id"] for st in s["staves"]] for s in score.systems] == [
        ["p0st0.0", "p0st0.1"],
        ["p0st0.2", "p0st0.3"],
        ["p0st1.0", "p0st1.1"],
    ]
    each_cell_once(score)
