"""A missing bar column affects every part, and an insertion shifts later flags."""

import csv
import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "pipeline_check"
sys.path.insert(0, str(SCRIPTS))
from flag_curve import WORKS, masks, path, run  # noqa: E402
from flag_study import aligned  # noqa: E402


def score(steps):
    parts = []
    for part in ("v1", "v2"):
        measures = []
        for i, step in enumerate(steps, 1):
            measures.append(f"""
                <measure number="{i}"><attributes><divisions>1</divisions></attributes>
                <note><pitch><step>{step}</step><octave>4</octave></pitch>
                <duration>1</duration><type>quarter</type></note></measure>""")
        parts.append(f'<part id="{part}">{"".join(measures)}</part>')
    return (
        '<score-partwise><part-list><score-part id="v1"/><score-part id="v2"/>'
        "</part-list>" + "".join(parts) + "</score-partwise>"
    )


def test_alignment_expands_gap_and_retains_output_index():
    rows = list(aligned(score("CDE"), score("CE")))
    for p in (0, 1):
        assert [
            (i, j, res.exact_notes if res else None) for pe, pg, i, j, res in rows if pe == pg == p
        ] == [(0, 0, True), (1, None, None), (2, 1, True)]
    rows = list(aligned(score("CE"), score("CDE")))
    assert [(pe, i, j) for pe, pg, i, j, res in rows if res is None] == [(0, None, 1), (1, None, 1)]


def test_workload_includes_extras_and_recall_includes_missing():
    def row(ref, got, flagged):
        return dict(
            bar=ref,
            got_bar=got,
            wrong=True,
            kinds=["pitch"],
            flags=["empty"] if flagged else [],
            signals={},
        )

    g, _ = masks([row(0, None, False), row(None, 0, True), row(1, 1, True)], [])
    assert g["got"] == {1, 2} and g["wrong"] == {0, 2}
    assert g["base"] == {1, 2}


def test_thresholds_add_unique_hits_on_the_tuning_work():
    groups = {"wrong": set(range(8)), "base": {0, 1}}
    choices = {("weak_notehead", 0.5): set(range(8)), ("weak_stem", 0.5): set(range(12))}
    found = path(groups, choices)
    assert [k for k, _ in found] == [None, ("weak_notehead", 0.5)]
    assert found[-1][1] == set(range(8))


def test_curve_indexes_silent_bars_without_pictures(tmp_path):
    def row(work):
        return dict(
            work=work,
            page=work,
            part=1,
            bar=0,
            got_bar=0,
            cells=["c1"],
            wrong=True,
            kinds=["pitch"],
            flags=[],
            signals={"orphan_stem": 1},
        )

    real = [row(work) for work in WORKS]
    # Preserve the picture links on pictured rows, leaving the same columns blank otherwise.
    real[1].update(sheet="sheet.jpg", tile=1, crop="bar.jpg")
    for name, rows in (
        ("real", real),
        ("render", [row("render")]),
        ("near", [dict(page=w, signals={}) for w in WORKS]),
    ):
        (tmp_path / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    run(tmp_path)
    with (tmp_path / "silent.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert [(r["page"], r["sheet"], r["tile"], r["crop"]) for r in rows] == [
        (WORKS[0], "", "", ""),
        (WORKS[1], "sheet.jpg", "1", "bar.jpg"),
    ]
    assert [r["cues"] for r in rows] == ["orphan_stem"] * 2
