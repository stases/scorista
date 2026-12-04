import math

import pytest

from scorista.reader.confusions import (
    count,
    most_missed,
    most_spurious,
    overall,
    top_confusions,
)

A = [0, 0, 10, 10]
B = [20, 0, 30, 10]
C = [40, 0, 50, 10]
FAR = [100, 100, 110, 110]
SHIFTED = [1, 0, 11, 10]  # IoU with A = 90 / 110


def test_one_image_of_each_case():
    # references: A class 0, B class 1, C class 2
    # predictions: A as class 1 (wrong class), A again as 0 at lower score (duplicate),
    # nothing on C (miss), FAR as 2 (spurious), B as 1 below the score threshold (ignored).
    counts = count(
        [
            (
                [A, B, C],
                [0, 1, 2],
                [A, SHIFTED, FAR, B],
                [1, 0, 2, 1],
                [0.9, 0.8, 0.7, 0.1],
            )
        ]
    )
    assert counts.matched == {(0, 1): 1}
    assert counts.missed == {1: 1, 2: 1}
    assert counts.spurious == {0: 1, 2: 1}
    assert counts.predictions == {0: 1, 1: 1, 2: 1}

    assert top_confusions(counts) == [{"true": 0, "predicted": 1, "count": 1, "share": 1.0}]
    assert most_missed(counts) == [
        {"class": 1, "count": 1, "share": 1.0},
        {"class": 2, "count": 1, "share": 1.0},
    ]
    assert [r["class"] for r in most_spurious(counts)] == [0, 2]
    o = overall(counts)
    assert (o["true_positives"], o["predictions"], o["references"]) == (0, 3, 3)
    assert o["precision"] == 0 and o["F1"] == 0.0


def test_greedy_by_score_takes_highest_iou_and_counts_shares():
    images = [
        # the higher-scored prediction takes A even though it is listed second
        ([A], [0], [SHIFTED, A], [0, 0], [0.5, 0.95]),
        ([A, B], [0, 0], [A, B], [0, 3], [0.9, 0.9]),
        ([A, B], [0, 1], [A, B], [0, 1], [0.9, 0.9]),
    ]
    counts = count(images)
    assert counts.matched == {(0, 0): 3, (0, 3): 1, (1, 1): 1}
    assert counts.spurious == {0: 1}  # the duplicate on A in the first image
    assert top_confusions(counts) == [{"true": 0, "predicted": 3, "count": 1, "share": 0.25}]
    o = overall(counts)
    assert o["precision"] == 4 / 6 and o["recall"] == 4 / 5


def test_iou_and_score_thresholds():
    half = [5, 0, 15, 10]  # IoU with A = 1/3
    counts = count([([A], [0], [half], [0], [0.9])])
    assert counts.missed == {0: 1} and counts.spurious == {0: 1}
    assert count([([A], [0], [half], [0], [0.9])], iou_min=0.3).matched == {(0, 0): 1}
    assert count([([A], [0], [A], [0], [0.2])], score_min=0.1).matched == {(0, 0): 1}


def test_numpy_rows():
    np = pytest.importorskip("numpy")
    rows = (np.array([A, B]), np.array([0, 1]), np.array([B]), np.array([1]), np.array([0.9]))
    assert count([rows]).matched == {(1, 1): 1}


def test_empty():
    o = overall(count([]))
    assert math.isnan(o["precision"]) and math.isnan(o["recall"]) and o["F1"] == 0.0
    assert top_confusions(count([])) == []
