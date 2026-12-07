"""Orchestral row identity and playback through the public stitcher and writer."""

import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from scorista.export import musicxml
from scorista.stitch import build_score

sys.path.insert(0, str(Path(__file__).parent))
from mini import page  # noqa: E402
from test_parts import other, staff  # noqa: E402


def system(names, signs, tag, rows=None):
    if rows is None:
        rows = range(len(names))
    return [staff(signs, i, tag, name=names[i], first=True) for i in rows]


def xml(score):
    return ET.fromstring(musicxml(score))


def test_ambiguous_three_way_assignment_withholds_only_the_three_possible_players():
    names = ("Piccolo", "Piccolo 2", "Piccolo 3", "Double Bass")
    opening = system(names, "GGGF", "a")
    reduced = system((None, None, None, "Cb."), "GGGF", "b", (0, 3))
    score = build_score([other([opening, reduced])])
    root = xml(score)
    assert [p.get("id") for p in root.findall("part") if p.find(".//transpose") is not None] == [
        "P4"
    ]
    assert {f["part"] for f in score["flags"] if f["kind"] == "parts" and f["part"]} == {
        "P1",
        "P2",
        "P3",
    }


def test_a_displaced_name_puts_both_slots_in_doubt_but_preserves_the_bass():
    docs = [
        page([system(names, "GGF", str(i))], k=i)
        for i, names in enumerate((("Piccolo", "Violin", "Double Bass"), (None, "Piccolo", "Cb.")))
    ]
    root = xml(build_score(docs))
    assert [p.get("id") for p in root.findall("part") if p.find(".//transpose") is not None] == [
        "P3"
    ]


def test_roster_includes_trombones_that_never_play_with_the_flute():
    names = ("Flute", "Oboe", "Trombone 1", "Trombone 2", "Violin", "Cello")
    clefs = "GGFFGF"
    opening = system(names, clefs, "a", (0, 1, 4, 5))
    middle = system(names, clefs, "b", (1, 2, 4, 5))
    ending = system(names, clefs, "c", (2, 3, 4, 5))
    docs = [page([s], k=i) for i, s in enumerate((opening, middle, ending))]
    score = build_score(docs)
    assert [p["name"] for p in score["parts"]] == list(names)
    root = xml(score)
    assert [
        [m.find("note/pitch") is not None for m in p.findall("measure")[::3]]
        for p in root.findall("part")
    ] == [
        [True, False, False],
        [True, True, False],
        [False, True, True],
        [False, False, True],
        [True] * 3,
        [True] * 3,
    ]
    assert len(build_score([(layout, ev, None) for layout, ev, _ in docs])["parts"]) == 4


def test_later_joint_appearance_resolves_the_order_of_two_alternating_parts():
    names = ("Flute", "Trombone", "Oboe", "Cello")
    visible = ((0, 2, 3), (1, 3), (0, 1, 2))
    docs = [page([system(names, "GFGF", str(i), rows)], k=i) for i, rows in enumerate(visible)]
    score = build_score(docs)
    assert [p["name"] for p in score["parts"]] == list(names)


@pytest.mark.parametrize("joint", ["Fl. a 2", "Fl. 1.2", "2 Flauti", "a 2", "Cor. (F) 1.2"])
@pytest.mark.parametrize("shared_first", [True, False])
def test_shared_and_separate_staves_preserve_the_printed_notes_once(joint, shared_first):
    family = "Horn" if joint.startswith("Cor") else "Flute"
    split = system((family + " 1", family + " 2", "Cello"), "GGF", "a")
    shared = system((joint, "Vc."), "GF", "b")
    systems = (shared, split) if shared_first else (split, shared)
    score = build_score([page([s], k=i) for i, s in enumerate(systems)])
    root = xml(score)
    names = [e.text for e in root.findall("part-list/score-part/part-name")]
    separate = [names.index(family + " " + str(i)) for i in (1, 2)]
    combined = next(
        i
        for i, name in enumerate(names)
        if name not in (family + " 1", family + " 2", "Cello", "Vc.")
    )
    assert names[combined] == (family + " a 2" if joint == "a 2" else joint)
    for i, p in enumerate(root.findall("part")):
        music = [m.find("note/pitch") is not None for m in p.findall("measure")[::3]]
        if i in separate:
            assert music == [not shared_first, shared_first]
        if i == combined:
            assert music == [shared_first, not shared_first]


def test_a_single_accepted_shared_ocr_label_does_not_play_on_flute_one():
    from scorista.stitch.instruments import LABEL_MODEL, LABEL_VERSION

    separate = system(("Flute 1", "Flute 2", "Cello"), "GGF", "a")
    shared = system(("Fl. 1.2", "Vc."), "GF", "b")
    docs = [page([s], k=i) for i, s in enumerate((separate, shared))]
    for _, _, text in docs:
        text["producer"] = {"name": LABEL_MODEL, "version": LABEL_VERSION}
        for block in text["blocks"]:
            block.update(by="model", score=0.99)
    root = xml(build_score(docs))
    names = {p.findtext("part-name"): p.get("id") for p in root.findall(".//score-part")}
    for label in ("Flute 1", "Flute 2", "Fl. 1.2"):
        p = root.find(f"part[@id='{names[label]}']")
        assert (p.findall("measure")[3].find("note/pitch") is not None) == (label == "Fl. 1.2")


def pitch_interval(root):
    t = root.find("part/measure/attributes/transpose")
    if t is not None:
        return tuple(int(t.findtext(k, "0")) for k in ("diatonic", "chromatic", "octave-change"))


@pytest.mark.parametrize(
    ("name", "fifths", "interval"),
    [
        ("Horn in D", 2, (-6, -10, 0)),
        ("Corno in Sol", 1, (-3, -5, 0)),
        ("Horn in B flat basso", -2, (-1, -2, -1)),
        ("Corno in La", 3, (-2, -3, 0)),
        ("Tromba in Fa", -1, (3, 5, 0)),
        ("Trumpet in A", 3, (-2, -3, 0)),
        ("English horn", -1, (-4, -7, 0)),
        ("Alto flute", 1, (-3, -5, 0)),
        ("Bass Clarinet", -2, (-1, -2, -1)),
        ("Clarinetto in Mi b", -3, (2, 3, 0)),
        ("Clarinette en Sib", -2, (-1, -2, 0)),
        ("Klarinette in B", -2, (-1, -2, 0)),
        ("Horn in H", 5, (-1, -1, -1)),
        ("Trompete in Es", -3, (2, 3, 0)),
    ],
)
def test_named_interval_matches_theory(name, fifths, interval):
    from mini import key

    s = system((name, "Violin", "Flute"), "GGG", "a")
    for row in s[1:]:
        row["cells"][0]["signs"][1] = key(fifths)
    assert pitch_interval(xml(build_score([page([s])]))) == interval


@pytest.mark.parametrize(
    ("labels", "confidence", "written", "expected"),
    [
        (("Corno in Fa", "Cor. (F)"), 0.96, 0, (-4, -7, 0)),
        (("Tromba in La", "A Trumpet"), 0.96, 0, (-2, -3, 0)),
        (("Horn in C", "Horn in C"), 0.99, 0, None),
        (("Horn in F", "Cor."), 0.99, 0, None),
        (("Horn in F", "Horn in F"), 0.89, 0, None),
        (("Horn in F", "Horn in F"), 0.99, 2, None),
    ],
)
def test_keyless_brass_requires_two_independent_confident_explicit_crooks(
    labels, confidence, written, expected
):
    from mini import key

    from scorista.stitch.instruments import LABEL_MODEL, LABEL_VERSION

    docs = []
    for i, label in enumerate(labels):
        st = system((label,), "G", str(i))
        st[0]["cells"][0]["signs"][1] = key(written)
        doc = page([st], k=i)
        doc[2]["producer"] = {"name": LABEL_MODEL, "version": LABEL_VERSION}
        doc[2]["blocks"][0].update(by="model", score=confidence)
        docs.append(doc)
    score = build_score(docs)
    assert pitch_interval(xml(score)) == expected
    assert any(f["kind"] == "transposition" for f in score["flags"]) == (expected is None)


def test_a_changed_crook_alone_does_not_create_an_extra_player():
    docs = [
        page([system((name, "Violin"), "GG", str(i))], k=i)
        for i, name in enumerate(("F Horn 1", "D Horn 1", "F Horn 1"))
    ]
    score = build_score(docs)
    assert len(score["parts"]) == 2
    assert pitch_interval(xml(score)) is None


@pytest.mark.parametrize(("name", "expected"), [("Double Bass", (0, 0, -1)), ("Cello", None)])
def test_bass_family_keeps_its_instrument_octave_through_tenor_clef(name, expected):
    low = system((name,), "F", "a")
    high = system((name,), "C", "b")
    high[0]["cells"][0]["signs"][0] = {
        "kind": "clef",
        "onset": "0",
        "value": {"sign": "C", "line": 4, "octave": 0},
    }
    root = xml(build_score([other([low, high])]))
    assert [c.findtext("sign") for c in root.findall(".//clef")] == ["F", "C"]
    assert pitch_interval(root) == expected


def test_explicit_and_ordinary_clefs_on_one_bass_count_the_octave_once():
    systems = [system(("Double Bass",), sign, str(i)) for i, sign in enumerate("FCF")]
    for st in (systems[0][0], systems[2][0]):
        clef = st["cells"][0]["signs"][0]
        st["cells"][0]["signs"][0] = dict(clef, value=dict(clef["value"], octave=-1))
    root = xml(build_score([other(systems)]))
    changes = [
        (i, t.findtext("octave-change", "0"))
        for i, m in enumerate(root.findall("part/measure"))
        for t in m.findall("attributes/transpose")
    ]
    assert changes == [(3, "-1"), (6, "0")]


def test_grouped_written_pitch_export_validates_and_reads_back():
    from scorista.eval import compare_musicxml

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "score"))
    import checks

    opening = system(("Flute 1", "Flute 2", "Double Bass"), "GGF", "a")
    doc = page([opening], groups={0: [("bracket", [0, 1, 2]), ("brace", [0, 1])]})
    score = build_score([doc])
    written = musicxml(score)
    root = ET.fromstring(written)
    assert [(e.tag, e.get("type"), e.findtext("group-symbol")) for e in root.find("part-list")] == [
        ("part-group", "start", "bracket"),
        ("part-group", "start", "brace"),
        ("score-part", None, None),
        ("score-part", None, None),
        ("part-group", "stop", None),
        ("score-part", None, None),
        ("part-group", "stop", None),
    ]
    assert [g.get("number") for g in root.findall(".//part-group")] == ["1", "2", "2", "1"]
    assert root.findtext("part[@id='P3']//octave-change") == "-1"
    assert checks.xsd_problems(written) == []
    assert compare_musicxml(written, written)["notes"]["f1"] == 1


def test_anonymous_oversize_box_repeats_a_distinctive_bracketed_clef_sequence():
    signs = "GGGCF"
    opening = system([None] * 5, signs, "a")
    reduced = [
        *system([None] * 5, signs, "b", (0, 2, 3, 4)),
        *system([None] * 5, signs, "c", (1, 2, 3, 4)),
    ]
    docs = [
        page([opening], groups={0: [("bracket", [2, 3, 4])]}),
        page([reduced], k=1, groups={0: [("bracket", [1, 2, 3]), ("bracket", [5, 6, 7])]}),
    ]
    score = build_score(docs)
    assert len(score["parts"]) == 5 and len(score["bars"]) == 9
    assert all(
        m.find("note/pitch") is not None for m in xml(score).findall("part[@id='P5']/measure")
    )
    assert any(f["kind"] == "layout" for f in score["flags"])


def test_anonymous_oversize_box_needs_a_section_bracket_inside_the_opening():
    opening = page([system([None] * 3, "GCF", "a")], groups={0: [("bracket", [0, 1, 2])]})
    large = page(
        [system([None] * 6, "GCFGCF", "b")],
        k=1,
        groups={0: [("bracket", [0, 1, 2]), ("bracket", [3, 4, 5])]},
    )
    score = build_score([opening, large])
    assert len(score["parts"]) == 6 and len(score["bars"]) == 6
    assert any("repeat the clefs" in f["detail"] for f in score["flags"])
