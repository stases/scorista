"""Barlines of a measure: a repeat start printed after a long key signature lies right of its
bar's middle; it is still the bar's left barline (Verovio draws a measure's left barline before
its right one), so the cells of the written page tile every staff. Kinds hold under the
heaviest engraving, whose thin barlines are nearly as wide as Verovio's thick ones."""

import pytest

from scorista import engraving, formats
from scorista.generator import layout, pagesettings, source, svglabels, write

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
