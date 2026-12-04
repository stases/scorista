"""The stage writer (`scorista.generator.write`): it reproduces the committed fixture, writes
valid folders for the layout fixtures, keeps the reference reconstruction working after the
marks are relabelled and shuffled, refuses the splits that are never rendered, and gives the
same bytes for the same seed."""

import importlib.util
import json
from pathlib import Path

import pytest

from scorista import formats
from scorista.generator import pagesettings, render, source, write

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
