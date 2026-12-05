"""Stand-in models for the service tests and the engine runner (no pytest here, so that the
runner can import it): both models on the fixture page."""

from __future__ import annotations

import random
import threading
import time

from scorista import formats
from scorista.layout.predict import NoStaffLines
from scorista.service.fake import FIXTURE, FakeModels


class FixtureModels(FakeModels):
    """Both models on the fixture page: the layout model's boxes from its true layout."""

    names = {"layout": "fixture", "reader": "fixture"}

    def __init__(self, fail_on_page: int | None = None):
        super().__init__()
        self.layout = formats.load(FIXTURE / "pages" / "0001" / "layout.json")
        self.pages = 0
        self.fail_on_page = fail_on_page

    def detect_layout(self, gray, space=None):
        self.pages += 1
        if self.pages == self.fail_on_page:
            raise RuntimeError(f"the layout model failed on page {self.pages}")
        boxes = []
        for s in self.layout["systems"]:
            sts = s["staves"]
            ys = [p[1] for st in sts for line in st["lines"] for p in line]
            xs = [p[0] for st in sts for p in st["lines"][0]]
            boxes.append(
                {"cls": "system", "box": [min(xs), min(ys), max(xs), max(ys)], "score": 0.9}
            )
            for st in sts:
                x0, x1 = st["lines"][0][0][0], st["lines"][0][-1][0]
                y0, y1 = st["lines"][0][0][1], st["lines"][4][0][1]
                boxes.append({"cls": "staff", "box": [x0, y0, x1, y1], "score": 0.9})
                for b in s["barlines"]:
                    for c in b["crossings"]:
                        if c["staff"] == st["id"] and b["kind"] != "start":
                            box = [c["x"] - 10, y0, c["x"] + 10, y1]
                            boxes.append({"cls": "barline", "box": box, "score": 0.9})
        return boxes, 21.26


class GatedModels(FixtureModels):
    """FixtureModels that wait at the start of page `gate` until `go` is set (`entered` says
    they got there), and take `seconds` per page."""

    def __init__(self, gate: int | None = None, seconds: float = 0.0):
        super().__init__()
        self.gate, self.seconds = gate, seconds
        self.entered, self.go = threading.Event(), threading.Event()

    def detect_layout(self, gray, space=None):
        if space is None and self.pages + 1 == self.gate:
            self.entered.set()
            self.go.wait(60)
        if space is None:
            time.sleep(self.seconds)
        return super().detect_layout(gray, space)


class BlankModels(FixtureModels):
    """FixtureModels for which the pages numbered in `blank` (from 1) have no staff lines, as
    the layout model's staff-space estimate finds on a title page or a blank page."""

    def __init__(self, blank=(), **kw):
        super().__init__(**kw)
        self.blank = set(blank)

    def detect_layout(self, gray, space=None):
        if space is None and self.pages + 1 in self.blank:
            self.pages += 1
            raise NoStaffLines("no staff lines found")
        return super().detect_layout(gray, space)


class ShuffledModels(FixtureModels):
    """FixtureModels that hand their detections back in another order on every call, as a
    model may for detections it ranks equally (threads, another machine)."""

    def __init__(self, seed: int):
        super().__init__()
        self.order = random.Random(seed)

    def detect_layout(self, gray, space=None):
        boxes, found = super().detect_layout(gray, space)
        boxes = list(boxes)
        self.order.shuffle(boxes)
        return boxes, found

    def read(self, gray, staves):
        dets = super().read(gray, staves)
        self.order.shuffle(dets)
        return dets
