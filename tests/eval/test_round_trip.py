"""The round-trip runner on a one-page set made from the fixture: stand-ins, fake stages,
damage and flags, predictions, and the files it writes."""

import json
import shutil
import zipfile
from pathlib import Path

import pytest

from scorista import formats
from scorista.eval import round_trip
from scorista.eval.mark_damage import damage_marks

DATA = Path(__file__).parents[1] / "data"
SID = "fix1"


@pytest.fixture
def set_dir(tmp_path, monkeypatch):
    """<set>/fix1/s1/ (the fixture) and fix1/fix1.mxl (eval_cases.musicxml as its source)."""
    variant = tmp_path / "set" / SID / "s1"
    shutil.copytree(DATA / "fixtures" / "trio", variant)
    with zipfile.ZipFile(variant.parent / f"{SID}.mxl", "w") as z:
        z.writestr(
            "META-INF/container.xml",
            '<container><rootfiles><rootfile full-path="score.musicxml"/></rootfiles></container>',
        )
        z.writestr("score.musicxml", (DATA / "eval_cases.musicxml").read_text())
    monkeypatch.setattr(round_trip, "split_of", lambda: {SID: "render_validation"})
    return tmp_path / "set"


def run(set_dir, out, *args):
    assert round_trip.main([str(set_dir), "--out", str(out), *args]) == 0
    rep = json.loads((out / "report.json").read_text())
    lines = (out / "mismatches.jsonl").read_text().splitlines()
    assert (out / "report.md").read_text().startswith("# Round trip")
    return rep, [json.loads(x) for x in lines]


@pytest.mark.parametrize("mode", ["marks-to-events", "events-to-musicxml", "marks-to-musicxml"])
def test_identity_stand_in_is_perfect(set_dir, tmp_path, mode):
    rep, mismatches = run(set_dir, tmp_path / "out", "--mode", mode, "--stand-in", "identity")
    assert rep["scores"] == 1 and rep["pages"] == 1
    assert rep["totals"]["notes"]["f1"] == 1.0 and mismatches == []


@pytest.mark.parametrize("mode", ["marks-to-events", "events-to-musicxml"])
def test_corrupt_stand_in_finds_what_was_injected(set_dir, tmp_path, mode):
    rep, mismatches = run(set_dir, tmp_path / "out", "--mode", mode, "--stand-in", "corrupt")
    assert rep["injected"] and rep["differences"] == rep["injected"]
    assert len(mismatches) == sum(rep["injected"].values())
    assert all(m["score"] == SID and m["page"] == "0001" for m in mismatches if "cell" in m)
    for kind, cat in rep["categories"].items():
        assert cat["count"] == rep["injected"][kind] and cat["examples"]


def test_a_missing_stage_stops_the_run(set_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(round_trip, "_stage", lambda module, name: None)
    with pytest.raises(SystemExit, match="assemble_page"):
        round_trip.main([str(set_dir), "--mode", "marks-to-events", "--out", str(tmp_path)])


def fake_stages(monkeypatch, flagged=None):
    def assemble(layout, symbols):
        cells = [{"cell": c["id"], "events": []} for c in layout["cells"]]
        return {"format": "scorista-events", "cells": cells}

    def flags(layout, symbols, events):
        return [{"cell": c["id"], "why": "test"} for c in layout["cells"] if flagged(c)]

    fakes = {"assemble_page": assemble, "flags": flags}
    monkeypatch.setattr(round_trip, "_stage", lambda module, name: fakes.get(name))


def test_real_stages_are_called_and_flags_measured(set_dir, tmp_path, monkeypatch):
    fake_stages(monkeypatch, flagged=lambda c: c["id"] in ("c1", "c2"))
    rep, mismatches = run(
        set_dir, tmp_path / "out", "--mode", "marks-to-events", "--damage", "delete=0.3"
    )
    assert rep["totals"]["notes"]["recall"] == 0.0 and rep["differences"]["missing note"] == 46
    d = rep["damage"]
    assert d["cells"] == 18 and 0 < d["damaged cells"] <= 18 and d["delete"] > 0
    assert d["flagged damaged cells"] + d["flagged undamaged cells"] == 2
    assert d["fire_rate"] == d["flagged damaged cells"] / d["damaged cells"]
    alone = {k: v for k, v in d.items() if k.startswith("only ") and not k.endswith("flagged")}
    assert alone and all(k.startswith("only delete ") for k in alone)


def test_predicted_marks_are_read_from_the_run_folder(set_dir, tmp_path, monkeypatch):
    fake_stages(monkeypatch, flagged=lambda c: False)
    monkeypatch.setattr(round_trip, "_stage", lambda m, n: {"assemble_page": _echo}.get(n))
    with pytest.raises(SystemExit, match="stitch.build_score"):
        round_trip.main(
            [str(set_dir), "--mode", "predicted-to-musicxml", "--predictions", str(tmp_path)]
        )
    stages = {"assemble_page": _echo, "build_score": _build, "musicxml": _export}
    monkeypatch.setattr(round_trip, "_stage", lambda m, n: stages.get(n))
    run_dir = tmp_path / "run"
    page = set_dir / SID / "s1" / "pages" / "0001"
    damaged, _ = damage_marks(
        formats.load(page / "symbols.json"), formats.load(page / "layout.json"), delete=1.0
    )
    (run_dir / SID / "s1" / "pages" / "0001").mkdir(parents=True)
    formats.dump(damaged, run_dir / SID / "s1" / "pages" / "0001" / "symbols.json")
    args = ["--mode", "predicted-to-musicxml", "--predictions", str(run_dir)]
    _SEEN.clear()
    rep, _ = run(set_dir, tmp_path / "out", *args)
    assert _SEEN == [0]  # the assembly saw the predicted (all deleted) marks
    assert rep["totals"]["notes"]["recall"] == 0.0
    shutil.rmtree(run_dir / SID)
    rep, _ = run(set_dir, tmp_path / "out2", *args)
    assert any("no predicted symbols" in p for p in rep["per_score"][0]["problems"])


_SEEN = []


def _echo(layout, symbols):
    _SEEN.append(len(symbols["marks"]))
    return {"cells": []}


def _build(pages):
    assert [len(p) for p in pages] == [4]
    return {"parts": []}


def _export(score):
    return '<score-partwise version="4.0"><part-list/></score-partwise>'


def test_a_failing_stage_is_scored_as_empty_output(set_dir, tmp_path, monkeypatch):
    def broken(*args):
        raise ValueError("cannot read this")

    stages = {"build_score": broken, "musicxml": _export}
    monkeypatch.setattr(round_trip, "_stage", lambda m, n: stages.get(n))
    rep, _ = run(set_dir, tmp_path / "out", "--mode", "events-to-musicxml")
    assert rep["totals"]["stage_failures"] == 1
    assert rep["totals"]["notes"]["recall"] == 0.0 and rep["totals"]["bars"]["exact"] == 0
    assert any("cannot read this" in p for p in rep["per_score"][0]["problems"])


def test_truth_events_get_their_mark_links():
    page = DATA / "fixtures" / "trio" / "pages" / "0001"
    events = round_trip.linked(
        formats.load(page / "events.json"),
        formats.load(page / "symbols.json"),
        formats.load(page / "truth.json"),
    )
    notes = [n for c in events["cells"] for e in c["events"] for n in e["notes"]]
    assert all(len(n["marks"]) >= 1 for n in notes)  # every note has its notehead
    first = events["cells"][0]["events"][0]
    assert first["marks"] and first["notes"][0]["step"] == "D"  # its stem; pitch kept
