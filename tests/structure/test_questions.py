"""Questions use the actual row evidence, including ties that the stitcher reports."""

import sys
from pathlib import Path

import pytest

from scorista.service import structure as api
from scorista.stitch.build import StitchedScore
from scorista.structure import questions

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

    def label(self, row, string):
        pid, layout, events, text, symbols = self.pages[-1]
        block = dict(id=f"label{row}", role="instrument_name", owner=row, box=[0, 0, 30, 20])
        layout["text_blocks"].append(block)
        if string is not None:
            text = text or {"blocks": []}
            text["blocks"].append(dict(block=block["id"], string=string))
            self.pages[-1] = (pid, layout, events, text, symbols)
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
    assert q["text"].endswith("?")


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
    assert "2 of the 5" in q["text"]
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


def test_each_unread_label_can_be_answered_independently():
    snap = Snapshot()
    for r in snap.score.systems[-1]["staves"]:
        snap.label(r["staff_id"], None)
    a, b = snap.questions()
    assert a["id"] != b["id"]
    assert a["staves"] == ["p1st0.0"] and b["staves"] == ["p1st0.1"]
    snap.score.systems[-1]["staves"][0]["decided"] = "user"
    assert snap.questions() == [b]


def test_fullest_anchor_round_trip_through_score_packages():
    engine = pytest.importorskip("scorista.edits.score", reason="requires the ed-core package")
    snap = Snapshot((2, 5))
    # Drop the optional symbols stage on these hand-built pages.
    stages = [p[1:4] for p in snap.pages]
    snap.score = engine.build(stages, {})
    before = api.structure_view(snap)
    [q] = before["questions"]
    assert q["kind"] == "two_fits"
    alternative = next(
        path for path in q["options"] if path != [s["part"] for s in before["systems"][0]["staves"]]
    )
    anchors = {p["id"]: p["anchor"] for p in before["parts"]}
    assignments = [
        dict(page=q["page"], staff=staff, part_of=anchors[part])
        for staff, part in zip(q["staves"], alternative, strict=True)
    ]
    assert all(a["part_of"]["page"] == "0002" for a in assignments)
    op = dict(op="structure.assign", value=dict(staves=assignments))
    log = dict(settings=snap.settings, transactions=[dict(ops=[op])])
    mapping = engine.overrides([p[0] for p in snap.pages], {}, log)
    snap.score = engine.build(stages, mapping)
    after = api.structure_view(snap)
    assert after["questions"] == []
    assert [(s["part"], s["decided"]) for s in after["systems"][0]["staves"]] == [
        (part, "user") for part in alternative
    ]
    log["settings"] = {"instrument_rows": "auto"}
    assert engine.overrides([p[0] for p in snap.pages], {}, log) == {}
