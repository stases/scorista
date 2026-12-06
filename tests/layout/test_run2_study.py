import csv
import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from scorista.layout import counts
from scorista.pipeline import read

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/layout_study"))
import deskew  # noqa: E402
import measure_layout as measure  # noqa: E402
import oracle  # noqa: E402
import pictures  # noqa: E402
import real_check  # noqa: E402
import real_fit  # noqa: E402
import summarize  # noqa: E402


def test_audit_and_selection_read_only_metadata(tmp_path):
    splits = {"song": {"a": "real_test_sealed", "b": "render_validation", "c": "render_train"}}

    def row(sid, split):
        return {"score": f"/scores/{sid}.mxl", "kind": "song", "split": split}

    rows = {f"song_{sid}_k0_p001": row(sid, "val") for sid in ("a", "b", "c", "unknown")}
    (tmp_path / "meta.json").write_text(json.dumps({"pages": rows}))
    assert [n for n, _ in measure.selection(tmp_path, splits)] == [
        "song_b_k0_p001",
        "song_c_k0_p001",
    ]
    (tmp_path / "scores.tsv").write_text(
        "kind\tsplit\tscore\tpages_rendered\nsong\ttrain\ta.mxl\t3\nsong\ttrain\tb.mxl\t2\n"
        "song\ttrain\tc.mxl\t1\n"
    )
    result = measure.audit(tmp_path, splits)
    assert result["training_overlap_ids"] == {
        "song/train/real_test_sealed": ["a"],
        "song/train/render_validation": ["b"],
    }
    assert result["by_split"]["song/train/real_test_sealed"] == {"scores": 1, "pages": 3}
    rows["../b"] = row("b", "val")
    (tmp_path / "meta.json").write_text(json.dumps({"pages": rows}))
    with pytest.raises(ValueError):
        measure.selection(tmp_path, splits)


def test_refactored_detector_no_staff_and_second_pass():
    class Empty:
        def detect_layout(self, image):
            raise read.NoStaffLines("blank")

    page = Image.new("L", (200, 200))
    assert read.detect_layout_boxes(page, Empty(), lambda *_: None) == ([], 0.0, [])

    class Rescale:
        def detect_layout(self, image, space=None):
            return [{"cls": "staff", "box": [0, 0, 100, 40], "score": 0.99}], space or 8

    pixels = np.full((200, 200), 255, np.uint8)
    pixels[:41:10, :100] = 0
    page = Image.fromarray(pixels)
    events = []
    _, space, flags = read.detect_layout_boxes(
        page, Rescale(), lambda stage, *_: events.append(stage)
    )
    assert events == ["layout, second pass"] and space == 10 and not flags


def test_two_predictions_cannot_claim_one_box_or_one_staff():
    box = [0, 10, 100, 30]
    assert summarize.matches([box, box], [box, [0, 50, 100, 70]]) == 1
    assert summarize.matches([box], []) == 0
    st = {"lines": [[[0, y], [100, y]] for y in range(10, 31, 5)], "staff_space": 5}
    assert summarize.matched_staves([st, st], [box, [0, 50, 100, 70]]) == 1


def test_count_scores_and_output(tmp_path):
    for pred in ([[2, 3], [3]], [[5, 3], []], []):
        truth = [[2, 3], [3]]
        expect = counts.count_scores([pred], [truth])
        d = summarize.structural(pred, truth)
        for key, n, den in (
            ("systems_exact", "pages_exact", "pages"),
            ("staves_exact", "systems_exact", "systems"),
            ("bars_exact", "bars_exact", "rows"),
        ):
            assert expect[key] == d[n] / d[den]
    r = dict(
        kind="song",
        view="val",
        truth=[(0, [0, 0, 10, 5]), (1, [0, 0, 10, 5])],
        boxes=[],
        fitted=[],
        structure=[[0]],
        staves=[],
        stages=[],
        model_space=6.9,
    )
    assert ("px/space", "<7") in summarize.strata(r)
    p = tmp_path / "p.json.gz"
    with gzip.open(p, "wt") as f:
        json.dump(r, f)
    summarize.summarize([p], tmp_path)
    rows = list(csv.DictReader((tmp_path / "run2-detector.tsv").open(), delimiter="\t"))
    staff = next(x for x in rows if x["dimension"] == "all" and x["class"] == "staff")
    assert staff["precision"] == "" and staff["recall"] == "0.0"
    assert pictures.failure(r) == ("grouping", 0)
    assert pictures.failure(r | {"error": "bad fit"}) == ("fit-error", 0)


def test_real_batch_padding_and_scores(monkeypatch):
    shapes = []

    class Layout:
        def run(self, names, inputs):
            im = inputs["images"]
            shapes.append(im.shape)
            assert im[0, 0, -1, -1] == pytest.approx(114 / 255)
            return [None]

    class Models:
        layout = Layout()

    def decode(pred, score, iou, limit):
        assert (score, iou, limit) == (0.25, 0.7, 800)
        return [np.array([[0, 0, 8, 8, 1, 0], [0, 0, 8, 8, 1, 1], [0, 0, 8, 8, 1, 2]])]

    monkeypatch.setattr(real_check, "nms_rows", decode)
    inputs = [np.zeros(s, dtype=np.uint8) for s in ((13, 17), (15, 40))]
    assert list(real_check.detect(Models(), inputs, 800)) == [[[1]], [[1]]]
    assert shapes == [(1, 3, 32, 64)] * 2


def test_oracle_and_failed_fit_keeps_truth(tmp_path, monkeypatch):
    for d in ("images/val", "labels/val"):
        (tmp_path / d).mkdir(parents=True)
    name = "song_b_k0_p001"
    Image.new("L", (60, 60), "white").save(tmp_path / "images/val" / (name + ".png"))
    (tmp_path / "labels/val" / (name + ".txt")).write_text(
        "0 .5 .5 .9 .3\n1 .5 .5 .9 .3\n2 .5 .5 .9 .3\n"
    )
    row = dict(kind="song", score="b.mxl", staff_space=9, size=[60, 60])

    def fail(*args):
        raise ValueError("unreadable fit")

    monkeypatch.setattr(measure.layout, "build_layout", fail)
    result = oracle.fit((tmp_path, name, row, "val"))
    assert result["rows"] == 1 and result["bars_exact"] == 0 and "unreadable fit" in result["error"]

    class Empty:
        names = {"layout": "fixture"}

        def detect_layout(self, image):
            return [], 9

    monkeypatch.setattr(measure, "models", Empty(), raising=False)
    (tmp_path / "val").mkdir()
    measure.measure((tmp_path, tmp_path, name, row, "val"))
    with gzip.open(tmp_path / "val" / (name + ".json.gz"), "rt") as f:
        record = json.load(f)
    assert (
        record["structure"] == [[1]]
        and record["fitted"] == []
        and "unreadable fit" in record["error"]
    )


def test_control_reverses_clockwise_recipe_rotation():
    pixels = np.full((81, 81), 255, dtype=np.uint8)
    pixels[20:23, 12:70] = 0
    original = Image.fromarray(pixels)
    upright, angle = deskew.undo_rotation(
        original.rotate(-8, fillcolor=255), [{"op": "Rotate", "degrees": 8}]
    )
    assert angle == 8
    yy, xx = np.where(np.asarray(upright) < 70)
    assert np.abs(yy - 21).max() <= 2
    assert xx.max() - xx.min() > 53


def test_pixel_skew_falls_back_when_no_lines_are_visible():
    blank = Image.new("L", (200, 200), 255)
    result, degrees = deskew.undo_rotation(blank, [{"op": "Rotate", "degrees": 3}], estimate=True)
    assert result is blank and degrees is None


def test_real_fit_reads_both_sources_through_guard_and_counts_failed_rows(monkeypatch):
    from types import SimpleNamespace

    key = ("fixture", 1)
    page = SimpleNamespace(full="image", xml="score")
    manifest = {key: page}
    opened = []

    def guarded(path, admitted, reader):
        assert admitted is manifest
        opened.append(path)
        return [[3, 3]] if path == "score" else Image.new("L", (200, 200), 255)

    class Empty:
        names = {"layout": "test"}

        def detect_layout(self, image):
            return [], 9

    monkeypatch.setattr(real_fit.realguard, "read_real", guarded)
    monkeypatch.setattr(measure, "models", Empty(), raising=False)
    r = real_fit.compare((key, manifest))
    assert opened == ["image", "score"]
    assert r["app"]["rows"] == r["straightened"]["rows"] == 2
    assert not r["app"].get("bars_exact") and r["degrees"] is None


def test_generator_coverage_uses_written_eligible_ids(tmp_path):
    base = tmp_path / "tmp/v3"
    dirs = [
        tmp_path / "rendered/m1-quartets-v2",
        base / "gen-lead/quartets-failed",
        base / "generator-check/songs400",
        base / "generator-check/orchestra86",
    ]
    for folder in dirs:
        folder.mkdir(parents=True)
        rows = [
            dict(score="a", done=True, pages=3),
            dict(score="b", done=False),
            dict(score="c", done=True, pages=7),
        ]
        (folder / "manifest.jsonl").write_text("\n".join(map(json.dumps, rows)))
    ds = tmp_path / "derived/layout_pages_v1"
    ds.mkdir(parents=True)
    (ds / "scores.tsv").write_text(
        "kind\tscore\tpages_rendered\nquartet\ta.mxl\t1\nsong\ta.mxl\t0\n"
    )
    split = {"a": "render_train", "b": "render_validation", "c": "real_test_sealed"}
    result = measure.generator_coverage(tmp_path, dict.fromkeys(measure.TABLES, split))
    assert result["quartet"] == dict(pages=6, scores=1, used_in_v1=1)
    assert result["song"] == dict(pages=3, scores=1, used_in_v1=0)


def test_text_review_requires_actual_same_location_class_error(tmp_path):
    folder = tmp_path / "images/val"
    folder.mkdir(parents=True)
    Image.new("RGB", (160, 96), "white").save(folder / "sample.png")
    box = [10, 15, 70, 38]
    r = dict(
        name="sample",
        view="val",
        truth=[(8, box)],
        boxes=[{"cls": "text_composer", "box": box, "score": 0.97}],
    )
    case = dict(case="37", label="text_tempo", prediction="text_composer")
    dest = tmp_path / "role.jpg"
    pictures.text_picture(r, tmp_path, dest, case)
    with Image.open(dest) as im:
        assert im.size == (900, 390)
    r["boxes"].append({"cls": "text_tempo", "box": box, "score": 0.85})
    with pytest.raises(ValueError, match="no longer reproduced"):
        pictures.text_picture(r, tmp_path, dest, case)


def test_repair_report_names_a_row_loss_even_if_its_page_total_holds(tmp_path):
    import repair_report

    truth = [[2, 4]]

    before = repair_report.exact_rows({"fitted": [[2, 3]]}, truth)
    after = repair_report.exact_rows({"fitted": [[1, 4]]}, truth)
    assert len(before) == len(after) and before - after == {(1, 1)}
    assert repair_report.exact_rows({"fitted": [[2]]}, truth) == set()
    with pytest.raises(ValueError, match="incomplete layout"):
        repair_report.layouts(tmp_path)
