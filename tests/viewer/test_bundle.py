"""The bundle exporter and validator (format version 0, docs/bundle-format.md)."""

import json
import shutil
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from scorista.viewer import bundle

DATA = Path(__file__).parent / "data"

# Two parts, one bar each. Violin (treble clef): E4 B4 F5 A5. Viola (alto clef): C4 F3 G4 B3.
DUO = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <work><work-title>Position test</work-title></work>
  <identification><creator type="composer">Nobody</creator></identification>
  <part-list>
    <score-part id="P1"><part-name>Violin</part-name></score-part>
    <score-part id="P2"><part-name>Viola</part-name></score-part>
  </part-list>
  <part id="P1"><measure number="1">
    <attributes><divisions>1</divisions><key><fifths>0</fifths></key>
      <time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef>
    </attributes>{violin}
  </measure></part>
  <part id="P2"><measure number="1">
    <attributes><divisions>1</divisions><key><fifths>0</fifths></key>
      <time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>C</sign><line>3</line></clef>
    </attributes>{viola}
  </measure></part>
</score-partwise>
"""
NOTE = (
    "<note{}><pitch><step>{}</step><octave>{}</octave></pitch><duration>1</duration>"
    "<type>quarter</type></note>"
)


def notes(*pitches):
    """Quarter notes; a pitch ending in "*" is not printed (MusicXML print-object="no")."""
    return "".join(
        NOTE.format(' print-object="no"' if p.endswith("*") else "", p[0], p[1]) for p in pitches
    )


def write_mxl(path: Path, violin=("E4", "B4", "F5", "A5")) -> Path:
    """A compressed MusicXML file whose container names a root file in a subfolder, next
    to a decoy score that must not be read."""
    xml = DUO.format(violin=notes(*violin), viola=notes("C4", "F3", "G4", "B3"))
    container = (
        '<?xml version="1.0" encoding="UTF-8"?><container><rootfiles>'
        '<rootfile full-path="score/duo.xml"/></rootfiles></container>'
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", container)
        z.writestr("decoy.xml", "not a score")
        z.writestr("score/duo.xml", xml)
    return path


def read(path: Path):
    return json.loads(path.read_text())


def write(path: Path, obj) -> None:
    path.write_text(json.dumps(obj))


@pytest.fixture(scope="module")
def stress_bundle(tmp_path_factory):
    return bundle.write_bundle(DATA / "stress.mei", tmp_path_factory.mktemp("b") / "stress")


@pytest.fixture(scope="module")
def duo_bundle(tmp_path_factory):
    d = tmp_path_factory.mktemp("duo")
    return bundle.write_bundle(write_mxl(d / "duo.mxl"), d / "bundle")


def test_mei_export_is_valid(stress_bundle):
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
    labels = read(stress_bundle / "pages/0001.json")
    heads = [s for s in labels["symbols"] if s["cls"] == "notehead"]
    assert len(heads) == 36  # research/13 counts 36 noteheads on this page
    assert all(s["position"] is not None for s in heads)
    assert [s["position"] for s in heads] == [s["position_from_pitch"] for s in heads]
    assert {s["cell"] for s in heads} <= {c["id"] for c in labels["cells"]}


def test_ids_unique_within_page(stress_bundle, duo_bundle):
    for b in (stress_bundle, duo_bundle):
        labels = read(b / "pages/0001.json")
        ids = [c["id"] for c in labels["cells"]] + [s["id"] for s in labels["symbols"]]
        assert len(ids) == len(set(ids))


def test_export_is_deterministic(stress_bundle, tmp_path):
    again = bundle.write_bundle(DATA / "stress.mei", tmp_path / "again")
    assert read(again / "pages/0001.json") == read(stress_bundle / "pages/0001.json")


def test_mxl_export(duo_bundle):
    assert bundle.validate_bundle(duo_bundle) == []
    meta = read(duo_bundle / "bundle.json")
    assert meta["title"] == "Nobody, Position test"
    assert meta["source"] == "duo.mxl"
    labels = read(duo_bundle / "pages/0001.json")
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
    labels = read(duo_bundle / "pages/0001.json")
    expected = {"Violin": [-4, 0, 4, 6], "Viola": [0, -4, 4, -1]}
    for cell in labels["cells"]:
        heads = sorted(
            (s for s in labels["symbols"] if s["cls"] == "notehead" and s["cell"] == cell["id"]),
            key=lambda s: s["box"][0],
        )
        assert [s["position"] for s in heads] == expected[cell["part_name"]]
        assert [s["position_from_pitch"] for s in heads] == expected[cell["part_name"]]
        # and the measured position agrees with the notehead's height against line_ys
        for s, pos in zip(heads, expected[cell["part_name"]], strict=True):
            centre = (s["box"][1] + s["box"][3]) / 2
            middle, space = cell["line_ys"][2], (cell["line_ys"][4] - cell["line_ys"][0]) / 4
            assert abs((middle - centre) / (space / 2) - pos) < 0.25


def test_invisible_notes_are_left_out(tmp_path):
    # Verovio writes a note the score marks invisible with visibility="hidden": no ink, so
    # neither its notehead nor its stem may appear in the bundle.
    b = bundle.write_bundle(
        write_mxl(tmp_path / "h.mxl", ("E4", "B4", "F5", "A5*")), tmp_path / "b"
    )
    labels = read(b / "pages/0001.json")
    violin = labels["cells"][0]["id"]
    in_violin = [s["cls"] for s in labels["symbols"] if s["cell"] == violin]
    assert in_violin.count("notehead") == in_violin.count("stem") == 3


def test_read_mxl_without_root_file(tmp_path):
    path = tmp_path / "bad.mxl"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", "<container><rootfiles/></container>")
    with pytest.raises(ValueError, match="names no root file"):
        bundle.read_mxl(path)


def test_refuses_non_empty_output(tmp_path):
    (tmp_path / "old.txt").write_text("x")
    with pytest.raises(FileExistsError):
        bundle.write_bundle(DATA / "stress.mei", tmp_path)


def test_parse_pages():
    assert bundle.parse_pages("2") == [2]
    assert bundle.parse_pages("1-3") == [1, 2, 3]
    for bad in ("0", "3-1", "a"):
        with pytest.raises(ValueError):
            bundle.parse_pages(bad)


# Each breakage: (what it does to a copy of the valid bundle, text expected in a problem).
def _set_bundle(key, value):
    def f(b):
        meta = read(b / "bundle.json")
        meta[key] = value
        write(b / "bundle.json", meta)

    return f


def _page(change):
    def f(b):
        labels = read(b / "pages/0001.json")
        change(labels)
        write(b / "pages/0001.json", labels)

    return f


def _symbol(cls):
    def pick(labels):
        return next(s for s in labels["symbols"] if s["cls"] == cls)

    return pick


BREAKAGES = {
    "wrong version": (_set_bundle("version", 1), "version is 1"),
    "version as bool": (_set_bundle("version", False), "version is False"),
    "unknown kind": (_set_bundle("kind", "guess"), "kind 'guess'"),
    "too few total pages": (_set_bundle("page_count_total", 0), "page_count_total"),
    "missing key": (
        lambda b: write(
            b / "bundle.json", {k: v for k, v in read(b / "bundle.json").items() if k != "title"}
        ),
        "missing keys ['title']",
    ),
    "missing image": (lambda b: (b / "pages/0001.png").unlink(), "pages/0001.png does not exist"),
    "path outside": (
        lambda b: _set_bundle(
            "pages", [{**read(b / "bundle.json")["pages"][0], "labels": "../x.json"}]
        )(b),
        "not a relative path inside the bundle",
    ),
    "rgb image": (
        lambda b: Image.open(b / "pages/0001.png").convert("RGB").save(b / "pages/0001.png"),
        "8-bit greyscale",
    ),
    "not json": (lambda b: (b / "pages/0001.json").write_text("{"), "pages/0001.json:"),
    "box outside page": (
        _page(lambda p: _symbol("stem")(p)["box"].__setitem__(2, 99999.0)),
        "not inside the",
    ),
    "box as string": (
        _page(lambda p: _symbol("stem")(p).__setitem__("box", "0 0 1 1")),
        "box is not four numbers",
    ),
    "dangling cell": (
        _page(lambda p: _symbol("stem")(p).__setitem__("cell", "nowhere")),
        "'nowhere' is not a cell on this page",
    ),
    "duplicate id": (
        _page(lambda p: _symbol("stem")(p).__setitem__("id", p["cells"][0]["id"])),
        "ids not unique",
    ),
    "position on a stem": (
        _page(lambda p: _symbol("stem")(p).__setitem__("position", 1)),
        "position set on a stem",
    ),
    "fractional position": (
        _page(lambda p: _symbol("notehead")(p).__setitem__("position", 0.5)),
        "neither an integer nor null",
    ),
    "bar as number": (_page(lambda p: p["cells"][0].__setitem__("bar", 1)), "bar is not a string"),
    "four staff lines": (
        _page(lambda p: p["cells"][0]["line_ys"].pop()),
        "line_ys is not five numbers",
    ),
    "bad system index": (
        _page(lambda p: p["cells"][0].__setitem__("system", 9)),
        "not an index into systems",
    ),
    "box off the lines": (
        _page(lambda p: p["cells"][0]["box"].__setitem__(1, p["cells"][0]["box"][1] - 1)),
        "box top and bottom are not",
    ),
    "extra key": (
        _page(lambda p: p["cells"][0].__setitem__("colour", "red")),
        "unknown keys ['colour']",
    ),
    "size mismatch": (_page(lambda p: p.__setitem__("width", 10)), "size differs"),
}


@pytest.mark.parametrize("name", BREAKAGES)
def test_validator_finds_breakage(stress_bundle, tmp_path, name):
    broken = tmp_path / "broken"
    shutil.copytree(stress_bundle, broken)
    breakage, expected = BREAKAGES[name]
    breakage(broken)
    problems = bundle.validate_bundle(broken)
    assert any(expected in p for p in problems), problems


def test_validator_on_missing_folder(tmp_path):
    assert bundle.validate_bundle(tmp_path / "none")[0].startswith("bundle.json:")
