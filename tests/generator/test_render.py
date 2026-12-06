"""Rendering helpers: serif font probe, page size, .mxl input, pixel-check side effects."""

import json
import zipfile
from pathlib import Path

import numpy as np
import pytest

from scorista.generator import pagesettings, pixelcheck, render, source, svglabels, write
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
    tk = render.load(
        render.make_toolkit("Leipzig", {**SEED, **(options or {})}), DATA / "stress.mei"
    )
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
    assert [lab.glyph for lab in labels if lab.cls == "notehead"] == ["E0A2"]  # whole note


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


@pytest.mark.parametrize("words", ["", "tranquillo"])
def test_framed_direction_at_the_unset_position_is_not_labelled(tmp_path, words):
    """Verovio draws a framed direction that starts with an empty text at its unset position,
    2**31 units off the page, frame and text: no label, counted on the page (measuring the
    text alone would rasterise a crop 2**31 units wide and exhaust the memory)."""
    framed = MUSICXML.replace(
        "<note>",
        '<direction placement="below"><direction-type><words enclosure="rectangle"></words>'
        f"<words>{words}</words></direction-type></direction><note>",
    )
    (tmp_path / "framed.musicxml").write_text(framed)
    tk = render.load(render.make_toolkit("Leipzig", SEED), tmp_path / "framed.musicxml")
    svg, zoom = render.render_page(tk, 1)
    assert "-214748" in svg  # the frame at Verovio's unset position
    page = svglabels.parse_page(svg, zoom)
    assert page.unplaced == (2 if words else 1) and page.unlabelled == []
    assert not [t for t in page.texts if t.text == "tranquillo"]
    for lab in page.labels:
        assert 0 <= lab.box[0] < lab.box[2] <= page.width, (lab.cls, lab.box)
        assert 0 <= lab.box[1] < lab.box[3] <= page.height, (lab.cls, lab.box)


def _direction_page(tmp_path, words: str):
    xml = MUSICXML.replace(
        "<note>",
        f'<direction placement="below"><direction-type>{words}</direction-type></direction><note>',
    )
    (tmp_path / "dir.musicxml").write_text(xml)
    tk = render.load(render.make_toolkit("Leipzig", SEED), tmp_path / "dir.musicxml")
    return render.render_page(tk, 1)


def test_positioned_string_of_a_direction_keeps_its_label(tmp_path):
    """'dolce', an empty framed word, 'tranquillo': Verovio draws 'dolce' in place and the rest
    at its unset position. 'dolce' is labelled and all text ink on the page is in a text box."""
    svg, zoom = _direction_page(
        tmp_path,
        '<words>dolce</words><words enclosure="rectangle"></words><words>tranquillo</words>',
    )
    page = svglabels.parse_page(svg, zoom)
    assert [t.text for t in page.texts] == ["Flute", "dolce"] and page.unplaced == 2
    assert page.unlabelled == []
    full = np.asarray(render.rasterise(page.svg(), zoom).convert("L")) < 128
    root = page.tree.getroot()
    for t in root.iter(f"{{{svglabels.SVG_NS}}}text"):
        t.set("visibility", "hidden")
    bare = np.asarray(render.rasterise(page.svg(), zoom).convert("L")) < 128
    ink = full & ~bare
    covered = np.zeros_like(ink)
    for t in page.texts:  # grown by one pixel, as the audit grows every label
        x0, y0, x1, y1 = (int(v) for v in (t.box[0] - 1, t.box[1] - 1, t.box[2] + 1, t.box[3] + 1))
        covered[y0:y1, x0:x1] = True
    assert ink.sum() > 100 and not (ink & ~covered).any()


def test_unset_string_that_draws_on_the_page_raises(tmp_path):
    """A string written at the unset position but moved onto the page by a transform cannot be
    told from a positioned one: the parse raises instead of dropping it."""
    svg, zoom = _direction_page(
        tmp_path,
        '<words>dolce</words><words enclosure="rectangle"></words><words>tranquillo</words>',
    )
    svg = svg.replace('class="dir">', 'class="dir" transform="translate(2147483000, 0)">', 1)
    with pytest.raises(ValueError, match="unset position .*tranquillo.* draw on the page"):
        svglabels.parse_page(svg, zoom)


@pytest.fixture
def tempo_score(tmp_path):
    xml = MUSICXML.replace(
        "<note>",
        '<direction placement="above"><direction-type><metronome parentheses="yes">'
        "<beat-unit>quarter</beat-unit><per-minute>108</per-minute>"
        "</metronome></direction-type></direction>"
        '<direction placement="below"><direction-type><dynamics>'
        "<other-dynamics>sfz dolce</other-dynamics></dynamics></direction-type></direction><note>",
    )
    path = tmp_path / "tempo.musicxml"
    path.write_text(xml)
    return source.prepare(path, tmp_path / "source.mei")


@pytest.mark.parametrize(
    ("font", "face"),
    [("Leipzig", None), ("Bravura", "C059"), ("Gootville", "P052"), ("Leland", "URW Bookman")],
)
def test_music_text_ink_and_box(tempo_score, font, face):
    settings = {**pagesettings.DEFAULT, "font": font}
    if face:
        settings["engraving"] = {**pagesettings.sample(1)["engraving"], "text_face": face}
    r = pagesettings.render_page(tempo_score, settings, 1)
    page = svglabels.parse_page(r.svg, r.zoom)
    ink = np.asarray(render.rasterise(page.svg(), r.zoom).convert("L")) < 128
    # Colour only the music spans. Parentheses, digits and staff lines cannot pass this check.
    for char, colour in [("\ueca5", "red"), ("\ue539", "blue")]:
        (span,) = [e for e in page.tree.iter("{*}tspan") if e.text == char]
        span.set("fill", colour)
    rgb = np.asarray(render.rasterise(page.svg(), r.zoom))
    for char, channel in [("\ueca5", 0), ("\ue539", 2)]:
        ys, xs = np.nonzero((rgb[:, :, channel] == 255) & (rgb[:, :, 1] < 128))
        assert len(xs) > 20, (font, face, char)
        assert ink[ys, xs].all()
        (box,) = [t.box for t in page.texts if char in t.text]
        assert box[0] - 1 <= xs.min() <= xs.max() <= box[2]
        assert box[1] - 1 <= ys.min() <= ys.max() <= box[3]


def test_unmarked_music_text_has_ink(tmp_path):
    # Some MusicXML words contain a literal SMuFL sign, with no music font on the tspan.
    svg, zoom = _direction_page(tmp_path, "<words>\ue260</words>")
    page = svglabels.parse_page(svg, zoom)
    (span,) = [e for e in page.tree.iter("{*}tspan") if e.text == "\ue260"]
    assert span.get("font-family") is None
    (box,) = [t.box for t in page.texts if t.text == "\ue260"]
    assert render.rasterise(page.svg(), zoom).crop(box).convert("L").getextrema()[0] < 128


def test_music_text_transcription(tempo_score, tmp_path):
    out = tmp_path / "render"
    summary = write.write_score(tempo_score, out, {**pagesettings.DEFAULT, "seed": 1}, None)
    blocks = json.loads((out / "pages/0001/text.json").read_text())["blocks"]
    strings = {b["role"]: b["string"] for b in blocks}
    assert strings["tempo"].replace(" ", "") == "(\ueca5=108)"
    assert strings["dynamic"] == "sfz dolce"
    assert "music-font character in a text, not drawn" not in summary["exceptions"]
