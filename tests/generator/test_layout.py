"""Layout geometry and page settings on the three layout fixtures in tests/data.

`layout_quartet.mei`: one bracketed group of four staves, every barline kind the
generator names, a courtesy time signature at the end of system 1, all text roles but
lyrics.  `layout_orchestra.mei`: twenty staves, too tall for A4 at Verovio's default size,
staves 9-15 empty in system 2.  `layout_song.musicxml`: MusicXML credits, lyrics, a piano.

Every page rendered after an MEI edit is checked for exact labels as in test_labels:
nothing drawn without a label, every label box on ink, every notehead's staff position
from the lines equal to the one from pitch and clef, barline boxes within 1 px of their
ink rendered alone.
"""

import json
from pathlib import Path

import numpy as np
import pytest

from scorista.generator import layout, pagesettings, pixelcheck, render, staffpos, svglabels

DATA = Path(__file__).parents[1] / "data"
QUARTET, ORCHESTRA, SONG = "layout_quartet.mei", "layout_orchestra.mei", "layout_song.musicxml"
BASE = {**pagesettings.DEFAULT, "breaks": "line"}  # encoded system breaks, automatic pages


def render_layout(name, page_no=1, **changes):
    r = pagesettings.render_page(DATA / name, {**BASE, **changes}, page_no)
    page = svglabels.parse_page(r.svg, r.zoom)
    return r, page, layout.page_layout(page, r.tk.getMEI(), r.settings)


def assert_exact(r, page):
    """The label checks of test_labels on one page; returns the page image."""
    img = render.rasterise(page.svg(), r.zoom)
    assert img.size == (page.width, page.height)
    assert page.unlabelled == []
    assert pixelcheck.blank_labels(img, page) == []
    mei = r.tk.getMEI()
    rows = staffpos.note_positions(
        page, staffpos.symbolic_positions(mei), staffpos.staff_ids_by_n(mei)
    )
    assert rows and [x for x in rows if x["geo"] != x["sym"]] == []
    for lab in page.labels:
        if lab.cls == "barline":
            ink = pixelcheck.ink_box(page, lab, r.zoom)
            assert max(abs(e) for e in pixelcheck.edge_errors(lab.box, ink)) <= 1, lab.id
    return img


def gap_ink(img, lay, barline) -> list:
    """Per gap between neighbouring staves of the barline's system: is there ink within
    the barline's x extent halfway down the gap?"""
    grey = np.asarray(img.convert("L"))
    (system,) = [s for s in lay.systems if s.index == barline.system]
    x0, x1 = int(barline.box[0]), int(np.ceil(barline.box[2]))
    out = []
    for a, b in zip(system.staves, system.staves[1:], strict=False):
        y = round((a.line_ys[-1] + b.line_ys[0]) / 2)
        out.append(bool((grey[y, x0:x1] < 128).any()))
    return out


def test_barlines_through_group():
    r, page, lay = render_layout(QUARTET, barlines="group")
    img = assert_exact(r, page)
    assert [s.groups for s in lay.systems] == [
        [layout.Group("bracket", [1, 2, 3, 4], s.groups[0].box)] for s in lay.systems
    ]
    for b in lay.barlines:
        assert b.connects == [[1, 2, 3, 4]] and b.separates == [1, 2, 3, 4]
        assert gap_ink(img, lay, b) == [True, True, True]
    for mode in ("staff", "score"):  # the fixture's group has no @bar.thru
        r, page, lay = render_layout(QUARTET, barlines=mode)
        img = assert_exact(r, page)
        for b in lay.barlines:
            if b.kind == "start":  # the start line always joins the system
                assert b.connects == [[1, 2, 3, 4]]
                continue
            assert b.connects == [[1], [2], [3], [4]] and b.separates == [1, 2, 3, 4]
            assert gap_ink(img, lay, b) == [False, False, False]


def test_piano_stays_through_per_staff():
    """Barlines per staff keep a braced part (piano) drawn through, as in print."""
    for mode in ("staff", "group"):
        r, page, lay = render_layout(SONG, barlines=mode)
        assert_exact(r, page)
        assert [b.connects for b in lay.barlines] == [[[1, 2, 3]], [[1], [2, 3]], [[1], [2, 3]]]
        assert [(g.kind, g.staves) for g in lay.systems[0].groups] == [("brace", [2, 3])]


def test_barline_kinds_and_bars():
    _, page, lay = render_layout(QUARTET, barlines="group")
    assert [(b.measure, b.side, b.kind) for b in lay.barlines] == [
        ("m1", "left", "start"),
        ("m2", "left", "repeat_start"),  # m1's right barline is invisible before it
        ("m2", "right", "single"),
        ("m3", "right", "repeat_end"),
        ("m4", "right", "double"),
        ("m5", "left", "start"),
        ("m5", "right", "dashed"),
        ("m6", "right", "final"),
    ]
    assert {"hp1", "hp1-cont"} <= {lab.id for lab in page.labels}  # hairpin over the break
    by_id = {b.id: b for b in lay.barlines}
    bars = {b.measure: b for b in lay.bars}
    assert [b.n for b in lay.bars] == ["1", "2", "3", "4", "5", "6"]
    assert by_id[bars["m1"].left].kind == "start" and bars["m1"].x0 == lay.systems[0].start_x
    assert bars["m1"].right == bars["m2"].left and bars["m1"].x1 == bars["m2"].x0
    for b in lay.bars:  # borders are printed barlines, and bars of a system tile it
        assert b.x0 < b.x1
        assert b.right is not None and by_id[b.right].x == b.x1
    for a, b in zip(lay.bars, lay.bars[1:], strict=False):
        if a.system == b.system:
            assert a.x1 == b.x0
    _, _, song = render_layout(SONG)
    assert [b.kind for b in song.barlines] == ["start", "single", "final"]


def test_courtesy_signature_is_trailing():
    _, page, lay = render_layout(QUARTET, barlines="group")
    (trail,) = lay.trailing
    last = [b for b in lay.bars if b.system == 0][-1]
    assert trail.system == 0 and last.measure == "m4"
    assert trail.x0 == last.x1 == next(b.x for b in lay.barlines if b.kind == "double")
    labels = {lab.id: lab for lab in page.labels}
    assert sorted(labels[i].cls for i in trail.symbols) == ["timeSig"] * 4
    assert all(last.x1 < labels[i].box[0] and labels[i].box[2] <= trail.x1 for i in trail.symbols)
    # the old staff pieces (cells) of that bar run on over the courtesy signature
    m4 = [si for si in page.staves.values() if si.measure == "m4"]
    assert all(si.x1 == pytest.approx(trail.x1) for si in m4)


def test_text_runs():
    _, page, lay = render_layout(QUARTET, barlines="group")
    runs = sorted((t.role, t.text, tuple(t.staves)) for t in lay.texts)
    assert runs == sorted(
        [
            ("title", "Layout test quartet", ()),
            ("composer", "Test Composer", ()),
            ("composer", "(1900)", ()),
            ("tempo", "Allegro", (1,)),
            ("direction", "dolce", (2,)),
            ("dynamic", "p", (1,)),
            ("dynamic", "pp", (4,)),
            ("dynamic", "f", (2,)),
            ("bar_number", "5", ()),
            *[("instrument_name", n, (i,)) for i, n in enumerate(["Violin I", "Violin II"], 1)],
            ("instrument_name", "Viola", (3,)),
            ("instrument_name", "Violoncello", (4,)),
            *[
                ("instrument_name_abbreviated", n, (i,))
                for i, n in enumerate(["Vl. I", "Vl. II"], 1)
            ],
            ("instrument_name_abbreviated", "Va.", (3,)),
            ("instrument_name_abbreviated", "Vc.", (4,)),
        ]
    )
    head = [t.box for t in lay.texts if t.role in ("title", "composer")]
    for a, b in zip(head, head[1:], strict=False):  # one box per line, not one block
        assert a[3] <= b[1]
    _, _, song = render_layout(SONG)
    runs = sorted((t.role, t.text, tuple(t.staves)) for t in song.texts)
    assert runs == sorted(
        [
            ("title", "Layout Test Song", ()),
            ("title", "Op. 1 No. 1", ()),
            ("composer", "Test Composer", ()),
            ("other", "Test Poet", ()),  # credit-type lyricist
            ("instrument_name", "Voice", (1,)),
            ("instrument_name", "Piano", (2, 3)),
            ("direction", "dolce", (1,)),
            ("dynamic", "p", (2,)),
            *[("lyric", s, (1,)) for s in ("Am", "Brun", "nen", "vor")],
        ]
    )
    assert {t.role for t in song.texts} <= set(layout.ROLES)


def test_scale_does_not_change_layout():
    """At the fixed raster width Verovio's `scale` changes nothing; `unit` and the page
    width set the notation size."""
    pages = []
    for scale in (100, 150, 60):
        options = {**pagesettings.vrv_options(BASE), "scale": scale}
        tk = render.load(render.make_toolkit(BASE["font"], options), DATA / QUARTET)
        svg, zoom = render.render_page(tk, 1)
        pages.append(svglabels.parse_page(svg, zoom))
    for p in pages[1:]:
        assert (p.width, p.height) == (pages[0].width, pages[0].height)
        for a, b in zip(pages[0].staves.values(), p.staves.values(), strict=True):
            assert np.allclose(a.line_ys, b.line_ys, atol=0.5) and abs(a.x1 - b.x1) < 0.5
    for across in (128.0, 146.0, 171.0):
        _, _, lay = render_layout(QUARTET, staff_spaces_across=across)
        # Verovio keeps `unit` to 0.1, which moves 171 to 2100 / 12.2 = 172.1
        assert lay.staff_spaces_across == pytest.approx(
            pagesettings.PAGE_WIDTH / (2 * pagesettings.unit({"staff_spaces_across": across})),
            rel=0.002,
        )
        assert abs(lay.staff_spaces_across - across) < 1.2


def test_tall_systems_are_fitted():
    tk = pagesettings.load(DATA / ORCHESTRA, BASE)
    svg, zoom = render.render_page(tk, 1)
    assert pagesettings.overflow(svg, BASE) > 1.2
    page = svglabels.parse_page(svg, zoom)
    assert not layout.page_layout(page, tk.getMEI()).fits  # 20 staves run off A4
    r, page, lay = render_layout(ORCHESTRA)
    assert lay.fits and pagesettings.overflow(r.svg, r.settings) <= 1
    assert r.settings["staff_spaces_across"] > BASE["staff_spaces_across"]
    assert len(lay.systems) == 1 and len(lay.systems[0].staves) == 20
    assert_exact(r, page)
    again = pagesettings.load(DATA / ORCHESTRA, r.settings)  # the settings reproduce it
    assert render.render_page(again, r.page_no)[0] == r.svg


def test_hidden_empty_staves():
    # Verovio's default (condense "auto") hides nothing here: one group symbol only
    options = {**pagesettings.vrv_options(BASE), "condense": "auto", "unit": 7.0}
    tk = render.load(render.make_toolkit(BASE["font"], options), DATA / ORCHESTRA)
    svg, zoom = render.render_page(tk, 2)
    assert (
        len(layout.page_layout(svglabels.parse_page(svg, zoom), tk.getMEI()).systems[0].staves)
        == 20
    )
    r1, _, first = render_layout(ORCHESTRA, 1, hide_empty_staves=True)
    r2, page, second = render_layout(ORCHESTRA, 2, hide_empty_staves=True)
    assert first.systems[0].hidden == []  # never in the first system
    (system,) = second.systems
    assert system.hidden == list(range(9, 16))
    assert [s.n for s in system.staves] == [*range(1, 9), *range(16, 21)]
    assert [(g.kind, g.staves) for g in system.groups] == [("bracket", list(range(16, 21)))]
    assert all(b.separates == [s.n for s in system.staves] for b in second.barlines)
    assert second.fits
    assert_exact(r2, page)


def test_sampler():
    a = pagesettings.sample(7)
    assert a == pagesettings.sample(7) and a != pagesettings.sample(8)
    assert json.loads(json.dumps(a)) == a
    draws = [pagesettings.sample(s) for s in range(300)]
    lo, hi = pagesettings.RANGES["staff_spaces_across"]
    for d in draws:
        assert lo <= d["staff_spaces_across"] <= hi
        assert pagesettings.UNIT_RANGE[0] <= pagesettings.unit(d) <= pagesettings.UNIT_RANGE[1]
        assert 1.29 <= d["page_height"] / pagesettings.PAGE_WIDTH <= 1.45
        assert all(0 <= m <= 500 for m in d["margins"])  # Verovio's bounds
        assert d["font"] in pagesettings.FONTS
    assert {d["barlines"] for d in draws} == {"group", "staff"}
    assert {d["hide_empty_staves"] for d in draws} == {True, False}
    assert {d["justify_vertically"] for d in draws} == {True, False}
    for seed in (1, 2):
        settings = {**pagesettings.sample(seed), "breaks": "line"}
        r = pagesettings.render_page(DATA / QUARTET, settings, 1)
        page = svglabels.parse_page(r.svg, r.zoom)
        lay = layout.page_layout(page, r.tk.getMEI(), r.settings)
        assert lay.fits and lay.settings == r.settings
        assert abs(lay.staff_spaces_across - settings["staff_spaces_across"]) < 1.2
        assert_exact(r, page)
