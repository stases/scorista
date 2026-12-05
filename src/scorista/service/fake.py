"""`--fake`: the fixture page served with its ground truth as if a model had read it.

The project gets a copy of `tests/data/fixtures/trio` in which layout, symbols and text are
predictions of a "model" whose scores are drawn from a seeded generator (about one mark in
seven below 0.5, so that the editor has doubtful marks to show), and events are a prediction
of a "rule". truth.json is left out. `FakeModels` reads a staff again by handing back the
fixture's marks nearest to it, through the same conversion as the reader's detections; it
cannot read new pages.
"""

from __future__ import annotations

import random
from pathlib import Path

from scorista import formats
from scorista.formats import geometry as geo
from scorista.formats.schema import family
from scorista.pipeline import downstream

from .project import Project, new_page_entry

FIXTURE = Path(__file__).resolve().parents[3] / "tests" / "data" / "fixtures" / "trio"
FAKE = {"kind": "model", "name": "fake (fixture ground truth)", "version": "1"}
LOW_SHARE = 0.15


def _score(rng: random.Random) -> float:
    if rng.random() < LOW_SHARE:
        return round(rng.uniform(0.1, 0.5), 4)
    return round(rng.uniform(0.6, 1.0), 4)


def _as_model(objs, rng) -> None:
    for o in objs:
        o["by"] = "model"
        o["score"] = _score(rng)


def _prediction(obj: dict, producer: dict) -> dict:
    return {**obj, "kind": "prediction", "producer": dict(producer), "edited_by": []}


def init_fake_project(root: Path, seed: int = 0) -> Project:
    """A project folder holding the fixture's pages as model output."""
    rng = random.Random(seed)
    project = Project(root, title="fixture trio (ground truth served as model output)")
    entries = []
    for folder in sorted((FIXTURE / "pages").iterdir()):
        layout = _prediction(formats.load(folder / "layout.json"), FAKE)
        for s in layout["systems"]:
            _as_model([s, *s["staves"], *s["barlines"], *s["groups"]], rng)
        _as_model(layout["text_blocks"], rng)
        symbols = _prediction(formats.load(folder / "symbols.json"), FAKE)
        _as_model(symbols["marks"], rng)
        text = _prediction(formats.load(folder / "text.json"), FAKE)
        _as_model(text["blocks"], rng)
        events = _prediction(formats.load(folder / "events.json"), {**FAKE, "kind": "rule"})
        files = {
            "page.json": formats.load(folder / "page.json"),
            "layout.json": layout,
            "symbols.json": symbols,
            "text.json": text,
            "events.json": events,
        }
        try:
            flags = downstream.flags(layout, symbols, events)
            files["flags.json"] = {"page": layout["page"], "flags": flags}
            stale = []
        except downstream.NotAvailable:
            stale = ["flags"]
        project.stage_page("fixture", folder.name, files, (folder / "page.png").read_bytes())
        entries.append(new_page_entry(folder.name, stale))
    project.add_pages("fixture", entries)
    return project


def ensure_fake_project(root: Path, seed: int = 0) -> Project:
    """The fake project at `root`: made from the fixture when the folder holds no project;
    an existing one is served as it is, with its edits."""
    if (root / "project.json").exists():
        return Project(root)
    if root.exists() and any(root.iterdir()):
        raise ValueError(f"{root} is not empty and holds no project")
    return init_fake_project(root, seed)


class FakeModels:
    """Stands in for the two models: reads staves again from the fixture's marks."""

    names = {"layout": "fake", "reader": "fake"}

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)
        self.marks = []
        for folder in sorted((FIXTURE / "pages").iterdir()):
            self.marks += formats.load(folder / "symbols.json")["marks"]

    def detect_layout(self, gray, space=None):
        raise downstream.NotAvailable("the fake service has no layout model")

    def read(self, gray, staves: list) -> list[dict]:
        """Detections as the reader gives them: each fixture mark on the staff nearest to it."""
        from scorista.reader.predict import nearest_staff

        out = []
        for m in self.marks:
            b = m["box"]
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            i = nearest_staff(staves, cx, cy)
            st = staves[i]
            if st.distance(cx, cy) > 6 * st.space():
                continue
            cls = m["cls"]
            if family(cls) == "notehead":
                lines = [[[x, y] for x, y in zip(st.xs, line, strict=True)] for line in st.lines]
                p = geo.measured_position({"lines": lines}, b)
                cls += f"_p{p:+03d}" if abs(p) <= 12 else "_above" if p > 0 else "_below"
            out.append(
                {
                    "cls": cls,
                    "box": list(b),
                    "score": _score(self.rng),
                    "staff": i,
                    "position": None,
                }
            )
        return out
