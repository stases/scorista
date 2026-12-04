"""Render real scores with sampled page layouts and check their layout geometry.

For each score, three pages with three sampled settings: page 1 and two pages drawn from
the seed.  Per page it records the systems that fit the page, barlines against bars,
trailing regions, text runs per role, staff spaces across the page and the label checks
(drawn marks without a label, label boxes without ink, noteheads whose position from the
staff lines differs from the one from pitch and clef, barline boxes against their ink),
draws the layout (`overlay.draw_layout`) and prints a table per kind of score.

Reads `$SCORISTA_DATA/openscore`, so it runs on `delta`:

    srun -n 1 -p delta -A deltausers --gres=gpu:0 -c 4 --mem=8G -t 20 \
        .venv/bin/python scripts/layout_check.py OUT_DIR
"""

from __future__ import annotations

import collections
import csv
import json
import os
import random
import sys
import zlib
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from scorista.generator import (
    layout,
    overlay,
    pagesettings,
    pixelcheck,
    render,
    staffpos,
    svglabels,
)

ROOT = Path(__file__).resolve().parents[1]
QUARTETS = ["sq7872392", "sq23655934", "sq7577795", "sq10313029", "sq7295726"]
ORCHESTRA = [
    "Orchestra/data/Brahms,_Johannes/Symphony_No.1,_Op.68/2/Brahms_Op.68_2.mxl",
    "Orchestra/data/Bruckner,_Anton/Symphony_No.5,_WAB.105/2/Bruckner_WAB.105_2.mxl",
]
SONGS = [
    "Lieder/scores/Schumann,_Robert/Liederkreis,_Op.39/05_Mondnacht/lc4987640.mxl",
    "Lieder/scores/Schubert,_Franz/_/Gretchen_am_Spinnrade,_D.118/lc7111114.mxl",
]
PAGES = 3


def scores(data: Path) -> list:
    rows = {
        r["score_id"]: r
        for r in csv.DictReader(
            (ROOT / "splits/quartets.tsv").read_text().splitlines(), delimiter="\t"
        )
    }
    out = []
    for sid in QUARTETS:
        assert rows[sid]["split"] == "render_train", sid  # never a validation or sealed work
        out.append(("quartet", data / "StringQuartets/scores" / rows[sid]["path"] / f"{sid}.mxl"))
    out += [("orchestra", data / p) for p in ORCHESTRA]
    out += [("song", data / p) for p in SONGS]
    return out


def check_page(job) -> dict:
    kind, path, k, out = job
    seed = zlib.crc32(f"{path.name}/{k}".encode())
    settings = pagesettings.sample(seed)
    total = pagesettings.load(path, settings).getPageCount()
    page_no = 1 if k == 0 else random.Random(seed).randint(1, total)
    r = pagesettings.render_page(path, settings, page_no)
    page = svglabels.parse_page(r.svg, r.zoom)
    mei = r.tk.getMEI()
    lay = layout.page_layout(page, mei, r.settings)
    img = render.rasterise(page.svg(), r.zoom)
    rows = staffpos.note_positions(
        page, staffpos.symbolic_positions(mei), staffpos.staff_ids_by_n(mei)
    )
    bad_barlines = 0
    for lab in [lab for lab in page.labels if lab.cls == "barline"][:20]:
        ink = pixelcheck.ink_box(page, lab, r.zoom)
        if ink is None or max(abs(e) for e in pixelcheck.edge_errors(lab.box, ink)) > 1:
            bad_barlines += 1
    claimed, inked, unclaimed_inked = gap_ink(img, lay)
    name = f"{kind}_{path.stem}_s{k}_p{r.page_no}"
    overlay.draw_layout(img, lay).save(out / f"{name}.png")
    return {
        "name": name,
        "kind": kind,
        "page": r.page_no,
        "pages": r.tk.getPageCount(),
        "settings": r.settings,
        "refit": r.settings["staff_spaces_across"] != settings["staff_spaces_across"],
        "fits": lay.fits,
        "systems": len(lay.systems),
        "systems_fit": sum(
            s.ink[1] >= 0 and s.ink[3] <= lay.height and s.ink[0] >= 0 and s.ink[2] <= lay.width
            for s in lay.systems
        ),
        "staves": [len(s.staves) for s in lay.systems],
        "hidden": [len(s.hidden) for s in lay.systems],
        "bars": len(lay.bars),
        "barlines": sum(b.kind != "start" for b in lay.barlines),
        "groups": collections.Counter(g.kind for s in lay.systems for g in s.groups),
        "bars_without_right_barline": sum(b.right is None for b in lay.bars),
        "staff_barlines": sum(1 for lab in page.labels if lab.cls == "barline" and lab.staff),
        "kinds": collections.Counter(b.kind for b in lay.barlines),
        "through": sum(
            any(len(c) > 1 for c in b.connects) for b in lay.barlines if b.kind != "start"
        ),
        "trailing": sum(bool(t.symbols) for t in lay.trailing),
        "roles": collections.Counter(t.role for t in lay.texts),
        "across": round(lay.staff_spaces_across, 1),
        "unlabelled": len(page.unlabelled),
        "blank": len(pixelcheck.blank_labels(img, page)),
        "noteheads": len(rows),
        "position_unknown": sum(x["sym"] is None for x in rows),
        "position_disagree": sum(x["sym"] is not None and x["geo"] != x["sym"] for x in rows),
        "barlines_off_ink": bad_barlines,
        "gaps_claimed": claimed,
        "gaps_claimed_inked": inked,
        "gaps_unclaimed_inked": unclaimed_inked,
    }


def gap_ink(img, lay) -> tuple[int, int, int]:
    """Gaps between neighbouring staves at each barline: how many the barline claims to
    cross (`connects`), how many of those have ink within its x extent halfway down the
    gap, and how many gaps it does not claim have ink there."""
    grey = np.asarray(img.convert("L"))
    rows = {s.index: s.staves for s in lay.systems}
    claimed = inked = unclaimed_inked = 0
    for b in lay.barlines:
        joined = {(a, c) for group in b.connects for a, c in zip(group, group[1:], strict=False)}
        x0, x1 = int(b.box[0]), int(np.ceil(b.box[2]))
        for a, c in zip(rows[b.system], rows[b.system][1:], strict=False):
            y = round((a.line_ys[-1] + c.line_ys[0]) / 2)
            ink = bool((grey[y, x0:x1] < 128).any())
            if (a.n, c.n) in joined:
                claimed += 1
                inked += ink
            else:
                unclaimed_inked += ink
    return claimed, inked, unclaimed_inked


def main(out: str) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    data = Path(os.environ["SCORISTA_DATA"]) / "openscore"
    jobs = [(kind, path, k, out) for kind, path in scores(data) for k in range(PAGES)]
    with Pool(int(os.environ.get("SLURM_CPUS_PER_TASK", "1"))) as pool:
        pages = pool.map(check_page, jobs, chunksize=1)
    (out / "pages.json").write_text(json.dumps(pages, indent=1, default=dict))
    for kind in ("quartet", "orchestra", "song"):
        summary(kind, [p for p in pages if p["kind"] == kind])


def summary(kind: str, ps: list) -> None:
    def s(key):
        return sum(p[key] for p in ps)

    def counts(key):
        return dict(sum((collections.Counter(p[key]) for p in ps), collections.Counter()))

    lines = [
        f"{len(ps)} pages, fitting the page {s('fits')}, refitted {s('refit')}",
        f"systems {s('systems')}, fitting the page {s('systems_fit')}",
        f"staves per system {[p['staves'] for p in ps]}",
        f"hidden staves per system {[p['hidden'] for p in ps]}",
        f"bars {s('bars')}, barlines {s('barlines')} {counts('kinds')}",
        f"barlines (start lines apart) drawn through more than one staff {s('through')}",
        f"group symbols {counts('groups')}",
        f"bars without a printed right barline {s('bars_without_right_barline')}",
        f"staff-level barlines (not returned) {s('staff_barlines')}",
        f"bars whose courtesy signature went to a trailing region {s('trailing')}",
        f"text runs {counts('roles')}",
        f"staff spaces across {sorted(p['across'] for p in ps)}",
        f"gaps between staves claimed crossed {s('gaps_claimed')}, with ink "
        f"{s('gaps_claimed_inked')}; gaps not claimed with ink {s('gaps_unclaimed_inked')}",
        f"unlabelled {s('unlabelled')}, blank labels {s('blank')}, barlines off ink "
        f"{s('barlines_off_ink')}",
        f"noteheads {s('noteheads')}, without a position from pitch and clef "
        f"{s('position_unknown')}, disagreeing {s('position_disagree')}",
    ]
    print(f"== {kind}")
    for line in lines:
        print("   " + line)


if __name__ == "__main__":
    main(sys.argv[1])
