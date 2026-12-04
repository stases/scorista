"""Bundle format version 1 (truth and prediction layers) and the matching rule."""

import json
import random
import shutil

import pytest
from PIL import Image

from scorista.reader.predict import Staff
from scorista.viewer import bundle, compare, samples


def sym(id_, cls, box, position=None, score=None, cell=None):
    s = {"id": id_, "cls": cls, "box": list(box), "cell": cell, "position": position}
    if score is None:
        s["position_from_pitch"] = None
    else:
        s["score"] = score
    return s


def labels(truth, prediction, layout_truth=None, layout_prediction=None):
    if truth is not None and layout_truth is None:
        layout_truth = [{"id": "T1", "cls": "staff", "box": [10, 30, 190, 50], "score": None}]
    if prediction is not None and layout_prediction is None:
        layout_prediction = [
            {"id": "L1", "cls": "staff", "box": [10, 30.5, 190, 50], "score": 0.95},
            {"id": "L2", "cls": "barline", "box": [99, 30, 102, 50], "score": 0.9},
        ]
    return {
        "width": 200,
        "height": 100,
        "staff_space": 5,
        "systems": [{"box": [10, 30, 190, 50]}],
        "cells": [
            {
                "id": "c1",
                "part": 1,
                "part_name": "Staff 1",
                "bar": "",
                "system": 0,
                "box": [10, 30, 190, 50],
                "line_ys": [30, 35, 40, 45, 50],
            }
        ],
        "truth": truth,
        "prediction": prediction,
        "layout_truth": layout_truth,
        "layout_prediction": layout_prediction,
    }


def truth_layer():
    return [
        sym("t1", "noteheadBlack", (20, 33, 26, 37), position=2, cell="c1"),
        sym("t2", "noteheadBlack", (40, 33, 46, 37), position=2, cell="c1"),
        sym("t3", "accidentalSharp", (60, 30, 64, 40), cell="c1"),
        sym("t4", "stem", (100, 20, 101, 40), cell="c1"),
        sym("t5", "brace", (0, 30, 8, 50)),
    ]


def prediction_layer():
    return [
        sym("p1", "noteheadBlack", (20, 33, 26, 37), position=2, score=0.9, cell="c1"),
        sym("p2", "noteheadBlack", (40, 33.5, 46, 37.5), position=3, score=0.8, cell="c1"),
        sym("p3", "accidentalFlat", (60, 30, 64, 40), score=0.7, cell="c1"),
        sym("p4", "slur", (120, 10, 170, 20), score=0.3),
    ]


VOCAB = {"noteheadBlack", "accidentalSharp", "accidentalFlat", "stem", "slur"}
IN_VOCAB = lambda c: c if c in VOCAB else None  # noqa: E731


MODELS = {"reader": "reader", "layout": "layout", "score_min": 0.1}


def write(tmp_path, pages, name="b", reference=None, **kw):
    image = Image.new("L", (200, 100), 255)
    return bundle.write_bundle_v1(
        tmp_path / name,
        "T",
        "S",
        len(pages),
        [
            {"number": i + 1, "image": image, "reference": reference, "labels": p}
            for i, p in enumerate(pages)
        ],
        **kw,
    )


@pytest.fixture
def both(tmp_path):
    return write(
        tmp_path,
        [labels(truth_layer(), prediction_layer())],
        models=MODELS,
        truth_covers=["staff", "symbols"],
        truth_class=IN_VOCAB,
    )


def read_page(b):
    return json.loads((b / "pages/0001.json").read_text())


def test_both_layers_are_matched(both):
    assert bundle.validate_bundle(both) == []
    meta = json.loads((both / "bundle.json").read_text())
    assert meta["version"] == 1 and meta["layers"] == ["truth", "prediction"]
    page = read_page(both)
    status = {s["id"]: (s["status"], s["match"]) for s in page["truth"] + page["prediction"]}
    assert status == {
        "t1": ("correct", "p1"),
        "p1": ("correct", "t1"),
        "t2": ("wrong-position", "p2"),
        "p2": ("wrong-position", "t2"),
        "t3": ("wrong-class", "p3"),
        "p3": ("wrong-class", "t3"),
        "t4": ("missed", None),
        "t5": ("not-comparable", None),
        "p4": ("extra", None),
    }
    layout = {
        b["id"]: (b["status"], b["match"]) for b in page["layout_truth"] + page["layout_prediction"]
    }
    # staves are covered by the truth, barlines are not
    assert layout == {
        "T1": ("correct", "L1"),
        "L1": ("correct", "T1"),
        "L2": ("not-comparable", None),
    }
    assert compare.counts(page["truth"], page["prediction"]) == {
        "correct": 1,
        "missed": 1,
        "extra": 1,
        "wrong-class": 1,
        "wrong-position": 1,
        "not-comparable": 1,
    }


def test_single_layers(tmp_path):
    reference = Image.new("L", (50, 70), 200)
    only_pred = write(
        tmp_path, [labels(None, prediction_layer())], "p", reference=reference, models=MODELS
    )
    only_truth = write(tmp_path, [labels(truth_layer(), None)], "t", truth_covers=["symbols"])
    assert bundle.validate_bundle(only_pred) == [] and bundle.validate_bundle(only_truth) == []
    meta = json.loads((only_pred / "bundle.json").read_text())
    assert meta["layers"] == ["prediction"] and meta["truth_covers"] is None
    assert meta["pages"][0]["reference"] == "pages/0001-reference.png"
    assert Image.open(only_pred / "pages/0001-reference.png").size == (50, 70)
    meta = json.loads((only_truth / "bundle.json").read_text())
    assert meta["layers"] == ["truth"] and meta["models"] is None
    assert all(
        s["status"] is None and s["match"] is None for s in read_page(only_pred)["prediction"]
    )


def test_pages_must_share_layers(tmp_path):
    with pytest.raises(ValueError, match="other layers"):
        write(tmp_path, [labels(truth_layer(), None), labels(None, prediction_layer())])
    assert not (tmp_path / "b").exists()


def test_prediction_without_models_is_refused(tmp_path):
    with pytest.raises(bundle.BundleError, match="models needs"):
        write(tmp_path, [labels(None, prediction_layer())])


def _change(b, f):
    page = read_page(b)
    f(page)
    (b / "pages/0001.json").write_text(json.dumps(page))


def _meta(b, key, value):
    meta = json.loads((b / "bundle.json").read_text())
    meta[key] = value
    (b / "bundle.json").write_text(json.dumps(meta))


def _entry(b, key, value):
    meta = json.loads((b / "bundle.json").read_text())
    meta["pages"][0][key] = value
    (b / "bundle.json").write_text(json.dumps(meta))


def _pred(page, id_):
    return next(s for s in page["prediction"] if s["id"] == id_)


BREAKAGES = {
    "layer not listed": (lambda b: _meta(b, "layers", ["truth"]), "prediction is not null"),
    "layers out of order": (lambda b: _meta(b, "layers", ["prediction", "truth"]), "in that order"),
    "listed layer missing": (
        lambda b: _change(b, lambda p: p.__setitem__("truth", None)),
        "truth is not a list",
    ),
    "unknown status": (
        lambda b: _change(b, lambda p: _pred(p, "p4").__setitem__("status", "missed")),
        "status 'missed' is not one of",
    ),
    "one-sided match": (
        lambda b: _change(b, lambda p: _pred(p, "p1").__setitem__("match", "t2")),
        "does not match it back",
    ),
    "match to nothing": (
        lambda b: _change(b, lambda p: _pred(p, "p1").__setitem__("match", "t9")),
        "'t9' is not a truth symbol",
    ),
    "paired without match": (
        lambda b: _change(b, lambda p: _pred(p, "p1").__setitem__("match", None)),
        "status correct without a match",
    ),
    "score out of range": (
        lambda b: _change(b, lambda p: _pred(p, "p1").__setitem__("score", 1.5)),
        "score is not a number from 0 to 1",
    ),
    "position on a slur": (
        lambda b: _change(b, lambda p: _pred(p, "p4").__setitem__("position", 1)),
        "position set on a 'slur'",
    ),
    "id shared by layers": (
        lambda b: _change(b, lambda p: _pred(p, "p4").__setitem__("id", "t1")),
        "ids not unique",
    ),
    "models removed": (lambda b: _meta(b, "models", None), "models needs"),
    "unknown coverage": (lambda b: _meta(b, "truth_covers", ["staves"]), "truth_covers is not"),
    "layout class unknown": (
        lambda b: _change(b, lambda p: p["layout_prediction"][0].__setitem__("cls", "stave")),
        "is not a layout class",
    ),
    "true box with score": (
        lambda b: _change(b, lambda p: p["layout_truth"][0].__setitem__("score", 0.5)),
        "score is set on a true box",
    ),
    "layout match one-sided": (
        lambda b: _change(b, lambda p: p["layout_prediction"][0].__setitem__("match", None)),
        "status correct without a match",
    ),
    "missing reference": (
        lambda b: _entry(b, "reference", "pages/none.png"),
        "is not a file inside",
    ),
    "kind of version 0": (lambda b: _meta(b, "kind", "prediction"), "unknown keys ['kind']"),
}


@pytest.mark.parametrize("name", BREAKAGES)
def test_validator_finds_breakage(both, tmp_path, name):
    broken = tmp_path / "broken"
    shutil.copytree(both, broken)
    breakage, expected = BREAKAGES[name]
    breakage(broken)
    problems = bundle.validate_bundle(broken)
    assert any(expected in p for p in problems), problems


@pytest.mark.parametrize("junk", [None, [], "x", 1, [{"id": []}], [{"id": "a", "match": {}}]])
def test_validator_never_raises(both, tmp_path, junk):
    for key in ("truth", "prediction", "cells", "layout_truth", "layout_prediction"):
        b = tmp_path / f"b_{key}"
        shutil.copytree(both, b)
        _change(b, lambda p, key=key: p.__setitem__(key, junk))
        assert bundle.validate_bundle(b)
    for key in ("layers", "models", "truth_covers"):
        b = tmp_path / f"m_{key}"
        shutil.copytree(both, b)
        _meta(b, key, junk)
        bundle.validate_bundle(b)


# ---- the matching rule


def test_same_class_beats_higher_overlap():
    truth = [sym("a", "stem", (0, 0, 10, 10)), sym("b", "beam", (0, 0, 10, 9))]
    pred = [sym("p", "beam", (0, 0, 10, 10), score=0.9)]
    compare.match(truth, pred, str, str)
    assert pred[0]["match"] == "b" and pred[0]["status"] == "correct"
    assert truth[0]["status"] == "missed"


def test_iou_below_half_is_no_match():
    truth = [sym("a", "stem", (0, 0, 10, 10))]
    pred = [sym("p", "stem", (5, 0, 15, 10), score=0.9)]  # IoU 1/3
    compare.match(truth, pred, str, str)
    assert (truth[0]["status"], pred[0]["status"]) == ("missed", "extra")


def test_higher_score_matches_first():
    truth = [sym("a", "stem", (0, 0, 10, 10))]
    pred = [
        sym("low", "stem", (0, 0, 10, 10), score=0.4),
        sym("high", "stem", (0, 0, 10, 11), score=0.9),
    ]
    compare.match(truth, pred, str, str)
    assert truth[0]["match"] == "high"
    assert [p["status"] for p in pred] == ["extra", "correct"]


def test_filtering_by_score_keeps_the_matching():
    """Matching the predictions above a threshold gives the restriction of the full
    matching: what the app relies on when it filters by score."""
    rng = random.Random(1)
    classes = ["a", "b", "c"]

    def box():
        x, y = rng.uniform(0, 50), rng.uniform(0, 50)
        return (x, y, x + rng.uniform(4, 8), y + rng.uniform(4, 8))

    for _ in range(30):
        truth = [sym(f"t{i}", rng.choice(classes), box()) for i in range(25)]
        pred = [
            sym(f"p{i}", rng.choice(classes), box(), score=round(rng.random(), 2))
            for i in range(30)
        ]
        compare.match(truth, pred, str, str)
        for t in (0.2, 0.5, 0.8):
            kept = [dict(p) for p in pred if p["score"] >= t]
            truth2 = [dict(s) for s in truth]
            compare.match(truth2, kept, str, str)
            score = {p["id"]: p["score"] for p in pred}
            for s, s2 in zip(truth, truth2, strict=True):
                expected = s["match"] if s["match"] and score[s["match"]] >= t else None
                assert s2["match"] == expected
            assert {p["id"]: p["status"] for p in kept} == {
                p["id"]: p["status"] for p in pred if p["score"] >= t
            }


def test_vocabulary_maps():
    assert compare.deepscores_to_generator("noteheadHalfSmall") == "notehead"
    assert compare.deepscores_to_generator("restQuarter") == "rest"
    assert compare.deepscores_to_generator("keySharp") == "keyAccidental"
    assert compare.deepscores_to_generator("flag16thDown") == "flag"
    assert compare.deepscores_to_generator("articStaccatoBelow") == "articulation"
    assert compare.deepscores_to_generator("timeSig4") is None
    assert compare.deepscores_to_generator("dynamicF") is None
    assert compare.deepscores_to_generator("clef8") is None
    assert compare.generator_class("other:artic") == "articulation"
    assert compare.generator_class("barline") is None and compare.generator_class("keySig") is None
    assert compare.is_notehead("notehead") and compare.is_notehead("noteheadBlackSmall")
    assert not compare.is_notehead("noteheads") and not compare.is_notehead("stem")


# ---- sample pages


def test_cell_finder_takes_the_nearest_staff_in_the_bar():
    staves = [Staff.from_box((100, 100 + 60 * k, 900, 140 + 60 * k)) for k in range(2)]
    _, cells = samples.staff_cells(staves, [[0, 1]], [[500]])
    find = samples.cell_finder(cells, 10)
    assert find(200, 95) == cells[0]["id"] and find(600, 145) == cells[1]["id"]
    assert find(600, 175) == cells[3]["id"] and find(50, 120) is None and find(200, 300) is None


def test_fitted_lines_take_the_prototype_staff_inside_the_box():
    tilted = Staff(0, 1000, (0, 1000), tuple((100 + 10 * k, 110 + 10 * k) for k in range(5)))
    other = Staff.from_box((0, 300, 1000, 340))
    got = samples.fitted_lines((50, 98, 950, 152), [other, tilted])
    assert got.x0 == 50 and got.x1 == 950 and got.lines == tilted.lines
    assert samples.fitted_lines((50, 500, 950, 540), [other, tilted]) is None


def test_staff_cells_from_systems_and_bars():
    staves = [Staff.from_box((100, 100 + 60 * k, 900, 140 + 60 * k)) for k in range(4)]
    systems, cells = samples.staff_cells(
        staves, [[0, 1, 2, 3]], [[400, 650, 899.5]], samples.QUARTET_PARTS
    )
    assert len(systems) == 1 and systems[0]["box"] == [100, 100, 900, 320]
    assert len(cells) == 4 * 3  # the barline at the end of the system makes no cell
    assert [c["part_name"] for c in cells[::3]] == list(samples.QUARTET_PARTS)
    assert [(c["box"][0], c["box"][2]) for c in cells[:3]] == [(100, 400), (400, 650), (650, 900)]
    assert cells[0]["line_ys"] == [100, 110, 120, 130, 140]
    alone, cells = samples.staff_cells(staves)
    assert len(alone) == 4 and [c["part_name"] for c in cells] == [
        f"Staff {k}" for k in range(1, 5)
    ]


def test_prediction_symbols_name_noteheads_by_type():
    staves = [Staff.from_box((0, 0, 100, 40))]
    _, cells = samples.staff_cells(staves)
    find = samples.cell_finder(cells, 10)
    got = samples.prediction_symbols(
        [
            {
                "cls": "noteheadBlack_p+02",
                "box": [10, 2, 20, 8],
                "score": 0.9,
                "staff": 0,
                "position": 2,
            },
            {
                "cls": "noteheadHalf_above",
                "box": [30, 2, 40, 8],
                "score": 0.5,
                "staff": 0,
                "position": None,
            },
            {"cls": "stem", "box": [50, 2, 52, 30], "score": 0.5, "staff": 0, "position": None},
        ],
        find,
        scale=0.5,
    )
    assert [(s["id"], s["cls"], s["position"]) for s in got] == [
        ("p1", "noteheadBlack", 2),
        ("p2", "noteheadHalf", None),
        ("p3", "stem", None),
    ]
    assert got[0]["box"] == [5, 1, 10, 4] and got[0]["cell"] == cells[0]["id"]
