"""An overlapping head is a reason to look. It never authorizes an automatic edit."""

from copy import deepcopy

import pytest

from scorista.edits.bar import bar_view
from scorista.edits.suggestions import suggestions
from scorista.export import musicxml
from tests.assemble.test_assemble import Cell
from tests.edits.test_reasons import page_view, reasons


def twins(page, x=200, *, shift=0, position=0, by="model", kind="half"):
    n = page.note(x, 0, score=0.93)
    a = n["heads"][0]
    box = [v + (shift if i % 2 == 0 else 0) for i, v in enumerate(a["box"])]
    b = page.add("notehead." + kind, box, position=position, score=0.89)
    b["by"] = by
    return a, b


def apply(view, ops):
    log = {**view.log, "transactions": [dict(id="t1", ops=ops)]}
    return view.after(log, {"0001"})


def test_likely_duplicates_offer_one_reversible_edit_without_changing_the_rhythm():
    page = Cell()
    a, b = twins(page, shift=0.3)
    c, d = twins(page, x=410, kind="whole")
    view = page_view(page)
    original = deepcopy(view.base)
    xml = musicxml(view.stitched())
    bar, _ = reasons(view)
    assert bar["expected"] is None  # The proposal does not rely on a missing meter.
    assert bar["reasons"] == [
        dict(
            kind="duplicate_notehead",
            text="Two notes share the same spot. Check for a unison.",
            marks=[n["id"] for n in (a, b, c, d)],
        )
    ]
    (offer,) = bar["suggestions"]
    assert offer["ops"] == [
        dict(op="note.delete", page="0001", target="h:" + m["id"]) for m in (b, d)
    ]
    changed = apply(view, offer["ops"])
    fixed, _ = reasons(changed)
    assert not fixed.get("suggestions")
    assert all(r["kind"] != "duplicate_notehead" for r in fixed["reasons"])
    assert fixed["total"] == bar["total"] == "1/2"
    assert [len(e["notes"]) for e in fixed["voices"][0]["events"]] == [1, 1]
    assert not fixed["unresolved"]
    before = bar_view(changed, fixed["part"], 0, 0, original=True)
    assert [len(e["notes"]) for e in before["voices"][0]["events"]] == [2, 2]
    assert not before.get("suggestions")
    assert view.base == original and musicxml(view.stitched()) == xml


@pytest.mark.parametrize(
    "kwargs", [{"shift": 3}, {"position": 1}, {"by": "person"}, {"kind": "diamond"}]
)
def test_preserve_separate_heads_different_positions_manual_marks_and_harmonics(kwargs):
    page = Cell()
    twins(page, **kwargs)
    view = page_view(page)
    assert not suggestions(view, view.cells)
    assert not any(r["kind"] == "duplicate_notehead" for r in view.cells[0]["reasons"])


def test_no_proposal_after_a_player_edit_or_for_several_voices():
    page = Cell()
    a, _ = twins(page)
    page.note(600, 4)
    view = page_view(page)
    assert suggestions(view, view.cells)
    changed = apply(view, [dict(op="note.position", target="h:" + a["id"], page="0001", value=3)])
    assert not suggestions(changed, changed.cells)
    events = deepcopy(view.base["0001"]["events"])
    events["cells"][0]["events"][1].update(voice=2, onset="0")
    two = page_view(page, events)
    assert not suggestions(two, two.cells)


def test_never_delete_a_tie_endpoint_or_a_note_that_begins_a_span():
    page = Cell()
    a, b = twins(page)
    view = page_view(page)
    score = view.stitched()
    first, second = score["measures"][0]["events"][0]["notes"]
    score._incoming.add(second["id"])
    (proposal,) = suggestions(view, view.cells)
    drop = proposal["ops"][0]["target"]
    src = score.sources[first["id"]][1]
    assert drop == view.reading("0001").note_keys[src]
    assert drop in {"h:" + a["id"], "h:" + b["id"]}
    view.reading("0001").cells["c1"]["spans"].append(dict(start=src, end=None))
    assert not suggestions(view, view.cells)


def test_matching_ink_does_not_override_two_different_pitches():
    page = Cell()
    twins(page)
    view = page_view(page)
    score = view.stitched()
    score["measures"][0]["events"][0]["notes"][0]["alter"] = 1
    assert not suggestions(view, view.cells)


@pytest.mark.parametrize("kind", ["fermata", "tremolo"])
def test_a_faint_attached_sign_is_visible_until_corrected(kind):
    page = Cell()
    n = page.note(200, 0)
    if kind == "fermata":
        mark = page.glyph("fermata.above", n)
        value = False
    else:
        mark = page.glyph("tremolo.1", n, on_stem=True)
        value = dict(strokes=2, partner=None)
    mark.update(score=0.17, by="model")
    view = page_view(page)
    bar, _ = reasons(view)
    assert [(r["kind"], r["marks"]) for r in bar["reasons"]] == [("weak_" + kind, [mark["id"]])]
    key = bar["voices"][0]["events"][0]["key"]
    changed = apply(view, [dict(op=f"event.{kind}", target=key, page="0001", value=value)])
    assert not reasons(changed)[1]
    assert reasons(view)[1]


def test_tremolo_beam_has_one_specific_reason_and_other_weak_marks_stay_quiet():
    page = Cell()
    a = page.note(200, 0, head="half")
    b = page.note(400, 4, head="half")
    page.tremolo_beam(a, b)
    page.marks[-1].update(score=0.14, by="model")
    page.glyph("artic.accent", a).update(score=0.15, by="model")
    view = page_view(page)
    bar, lines = reasons(view)
    assert lines == ["Check the tremolo strokes against the scan."]
    left, right = bar["voices"][0]["events"]
    op = dict(
        op="event.tremolo",
        target=right["key"],
        page="0001",
        value=dict(strokes=2, partner=left["key"]),
    )
    assert not reasons(apply(view, [op]))[1]
