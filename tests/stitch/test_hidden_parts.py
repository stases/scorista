"""Assignment and written-to-sounding pitch, including a disappearing instrument section."""

import itertools
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from scorista.export import musicxml
from scorista.stitch import build_score, parts
from scorista.stitch.instruments import LABEL_MODEL, LABEL_VERSION, instrument

sys.path.insert(0, str(Path(__file__).parent))
from mini import key, page  # noqa: E402
from test_parts import other, played, staff  # noqa: E402


@pytest.mark.parametrize(
    ("name", "identity"),
    [
        ("Fl.", ("flute", None, None)),
        ("Ob. à 2", ("oboe", (1, 2), None)),
        ("Cl. (B)", ("clarinet", None, "bb")),
        ("Cor.", ("horn", None, None)),
        ("Vl. I", ("violin", 1, None)),
        ("Vc. e Cb.", ("cello+bass", None, None)),
        ("Klarinette in A 2", ("clarinet", 2, "a")),
        ("Corni a 2", ("horn", (1, 2), None)),
        ("Contrebasson", ("contrabassoon", None, None)),
    ],
)
def test_printed_identity(name, identity):
    assert instrument(name) == identity


def test_key_signature_identifies_one_of_two_treble_staves():
    opening = [staff("GGF", i, "a", first=True) for i in range(3)]
    short = [staff("GGF", i, "b") for i in (1, 2)]
    for st in (opening[1], short[0]):
        st["cells"][0]["signs"] = [s for s in st["cells"][0]["signs"] if s["kind"] != "key"] + [
            key(-2)
        ]
    score = build_score([other([opening, short])])
    assert played(score)["P1"][3:] == ["-"] * 3
    assert played(score)["P2"][3:] == played(score)["P2"][:3]


@pytest.mark.parametrize("kind", ["bracket", "brace"])
def test_family_group_identifies_unnamed_rows(kind):
    opening = [staff("GGGG", i, "a", first=True) for i in range(4)]
    short = [staff("GGGG", i, "b") for i in (2, 3)]
    data = page(
        [opening, short], widths={1: 170}, groups={0: [(kind, [2, 3])], 1: [(kind, [0, 1])]}
    )
    score = build_score([data])
    assert played(score)["P1"][3:] == ["-"] * 3
    assert played(score)["P3"][3:] == played(score)["P3"][:3]


def test_two_paths_match_exhaustive_enumeration():
    weights = [[0, 2, 2, 3, 1], [1, 1, 1, 0, 1], [2, 1, 3, 2, 4]]
    for paired, template in [(set(), set()), ({0}, {1, 2})]:
        matches = [
            (sum(weights[i][j] for i, j in enumerate(path)), path)
            for path in itertools.combinations(range(5), 3)
            if not paired or (path[0] in template and path[1] == path[0] + 1)
        ]
        assert (
            parts.align(3, 5, lambda i, j: weights[i][j], paired, template)
            == sorted(matches, key=lambda r: (-r[0], r[1]))[:2]
        )


def test_order_alone_places_an_unlabelled_row_between_anchors():
    names = ("Oboe", "Violin I", "Violin II", "Viola", "Cello")
    opening = [staff("GGGGG", i, "a", first=True, name=name) for i, name in enumerate(names)]
    short = [staff("GGGGG", i, "b", name=n) for i, n in ((1, "Vl. I"), (2, None), (3, "Viola"))]
    score = build_score([other([opening, short])])
    assert played(score)["P3"][3:] == played(score)["P3"][:3]
    assert not any(f["kind"] == "parts" for f in score["flags"])


def test_close_match_keeps_the_higher_row_and_flags_it():
    # A missing clef gives no reliable natural key. The lower candidate's explicit
    # matching key is one point ahead. The conservative higher assignment is flagged.
    opening = [staff("GG", i, "a", first=True) for i in range(2)]
    opening[0]["cells"][0]["signs"] = []
    short = [staff("GG", 1, "b")]
    short[0]["cells"][0]["signs"] = [key(0)]
    score = build_score([other([opening, short])])
    assert played(score)["P2"][3:] == ["-"] * 3
    assert any("close scores" in f["detail"] for f in score["flags"] if f["kind"] == "parts")


def test_printed_order_can_restart_twice_in_an_oversize_box():
    names = ("Flute", "Oboe", "Viola", "Cello")
    a = [staff("GGCF", i, "a", first=True, name=n) for i, n in enumerate(names)]
    b = [staff("GGCF", i, str(k), name=names[i]) for k in range(3) for i in (0, 3)]
    docs = [page([a]), page([b], k=1)]
    for _, _, text in docs:
        text["producer"] = {"name": LABEL_MODEL, "version": LABEL_VERSION}
    score = build_score(docs)
    assert len(score["parts"]) == 4 and len(score["bars"]) == 12
    assert played(score)["P4"][3:] == played(score)["P4"][:3] * 3


@pytest.mark.parametrize(
    ("name", "clef", "printed_octave", "expected"),
    [
        ("Piccolo", "G", 0, 1),
        ("Double Bass", "F", 0, -1),
        ("Controfagotto", "F", 0, -1),
        ("Contrabass", "F", -1, None),
        ("Contrabassoon", "F", -1, None),
        ("Piccolo", "G", 1, None),
        ("Vc. e Cb.", "F", 0, None),
    ],
)
def test_octave_is_applied_once(name, clef, printed_octave, expected):
    a = staff(clef, 0, "a", first=True, name=name)
    signs = a["cells"][0]["signs"]
    signs[0] = dict(signs[0], value=dict(signs[0]["value"], octave=printed_octave))
    root = ET.fromstring(musicxml(build_score([page([[a]])])))
    tr = root.find(".//transpose")
    if expected is None:
        assert tr is None
    else:
        assert tr.findtext("octave-change") == str(expected)
        assert tr.findtext("chromatic") == "0"


@pytest.mark.parametrize(
    ("name", "concert", "written", "interval"),
    [
        ("F Horn", -1, 0, (-4, -7)),
        ("E Horn", 4, 0, (-5, -8)),
        ("E Trumpet", 4, 0, (2, 4)),
        ("B♭ Trumpet", 0, 2, (-1, -2)),
        ("E Horn", 1, 0, None),
        ("C Horn", 0, 0, None),
    ],
)
def test_keyed_brass_needs_corroborating_signatures(name, concert, written, interval):
    staves = [
        staff("GGG", i, "a", first=True, name=n) for i, n in enumerate((name, "Flute", "Violin"))
    ]
    for st, ks in zip(staves, (written, concert, concert), strict=True):
        st["cells"][0]["signs"][-2] = key(ks)
    root = ET.fromstring(musicxml(build_score([page([staves])])))
    tr = root.find(".//transpose")
    if interval is None:
        assert tr is None
    else:
        assert (int(tr.findtext("diatonic")), int(tr.findtext("chromatic"))) == interval


def test_unlinked_pitched_events_keep_the_opening_key_at_zero():
    from edits import files

    f = files()
    score = build_score([(f["layout"], f["events"], f["text"], f["symbols"])])
    changes = [
        c
        for m in score["measures"]
        if m["part"] == "P1" and m["bar"] == 0
        for c in m["changes"]
        if c["kind"] == "key"
    ]
    assert [(c["onset"], c["value"]["fifths"]) for c in changes] == [("0", 1)]


def test_parenthesized_b_label_uses_the_printed_pitch_glyph():
    from PIL import Image, ImageDraw

    from scorista.infer.part_names import accept

    crop = Image.new("L", (110, 26), 255)
    ink = ImageDraw.Draw(crop)
    for left, right in [(4, 9), (12, 14), (46, 48), (51, 60), (73, 75)]:
        ink.rectangle((left, 4, right, 20), fill=0)
    st = {"staff_space": 12, "lines": [[(115, 12)]] * 5}
    assert accept("Cl. (B)", 1.0, (0, 0, 110, 24), st, {}, crop)
    # A separate accidental inside the parentheses prevents acceptance.
    ink.rectangle((65, 8, 67, 19), fill=0)
    assert not accept("Cl. (B)", 1.0, (0, 0, 110, 24), st, {}, crop)


def test_printed_names_outweigh_a_contradictory_bracket():
    names = ("Flute", "Oboe", "Violin", "Viola")
    full = [staff("GGGG", i, "a", name=n, first=True) for i, n in enumerate(names)]
    short = [staff("GGGG", i, "b", name=n) for i, n in enumerate(("Fl.", "Ob."))]
    doc = page(
        [full, short], widths={1: 170}, groups={0: [("bracket", [2, 3])], 1: [("bracket", [0, 1])]}
    )
    score = build_score([doc])
    assert played(score)["P1"][3:] == played(score)["P1"][:3]
    assert played(score)["P2"][3:] == played(score)["P2"][:3]


def test_three_ordered_ocr_names_support_a_once_printed_reduction():
    names = ("Flute", "Oboe", "Horn", "Violin", "Cello")
    full = [staff("GGGGF", i, "a", name=n, first=True) for i, n in enumerate(names)]
    short = [staff("GGGGF", i, "b", name=n) for i, n in ((1, "Ob."), (2, "Cor."), (4, "Vc."))]
    docs = [page([full]), page([short], k=1)]
    for _, _, text in docs:
        text["producer"] = {"name": LABEL_MODEL, "version": LABEL_VERSION}
    score = build_score(docs)
    assert played(score)["P2"][3:] == played(score)["P2"][:3]
    assert played(score)["P1"][3:] == ["-"] * 3


def test_a_named_viola_cannot_be_forced_onto_the_piano_by_a_false_brace():
    names = ("Viola", "Cello", "Piano", None)
    full = [staff("CFGF", i, "a", name=n, first=True) for i, n in enumerate(names)]
    short = [staff("CFGF", 0, "b", name="Viola"), staff("CFGF", 1, "b")]
    doc = page(
        [full, short], widths={1: 170}, groups={0: [("brace", [2, 3])], 1: [("brace", [0, 1])]}
    )
    score = build_score([doc])
    assert played(score)["P1"][3:] == played(score)["P1"][:3]
    assert any("conflicts with its brace" in f["detail"] for f in score["flags"])


def test_key_in_parentheses_identifies_the_correct_clarinet():
    names = ("Clarinet in A", "B♭ Clarinet", "Viola")
    full = [staff("GGC", i, "a", name=n, first=True) for i, n in enumerate(names)]
    short = [staff("GGC", 1, "b", name="Cl. (B)"), staff("GGC", 2, "b", name="Va.")]
    score = build_score([other([full, short])])
    assert played(score)["P1"][3:] == ["-"] * 3
    assert played(score)["P2"][3:] == played(score)["P2"][:3]


def test_a_full_system_after_a_modulation_updates_the_keys():
    # Flute, B-flat clarinet, violin, cello; no names. The concert key moves from 0 to 2
    # sharps; the clarinet's written key from 2 to 4. A full system in between shows it.
    def system(tag, rows, keys):
        out = [staff("GGGF", i, tag, first=True) for i in rows]
        for st, k in zip(out, keys, strict=True):
            st["cells"][0]["signs"][1] = key(k)
        return out

    systems = [
        system("a", range(4), (0, 2, 0, 0)),
        system("b", (0, 2, 3), (0, 0, 0)),
        system("c", range(4), (2, 4, 2, 2)),
        system("d", (0, 2, 3), (2, 2, 2)),
    ]
    score = build_score([other(systems)])
    rests = ["-"] * 3
    assert played(score)["P2"][3:6] == rests and played(score)["P2"][9:] == rests
    assert "-" not in played(score)["P3"]
    assert not any(f["kind"] == "parts" for f in score["flags"])


def test_an_anonymous_larger_box_cannot_lend_its_key_to_the_opening():
    opening = [staff("GF", i, "a", first=True) for i in range(2)]
    opening[0]["cells"][0]["signs"][1] = key(2)
    larger = [staff("GGF", i, "b", first=True) for i in range(3)]
    larger[1]["cells"][0]["signs"][1] = key(2)
    score = build_score([other([opening, larger])])
    assert played(score)["P2"][:3] == ["-"] * 3
    assert any("first system" in f["detail"] for f in score["flags"] if f["kind"] == "parts")


def test_without_names_keys_and_the_string_bracket_place_a_reduction():
    # No name reader: B-flat clarinet (2 sharps), horn, two violins, viola, cello.
    # The horn rests; the clarinet's key and the strings' bracket place the five staves.
    def system(tag, rows):
        out = [staff("GGGGCF", i, tag, first=True) for i in rows]
        if rows[0] == 0:
            out[0]["cells"][0]["signs"][1] = key(2)
        return out

    data = page(
        [system("a", range(6)), system("b", (0, 2, 3, 4, 5))],
        widths={1: 170},
        groups={0: [("bracket", [2, 3, 4, 5])], 1: [("bracket", [1, 2, 3, 4])]},
    )
    score = build_score([data])
    assert [p["name"] for p in score["parts"]] == [None] * 6
    assert played(score)["P2"][3:] == ["-"] * 3
    assert all("-" not in played(score)[p] for p in ("P1", "P3", "P4", "P5", "P6"))
    assert not any(f["kind"] == "parts" for f in score["flags"])


def test_an_opening_with_a_resting_part_is_placed_and_flagged():
    names = ("Flute", "Oboe", "Viola", "Cello")
    opening = [staff("GGCF", i, "a", first=True, name=names[i]) for i in (1, 2, 3)]
    full = [staff("GGCF", i, "b", first=True, name=names[i]) for i in range(4)]
    score = build_score([page([opening]), page([full], k=1)])
    assert played(score)["P1"][:3] == ["-"] * 3
    assert "-" not in played(score)["P2"]
    assert any("first system" in f["detail"] for f in score["flags"] if f["kind"] == "parts")


def test_a_braced_harp_inside_the_orchestra_stays_one_part():
    # Flute, harp (treble and bass staff under a brace), cello; the flute rests later.
    opening = [staff("GGFF", i, "a", first=True) for i in range(4)]
    short = [staff("GGFF", i, "b", first=True) for i in (1, 2, 3)]
    data = page(
        [opening, short],
        widths={1: 170},
        groups={0: [("brace", [1, 2])], 1: [("brace", [0, 1])]},
    )
    score = build_score([data])
    assert [p.get("staves", 1) for p in score["parts"]] == [1, 2, 1]
    assert played(score)["P1"][3:] == ["-"] * 3
    assert "-" not in played(score)["P2"]
