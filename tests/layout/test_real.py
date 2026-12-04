"""The real validation pages: only the two validation works, true counts from MusicXML."""

import json

import pytest

from scorista.layout import real
from scorista.layout.counts import musicxml_counts

XML = """<score-partwise>
<part id="P1"><measure number="1"/><measure number="2"><print new-system="yes"/></measure>
<measure number="3"><attributes><measure-style><multiple-rest>3</multiple-rest></measure-style>
</attributes></measure><measure number="4"/><measure number="5"/><measure number="6"/></part>
<part id="P2"><measure number="1"><attributes><staves>2</staves></attributes></measure></part>
</score-partwise>"""


def test_musicxml_counts(tmp_path):
    (tmp_path / "p.xml").write_text(XML)
    # system 1: bar 1; system 2: bar 2, one multi-bar rest (3-5), bar 6; three staves
    assert musicxml_counts(tmp_path / "p.xml") == [[1] * 3, [3] * 3]


def fake_data(tmp_path, pages_rows):
    legato = tmp_path / "legato_quartets"
    legato.mkdir()
    (legato / "works.tsv").write_text(
        "filename\timslp_file_id\twork\n"
        "IMSLP28078_Haydn_Op76No2 1\tIMSLP28078\tHaydn_Op76No2\n"
        "IMSLP17231_Elgar_Op83 1\tIMSLP17231\tElgar_Op83\n"
    )
    entries = [
        {"filename": "IMSLP28078_Haydn_Op76No2 1", "musicxml": "pages/h1.xml"},
        {"filename": "IMSLP17231_Elgar_Op83 1", "musicxml": "pages/e1.xml"},
    ]
    (legato / "pages.jsonl").write_text("".join(json.dumps(e) + "\n" for e in entries))
    folder = tmp_path / real.FOLDER
    folder.mkdir(parents=True)
    head = "work\timslp_file\tlegato_file\tpdf_page\timage\tstaff_space_px\n"
    (folder / "pages.tsv").write_text(head + "".join("\t".join(r) + "\n" for r in pages_rows))
    return tmp_path


def test_only_validation_works(tmp_path):
    img = f"{real.FOLDER}/Haydn_Op76No2/page-00{{}}.png"
    rows = [
        ("Haydn_Op76No2", "IMSLP28078", "IMSLP28078_Haydn_Op76No2 1", "2", img.format(2), "33.5"),
        ("Haydn_Op76No2", "IMSLP28078", "", "1", img.format(1), "33.5"),  # title page
    ]
    pages = real.validation_pages(fake_data(tmp_path, rows))
    assert [p["name"] for p in pages] == ["Haydn_Op76No2_p002"]
    assert pages[0]["musicxml"] == tmp_path / "legato_quartets/pages/h1.xml"


@pytest.mark.parametrize(
    "row",
    [
        ("Elgar_Op83", "IMSLP17231", "IMSLP17231_Elgar_Op83 1", "1", "x.png", "30"),
        (
            "Haydn_Op76No2",
            "IMSLP28078",
            "IMSLP17231_Elgar_Op83 1",
            "1",
            f"{real.FOLDER}/Haydn_Op76No2/page-001.png",
            "30",
        ),
        (
            "Haydn_Op76No2",
            "IMSLP28078",
            "IMSLP28078_Haydn_Op76No2 1",
            "1",
            "real_pages/sealed_test/Elgar_Op83/page-001.png",
            "30",
        ),
    ],
)
def test_other_works_are_refused(tmp_path, row):
    with pytest.raises((real.Refused, KeyError)):
        real.validation_pages(fake_data(tmp_path, [row]))
