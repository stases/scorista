"""Heavier engraving through the page settings: options reach Verovio, the SVG edits widen
staff lines and beams and set the text face, the layout stays, and labels stay exact: short
ledger lines and narrow hairpins are covered by their labels, text boxes by the text drawn
in a period face."""

import copy
from pathlib import Path

import numpy as np
import pytest
from lxml import etree

from scorista import engraving, formats
from scorista.generator import layout, pagesettings, pixelcheck, render, svglabels, write

DATA = Path(__file__).parent / "data"
STRESS = DATA / "stress.mei"  # ledger lines
QUARTET = DATA / "layout_quartet.mei"  # a hairpin, text of every role
HEAVY = {key: hi for key, (_, hi) in engraving.RANGES.items()} | {
    "hairpin_opening": engraving.HAIRPIN_OPENING[1],
    "text_face": "URW Bookman",
}
LIGHT = {key: lo for key, (lo, _) in engraving.RANGES.items()} | {
    "hairpin_opening": engraving.HAIRPIN_OPENING[0],
    "text_face": "P052",
}


def test_sample_within_ranges_and_replayable():
    for seed in range(50):
        e = engraving.sample(seed)
        assert e == engraving.sample(seed)
        for key, (lo, hi) in engraving.RANGES.items():
            assert lo <= e[key] <= hi
        assert pagesettings.sample(seed)["engraving"] == e
    # Verovio rejects values outside its bounds; the options stay inside them
    for e in (HEAVY, LIGHT):
        options = engraving.vrv_options(e)
        assert options["staffLineWidth"] <= 0.3 and options["ledgerLineThickness"] <= 0.5
        assert 0.2 <= options["ledgerLineExtension"] <= 1 and 1 <= options["hairpinSize"] <= 8
    assert engraving.vrv_options({}) == {} and pagesettings.DEFAULT["engraving"] is None
    # an engraving recorded before hairpin_opening existed draws Verovio's hairpins; any other
    # missing weight is an error, not a silent default
    old = {k: v for k, v in HEAVY.items() if k != "hairpin_opening"}
    assert "hairpinSize" not in engraving.vrv_options(old)
    with pytest.raises(KeyError, match="stem"):
        engraving.vrv_options({k: v for k, v in HEAVY.items() if k != "stem"})


def test_hairpins_and_faces_drawn_with_their_probabilities():
    draws = [engraving.sample(seed) for seed in range(1000)]
    lo, hi = engraving.HAIRPIN_OPENING
    narrow = [e["hairpin_opening"] for e in draws if e["hairpin_opening"] != 1.5]
    assert all(lo <= v <= hi for v in narrow)
    assert 0.65 <= len(narrow) / len(draws) <= 0.75  # P_NARROW_HAIRPIN 0.7
    faces = [e["text_face"] for e in draws if e["text_face"] is not None]
    assert set(faces) == set(render.TEXT_FACES)
    assert 0.45 <= len(faces) / len(draws) <= 0.55  # P_TEXT_FACE 0.5


def test_options_reach_verovio_and_the_page():
    """hairpinSize counts half staff spaces: the box of a narrow hairpin is its opening plus
    its stroke. ledgerLineExtension too: Verovio's default 0.54 draws a ledger line 0.27
    spaces past each side of its head, the range 0.3-0.75 draws 0.15-0.375, around the scans'
    0.3."""
    lo, hi = engraving.RANGES["ledger_extension"]
    assert (lo, hi) == (0.3, 0.75)
    for e, opening, ext in ((None, 1.5, 0.54), (LIGHT, 0.5, lo), (HEAVY, 1.0, hi)):
        settings = {**pagesettings.DEFAULT, "engraving": e}
        r = pagesettings.render_page(QUARTET, settings, 1)
        assert r.tk.getOptions()["hairpinSize"] == pytest.approx(2 * opening)
        page = svglabels.parse_page(r.svg, r.zoom)
        space = np.median([np.median(np.diff(s.line_ys)) for s in page.staves.values()])
        (hairpin,) = [lab for lab in page.labels if lab.cls == "other:hairpin"]
        stroke = (e or {}).get("hairpin", 0.1)  # Verovio's default thickness 0.2 units
        assert (hairpin.box[3] - hairpin.box[1]) / space == pytest.approx(
            opening + stroke, abs=0.05
        )
        r = pagesettings.render_page(STRESS, settings, 1)
        assert r.tk.getOptions()["ledgerLineExtension"] == pytest.approx(ext)
        page = svglabels.parse_page(r.svg, r.zoom)
        out = _ledger_extensions(page)
        assert len(out) >= 8 and np.median(out) == pytest.approx(ext / 2, abs=0.02)


def _ledger_extensions(page) -> list:
    """How far (staff spaces) each ledger line with one notehead on it reaches past the head."""
    space = np.median([np.median(np.diff(s.line_ys)) for s in page.staves.values()])
    heads = [lab.box for lab in page.labels if lab.cls == "notehead"]
    out = []
    for lab in page.labels:
        if lab.cls != "ledgerLine":
            continue
        b, yc = lab.box, (lab.box[1] + lab.box[3]) / 2
        on = [
            h for h in heads if h[0] < b[2] and h[2] > b[0] and abs((h[1] + h[3]) / 2 - yc) < space
        ]
        if len(on) == 1:
            out += [(on[0][0] - b[0]) / space, (b[2] - on[0][2]) / space]
    return out


@pytest.fixture(scope="module")
def pages():
    out = []
    for e in (None, HEAVY, LIGHT):
        r = pagesettings.render_page(STRESS, {**pagesettings.DEFAULT, "engraving": e}, 1)
        out.append((r, svglabels.parse_page(r.svg, r.zoom)))
    return out


def test_layout_kept_and_strokes_heavier(pages):
    (ra, a), (rb, b), _ = pages
    assert rb.page_no == ra.page_no and rb.settings["engraving"] == HEAVY
    assert pagesettings.overflow(rb.svg, rb.settings) <= 1
    lay = layout.page_layout(b, rb.tk.getMEI(), rb.settings)
    assert lay.fits
    space = np.median([np.median(np.diff(s.line_ys)) for s in a.staves.values()])
    # the same staves with their lines at the same heights
    assert a.staves.keys() == b.staves.keys()
    for sid, sa in a.staves.items():
        np.testing.assert_allclose(b.staves[sid].line_ys, sa.line_ys, atol=0.5)
        # staff boxes grow by the line-thickness difference (0.075 -> staff_line spaces)
        grow = (b.staves[sid].line_box[3] - b.staves[sid].line_box[1]) - (
            sa.line_box[3] - sa.line_box[1]
        )
        assert grow == pytest.approx((HEAVY["staff_line"] - 0.075) * space, abs=0.5)
    beams_a = {lab.id: lab.box for lab in a.labels if lab.cls == "beam"}
    beams_b = {lab.id: lab.box for lab in b.labels if lab.cls == "beam"}
    assert beams_a.keys() == beams_b.keys() and beams_a
    for key, box in beams_a.items():  # every beam widened by beam_extra spaces
        grow = (beams_b[key][3] - beams_b[key][1]) - (box[3] - box[1])
        assert grow == pytest.approx(HEAVY["beam_extra"] * space, abs=0.5)
    stems_a = np.median([lab.box[2] - lab.box[0] for lab in a.labels if lab.cls == "stem"])
    stems_b = np.median([lab.box[2] - lab.box[0] for lab in b.labels if lab.cls == "stem"])
    assert stems_b - stems_a == pytest.approx((HEAVY["stem"] - 0.1) * space, abs=0.5)


@pytest.mark.parametrize("k", [1, 2])
def test_heavy_labels_match_ink(pages, k):
    """Heavy and light engraving (the light one draws the shortest ledger lines)."""
    r, page = pages[k]
    checked = 0
    for lab in page.labels:
        if lab.cls not in ("beam", "stem", "barline", "ledgerLine", "slur", "tie"):
            continue
        ink = pixelcheck.ink_box(page, lab, r.zoom)
        assert ink is not None
        x0, y0, x1, y1 = pixelcheck.edge_errors(lab.box, ink)
        # the geometric box contains the ink up to one antialiased pixel and is within two
        # pixels of it (alpha >= 50% drops the antialiased edge of a 4 px stem)
        assert max(x0, y0, -x1, -y1) <= 1.0, (lab.cls, lab.id, (x0, y0, x1, y1))
        assert max(-x0, -y0, x1, y1) <= 2.0, (lab.cls, lab.id, (x0, y0, x1, y1))
        checked += 1
    assert checked >= 20
    lines = [s.line_box for s in page.staves.values()]
    assert lines and all(b[3] > b[1] for b in lines)


def test_narrow_hairpin_label_matches_ink():
    for e in (LIGHT, HEAVY):
        r = pagesettings.render_page(QUARTET, {**pagesettings.DEFAULT, "engraving": e}, 1)
        page = svglabels.parse_page(r.svg, r.zoom)
        (lab,) = [lab for lab in page.labels if lab.cls == "other:hairpin"]
        x0, y0, x1, y1 = pixelcheck.edge_errors(lab.box, pixelcheck.ink_box(page, lab, r.zoom))
        assert max(x0, y0, -x1, -y1) <= 1.0 and max(-x0, -y0, x1, y1) <= 2.0


def test_a_face_with_missing_styles_raises(monkeypatch):
    """With only C059 Roman installed every style of C059 resolves to that one file: the
    styles must draw unlike each other."""
    urw = Path("/usr/share/fonts/urw-base35")
    roman = urw / "C059-Roman.otf"
    serif = sorted(urw.glob("NimbusRoman-*.otf"))
    if not roman.is_file() or len(serif) < 4:
        pytest.skip("URW base35 OpenType fonts are not installed here")
    only = {
        "skip_system_fonts": True,
        "font_files": [str(roman), *map(str, serif)],
        "serif_family": "Nimbus Roman",
    }
    monkeypatch.setattr(render, "resvg_fonts", lambda: only)
    render.text_face.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="'C059' .font-style=.italic..: it draws like roman"):
            render.text_face("C059")
    finally:
        render.text_face.cache_clear()


def test_text_faces_draw_and_a_missing_face_raises():
    for face in render.TEXT_FACES:
        assert render.text_face(face) == face
    # Utopia is installed on the nodes as Type 1, which resvg cannot read; Nimbus Roman is
    # what Times falls back to: neither is a face of its own
    for face in ("Utopia", "Nimbus Roman", "No Such Face"):
        with pytest.raises(RuntimeError, match="does not draw the text face"):
            render.text_face(face)
    svg = pagesettings.render_page(QUARTET, pagesettings.DEFAULT, 1).svg
    with pytest.raises(RuntimeError):
        engraving.apply_svg(svg, {**LIGHT, "text_face": "Utopia"})


def _texts_hidden(page) -> str:
    root = copy.deepcopy(page.tree.getroot())
    for t in root.iter(f"{{{svglabels.SVG_NS}}}text"):
        t.set("visibility", "hidden")
    return etree.tostring(root, encoding="unicode")


def _quartet(face):
    settings = {**pagesettings.DEFAULT, "engraving": LIGHT | {"text_face": face}}
    r = pagesettings.render_page(QUARTET, settings, 1)
    return r, svglabels.parse_page(r.svg, r.zoom)


@pytest.mark.parametrize("face", [None, *render.TEXT_FACES])
def test_text_boxes_cover_the_text_drawn_in_a_face(face):
    """Text ink on the page (dark with the text, not dark without it) lies inside the text
    boxes grown by one pixel, the tolerance the audit gives every label for antialiasing (a
    text box is the box of the pixels at least half inked when the text is drawn alone; a
    neighbour's antialiased edge can darken a pixel beside it), in Times as in each face;
    every text box holds ink; and the boxes follow the face: most differ from Times."""
    _, times = _quartet(None)
    r, page = _quartet(face)
    full = np.asarray(render.rasterise(page.svg(), r.zoom).convert("L")) < 128
    bare = np.asarray(render.rasterise(_texts_hidden(page), r.zoom).convert("L")) < 128
    ink = full & ~bare
    covered = np.zeros_like(ink)
    for t in page.texts:
        x0, y0 = int(np.floor(t.box[0])) - 1, int(np.floor(t.box[1])) - 1
        x1, y1 = int(np.ceil(t.box[2])) + 1, int(np.ceil(t.box[3])) + 1
        assert full[y0:y1, x0:x1].any(), t.text
        covered[y0:y1, x0:x1] = True
    assert ink.sum() > 1000 and not (ink & ~covered).any()
    assert [t.text for t in page.texts] == [t.text for t in times.texts] and len(page.texts) >= 10
    if face is None:
        return
    moved = [
        a.text
        for a, b in zip(page.texts, times.texts, strict=True)
        if abs(a.box[2] - a.box[0] - b.box[2] + b.box[0]) > 3
    ]
    assert len(moved) >= len(page.texts) // 2, moved


def test_beam_marks_cover_the_widened_beam_ink(tmp_path):
    """The heavy engraving widens each beam polygon itself: every dark pixel a beam draws lies
    in the box of a written beam mark (a pixel is dark when the polygon covers more than half
    of it, so inside the box rounded out to whole pixels)."""
    trio = DATA / "fixture_trio.mei"
    settings = {**pagesettings.DEFAULT, "font": "Leland", "seed": 1, "engraving": HEAVY}
    write.write_score(trio, tmp_path / "s", settings, None, score_id="fixture_trio")
    marks = formats.load(tmp_path / "s" / "pages" / "0001" / "symbols.json")["marks"]
    boxes = [m["box"] for m in marks if m["cls"].split(".")[0] == "beam"]
    r = pagesettings.render_score(trio, settings)
    page = svglabels.parse_page(r.svgs[0], r.zoom)
    root = page.tree.getroot()
    root.set("visibility", "hidden")
    beams = [
        p
        for g in root.iter(f"{{{svglabels.SVG_NS}}}g")
        if (g.get("class") or "").split()[:1] == ["beam"]
        for p in g.findall(f"{{{svglabels.SVG_NS}}}polygon")
    ]
    for p in beams:
        p.set("visibility", "visible")
    ink = np.asarray(render.rasterise(page.svg(), r.zoom).convert("L")) < 128
    covered = np.zeros_like(ink)
    for b in boxes:
        covered[int(b[1]) : int(np.ceil(b[3])), int(b[0]) : int(np.ceil(b[2]))] = True
    assert len(boxes) >= 3 and ink.sum() > 1000
    assert not (ink & ~covered).any(), int((ink & ~covered).sum())


def test_written_pixels_are_the_edited_render(tmp_path):
    """The writer draws the same page as the single-page render with the engraving's SVG
    edits (staff lines over Verovio's cap, wider beams, the text face)."""
    from PIL import Image

    settings = {**pagesettings.DEFAULT, "font": "Leland", "seed": 1, "engraving": HEAVY}
    trio = DATA / "fixture_trio.mei"
    write.write_score(trio, tmp_path / "s", settings, None, score_id="fixture_trio")
    written = np.asarray(Image.open(tmp_path / "s" / "pages" / "0001" / "page.png").convert("L"))
    r = pagesettings.render_page(trio, settings, 1)
    page = svglabels.parse_page(r.svg, r.zoom)
    edited = np.asarray(write.quantise(render.rasterise(page.svg(), r.zoom)))
    plain = pagesettings.render_page(trio, {**settings, "engraving": None}, 1)
    assert written.shape == edited.shape and (written == edited).all()
    assert r.svg != plain.svg  # the edits change the drawing
