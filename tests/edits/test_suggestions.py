"""Rhythm proposals: one misreading the ink supports that makes the bar add up, or nothing.

Each page is three bars of one staff in 4/4 read by the real assembler; the bar under test is
the middle one unless a test says otherwise, the others hold a whole note each.
"""

from copy import deepcopy

from scorista.assemble import assemble_page
from scorista.checks import flags
from scorista.edits.bar import bar_view
from scorista.edits.document import Snapshot
from scorista.edits.operations import validate
from scorista.edits.replay import Assemblies
from scorista.edits.suggestions import suggestions
from tests.assemble.test_assemble import Cell

PID = "0001"
WIDTH = 1000  # px per bar


class Bars(Cell):
    """`n` bars of one staff, side by side; every mark belongs to the bar under it."""

    def __init__(self, n=3):
        super().__init__()
        self.n = n

    def layout(self):
        layout = super().layout()
        system = layout["systems"][0]
        staff = system["staves"][0]
        staff["lines"] = [[[0, y], [WIDTH * self.n, y]] for (_, y), _ in staff["lines"]]
        system["barlines"] = [
            {
                "id": f"b{k + 1}",
                "kind": "start" if k == 0 else "single",
                "crossings": [{"staff": staff["id"], "x": WIDTH * k}],
            }
            for k in range(self.n + 1)
        ]
        layout["cells"] = [
            {
                "id": f"c{k + 1}",
                "staff": staff["id"],
                "left": f"b{k + 1}",
                "right": f"b{k + 2}",
                "bar": {"number": str(k + 1), "index": k, "count": 1},
            }
            for k in range(self.n)
        ]
        return layout

    def add(self, cls, box, geometry=None, position=None, score=None, open_=()):
        m = super().add(cls, box, geometry, position, score, open_)
        g = m["geometry"]
        if g and g["kind"] == "segments":
            ax = min(p[0] for seg in g["segments"] for p in seg)
        elif g:
            ax = g["points"][0][0]
        else:
            ax = (m["box"][0] + m["box"][2]) / 2
        m["cell"] = f"c{int(ax // WIDTH) + 1}" if 0 <= ax < WIDTH * self.n else None
        return m


def page_of(build, at=1, meter=True, **options):
    page = Bars()
    if meter:
        page.time(40, 4, 4)
    for k in range(page.n):
        if k == at:
            page.parts = build(page, WIDTH * k, **options)
        else:
            page.note(WIDTH * k + 300, 0, head="whole")
    return page


def view_of(page, events=None, ops=None):
    layout, symbols = page.layout(), page.symbols()
    events = events or assemble_page(layout, symbols)
    files = dict(
        layout=layout,
        symbols=symbols,
        events=events,
        text=None,
        flags={"flags": flags(layout, symbols, events)},
    )
    pages = {PID: files}
    log = dict(transactions=[], revision=0, settings={"instrument_rows": "ask"}, cursor=None)
    view = Snapshot(None, "Review", log, pages, pages, Assemblies(), None, lambda *_: None)
    if ops:
        view = view.after({**log, "transactions": [dict(id="t1", ops=ops)]}, {PID})
    return view


def part_of(view):
    return view.cells[0]["part"]


def proposals(view, bar=1):
    return suggestions(view, view.bar_cells(part_of(view), bar))


def applied(page, view, proposal):
    """The bar after the proposal. A deleted mark makes the replay read the page again
    without it; the same reading is made here, then the event edits are replayed."""
    gone = {op["target"] for op in proposal["ops"] if op["op"] == "mark.delete"}
    if gone:
        page.marks = [m for m in page.marks if m["id"] not in gone]
        view = view_of(page)
    rest = [op for op in proposal["ops"] if op["op"] != "mark.delete"]
    if rest:
        view = view.after({**view.log, "transactions": [dict(id="t1", ops=rest)]}, {PID})
    return view


def fills(view, bar=1):
    shown = bar_view(view, part_of(view), bar, 0)
    return shown["total"] == shown["expected"]


def key(note):
    return "h:" + note["heads"][0]["id"]


def duration(note, kind, dots=0):
    return dict(op="event.duration", page=PID, target=key(note), value=dict(type=kind, dots=dots))


# ---- bars ---------------------------------------------------------------------------------------
def beamed_halves(page, x0, scores=(0.63, 0.76), extra=False):
    """Two quarters, then four notes on one eighth beam whose middle heads were read open:
    7 beats in 4/4."""
    quarter = page.note(x0 + 100, -1)
    page.note(x0 + 220, 0)
    a = page.note(x0 + 400, 1)
    halves = [
        page.note(x0 + 500, 2, head="half", score=scores[0]),
        page.note(x0 + 600, 1, head="half", score=scores[1]),
    ]
    d = page.note(x0 + 700, 0)
    page.beam(a, d, level=1)
    if extra:
        page.note(x0 + 850, 0)
    return dict(quarter=quarter, halves=halves)


def half_by_a_beam(page, x0, extra=False):
    """A printed half whose stem the eighths' beam reaches."""
    half = page.note(x0 + 100, 2, head="half")
    a = page.note(x0 + 400, 1)
    b = page.note(x0 + 500, 0)
    page.beam(half, b, level=1)
    page.note(x0 + 700, 0)
    if extra:
        page.note(x0 + 850, 0)
    return dict(half=half, eighths=[a, b])


def stray_two(page, x0, last="black", score=0.4):
    """Quarter, double-dotted eighth, 32nd and a last note under a fermata, with a 2 (an
    orchestral "a 2") printed over the first two."""
    page.note(x0 + 100, 0)
    page.note(x0 + 250, 1, flag="8th", dots=2)
    page.note(x0 + 420, 2, flag="32nd")
    end = page.note(x0 + 560, 0, head=last, score=score)
    page.glyph("fermata.above", end)
    digit = page.tuplet(x0 + 187, 2, None)
    return dict(last=end, digit=digit)


def beamed_duplet(page, x0):
    """A 2 over two beamed eighths, as a duplet is drawn, then three quarters."""
    a = page.note(x0 + 100, 0)
    b = page.note(x0 + 200, 1)
    page.beam(a, b, level=1)
    digit = page.tuplet(x0 + 162, 2, None)
    for x in (400, 550, 700):
        page.note(x0 + x, 0)
    return dict(digit=digit)


def weak_head(page, x0, positions=(1, 3, 0), scores=(None, None, 0.3)):
    """Three quarters, 3 beats in 4/4."""
    return dict(
        notes=[
            page.note(x0 + 100 + 200 * k, p, score=s)
            for k, (p, s) in enumerate(zip(positions, scores, strict=True))
        ]
    )


def weak_beam(page, x0, score=0.3):
    """Three quarters and four notes on one beam read as eighths: 5 beats in 4/4."""
    for x in (100, 220, 340):
        page.note(x0 + x, 1)
    notes = [page.note(x0 + x, 0) for x in (500, 580, 660, 740)]
    page.beam(notes[0], notes[-1], level=1)
    if score is not None:
        page.marks[-1].update(score=score, by="model")
    return dict(notes=notes)


# ---- beamed open heads ------------------------------------------------------------------------
def test_open_heads_inside_an_eighth_beam_become_eighths():
    page = page_of(beamed_halves)
    view = view_of(page)
    assert bar_view(view, part_of(view), 1, 0)["total"] == "7/4"
    (p,) = proposals(view)
    assert p["label"] == "Notes 4 and 5 as eighths"
    assert "both ends of the beam" in p["reason"] and "4/4" in p["reason"]
    assert p["ops"] == [duration(h, "eighth") for h in page.parts["halves"]]
    validate("commands", dict(request="r1", base_revision=0, label=p["label"], ops=p["ops"]))
    after = applied(page, view, p)
    assert fills(after)
    assert proposals(after) == []  # nothing more to propose once the bar fits


def test_a_printed_half_beside_a_beam_that_fits_is_left_alone():
    view = view_of(page_of(half_by_a_beam))
    assert fills(view)
    assert proposals(view) == []


def test_a_half_at_the_end_of_a_beam_is_not_taken_for_an_eighth():
    # the bar is a beat too long, but nothing on the far side of the half joins the beam
    view = view_of(page_of(half_by_a_beam, extra=True))
    assert not fills(view)
    assert proposals(view) == []


def test_no_proposal_when_the_beamed_reading_does_not_fill_the_bar():
    view = view_of(page_of(beamed_halves, extra=True))
    assert proposals(view) == []


def test_reading_and_history_are_left_as_they_were():
    view = view_of(page_of(beamed_halves))
    bar_view(view, part_of(view), 1, 0)  # the bar as the window shows it, before any proposal
    before = deepcopy((view.log, view.reading(PID).files))
    first = proposals(view)
    assert first and proposals(view) == first
    assert (view.log, view.reading(PID).files) == before


def test_a_pitch_correction_keeps_the_proposal_a_rhythm_correction_ends_it():
    page = page_of(beamed_halves)
    quarter, half = page.parts["quarter"], page.parts["halves"][0]
    moved = dict(op="note.position", page=PID, target=key(quarter), value=1)
    (p,) = proposals(view_of(page, ops=[moved]))
    assert p["label"] == "Notes 4 and 5 as eighths"
    assert proposals(view_of(page, ops=[duration(half, "quarter")])) == []


def test_a_gap_created_by_the_player_gets_no_proposal():
    page = page_of(weak_head)
    last = page.note(1780, 1)
    assert fills(view_of(page))
    for action in ("note.delete", "event.delete"):
        delete = dict(op=action, page=PID, target=key(last))
        view = view_of(page, ops=[delete])
        assert not fills(view)
        assert not proposals(view)


def test_two_voices_and_an_unknown_meter_get_no_proposal():
    page = page_of(beamed_halves)
    events = assemble_page(page.layout(), page.symbols())
    events["cells"][1]["events"][0]["voice"] = 2
    assert proposals(view_of(page, events=events)) == []
    assert proposals(view_of(page_of(beamed_halves, meter=False))) == []


# ---- a stray tuplet number ----------------------------------------------------------------------
def test_stray_two_and_an_uncertain_last_head_are_proposed_together():
    page = page_of(stray_two)
    view = view_of(page)
    assert bar_view(view, part_of(view), 1, 0)["total"] == "63/64"
    (p,) = proposals(view)
    assert p["label"] == "Remove the stray 2, note 4 as a half note"
    assert "notes 1 and 2" in p["reason"] and "shape of note 4" in p["reason"]
    assert p["ops"] == [
        dict(op="mark.delete", page=PID, target=page.parts["digit"]["id"]),
        duration(page.parts["last"], "half"),
    ]
    validate("commands", dict(request="r1", base_revision=0, label=p["label"], ops=p["ops"]))
    assert fills(applied(page, view, p))


def test_removing_the_two_alone_gives_three_beats():
    page = page_of(stray_two)
    page.marks = [m for m in page.marks if m["id"] != page.parts["digit"]["id"]]
    view = view_of(page)
    assert bar_view(view, part_of(view), 1, 0)["total"] == "3/4"


def test_stray_two_alone_when_that_fills_the_bar():
    page = page_of(stray_two, last="half", score=None)
    view = view_of(page)
    (p,) = proposals(view)
    assert p["label"] == "Remove the stray 2"
    assert p["ops"] == [dict(op="mark.delete", page=PID, target=page.parts["digit"]["id"])]
    assert fills(applied(page, view, p))


def test_no_guess_at_which_head_is_open_without_evidence():
    # without the 2 the bar is a beat short, and either quarter could be the half
    assert proposals(view_of(page_of(stray_two, score=None))) == []


def test_a_short_first_bar_may_be_a_pickup():
    view = view_of(page_of(stray_two, at=0))
    assert bar_view(view, part_of(view), 0, 0)["total"] == "63/64"
    assert proposals(view, bar=0) == []


def test_a_two_over_beamed_notes_is_a_duplet_as_drawn():
    # removing it would fill the bar, but the notes are drawn as a duplet
    assert proposals(view_of(page_of(beamed_duplet))) == []


# ---- one uncertain head, one uncertain beam --------------------------------------------------
def test_an_uncertain_head_on_a_line_read_filled():
    page = page_of(weak_head)
    view = view_of(page)
    (p,) = proposals(view)
    assert p["label"] == "Note 3 as a half note"
    assert p["ops"] == [duration(page.parts["notes"][2], "half")]
    assert fills(applied(page, view, p))


def test_an_uncertain_head_in_a_space_is_not_changed():
    assert proposals(view_of(page_of(weak_head, positions=(1, 3, 5)))) == []


def test_two_uncertain_heads_that_would_each_fill_the_bar_are_ambiguous():
    page = page_of(weak_head, positions=(0, 3, 2), scores=(0.3, None, 0.3))
    assert proposals(view_of(page)) == []


def test_an_uncertain_beam_counted_once_for_two():
    page = page_of(weak_beam)
    view = view_of(page)
    (p,) = proposals(view)
    assert p["label"] == "Notes 4–7 as 16ths"
    assert "beam count" in p["reason"]
    assert p["ops"] == [duration(n, "16th") for n in page.parts["notes"]]
    assert fills(applied(page, view, p))


def test_a_confident_beam_is_not_recounted():
    assert proposals(view_of(page_of(weak_beam, score=None))) == []


def ensemble(n=4, beats=4, unit=4, drift=0):
    """Four staves, one digit over the same figure. On one staff it acquired a short
    bracket. On another the final half on a ledger line was read as a filled head."""
    page = Cell(staves=n)
    for k in range(n):
        page.on(k)
        page.time(20, beats, unit)
        page.note(120, 0)
        a = page.note(280, 0, dots=2)
        b = page.note(420, 2)
        page.beam(a, b, 1)
        page.hook(b, 2, False)
        if k != 3:
            page.hook(b, 3, False)
        page.note(660, 6, head="black" if k == 1 else "half", score=0.93)
        page.tuplet(205 + (0 if k == 1 else drift), 2, None)
        if k == 2:
            page.add("tuplet.bracket", [110, 9, 235, 23])
    return page


def test_repeated_direction_supports_one_correction_per_staff():
    page = ensemble()
    view = view_of(page)
    expected = ["79/64", "63/64", "9/8", "81/64"]
    for i, current in enumerate(expected):
        part = f"P{i + 1}"
        shown = bar_view(view, part, 0, 0)
        assert shown["total"] == current
        (proposal,) = shown["suggestions"]
        assert "suggestions" not in bar_view(view, part, 0, 0, original=True)
        actions = proposal["ops"]
        assert actions[0]["op"] == "mark.delete"
        if i in (1, 3):
            assert "other staves" in proposal["reason"]
            assert actions[1]["value"]["type"] == ("half" if i == 1 else "32nd")
        else:
            assert len(actions) == 1
        after = applied(deepcopy(page), view, proposal)
        fixed = bar_view(after, part, 0, 0)
        assert fixed["total"] == fixed["expected"] == "1"
        assert not fixed.get("suggestions")


def test_no_extra_head_change_without_two_agreeing_staves():
    for page in [ensemble(n=2), ensemble(drift=48)]:
        shown = bar_view(view_of(page), "P2", 0, 0)
        assert shown["total"] == "63/64"
        assert "suggestions" not in shown


def test_compound_meter_protects_real_duplets_even_across_staves():
    page = Cell(staves=3)
    for k in range(3):
        page.on(k)
        page.time(30, 6, 8)
        page.note(120, 3, flag="8th")
        page.note(270, 2, flag="8th")
        page.tuplet(200, 2, None)
        page.note(480, 1, head="half")
    view = view_of(page)
    for part in view.parts:
        shown = bar_view(view, part["id"], 0, 0)
        assert shown["total"] == "7/8"
        assert shown["expected"] == "3/4"
        assert "suggestions" not in shown


def test_an_explicit_duplet_bracket_is_kept():
    page = page_of(stray_two, last="half")
    page.add("tuplet.bracket", [1090, 4, 1299, 25])
    view = view_of(page)
    assert not fills(view)
    assert not proposals(view)


def test_checked_original_and_applied_bars_do_not_offer_changes():
    page = page_of(beamed_halves)
    view = view_of(page)
    shown = bar_view(view, part_of(view), 1, 0)
    assert shown["suggestions"]
    assert not bar_view(view, part_of(view), 1, 0, original=True).get("suggestions")
    view.bar_cells(part_of(view), 1)[0]["checked"] = True
    assert not bar_view(view, part_of(view), 1, 0).get("suggestions")
