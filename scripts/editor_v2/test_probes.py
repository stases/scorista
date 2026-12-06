"""Small regressions for the measurement and suggestion prototypes."""

import json
import random
import sys
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from edit_probe import move_edges  # noqa: E402
from mark_probe import anchor_classes  # noqa: E402
from reread import aligned_cells, cell_proposal, export_page, signature, weak_options  # noqa: E402
from rhythm import apply_durations, suggest  # noqa: E402

from scorista.assemble import assemble_page  # noqa: E402
from scorista.formats.geometry import LayoutIndex, line_y  # noqa: E402
from scorista.pipeline import edit  # noqa: E402


def event(eid, onset, duration="1/4", typ="quarter", **kwargs):
    return {
        "id": eid,
        "voice": 1,
        "type": typ,
        "duration": duration,
        "dots": 0,
        "onset": onset,
        "marks": [eid + "m"],
        "grace": False,
        **kwargs,
    }


def test_ranked_fits_include_consistent_notation_and_preserve_original():
    entry = dict(cell="c", length="3/4", events=[event("a", "0"), event("b", "1/4")])
    before = deepcopy(entry)
    options = suggest(entry, Fraction(3, 4), {"am": 0.9, "bm": 0.3})
    assert [ops[0]["id"] for ops in options] == ["b", "a"]
    assert options[0][0] == {"id": "b", "type": "half", "dots": 0, "duration": "1/2"}
    assert apply_durations(entry["events"], options[1])[1]["onset"] == "1/2"
    assert entry == before


def test_two_edits_are_used_when_one_cannot_fill():
    entry = dict(cell="c", length="1", events=[event("a", "0"), event("b", "1/4")])
    assert [len(o) for o in suggest(entry, Fraction(1), {})] == [2]


@pytest.mark.parametrize(
    "change",
    [
        {"onset": "0"},
        {"voice": 2},
        {"tuplet": {"actual": 3, "normal": 2}},
        {"grace": True},
        {"whole_bars": 1},
    ],
)
def test_ambiguous_time_abstains(change):
    entry = dict(cell="c", length="3/4", events=[event("a", "0"), event("b", "1/4") | change])
    assert suggest(entry, Fraction(3, 4), {}) == []
    assert suggest(entry, None, {}) == []
    assert suggest(entry, Fraction(1), {}) == []


def test_anchor_ranking_uses_one_matching_anchor_and_can_abstain():
    pred = np.array([[10, 50], [10, 50], [6, 6], [6, 6], [0.72, 0.05], [0.18, 0.95], [0.10, 0.20]])
    names = {0: "stem", 1: "dot", 2: "ledger"}
    assert anchor_classes(pred, (7, 7, 13, 13), names, 2) == [("stem", 0.72), ("dot", 0.18)]
    assert anchor_classes(pred, (0, 0, 2, 2), names, 3) == []


def fixture():
    folder = HERE.parents[1] / "tests/data/fixtures/trio/pages/0001"
    return [json.loads((folder / (s + ".json")).read_text()) for s in ("layout", "symbols")]


def test_scope_and_stage_to_export_mapping():
    layout, symbols = fixture()
    idx = LayoutIndex(layout)
    cid = layout["cells"][0]["id"]
    sid = idx.cells[cid]["staff"]
    keep = [m for m in symbols["marks"] if m["cell"] != cid]
    proposal = cell_proposal(symbols, [], cid, idx, sid)
    assert proposal["marks"] == keep
    assert len(symbols["marks"]) > len(keep)
    events = assemble_page(layout, symbols)
    parsed, addresses = export_page((layout, events, None, symbols))
    rows = aligned_cells(parsed, parsed, addresses)
    assert rows and all(row["ok"] for row in rows)
    assert len({row["cid"] for row in rows}) == len(rows)
    assert signature([keep[0]]) == signature([{**keep[0], "id": "different"}])


def test_redrawn_bar_edges_rederive_neighbours_without_a_reader():
    layout, symbols = fixture()
    idx = LayoutIndex(layout)
    cell = next(c for c in idx.cells.values() if c["left"] and c["right"])
    new = move_edges(layout, cell["id"], both=True)
    layout2, staves = edit.apply_layout_edit(layout, new, np.zeros((3507, 2480), dtype=bool))
    assert not staves
    a = idx.cell_x_range(cell["id"])
    delta = 0.25 * idx.staves[cell["staff"]]["staff_space"]
    assert LayoutIndex(layout2).cell_x_range(cell["id"]) == tuple(round(x + delta, 2) for x in a)
    assert len(edit.cells_changed(layout, layout2, symbols, symbols)) > 1


def test_individual_weak_detections_keep_box_class_score_and_scope():
    mark = {"cell": "c1", "cls": "dot", "box": [10, 20, 13, 23], "score": 0.05}
    probes = [mark, {**mark, "score": 0.09}, {**mark, "cell": "c2"}, {**mark, "score": 0.5}]
    assert weak_options(probes, "c1") == [probes[1], mark]


def test_locked_event_cannot_be_shifted_by_a_duration_suggestion():
    entry = dict(cell="c", length="3/4", events=[event("a", "0"), event("b", "1/4")])
    assert suggest(entry, Fraction(3, 4), {"am": None}, protected={"b"}) == []
    choices = suggest(entry, Fraction(3, 4), {}, protected={"a"})
    assert [ops[0]["id"] for ops in choices] == ["b"]


def test_drawn_head_snaps_at_local_x_and_gets_a_person_owned_mark():
    layout, symbols = fixture()
    idx = LayoutIndex(layout)
    cid, cell = next(iter(idx.cells.items()))
    x0, x1 = idx.cell_x_range(cid)
    x = (x0 + x1) / 2
    st = idx.staves[cell["staff"]]
    y = line_y(st["lines"][0], x) - st["staff_space"]
    template = next(m for m in symbols["marks"] if m["cls"] == "notehead.black")
    box = [x - 5, y - 3, x + 5, y + 3]
    addition = {
        **template,
        "id": None,
        "box": box,
        "staff": cell["staff"],
        "cell": None,
        "position": None,
    }
    result = edit.apply_symbols_edit(
        symbols,
        {**symbols, "marks": symbols["marks"] + [addition]},
        layout,
        None,
        random.Random(13),
    )
    original = {m["id"] for m in symbols["marks"]}
    (new,) = [m for m in result["marks"] if m["id"] not in original]
    assert (new["by"], new["score"], new["position"], new["cell"]) == ("person", None, 6, cid)
