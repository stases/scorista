"""Both editor views translate the chain's findings without modifying the page."""

from copy import deepcopy

import pytest

from scorista.assemble import assemble_page
from scorista.checks import flags
from scorista.edits.bar import bar_view
from scorista.edits.document import Snapshot
from scorista.edits.replay import Assemblies
from tests.assemble.test_assemble import Cell


def page_view(page, events=None, findings=None, layout=None):
    layout, symbols = layout or page.layout(), page.symbols()
    events = events or assemble_page(layout, symbols)
    findings = flags(layout, symbols, events) if findings is None else findings
    files = dict(
        layout=layout, symbols=symbols, events=events, text=None, flags={"flags": findings}
    )
    pages = {"0001": files}
    log = dict(transactions=[], revision=0, settings={"instrument_rows": "ask"}, cursor=None)
    return Snapshot(None, "Review", log, pages, pages, Assemblies(), None, lambda *_: None)


def reasons(view, cell="c1"):
    info = next(c for c in view.cells if c["cell"] == cell)
    bar = bar_view(view, info["part"], info["bar"], 0)
    assert bar["reasons"] == info["reasons"]
    return bar, [r["text"] for r in info["reasons"]]


@pytest.mark.parametrize(
    ("kind", "raw", "words"),
    [
        (
            "no_head",
            "Check for a missing notehead at the end of this stem.",
            "A stem has no notehead.",
        ),
        (
            "unused_note_mark",
            "Check for a missing notehead at the end of this stem.",
            "A stem has no notehead.",
        ),
        (
            "unused_note_mark",
            "Check which note this stem belongs to.",
            "A stem belongs to no note.",
        ),
        ("no_stem", "This notehead needs a stem. Check the note value.", "A notehead has no stem."),
        (
            "unused_note_mark",
            "Check which note this accidental belongs to.",
            "An accidental belongs to no note.",
        ),
        ("unused_note_mark", "Check the printed accidental.", "Check the printed accidental."),
        ("bar_duration", "This bar is split across systems.", "This bar is split across systems."),
    ],
)
def test_mark_reasons_and_unknown_wording(kind, raw, words):
    page = Cell()
    page.note(200, 0)
    findings = [dict(kind=kind, cell="c1", marks=[m["id"]], text=raw) for m in page.marks]
    original = deepcopy(findings)
    bar, _ = reasons(page_view(page, findings=findings))
    assert bar["reasons"] == [dict(kind=kind, text=words, marks=["m1", "m2"])]
    assert findings == original


@pytest.mark.parametrize(
    ("total", "count", "reason"),
    [
        ("9/16", "2¼", "This bar is three quarters of a beat short."),
        ("47/64", "2 15/16", "This bar is 1/16 of a beat short."),
        ("13/8", "6½", "This bar is 3½ beats too long."),
    ],
)
def test_length_uses_the_effective_time_signature(total, count, reason):
    page = Cell()
    page.time(40, 3, 4)
    page.note(200, 0)
    events = assemble_page(page.layout(), page.symbols())
    events["cells"][0]["events"][0]["duration"] = total
    bar, lines = reasons(page_view(page, events))
    assert lines == [reason]
    assert (bar["expected"], bar["total"]) == ("3/4", total)
    assert bar["words"] == f"{count} of 3 beats · {reason}"


@pytest.mark.parametrize("voices", [1, 2])
def test_voice_length_reason_only_with_several_voices(voices):
    page = Cell()
    page.time(40, 3, 4)
    page.note(200, 0)
    page.rest(400, "half")
    events = assemble_page(page.layout(), page.symbols())
    first, second = events["cells"][0]["events"]
    first["duration"] = "7/8"
    second.update(voice=voices, onset="0" if voices == 2 else "7/8")
    text = "Voice 1 lasts 3½ beats. The printed rhythm gives 3 beats."
    bar, lines = reasons(
        page_view(page, events, [dict(kind="bar_duration", cell="c1", marks=[], text=text)])
    )
    assert (text in lines) == (voices == 2)
    assert any(line.startswith("This bar is ") for line in lines)
    assert len(bar["voices"]) == voices


@pytest.mark.parametrize(("printed", "peer", "there"), [(True, "1/2", "3"), (False, "0", "1")])
def test_note_column_names_the_beats(printed, peer, there):
    page = Cell(staves=3)
    for i in range(3):
        page.on(i)
        if printed:
            page.time(40, 3, 4)
        page.note(200, 0)
    events = assemble_page(page.layout(), page.symbols())
    for i, cell in enumerate(events["cells"]):
        cell["events"][0]["onset"] = "5/8" if i == 0 else peer
    bar, _ = reasons(page_view(page, events))
    onset = [r for r in bar["reasons"] if r["kind"] == "staff_onset"]
    assert onset == [
        dict(
            kind="staff_onset",
            marks=[events["cells"][0]["events"][0]["notes"][0]["head"]],
            text=f"This note starts on beat 3½. The other staves have it on beat {there}.",
        )
    ]


def test_empty_bar_shows_only_the_empty_reason():
    page = Cell()
    page.stroke("stem", (200, 50), (200, 140), (1, 0))
    _, lines = reasons(page_view(page))
    assert lines == ["This bar has no notes or rests."]


def test_missing_instrument_names_raise_one_notice_and_leave_the_rhythm_queue_local():
    page = Cell(staves=8)
    for i in range(8):
        page.on(i)
        page.time(40, 4, 4)
        page.note(200, 0, head="half" if i == 2 else "whole")
    view = page_view(page)
    view.log["undone"] = []
    doc = view.document([])
    assert [r["kind"] for r in doc["notices"]] == ["transposition"]
    assert "8 instrument names" in doc["notices"][0]["text"]
    assert [c["cell"] for c in doc["cells"] if c["reasons"]] == ["c3"]
    summary, _ = view.summary()
    assert summary["notices"] == doc["notices"] and summary["doubtful"] == 1
    assert any(f["kind"] == "transposition" for f in view.stitched()["flags"])


def test_part_wide_notice_keeps_its_instrument_and_bar_findings_keep_their_scope():
    page = Cell(staves=2)
    for i in range(2):
        page.on(i).note(200, 0, head="whole")
    view = page_view(page)
    flags = view.stitched()["flags"]
    flags.extend(
        [
            dict(kind="parts", part="P2", bar=None, detail="Check the label."),
            dict(kind="parts", part="P2", bar=0, detail="Check the staff."),
            dict(kind="parts", part="P2", bar=None, detail="Check the label."),
        ]
    )
    notices, _ = view.score_findings
    assert [r["text"] for r in notices] == ["Part 2 · Check the label."]
    assert reasons(view)[1] == []
    assert reasons(view, "c2")[1] == ["Check the staff."]


def test_unknown_meter_counts_quarter_beats():
    page = Cell()
    page.note(200, 0, head="whole")
    bar, lines = reasons(page_view(page))
    assert bar["words"] == "4 quarter beats. The app found no time signature."
    assert bar["expected"] is None
    assert lines == []


def test_unknown_meter_keeps_the_page_comparison_for_review_only():
    page = Cell(staves=3)
    for i in range(3):
        page.on(i).note(200, 0, head="half" if i == 0 else "whole")
    view = page_view(page)
    bar, lines = reasons(view)
    assert lines == ["The rhythm on this page suggests 4 quarter-note beats here."]
    assert bar["expected"] is None and not bar.get("suggestions")
    assert bar["words"] == "2 quarter beats. The app found no time signature."
    assert not reasons(view, "c2")[1]
    assert not reasons(view, "c3")[1]


def test_unknown_meter_does_not_repeat_a_stale_length_or_use_a_former_neighbour():
    page = Cell(staves=3)
    for i in range(3):
        page.on(i).note(200, 0, head="half" if i == 0 else "whole")
    view = page_view(page)
    view.regrouped = {(0, "st1")}
    assert not reasons(view)[1]
    files = view.base["0001"]
    events = deepcopy(files["events"])
    events["cells"][0]["events"][0]["duration"] = "1"
    assert not reasons(page_view(page, events, files["flags"]["flags"]))[1]


def test_stale_four_beat_finding_disappears_when_three_beats_fit():
    page = Cell()
    page.time(40, 3, 4)
    page.note(200, 0, head="half", dots=1)
    raw = "This bar lasts 3 quarter-note beats. Expected 4 quarter-note beats."
    bar, lines = reasons(
        page_view(
            page,
            findings=[
                dict(cell="c1", kind="bar_duration", marks=[], text=raw),
            ],
        )
    )
    assert lines == []
    assert bar["expected"] == "3/4"
    assert bar["words"] == "Fits the bar · 3 of 3 beats"


def test_two_staff_part_keeps_tie_on_its_note_and_merges_equal_lines():
    page = Cell(staves=2)
    heads = []
    for i, (sign, position) in enumerate([("g", -2), ("f", 2)]):
        page.on(i)
        page.clef(20, sign, position)
        heads.append(page.note(200, 0, stem=None)["heads"][0]["id"])
    layout = page.layout()
    for staff in layout["systems"][0]["staves"]:
        staff["part"] = None
    layout["systems"][0]["groups"] = [
        dict(id="g1", kind="brace", box=[0, 100, 8, 480], staves=["st1", "st2"])
    ]
    view = page_view(page, layout=layout)
    op = dict(op="note.tie", target="h:" + heads[1], value=True, page="0001")
    changed = view.after({**view.log, "transactions": [dict(id="t1", ops=[op])]}, {"0001"})
    top, bottom = changed.cells
    assert top["part"] == bottom["part"]
    tie = dict(kind="tie", marks=[heads[1]], text="A tie from this note ends at no note.")
    assert tie in bottom["reasons"]
    assert all(r["kind"] != "tie" for r in top["reasons"])
    bar = bar_view(changed, top["part"], 0, 0)
    assert tie in bar["reasons"]
    assert [r for r in bar["reasons"] if r["kind"] == "no_stem"] == [
        dict(kind="no_stem", marks=heads, text="A notehead has no stem.")
    ]
