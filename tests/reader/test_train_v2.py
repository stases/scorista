"""The second reader's ignore handling in the loss (needs torch and Ultralytics: skipped in the
default environment, run in the training environment)."""

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("ultralytics")

from scorista.reader.train_v2 import ReaderV2Task, parse_mix, parse_sets, v2_classes  # noqa: E402


@pytest.fixture(scope="module")
def ns():
    return v2_classes(ReaderV2Task())


def test_ignore_mask_marks_anchor_points_inside_boxes(ns):
    feats = [torch.zeros(1, 1, 52, 160), torch.zeros(1, 1, 26, 80), torch.zeros(1, 1, 13, 40)]
    strides = torch.tensor([8.0, 16.0, 32.0])
    boxes = [torch.tensor([[0.0, 0.0, 15.0, 15.0]]).numpy(), torch.zeros(0, 4).numpy()]
    mask = ns.ignore_mask(feats, strides, boxes, "cpu")
    assert mask.shape == (2, 52 * 160 + 26 * 80 + 13 * 40)
    # stride 8: points (4, 4), (12, 4), (4, 12), (12, 12); stride 16: (8, 8); none at 32
    assert int(mask[0].sum()) == 5 and not mask[1].any()


def test_masked_bce_frees_only_unassigned_points(ns):
    bce = ns.MaskedBCE()
    pred = torch.full((1, 3, 2), 2.0)
    target = torch.zeros(1, 3, 2)
    target[0, 1, 0] = 0.8  # point 1 is assigned to a target
    full = bce(pred, target)
    bce.mask = torch.tensor([[True, True, False]])
    masked = bce(pred, target)
    assert masked[0, 0].eq(0).all()  # inside an ignore box, unassigned: no penalty
    assert torch.equal(masked[0, 1], full[0, 1])  # assigned: trained as usual
    assert torch.equal(masked[0, 2], full[0, 2])  # outside: a normal negative


def test_options():
    assert parse_sets(["a", "b:0.5"]) == [("a", 1.0), ("b", 0.5)]
    assert parse_mix("clean=0.5,scan_low=0.5") == {"clean": 0.5, "scan_low": 0.5}
    with pytest.raises(SystemExit):
        ReaderV2Task(mix={"engraved_full": 1.0})
