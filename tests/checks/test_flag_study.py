"""A missing bar column affects every part, and an insertion shifts later flags."""

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "pipeline_check"
sys.path.insert(0, str(SCRIPTS))
from flag_curve import masks, path  # noqa: E402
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
