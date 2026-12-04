"""Label boxes checked against the drawn ink, staff positions against pitch plus clef.

These are the prototype's checks from research/13 (spikes/label_extraction):

* pixel check: a sample of up to 40 labels per class on the first page of each
  score is rendered in isolation and its ink box compared with the label box.
  Text labels are left out of the statistics: their boxes come from an isolated
  render already, so they are not an independent check.
* staff positions: every notehead's position measured from the staff lines must
  equal the one computed from written pitch and the active clef.
* coverage: every drawn primitive belongs to a label.

The full runs (`-m slow`) assert the report's figures at the report's precision:
mean edge error 0.27 px and 99.3 % of labels within 1 px on all four edges.  The
fast test checks one small page (137 labels), too few for those aggregates (one
loose flat, 1.24 px, moves the share by 0.7 points); it asserts a mean of at most
0.30 px instead.  Every label must also have at most 1 px of ink outside its box
and at most 2 px of box beyond its ink (research/13: 0.98 and 1.90 px at worst).

Five of the seven scores are not committed; fetch them with
`tests/generator/fetch_scores.py` before running `pytest -m slow`.
"""

import collections
import os
import random
import statistics
from pathlib import Path

import pytest
import verovio

from scorista.generator import pixelcheck, render, staffpos, svglabels

DATA = Path(__file__).parents[1] / "data"
FETCHED = Path(os.environ.get("SCORISTA_DATA", "/nonexistent")) / "test_scores" / "label_extraction"

MAX_PAGES = 3
PIXEL_PER_CLASS = 40
MEAN_EDGE_ERROR_PX = 0.27
WITHIN_1PX = 0.993
MAX_INK_OUTSIDE_PX = 1.0
MAX_LOOSENESS_PX = 2.0
MAX_POSITION_RESIDUAL = 0.25  # half-spaces; rounding is ambiguous at 0.5

# research/13, Leipzig, first three pages: (labels, noteheads)
COUNTS_LEIPZIG = {
    "stress.mei": (138, 36),
    "Accidentals.xml": (40, 12),
    "Notations.xml": (77, 22),
    "Bach_Invention_No_1_BVW.772.xml": (1306, 467),
    "Schubert_Lindenbaum.mei": (1175, 391),
    "schoenberg_op19_2.xml": (374, 102),
    "mazurka06-2.krn": (2270, 789),
}
ALL_SCORES = list(COUNTS_LEIPZIG)
# The first two runs of research/13, and the other four scores in its two extra fonts.
# Its third run (denser layout) is not repeated: its options are not fully recorded.
RUNS = {
    "7 scores x Leipzig/Bravura/Leland": (ALL_SCORES, ["Leipzig", "Bravura", "Leland"]),
    "3 scores x Petaluma/Gootville": (
        ["stress.mei", "Bach_Invention_No_1_BVW.772.xml", "Schubert_Lindenbaum.mei"],
        ["Petaluma", "Gootville"]),
    "other 4 scores x Petaluma/Gootville": (
        ["Accidentals.xml", "Notations.xml", "schoenberg_op19_2.xml", "mazurka06-2.krn"],
        ["Petaluma", "Gootville"]),
}


def score_path(name: str) -> Path:
    for d in (DATA, FETCHED):
        if (d / name).exists():
            return d / name
    pytest.fail(f"{name} not found; run: python tests/generator/fetch_scores.py")


def check_score(name, font, pixel_per_class=PIXEL_PER_CLASS):
    """Labels, staff positions and pixel errors for the first pages of one score."""
    tk = render.load(render.make_toolkit(font), score_path(name))
    mei = tk.getMEI()
    sym, staff_n_of = staffpos.symbolic_positions(mei), staffpos.staff_ids_by_n(mei)
    res = {"labels": collections.Counter(), "positions": [], "errors": [], "missing": [],
           "unlabelled": []}
    rng = random.Random(f"{name}/{font}")
    for pno in range(1, min(tk.getPageCount(), MAX_PAGES) + 1):
        svg, zoom = render.render_page(tk, pno)
        page = svglabels.parse_page(svg, zoom)
        res["labels"].update(lab.cls for lab in page.labels)
        res["unlabelled"] += page.unlabelled
        res["positions"] += staffpos.note_positions(page, sym, staff_n_of)
        if pno != 1:
            continue
        by_cls = collections.defaultdict(list)
        for lab in page.labels:
            if lab.elems:
                by_cls[lab.cls].append(lab)
        for labs in by_cls.values():
            k = len(labs) if pixel_per_class is None else min(pixel_per_class, len(labs))
            for lab in rng.sample(labs, k):
                if lab.text_only:
                    continue
                ink = pixelcheck.ink_box(page, lab, zoom)
                if ink is None:
                    res["missing"].append(lab.id)
                else:
                    res["errors"].append(pixelcheck.edge_errors(lab.box, ink))
    return res


def box_stats(errors):
    """Mean |edge error|, share of labels with all edges within 1 px, max ink
    outside the box, max looseness (box beyond the ink), all in px."""
    mean = statistics.mean(abs(e) for err in errors for e in err)
    within = sum(all(abs(e) <= 1.0 for e in err) for err in errors) / len(errors)
    outside = max(max(err[0], err[1], -err[2], -err[3]) for err in errors)
    loose = max(max(-err[0], -err[1], err[2], err[3]) for err in errors)
    return mean, within, outside, loose


def assert_boxes(errors, missing, mean_max=MEAN_EDGE_ERROR_PX, within_min=WITHIN_1PX):
    mean, within, outside, loose = box_stats(errors)
    print(f"pixel check: n={len(errors)} mean|err|={mean:.3f} px within 1 px={within:.4f} "
          f"max ink outside={outside:.2f} px max looseness={loose:.2f} px")
    assert not missing
    assert round(mean, 2) <= mean_max
    assert round(within, 3) >= within_min
    assert outside <= MAX_INK_OUTSIDE_PX
    assert loose <= MAX_LOOSENESS_PX


def assert_positions(rows):
    wrong = [r for r in rows if r["sym"] != r["geo"]]
    residual = max(abs(r["raw"] - r["geo"]) for r in rows)
    print(f"staff positions: noteheads={len(rows)} disagree={len(wrong)} "
          f"max residual={residual:.3f}")
    assert not wrong
    assert residual < MAX_POSITION_RESIDUAL


def test_verovio_version():
    # the SVG structure the labels rely on (ids, nesting, quirks) is not documented
    assert verovio.toolkit(False).getVersion().split("-")[0] == "6.4.1"


def test_stress_all_labels():
    res = check_score("stress.mei", "Leipzig", pixel_per_class=None)
    assert sum(res["labels"].values()) == COUNTS_LEIPZIG["stress.mei"][0]
    assert len(res["positions"]) == COUNTS_LEIPZIG["stress.mei"][1]
    assert res["unlabelled"] == []
    assert_boxes(res["errors"], res["missing"], mean_max=0.30, within_min=0.0)
    assert_positions(res["positions"])
    # the stress score's traps: cross-staff notes, grace note, notes under the 8va
    assert any(r["cross"] for r in res["positions"])
    assert any(r["grace"] for r in res["positions"])
    assert any(r["oct_ges"] for r in res["positions"])


def test_lyrics_and_positions():
    res = check_score("Schubert_Lindenbaum.mei", "Leipzig", pixel_per_class=0)
    assert res["unlabelled"] == []
    assert res["labels"]["other:syl"] > 0
    assert (sum(res["labels"].values()), len(res["positions"])) == \
        COUNTS_LEIPZIG["Schubert_Lindenbaum.mei"]
    assert_positions(res["positions"])


@pytest.mark.slow
@pytest.mark.parametrize("run", RUNS)
def test_full_run(run):
    names, fonts = RUNS[run]
    errors, missing, rows, unlabelled = [], [], [], []
    for name in names:
        for font in fonts:
            res = check_score(name, font)
            errors += res["errors"]
            missing += res["missing"]
            rows += res["positions"]
            unlabelled += res["unlabelled"]
            if font == "Leipzig":
                assert (sum(res["labels"].values()), len(res["positions"])) == \
                    COUNTS_LEIPZIG[name]
    print(run)
    assert unlabelled == []
    assert_positions(rows)
    assert_boxes(errors, missing)
