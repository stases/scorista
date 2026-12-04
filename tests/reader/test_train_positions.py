import json
import math

import pytest

from scorista.reader.train_positions import ClassInfo, iou, load_meta, match_strip, summarize

META = {
    0: ClassInfo("noteheadBlack_p+00", "notehead", "black", 0),
    1: ClassInfo("noteheadBlack_p+01", "notehead", "black", 1),
    2: ClassInfo("noteheadHalf_p+00", "notehead", "half", 0),
    3: ClassInfo("noteheadBlack_p+07", "notehead", "black", 7),
    4: ClassInfo("noteheadBlack_otherStaff", "notehead_other_staff", "black", None),
    5: ClassInfo("accidentalSharp", "other", None, None),
    6: ClassInfo("noteheadBlack_below", "notehead_below", "black", None),
}

A = (0, 0, 10, 10)
B = (20, 0, 30, 10)
A_SHIFT = (1, 0, 11, 10)  # IoU with A = 90 / 110 = 0.818
A_FAR = (6, 0, 16, 10)  # IoU with A = 40 / 160 = 0.25


def test_iou():
    assert iou(A, A) == 1.0
    assert iou(A, B) == 0.0
    assert iou(A, A_SHIFT) == pytest.approx(90 / 110)
    assert iou(A, A_FAR) == pytest.approx(0.25)


def test_correct_and_wrong_position_and_type():
    res = match_strip(
        [A, B, (40, 0, 50, 10)],
        [0, 1, 2],
        [A_SHIFT, B, (40, 0, 50, 10)],
        [0, 0, 0],  # right, wrong position, wrong type
        [0.9, 0.9, 0.9],
        META,
    )
    assert [(r.recalled, r.correct) for r in res] == [(True, True), (True, False), (True, False)]


def test_low_iou_and_low_score_and_non_notehead_detection():
    res = match_strip(
        [A, B, (40, 0, 50, 10)],
        [0, 0, 0],
        [A_FAR, B, (40, 0, 50, 10)],
        [0, 0, 5],  # IoU 0.25; score below threshold; not a notehead kind
        [0.9, 0.2, 0.9],
        META,
    )
    assert [(r.recalled, r.correct) for r in res] == [(False, False)] * 3


def test_one_to_one_by_descending_score():
    # Two references, both overlapped by two detections; the higher-scored detection takes the
    # reference it overlaps best, the other detection takes what is left.
    r1, r2 = (0, 0, 10, 10), (4, 0, 14, 10)
    d_hi = (3, 0, 13, 10)  # IoU r1 = 0.538, r2 = 0.818
    d_lo = (0, 0, 10, 10)  # IoU r1 = 1.0, r2 = 0.429
    res = match_strip([r1, r2], [0, 1], [d_lo, d_hi], [0, 0], [0.3, 0.9], META)
    # d_hi (class 0) matches r2 (class 1): wrong position. d_lo (class 0) matches r1: right.
    assert [r.correct for r in res] == [True, False]
    # With d_hi labelled 1 both are right.
    res = match_strip([r1, r2], [0, 1], [d_lo, d_hi], [0, 1], [0.3, 0.9], META)
    assert [r.correct for r in res] == [True, True]


def test_detection_is_used_once():
    # One detection over two identical references: only one can be correct, both are recalled.
    res = match_strip([A, A], [0, 0], [A], [0], [0.9], META)
    assert sorted(r.correct for r in res) == [False, True]
    assert all(r.recalled for r in res)


def test_other_staff_reference_takes_part_in_matching_but_is_not_scored():
    # The detection overlaps the other-staff reference better, so it is matched there and the
    # owned notehead stays unmatched (but recalled).
    other = (0, 0, 10, 10)
    owned = (3, 0, 13, 10)
    res = match_strip([other, owned], [4, 0], [other], [0], [0.9], META)
    assert len(res) == 1
    assert (res[0].recalled, res[0].correct) == (True, False)


def test_detection_of_other_notehead_kind_counts_for_recall_not_accuracy():
    res = match_strip([A], [0], [A], [6], [0.9], META)
    assert (res[0].recalled, res[0].correct) == (True, False)


def test_summarize_splits_ledger_and_staff():
    res = match_strip(
        [A, B, (40, 0, 50, 10)],
        [0, 3, 3],
        [A, B, (40, 0, 50, 10)],
        [0, 3, 1],
        [0.9, 0.9, 0.9],
        META,
    )
    s = summarize(res)
    assert s["n"] == 3 and s["n_ledger"] == 2 and s["n_in_staff"] == 1
    assert s["recall"] == 1.0
    assert s["position_accuracy"] == pytest.approx(2 / 3)
    assert s["ledger_position_accuracy"] == 0.5
    assert s["in_staff_position_accuracy"] == 1.0
    assert s["by_position"] == {0: (1, 1), 7: (1, 2)}
    assert s["by_type"] == {"black": (2, 3)}


def test_summarize_empty_is_nan():
    s = summarize([])
    assert s["n"] == 0 and math.isnan(s["position_accuracy"])


def test_load_meta(tmp_path):
    p = tmp_path / "meta.json"
    p.write_text(
        json.dumps(
            {
                "classes": [
                    {"id": 0, "name": "x", "kind": "other", "type": None, "position": None},
                    {"id": 1, "name": "n", "kind": "notehead", "type": "black", "position": -3},
                ]
            }
        )
    )
    meta = load_meta(p)
    assert meta[1] == ClassInfo("n", "notehead", "black", -3)
    assert meta[0].kind == "other"


def test_module_does_not_import_torch():
    import subprocess
    import sys

    code = "import sys, scorista.reader.train_positions; print('torch' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"
