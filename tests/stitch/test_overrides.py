"""User choices at source cells, staves and notes survive score renumbering."""

import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from edits import drop_staff, files, truth_input
from mini import TREBLE, key, note, page, time

from scorista.export import musicxml
from scorista.export.excerpt import duration_words
from scorista.pipeline import downstream
from scorista.stitch import build_score


def change(cell, kind, value, through="next", k=0):
    return dict(page=k, cell=cell, kind=kind, value=value, through=through)


def parts_page():
    def row(prefix, sequences):
        return {
            "cells": [
                {"events": [note(prefix + str(i), 0, 1, 0)], "signs": signs}
                for i, signs in enumerate(sequences)
            ]
        }

    signs = [[TREBLE, time(4, 4)], [], [], [key(2)]]
    return page([[row("a", signs), row("b", signs)]])


def pitches(score, part):
    return [
        (n["step"], n["alter"], n["octave"])
        for m in score["measures"]
        if m["part"] == part
        for e in m["events"]
        for n in e["notes"]
    ]


@pytest.mark.parametrize(("through", "last"), [("next", 0), ("end", -1)])
def test_key_in_reach_only(through, last):
    data = parts_page()
    score = build_score(
        [data], overrides={"changes": [change("p0c0.0.1", "key", {"fifths": -1}, through)]}
    )
    assert [alter for _, alter, _ in pitches(score, "P1")] == [0, -1, -1, last]
    assert pitches(score, "P2") == [("B", 0, 4)] * 4


def test_clef_and_time_in_reach():
    data = parts_page()
    score = build_score(
        [data],
        overrides={
            "changes": [
                change("p0c0.0.1", "clef", dict(sign="F", line=4, octave=0)),
                change("p0c0.0.1", "time", dict(beats=3, beat_type=4), "end"),
            ]
        },
    )
    assert pitches(score, "P1") == [("B", 0, 4)] + [("D", 0, 3)] * 3
    assert duration_words(score, "P1", 2, 1)["expected"] == "3/4"
    assert duration_words(score, "P2", 2, 1)["expected"] == "1"
    assert score.cells[0, "p0c0.0.1"] == ("P1", 1, 1, 1)


def test_ties_across_pages_even_with_curve_evidence():
    docs = [
        page([[{"cells": [{"events": [note("same", 0, 1, 0)], "signs": [TREBLE]}]}]], k=k)
        for k in range(2)
    ]
    base = build_score(docs)
    assert not base["measures"][0]["events"][0]["notes"][0]["tie"]
    ties = [{"page": 0, "note": "samen0", "on": True}]
    score = build_score(docs, overrides={"ties": ties})
    n, stop = [m["events"][0]["notes"][0] for m in score["measures"]]
    assert n["tie_to"] == stop["id"]
    assert score.sources[n["id"]] == (0, "samen0")
    assert score.sources[stop["id"]] == (1, "samen0")
    ties.append({"page": 0, "note": "samen0", "on": False})
    assert musicxml(build_score(docs, overrides={"ties": ties})) == musicxml(base)


def test_fixed_staff_limits_the_other_paths():
    def staff(label):
        return {"cells": [{"signs": [TREBLE], "events": [note(label, 0, 1, 0)]}]}

    full = page([[staff(f"a{i}") for i in range(4)]])
    reduced = page([[staff("b"), staff("c")]], k=1)
    docs = [full, reduced]
    base = build_score(docs)
    assert len(base.systems[1]["options"]) == 2
    assert all(r["decided"] == "clefs" for r in base.systems[1]["staves"])
    score = build_score(
        docs,
        overrides={
            "staff_map": [dict(page=1, staff="p1st0.0", part_of=dict(page=0, staff="p0st0.2"))],
            "names": [dict(page=1, staff="p1st0.0", name="Viola")],
        },
    )
    a, b = score.systems[1]["staves"]
    assert (a["part"], a["decided"], b["part"]) == ("P3", "user", "P4")
    assert score.systems[1]["options"] == []
    assert score["parts"][2]["name"] == "Viola"
    assert score.cells[1, "p1c0.0.0"] == ("P3", 1, 1, 1)


def test_trio_marks_position_ties_signs_names_and_empty_identity():
    f = files()
    data = truth_input.prepare(*(f[k] for k in truth_input.FILES))
    base = build_score([data])
    assert not {"cells", "sources", "systems"} & base.keys()
    xml = musicxml(base)
    assert musicxml(build_score([data], overrides={})) == xml
    assert musicxml(build_score([data], overrides={"notes": {"position_first": False}})) == xml
    measure = next(m for m in base["measures"] if (m["part"], m["bar"]) == ("P1", 2))
    tied = next(n for e in measure["events"] for n in e["notes"] if n["tie"])
    _, src = base.sources[tied["id"]]
    cid = next(cid for (k, cid), cell in base.cells.items() if cell == ("P1", 1, 0, 1))
    row = data[0]["systems"][0]["staves"][0]["id"]
    score = downstream.build_score(
        [data],
        overrides={
            "ties": [dict(page=0, note=src, on=False)],
            "names": [dict(page=0, staff=row, name="Solo violin")],
            "changes": [change(cid, "time", dict(beats=5, beat_type=8), "end")],
        },
    )
    changed = ET.fromstring(musicxml(score))
    assert changed.findtext("./part-list/score-part/part-name") == "Solo violin"
    assert changed.findtext("./part/measure/attributes/time/beats") == "5"
    assert len(changed.findall(".//tie[@type='start']")) == 2
    assert len(changed.findall(".//tie[@type='stop']")) == 2
    n = next(n for c in data[1]["cells"] for e in c["events"] for n in e["notes"] if n["head"])
    n["position"] += 1
    assert musicxml(build_score([data], overrides={"notes": {"position_first": False}})) == xml
    assert musicxml(build_score([data])) != xml


def test_trio_reduced_system_can_be_assigned_by_hand():
    f = files()
    drop_staff(f, f["layout"]["systems"][1]["staves"][1]["id"])
    data = truth_input.prepare(*(f[k] for k in truth_input.FILES), blind_layout=True)
    full, short = [s["staves"] for s in data[0]["systems"]]
    score = build_score(
        [data],
        overrides={
            "staff_map": [
                dict(page=0, staff=short[0]["id"], part_of=dict(page=0, staff=full[1]["id"])),
            ]
        },
    )
    assert [(s["part"], s["decided"]) for s in score.systems[1]["staves"]] == [
        ("P2", "user"),
        ("P3", "clefs"),
    ]


def test_piano_meter_on_one_staff_and_whole_bar_rests():
    from mini import rest

    bass = dict(kind="clef", onset="0", value=dict(sign="F", line=4, octave=0))

    def row(prefix, clef):
        return {
            "cells": [
                {
                    "events": [rest(prefix + str(i), 0, 1, whole_bars=1)],
                    "signs": [clef, time(4, 4)] if i == 0 else [],
                }
                for i in range(3)
            ]
        }

    data = page([[row("a", TREBLE), row("b", bass)]], groups={0: [("brace", [0, 1])]})
    score = build_score(
        [data],
        overrides={"changes": [change("p0c0.1.1", "time", {"beats": 3, "beat_type": 4}, "end")]},
    )
    assert len(score["parts"]) == 1
    assert duration_words(score, "P1", 2, 1)["total"] == "1"
    assert duration_words(score, "P1", 2, 2)["total"] == "3/4"
    m = ET.fromstring(musicxml(score)).findall("part/measure")[1]
    assert m.findtext("attributes/time[@number='2']/beats") == "3"
    assert len(m.findall("note/rest[@measure='yes']")) == 2


def test_next_key_survives_an_unmarked_system_start():
    first = page([[{"cells": [{"events": [note("a", 0, 1, 0)], "signs": [TREBLE]}]}]])
    second = page(
        [
            [
                {
                    "cells": [
                        {"events": [note("b", 0, 1, 0)], "signs": [TREBLE]},
                        {"events": [note("c", 0, 1, 0)], "signs": [key(0)]},
                    ]
                }
            ]
        ],
        k=1,
    )
    score = build_score(
        [first, second], overrides={"changes": [change("p0c0.0.0", "key", {"fifths": -1})]}
    )
    assert [a for _, a, _ in pitches(score, "P1")] == [-1, -1, 0]


def test_time_until_a_printed_change_inside_the_anchor_bar():
    data = page(
        [
            [
                {
                    "cells": [
                        {"events": [note("a", 0, 1, 0)], "signs": [TREBLE, time(4, 4)]},
                        {
                            "events": [note("b", 0, "1/2", 0), note("c", "1/2", "1/2", 0)],
                            "signs": [time(3, 8, "1/2")],
                        },
                    ]
                }
            ]
        ]
    )
    score = build_score(
        [data], overrides={"changes": [change("p0c0.0.1", "time", {"beats": 3, "beat_type": 4})]}
    )
    times = [c for c in score["measures"][1]["changes"] if c["kind"] == "time"]
    assert [(c["onset"], c["value"]["beat_type"]) for c in times] == [("0", 4), ("1/2", 8)]


def test_synthetic_position_edit_and_original_pitch_source():
    event = note("a", 0, "1/4", 1)
    event["notes"][0]["head"] = "h1"
    layout, events, text = page([[{"cells": [{"events": [event], "signs": [TREBLE]}]}]])
    head = dict(
        id="h1",
        cls="notehead.black",
        position=0,
        box=[24, 19, 32, 25],
        staff="p0st0.0",
        cell="p0c0.0.0",
        geometry=None,
        open=[],
    )
    data = [(layout, events, text, {"marks": [head]})]
    assert pitches(build_score(data), "P1") == [("C", 0, 5)]
    assert pitches(build_score(data, overrides={"notes": {"position_first": False}}), "P1") == [
        ("B", 0, 4)
    ]
    assert head["position"] == 0


def test_trio_clef_and_key_recompute_the_engraved_pitches():
    f = files()
    data = truth_input.prepare(*(f[k] for k in truth_input.FILES))
    base = build_score([data])
    cid = next(c for (_, c), v in base.cells.items() if v == ("P1", 1, 0, 1))
    after = build_score(
        [data],
        overrides={
            "changes": [
                change(cid, "clef", {"sign": "F", "line": 4, "octave": 0}, "end"),
                change(cid, "key", {"fifths": -3}, "end"),
            ]
        },
    )
    assert pitches(base, "P1") != pitches(after, "P1")
    assert pitches(base, "P2") == pitches(after, "P2")
    m = ET.fromstring(musicxml(after)).find("part/measure")
    assert m.findtext("attributes/clef/sign") == "F"
    assert m.findtext("attributes/key/fifths") == "-3"


def test_override_replaces_a_key_carried_over_the_preceding_barline():
    data = page(
        [
            [
                {
                    "cells": [
                        {"events": [note("a", 0, 1, 0)], "signs": [TREBLE, key(0), key(-1, "1")]},
                        {"events": [note("b", 0, 1, 0)], "signs": []},
                    ]
                }
            ]
        ]
    )
    score = build_score([data], overrides={"changes": [change("p0c0.0.1", "key", {"fifths": 1})]})
    assert pitches(score, "P1") == [("B", 0, 4)] * 2


def test_saved_assignment_can_point_to_a_later_full_system():
    def system(k, count):
        return page(
            [
                [
                    {"cells": [{"events": [note(f"a{i}", 0, 1, 0)], "signs": [TREBLE]}]}
                    for i in range(count)
                ]
            ],
            k=k,
        )

    docs = [system(0, 3), system(1, 2), system(2, 3)]
    score = build_score(
        docs,
        overrides={
            "staff_map": [dict(page=1, staff="p1st0.0", part_of=dict(page=2, staff="p2st0.1"))]
        },
    )
    assert [(s["part"], s["decided"]) for s in score.systems[1]["staves"]] == [
        ("P2", "user"),
        ("P3", "clefs"),
    ]


def test_one_point_lead_does_not_offer_two_instrument_orders():
    # The second opening staff has a matching key (one point). The first has no sign.
    full = page([[{"cells": [{"events": [], "signs": signs}]} for signs in ([], [key(0)])]])
    short = page([[{"cells": [{"events": [], "signs": [key(0)]}]}]], k=1)
    system = build_score([full, short]).systems[1]
    assert system["options"] == []
    assert system["staves"][0]["part"] == "P1"  # the conservative automatic choice


def test_answer_uses_a_later_observed_staff_of_a_resting_instrument():
    def system(k, names):
        return page(
            [
                [
                    {
                        "name": name,
                        "cells": [{"events": [note(f"n{i}", 0, 1, 0)], "signs": [TREBLE]}],
                    }
                    for i, name in enumerate(names)
                ]
            ],
            k=k,
        )

    docs = [
        system(0, ["Flute", "Oboe", "Cello"]),
        system(1, [None]),
        system(2, ["Trombone", "Cello"]),
    ]
    base = build_score(docs)
    trombone = next(p["id"] for p in base["parts"] if p["name"] == "Trombone")
    assert trombone not in {r["part"] for r in base.systems[0]["staves"]}
    observed = base.systems[2]["staves"][0]
    assert observed["part"] == trombone != base.systems[1]["staves"][0]["part"]
    score = build_score(
        docs,
        overrides={
            "staff_map": [
                dict(page=1, staff="p1st0.0", part_of=dict(page=2, staff=observed["staff_id"]))
            ]
        },
    )
    assert score.systems[1]["staves"] == [dict(staff_id="p1st0.0", part=trombone, decided="user")]
    assert score.cells[1, "p1c0.0.0"][0] == trombone


@pytest.mark.parametrize("known", [True, False], ids=["known-parts", "inferred-rows"])
@pytest.mark.parametrize("count", [2, 3], ids=["reduced", "full"])
def test_answer_out_of_printed_order_keeps_automatic_mapping_and_exports(known, count):
    def system(k, size):
        return page(
            [
                [
                    {
                        "part": f"P{i + 1}" if known else None,
                        "cells": [{"events": [note(f"n{i}", 0, 1, i)], "signs": [TREBLE]}],
                    }
                    for i in range(size)
                ]
            ],
            k=k,
        )

    docs = [system(0, 3), system(1, count), system(2, 1)]
    auto = build_score(docs)

    def answer(k, i, j):
        return dict(page=k, staff=f"p{k}st0.{i}", part_of=dict(page=0, staff=f"p0st0.{j}"))

    good = answer(2, 0, 1)
    score = build_score(docs, overrides={"staff_map": [answer(1, 0, 1), answer(1, 1, 0), good]})
    assert score.systems[1] == auto.systems[1]
    assert score.systems[2]["staves"][0]["decided"] == "user"
    assert score.cells[2, "p2c0.0.0"][0] == "P2"
    assert any(
        f["kind"] == "parts" and f["bar"] == 1 and "use your answer" in f["detail"]
        for f in score["flags"]
    )
    assert musicxml(score) == musicxml(build_score(docs, overrides={"staff_map": [good]}))


def test_editor_reports_actual_joins_and_splits_with_layout_ids():
    from test_parts import staff

    names = ("Flute", "Cello")

    def rows(tag):
        return [staff("GF", i, tag, name=name) for i, name in enumerate(names)]

    full = page([rows("a")])
    fragments = page([[r] for r in rows("b")], k=1)
    oversized = page([rows("c") + rows("d")], k=2)
    score = build_score([full, fragments, oversized])
    ordinary, joined, first, second = [s["joined"] for s in score.systems]
    assert ordinary is None
    assert joined == dict(
        kind="joined",
        layout_systems=["p1sy0", "p1sy1"],
        text="On page 2, the app reads systems 1 to 2 as one.",
    )
    assert (
        first
        == second
        == dict(
            kind="split",
            layout_systems=["p2sy0"],
            text="On page 3, the app reads system 1 as 2 systems.",
        )
    )


def test_editor_reports_the_layout_readers_recorded_grouping_decisions():
    from scorista.pipeline.layout import same_system

    evidence = dict(
        box=1, line=False, group=False, divider=False, aligned=True, elsewhere=True, wide=False
    )
    _, uncertain = same_system(evidence)
    _, split = same_system(dict(evidence, divider=True))
    _, joined = same_system(dict(evidence, box=-1, line=True))
    staff = {"part": "P1", "cells": [{"events": [], "signs": [TREBLE]}]}
    data = page([[staff]] * 4)
    for system, flag in zip(data[0]["systems"], [uncertain, split, split, joined], strict=True):
        system["flags"] = [flag]
    ordinary, first, second, last = [s["joined"] for s in build_score([data]).systems]
    assert ordinary is None
    assert first == second
    assert (first["kind"], first["layout_systems"]) == ("split", ["p0sy1", "p0sy2"])
    assert (last["kind"], last["layout_systems"]) == ("joined", ["p0sy3"])
