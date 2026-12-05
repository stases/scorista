"""The split guard of the page dataset and the red-lyric removal."""

import zipfile
from pathlib import Path

import pytest

from scorista.layout import dataset
from scorista.layout.dataset import Refused, check_renderable, read_quartet_splits


def test_split_guard_refuses_every_non_render_score():
    quartets = read_quartet_splits()
    root = Path("/data/openscore/StringQuartets/scores")
    refused = [s for s, r in quartets.items() if r["split"] not in dataset.RENDER_SPLITS]
    assert {quartets[s]["split"] for s in refused} == {
        "real_validation",
        "real_test_sealed",
        "excluded",
    }
    for sid in refused:
        with pytest.raises(Refused):
            check_renderable(root / quartets[sid]["path"] / f"{sid}.mxl", quartets)
        with pytest.raises(Refused):  # wherever the file lies
            check_renderable(Path("/elsewhere") / f"{sid}.mxl", quartets)
    with pytest.raises(Refused):
        check_renderable(root / "x" / "sq1.mxl", quartets)  # not in the split file
    for bad in ("legato_quartets/pages/a.png", "imslp_scans/validation/a.pdf", "real_pages/x.png"):
        with pytest.raises(Refused):
            check_renderable(Path("/data") / bad, quartets)
    for sid, r in quartets.items():
        if r["split"] in dataset.RENDER_SPLITS:
            check_renderable(root / r["path"] / f"{sid}.mxl", quartets)
    check_renderable(Path("/data/openscore/Lieder/scores/a/b/lc1.mxl"), quartets)


def test_render_job_checks_before_rendering(tmp_path):
    quartets = read_quartet_splits()
    sid = next(s for s, r in quartets.items() if r["split"] == "real_test_sealed")
    job = {"kind": "quartet", "split": "train", "path": f"/nowhere/{sid}.mxl", "k": 0, "seed": 1}
    with pytest.raises(Refused):
        dataset.render_job(job, tmp_path, quartets)  # refused before the file is opened


def test_planned_scores_are_all_renderable(tmp_path):
    quartets = read_quartet_splits()
    scores = dataset.find_scores(tmp_path, quartets)  # no songs or movements here
    assert {s["split"] for s in scores} == {"train", "val"}
    assert len(scores) == sum(r["split"] in dataset.RENDER_SPLITS for r in quartets.values())
    jobs = dataset.plan_pages(scores, {"train": {"quartet": 30}, "val": {"quartet": 5}})
    assert len(jobs) == 35
    for job in jobs:
        check_renderable(Path(job["path"]), quartets)


def mxl(path: Path, body: str) -> Path:
    container = '<container><rootfiles><rootfile full-path="score.xml"/></rootfiles></container>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", container)
        z.writestr("score.xml", body)
    return path


def test_red_lyrics_removed(tmp_path):
    note = '<note><lyric color="{}"><text>{}</text></lyric></note>'
    body = (
        "<score-partwise><part><measure>"
        + note.format("#FF0000", "I6")
        + note.format("#000000", "la")
        + note.format("#ff0000", "V")
        + "</measure></part></score-partwise>"
    )
    out, n = dataset.red_lyrics_removed(mxl(tmp_path / "a.mxl", body), tmp_path)
    assert n == 2 and out.suffix == ".musicxml"
    text = out.read_text()
    assert "la" in text and "I6" not in text and ">V<" not in text
    plain = mxl(tmp_path / "b.mxl", "<score-partwise><part><measure/></part></score-partwise>")
    assert dataset.red_lyrics_removed(plain, tmp_path) == (plain, 0)


def test_render_job_draws_the_engraving_it_records(tmp_path, monkeypatch):
    """A page that fits is drawn through `pagesettings.draw`: the SVG it labels and rasterises
    carries the sampled engraving's edits (here the text face), as the settings record."""
    from scorista.generator import pagesettings, svglabels

    seed = next(s for s in range(100) if pagesettings.sample(s)["engraving"]["text_face"])
    face = pagesettings.sample(seed)["engraving"]["text_face"]
    body = (
        "<score-partwise><part-list><score-part id='P1'><part-name>Flute</part-name>"
        "</score-part></part-list><part id='P1'><measure number='1'><attributes>"
        "<divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
        "<clef><sign>G</sign><line>2</line></clef></attributes><direction><direction-type>"
        "<words>dolce</words></direction-type></direction><note><pitch><step>B</step>"
        "<octave>4</octave></pitch><duration>4</duration><type>whole</type></note></measure>"
        "</part></score-partwise>"
    )
    job = {"kind": "song", "split": "train", "path": str(mxl(tmp_path / "a.mxl", body)), "k": 0}
    drawn = []

    class Seen(Exception):
        pass

    def parse(svg, zoom):
        drawn.append(svg)
        raise Seen

    monkeypatch.setattr(svglabels, "parse_page", parse)
    with pytest.raises(Seen):
        dataset.render_job({**job, "seed": seed}, tmp_path, read_quartet_splits())
    assert f'font-family="{face}"' in drawn[0]
