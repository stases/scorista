"""The second reader's loss and dataset under Ultralytics (needs torch and Ultralytics:
skipped in the default environment, run in the training environment)."""

import copy
import json
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("ultralytics")

from scorista.reader import strips_v2 as sv  # noqa: E402
from scorista.reader.train_v2 import ReaderV2Task, parse_mix, parse_sets, v2_classes  # noqa: E402

PAGE = Path(__file__).parents[1] / "data/fixtures/trio/pages/0001"


@pytest.fixture(scope="module")
def ns():
    return v2_classes(ReaderV2Task())


def test_ignore_mask_marks_anchor_points_inside_boxes(ns):
    feats = [torch.zeros(1, 1, 52, 160), torch.zeros(1, 1, 26, 80), torch.zeros(1, 1, 13, 40)]
    strides = torch.tensor([8.0, 16.0, 32.0])
    boxes = [np.array([[0.0, 0.0, 15.0, 15.0]]), np.zeros((0, 4))]
    mask = ns.ignore_mask(feats, strides, boxes, "cpu")
    assert mask.shape == (2, 52 * 160 + 26 * 80 + 13 * 40)
    # stride 8: points (4, 4), (12, 4), (4, 12), (12, 12); stride 16: (8, 8); none at 32
    assert int(mask[0].sum()) == 5 and not mask[1].any()


@pytest.fixture(scope="module")
def model():
    from ultralytics.cfg import get_cfg
    from ultralytics.nn.tasks import DetectionModel

    torch.manual_seed(0)
    m = DetectionModel("yolo26n.yaml", nc=4, verbose=False)
    m.args = get_cfg()
    m.train()
    return m


def losses(criterion, preds, batch):
    """(total, [(per-anchor BCE, foreground mask) of each head])."""
    seen = []
    heads = (criterion.one2many, criterion.one2one)
    hooks = [
        h.bce.register_forward_hook(lambda m, i, out: seen.append((out.detach(), m.fg)))
        for h in heads
    ]
    try:
        total, _ = criterion(preds, batch)
    finally:
        for h in hooks:
            h.remove()
    return total, seen


def test_installed_criterion_masks_only_unassigned_points(ns, model):
    from ultralytics.utils.loss import E2ELoss

    x = torch.rand(2, 3, 128, 256)
    preds = model(x)
    batch = {
        "batch_idx": torch.tensor([0.0, 0.0, 1.0]),
        "cls": torch.tensor([[1.0], [2.0], [3.0]]),
        "bboxes": torch.tensor([[0.3, 0.5, 0.1, 0.3], [0.7, 0.4, 0.05, 0.2], [0.5, 0.5, 0.2, 0.2]]),
    }
    stock = E2ELoss(model)(preds, batch)[0]
    ns.install_criterion(model)
    ours = model.criterion
    empty = {**batch, "ignore": [np.zeros((0, 4)), np.zeros((0, 4))]}
    assert torch.equal(ours(preds, empty)[0], stock)  # no ignore boxes: the stock loss exactly

    cover = {**batch, "ignore": [np.array([[0, 0, 256, 128.0]])] * 2}
    total, _ = losses(ours, preds, cover)
    assert total.sum() < stock.sum()  # the mask reaches both heads' loss


def test_assigned_points_with_zero_score_keep_their_loss(ns):
    """Predicted boxes of zero size overlap no target: the assigner still makes points
    foreground, with a target score of zero (a head with 16 points, one target over the whole
    input). Under a covering ignore box they must keep their loss, on both heads."""
    from types import SimpleNamespace

    from ultralytics.cfg import get_cfg

    class Head(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.p = torch.nn.Parameter(torch.zeros(1))
            self.model = [SimpleNamespace(reg_max=1, stride=torch.tensor([8.0]), nc=2)]
            self.args = get_cfg()

    head = Head()
    ns.install_criterion(head)
    preds = {
        k: {
            "boxes": torch.zeros(1, 4, 16),
            "feats": [torch.zeros(1, 8, 4, 4)],
            "scores": torch.ones(1, 2, 16),
        }
        for k in ("one2many", "one2one")
    }
    batch = {"batch_idx": torch.tensor([0]), "cls": torch.tensor([0.0])}
    batch["bboxes"] = torch.tensor([[0.5, 0.5, 1.0, 1.0]])
    # a deep copy (as the EMA model's criterion) must work on its own
    criterion = copy.deepcopy(head.criterion)
    _, seen = losses(criterion, preds, {**batch, "ignore": [np.array([[0, 0, 32, 32.0]])]})
    _, plain = losses(criterion, preds, {**batch, "ignore": [np.zeros((0, 4))]})
    for (masked, fg), (full, _) in zip(seen, plain, strict=True):
        assert fg.any()
        assert torch.equal(masked[fg], full[fg])  # assigned points keep their loss
        assert masked[~fg].eq(0).all()  # every unassigned point under the box is free


def test_dataset_emits_the_class_file_ids(ns):
    from ultralytics.cfg import get_cfg

    names = [c["name"] for c in json.loads(sv.CLASS_FILE.read_text())["classes"]]
    data = {"names": dict(enumerate(names)), "nc": len(names), "channels": 3}
    refs = [sv.StripRef(str(PAGE), "st1", 0), sv.StripRef(str(PAGE), "st2", 1)]
    ds = ns.RenderedStrips(
        refs, "clean", data=data, imgsz=1280, batch_size=2, augment=False,
        hyp=get_cfg(), rect=True, cache=None, stride=32, pad=0.0, prefix="",
    )  # fmt: skip
    for k, ref in enumerate(refs):
        item = ds[k]
        s = sv.make_strip(sv.Page.load(PAGE), ref, "clean", 0)
        got = item["cls"].view(-1).int().tolist()
        assert got == [names.index(n) for n, _ in s.targets]
        h, w = item["img"].shape[1:]
        xywh = item["bboxes"].numpy() * [w, h, w, h]
        stems = [names.index("stem") for n, _ in s.targets if n == "stem"]
        tall = [c for c, b in zip(got, xywh, strict=True) if b[3] > 5 * b[2] and b[2] < 8]
        assert stems and set(tall) <= {names.index("stem"), names.index("barline.single")}


def test_options():
    assert parse_sets(["a", "b:0.5"]) == [("a", 1.0), ("b", 0.5)]
    assert parse_mix("clean=0.5,scan_low=0.5") == {"clean": 0.5, "scan_low": 0.5}
    with pytest.raises(SystemExit):
        ReaderV2Task(mix={"engraved_full": 1.0})
    with pytest.raises(SystemExit):
        ReaderV2Task(mix={"clean": 0.0, "scan_low": 0.0})
