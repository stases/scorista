# Where the notes are lost on real scans

Measured on 2026-12-05 on branch `m2/real-rhythm` (cut from `m2/integration` c9d2356), from the stored predictions of the 70 real validation pages (`$SCORISTA_DATA/derived/integration/real3-robust`: layout model, reader-v2-a at about epoch 13, pixel geometry), each page alone through assembly, stitcher and writer, compared with its LEGATO MusicXML by `scorista.eval.compare_musicxml`. Real pages only through `scripts/scan_look/realguard.py`. No new reader pass: every change below is in assembly, and the numbers come from the stored marks (`jobs/real_rhythm.sbatch`, results under `$SCORISTA_DATA/derived/real_rhythm/<step>/`).

## How the loss was attributed

`scripts/pipeline_check/real_attribution.py` takes every part-bar the comparison does not find exact and names the first cause in the chain, by comparing what the expected bar needs (noteheads, hollow heads, stems, beam levels and flags per stem, dots, rests, tuplets) with the predicted marks of the bar's cell and with what assembly read from them. The order of the tests is in the script's docstring. All non-exact part-bars were attributed (2,297 before, 1,881 after; more than the 150 asked for), and 40, sampled across causes in proportion to their counts, were checked by eye on crops (scan bar with the predicted marks drawn, expected and exported notes as text: `$HOME/scorista-logs/m2-real-rhythm/eye40/`, `index.json` names page, part, bar and cell).

By eye, the program's cause held for 31 of the 40. The nine others: two "articulation" bars print no articulation at all (the reference has one: reference); one "octave" bar is the cello in treble clef, which the reference reads an octave lower (the old cello convention: reference); three "tie" bars are ties from the previous page or into the next one (a page read alone cannot have them); one "extra beam" bar is a second beam stroke more than half a space off the first (geometry); one "extra beam" bar is a crescendo text read as beam ink (reader); one "rhythm" bar is grace notes whose flags the reader classed wrongly (reader).

## Causes, before and after (all non-exact part-bars of the 70 pages)

| First cause | Before | After | Owner |
|---|---|---|---|
| Stem not attached (scan notehead boxes reach past the ink) | 311 | 47 | assembly rule (fixed) |
| More beam levels or flags than the bar needs (pieces of one beam at slightly different heights, one flag read as two) | 310 | 75 | assembly rule (fixed); the rest geometry and reader |
| Flag or beam not attached (scan flag boxes reach left of the stem) | 172 | 2 | assembly rule (fixed) |
| Dot not attached (dots printed up to 1.5 spaces from the head) | 27 | 0 | assembly rule (fixed) |
| Two beams read as one stroke (merged on scans) | 68 | 220 | reader and geometry (it grows as stems now attach) |
| Articulation only | 319 | 358 | reader (classes) and reference |
| Tie only | 309 | 327 | stitcher rule, reader, page alone |
| Meter only (a page read alone has none printed) | 174 | 187 | artefact of the measurement |
| Pitch, clef or key | 152 | 149 | reader position, reference conventions, double glyphs |
| Notehead missed or extra | 155 | 155 | reader |
| Beam or flag missed | 73 | 120 | reader |
| Rest, stem missed, black or hollow head, dot missed | 73 | 72 | reader |
| Assembly rhythm, voices and onsets, extra dot | 62 | 74 | assembly and reader |
| Layout (bar or cell missing) | 20 | 19 | layout |
| Other | 56 | 62 | mixed |

## Fixes and their effect

Each rule is stated in staff spaces and justified by how notation is printed; each has a test on a small built case (`tests/assemble/test_assemble.py`, section "scan readings"). Real pages, notes F1 and exact part-bars after each group:

| Step | Both works | Haydn | Dvořák |
|---|---|---|---|
| Before (c9d2356) | 0.782, 4,042 of 6,336 (63.8%) | 0.728, 62.9% | 0.812, 64.3% |
| Stems reach further when nothing nearer; flags reach left of the stem | 0.825, 67.8% | 0.812, 71.3% | 0.832, 65.8% |
| Strokes within half a space are one beam level; one flag glyph per stem | 0.858, 69.4% | 0.826, 71.6% | 0.876, 68.2% |
| Glyphs found twice read once | 0.861, 69.9% | 0.828, 72.1% | 0.878, 68.7% |
| Dots up to 1.6 spaces; ties between adjacent equal notes | 0.863, 4,458 of 6,336 (70.4%) | 0.833, 1,687 of 2,316 (72.8%) | 0.879, 2,771 of 4,020 (68.9%) |

1. Stem reach. A stem stands at its notehead's edge; the reader's notehead boxes on scans do not hug the ink, so the stem's line lies up to half a space inside or outside the box. Heads first take a stem within 0.3 space of an edge, as before; heads left without one then take a stem that holds no head yet within 0.5 space. The second pass changes nothing on engraved pages (a single pass at 0.5 cost 127 rendered cells).
2. Flag reach. Flag boxes on scans start up to 0.5 space left of the stem line; a flag now attaches within 0.65 space.
3. Beam levels. Beam levels lie 0.75 to 0.83 spaces apart, centre to centre; strokes at one stem less than 0.5 space apart are one level (pieces of a beam meeting at the stem, or one beam found twice, at slightly different heights from the slope fit). Grace beams lie closer (the notes are engraved at about 70% size), so their gap is scaled.
4. One flag per stem. A stem carries one flag glyph (eighth, sixteenth, ...); two flags found on one stem count once, the larger, and are flagged.
5. Glyphs found twice. Two marks of one glyph family (accidentals, rests, clefs, digits, dots, articulations, tuplet numbers, flags) whose boxes cover each other are one glyph; the higher score stands and differing classes are flagged. This also removed spurious key changes: a sharp and a natural read for one accidental before the first note had made the cello's key signature unreadable (Dvořák p010, "key 0" then "key -3"); key differences fell from 34 to 28.
6. Dots. Older editions print dots up to 1.5 spaces from the head; a dot now attaches up to 1.6 spaces right of its head (the nearest head to its left is still taken).
7. Ties. A curve that joins two adjacent notes at one staff position and ends within a space of both heads' centres, neither note marked staccato or tenuto (portato), is a tie, whatever its ends look like (on scans the reader's box makes a tie run from above one head to above the next). On rendered pages this read 7 more cells right. On the real pages it changes nothing yet: the stitcher decides tie or slur again from the curve and the noteheads with its own thresholds (`scorista.stitch.build._is_tie`) and overrides assembly; its flags show many "near the line between tie and slur, taken as a slur" on these pages.

Tried and dropped: counting beam levels from the thickness of a stroke (merged beams); the stored thicknesses are not reliable enough (F1 fell to 0.646), and splitting a beam box into one stroke per beam line on the pixels (`scorista.pipeline.marks`) lowered F1 to 0.837. Both are left to the reader and its geometry.

## Rendered pages (must not fall)

| | Before | After |
|---|---|---|
| Truth marks, 595 render_validation pages, cells exact | 46,664 of 47,196 (98.87%); single-voice 99.03% | 46,696 (98.94%); single-voice 99.10% |
| Predicted marks, 40 rendered validation pages (pixel geometry), cells exact | 3,060 of 3,168 (96.59%) | 3,062 (96.65%) |

## What is left, and whose it is

- Reader: beams merged on scans and given one box for primary and secondary beams (220 part-bars after the fixes); missed beams and flags (120); missed and extra noteheads (155); rests (26), stems (25), black for hollow heads (15), dots (6); articulation classes (most of 358); text read as beam ink. For the next reader run: train on scan-like merged beams with one box per beam line, and on scan flags and rests.
- Stitcher: its tie rule overrides assembly's ties (part of 327 tie bars); ties across a page break cannot be read from one page.
- Reference and measurement: the meter of a page read alone (187), articulations the print does not show, the cello's treble clef read an octave lower.
- Assembly: rhythm and voice choices on the remaining bars (74), stems far from any head (47).
