"""The stage writer (`scorista.generator.write`): it reproduces the committed fixture, writes
valid folders for the layout fixtures, keeps the reference reconstruction working after the
marks are relabelled and shuffled, refuses the splits that are never rendered, and gives the
same bytes for the same seed."""

import importlib.util
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

import pytest

from scorista import formats
from scorista.eval import musicxml_events
from scorista.generator import audit, pagesettings, render, source, write

ROOT = Path(__file__).parents[2]
DATA = ROOT / "tests" / "data"
FIXTURE = DATA / "fixtures" / "trio"


def _module(name):
    path = ROOT / "tests" / "formats" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def trio(tmp_path_factory):
    out = tmp_path_factory.mktemp("trio") / "trio"
    build = _module("build_fixture")
    write.write_score(build.SCORE, out, build.SETTINGS, None, score_id="fixture_trio")
    return out


def test_writer_reproduces_fixture(trio):
    page = json.loads((FIXTURE / "pages" / "0001" / "page.json").read_text())
    font = render.resvg_fonts().get("serif_family", "resvg default serif")
    if font != page["render"]["text_font"]:
        pytest.skip(f"text font here is {font}, the fixture used {page['render']['text_font']}")
    names = sorted(p.relative_to(FIXTURE) for p in FIXTURE.rglob("*.json"))
    names.remove(Path("pages/0001/cells.json"))  # the example cuts: the cell cutter's task
    assert sorted(p.relative_to(trio) for p in trio.rglob("*.json")) == names
    for rel in names:
        assert (trio / rel).read_text() == (FIXTURE / rel).read_text(), rel


@pytest.mark.parametrize(
    "name", ["layout_quartet.mei", "layout_orchestra.mei", "layout_song.musicxml"]
)
def test_layout_fixtures_write_valid_folders(tmp_path, name):
    src = source.prepare(DATA / name, tmp_path / "source.mei")
    out = tmp_path / "s1"
    summary = write.write_score(src, out, pagesettings.sample(1), None, variant="s1")
    assert formats.validate_score_set(out) == []
    assert summary["pages"] == len(list((out / "pages").iterdir())) >= 1
    assert summary["events_score"] == summary["events_counted"]
    page = formats.load(out / "pages" / "0001" / "page.json")
    assert page["id"] == "source/s1/0001"
    assert page["render"]["options"]["page_settings"]["seed"] == 1
    # no label without ink, no ink without a label (repeat dots belong to their barline's
    # ink), positions agree with pitch, curves belong to the staff of their notes
    for folder in (out / "pages").iterdir():
        a = audit.page_audit(folder)
        assert a["labels_without_ink"] == [] and a["dark_unlabelled"] == 0, folder
        assert a["positions"]["differ"] == [] and a["curves_nearer_another_staff"] == []


@pytest.mark.parametrize("face", render.TEXT_FACES)
def test_pages_with_the_look_options_keep_their_labels(tmp_path, face):
    """Short ledger lines, a narrow hairpin and a period text face: every drawn mark has a
    label, every label has ink, positions agree with pitch, and page.json says how the page
    was drawn."""
    settings = pagesettings.sample(1)
    look = {"ledger_extension": 0.3, "hairpin_opening": 0.5, "text_face": face}
    settings = {**settings, "engraving": {**settings["engraving"], **look}}
    for name in ("layout_quartet.mei", "layout_song.musicxml"):
        (tmp_path / name).mkdir()
        src = source.prepare(DATA / name, tmp_path / name / "source.mei")
        out = tmp_path / name / "s1"
        write.write_score(src, out, settings, None, variant="s1")
        for folder in (out / "pages").iterdir():
            a = audit.page_audit(folder)
            assert a["labels_without_ink"] == [] and a["dark_unlabelled"] == 0, folder
            assert a["positions"]["differ"] == [] and a["curves_nearer_another_staff"] == []
        rec = formats.load(out / "pages" / "0001" / "page.json")["render"]
        assert rec["text_font"] == face
        assert rec["options"]["page_settings"]["engraving"] == settings["engraving"]
        options = rec["options"]["verovio"]
        assert options["hairpinSize"] == 1.0 and options["ledgerLineExtension"] == 0.3
    texts = formats.load(tmp_path / "layout_quartet.mei" / "s1" / "pages" / "0001" / "text.json")
    assert {"dolce", "Allegro"} <= {b["string"] for b in texts["blocks"]}


def test_relabelled_writer_output_still_reconstructs(trio):
    rec = _module("test_reconstruct")
    page = trio / "pages" / "0001"
    layout, symbols = formats.load(page / "layout.json"), formats.load(page / "symbols.json")
    want = rec._expected(formats.load(page / "events.json"))
    base, skipped = rec.reconstruct(layout, symbols)
    shuffled = formats.relabel_marks(symbols, seed=3)
    assert [m["id"] for m in shuffled["marks"]] != [m["id"] for m in symbols["marks"]]
    got, skipped_again = rec.reconstruct(layout, shuffled)
    assert got == base and skipped_again == skipped
    assert set(skipped) == rec._two_voice_cells(layout)
    for cid, rows in got.items():
        assert rows == want[cid], cid


@pytest.mark.parametrize("split", ["real_test_sealed", "excluded"])
def test_split_guard_never(tmp_path, split):
    with pytest.raises(PermissionError):
        write.check_split(split, allow_real_validation=True)
    with pytest.raises(PermissionError):
        write.write_score(DATA / "fixture_trio.mei", tmp_path / "x", {}, split)
    assert not (tmp_path / "x").exists()


def test_split_guard_real_validation(tmp_path):
    with pytest.raises(PermissionError):
        write.check_split("real_validation")
    write.check_split("real_validation", allow_real_validation=True)
    for split in ("render_train", "render_validation", None):
        write.check_split(split)
    assert write.split_of("sq7362818") == "real_test_sealed"  # Elgar Op. 83
    assert write.split_of("sq12772795") == "real_validation"  # Haydn Op. 76 No. 2
    assert write.split_of("no-such-score") is None


def test_same_seed_same_bytes(tmp_path):
    src = source.prepare(DATA / "layout_quartet.mei", tmp_path / "source.mei")
    again = source.prepare(DATA / "layout_quartet.mei", tmp_path / "again.mei")
    assert src.read_bytes() == again.read_bytes()
    for k in ("a", "b"):
        write.write_score(src, tmp_path / k, pagesettings.sample(7), "render_train", variant="s7")
    files = sorted(
        p.relative_to(tmp_path / "a") for p in (tmp_path / "a").rglob("*") if p.is_file()
    )
    assert files == sorted(
        p.relative_to(tmp_path / "b") for p in (tmp_path / "b").rglob("*") if p.is_file()
    )
    for rel in files:
        assert (tmp_path / "a" / rel).read_bytes() == (tmp_path / "b" / rel).read_bytes(), rel


def test_damaged_variant(tmp_path):
    """A damaged copy validates, records its recipe and seed (which replay the image from the
    clean page), and keeps every mark, with notehead positions still measured on the lines."""
    from collections import Counter

    import numpy as np
    from PIL import Image

    from scorista import damage
    from scorista.generator import write

    build = _module("build_fixture")
    write.write_score(
        build.SCORE, tmp_path / "clean", build.SETTINGS, None, score_id="fixture_trio"
    )
    summary = write.write_score(
        build.SCORE, tmp_path / "scan", build.SETTINGS, None, score_id="fixture_trio",
        damage=("scan_full", 5),
    )  # fmt: skip
    assert formats.validate_score_set(tmp_path / "scan") == []
    clean, scan = (tmp_path / k / "pages" / "0001" for k in ("clean", "scan"))
    rec = formats.load(scan / "page.json")["render"]["damage"]
    assert rec["preset"] == "scan_full"
    recipe = damage.Recipe.from_dict(rec["recipe"])
    replay = damage.apply_recipe(Image.open(clean / "page.png"), recipe, rec["seed"])
    assert np.array_equal(np.asarray(replay), np.asarray(Image.open(scan / "page.png")))
    a, b = (formats.load(f / "symbols.json")["marks"] for f in (clean, scan))
    assert Counter(m["cls"] for m in a) == Counter(m["cls"] for m in b)
    assert sum(summary["marks"].values()) == len(b)


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("cases")
    src = source.prepare(DATA / "events_cases.musicxml", tmp / "source.mei")
    write.write_score(src, tmp / "s3", pagesettings.sample(3), None, variant="s3")
    return tmp / "s3"


def test_events_against_the_musicxml(cases):
    """The cases Verovio's import loses or changes come out as the MusicXML says, by the
    independent reader of scorista.eval: a hidden rest filling a voice, an unprinted staccato,
    a detached-legato, a unison, a note under an octave line, a 9-in-4 group, a tie, a chord
    with one hidden note."""
    path, out = DATA / "events_cases.musicxml", cases
    want = musicxml_events.source_events(musicxml_events.read_mxl(path))
    got = musicxml_events.stage_events(formats.load(out / "score.json"))
    counts, examples = Counter(), {}
    musicxml_events.compare(want, got, "cases", counts, examples)
    assert set(counts) == {"events compared"}, examples
    # the hidden rest is an event and is listed hidden, but draws nothing
    truth = formats.load(out / "pages" / "0001" / "truth.json")
    hidden = {h["source"] for h in truth["hidden"] if h["element"] == "rest"}
    assert hidden and not hidden & {r["source"] for r in truth["marks"].values()}
    events = {(k, e["onset"]): e for k, evs in got.items() for e in evs}
    assert any(not e["visible"] and e["kind"] == "rest" for e in events.values())
    bar2 = [e for (k, _), e in events.items() if k == (0, 1)]
    assert [e["articulations"] for e in bar2[:2]] == [["staccato"], ["detached-legato"]]
    assert [n[:3] for n in bar2[2]["notes"]] == [("D", 0, 4), ("D", 0, 4)]
    assert bar2[3]["visible"]  # one hidden note does not hide its chord
    assert [n[2] for e in got[(0, 2)] for n in e["notes"]] == [6, 6]  # under an 8va line
    assert [e["duration"] for e in got[(0, 3)]][:3] == [Fraction(1, 36)] * 3
    assert got[(0, 3)][-1]["notes"][0][3] is True


def test_prepare_gives_the_same_bytes(tmp_path):
    a = source.prepare(DATA / "events_cases.musicxml", tmp_path / "a.mei")
    b = source.prepare(DATA / "events_cases.musicxml", tmp_path / "b.mei")
    assert a.read_bytes().replace(b"b.musicxml", b"a.musicxml") == b.read_bytes().replace(
        b"b.musicxml", b"a.musicxml"
    )


def test_a_curve_belongs_where_it_starts(cases):
    """Ownership by the anchor (a curve's left end), not by its box centre: the slur of the
    cases starts in bar 1 and has its centre in bar 2."""
    page = cases / "pages" / "0001"
    layout, symbols = formats.load(page / "layout.json"), formats.load(page / "symbols.json")
    idx = formats.LayoutIndex(layout)
    moved = [
        m
        for m in symbols["marks"]
        if m["cls"] == "curve"
        and idx.cell_at(m["staff"], (m["box"][0] + m["box"][2]) / 2) not in (m["cell"], None)
    ]
    assert moved
    from scorista.formats import geometry as geo

    assert all(m["cell"] == idx.cell_at(m["staff"], geo.anchor(m)[0]) for m in moved)


def test_command_line_refuses_the_repository(tmp_path):
    with pytest.raises(PermissionError):
        write.main(
            [str(DATA / "events_cases.musicxml"), "--out", str(ROOT / "rendered"), "--seed", "1"]
        )


def test_mark_ids_do_not_follow_from_the_page_id(trio):
    """Ids are drawn from a seed the public files do not hold: the generator seeded with the
    page id alone does not reproduce them (the review recovered every rank that way)."""
    import random

    symbols = formats.load(trio / "pages" / "0001" / "symbols.json")
    rng = random.Random(symbols["page"])
    guess = {f"m{rng.getrandbits(32):08x}" for _ in symbols["marks"]}
    assert not guess & {m["id"] for m in symbols["marks"]}
