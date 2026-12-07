"""Questions use the actual row evidence, including ties that the stitcher reports."""

import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from scorista.service import structure as api
from scorista.stitch.build import StitchedScore
from scorista.structure import joined_places, questions

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stitch"))
from mini import page  # noqa: E402


class Snapshot:
    revision = 7
    settings = {"instrument_rows": "ask"}

    def __init__(self, sizes=(5, 2)):
        self.score = StitchedScore(
            parts=[dict(id=f"P{i + 1}", name=None) for i in range(max(sizes))]
        )
        self.score.systems = []
        self.pages = []
        for k, size in enumerate(sizes):
            staves = [dict(cells=[dict(events=[])]) for _ in range(size)]
            layout, events, text = page([staves], k=k)
            self.pages.append((f"{k + 1:04d}", layout, events, text, None))
            [system] = layout["systems"]
            rows = [
                dict(
                    staff_id=st["id"],
                    part=f"P{i + 1}",
                    decided="full" if size == max(sizes) else "clefs",
                )
                for i, st in enumerate(system["staves"])
            ]
            self.score.systems.append(dict(page=k, system=system["id"], staves=rows, options=[]))

    def effective_pages(self):
        return self.pages

    def stitched(self):
        return self.score

    def questions(self):
        return questions(self.score, self.pages, self.settings)

    def label(self, row, string, k=-1):
        pid, layout, events, text, symbols = self.pages[k]
        block = dict(id=f"label{row}", role="instrument_name", owner=row, box=[0, 0, 30, 20])
        layout["text_blocks"].append(block)
        if string is not None:
            text = text or {"blocks": []}
            text["blocks"].append(dict(block=block["id"], string=string))
            self.pages[k] = (pid, layout, events, text, symbols)
        return block


def test_two_fits_supersedes_other_questions_on_same_system():
    snap = Snapshot()
    options = [["P1", "P2"], ["P2", "P5"]]
    snap.score.systems[-1]["options"] = options
    snap.label("p1st0.0", None)
    [q] = snap.questions()
    assert (q["page"], q["system"], q["kind"]) == ("0002", "p1sy0", "two_fits")
    assert q["staves"] == ["p1st0.0", "p1st0.1"]
    assert q["options"] == options
    assert q["text"] == "Which instruments are these 2 staves?"
    assert q["sub"] == "Page 2, system 1"


@pytest.mark.parametrize("string", [None, "", "   ", "Illegible"])
def test_unread_label_only_on_unsettled_staff(string):
    snap = Snapshot()
    snap.label("p1st0.0", string)
    snap.label("p1st0.1", "Ob.")
    snap.score.systems[-1]["staves"][1]["decided"] = "label"
    [q] = snap.questions()
    assert (q["kind"], q["staves"], q["options"]) == ("unread_label", ["p1st0.0"], [])
    snap.score.systems[-1]["staves"][0]["decided"] = "user"
    assert snap.questions() == []


def test_fewer_staves_when_only_clefs_and_order_decide():
    snap = Snapshot()
    [q] = snap.questions()
    assert (q["kind"], q["staves"], q["options"]) == ("fewer_staves", ["p1st0.0", "p1st0.1"], [])
    assert q["text"] == "Which 2 instruments play here?"
    assert q["sub"] == "Page 2, system 1 shows 2 of 5 staves."
    snap.score.systems[-1]["staves"][1]["decided"] = "label"
    assert snap.questions() == []


@pytest.mark.parametrize("size", [4, 2, 3], ids=["quartet", "piano", "song"])
def test_small_scores_ask_nothing(size):
    snap = Snapshot((size, 1))
    snap.score.systems[-1]["options"] = [["P1"], ["P2"]]
    snap.label("p1st0.0", None)
    assert snap.questions() == []


def test_auto_and_answered_system():
    snap = Snapshot()
    snap.settings = {"instrument_rows": "auto"}
    assert snap.questions() == []
    snap.settings = {"instrument_rows": "ask"}
    for row in snap.score.systems[-1]["staves"]:
        row["decided"] = "user"
    assert snap.questions() == []


def test_structure_boxes_and_anchors_come_from_first_fullest_system():
    snap = Snapshot((2, 5, 5))
    block = snap.label("p2st0.1", "Vl. II")
    view = api.structure_view(snap)
    assert (view["revision"], view["settings"]) == (7, snap.settings)
    assert view["questions"] == snap.questions()
    assert [p["anchor"] for p in view["parts"]] == [
        dict(page="0002", staff=f"p1st0.{i}") for i in range(5)
    ]
    system = view["systems"][-1]
    assert system["box"] == [0, 0, 200, 440]
    assert system["staves"][1] == dict(
        staff_id="p2st0.1",
        part="P2",
        decided="full",
        box=[0, 100, 200, 140],
        label=dict(block=block["id"], box=block["box"], text="Vl. II"),
    )
    assert system["staves"][0]["label"] is None


def test_one_card_per_system_including_after_an_answer():
    snap = Snapshot()
    for r in snap.score.systems[-1]["staves"]:
        snap.label(r["staff_id"], None)
    [q] = snap.questions()
    assert q["staves"] == ["p1st0.0"]
    assert q["text"] == "What does this label say?"
    assert q["sub"] == "Page 2, staff 1"
    snap.score.systems[-1]["staves"][0]["decided"] = "user"
    assert snap.questions() == []


def test_fullest_anchor_round_trip_through_score_packages():
    engine = pytest.importorskip("scorista.edits.score", reason="requires the ed-core package")
    snap = Snapshot((2, 5))
    # Drop the optional symbols stage on these hand-built pages.
    stages = [p[1:4] for p in snap.pages]
    snap.score = engine.build(stages, {})
    before = api.structure_view(snap)
    [q] = before["questions"]
    assert q["kind"] == "two_fits"
    current = [s["part"] for s in before["systems"][0]["staves"]]
    alternative = next(path for path in q["options"] if path != current)
    anchors = {p["id"]: p["anchor"] for p in before["parts"]}
    assignments = [
        dict(page=q["page"], staff=staff, part_of=anchors[part])
        for staff, part in zip(q["staves"], alternative, strict=True)
    ]
    assert all(a["part_of"]["page"] == "0002" for a in assignments)
    op = dict(op="structure.assign", value=dict(staves=assignments))
    log = dict(settings=snap.settings, transactions=[dict(ops=[op])])
    answers = {(a["page"], a["staff"]): a["part_of"] for a in assignments}
    mapping = engine.overrides([p[0] for p in snap.pages], {}, log, answers)
    snap.score = engine.build(stages, mapping)
    after = api.structure_view(snap)
    assert after["questions"] == []
    assert [(s["part"], s["decided"]) for s in after["systems"][0]["staves"]] == [
        (part, "user") for part in alternative
    ]
    log["settings"] = {"instrument_rows": "auto"}
    assert engine.overrides([p[0] for p in snap.pages], {}, log, answers) == {}


def test_group_assignments_by_staff_identity_and_keep_local_targets():
    snap = Snapshot((6, 2, 2, 2, 2, 2))
    systems = snap.score.systems
    systems[2]["staves"][1]["part"] = "P5"  # same count, different players
    for s in systems[4:]:
        s["options"] = [["P1", "P2"], ["P1", "P4"]]
    systems[5]["staves"][1]["part"] = "P4"
    systems[5]["options"].reverse()
    fewer, other, tie = snap.questions()
    assert [q["kind"] for q in (fewer, other, tie)] == ["fewer_staves", "fewer_staves", "two_fits"]
    assert fewer["systems"] == [
        dict(page=f"{k + 1:04d}", system=f"p{k}sy0", staves=[f"p{k}st0.0", f"p{k}st0.1"])
        for k in (1, 3)
    ]
    assert len(other["systems"]) == 1
    assert tie["options"] == systems[4]["options"]
    assert [p["staves"] for p in tie["systems"]] == [["p4st0.0", "p4st0.1"], ["p5st0.0", "p5st0.1"]]
    assert tie["text"] == "Which instrument is this staff?"


def test_repeated_unread_picture_on_different_rows_with_same_local_block_id():
    snap = Snapshot((5, 2, 3, 5))
    images = {}
    for k in (1, 2, 3):
        pid = snap.pages[k][0]
        image = images[pid] = Image.new("L", (60, 120), "white")
        for i, row in enumerate(snap.score.systems[k]["staves"]):
            target = i == k - 1
            label = snap.label(row["staff_id"], None if target else "Ob.", k=k)
            label["box"] = [0, i * 20, 50, (i + 1) * 20]
            if target:
                label["id"] = "unread"
            # On the last system, the supposed label box is blank.
            if not (target and k == 3):
                ImageDraw.Draw(image).text((3, i * 20), "Cl 2" if target else "Ob.", fill=0)
    snap.pixels = lambda pid: (images[pid], None)
    a, b = api.structure_view(snap)["questions"]
    assert a["systems"] == [
        dict(page="0002", system="p1sy0", staves=["p1st0.0"]),
        dict(page="0003", system="p2sy0", staves=["p2st0.1"]),
    ]
    assert b["systems"] == [dict(page="0004", system="p3sy0", staves=["p3st0.2"])]


def test_suggest_only_unused_named_parts_in_order_with_a_compatible_clef():
    snap = Snapshot((11, 3))
    for p in snap.score["parts"]:
        p["name"] = "Instrument " + p["id"]
    snap.score["parts"][2]["name"] = None
    rows = snap.score.systems[1]["staves"]
    for row, pid in zip(rows, ["P2", "P6", "P10"], strict=True):
        row["part"] = pid
    snap.label(rows[1]["staff_id"], None)

    def set_clef(k, i, sign, line):
        cell = snap.pages[k][2]["cells"][i]
        cell["signs"] = [dict(kind="clef", onset="0", value=dict(sign=sign, line=line, octave=0))]

    set_clef(1, 1, "G", 2)
    for i in (0, 1, 2, 3, 5, 6, 7, 9, 10):
        set_clef(0, i, "G", 2)
    set_clef(0, 4, "F", 4)
    [q] = snap.questions()
    # P5 has the wrong clef, P6 is in use, P9 has no clef evidence.
    assert q["options"] == [["P7"], ["P4"], ["P8"]]
    snap.score["parts"][3]["name"] = None
    assert snap.questions()[0]["options"] == [["P7"], ["P8"], ["P9"]]


def test_fully_read_system_suppresses_even_an_exact_tie():
    snap = Snapshot()
    snap.score.systems[-1]["options"] = [["P1", "P2"], ["P4", "P5"]]
    snap.label("p1st0.0", "Fl 1")
    snap.label("p1st0.1", "Fl 2")
    assert snap.questions() == []


def test_named_part_on_full_system_needs_no_label_question():
    snap = Snapshot((5,))
    snap.label("p0st0.0", None)
    assert snap.questions()[0]["kind"] == "unread_label"
    snap.score["parts"][0]["name"] = "Bassoon"
    assert snap.questions() == []


def test_number_systems_and_staves_in_reading_order_on_the_page():
    snap = Snapshot((5,))
    first, second = snap.score.systems[0], dict(snap.score.systems[0])
    first["staves"], second["staves"] = first["staves"][:2], first["staves"][2:]
    second["system"] = "split"
    snap.score.systems += [second]
    # Keep one full orchestral system on a later page.
    full = Snapshot((5,))
    snap.pages.append(("next-page", *full.pages[0][1:]))
    snap.score.systems.append(dict(full.score.systems[0], page=1))
    snap.label(second["staves"][0]["staff_id"], None, k=0)
    assert snap.questions()[0]["sub"] == "Page 1, staff 3"
    second["options"] = [["P1", "P3", "P5"], ["P2", "P4", "P5"]]
    assert snap.questions()[0]["sub"] == "Page 1, system 2"


def test_joined_field_and_one_summary_place_for_both_halves_of_a_split():
    snap = Snapshot((5, 5, 5))
    joined = dict(
        kind="joined", layout_systems=["s1", "s2"], text="Page 1: two systems read as one"
    )
    split = dict(kind="split", layout_systems=["s1"], text="Page 2: one system read as two")
    first, second, _ = snap.score.systems
    first["joined"] = joined
    second["joined"] = split
    halves = second["staves"]
    second["staves"] = halves[:2]
    snap.score.systems.insert(2, dict(second, system="second half", staves=halves[2:]))
    assert [s["joined"] for s in api.structure_view(snap)["systems"]] == [
        joined,
        split,
        split,
        None,
    ]
    assert joined_places(snap.score) == [
        "Page 1: the app reads separate system boxes as one system.",
        "Page 2: the app reads 2 systems.",
    ]


def test_count_instruments_and_printed_staves_separately():
    snap = Snapshot((6, 3))
    snap.score["parts"].pop()
    snap.score["parts"][-1]["staves"] = 2
    snap.score.systems[0]["staves"][-1]["part"] = "P5"
    rows = snap.score.systems[1]["staves"]
    rows[1]["part"] = rows[2]["part"] = "P5"
    [q] = snap.questions()
    assert q["text"] == "Which 2 instruments play here?"
    assert q["sub"] == "Page 2, system 1 shows 3 of 6 staves."


def test_suggestions_use_printed_clefs_on_pages_without_assembled_signs():
    snap = Snapshot((5, 1))
    for part in snap.score["parts"]:
        part["name"] = part["id"]
    for k, signs in enumerate(("GFGFG", "F")):
        pid, layout, events, text, _ = snap.pages[k]
        marks = []
        for i, (sign, cell) in enumerate(zip(signs, events["cells"], strict=True)):
            del cell["signs"]
            row = snap.score.systems[k]["staves"][i]
            marks.append(
                dict(
                    id=f"m{i}",
                    cls="clef." + sign.lower(),
                    cell=cell["cell"],
                    staff=row["staff_id"],
                    position=2 if sign == "F" else -2,
                    box=[0, i * 100, 10, i * 100 + 10],
                )
            )
        snap.pages[k] = (pid, layout, events, text, {"marks": marks})
    snap.label("p1st0.0", None)
    [q] = snap.questions()
    assert q["options"] == [["P2"], ["P4"]]
