"""Barlines of a measure: a repeat start printed after a long key signature lies right of its
bar's middle; it is still the bar's left barline (Verovio draws a measure's left barline before
its right one), so the cells of the written page tile every staff. Kinds hold under the
heaviest engraving, whose thin barlines are nearly as wide as Verovio's thick ones."""

import pytest
from lxml import etree

from scorista import engraving, formats
from scorista.generator import layout, pagesettings, render, source, svglabels, write

MEI = """<?xml version="1.0" encoding="UTF-8"?>
<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1"><music><body><mdiv><score>
<scoreDef meter.count="1" meter.unit="8" keysig="7s"><staffGrp symbol="bracket">
<staffDef n="1" lines="5" clef.shape="G" clef.line="2"/>
<staffDef n="2" lines="5" clef.shape="F" clef.line="4"/>
</staffGrp></scoreDef><section>
<measure n="1" left="rptstart">
<staff n="1"><layer n="1"><note pname="c" oct="5" dur="8"/></layer></staff>
<staff n="2"><layer n="1"><note pname="c" oct="3" dur="8"/></layer></staff>
</measure>
<measure n="2" right="rptend">
<staff n="1"><layer n="1"><note pname="d" oct="5" dur="8"/></layer></staff>
<staff n="2"><layer n="1"><note pname="d" oct="3" dur="8"/></layer></staff>
</measure>
<measure n="3" right="dbl">
<staff n="1"><layer n="1"><note pname="e" oct="5" dur="8"/></layer></staff>
<staff n="2"><layer n="1"><note pname="e" oct="3" dur="8"/></layer></staff>
</measure>
<measure n="4" right="end">
<staff n="1"><layer n="1"><note pname="f" oct="5" dur="8"/></layer></staff>
<staff n="2"><layer n="1"><note pname="f" oct="3" dur="8"/></layer></staff>
</measure>
</section></score></mdiv></body></music></mei>"""


SVG = "{http://www.w3.org/2000/svg}"
HEAVY = {key: hi for key, (_, hi) in engraving.RANGES.items()}


@pytest.fixture
def src(tmp_path):
    (tmp_path / "rpt.mei").write_text(MEI)
    return source.prepare(tmp_path / "rpt.mei", tmp_path / "source.mei")


def page_layout(src, settings):
    r = pagesettings.render_page(src, settings, 1)
    return layout.page_layout(svglabels.parse_page(r.svg, r.zoom), r.tk.getMEI(), r.settings)


@pytest.mark.parametrize("weights", [None, HEAVY], ids=["verovio", "heavy"])
def test_barline_kinds(src, weights):
    lay = page_layout(src, {**pagesettings.DEFAULT, "engraving": weights})
    kinds = [(b.side, b.kind) for b in lay.barlines]
    assert kinds == [
        ("left", "start"),
        ("left", "repeat_start"),
        ("right", "single"),
        ("right", "repeat_end"),
        ("right", "double"),
        ("right", "final"),
    ]


def test_repeat_start_right_of_the_middle_is_a_left_barline(src, tmp_path):
    lay = page_layout(src, pagesettings.DEFAULT)
    first = lay.bars[0]
    rpt = next(b for b in lay.barlines if b.kind == "repeat_start")
    assert rpt.side == "left" and first.left == rpt.id and first.right is not None
    # right of the middle of the measure's staff lines: the case a midpoint rule gets wrong
    assert rpt.x > (lay.systems[0].start_x + first.x1) / 2

    out = tmp_path / "s0"
    write.write_score(src, out, pagesettings.DEFAULT | {"seed": 0}, None, variant="s0")
    assert formats.validate_score_set(out) == []
    page = formats.load(out / "pages" / "0001" / "layout.json")
    kinds = {b["id"]: b["kind"] for s in page["systems"] for b in s["barlines"]}
    assert {kinds[c["left"]] for c in page["cells"] if c["bar"]["index"] == 0} == {"repeat_start"}


def _mei(measures: str) -> str:
    return (
        MEI.split("<section>")[0]
        + "<section>"
        + measures
        + "</section></score></mdiv></body></music></mei>"
    )


def _bar(
    n, attrs="", notes='<note pname="c" oct="5" dur="8"/>', low='<note pname="c" oct="3" dur="8"/>'
):
    return (
        f'<measure n="{n}" {attrs}><staff n="1"><layer n="1">{notes}</layer></staff>'
        f'<staff n="2"><layer n="1">{low}</layer></staff></measure>'
    )


def _layout(tmp_path, mei, options=None, edit=None):
    (tmp_path / "in.mei").write_text(mei)
    src = source.prepare(tmp_path / "in.mei", tmp_path / "src.mei")
    tk = render.load(render.make_toolkit("Leipzig", {"xmlIdSeed": 1, **(options or {})}), src)
    svg, zoom = render.render_page(tk, 1)
    svg = edit(svg) if edit else svg
    return layout.page_layout(svglabels.parse_page(svg, zoom), tk.getMEI(), None)


def test_lone_repeat_start_takes_its_encoded_side(tmp_path):
    """A measure that draws only its repeat start (its right barline invisible, its notes
    hidden, so the repeat lies right of the bar's middle) owns it on its left."""
    hidden = '<note pname="c" oct="5" dur="8" visible="false"/>'
    mei = _mei(
        _bar(
            1,
            'left="rptstart" right="invis"',
            hidden,
            '<note pname="c" oct="3" dur="8" visible="false"/>',
        )
        + _bar(2, 'right="end"')
    )
    lay = _layout(tmp_path, mei)
    (rpt,) = [b for b in lay.barlines if b.kind == "repeat_start"]
    assert rpt.side == "left" and lay.bars[0].left == rpt.id


def test_repeat_inside_a_bar_stays_a_staff_mark(tmp_path):
    mid = '<note pname="c" oct="5" dur="16"/><barLine form="rptstart"/>'
    mid += '<note pname="d" oct="5" dur="16"/>'
    (tmp_path / "in.mei").write_text(_mei(_bar(1, "", mid) + _bar(2, 'right="end"')))
    src = source.prepare(tmp_path / "in.mei", tmp_path / "src.mei")
    write.write_score(src, tmp_path / "s0", pagesettings.DEFAULT | {"seed": 0}, None, variant="s0")
    page = tmp_path / "s0" / "pages" / "0001"
    marks = [m["cls"] for m in formats.load(page / "symbols.json")["marks"]]
    kinds = [
        b["kind"] for s in formats.load(page / "layout.json")["systems"] for b in s["barlines"]
    ]
    assert "barline.repeatstart" in marks and "repeat_start" not in kinds


def test_heavy_stroke_in_the_ambiguous_band_takes_the_encoded_kind(tmp_path):
    """Verovio's heavy barline drawn 0.344 staff spaces wide (thickBarlineThickness 0.688
    units), as wide as a heavily engraved thin one: the encoding says heavy."""
    lay = _layout(
        tmp_path, _mei(_bar(1, 'right="heavy"') + _bar(2)), {"thickBarlineThickness": 0.688}
    )
    assert [(b.side, b.kind) for b in lay.barlines][1:] == [("right", "heavy"), ("right", "single")]


def _edit_double(change):
    """An SVG edit applying `change(left paths, right paths)` to the two stroke columns of
    each double barline."""

    def edit(svg):
        root = etree.fromstring(svg.encode())
        for g in root.iter(f"{SVG}g"):
            paths = g.findall(f"{SVG}path")
            xs = sorted({p.get("d").split()[0] for p in paths})
            if (g.get("class") or "").split()[:1] == ["barLine"] and len(xs) == 2:
                change(*([p for p in paths if p.get("d").split()[0] == x] for x in xs))
        out = etree.tostring(root, encoding="unicode")
        assert out != svg  # the edit found its barline
        return out

    return edit


def _widen(left, right):
    for p in right:
        p.set("stroke-width", str(float(p.get("stroke-width")) * 1.4))


def _lone_wide(left, right):
    for p in right:
        p.getparent().remove(p)
    for p in left:
        p.set("stroke-width", "63")  # 0.35 of a staff space of 180 units


def test_two_strokes_at_an_ambiguous_ratio_take_the_encoded_kind(tmp_path):
    lay = _layout(tmp_path, _mei(_bar(1, 'right="dbl"') + _bar(2)), edit=_edit_double(_widen))
    assert [b.kind for b in lay.barlines][1:] == ["double", "single"]


def test_ambiguous_widths_the_encoding_cannot_settle_raise(tmp_path):
    """A lone stroke 0.35 staff spaces wide where the score encodes a double barline."""
    with pytest.raises(ValueError, match="ambiguous.*'double'"):
        _layout(tmp_path, _mei(_bar(1, 'right="dbl"') + _bar(2)), edit=_edit_double(_lone_wide))


@pytest.mark.parametrize("weights", [None, HEAVY], ids=["verovio", "heavy"])
def test_repeat_end_and_start_merged_at_a_border(tmp_path, weights):
    """Verovio draws a right @rptend and the next measure's left @rptstart as one repeat on
    both sides, the first measure's right; the second measure then draws only its right
    barline, which is not its encoded repeat start. Under the heavy engraving the strokes are
    ambiguous and the encoding settles them."""
    mei = _mei(_bar(1, 'right="rptend"') + _bar(2, 'left="rptstart"') + _bar(3, 'right="end"'))
    (tmp_path / "in.mei").write_text(mei)
    src = source.prepare(tmp_path / "in.mei", tmp_path / "src.mei")
    lay = page_layout(src, {**pagesettings.DEFAULT, "engraving": weights})
    assert [(b.side, b.kind) for b in lay.barlines] == [
        ("left", "start"),
        ("right", "repeat_both"),
        ("right", "single"),
        ("right", "final"),
    ]
