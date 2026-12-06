"""Staff rows to parts for any ensemble (docs/stitch-parts.md): systems the layout split are
joined, systems with fewer staves are matched on clefs and names and flagged when the match
is uncertain, a braced pair of staves is one part on two staves."""

import sys
import time as clock
from pathlib import Path

import pytest
from lxml import etree

sys.path.insert(0, str(Path(__file__).parent))
from mini import TREBLE, key, note, page, rest, time  # noqa: E402

from scorista import formats  # noqa: E402
from scorista.eval import compare_musicxml  # noqa: E402
from scorista.eval.musicxml import parse  # noqa: E402
from scorista.export import musicxml  # noqa: E402
from scorista.stitch import build_score  # noqa: E402
from scorista.stitch import parts as pt  # noqa: E402

BASS = {"kind": "clef", "onset": "0", "value": {"sign": "F", "line": 4, "octave": 0}}
ALTO = {"kind": "clef", "onset": "0", "value": {"sign": "C", "line": 3, "octave": 0}}
CLEF = {"G": TREBLE, "F": BASS, "C": ALTO}
# Mozart, Symphony No. 40: Fl., Ob., Cl., Bsn., Hn. 1, Hn. 2, Vln. 1, Vln. 2, Vla., Vlc., Cb.
MOZART = "GGGFGGGGCFF"


def staff(clefs, row, tag, bars=3, first=False, sounding=True, name=None):
    """A staff of `bars` bars whose notes say which row (staff position = row) and system
    (`tag`) they come from; rests where `sounding` is false."""
    signs = [CLEF[clefs[row]]] + ([key(0), time(4, 4)] if first else [])
    cells = []
    for b in range(bars):
        ev = note(f"{tag}r{row}b{b}", 0, 1, row) if sounding else rest(f"{tag}r{row}b{b}", 0, 1)
        cells.append({"events": [ev], "signs": signs if b == 0 else []})
    return {"part": None, "name": name, "cells": cells}


def played(score) -> dict:
    """part id -> per bar the staff positions read back (as pitch names), "-" for rests."""
    out: dict = {}
    for m in score["measures"]:
        ns = [n["step"] + str(n["octave"]) for e in m["events"] for n in e["notes"]]
        out.setdefault(m["part"], []).append(",".join(ns) or "-")
    return out


def other(systems, k=0):
    """A page whose later systems hold other music: their barlines stand elsewhere."""
    return page(systems, k=k, widths={si: 200 - 20 * si for si in range(1, len(systems))})


def kinds(score):
    return [f["kind"] for f in score["flags"]]


def test_split_system_below_a_full_one_is_joined():
    """The owner's Mozart page: page 1 reads all eleven staves, page 2's system comes out of
    the layout as eleven systems of one staff (a system box that stops short gives the same
    for the staves below it). Before, each one-staff system went to the first part with its
    clef and the systems followed one another in time: eight bars where only the flute plays,
    then a system of rests in every part (the oboe's). Now page 2 is one system again."""
    full = [[staff(MOZART, r, "a", first=True) for r in range(11)]]
    split = [[staff(MOZART, r, "b")] for r in range(11)]
    score = build_score([page(full), page(split, k=1)])
    assert len(score["bars"]) == 6
    assert [len(score["parts"])] == [11]
    rows = played(score)
    assert all(all(x != "-" for x in bars) for bars in rows.values())
    assert "layout" in kinds(score) and "parts" not in kinds(score)


def test_staves_cut_off_below_a_system_box_are_joined():
    """A system of nine staves and below it its last two staves as systems of one staff."""
    full = [[staff(MOZART, r, "a", first=True) for r in range(11)]]
    cut = [[staff(MOZART, r, "b") for r in range(9)]] + [[staff(MOZART, r, "b")] for r in (9, 10)]
    score = build_score([page(full), page(cut, k=1)])
    assert len(score["bars"]) == 6 and all(x != "-" for b in played(score).values() for x in b)


def test_one_staff_systems_of_a_solo_part_stay_apart():
    """Every system has one staff and their barlines stand elsewhere: a solo part, read
    system after system."""
    doc = other([[staff("G", 0, f"s{k}", first=k == 0)] for k in range(3)])
    score = build_score([doc])
    assert len(score["parts"]) == 1 and len(score["bars"]) == 9
    assert "layout" not in kinds(score)


def test_page_without_any_system_found_is_joined_by_runs():
    """Every system of the document has one staff (the layout found no system box), but
    four neighbours share edges and barlines: one system of four staves. Two neighbours that
    share them are not enough (a solo part's systems may, by chance)."""
    clefs = "GGCF"
    doc = page([[staff(clefs, r, "a", first=r == 0)] for r in range(4)])
    score = build_score([doc])
    assert len(score["parts"]) == 4 and len(score["bars"]) == 3 and "layout" in kinds(score)
    pair = build_score([page([[staff(clefs, r, "a", first=r == 0)] for r in range(2)])])
    assert len(pair["bars"]) == 6
    assert (
        "read one after the other"
        in next(f for f in pair["flags"] if f["kind"] == "layout")["detail"]
    )


def test_systems_with_other_barlines_are_not_joined():
    """A one-staff system below a full one whose barlines stand elsewhere (two bars, not
    three): not joined; it is matched by its clef and flagged as a likely misread layout."""
    full = [[staff(MOZART, r, "a", first=True) for r in range(11)]]
    one = [[staff(MOZART, 3, "b", bars=2)]]
    score = build_score([page(full + one)])
    assert len(score["bars"]) == 5 and "layout" not in kinds(score)
    flag = next(f for f in score["flags"] if f["kind"] == "parts")
    assert "misread layout" in flag["detail"] and flag["bar"] == 3
    rows = played(score)
    assert rows["P4"][3:] == rows["P4"][:2]  # the bassoon, the first bass-clef part


def test_hidden_staves_matched_by_clefs():
    """Flute, bassoon, viola, cello; a later system shows viola and cello only: the clefs
    allow one match, the other parts rest there, and the system is named for the user."""
    clefs = "GFCF"
    full = [[staff(clefs, r, "a", first=True) for r in range(4)]]
    later = [[staff(clefs, r, "b") for r in (2, 3)]]
    score = build_score([other(full + later)])
    rows = played(score)
    assert rows["P1"][3:] == ["-"] * 3 and rows["P2"][3:] == ["-"] * 3
    assert rows["P3"][3:] == rows["P3"][:3] and rows["P4"][3:] == rows["P4"][:3]
    flags = [f for f in score["flags"] if f["kind"] in ("parts", "hidden staves")]
    assert [f["kind"] for f in flags] == ["hidden staves"] and flags[0]["bar"] == 3


def test_printed_names_confirm_hidden_staves():
    names = ["Flute", "Oboe", "Viola", "Cello"]
    clefs = "GGCF"
    full = [[staff(clefs, r, "a", first=True, name=names[r]) for r in range(4)]]
    later = [[staff(clefs, r, "b", name=names[r]) for r in (1, 3)]]
    score = build_score([other(full + later)])
    rows = played(score)
    assert rows["P2"][3:] == rows["P2"][:3] and rows["P3"][3:] == ["-"] * 3
    # the rests filled in are still said (a staff the page reader missed reads the same)
    assert "parts" not in kinds(score)
    flag = next(f for f in score["flags"] if f["kind"] == "hidden staves")
    assert "by their names and clefs" in flag["detail"]


def test_clefs_that_fit_several_parts_are_flagged():
    """Two treble parts, one shown: either could be it; the choice is flagged with its bar."""
    clefs = "GGF"
    full = [[staff(clefs, r, "a", first=True) for r in range(3)]]
    later = [[staff(clefs, 1, "b"), staff(clefs, 2, "b")]]
    score = build_score([other(full + later)])
    flag = next(f for f in score["flags"] if f["kind"] == "parts")
    assert "fit 2 ways" in flag["detail"] and flag["bar"] == 3


def test_fewer_staves_on_the_first_system_are_flagged():
    clefs = "GCF"
    first = [[staff(clefs, r, "a", first=True) for r in (0, 2)]]
    later = [[staff(clefs, r, "b") for r in range(3)]]
    score = build_score([other(first + later)])
    assert len(score["parts"]) == 3
    flag = next(f for f in score["flags"] if f["kind"] == "parts")
    assert "first system" in flag["detail"]
    assert played(score)["P3"][:3] == ["F3"] * 3


def test_many_parts_are_matched_quickly():
    """Forty staves and a system of twenty: the match is found without trying every subset
    (about 1.4e11 of them)."""
    clefs = "GGFC" * 10
    full = [[staff(clefs, r, "a", bars=1, first=True) for r in range(40)]]
    later = [[staff(clefs, r, "b", bars=1) for r in range(0, 40, 2)]]
    t0 = clock.perf_counter()
    score = build_score([other(full + later)])
    assert clock.perf_counter() - t0 < 5
    assert len(score["parts"]) == 40


def _piano_song():
    """Voice, and piano on two staves joined by a brace; the second system the same."""
    clefs = "GGF"
    systems = [[staff(clefs, r, f"s{k}", bars=2, first=k == 0) for r in range(3)] for k in (0, 1)]
    return page(systems, groups={0: [("brace", [1, 2])], 1: [("brace", [1, 2])]})


def test_braced_pair_is_one_part_on_two_staves():
    score = build_score([_piano_song()])
    assert [(p["id"], p["staves"]) for p in score["parts"]] == [("P1", 1), ("P2", 2)]
    m = next(m for m in score["measures"] if (m["part"], m["bar"]) == ("P2", 0))
    assert sorted((e["staff"], e["voice"]) for e in m["events"]) == [(1, 1), (2, 5)]
    assert [(c["kind"], c.get("staff")) for c in m["changes"]] == [
        ("clef", 1),
        ("clef", 2),
        ("key", None),
        ("time", None),
    ]  # a key and time both staves state belong to the part (MusicXML: no staff number)
    root = etree.fromstring(musicxml(score).encode())
    piano = root.findall("part")[1]
    assert piano.findtext("measure/attributes/staves") == "2"
    assert [c.get("number") for c in piano.find("measure/attributes").iter("clef")] == ["1", "2"]
    assert [k.get("number") for k in piano.find("measure/attributes").iter("key")] == [None]
    assert [n.findtext("staff") for n in piano.find("measure").iter("note")] == ["1", "2"]


def test_two_staff_part_reads_back_through_the_evaluation():
    """The evaluation reads the writer's two-staff part: equal to itself, and a note moved to
    the other staff is a `staff` difference."""
    xml = musicxml(build_score([_piano_song()]))
    assert compare_musicxml(xml, xml)["bars"]["exact"] == 2 * 4
    got = [e["staff"] for p in parse(xml)["parts"][1:] for b in p["bars"] for e in b["events"]]
    assert got == [1, 2] * 4
    moved = etree.fromstring(xml.encode())
    first = moved.findall("part")[1].find("measure").findall("note")[1]
    first.find("staff").text = "1"
    rep = compare_musicxml(xml, etree.tostring(moved))
    assert [m["kind"] for m in rep["mismatches"]] == ["staff"]


def test_brace_over_two_instruments_keeps_two_parts():
    """A brace also joins violins I and II (both treble, two names): two parts. A piano's one
    name over its two staves, or its treble and bass clefs without names, make one part."""
    clefs = "GGF"
    violins = page(
        [[staff(clefs, r, "a", first=True) for r in range(3)]], groups={0: [("brace", [0, 1])]}
    )
    assert [p["staves"] for p in build_score([violins])["parts"]] == [1, 1, 1]
    named = page(
        [
            [
                staff(clefs, r, "a", first=True, name=n)
                for r, n in enumerate(["Vl. I", "Vl. II", "Vc."])
            ]
        ],
        groups={0: [("brace", [0, 1])]},
    )
    assert [p["staves"] for p in build_score([named])["parts"]] == [1, 1, 1]
    piano = page(
        [
            [
                staff(clefs, r, "a", first=True, name=n)
                for r, n in enumerate(["Voice", "Piano", None])
            ]
        ],
        groups={0: [("brace", [1, 2])]},
    )
    assert [(p["name"], p["staves"]) for p in build_score([piano])["parts"]] == [
        ("Voice", 1),
        ("Piano", 2),
    ]


def test_a_wider_gap_than_inside_systems_keeps_systems_apart():
    """Same edges and barlines, but the one-staff system stands further below than any two
    staves of a system: another system, and the likeness is flagged."""
    full = [[staff(MOZART, r, "a", first=True) for r in range(11)]]
    one = [[staff(MOZART, 3, "b")]]
    score = build_score([page(full + one, gaps={1: 60})])
    assert len(score["bars"]) == 6
    layout = [f["detail"] for f in score["flags"] if f["kind"] == "layout"]
    assert len(layout) == 1 and "read one after the other" in layout[0]


def test_notes_of_one_onset_at_other_x_keep_systems_apart():
    """A system aligns the notes of one onset across its staves; two systems of other music
    with the same barlines do not."""
    layout, _, _ = page([[staff("GG", 0, "a", first=True)], [staff("GG", 1, "b")]])
    upper, lower = layout["systems"]
    xs = {upper["staves"][0]["id"]: 120.0, lower["staves"][0]["id"]: 120.0}

    def onset_x(st):
        return [{0: 10.0, 0.5: xs[st["id"]]}] * 3

    assert pt.one_system(upper, lower, upper, 6.0, onset_x)
    xs[lower["staves"][0]["id"]] = 150.0  # three staff spaces to the right
    assert not pt.one_system(upper, lower, upper, 6.0, onset_x)


def test_score_without_staff_fields_still_validates(tmp_path):
    """score.json written before parts on two staves (events with `beams`, no `staff`) is still
    valid, and so is the stitcher's own."""
    score = build_score([_piano_song()])
    formats.dump(score, tmp_path / "score.json")
    assert formats.validate_file(tmp_path / "score.json") == []
    for p in score["parts"]:
        p.pop("staves")
    for m in score["measures"]:
        for e in m["events"]:
            e.pop("staff")
        for c in m["changes"]:
            c.pop("staff", None)
    (tmp_path / "old").mkdir()
    formats.dump(score, tmp_path / "old" / "score.json")
    assert formats.validate_file(tmp_path / "old" / "score.json") == []


def test_cross_staff_note_takes_the_clef_of_the_staff_it_is_drawn_on():
    """A note of the upper staff's voice whose head sits on the bass staff's middle line is
    D3, not B4; the score cannot show it on the bass staff, which a flag says."""
    layout, events, text = page([[staff("GF", 0, "a", bars=1, first=True),
                                  staff("GF", 1, "a", bars=1, first=True)]])  # fmt: skip
    upper, lower = (st["id"] for st in layout["systems"][0]["staves"])
    cell = next(c for c in events["cells"] if c["cell"].endswith(".0.0"))
    head = {"id": "h1", "cls": "notehead.black", "box": [50.0, 115.0, 60.0, 125.0],
            "geometry": None, "open": [], "staff": lower, "cell": None, "position": 0,
            "by": "model", "score": 0.9}  # fmt: skip
    cell["events"][0]["notes"][0]["head"] = "h1"
    symbols = {"marks": [head]}
    score = build_score([(layout, events, text, symbols)])
    m = next(m for m in score["measures"] if (m["part"], m["bar"]) == ("P1", 0))
    assert [(n["step"], n["octave"]) for e in m["events"] for n in e["notes"]] == [("D", 3)]
    assert any(f["kind"] == "note" and "another staff" in f["detail"] for f in score["flags"])


# ---- cases of the cross-review (each read wrong without a flag before) -----------------------
def test_quartet_split_into_two_halves_of_equal_size_is_joined():
    """A quartet read as two systems of two staves each (the largest in the document): their
    clefs differ (treble, treble / alto, bass), so the two are not two systems of the same
    staves, and they share edges and barlines: one system of four parts."""
    clefs = "GGCF"
    halves = [[staff(clefs, r, "a", first=True) for r in (0, 1)],
              [staff(clefs, r, "a", first=True) for r in (2, 3)]]  # fmt: skip
    score = build_score([page(halves)])
    assert len(score["parts"]) == 4 and len(score["bars"]) == 3 and "layout" in kinds(score)


def test_one_system_holding_two_quartet_systems_is_flagged():
    clefs = "GGCF" * 2
    score = build_score([page([[staff(clefs, r, "a", first=r < 4) for r in range(8)]])])
    flag = next(f for f in score["flags"] if f["kind"] == "parts")
    assert "repeat the clefs of 4 staves 2 times" in flag["detail"]


def test_violins_in_turn_on_systems_of_equal_size_are_flagged():
    """Systems of three staves show Violin I, then Violin II, above viola and cello: in order
    the second would go into Violin I's part; the names say otherwise, which is flagged."""
    clefs, names = "GGCF", ["Violin I", "Violin II", "Viola", "Cello"]
    first = [[staff(clefs, r, "a", first=True, name=names[r]) for r in (0, 2, 3)]]
    second = [[staff(clefs, r, "b", name=names[r]) for r in (1, 2, 3)]]
    score = build_score([other(first + second)])
    flag = next(f for f in score["flags"] if f["kind"] == "parts")
    assert "contradicts the part in order" in flag["detail"] and flag["bar"] == 3


def test_partly_known_part_ids_are_matched_quickly():
    """Forty parts, one staff whose part id is known, a later system of twenty: no subsets."""
    clefs = "GGFC" * 10
    full = [[staff(clefs, r, "a", bars=1, first=True) for r in range(40)]]
    later = [[staff(clefs, r, "b", bars=1) for r in range(0, 40, 2)]]
    layout, events, text = other(full + later)
    layout["systems"][0]["staves"][0]["part"] = "P1"
    t0 = clock.perf_counter()
    score = build_score([(layout, events, text)])
    assert clock.perf_counter() - t0 < 5 and len(score["parts"]) == 40


def test_solo_system_above_a_full_one_is_not_joined():
    """A flute solo (one staff) followed by the tutti, with the same edges and barlines: a
    full system never continues a smaller one above it."""
    full = [[staff(MOZART, r, "a", first=True) for r in range(11)]]
    solo = [[staff(MOZART, 0, "b")]]
    tutti = [[staff(MOZART, r, "c") for r in range(11)]]
    score = build_score([page(full), page(solo + tutti, k=1)])
    assert len(score["bars"]) == 9 and "read as one system" not in str(score["flags"])


def test_systems_the_page_reader_formed_are_not_joined():
    """Two reduced systems close together with the same edges and barlines, each a system box
    of the layout model that the page reader did not doubt: two systems."""
    clefs = "GGCF"
    full = [[staff(clefs, r, "a", first=True) for r in range(4)]]
    reduced = [[staff(clefs, r, "b") for r in (0, 1)], [staff(clefs, r, "c") for r in (2, 3)]]
    layout, events, text = page(full + reduced, widths={0: 180})
    for s in layout["systems"]:
        s["by"] = "model"
    assert len(build_score([(layout, events, text)])["bars"]) == 9
    for s in layout["systems"]:
        s["by"] = "rule"  # a staff the page reader could not place: joined
    assert len(build_score([(layout, events, text)])["bars"]) == 6


def test_printed_bar_numbers_keep_solo_systems_apart():
    """Systems of one staff with the same spacing whose printed bar numbers are 1, 4 and 7:
    one flute over nine bars, not three flutes over three."""
    doc = page([[staff("G", 0, f"s{k}", first=k == 0)] for k in range(3)],
               bar_numbers={0: ("1", 0), 1: ("4", 0), 2: ("7", 0)})  # fmt: skip
    score = build_score([doc])
    assert len(score["parts"]) == 1 and len(score["bars"]) == 9
    assert [b["number"] for b in score["bars"]][::3] == ["1", "4", "7"]


def test_a_moved_barline_keeps_systems_apart():
    full = [[staff(MOZART, r, "a", first=True) for r in range(11)]]
    one = [[staff(MOZART, 3, "b")]]
    layout, events, text = page(full + one)
    for b in layout["systems"][1]["barlines"]:
        if b["id"].endswith(".1"):
            b["crossings"][0]["x"] += 25
    score = build_score([(layout, events, text)])
    assert len(score["bars"]) == 6 and "read as one system" not in str(score["flags"])


def test_split_off_multibar_rest_is_joined():
    """The staff below a system rests for two bars printed as one multi-bar rest: it shows one
    barline fewer, at one of the system's, and belongs to it."""
    full = [[staff(MOZART, r, "a", first=True) for r in range(11)]]
    rest_cells = [
        {"events": [rest("w0", 0, 2, whole_bars=2)], "signs": [CLEF["F"]], "count": 2},
        {"events": [rest("w1", 0, 1)], "signs": []},
    ]
    below = [[{"part": None, "name": None, "cells": rest_cells}]]
    layout, events, text = page(full + below, widths={1: 300})  # two cells over the width
    layout["systems"][1]["barlines"][1]["crossings"][0]["x"] = 400  # after the rest's 2 bars
    score = build_score([(layout, events, text)])
    assert len(score["bars"]) == 3 and "read as one system" in str(score["flags"])


def test_barlines_drawn_per_group_count_once():
    """A system whose barlines are drawn within each group (two objects at one x) and the staff
    split off below it share their columns."""
    layout, _, _ = page([[staff("GGCF", r, "a", first=True) for r in range(3)],
                         [staff("GGCF", 3, "a")]])  # fmt: skip
    upper, lower = layout["systems"]
    doubled = []
    for b in upper["barlines"]:
        doubled += [{**b, "crossings": b["crossings"][:2]}, {**b, "crossings": b["crossings"][2:]}]
    upper["barlines"] = doubled
    assert pt.same_frame(upper, lower)


def test_organ_brace_over_three_staves_is_flagged():
    score = build_score([page([[staff("GFF", r, "a", first=True) for r in range(3)]],
                              groups={0: [("brace", [0, 1, 2])]})])  # fmt: skip
    assert len(score["parts"]) == 3
    assert any("brace over 3 staves" in f["detail"] for f in score["flags"])


def test_name_on_a_reduced_opening_names_its_part():
    """A clarinet named only on the opening, which shows two of three staves; the fullest
    system later prints no names. The match is the only one the clefs allow, so the name is
    kept, and with it the warning that the clarinet is written at written pitch."""
    clefs, names = "GFC", ["Clarinet in B♭", None, "Viola"]
    opening = [[staff(clefs, r, "a", first=True, name=names[r]) for r in (0, 2)]]
    full = [[staff(clefs, r, "b") for r in range(3)]]
    score = build_score([other(opening + full)])
    assert score["parts"][0]["name"] == "Clarinet in B♭"
    assert any(f["kind"] == "transposition" and f["part"] == "P1" for f in score["flags"])


def test_system_ids_repeated_on_another_page_keep_their_joins():
    """Page ids repeat from page to page (every page has an "sy1"): the printed bar number 20
    over a staff split off on page 1 still numbers its bars after page 2 is read."""
    full = [[staff(MOZART, r, "a", first=True) for r in range(9)]]
    split = [[staff(MOZART, r, "a")] for r in (9, 10)]
    one = page(full + split, bar_numbers={1: ("20", 0)})
    two = page([[staff(MOZART, r, "b") for r in range(11)]], k=1)
    for k, s in enumerate(two[0]["systems"]):
        s["id"] = f"p0sy{k}"
    score = build_score([one, two])
    assert [b["number"] for b in score["bars"]][:4] == ["20", "21", "22", "23"]


def test_systems_each_with_its_own_left_line_are_not_joined():
    """The same two reduced systems, doubted by the page reader (`by` "rule"), but each with
    a line joining its staves at the left that does not reach the other: two systems."""
    clefs = "GGCF"
    full = [[staff(clefs, r, "a", first=True) for r in range(4)]]
    reduced = [[staff(clefs, r, "b") for r in (0, 1)], [staff(clefs, r, "c") for r in (2, 3)]]
    layout, events, text = page(full + reduced, widths={0: 180})
    for s in layout["systems"]:
        s["by"], s["left_line"] = "rule", {"staves": True, "above": False, "below": False}
    assert len(build_score([(layout, events, text)])["bars"]) == 9
    layout["systems"][1]["left_line"]["below"] = True  # the line runs on into the next one
    assert len(build_score([(layout, events, text)])["bars"]) == 6


@pytest.mark.parametrize("repetitions", [1, 2])
def test_ocr_needs_two_systems_of_each_size_to_change_the_row(repetitions):
    from scorista.stitch.instruments import LABEL_MODEL, LABEL_VERSION

    names = ("Flute", "Oboe", "Cello")
    clefs = "GGF"
    full = [staff(clefs, i, "full", first=True, name=n) for i, n in enumerate(names)]
    # Only the first treble and the bass are playing. A lone "Oboe" would move
    # the first staff's music to P2, even though its notes are still the flute's.
    short = [staff(clefs, 0, "short", name="Oboe"), staff(clefs, 2, "short", name="Cello")]
    docs = [page([system], k=i) for i, system in enumerate([full, full, *([short] * repetitions)])]
    for _, _, text in docs:
        text["producer"] = {"name": LABEL_MODEL, "version": LABEL_VERSION}
    rows = played(build_score(docs))
    if repetitions == 1:
        assert rows["P1"][-3:] == rows["P1"][:3] and rows["P2"][-3:] == ["-"] * 3
    else:
        assert rows["P2"][-6:] == rows["P1"][:3] * 2 and rows["P1"][-6:] == ["-"] * 6


def test_one_wrong_ocr_name_cannot_override_a_unique_clef_match():
    from scorista.stitch.instruments import LABEL_MODEL, LABEL_VERSION

    names = ("Flute", "Viola", "Cello")
    clefs = "GCF"
    full = [staff(clefs, i, "full", first=True, name=n) for i, n in enumerate(names)]
    short = [staff(clefs, 1, "short", name="Flute"), staff(clefs, 2, "short", name="Cello")]
    docs = [page([system], k=i) for i, system in enumerate([full, full, short])]
    for _, _, text in docs:
        text["producer"] = {"name": LABEL_MODEL, "version": LABEL_VERSION}
    score = build_score(docs)
    rows = played(score)
    assert rows["P1"][-3:] == ["-"] * 3 and rows["P2"][-3:] == rows["P2"][:3]
    assert score["parts"][1]["name"] is None
