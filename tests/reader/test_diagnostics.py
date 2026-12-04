"""Tests of the grouped validation diagnostics (pure Python, no torch)."""

import math

import pytest

from scorista.reader.diagnostics import (
    BANDS,
    GROUPS,
    PER_CLASS_COLUMNS,
    class_counts,
    class_groups,
    group_of,
    group_scores,
    per_class_rows,
    position_bands,
)
from scorista.reader.train_positions import ClassInfo, NoteheadResult, match_strip, summarize

# Class names of the `classes` label set, in id order, from its data.yaml.
CLASSES = """
    ledgerLine repeatDot segno coda clefG clefCAlto clefCTenor clefF clef8 clef15 timeSig0
    timeSig1 timeSig2 timeSig3 timeSig4 timeSig5 timeSig6 timeSig7 timeSig8 timeSig9
    timeSigCommon timeSigCutCommon noteheadBlackOnLine noteheadBlackInSpace
    noteheadHalfOnLine noteheadHalfInSpace noteheadWholeOnLine noteheadWholeInSpace
    noteheadDoubleWholeOnLine noteheadDoubleWholeInSpace augmentationDot stem tremolo1
    tremolo2 tremolo3 tremolo4 flag8thUp flag16thUp flag32ndUp flag64thUp flag128thUp
    flag8thDown flag16thDown flag32ndDown flag64thDown flag128thDown accidentalFlat
    accidentalNatural accidentalSharp accidentalDoubleSharp accidentalDoubleFlat keyFlat
    keyNatural keySharp articAccentAbove articAccentBelow articStaccatoAbove
    articStaccatoBelow articTenutoAbove articTenutoBelow articStaccatissimoAbove
    articStaccatissimoBelow articMarcatoAbove articMarcatoBelow fermataAbove fermataBelow
    caesura restDoubleWhole restWhole restHalf restQuarter rest8th rest16th rest32nd
    rest64th rest128th dynamicP dynamicM dynamicF dynamicS dynamicZ dynamicR ornamentTrill
    ornamentTurn ornamentTurnInverted ornamentMordent stringsDownBow stringsUpBow arpeggiato
    keyboardPedalPed keyboardPedalUp tuplet3 tuplet6 fingering0 fingering1 fingering2
    fingering3 fingering4 fingering5 slur beam tie restHBar dynamicCrescendoHairpin
    dynamicDiminuendoHairpin tuplet1 tuplet4 tuplet5 tuplet7 tuplet8 tuplet9 tupletBracket
    ottavaBracket
""".split()

# Class names of the `positions` label set, in id order, from its data.yaml.
POSITIONS = """
    ledgerLine repeatDot segno coda clefG clefCAlto clefCTenor clefF clef8 clef15 timeSig0
    timeSig1 timeSig2 timeSig3 timeSig4 timeSig5 timeSig6 timeSig7 timeSig8 timeSig9
    timeSigCommon timeSigCutCommon augmentationDot stem tremolo1 tremolo2 tremolo3 tremolo4
    flag8thUp flag16thUp flag32ndUp flag64thUp flag128thUp flag8thDown flag16thDown
    flag32ndDown flag64thDown flag128thDown accidentalFlat accidentalNatural accidentalSharp
    accidentalDoubleSharp accidentalDoubleFlat keyFlat keyNatural keySharp articAccentAbove
    articAccentBelow articStaccatoAbove articStaccatoBelow articTenutoAbove articTenutoBelow
    articStaccatissimoAbove articStaccatissimoBelow articMarcatoAbove articMarcatoBelow
    fermataAbove fermataBelow caesura restDoubleWhole restWhole restHalf restQuarter rest8th
    rest16th rest32nd rest64th rest128th dynamicP dynamicM dynamicF dynamicS dynamicZ
    dynamicR ornamentTrill ornamentTurn ornamentTurnInverted ornamentMordent stringsDownBow
    stringsUpBow arpeggiato keyboardPedalPed keyboardPedalUp tuplet3 tuplet6 fingering0
    fingering1 fingering2 fingering3 fingering4 fingering5 slur beam tie restHBar
    dynamicCrescendoHairpin dynamicDiminuendoHairpin tuplet1 tuplet4 tuplet5 tuplet7 tuplet8
    tuplet9 tupletBracket ottavaBracket noteheadBlack_p-12 noteheadBlack_p-11
    noteheadBlack_p-10 noteheadBlack_p-09 noteheadBlack_p-08 noteheadBlack_p-07
    noteheadBlack_p-06 noteheadBlack_p-05 noteheadBlack_p-04 noteheadBlack_p-03
    noteheadBlack_p-02 noteheadBlack_p-01 noteheadBlack_p+00 noteheadBlack_p+01
    noteheadBlack_p+02 noteheadBlack_p+03 noteheadBlack_p+04 noteheadBlack_p+05
    noteheadBlack_p+06 noteheadBlack_p+07 noteheadBlack_p+08 noteheadBlack_p+09
    noteheadBlack_p+10 noteheadBlack_p+11 noteheadBlack_p+12 noteheadBlack_below
    noteheadBlack_above noteheadBlack_otherStaff noteheadHalf_p-12 noteheadHalf_p-11
    noteheadHalf_p-10 noteheadHalf_p-09 noteheadHalf_p-08 noteheadHalf_p-07
    noteheadHalf_p-06 noteheadHalf_p-05 noteheadHalf_p-04 noteheadHalf_p-03
    noteheadHalf_p-02 noteheadHalf_p-01 noteheadHalf_p+00 noteheadHalf_p+01
    noteheadHalf_p+02 noteheadHalf_p+03 noteheadHalf_p+04 noteheadHalf_p+05
    noteheadHalf_p+06 noteheadHalf_p+07 noteheadHalf_p+08 noteheadHalf_p+09
    noteheadHalf_p+10 noteheadHalf_p+11 noteheadHalf_p+12 noteheadHalf_below
    noteheadHalf_above noteheadHalf_otherStaff noteheadWhole_p-12 noteheadWhole_p-11
    noteheadWhole_p-10 noteheadWhole_p-09 noteheadWhole_p-08 noteheadWhole_p-07
    noteheadWhole_p-06 noteheadWhole_p-05 noteheadWhole_p-04 noteheadWhole_p-03
    noteheadWhole_p-02 noteheadWhole_p-01 noteheadWhole_p+00 noteheadWhole_p+01
    noteheadWhole_p+02 noteheadWhole_p+03 noteheadWhole_p+04 noteheadWhole_p+05
    noteheadWhole_p+06 noteheadWhole_p+07 noteheadWhole_p+08 noteheadWhole_p+09
    noteheadWhole_p+10 noteheadWhole_p+11 noteheadWhole_p+12 noteheadWhole_below
    noteheadWhole_above noteheadWhole_otherStaff noteheadDoubleWhole_p-05
    noteheadDoubleWhole_p-04 noteheadDoubleWhole_p-02 noteheadDoubleWhole_p+00
    noteheadDoubleWhole_p+02 noteheadDoubleWhole_p+03 noteheadDoubleWhole_p+05
    noteheadDoubleWhole_otherStaff
""".split()


def group_sizes(names):
    sizes = dict.fromkeys(GROUPS, 0)
    for g in class_groups(dict(enumerate(names))).values():
        sizes[g] += 1
    return sizes


def test_real_label_sets_map_every_class_to_one_group():
    assert len(CLASSES) == 113 and len(POSITIONS) == 197
    assert group_sizes(CLASSES) == {
        "noteheads": 8,
        "stems_beams_flags": 16,
        "rests": 10,
        "accidentals": 5,
        "clefs": 6,
        "key_time_signatures": 15,
        "slurs_ties": 2,
        "articulations_ornaments_dynamics": 28,
        "other": 23,
    }
    # Same groups; noteheads carry type and staff position instead of on-line / in-space.
    assert group_sizes(POSITIONS) == group_sizes(CLASSES) | {"noteheads": 92}


def test_every_class_matches_exactly_one_pattern():
    import re

    for name in set(CLASSES) | set(POSITIONS):
        assert sum(bool(re.fullmatch(p, name)) for p in GROUPS.values()) == 1, name


def test_lookalike_names():
    assert group_of("keySharp") == "key_time_signatures"
    assert group_of("keyboardPedalPed") == "other"
    assert group_of("tupletBracket") == "other"
    assert group_of("dynamicCrescendoHairpin") == "articulations_ornaments_dynamics"
    assert group_of("noteheadBlack_otherStaff") == "noteheads"


def test_unknown_class_fails_loudly():
    with pytest.raises(ValueError, match="brace"):
        class_groups({0: "stem", 1: "brace", 2: "slurStart"})


def test_class_counts():
    # Detections: (correct, score, class); references: classes 0, 0, 0, 1, 2.
    dets = [(True, 0.9, 0), (True, 0.8, 0), (False, 0.7, 0), (True, 0.1, 0), (False, 0.6, 2)]
    correct, conf, pred = zip(*dets, strict=True)
    tp, fp, fn = class_counts(correct, conf, pred, [0, 0, 0, 1, 2], conf_min=0.5, num_classes=3)
    assert tp == [2, 0, 0]
    assert fp == [1, 0, 1]
    assert fn == [1, 1, 1]  # the correct detection at score 0.1 is below conf_min


def test_group_scores_pool_counts_not_class_means():
    names = {0: "stem", 1: "beam", 2: "slur", 3: "tie", 4: "clefG"}
    groups = class_groups(names)
    tp, fp, fn = [90, 0, 3, 0, 0], [10, 0, 1, 0, 0], [10, 10, 1, 0, 0]
    s = group_scores(tp, fp, fn, groups)
    assert list(s) == ["stems_beams_flags", "clefs", "slurs_ties"]  # order of GROUPS
    g = s["stems_beams_flags"]
    assert g["recall"] == pytest.approx(90 / 110)  # the mean of class recalls would be 0.45
    assert g["precision"] == pytest.approx(0.9)
    assert g["F1"] == pytest.approx(2 * 90 / (2 * 90 + 10 + 20))
    assert g["instances"] == 110
    assert s["slurs_ties"]["recall"] == 0.75 and s["slurs_ties"]["instances"] == 4
    assert all(math.isnan(s["clefs"][k]) for k in ("precision", "recall", "F1"))


def test_per_class_rows_weakest_first():
    names = {0: "stem", 1: "beam", 2: "slur", 3: "tie"}
    rows = per_class_rows(
        names,
        class_groups(names),
        [8, 1, 0, 0],
        [2, 0, 3, 0],
        [2, 9, 0, 0],
        {0: 0.7, 1: 0.1},
        {0: 0.5, 1: 0.05},
    )
    assert PER_CLASS_COLUMNS == [
        "class",
        "group",
        "instances",
        "precision",
        "recall",
        "F1",
        "AP50",
        "AP50-95",
    ]
    assert [r[0] for r in rows] == ["beam", "stem", "slur", "tie"]  # no references: last
    assert rows[0][:6] == ["beam", "stems_beams_flags", 10, 1.0, 0.1, pytest.approx(2 / 11)]
    assert rows[0][6:] == [0.1, 0.05] and rows[1][6:] == [0.7, 0.5]
    assert rows[2][3] == 0.0 and math.isnan(rows[2][4]) and math.isnan(rows[2][6])
    assert math.isnan(rows[2][7])


def test_position_bands():
    results = [
        NoteheadResult("black", p, True, ok)
        for p, ok in [(0, True), (-4, False), (4, True), (5, True), (-8, False), (9, True)]
    ] + [
        NoteheadResult("black", -12, True, False),
        NoteheadResult("half", None, True, True, "notehead_below"),
    ]
    assert BANDS == ("staff_0-4", "ledger_5-8", "ledger_9+")
    assert position_bands(results) == {
        "staff_0-4": (2, 3),
        "ledger_5-8": (1, 2),
        "ledger_9+": (2, 3),
    }
    assert position_bands([]) == dict.fromkeys(BANDS, (0, 0))


META = {
    0: ClassInfo("noteheadBlack_p+00", "notehead", "black", 0),
    1: ClassInfo("noteheadBlack_below", "notehead_below", "black", None),
    2: ClassInfo("noteheadBlack_above", "notehead_above", "black", None),
    3: ClassInfo("noteheadHalf_below", "notehead_below", "half", None),
}


def test_overflow_noteheads_are_scored_for_bands_but_not_for_summarize():
    a, b, c = (0, 0, 10, 10), (20, 0, 30, 10), (40, 0, 50, 10)
    # Reference below/black: detected as below/black (right), above/black and below/half (wrong).
    res = match_strip([a, b, c], [1, 1, 1], [a, b, c], [1, 2, 3], [0.9, 0.9, 0.9], META)
    assert [(r.kind, r.position, r.correct) for r in res] == [("notehead_below", None, True)] + [
        ("notehead_below", None, False)
    ] * 2
    assert position_bands(res)["ledger_9+"] == (1, 3)
    s = summarize(res + match_strip([a], [0], [a], [0], [0.9], META))
    assert s["n"] == 1 and s["position_accuracy"] == 1.0
