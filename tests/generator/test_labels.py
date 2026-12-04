"""Label boxes checked against the drawn ink, staff positions against pitch plus clef.

The prototype's checks from research/13 (spikes/label_extraction):

* pixel check: a sample of up to 40 labels per class on the first page of each
  score is rendered in isolation and its ink box compared with the label box.
  Text labels are left out of the statistics: their boxes come from an isolated
  render already, so they are not an independent check.
* staff positions: every notehead's position measured from the staff lines must
  equal the one computed from written pitch and the active clef.
* coverage: every drawn primitive belongs to a label.

Added after review: every label box must contain ink in the delivered page image
(`pixelcheck.blank_labels`), at least half of each pixel-checked label's own ink
must be dark in that image (`pixelcheck.ink_on_page`; drawn labels score 0.70 or
more, labels of hidden notes 0.33 or less), label ids are unique on a page,
every notehead has exactly one position, and a fixed list of symbols (class, id,
position) must come out in order.  Verovio's generated ids are made
deterministic with `xmlIdSeed`.

The full runs (`-m slow`) assert the report's figures at the report's precision:
mean edge error 0.27 px and 99.3 % of labels within 1 px on all four edges, on
the report's sample sizes.  The fast test checks one small page (137 labels),
too few for those aggregates (one loose flat, 1.24 px, moves the share by 0.7
points); it asserts a mean of at most 0.30 px instead.  Every label must also
have at most 1 px of ink outside its box and at most 2 px of box beyond its ink
(research/13: 0.98 and 1.90 px at worst).

Five of the seven scores are not committed; fetch them with
`tests/generator/fetch_scores.py` before running `pytest -m slow`.
"""

import collections
import os
import random
import statistics
from pathlib import Path

import numpy as np
import pytest
import verovio

from scorista.generator import pixelcheck, render, staffpos, svglabels

DATA = Path(__file__).parents[1] / "data"
FETCHED = Path(os.environ.get("SCORISTA_DATA", "/nonexistent")) / "test_scores" / "label_extraction"

SEED = {"xmlIdSeed": 1}
MAX_PAGES = 3
PIXEL_PER_CLASS = 40
MEAN_EDGE_ERROR_PX = 0.27
WITHIN_1PX = 0.993
MAX_INK_OUTSIDE_PX = 1.0
MAX_LOOSENESS_PX = 2.0
MAX_POSITION_RESIDUAL = 0.25  # half-spaces; rounding is ambiguous at 0.5
MIN_INK_ON_PAGE = 0.5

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
# The first two runs of research/13 and the other four scores in its two extra fonts,
# with the number of pixel-checked labels (research/13: 5,175 and 1,708).  Its third
# run (denser layout) is not repeated: its options are not fully recorded.
RUNS = {
    "7 scores x Leipzig/Bravura/Leland": (ALL_SCORES, ["Leipzig", "Bravura", "Leland"], 5175),
    "3 scores x Petaluma/Gootville": (
        ["stress.mei", "Bach_Invention_No_1_BVW.772.xml", "Schubert_Lindenbaum.mei"],
        ["Petaluma", "Gootville"],
        1708,
    ),
    "other 4 scores x Petaluma/Gootville": (
        ["Accidentals.xml", "Notations.xml", "schoenberg_op19_2.xml", "mazurka06-2.krn"],
        ["Petaluma", "Gootville"],
        1728,
    ),
}

# stress.mei, Leipzig, xmlIdSeed 1: every label of measure 1 in order, with the
# notehead positions from pitch and clef (0 = bottom line).  Treble clef: E4 = 0,
# so G4 = 2, A5 = 10, C6 = 12, E6 = 14.  Bass clef: G2 = 0, so A2 = 1, E3 = 5, C4 = 10.
STRESS_MEASURE_1 = [
    ("clef", "q8kt53j", None),
    ("keySig", "rapdi2a", None),
    ("keyAccidental", "scjmehr", None),
    ("keyAccidental", "t1rmores", None),
    ("keyAccidental", "u1fnttnl", None),
    ("timeSig", "vr90ud3", None),
    *[("ledgerLine", f"va734np-ledger{i}", None) for i in range(8, 14)],
    ("beam", "x15wwqth", None),
    ("notehead", "yv3lqdm-head", 10),
    ("stem", "dxvimeh", None),  # A5
    ("notehead", "z2gqwr3-head", 12),
    ("stem", "er631e3", None),  # C6
    ("notehead", "a1pfogn4-head", 14),
    ("dot", "g1gv1amb", None),  # E6.
    ("stem", "frvbxh6", None),
    ("notehead", "b8j2ung-head", 2),
    ("stem", "hpvbxwl", None),  # G4
    ("flag", "i1yz9fdu", None),
    ("accidental", "c1ahluu1", None),
    ("clef", "w8re4ka", None),
    ("keySig", "xfke4ut", None),
    ("keyAccidental", "y1uxmz7w", None),
    ("keyAccidental", "z1xnru6g", None),
    ("keyAccidental", "a397pa4", None),
    ("timeSig", "b11f58t1", None),
    ("ledgerLine", "d1iiegxs-ledger32", None),
    ("stem", "j16qode7", None),
    ("notehead", "g14xmp24-head", 1),
    ("notehead", "hju2rxn-head", 5),  # A2, E3
    ("notehead", "izodm98-head", 10),  # C4
    ("rest", "j1mj6nxn", None),
    ("barline", "ushell2", None),
]


def score_path(name: str) -> Path:
    for d in (DATA, FETCHED):
        if (d / name).exists():
            return d / name
    pytest.fail(f"{name} not found; run: python tests/generator/fetch_scores.py")


def render_first_page(name, font, options=None):
    """(page, zoom, positions by note id) for page 1 of a score."""
    tk = render.load(render.make_toolkit(font, {**SEED, **(options or {})}), score_path(name))
    mei = tk.getMEI()
    svg, zoom = render.render_page(tk, 1)
    page = svglabels.parse_page(svg, zoom)
    rows = staffpos.note_positions(
        page, staffpos.symbolic_positions(mei), staffpos.staff_ids_by_n(mei)
    )
    return page, zoom, rows


def check_score(name, font, pixel_per_class=PIXEL_PER_CLASS):
    """Labels, staff positions, pixel errors and page-image checks for the first pages."""
    tk = render.load(render.make_toolkit(font, SEED), score_path(name))
    mei = tk.getMEI()
    sym, staff_n_of = staffpos.symbolic_positions(mei), staffpos.staff_ids_by_n(mei)
    res = {
        "labels": collections.Counter(),
        "positions": [],
        "errors": [],
        "missing": [],
        "unlabelled": [],
        "blank": [],
        "off_page": [],
        "duplicate_ids": [],
    }
    rng = random.Random(f"{name}/{font}")
    for pno in range(1, min(tk.getPageCount(), MAX_PAGES) + 1):
        svg, zoom = render.render_page(tk, pno)
        page = svglabels.parse_page(svg, zoom)
        res["labels"].update(lab.cls for lab in page.labels)
        res["unlabelled"] += page.unlabelled
        rows = staffpos.note_positions(page, sym, staff_n_of)
        res["positions"] += rows
        ids = collections.Counter(lab.id for lab in page.labels)
        res["duplicate_ids"] += [i for i, n in ids.items() if n > 1]
        heads = [lab.note_id for lab in page.labels if lab.cls == "notehead"]
        assert sorted(r["id"] for r in rows) == sorted(heads)  # one position per notehead
        img = render.rasterise(page.svg(), zoom)
        assert img.size == (page.width, page.height)
        res["blank"] += [(pno, lab.cls, lab.id) for lab in pixelcheck.blank_labels(img, page)]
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
                if pixelcheck.ink_on_page(page, lab, zoom, img) < MIN_INK_ON_PAGE:
                    res["off_page"].append(lab.id)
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
    print(
        f"pixel check: n={len(errors)} mean|err|={mean:.3f} px within 1 px={within:.4f} "
        f"max ink outside={outside:.2f} px max looseness={loose:.2f} px"
    )
    assert not missing
    assert round(mean, 2) <= mean_max
    assert round(within, 3) >= within_min
    assert outside <= MAX_INK_OUTSIDE_PX
    assert loose <= MAX_LOOSENESS_PX


def assert_positions(rows):
    wrong = [r for r in rows if r["sym"] != r["geo"]]
    residual = max(abs(r["raw"] - r["geo"]) for r in rows)
    print(
        f"staff positions: noteheads={len(rows)} disagree={len(wrong)} max residual={residual:.3f}"
    )
    assert not wrong
    assert residual < MAX_POSITION_RESIDUAL


def assert_page_checks(res):
    assert res["unlabelled"] == []
    assert res["blank"] == []
    assert res["off_page"] == []
    assert res["duplicate_ids"] == []


def test_verovio_version():
    # the SVG structure the labels rely on (ids, nesting, quirks) is not documented
    assert verovio.toolkit(False).getVersion().split("-")[0] == "6.4.1"


def test_stress_all_labels():
    res = check_score("stress.mei", "Leipzig", pixel_per_class=None)
    assert sum(res["labels"].values()) == COUNTS_LEIPZIG["stress.mei"][0]
    assert len(res["positions"]) == COUNTS_LEIPZIG["stress.mei"][1]
    assert_page_checks(res)
    assert_boxes(res["errors"], res["missing"], mean_max=0.30, within_min=0.0)
    assert_positions(res["positions"])
    # the stress score's traps: cross-staff notes, grace note, notes under the 8va
    assert any(r["cross"] for r in res["positions"])
    assert any(r["grace"] for r in res["positions"])
    assert any(r["oct_ges"] for r in res["positions"])


def test_stress_measure_1_symbols():
    page, _, rows = render_first_page("stress.mei", "Leipzig")
    pos = {f"{r['id']}-head": r for r in rows}
    first = next(iter(page.measures))
    got = [
        (lab.cls, lab.id, pos[lab.id]["geo"] if lab.cls == "notehead" else None)
        for lab in page.labels
        if lab.measure == first
    ]
    assert got == STRESS_MEASURE_1
    assert all(pos[i]["sym"] == p for _, i, p in STRESS_MEASURE_1 if p is not None)


def test_title_ink_in_page_image():
    """The delivered page image has the title's ink exactly in the title's box."""
    page, zoom, _ = render_first_page("stress.mei", "Leipzig")
    img = render.rasterise(page.svg(), zoom)
    assert img.size == (page.width, page.height)
    (title,) = [lab for lab in page.labels if lab.cls == "other:pgHead"]
    pad = 20  # nothing else is drawn within 20 px of the title
    x0, y0 = int(title.box[0]) - pad, int(title.box[1]) - pad
    region = np.asarray(img.convert("L"))[
        y0 : int(title.box[3]) + pad, x0 : int(title.box[2]) + pad
    ]
    ys, xs = np.nonzero(region < 128)
    ink = (x0 + xs.min(), y0 + ys.min(), x0 + xs.max() + 1, y0 + ys.max() + 1)
    assert all(abs(e) <= 1 for e in pixelcheck.edge_errors(title.box, ink))


def test_lyrics_and_positions():
    res = check_score("Schubert_Lindenbaum.mei", "Leipzig", pixel_per_class=0)
    assert_page_checks(res)
    assert res["labels"]["other:syl"] > 0
    assert (sum(res["labels"].values()), len(res["positions"])) == COUNTS_LEIPZIG[
        "Schubert_Lindenbaum.mei"
    ]
    assert_positions(res["positions"])


def test_edge_cases():
    page, zoom, rows = render_first_page("edge_cases.mei", "Leipzig", {"breaks": "encoded"})
    pos = {r["id"]: r for r in rows}
    # Measure 1.  Staff 2 starts in bass clef (G2 = 0): C3 = 3.  At beat 2 it changes to
    # treble (E4 = 0), and from that onset staff 1's notes are drawn on staff 2: G4 = 2
    # (note @staff, exactly at the clef change), chord A4/C5 = 3/5 (@staff on the chord).
    # C5 stays on staff 1 in treble clef: 5.
    expected = {"x1": 5, "x2": 2, "x3a": 3, "x3b": 5, "x4": 3}
    assert {i: (pos[i]["geo"], pos[i]["sym"]) for i in expected} == {
        i: (p, p) for i, p in expected.items()
    }
    assert [pos[i]["cross"] for i in expected] == [False, True, True, True, False]
    # Measures 2-5: one slur over four systems, one label per segment, distinct ids.
    assert len(page.systems) == 5
    assert [lab.id for lab in page.labels if lab.cls == "slur"] == [
        "long",
        "long-cont",
        "long-cont-2",
        "long-cont-3",
    ]
    # Measure 6: hidden notes (MEI @visible="false") get no labels; their beam is drawn
    # and labelled.
    hidden = {"h1", "h2", "h3", "h4", "h5"}
    assert not [
        lab.id
        for lab in page.labels
        if lab._g is not None and any(a.get("id") in hidden for a in lab._g.iterancestors())
    ]
    assert {"v1-head", "vb"} <= {lab.id for lab in page.labels}
    assert "v1" in pos and not hidden & set(pos)
    img = render.rasterise(page.svg(), zoom)
    assert pixelcheck.blank_labels(img, page) == []
    assert [
        lab.id
        for lab in page.labels
        if lab.elems and pixelcheck.ink_on_page(page, lab, zoom, img) < MIN_INK_ON_PAGE
    ] == []
    assert page.unlabelled == []
    assert_positions(rows)


@pytest.mark.slow
@pytest.mark.parametrize("run", RUNS)
def test_full_run(run):
    names, fonts, n_checked = RUNS[run]
    errors, missing, rows = [], [], []
    for name in names:
        for font in fonts:
            res = check_score(name, font)
            assert_page_checks(res)
            errors += res["errors"]
            missing += res["missing"]
            rows += res["positions"]
            if font == "Leipzig":
                assert (sum(res["labels"].values()), len(res["positions"])) == COUNTS_LEIPZIG[name]
    print(run)
    assert_positions(rows)
    assert_boxes(errors, missing)
    assert len(errors) == n_checked
