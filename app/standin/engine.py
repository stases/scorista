"""Stand-in for the app's engine where no models folder exists (development and the app's tests).

    python app/standin/engine.py --project-root DIR --models DIR --port 0 --token T --parent-pid PID

It is the engine itself (`python -m scorista.service`, docs/editor/service.md) with the same
arguments and calls, except that the models do not run: reading a page hands back the fixture
page tests/data/fixtures/trio as the models' output (its true layout and marks, scores of 0.9,
no bar numbers, as the layout model gives none); an image of another size than the fixture's
gets a page without staves (the engine keeps it as a page without music), and an image 1234
pixels wide makes the stand-in model fail (the engine keeps it as a page not read). Everything
after the models runs for real: assembly, checks, the score and its MusicXML.
SCORISTA_STANDIN_DELAY (seconds per page, default 0.5) slows reading down so that progress and
stopping can be seen.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from scorista import formats
from scorista.pipeline import read as pipeline_read
from scorista.service import __main__ as engine
from scorista.service import app as service_app

FIXTURE = Path(__file__).resolve().parents[2] / "tests" / "data" / "fixtures" / "trio" / "pages" / "0001"
STANDIN = {"kind": "model", "name": "stand-in (fixture ground truth)", "version": "1"}
DELAY = float(os.environ.get("SCORISTA_STANDIN_DELAY", "0.5"))


class StandinModels:
    names = {"layout": "stand-in", "reader": "stand-in"}


def _as_model(obj: dict) -> None:
    obj["by"] = "model"
    obj["score"] = 0.9


def fake_read(image, models, page_id, page_number=None, progress=None, seed=0):
    """page.json, layout.json and symbols.json of a page, as pipeline.read.read_page returns them."""
    report = progress or (lambda stage, done, total: None)
    report("layout", 0, 1)
    time.sleep(DELAY / 2)
    if image.size[0] == 1234:
        raise RuntimeError("the stand-in model fails on images 1234 pixels wide")
    head = {"page": page_id, "kind": "prediction", "producer": dict(STANDIN), "edited_by": []}
    layout = {**formats.load(FIXTURE / "layout.json"), **head}
    symbols = {**formats.load(FIXTURE / "symbols.json"), **head}
    fixture = formats.load(FIXTURE / "page.json")
    if image.size != (fixture["width"], fixture["height"]):
        layout.update(systems=[], cells=[], text_blocks=[])
        symbols["marks"] = []
    for s in layout["systems"]:
        for o in (s, *s["staves"], *s["barlines"], *s["groups"]):
            _as_model(o)
    for o in (*layout["text_blocks"], *symbols["marks"]):
        _as_model(o)
    for c in layout["cells"]:
        c["bar"] = {**c["bar"], "number": None, "index": None}
    staves = sum(len(s["staves"]) for s in layout["systems"])
    report("reading staves", 0, staves)
    time.sleep(DELAY / 2)
    report("reading staves", staves, staves)
    page = pipeline_read.page_file(page_id, image.size, page_number)
    return {"page.json": page, "layout.json": layout, "symbols.json": symbols}


if __name__ == "__main__":
    service_app.read_page = fake_read
    engine.load_models = lambda folder: StandinModels()
    sys.exit(engine.main())
