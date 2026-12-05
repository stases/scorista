**Verdict: keep the run, but fix for the next run.** No label error found. 213 noteheads checked, 213 agree with their class name.

Date: 2026-12-05. Images: `sheets-v2/` (27 sheets, all opened). My enlargements: `inspection/reader-v2/` under the logs folder (34 crops). Real crops opened: 10 of `failures/invent/real/`, 2 of `failures/visual/`; all 28 of `invent/real/` measured for line thickness.

Marks used below: **[seen: file]**, **[counted: n]**, **[measured]**, **[judgement]**.

## Findings

| # | Finding | Kind | How often | Example image |
|---|---|---|---|---|
| 1 | Notehead class name matches the ink position | label, correct | 213 of 213 [counted] | `dense_00.png`, `dense_01.png` |
| 2 | Wrong class name on any other symbol | label, none found | 0 of about 200 labels read [counted, approximate] | `train_01.png`, `train_02.png` |
| 3 | Box on empty paper, or neighbour-staff mark as target | label, none found | 0 in 48 strips [seen]; `labels.json` gives 0 targets without dark pixels | all `train_*.png` |
| 4 | Repeat dots have no box and are background. **Old issue** (number 2 of 2026-12-04); the reader has no class for them | fix next run | 2 of 2 repeat barlines seen [counted] | `train_01.png` strip 2 (slot 22); `train_09.png` strip 4 (slot 35), right end |
| 5 | Ignore regions are not enlarged by the ink growth; target boxes are. Neighbour ink sticks out of its ignore region | fix next run | every inked strip with neighbours; confirmed in `strips_v2.py` (only targets get `grow`) | `ignored_00.png` strip 1 (slot 0), bottom; `ignored_02.png` strip 4 (slot 11) |
| 6 | `engraved_inked_full` strips clearly heavier than any real crop | realism, may tune | 3 of 12 in the train sheets, 1 more borderline, 1 more in the dense sheets [counted, judgement] | `train_04.png` strip 2 (slot 11); `train_03.png` strips 1 and 4 (slots 0, 6); `dense_05.png` |
| 7 | In those heavy strips some targets are not recognisable as their class | realism, may tune | 4 of 12 `engraved_inked_full` strips hold at least one [counted] | `train_04_s1_x0-500_y120-300_x3.png` (clef, flat, sharp, dot) |
| 8 | Boxes in the inked versions are loose: about 4 to 7 px of air per side | may tune | all inked strips [measured on sheets] | `dense_06.png`; `train_06_s3_x320-640_y150-300_x4.png` |
| 9 | `engraved_inked_low` turns round noteheads into squares | realism, may tune | 4 of 12 strips [counted] | `train_06.png` strips 1, 3, 4 (slots 3, 12, 15) |
| 10 | `scan_low` has two looks; the black-and-white one has staircase staff lines | realism, may tune | 2 of 12 strips [counted] | `train_09.png` strips 1 and 4 (slots 4, 35) |
| 11 | No strip shows skew. Staff lines are level in every strip | note | 12 of 12 strips measured: tilt at most 0.12 degrees, bow at most 4 px [measured] | `train_03.png` strip 4 has the largest bow |
| 12 | Text, loudness letters, barlines, bar numbers, round brackets have no box | by design | every strip that has them [seen] | `train_03.png` strip 4 ("arco", "cresc.") |

## Music terms (each once)

- Staff space: distance between two neighbouring staff lines; 20 px in a strip.
- Staff position: 0 is the middle line, +1 per line or space upwards.
- Ledger line: short extra line for a note above or below the staff.
- Stem: the vertical line on a note. Beam: thick bar joining several stems.
- Flag: the curl on a single short note. Rest: a sign for silence.
- Accidental: sharp, flat or natural sign before a note.
- Clef: the sign at the staff start that fixes the pitch.
- Slur, tie: curved lines joining notes. Hairpin: long wedge for louder or softer.
- Staccato: a dot above or below a note. Augmentation dot: a dot right of a note.
- Repeat dots: two dots next to a thick barline.
- Chord: several noteheads on one stem.

## 1. Notehead positions

Method. I located the five staff lines at the notehead's x. I read the position of the ink and of the box centre. I compared with the label. [counted: 213]

| Version | Checked | Agree | Where |
|---|---|---|---|
| clean | 29 | 29 | `dense_03`, `dense_09`, `train_00` strip 2 |
| `engraved_inked_full` | 105 | 105 | `dense_00`, `02`, `04`, `05`, `06`, `07`, `08`, `10`; `train_03` strips 1 and 4; `train_04` strip 2; `train_05` strip 4 |
| `engraved_inked_low` | 33 | 33 | `train_06` strips 3 and 4; `train_08` strip 1 |
| `scan_low` | 46 | 46 | `dense_01`, `dense_11`; `train_09` strips 1 and 4; `train_10` strip 4; `train_11` strip 2 |

- On ledger lines (position +6 or higher, -6 or lower): 67 of the 213. All agree. Range seen: -9 to +10. [counted]
- The version of each dense sheet is my reading of its look; the captions are cut off. [judgement]
- Disagreements: none.
- One label I could not read: the leftmost notehead of `train_11.png` strip 2. The staccato label covers it. The ink sits on the first ledger line (+6). A pixel match of the visible label pixels favours "b6" over "b5" (2 against 4 mismatched pixels). Not counted. [measured, weak]
- `labels.json` reports 0 wrong positions on 5,572 noteheads. That test compares box centre with staff lines, not ink with box. My check covers the ink. Both agree.

Warp and skew. The task asked for 30 noteheads in strips with visible warp or skew. Such strips do not exist in this sample. [measured: 12 strips] The staff is level in every strip: lines at rows 168 to 248, tilt at most 0.12 degrees, bow at most 4 px (0.2 staff spaces). I checked 34 noteheads in the four most bowed strips (slots 0, 6, 11, 32). All agree. What looks like skew in `train_09.png` strip 4 is staircase pixels, not a tilted staff.

## 2. Boxes

- On their symbols: yes, in all 48 train strips and 12 dense crops. [seen]
- Size. Notehead box height: 21 px clean, 21 to 22 px `scan_low`, 27 to 33 px `engraved_inked_low`, 29 to 35 px `engraved_inked_full`. The clean notehead is 20 px. [measured on `dense_09`, `dense_01`, `dense_07`, `dense_00`, `train_04` strip 2]
- The growth is one number per strip, applied to every side of every box. Where ink grew less, the box has air. Stem boxes are 14 to 18 px wide around a stem of 5 to 8 px. [seen: `dense_04.png`]
- Covering a neighbour: no box swallows a whole neighbour symbol. In a chord, the two notehead boxes overlap by about 40 percent of their height. [seen: `train_06_s3_x320-640_y150-300_x4.png`]
- Symbols without a box, per class. Noteheads, stems, beams, flags, rests, accidentals, clefs, key signature, time signature, augmentation dots, staccato, slurs and ties, ledger lines, accent, tenuto, fermata, up-bow, hairpin, tuplet number, dashed extender line: none missing in the strips I read. [seen]
- Without a box by design: repeat dots (finding 4), text, loudness letters, barlines, bar numbers, round brackets, the system brace. [seen]
- Boxes on nothing: none. One augmentation dot is fused into a staff line and not visible as a dot. [seen: `train_04_s1_x0-500_y120-300_x3.png`, box "dot" at the left]

## 3. Class names

No wrong class found. [counted: about 200 labels, approximate]

- Rests: quarter, eighth, sixteenth (two hooks), half (sits on a line), whole (hangs from a line) all named right. [seen: `train_00.png`, `train_01.png`, `train_03.png`, `train_11.png`]
- Clefs: treble as `clef.g`, bass as `clef.f`, alto as `clef.c`. [seen: `train_01.png`, `train_05.png`]
- Sharps, flats, naturals named right wherever the glyph is readable. [seen: `train_00.png` to `train_02.png`, `train_10.png`]
- Notehead type: open heads carry "h" or "w", filled heads "b". [seen: `train_00.png` strips 1 and 3]
- Not checkable: accidentals and flags in the heaviest and most blurred strips (slots 0, 6, 11, 45). The ink is a blob. [seen]

## 4. Ignore regions

- Cover the neighbour staff's marks: yes, in all 12 strips. [seen: `ignored_00` to `ignored_02`]
- Not enlarged by the ink growth (finding 5). Neighbour ink sticks out by a few px. Harm depends on how the loss treats a prediction that overlaps an ignore region. [seen; harm is judgement]
- Wrongly covering marks of this staff: none. Own marks in red are only marks cut by the strip edge: 5 seen in 12 strips (3 curves, 1 hairpin, 1 dashed extender line). [counted] `labels.json`: 511 own marks ignored as partial against 20,171 targets, about 2.5 percent.
- Neighbour marks as targets: none in 48 train strips and 12 ignore strips. [seen]

## 5. Symbols cut by the left or right edge

- Mostly visible: a target, with the box clipped at the edge. [seen: `train_01_s0_x0-160_y130-260_x5.png`, `train_07_s2_x0-140_y140-270_x5.png`, `train_07_s1_x1180-1280_y140-290_x6.png`]
- Mostly hidden: no box. One notehead at the left edge of `train_09.png` strip 4 has no box while its stem has one. That strip is not in the ignore sheets, so I could not see its ignore region. [seen; region not verified]
- Curves and hairpins that run past the edge are ignore regions. [seen: `ignored_00.png` strip 4, `ignored_01.png` strips 3 and 4]

## 6. Realism against the real crops

Staff-line thickness, in staff spaces, on columns that hold only the five lines, all at 20 px per space. [measured]

| Source | Mean per image | Share of line cuts of 0.35 or more |
|---|---|---|
| Real crops (23 with a staff) | 0.19 to 0.30 | 1 to 22 percent |
| `engraved_inked_full` (12 strips) | 0.21 to 0.29 | 0 to 43 percent; above 22 percent in 3 strips (slots 1, 10, 11) |
| `engraved_inked_low` (12 strips) | 0.21 to 0.32 | 1 to 47 percent; above 22 percent in 5 strips |
| `scan_low` (12 strips) | 0.20 to 0.27 | 0 to 17 percent |
| clean | 0.20 | 0 |

Per version:

- **`engraved_inked_full`: like the real scans on average, stronger in the tail.** [judgement]
  - Staff lines: like. The 0.33 rule holds for the median (0.25 to 0.30 in all 12 strips). [measured]
  - Fused beams: like the real Haydn crops (`H01b_dense_8ths_staccato.png`, `H008_beams_x1300_y3020.png`). [seen]
  - Filled clefs: stronger. Real clefs keep open loops (`H01a_system_start.png`, `D003_start_x220_y1250.png`). The clefs of slots 6, 11 and 24 are solid blocks. [seen]
  - Noteheads: stronger in the heavy strips. Real heads stay round. In slot 0 they are bitten and stretched. [seen: `train_03_s0_x40-260_y150-260_x6.png`]
  - Stems and joints: stronger. Every stem and staff-line crossing swells into a bead. Real stems stay thin. Old issue (thin strokes too fat), now smaller. [seen: `dense_04.png` against `H24a_middle.png`]
  - Pale regions: like (`train_03.png` strip 3, `train_04.png` strip 4 against `D41a_pale_region.png`). [seen]
  - Edge roughness: like. Breaks and joint blobs are now present; this was missing on 2026-12-04. [seen]
  - Clearly heavier than any real crop: **3 of 12** (slots 0, 6, 11). Borderline: slot 24. A fifth, from another strip: `dense_05.png`. [counted, judgement] The redraw rule lets them pass. Their median line is within bound. The weight comes from joint fill, filled glyphs and the neighbour staves (solid bands in slot 11). `labels.json`: 89 of 323 strips drawn again, 2 still above the bound.
- **`engraved_inked_low`: like to stronger.** Tone and blur match the two real low-resolution crops. Line weight is higher in 5 of 12 strips. Noteheads become squares in slots 3, 9, 12, 15; the real low crops keep round heads. Worst: `train_06.png` strip 4 (slot 15), `train_08.png` strip 1 (slot 30). [seen, measured]
- **`scan_low`: weaker.** Thin lines, clean modern print, soft blur. It does not look like the real scans. Old finding. The two black-and-white strips (slots 4, 35) have staircase lines and a broken hairpin, which no real crop shows. [seen]
- **clean: weaker, by design.**

## Label errors (must fix)

None found.

## For the next run (may fix or tune)

1. Give repeat dots a class or an ignore region. Old issue.
2. Enlarge ignore regions by the same ink growth as the target boxes.
3. Bound the heavy tail of `engraved_inked_full` with a second test: share of thick line cuts, or dark-pixel share of the strip. The median test misses slots 0, 6, 11.
4. Consider a per-class or measured growth for boxes instead of one number per strip.
5. Keep noteheads round in `engraved_inked_low`. Drop or repair the staircase look in `scan_low`.

## What I could not judge

- The damage version of the 12 dense crops (captions cut off).
- Whether real strips at inference are as level as the training strips. If real cuts keep more tilt or bow, training never shows it.
- Class names of accidentals, flags and one dot in the heaviest strips. The ink is unreadable.
- The ignore region of the cut notehead in `train_09.png` strip 4.
- How the loss treats predictions next to an ignore region. This sets the harm of finding 5.
- One notehead label hidden under a staccato label (`train_11.png` strip 2, left edge).
- Only 48 of 600 strips are drawn. Rare cases (grace notes, clef changes, tremolo, two voices) do not appear in them.
