"""The cases of the cross-review of 2026-12-05 in which the comparison gave a wrong answer:
each must now be reported as what it is."""

import copy
import json
import shutil
import zipfile
from pathlib import Path

import pytest

from scorista import formats
from scorista.eval import compare_events, compare_musicxml, round_trip
from scorista.eval.compare import with_marks
from scorista.eval.mark_damage import damage_marks

DATA = Path(__file__).parents[1] / "data"
PAGE = DATA / "fixtures" / "trio" / "pages" / "0001"


def n(p="C", dur=4, typ="quarter", voice=1, staff=None, lead="", tail="", alter="", octave=4):
    pitch = (
        f"<pitch><step>{p}</step>{f'<alter>{alter}</alter>' if alter else ''}"
        f"<octave>{octave}</octave></pitch>"
        if p
        else "<rest/>"
    )
    return (
        f"<note>{lead}{pitch}"
        + (f"<duration>{dur}</duration>" if dur else "")
        + f"<voice>{voice}</voice><type>{typ}</type>"
        + (f"<staff>{staff}</staff>" if staff else "")
        + tail
        + "</note>"
    )


def ats(v):
    return f"<attributes>{v}</attributes>"


def score(*parts, ids=None):
    ids = ids or [f"P{i}" for i in range(len(parts))]
    head = "".join(f'<score-part id="{i}"><part-name>{i}</part-name></score-part>' for i in ids)
    body = ""
    for pid, bars in zip(ids, parts, strict=True):
        body += f'<part id="{pid}">'
        for j, b in enumerate(bars):
            body += f'<measure number="{j + 1}">' + (
                ats("<divisions>4</divisions>") if j == 0 else ""
            )
            body += b + "</measure>"
        body += "</part>"
    return f'<score-partwise version="4.0"><part-list>{head}</part-list>{body}</score-partwise>'


def one(*bars):
    return score(list(bars))


def diff(a, b, **kw):
    return compare_musicxml(a, b, **kw)


def _tremolo(end, strokes=2):
    sign = f'<tremolo type="{end}">{strokes}</tremolo>'
    return f"<notations><ornaments>{sign}</ornaments></notations>"


FERMATA = "<notations><fermata/></notations>"


def test_paired_tremolo_and_fermata_have_their_own_score_even_when_the_bar_fits():
    mod = (
        "<time-modification><actual-notes>2</actual-notes>"
        "<normal-notes>1</normal-notes></time-modification>"
    )
    reference = one(
        n(typ="half", tail=mod + _tremolo("start"))
        + n("E", typ="half", tail=mod + _tremolo("stop"))
        + n(dur=8, typ="half", tail=FERMATA)
    )
    flattened = one(n() + n("E") + n(dur=8, typ="half"))
    report = diff(reference, flattened)
    assert report["notes"]["f1"] == 1 and report["bars"]["exact"] == 1
    signs = report["notation"]
    assert signs["exact_bars"] == 0
    assert signs["fermata"]["expected"] == 1 and signs["fermata"]["got"] == 0
    assert signs["tremolo"]["expected"] == 2 and signs["tremolo"]["found"] == 0
    assert [m["change"] for m in signs["mismatches"]] == ["missing"] * 3
    assert [m["onset"] for m in signs["mismatches"]] == ["0", "1/4", "1/2"]
    assert [m["detail"] for m in signs["mismatches"]] == ["start 2", "stop 2", ""]
    same = diff(reference, reference)["notation"]
    assert same["exact_bars"] == 1 and same["mismatches"] == []
    assert same["tremolo"]["found"] == 2 and same["fermata"]["found"] == 1
    json.dumps(report)


def test_signs_survive_chord_order_and_whole_bar_rests():
    a = n(tail=FERMATA) + n("E", lead="<chord/>", tail=FERMATA)
    b = n("E") + n(lead="<chord/>", tail=FERMATA)
    rest = n(None, 16, "whole", tail=FERMATA)
    signs = diff(one(a, rest), one(b, rest))["notation"]
    assert signs["fermata"]["found"] == 2
    assert signs["mismatches"] == []
    assert diff(one(rest), one(n(None, 16, "whole")))["notation"]["exact_bars"] == 0
    hidden = rest.replace("<note>", '<note print-object="no">')
    assert diff(one(hidden), one(rest))["notation"]["fermata"]["expected"] == 0


def test_signs_match_only_at_the_right_onset_staff_and_stroke_count():
    t = _tremolo("single", 3)
    a = one(n(tail=t) + n())
    for b in (n() + n(tail=t), n(staff=2, tail=t) + n(), n(tail=_tremolo("single")) + n()):
        signs = diff(a, one(b))["notation"]
        assert signs["tremolo"]["found"] == 0
        assert {m["change"] for m in signs["mismatches"]} == {"missing", "extra"}
    assert diff(a, a.replace(' type="single"', ""))["notation"]["tremolo"]["found"] == 1


def test_signs_use_bar_alignment_and_count_missing_and_extra_parts():
    a = score([n("A", tail=FERMATA), n("B", tail=FERMATA)], [n("D", tail=_tremolo("single"))])
    b = one(n("C") + n("G"), n("A", tail=FERMATA), n("B", tail=FERMATA))
    signs = diff(a, b)["notation"]
    assert signs["fermata"]["found"] == 2
    assert signs["tremolo"]["expected"] == 1 and signs["tremolo"]["found"] == 0
    assert signs["mismatches"][0]["part"] == 2 and signs["mismatches"][0]["got_bar"] is None
    assert diff(b, a)["notation"]["mismatches"][0]["change"] == "extra"
    assert diff(a, "broken")["notation"]["fermata"]["expected"] == 2
    assert diff(a, "broken")["notation"]["fermata"]["recall"] == 0


# ---- what is heard and written ---------------------------------------------------------------


def test_a_shortened_chord_member():
    rep = diff(
        one(n(dur=8, typ="half") + n("E", dur=8, typ="half", lead="<chord/>")),
        one(n(dur=8, typ="half") + n("E", lead="<chord/>")),
    )
    assert "duration" in rep["differences"] and rep["bars"]["exact"] == 0


def test_tick_changes_of_expressible_values_are_heard():
    a = one("".join(n(dur=480) for _ in range(4))).replace(">4</divisions>", ">480</divisions>")
    b = a.replace("<duration>480<", "<duration>500<")  # each quarter 20 ticks longer
    rep = diff(a, b)
    assert rep["differences"].get("sounding duration") == 4 and rep["bars"]["exact"] == 0


def test_an_extra_beat_of_silence_in_a_pickup():
    def pickup(first):
        return one(first, n("D")).replace('number="1"', 'number="0" implicit="yes"')

    rep = diff(pickup(n()), pickup(n() + "<forward><duration>4</duration></forward>"))
    assert rep["differences"] == {"bar length": 1}


def test_a_transposed_part_sounds_elsewhere():
    t = ats("<transpose><diatonic>-1</diatonic><chromatic>-2</chromatic></transpose>")
    rep = diff(one(n()), one(t + n()))
    assert rep["differences"] == {"pitch": 1, "transpose": 1}


def test_fractional_alterations_are_kept():
    assert diff(one(n()), one(n(alter="0.5")))["differences"] == {"alter": 1}


def test_divisions_changed_inside_a_bar():
    rep = diff(one(n() + n("D")), one(n() + ats("<divisions>8</divisions>") + n("D", dur=8)))
    assert rep["differences"] == {}


def test_composite_meters_are_read_whole():
    t = "<time><beats>3</beats><beat-type>8</beat-type>"
    t += "<beats>2</beats><beat-type>8</beat-type></time>"
    other = t.replace("8</beat-type></time>", "4</beat-type></time>")
    assert diff(one(ats(t) + n()), one(ats(other) + n()))["differences"] == {"time": 1}


# ---- staves, voices and parts ------------------------------------------------------------------


def test_a_note_on_another_staff():
    staves = ats("<staves>2</staves>")
    rep = diff(one(staves + n(staff=1)), one(staves + n(staff=2)))
    assert rep["differences"] == {"staff": 1}


def test_a_key_for_another_staff():
    staves = ats("<staves>2</staves>")
    a = one(staves + ats('<key number="1"><fifths>1</fifths></key>') + n())
    b = one(staves + ats('<key number="2"><fifths>1</fifths></key>') + n())
    assert diff(a, b)["differences"] == {"key": 2}


def test_simultaneous_voices_written_in_the_other_order():
    va = n("C") + n(None)
    vb = n("D", voice=2) + n(None, voice=2)
    back = "<backup><duration>8</duration></backup>"
    assert diff(one(va + back + vb), one(vb + back + va))["differences"] == {}


def test_a_lost_first_part_is_the_first_part():
    a = score([n()], [n("E")])
    rep = diff(a, score([n("E")], ids=["P1"]))
    assert rep["differences"] == {"missing part": 1}
    assert rep["mismatches"][0]["part_id"] == "P0" and rep["notes"]["recall"] == 0.5


def test_parts_in_another_order():
    rep = diff(score([n()], [n("E")]), score([n("E")], [n()], ids=["P1", "P0"]))
    assert rep["differences"] == {"part order": 1} and rep["notes"]["f1"] == 1.0


# ---- counts ------------------------------------------------------------------------------------


def test_a_part_without_bars_is_not_counted_twice():
    rep = diff(score([n(), n("D")], []), score([n(), n("D")], []))
    assert rep["bars"]["exact"] == rep["bars"]["expected"] == 2


def test_an_absent_bar_is_not_an_empty_one():
    rep = diff(score([n(), n("D")], [n(), ""]), score([n(), n("D")], [n()]))
    assert rep["bars"]["expected"] == 4 and rep["bars"]["exact"] == 3
    assert rep["differences"] == {"missing bar": 1}


def test_rests_of_a_lost_bar_count_in_the_rest_recall():
    rep = diff(one(n("E"), n() + n(None)), one(n("E")))
    assert rep["rests"]["expected"] == 1 and rep["rests"]["recall"] == 0.0


def test_one_voice_bars_of_a_lost_part_stay_in_the_denominator():
    rep = diff(score([n()], [n("E")]), score([n()]))
    assert rep["bars"]["single_voice"] == 2 and rep["bars"]["single_voice_exact"] == 1


def test_a_shifted_score_is_wrong_at_every_index():
    bars = [n() + n("D"), n("D") + n()] * 10
    moved = [n("D") + n(), n() + n("D")] * 10
    rep = diff(one(*bars), one(*moved))
    assert rep["bars"]["same_index_exact"] == 0 and rep["bars"]["moved"] == 19


# ---- unreadable output -------------------------------------------------------------------------


@pytest.mark.parametrize("got", ["<", "zero divisions", "broken mxl"])
def test_unreadable_output_is_scored_as_empty(got, tmp_path):
    a = one(n())
    if got == "zero divisions":
        got = a.replace(">4</divisions>", ">0</divisions>")
    elif got == "broken mxl":
        got = tmp_path / "broken.mxl"
        got.write_bytes(b"broken")
    rep = diff(a, got)
    assert rep["notes"]["recall"] == 0.0 and rep["bars"]["exact"] == 0
    assert rep["problems"]["got"][0].startswith("cannot read")


# ---- single pages ------------------------------------------------------------------------------


def test_a_meter_only_one_side_states_at_the_first_bar_of_a_page():
    t = ats("<time><beats>3</beats><beat-type>4</beat-type></time>")
    a, b = one(n(), n("D")), one(t + n(), n("D"))
    assert diff(a, b)["differences"] == {"time": 1}
    assert diff(a, b, single_page=True)["differences"] == {}
    later = one(n(), t + n("D"))  # a change later on still counts
    assert diff(a, later, single_page=True)["differences"] == {"time": 1}


# ---- events ------------------------------------------------------------------------------------


@pytest.fixture
def trio():
    return [formats.load(PAGE / f"{k}.json") for k in ("events", "symbols", "truth")]


def flat(events):
    return [e for c in events["cells"] for e in c["events"]]


def test_drawn_parts_of_a_compound_articulation_are_compared(trio):
    events, symbols, truth = trio
    staccato = next(e for e in flat(events) if "staccato" in e["articulations"])
    staccato["articulations"] = ["detached-legato"]  # only its dot is drawn
    expected, dropped = with_marks(events, symbols, truth)
    assert dropped == 1  # the tenuto line is not on the page
    got = copy.deepcopy(expected)
    next(e for e in flat(got) if e["id"] == staccato["id"])["articulations"] = []
    assert compare_events(expected, got, by_position=True)["differences"] == {"articulation": 1}
    full = copy.deepcopy(expected)
    next(e for e in flat(full) if e["id"] == staccato["id"])["articulations"] = ["detached-legato"]
    assert compare_events(expected, full, by_position=True)["differences"] == {"articulation": 1}


def test_notes_without_a_position_are_not_scored(trio):
    expected, _ = with_marks(*trio)
    got = copy.deepcopy(expected)
    for side in (expected, got):
        flat(side)[0]["notes"][0]["position"] = None
    rep = compare_events(expected, got, by_position=True)
    assert rep["unscorable"] == 1 and rep["notes"]["expected"] == 45
    assert rep["differences"] == {"extra note": 1}


# ---- damage tool -------------------------------------------------------------------------------


def test_a_staffless_mark_drawn_for_a_shift_stays(trio):
    _, symbols, _ = trio
    layout = formats.load(PAGE / "layout.json")
    m = copy.deepcopy(next(m for m in symbols["marks"] if m["cls"] == "artic.staccato"))
    m.update(staff=None, cell=None, position=None)
    one_mark = {**symbols, "kind": "prediction", "marks": [m]}
    out, log = damage_marks(one_mark, layout, shift=1)
    assert log == [] and out["marks"] == [m]


def test_shifts_stay_on_the_page(trio, tmp_path):
    _, symbols, _ = trio
    layout = formats.load(PAGE / "layout.json")
    page = formats.load(PAGE / "page.json")
    m = copy.deepcopy(next(m for m in symbols["marks"] if m["cls"] == "artic.staccato"))
    width = m["box"][2] - m["box"][0]
    m["box"][0], m["box"][2] = 0.1, round(width + 0.1, 2)
    one_mark = {**symbols, "kind": "prediction", "marks": [m]}
    for name in ("page.json", "page.png", "layout.json", "text.json"):
        shutil.copy(PAGE / name, tmp_path / name)
    for seed in range(20):
        out, log = damage_marks(
            one_mark, layout, shift=1, seed=seed, size=(page["width"], page["height"])
        )
        assert out["marks"][0]["box"][0] >= 0
    out["marks"][0]["cell"] = out["marks"][0]["cell"]
    formats.dump(out, tmp_path / "symbols.json")
    assert not [p for p in formats.validate_page_set(tmp_path) if "outside" in p]


# ---- runner ------------------------------------------------------------------------------------

SOURCE = one(n() + n(None), n("E"))


@pytest.fixture
def two_scores(tmp_path, monkeypatch):
    for sid in ("a", "b"):
        variant = tmp_path / "set" / sid / "s1"
        shutil.copytree(DATA / "fixtures" / "trio", variant)
        with zipfile.ZipFile(variant.parent / f"{sid}.mxl", "w") as z:
            z.writestr(
                "META-INF/container.xml",
                '<container><rootfiles><rootfile full-path="s.musicxml"/></rootfiles></container>',
            )
            z.writestr("s.musicxml", SOURCE)
    monkeypatch.setattr(
        round_trip, "split_of", lambda: {"a": "render_validation", "b": "render_validation"}
    )
    return tmp_path / "set"


def run(set_dir, out, *args):
    assert round_trip.main([str(set_dir), "--out", str(out), *args]) == 0
    return json.loads((out / "report.json").read_text())


def test_a_requested_score_without_truth_stops_the_run(two_scores, tmp_path):
    (two_scores / "b" / "s1" / "score.json").unlink()
    args = ["--mode", "events-to-musicxml", "--stand-in", "identity", "--scores", "a", "b"]
    with pytest.raises(SystemExit, match="b"):
        round_trip.main([str(two_scores), "--out", str(tmp_path / "o"), *args])
    rep = run(two_scores, tmp_path / "o2", "--mode", "events-to-musicxml", "--stand-in", "identity")
    assert rep["scores"] == 1 and rep["not_rendered"] == ["b"]


def stages(monkeypatch, **fns):
    names = {"build_score": "build", "musicxml": "export", "assemble_page": "assemble"}
    monkeypatch.setattr(round_trip, "_stage", lambda m, name: fns.get(names.get(name, name)))


def test_one_failed_export_keeps_its_bars_in_every_count(two_scores, tmp_path, monkeypatch):
    outputs = iter([SOURCE, "<broken"])
    stages(monkeypatch, build=lambda pages: None, export=lambda score: next(outputs))
    rep = run(two_scores, tmp_path / "o", "--mode", "events-to-musicxml")
    bars = rep["totals"]["bars"]
    assert bars["expected"] == 4 and bars["exact"] == 2
    assert bars["single_voice"] == 4 and bars["single_voice_exact"] == 2


def test_an_unreadable_export_has_omr_ned_one(two_scores, tmp_path, monkeypatch):
    stages(monkeypatch, build=lambda pages: None, export=lambda score: "<broken")
    monkeypatch.setattr(
        round_trip,
        "_omr_ned",
        lambda source, xml: {"omr_ned": 1.0 if not xml else 0.0, "seconds": 0},
    )
    rep = run(two_scores, tmp_path / "o", "--mode", "events-to-musicxml", "--omr-ned")
    assert rep["totals"]["omr_ned_mean"] == 1.0


@pytest.mark.parametrize("output", [{}, {"cells": [{"cell": "c1", "events": [{"kind": "x"}]}]}])
def test_an_unreadable_assembly_is_a_failure(two_scores, tmp_path, monkeypatch, output):
    stages(monkeypatch, assemble=lambda layout, symbols: output)
    rep = run(two_scores, tmp_path / "o", "--mode", "marks-to-events")
    assert rep["totals"]["stage_failures"] == 2 and rep["totals"]["notes"]["recall"] == 0.0
