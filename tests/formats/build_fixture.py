"""Build the end-to-end fixture tests/data/fixtures/trio from tests/data/fixture_trio.mei.

    .venv/bin/python tests/formats/build_fixture.py [--out DIR]

The generator's writer (`scorista.generator.write.write_score`) writes the score folder with
every stage file the generator produces. This script only adds cells.json: example cuts,
which are the cell cutter's task, one of each kind around the first staff's second cell, at
20 px per staff space with 8 staff spaces above and below the staff, without images.
"""

from __future__ import annotations

import argparse
import math
import shutil
import sys
from pathlib import Path

from scorista import formats
from scorista.formats import geometry as geo
from scorista.generator import pagesettings, stage, write

ROOT = Path(__file__).parents[2]
SCORE = ROOT / "tests" / "data" / "fixture_trio.mei"
OUT = ROOT / "tests" / "data" / "fixtures" / "trio"
SETTINGS = {
    **pagesettings.DEFAULT,
    "font": "Leland",
    "spacing_staff": 8,
    "breaks": "encoded",
    "seed": 1,
}
CUT_SPACE = 20  # px per staff space in the example cuts
CUT_ROWS = 8  # staff spaces of margin above and below the staff
CUT_SIDE = 2  # staff spaces of horizontal margin of the cell_margin cut


def example_cuts(layout: dict) -> dict:
    idx = geo.LayoutIndex(layout)
    staff = layout["systems"][0]["staves"][0]
    row = idx.staff_cells[staff["id"]]
    space = staff["staff_space"]
    scale = CUT_SPACE / space
    ids = iter(range(1, 5))

    def cut(kind, cell_ids, x0, x1):
        top = geo.line_y(staff["lines"][0], (x0 + x1) / 2) - CUT_ROWS * space
        return {
            "id": f"x{next(ids)}",
            "kind": kind,
            "staff": staff["id"],
            "cells": cell_ids,
            "width": math.ceil((x1 - x0) * scale),
            "height": CUT_SPACE * (4 + 2 * CUT_ROWS),
            "to_page": [[1 / scale, 0.0, round(x0, 2)], [0.0, 1 / scale, round(top, 2)]],
            "image": None,
        }

    c1, c2 = row[1], row[2]
    (a0, a1), (_, b1) = idx.cell_x_range(c1), idx.cell_x_range(c2)
    s0, s1 = geo.staff_x_range(staff)
    return {
        "format": "scorista-cells",
        "version": formats.VERSION,
        "page": layout["page"],
        "kind": stage.GT,
        "producer": stage.PRODUCER,
        "edited_by": [],
        "cuts": [
            cut("cell", [c1], a0, a1),
            cut("cell_margin", [c1], a0 - CUT_SIDE * space, a1 + CUT_SIDE * space),
            cut("window", [c1, c2], a0, b1),
            cut("strip", row, s0, s1),
        ],
    }


def build(out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.build")
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        write.write_score(SCORE, tmp, SETTINGS, None, score_id="fixture_trio")
        page = tmp / "pages" / "0001"
        formats.dump(example_cuts(formats.load(page / "layout.json")), page / "cells.json")
        problems = formats.validate_score_set(tmp)
        if problems:
            raise SystemExit("fixture does not validate:\n" + "\n".join(problems))
        shutil.rmtree(out, ignore_errors=True)
        tmp.rename(out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    build(args.out)
    print(f"{args.out}: valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
