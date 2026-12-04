"""Rendering helpers: serif font probe, page size, .mxl input, pixel-check side effects."""

import zipfile
from pathlib import Path

import pytest

from scorista.generator import pixelcheck, render, svglabels
from scorista.generator.svglabels import Label

DATA = Path(__file__).parents[1] / "data"
SEED = {"xmlIdSeed": 1}

MUSICXML = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>Flute</part-name></score-part></part-list>
  <part id="P1"><measure number="1">
    <attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>
      <clef><sign>G</sign><line>2</line></clef></attributes>
    <note><pitch><step>B</step><octave>4</octave></pitch><duration>4</duration><type>whole</type></note>
  </measure></part>
</score-partwise>
"""
CONTAINER = """<?xml version="1.0" encoding="UTF-8"?>
<container><rootfiles><rootfile full-path="score.musicxml"/></rootfiles></container>
"""


def stress_page(options=None):
    tk = render.load(render.make_toolkit("Leipzig", {**SEED, **(options or {})}),
                     DATA / "stress.mei")
    svg, zoom = render.render_page(tk, 1)
    return svglabels.parse_page(svg, zoom), zoom


def test_serif_probe_finds_a_font():
    assert render.resvg_fonts() in render.SERIF_SETTINGS


def test_serif_probe_raises_without_a_font(monkeypatch):
    monkeypatch.setattr(render, "SERIF_SETTINGS", ({"serif_family": "No Such Serif"},))
    render.resvg_fonts.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="No Such Serif"):
            render.resvg_fonts()
    finally:
        render.resvg_fonts.cache_clear()


def test_page_size_matches_image_at_half_pixel():
    # 1984 px wide -> zoom 1.25; 2970 * 1.25 = 3712.5, which resvg rounds up
    page, zoom = stress_page({"pageWidth": 1984})
    assert zoom == 1.25
    img = render.rasterise(page.svg(), zoom)
    assert img.size == (page.width, page.height) == (2480, 3713)


def test_load_compressed_musicxml(tmp_path):
    path = tmp_path / "flute.mxl"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("score.musicxml", MUSICXML)
    tk = render.load(render.make_toolkit("Leipzig"), path)
    svg, zoom = render.render_page(tk, 1)
    labels = svglabels.parse_page(svg, zoom).labels
    assert [lab.glyph for lab in labels if lab.cls == "notehead"] == ["E0A2"]   # whole note


def test_ink_box_leaves_the_page_unchanged():
    page, zoom = stress_page()
    before = page.svg()
    for lab in page.labels[:20]:
        if lab.elems:
            pixelcheck.ink_box(page, lab, zoom)
    assert page.svg() == before


def test_blank_label_is_reported():
    page, zoom = stress_page()
    img = render.rasterise(page.svg(), zoom)
    assert pixelcheck.blank_labels(img, page) == []
    fake = Label(cls="notehead", id="on-blank-paper", box=(100.0, 3000.0, 125.0, 3020.0))
    page.labels.append(fake)
    assert pixelcheck.blank_labels(img, page) == [fake]
