"""The bundle exporter and validator (format version 0, docs/bundle-format.md)."""

import json
import os
import shutil
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from scorista.generator import svglabels
from scorista.viewer import bundle

DATA = Path(__file__).parents[1] / "data"


# ---- small scores written by the tests

MUSICXML = """<?xml version="1.0" encoding="{encoding}"?>
<score-partwise version="3.1">
  <work><work-title>{title}</work-title></work>
  <identification><creator type="composer">{composer}</creator></identification>
  <part-list>{part_list}</part-list>
  {parts}
</score-partwise>
"""
ATTRIBUTES = (
    "<attributes><divisions>1</divisions><key><fifths>0</fifths></key>"
    "<time><beats>4</beats><beat-type>4</beat-type></time>{staves}{clefs}</attributes>"
)
NOTE = (
    "<note{hidden}><pitch><step>{step}</step><octave>{octave}</octave></pitch>"
    "<duration>1</duration><type>quarter</type>{staff}</note>"
)


def notes(*pitches, staff=None):
    """Quarter notes; a pitch ending in "*" is not printed (MusicXML print-object="no")."""
    return "".join(
        NOTE.format(
            hidden=' print-object="no"' if p.endswith("*") else "",
            step=p[0],
            octave=p[1],
            staff=f"<staff>{staff}</staff>" if staff else "",
        )
        for p in pitches
    )


def duo_xml(violin=("E4", "B4", "F5", "A5"), composer="Nobody", encoding="UTF-8"):
    """Violin (treble clef) and viola (alto clef), one bar each."""
    parts = "".join(
        f'<part id="P{i}"><measure number="1">'
        + ATTRIBUTES.format(staves="", clefs=f"<clef><sign>{sign}</sign><line>{line}</line></clef>")
        + body
        + "</measure></part>"
        for i, sign, line, body in (
            (1, "G", 2, notes(*violin)),
            (2, "C", 3, notes("C4", "F3", "G4", "B3")),
        )
    )
    part_list = (
        '<score-part id="P1"><part-name>Violin</part-name></score-part>'
        '<score-part id="P2"><part-name>Viola</part-name></score-part>'
    )
    return MUSICXML.format(
        encoding=encoding,
        title="Position test",
        composer=composer,
        part_list=part_list,
        parts=parts,
    )


def piano_xml():
    """One part named Piano on two staves."""
    clefs = (
        '<clef number="1"><sign>G</sign><line>2</line></clef>'
        '<clef number="2"><sign>F</sign><line>4</line></clef>'
    )
    body = (
        ATTRIBUTES.format(staves="<staves>2</staves>", clefs=clefs)
        + notes("C5", "D5", "E5", "F5", staff=1)
        + "<backup><duration>4</duration></backup>"
        + notes("C3", "D3", "E3", "F3", staff=2)
    )
    return MUSICXML.format(
        encoding="UTF-8",
        title="Piano test",
        composer="Nobody",
        part_list='<score-part id="P1"><part-name>Piano</part-name></score-part>',
        parts=f'<part id="P1"><measure number="1">{body}</measure></part>',
    )


def write_mxl(path: Path, xml: str) -> Path:
    """A compressed MusicXML file whose container names a root file in a subfolder."""
    container = (
        '<?xml version="1.0" encoding="UTF-8"?><container><rootfiles>'
        '<rootfile full-path="score/duo.xml"/></rootfiles></container>'
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", container)
        z.writestr("score/duo.xml", xml)
    return path


def mei(staff_defs, measures, head="<titleStmt><title>T</title></titleStmt>"):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">
  <meiHead><fileDesc>{head}<pubStmt/></fileDesc></meiHead>
  <music><body><mdiv><score>
    <scoreDef meter.count="4" meter.unit="4"><staffGrp>{staff_defs}</staffGrp></scoreDef>
    <section>{measures}</section>
  </score></mdiv></body></music>
</mei>
"""


TREBLE = '<staffDef n="1" lines="5" clef.shape="G" clef.line="2"/>'
ONE_LINE = '<staffDef n="{n}" lines="1" clef.shape="perc"/>'
THREE_LINES = '<staffDef n="2" lines="3" clef.shape="G" clef.line="2"/>'


def bar(staff1, staff2=None, n=' n="1"', extra=""):
    staves = f'<staff n="1"><layer n="1">{staff1}</layer></staff>'
    if staff2 is not None:
        staves += f'<staff n="2"><layer n="1">{staff2}</layer></staff>'
    return f"<measure{n}>{staves}{extra}</measure>"


B4_BAR = '<note pname="b" oct="4" dur="1"/>'


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def page(b: Path, n: int = 1):
    return read(b / f"pages/{n:04d}.json")


def heads(labels, cell=None):
    return [
        s
        for s in labels["symbols"]
        if s["cls"] == "notehead" and (cell is None or s["cell"] == cell)
    ]


@pytest.fixture(scope="module")
def stress_bundle(tmp_path_factory):
    return bundle.write_bundle(DATA / "stress.mei", tmp_path_factory.mktemp("b") / "stress")


@pytest.fixture(scope="module")
def duo_bundle(tmp_path_factory):
    d = tmp_path_factory.mktemp("duo")
    return bundle.write_bundle(write_mxl(d / "duo.mxl", duo_xml()), d / "bundle")


# ---- export


def test_mei_export(stress_bundle):
    assert bundle.validate_bundle(stress_bundle) == []
    meta = read(stress_bundle / "bundle.json")
    assert meta["kind"] == "ground-truth"
    assert meta["title"] == "Label spike stress test"
    assert len(meta["pages"]) == meta["page_count_total"] == 1
    image = Image.open(stress_bundle / meta["pages"][0]["image"])
    assert image.mode == "L"
    assert image.size == (meta["pages"][0]["width"], meta["pages"][0]["height"])


def test_mei_positions_agree(stress_bundle):
    # The stress score holds ledger lines, a mid-bar tenor clef, a G8vb clef, an 8va line
    # and cross-staff notes; measured and pitch-derived positions must agree on all of them.
    labels = page(stress_bundle)
    hs = heads(labels)
    assert len(hs) == 36  # research/13 counts 36 noteheads on this page
    assert all(s["position"] is not None for s in hs)
    assert [s["position"] for s in hs] == [s["position_from_pitch"] for s in hs]
    assert {s["cell"] for s in hs} <= {c["id"] for c in labels["cells"]}


def test_boxes_sit_on_ink(stress_bundle):
    # Every symbol box holds ink in the page image, and the ink of a notehead fills
    # most of its box.
    labels = page(stress_bundle)
    image = Image.open(stress_bundle / "pages/0001.png")
    for s in labels["symbols"]:
        x0, y0, x1, y1 = (round(v) for v in s["box"])
        crop = image.crop((x0, y0, max(x1, x0 + 1), max(y1, y0 + 1)))
        assert crop.getextrema()[0] < 128, s
        if s["cls"] == "notehead":
            dark = sum(crop.histogram()[:128])
            assert dark > 0.4 * crop.width * crop.height, s


def test_export_is_byte_identical_when_repeated(stress_bundle, tmp_path):
    again = bundle.write_bundle(DATA / "stress.mei", tmp_path / "again")
    files = sorted(p.relative_to(again) for p in again.rglob("*") if p.is_file())
    assert files == sorted(
        p.relative_to(stress_bundle) for p in stress_bundle.rglob("*") if p.is_file()
    )
    for f in files:
        assert (again / f).read_bytes() == (stress_bundle / f).read_bytes(), f


def test_mxl_export(duo_bundle):
    assert bundle.validate_bundle(duo_bundle) == []
    meta = read(duo_bundle / "bundle.json")
    assert meta["title"] == "Nobody, Position test"
    assert meta["source"] == "duo.mxl"
    labels = page(duo_bundle)
    assert [(c["part"], c["part_name"], c["bar"]) for c in labels["cells"]] == [
        (1, "Violin", "1"),
        (2, "Viola", "1"),
    ]


def test_positions_by_hand(duo_bundle):
    # Staff position: 0 on the middle line, +1 per line or space step upwards.
    # Treble clef: the middle line is B4, so E4 (bottom line) is -4, B4 is 0, F5 (top line)
    # is +4, and A5 sits on the first ledger line above the staff, +6.
    # Alto clef: the middle line is C4, so C4 is 0, F3 (bottom line) is -4, G4 (top line)
    # is +4, and B3 (the space just below the middle line) is -1.
    labels = page(duo_bundle)
    expected = {"Violin": [-4, 0, 4, 6], "Viola": [0, -4, 4, -1]}
    for cell in labels["cells"]:
        hs = sorted(heads(labels, cell["id"]), key=lambda s: s["box"][0])
        assert [s["position"] for s in hs] == expected[cell["part_name"]]
        assert [s["position_from_pitch"] for s in hs] == expected[cell["part_name"]]
        # and the measured position agrees with the notehead's height against line_ys
        for s, pos in zip(hs, expected[cell["part_name"]], strict=True):
            centre = (s["box"][1] + s["box"][3]) / 2
            middle, space = cell["line_ys"][2], (cell["line_ys"][4] - cell["line_ys"][0]) / 4
            assert abs((middle - centre) / (space / 2) - pos) < 0.25


def test_invisible_notes_are_left_out(tmp_path):
    # A note the score marks invisible leaves no ink: neither its notehead nor its stem
    # may appear in the bundle.
    xml = duo_xml(violin=("E4", "B4", "F5", "A5*"))
    b = bundle.write_bundle(write_mxl(tmp_path / "h.mxl", xml), tmp_path / "b")
    labels = page(b)
    in_violin = [s["cls"] for s in labels["symbols"] if s["cell"] == labels["cells"][0]["id"]]
    assert in_violin.count("notehead") == in_violin.count("stem") == 3


def test_edge_cases_score(tmp_path):
    # The generator's edge cases: cross-staff notes at a clef change, a long slur, hidden
    # notes under a visible beam.
    b = bundle.write_bundle(DATA / "edge_cases.mei", tmp_path / "b")
    labels = page(b)
    hs = heads(labels)
    assert [s["position"] for s in hs] == [s["position_from_pitch"] for s in hs]
    assert {"h1-head", "h5-head"}.isdisjoint(s["id"] for s in hs)
    assert "vb" in {s["id"] for s in labels["symbols"] if s["cls"] == "beam"}


def test_slur_over_several_systems(tmp_path):
    # 32 bars on one staff lay out as several systems on one page; one slur runs over all.
    def eighths(first="", last=""):
        pitches = [f'<note pname="{p}" oct="5" dur="8"/>' for p in "cdefgabc"]
        pitches[0] = pitches[0].replace("<note", f"<note{first}")
        pitches[-1] = pitches[-1].replace("<note", f"<note{last}")
        return "".join(pitches)

    slur = '<slur xml:id="sl" staff="1" startid="#first" endid="#last"/>'
    bars = bar(eighths(first=' xml:id="first"'), extra=slur)
    bars += "".join(bar(eighths(), n=f' n="{i}"') for i in range(2, 32))
    bars += bar(eighths(last=' xml:id="last"'), n=' n="32"')
    b = bundle.write_bundle(write(tmp_path / "s.mei", mei(TREBLE, bars)), tmp_path / "b")
    labels = page(b)
    slurs = [s["id"] for s in labels["symbols"] if s["cls"] == "slur"]
    assert len(labels["systems"]) >= 3
    assert slurs[:3] == ["sl", "sl-cont", "sl-cont-2"]
    assert len(slurs) == len(set(slurs)) == len(labels["systems"])


def test_derived_id_colliding_with_score_id(tmp_path):
    # The notehead of note n1 would be "n1-head", which the score already uses for a rest.
    bars = bar('<note xml:id="n1" pname="b" oct="4" dur="2"/><rest xml:id="n1-head" dur="2"/>')
    b = bundle.write_bundle(write(tmp_path / "c.mei", mei(TREBLE, bars)), tmp_path / "b")
    labels = page(b)
    by_cls = {s["cls"]: s["id"] for s in labels["symbols"]}
    assert by_cls["rest"] == "n1-head"
    assert by_cls["notehead"] == "n1-head-2"


def test_ids_unique_within_page(stress_bundle, duo_bundle):
    for b in (stress_bundle, duo_bundle):
        labels = page(b)
        ids = [c["id"] for c in labels["cells"]] + [s["id"] for s in labels["symbols"]]
        assert len(ids) == len(set(ids))


def test_staff_without_five_lines(tmp_path):
    # Staff 2 has three lines: its symbols have no cell and no measured position, but the
    # pitch position (B4 in treble clef: 0) is still computed. A cross-staff note from the
    # five-line staff onto a one-line staff must not crash.
    staves = TREBLE + THREE_LINES
    bars = bar(B4_BAR, B4_BAR)
    b = bundle.write_bundle(write(tmp_path / "t.mei", mei(staves, bars)), tmp_path / "b")
    labels = page(b)
    assert len(labels["cells"]) == 1
    (on_five,) = heads(labels, labels["cells"][0]["id"])
    (on_three,) = heads(labels, None)[1:]
    assert (on_five["position"], on_five["position_from_pitch"]) == (0, 0)
    assert (on_three["cell"], on_three["position"], on_three["position_from_pitch"]) == (
        None,
        None,
        0,
    )

    staves = TREBLE + ONE_LINE.format(n=2)
    cross = '<note pname="b" oct="4" dur="2"/><note pname="c" oct="5" dur="2" staff="2"/>'
    bars = bar(cross, "<mRest/>")
    b = bundle.write_bundle(write(tmp_path / "x.mei", mei(staves, bars)), tmp_path / "c")
    assert bundle.validate_bundle(b) == []
    assert [s["position"] for s in heads(page(b))] == [0, None]


def test_page_without_five_line_staff_is_refused(tmp_path):
    score = write(
        tmp_path / "p.mei", mei(ONE_LINE.format(n=1), bar('<note pname="b" oct="4" dur="1"/>'))
    )
    with pytest.raises(ValueError, match="no five-line staff"):
        bundle.write_bundle(score, tmp_path / "b")
    assert not (tmp_path / "b").exists()


def test_unnumbered_bar(tmp_path):
    b = bundle.write_bundle(
        write(tmp_path / "u.mei", mei(TREBLE, bar(B4_BAR, n=""))), tmp_path / "b"
    )
    assert [c["bar"] for c in page(b)["cells"]] == [""]


def test_mei_composer_element(tmp_path):
    head = "<titleStmt><title>Song</title><composer>Anna Example</composer></titleStmt>"
    b = bundle.write_bundle(
        write(tmp_path / "m.mei", mei(TREBLE, bar(B4_BAR), head)), tmp_path / "b"
    )
    assert read(b / "bundle.json")["title"] == "Anna Example, Song"


def test_part_on_two_staves_named_by_its_group(tmp_path):
    b = bundle.write_bundle(write(tmp_path / "p.musicxml", piano_xml()), tmp_path / "b")
    assert [(c["part"], c["part_name"]) for c in page(b)["cells"]] == [(1, "Piano"), (2, "Piano")]


def test_non_ascii_text_survives(tmp_path):
    xml = duo_xml(composer="René Ça")
    b = bundle.write_bundle(write(tmp_path / "r.musicxml", xml), tmp_path / "b")
    assert read(b / "bundle.json")["title"] == "René Ça, Position test"
    assert "René".encode() in (b / "bundle.json").read_bytes()


def test_score_not_in_utf8_is_refused(tmp_path):
    score = tmp_path / "l.musicxml"
    score.write_bytes(duo_xml(composer="René", encoding="ISO-8859-1").encode("latin-1"))
    with pytest.raises(ValueError, match="not UTF-8"):
        bundle.write_bundle(score, tmp_path / "b")


def test_unknown_font_is_refused(tmp_path):
    with pytest.raises(ValueError, match="unknown music font 'NoSuchFont'"):
        bundle.write_bundle(DATA / "stress.mei", tmp_path / "b", font="NoSuchFont")
    assert bundle.main([str(DATA / "stress.mei"), "--out", str(tmp_path / "c"), "--font", "x"]) == 1


def test_unlabelled_ink_is_refused(tmp_path, monkeypatch):
    parse = svglabels.parse_page

    def with_unlabelled(svg, zoom):
        p = parse(svg, zoom)
        p.unlabelled.append(("g", "path", [0, 0, 1, 1]))
        return p

    monkeypatch.setattr(svglabels, "parse_page", with_unlabelled)
    with pytest.raises(ValueError, match="left 1 drawn primitives without a label"):
        bundle.write_bundle(DATA / "stress.mei", tmp_path / "b")
    assert list(tmp_path.iterdir()) == []


# ---- page selection


def test_select_pages():
    assert bundle.select_pages(None, 3) == [1, 2, 3]
    assert bundle.select_pages([3, 1], 3) == [1, 3]
    assert bundle.select_pages(range(2, 4), 3) == [2, 3]
    for bad in ([], [0], [4], [1, 1], [True], ["1"], range(1, 10**15), range(0, 2)):
        with pytest.raises(ValueError):
            bundle.select_pages(bad, 3)


def test_parse_pages():
    assert bundle.parse_pages("2") == range(2, 3)
    assert bundle.parse_pages("1-3") == range(1, 4)
    for bad in ("0", "3-1", "a", "1-", "-2", "1-2-3", " 1"):
        with pytest.raises(ValueError):
            bundle.parse_pages(bad)


def test_pages_beyond_the_score(tmp_path):
    with pytest.raises(ValueError, match="not within 1-1"):
        bundle.write_bundle(DATA / "stress.mei", tmp_path / "b", pages=[0])
    assert (
        bundle.main([str(DATA / "stress.mei"), "--out", str(tmp_path / "b"), "--pages", "2"]) == 1
    )
    assert not (tmp_path / "b").exists()


# ---- output folder


def test_refuses_non_empty_output(tmp_path):
    (tmp_path / "old.txt").write_text("x")
    with pytest.raises(FileExistsError):
        bundle.write_bundle(DATA / "stress.mei", tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["old.txt"]


def test_writes_into_existing_empty_folder(tmp_path):
    (tmp_path / "b").mkdir()
    assert bundle.validate_bundle(bundle.write_bundle(DATA / "stress.mei", tmp_path / "b")) == []


def test_failure_leaves_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(bundle, "validate_bundle", lambda path: ["something is wrong"])
    with pytest.raises(bundle.BundleError, match="something is wrong"):
        bundle.write_bundle(DATA / "stress.mei", tmp_path / "b")
    assert list(tmp_path.iterdir()) == []


def test_destination_filled_during_export(tmp_path, monkeypatch):
    export = bundle.export_page

    def export_and_fill(*args):
        (tmp_path / "b").mkdir(exist_ok=True)
        (tmp_path / "b" / "other.txt").write_text("x")
        return export(*args)

    monkeypatch.setattr(bundle, "export_page", export_and_fill)
    with pytest.raises(FileExistsError, match="during the export"):
        bundle.write_bundle(DATA / "stress.mei", tmp_path / "b")
    assert [p.name for p in tmp_path.iterdir()] == ["b"]
    assert [p.name for p in (tmp_path / "b").iterdir()] == ["other.txt"]


# ---- validator


def _set(key, value):
    def f(b):
        meta = read(b / "bundle.json")
        meta[key] = value
        write(b / "bundle.json", json.dumps(meta))

    return f


def _entry(key, value):
    def f(b):
        meta = read(b / "bundle.json")
        meta["pages"][0][key] = value
        write(b / "bundle.json", json.dumps(meta))

    return f


def _page(change):
    def f(b):
        labels = page(b)
        change(labels)
        write(b / "pages/0001.json", json.dumps(labels))

    return f


def _first(cls):
    return lambda labels: next(s for s in labels["symbols"] if s["cls"] == cls)


def _truncate(b):
    data = (b / "pages/0001.png").read_bytes()
    (b / "pages/0001.png").write_bytes(data[:26])


def _symlink_outside(b):
    outside = b.parent / "outside.json"
    shutil.copy(b / "pages/0001.json", outside)
    (b / "pages/0001.json").unlink()
    os.symlink(outside, b / "pages/0001.json")


def _second_entry_same_file(b):
    meta = read(b / "bundle.json")
    meta["pages"].append({**meta["pages"][0], "image": "pages/./0001.png"})
    meta["page_count_total"] = 2
    write(b / "bundle.json", json.dumps(meta))


STEM = _first("stem")
CELL0 = lambda p: p["cells"][0]  # noqa: E731

# Each breakage: (what it does to a copy of the valid bundle, text expected in a problem).
BREAKAGES = {
    "wrong version": (_set("version", 2), "version is 2"),
    "version 1 keys missing": (
        _set("version", 1),
        "missing keys ['layers', 'models', 'truth_covers']",
    ),
    "version as bool": (_set("version", False), "version is False"),
    "unknown kind": (_set("kind", "guess"), "kind 'guess'"),
    "kind as list": (_set("kind", ["ground-truth"]), "kind ['ground-truth']"),
    "too few total pages": (_set("page_count_total", 0), "page_count_total"),
    "missing key": (
        lambda b: write(
            b / "bundle.json",
            json.dumps({k: v for k, v in read(b / "bundle.json").items() if k != "title"}),
        ),
        "missing keys ['title']",
    ),
    "manifest not utf-8": (
        lambda b: (b / "bundle.json").write_bytes('{"title": "René"}'.encode("latin-1")),
        "UnicodeDecodeError",
    ),
    "missing image": (lambda b: (b / "pages/0001.png").unlink(), "is not a file inside"),
    "path outside": (_entry("labels", "../x.json"), "without '..'"),
    "absolute path": (_entry("labels", "/etc/hostname"), "without '..'"),
    "labels path as list": (_entry("labels", ["pages/0001.json"]), "is not a relative"),
    "symlink leaving the bundle": (_symlink_outside, "is not a file inside"),
    "same file twice": (_second_entry_same_file, "pages/0001.png is used twice"),
    "rgb image": (
        lambda b: Image.open(b / "pages/0001.png").convert("RGB").save(b / "pages/0001.png"),
        "not 8-bit greyscale",
    ),
    "truncated image": (_truncate, "not a readable PNG"),
    "image size": (
        lambda b: Image.new("L", (10, 10)).save(b / "pages/0001.png"),
        "image is 10x10",
    ),
    "not json": (lambda b: write(b / "pages/0001.json", "{"), "pages/0001.json: JSONDecodeError"),
    "labels width true": (
        lambda b: (_entry("width", 1)(b), _page(lambda p: p.__setitem__("width", True))(b)),
        "width and height are not the integers",
    ),
    "size mismatch": (_page(lambda p: p.__setitem__("width", 10)), "width and height are not"),
    "box outside page": (_page(lambda p: STEM(p)["box"].__setitem__(2, 99999.0)), "not inside the"),
    "box as string": (_page(lambda p: STEM(p).__setitem__("box", "0 0 1 1")), "box is not four"),
    "dangling cell": (_page(lambda p: STEM(p).__setitem__("cell", "nowhere")), "'nowhere' is not"),
    "cell as list": (_page(lambda p: STEM(p).__setitem__("cell", ["x"])), "['x'] is not a cell"),
    "duplicate id": (
        _page(lambda p: STEM(p).__setitem__("id", p["cells"][0]["id"])),
        "ids not unique",
    ),
    "id as list": (_page(lambda p: CELL0(p).__setitem__("id", ["x"])), "id is not a non-empty"),
    "position on a stem": (_page(lambda p: STEM(p).__setitem__("position", 1)), "set on a 'stem'"),
    "fractional position": (
        _page(lambda p: _first("notehead")(p).__setitem__("position", 0.5)),
        "neither an integer nor null",
    ),
    "bar as number": (_page(lambda p: CELL0(p).__setitem__("bar", 1)), "bar is not a string"),
    "four staff lines": (_page(lambda p: CELL0(p)["line_ys"].pop()), "is not five numbers"),
    "equal staff lines": (
        _page(lambda p: CELL0(p)["line_ys"].__setitem__(1, CELL0(p)["line_ys"][0])),
        "not strictly increasing",
    ),
    "box off the lines": (
        _page(lambda p: CELL0(p)["box"].__setitem__(1, CELL0(p)["box"][1] - 1)),
        "box top and bottom are not",
    ),
    "bad system index": (_page(lambda p: CELL0(p).__setitem__("system", 9)), "not an index"),
    "cell outside its system": (
        _page(lambda p: p["systems"][0]["box"].__setitem__(3, p["systems"][0]["box"][1] + 1)),
        "not inside its system's box",
    ),
    "extra key": (
        _page(lambda p: CELL0(p).__setitem__("colour", "red")),
        "unknown keys ['colour']",
    ),
}


@pytest.mark.parametrize("name", BREAKAGES)
def test_validator_finds_breakage(stress_bundle, tmp_path, name):
    broken = tmp_path / "broken"
    shutil.copytree(stress_bundle, broken)
    breakage, expected = BREAKAGES[name]
    breakage(broken)
    problems = bundle.validate_bundle(broken)
    assert any(expected in p for p in problems), problems


def test_validator_accepts_huge_integer(stress_bundle, tmp_path):
    b = tmp_path / "b"
    shutil.copytree(stress_bundle, b)
    _page(lambda p: _first("notehead")(p).__setitem__("position", 10**400))(b)
    assert bundle.validate_bundle(b) == []


@pytest.mark.parametrize(
    "junk",
    [None, [], "x", 1, {"pages": None}, {"cells": [[]], "symbols": [{"id": {}}]}, [[[[]]]]],
)
def test_validator_never_raises(stress_bundle, tmp_path, junk):
    for target in ("bundle.json", "pages/0001.json"):
        b = tmp_path / target.replace("/", "_")
        shutil.copytree(stress_bundle, b)
        write(b / target, json.dumps(junk))
        assert bundle.validate_bundle(b)
    meta = read(stress_bundle / "bundle.json")
    labels = page(stress_bundle)
    for key in labels:
        b = tmp_path / f"labels_{key}"
        shutil.copytree(stress_bundle, b)
        write(b / "pages/0001.json", json.dumps({**labels, key: junk}))
        bundle.validate_bundle(b)
    for key in meta:
        b = tmp_path / f"meta_{key}"
        shutil.copytree(stress_bundle, b)
        write(b / "bundle.json", json.dumps({**meta, key: junk}))
        bundle.validate_bundle(b)


def test_validator_on_missing_folder(tmp_path):
    assert bundle.validate_bundle(tmp_path / "none") == [
        "bundle: bundle.json is not a file inside the bundle"
    ]
