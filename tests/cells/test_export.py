from pathlib import Path
from shutil import copyfile

import pytest
import yaml
from PIL import Image

from scorista import formats
from scorista.cells import CutParams, export_dataset

PAGE = Path(__file__).parents[1] / "data/fixtures/trio/pages/0001"


def export_page(root, name, split):
    folder = root / name
    folder.mkdir()
    copyfile(PAGE / "page.png", folder / "page.png")
    page = formats.load(PAGE / "page.json")
    formats.dump({**page, "id": name, "split": split}, folder / "page.json")
    for filename in ("layout.json", "symbols.json"):
        obj = formats.load(PAGE / filename)
        formats.dump({**obj, "page": name}, folder / filename)
    return folder


@pytest.fixture
def vocab(tmp_path):
    symbols = formats.load(PAGE / "symbols.json")
    names = sorted({m["cls"] for m in symbols["marks"]}, reverse=True)
    vocab = tmp_path / "vocab.json"
    formats.dump(
        {
            "vocabulary": symbols["vocabulary"],
            "classes": [dict(id=i, name=n) for i, n in enumerate(names)],
        },
        vocab,
    )
    return vocab


def contents(folder):
    return {f.relative_to(folder): f.read_bytes() for f in folder.rglob("*") if f.is_file()}


def test_export_bytes_splits_labels_and_overlap(tmp_path, vocab, monkeypatch):
    pages = [
        export_page(tmp_path, "work1", "render_train"),
        export_page(tmp_path, "work2", "render_validation"),
    ]
    monkeypatch.setenv("SCORISTA_DATA", str(tmp_path))
    params = CutParams(kinds=("strip",), max_width=1280, overlap=160)
    a = export_dataset(pages, "one", vocab, params)
    b = export_dataset(reversed(pages), "two", vocab, params)
    assert a == tmp_path / "derived/one"
    assert contents(a) == contents(b)
    with pytest.raises(FileExistsError):
        export_dataset([], "one", vocab, params)
    assert contents(a) == contents(b)
    report = formats.load(a / "REPORT.json")
    assert report["images_by_kind"] == {"strip": 18}
    dest = a / "classes"
    meta = formats.load(dest / "meta.json")
    names = {r["id"]: r["name"] for r in meta["classes"]}
    spec = yaml.safe_load((dest / "data.yaml").read_text())
    assert spec["names"] == names
    assert meta["vocabulary"] == "glyph-1" and meta["parameters"]["overlap"] == 160
    for split, src in zip(("train", "val"), pages, strict=True):
        targets = ignored = count = 0
        for image in (dest / spec[split]).iterdir():
            count += 1
            base = image.stem
            ann = formats.load(dest / "annotations" / split / f"{base}.json")
            assert ann["page"] == src.name
            with Image.open(image) as im:
                w, h = im.size
            assert w <= 1280
            txt = (dest / "labels" / split / f"{base}.txt").read_text().splitlines()
            for line, target in zip(txt, ann["targets"], strict=True):
                cls, *coords = line.split()
                assert names[int(cls)] == target["cls"]
                cx, cy, bw, bh = map(float, coords)
                assert [
                    (cx - bw / 2) * w,
                    (cy - bh / 2) * h,
                    (cx + bw / 2) * w,
                    (cy + bh / 2) * h,
                ] == pytest.approx(target["box"], rel=0, abs=1e-8)
            targets += len(txt)
            ignored += len(ann["ignore"])
        assert report["splits"][split] == dict(
            pages=1, images=count, targets=targets, ignore=ignored
        )
        assert count == 9 and ignored > 0
        assert not (src / "cells.json").exists()


@pytest.mark.parametrize("split", [None, "real_test_sealed"])
def test_split_refused_before_reading_page(tmp_path, vocab, split):
    folder = tmp_path / "restricted"
    folder.mkdir()
    formats.dump({"id": "unauthorised", "split": split}, folder / "page.json")
    with pytest.raises(ValueError, match="cannot export split"):
        export_dataset([folder], "set", vocab, data_root=tmp_path)
    assert not (tmp_path / "derived/set").exists()


def test_interrupted_export_is_invisible_and_retryable(tmp_path, vocab):
    page = export_page(tmp_path, "work", "render_train")
    params = CutParams(kinds=("window",))

    def interrupted():
        yield page
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        export_dataset(interrupted(), "set", vocab, params, data_root=tmp_path)
    assert not (tmp_path / "derived/set").exists()
    dest = export_dataset([page], "set", vocab, params, data_root=tmp_path)
    assert formats.load(dest / "REPORT.json")["images_by_kind"] == {"window": 12}


def test_unknown_class_is_an_error(tmp_path, vocab):
    page = export_page(tmp_path, "work", "render_train")
    table = formats.load(vocab)
    table["classes"].pop()
    formats.dump(table, vocab)
    with pytest.raises(ValueError, match="no vocabulary id"):
        export_dataset([page], "set", vocab, data_root=tmp_path)
    assert not (tmp_path / "derived/set").exists()


def test_multiple_label_sets_and_margin_counts(tmp_path, vocab):
    page = export_page(tmp_path, "work", "render_train")
    table = formats.load(vocab)
    first = next(
        m for m in formats.load(page / "symbols.json")["marks"] if m["cls"] == "notehead.black"
    )
    special_id = len(table["classes"])
    table["classes"].append(
        dict(id=special_id, cls=first["cls"], position=first["position"], name="head_at_position")
    )
    positions = tmp_path / "positions.json"
    formats.dump(table, positions)
    params = CutParams(vertical_margin=2)
    result = export_dataset(
        [page],
        "both",
        params=params,
        data_root=tmp_path,
        label_sets={"classes": vocab, "positions": positions},
    )
    report = formats.load(result / "REPORT.json")
    assert report["owned_without_target"] == dict.fromkeys(params.kinds, 5)
    assert report["vertically_clipped_by_margin"] == {"2": 10}
    assert report["splits"]["train"]["images"] == 54

    seen = False
    for ann in (result / "positions/annotations/train").glob("*.json"):
        rec = formats.load(ann)
        assert rec == formats.load(result / "classes" / ann.relative_to(result / "positions"))
        assert (result / "classes" / rec["cut"]["image"]).read_bytes() == (
            result / "positions" / rec["cut"]["image"]
        ).read_bytes()
        rows = (result / "positions/labels/train" / ann.with_suffix(".txt").name).read_text()
        for line, mark in zip(rows.splitlines(), rec["targets"], strict=True):
            matches = (mark["cls"], mark["position"]) == (first["cls"], first["position"])
            assert (int(line.split()[0]) == special_id) == matches
            seen |= matches
    assert seen


@pytest.mark.parametrize("kind", ["cell", "cell_margin", "window", "strip"])
def test_export_width_limit_names_cut(tmp_path, vocab, kind):
    page = export_page(tmp_path, "work", "render_train")
    params = CutParams(kinds=(kind,), max_width=300, overlap=20)
    # A strip splits at 300, then its first emitted piece fails the tighter limit.
    with pytest.raises(ValueError, match=rf"work: {kind} cut x1.*exceeding export maximum"):
        export_dataset(
            [page],
            "limit",
            vocab,
            params,
            max_width=250 if kind == "strip" else None,
            data_root=tmp_path,
        )
    assert not (tmp_path / "derived/limit").exists()
