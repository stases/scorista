# Visual inspection of symbol labels, scan damage and cut model inputs

Date: 2026-12-04. Method: every image opened and looked at, with zoomed crops where the page was too small to read.

## Verdicts

- **A (symbol labels on real quartet pages): correct, with listed problems.** 140 noteheads checked, 140 correct.
- **B (scan look): correct with listed problems.** Boxes still fit. The new "engraved" damage is much closer to a real scan than the old one, but thin strokes come out too fat.
- **C (cut model inputs): correct, with two design points to confirm.** No wrong colour found, no unlabelled symbol ink found.

Overall: the labels are fit to train a symbol detector on. Fix the three items in "What I would fix first" before a large run.

## Folders and scope

- Set A: `~/scorista-logs/m1-stage-writer/look/` (37 images, all opened).
- Set B: `~/scorista-logs/m1-scan-look/` (6 images, all opened) and `~/scorista-logs/m1-damage/` (5 images, all opened).
- Set C: `~/scorista-logs/m1-cutter/` (9 images, all opened) and `~/scorista-logs/m1-cutter/review/` (10 top-level images, all opened).

Every statement below is marked **[seen: file]** or **[inference]**.

## What I could not open or judge

- No image failed to open.
- Not opened: the sub-folders `found/` and `realism/` of set B, and about 1,570 images under `review/work/` of set C. They were not in the task.
- Notehead type (filled, open, whole) cannot be judged in set A. All notehead boxes are the same red and carry only the position number. [seen: all set A images]
- Many class names are drawn on top of the position numbers (for example "staccato" over the number). About a third of the numbers on dense pages are unreadable. I counted only readable ones. [seen: `clefchange-crop.png`, `damaged-scan_low-crop.png`]
- The full pages are 1240 px wide. Small details were judged only where I zoomed. I zoomed 2 to 6 regions per page, not every bar.
- There is no clean copy of each page without the overlay. Where the overlay is opaque (beams), I cannot separate ink from label. One apparent wedge-shaped beam in `octave-crop2.png` turned out to be a normal thin beam enlarged from a low-resolution page. [seen: pixel check on `octave-sq7483523-p0020.png`]
- The two large `scan_full` images of `m1-damage` were viewed in the top third only. The rest of that page is empty paper. [seen]

## Music terms used (each defined once)

- Staff: the five horizontal lines. Staff space: the distance between two neighbouring lines.
- Staff position: 0 is the middle line, +1 per line or space upwards.
- Ledger line: a short extra line for a note above or below the staff.
- Stem: the vertical line on a note. Beam: the thick bar joining several stems. Beam hook: a short stub of a second beam on one note.
- Flag: the curl on a single short note. Rest: a symbol for silence.
- Accidental: sharp, flat or natural sign before a note. Key signature: the accidentals at the start of each staff.
- Slur and tie: curved lines joining notes. Hairpin: the long wedge for louder or softer.
- Staccato: a dot above or below a note. Accent: a small ">" mark.
- Clef: the sign at the start of a staff that fixes pitch. Grace note: a small ornamental note.
- Tuplet: a group played in an irregular division, marked with a number and sometimes a bracket.
- Tremolo: slashes through a stem meaning fast repetition. Trill: "tr" with a wavy line.
- Volta: a bracket with "1" or "2" over a first or second ending. Repeat dots: two dots next to a thick barline.
- Chord: several noteheads on one stem. Dynamic: a loudness letter such as p or f.
- Bar: the space between two barlines. Cell: one staff in one bar. System: the staves that play together, joined at the left.

## Set A: symbol labels

### Notehead count

140 checked, 140 correct. I counted lines and spaces from the middle line myself.

| Image | Checked | Correct | Kind |
|---|---|---|---|
| `tuplet-crop.png` | 12 | 12 | 6 chords, lower notes on ledger lines (-8) |
| `grace-crop.png` | 4 | 4 | one grace note |
| `voice2-crop.png` | 10 | 10 | two voices, 2 chords, one ledger note (+6) |
| `tremolo-crop.png` | 9 | 9 | all on ledger lines, +6 to +13 |
| `clefchange-crop.png` | 3 | 3 | after a clef change (others unreadable) |
| `octave-crop1.png` | 4 | 4 | chords, -4 and -8 |
| `octave-crop2.png` | 11 | 11 | includes +12 and +7 |
| `octave-crop3.png` | 5 | 5 | |
| `volta-crop.png` | 11 | 11 | includes +14 (five ledger lines), -6, -7 |
| `wiggle-crop.png` | 8 | 8 | two grace notes |
| `gracebeam-crop.png` | 2 | 2 | |
| `barlinemark-crop.png` | 5 | 5 | |
| `posdiff-crop.png` | 4 | 4 | two after a clef change |
| `dev-z.png` | 4 | 4 | ledger notes -6, -7 |
| `dev-sq10527526-p3-crop.png` | 18 | 18 | 15 on ledger lines, +5 to +12 |
| `halffilled-crop.png` | 3 | 3 | chord -1, -5, -9 |
| `damaged-scan_full-crop.png` | 9 | 9 | page slightly rotated |
| `damaged-scan_full-sq8556926-p0002.png` (zoom) | 8 | 8 | includes -8 to -4 |
| `dmg-trio-full2-crop.png` | 3 | 3 | page clearly rotated |
| `dmg-trio-full2.png` (zooms) | 7 | 7 | rotated; 2 in a chord, 2 after a clef change |

### Per image

| Image | What I checked | Result | Problems |
|---|---|---|---|
| `tuplet-crop.png` | positions, stems, beams, bracket, number, rests, flats, dots | correct | none. Rest named "16th" has two hooks, which is right. |
| `tuplet-sq24883141-p0003.png` | whole page, zoom on rests and chords | correct | none seen |
| `grace-crop.png` | grace note, flags, slur, dot | correct | none |
| `grace-sq25717423-p0017.png` | whole page; "half" and "whole" rests | correct | none. Half rest sits on the middle line, whole rest hangs from the line above: both named right. |
| `voice2-crop.png` | two voices on one staff, stems up and down, slurs, tie | correct | none. Each voice has its own stem and flag. |
| `voice2-sq24838828-p0001.png` | whole page, text boxes, zoom on one bar | correct | none seen |
| `tremolo-crop.png` | ledger notes, tremolo slashes, accidentals | correct | slash boxes carry only a count ("1"), no class word |
| `tremolo-sq11738245-p0006.png` | whole page; long grey ticked lines between staves | correct | the grey lines are boxed and named "dashes" |
| `clefchange-crop.png` | clef change, notes after it, beam hook, accents, slurs | correct | numbers hidden by class names |
| `clefchange-sq10406164-p0045.png` | whole page, tempo text | correct | the note glyph in the tempo text "Presto( = 80)" is missing from the rendering. Harmless. |
| `octave-crop1.png` | chords below the staff, ties across barlines | correct | none. Red bars mark a tie that continues from the previous line. |
| `octave-crop2.png` | octave line ("8" plus dashed line), beam hook, slurs | correct | none. Positions are as drawn, not shifted by the octave line. Sensible. |
| `octave-crop3.png` | beams, key signature, clef | correct | none. Full beam and shorter second beam are two separate strokes. |
| `octave-sq7483523-p0020.png` | whole page, three zooms | correct | none seen |
| `volta-crop.png` | volta brackets, repeat barlines, beam hooks, rests | correct with problems | repeat dots have no box (problem 2). Volta bracket and tuplet bracket both show the word "bracket" (problem 7). |
| `volta-sq10527526-p0036.png` | whole page | correct | same as crop |
| `wiggle-crop.png` | trill line, grace notes with three beams | correct | none. Three "gracebeam" strokes. |
| `wiggle-sq7353137-p0002.png` | whole page | correct | none seen |
| `gracebeam-crop.png` | grace beams, trill, key change | correct with problem | a double flat above the trill sign is named "doubleflat.small" with staff position 11. It is not on the staff. Minor. |
| `gracebeam-full.png`, `gracebeam-sq27306670-p0017.png` | whole page, zoom on tuplets and dense beams | correct | none. Tuplet "3" without bracket is labelled. Three short extra beams are separate strokes. |
| `beamhook-sq34038344-p0003.png` | whole page | correct at page scale | not zoomed; beam hooks judged on other images |
| `barlinemark-crop.png` | repeat start inside a bar, time signature, text | correct with problem | end-repeat dots left of the thick line have no box; start-repeat dots are inside the "repeatstart" box (problem 2) |
| `barlinemark-sq15230467-p0013.png` | whole page | correct | same |
| `barlinemark-full.png` | whole page | correct with problem | solid black band across the bottom, about 6% of the height (problem 4) |
| `harmonic-tremolo-sq8482283-p0053.png` | paired-chord tremolo, fingering numbers, 5/8 time | correct with problem | thin black strip along the bottom edge (problem 4). Fingerings "4" and "0" are named "other". |
| `halffilled-crop.png` | chord with open and filled heads on one stem, tremolo "3" | correct | one stem, four boxes. Sensible. Head type not shown, so not judged. |
| `posdiff-crop.png` | see below | correct as drawn | see below |
| `dev-sq10527526-p3-crop.png`, `dev-sq10527526-p3.png`, `dev-z.png` | ledger notes, slurs, cells | correct | none |
| `damaged-scan_full-crop.png`, `damaged-scan_full-sq8556926-p0002.png` | labels after scan damage | correct | none. Stems, beams and boxes follow the ink. |
| `damaged-scan_low-crop.png`, `damaged-scan_low-sq8556926-p0002.png` | labels at low resolution | correct, hard to read | staff space is only about 7 px. Small symbols (8th rest, natural) are grey smudges of a few pixels. |
| `dmg-trio-full2-crop.png`, `dmg-trio-full2.png` | labels after rotation and bend | correct with problem | barline label is a straight vertical line; the ink barline slants away from it (problem 3) |

### The `posdiff` image

Seen: four noteheads, labelled 0, -2, -1 and +1. A small C clef sits between the second and third. All four numbers match the ink when I count from the middle line. The image does not mark which notehead is the disputed one. My guess is the note right after the clef change, labelled -1. It sits in the space just below the middle line, so -1 is right. [seen: `posdiff-crop.png`] The drawn value comes from where the ink is, and that reading looks right. A reading that derives the position from pitch and the wrong clef would be the wrong one. [inference]

### Other checks, all images

- Exactly one box per notehead: yes wherever I zoomed. [seen]
- Stems: attach to the right noteheads, also in chords and in two-voice bars. [seen: `voice2-crop.png`, `tuplet-crop.png`, `halffilled-crop.png`]
- Beams: each stroke spans the notes it connects. Second and third beams are their own shorter strokes. Hooks are separate. [seen: `octave-crop3.png`, `volta-crop.png`, `gracebeam-sq27306670-p0017.png`]
- Curves: follow the ink and end at the right notes in every case I traced, about 30. [seen: `voice2-crop.png`, `dev-sq10527526-p3-crop.png`, `octave-crop2.png`]
- Names: accidentals, dots, staccato, accent, rests (16th, 8th, quarter, half, whole), flags and tuplet marks are named correctly wherever readable. [seen]
- Labels on empty paper: none found. [seen]
- Ink without label: only the items in problems 2 and 4. I also ran a pixel search for dark blobs with no coloured label nearby on every full page and looked at each hit. [seen]

## Set B: scan look

Each image has three panels: left real scan, middle rendered page with the new damage, right the same with boxes.

| Image | What I checked | Result | Problems |
|---|---|---|---|
| `full_beams.png` | look, boxes, readability | similar in weight; not the same texture | stems and slur thicker than real; a staccato dot fuses with its notehead; a natural sign is nearly a blob |
| `full_slurs.png` | look, boxes, readability | similar staff lines; curves clearly too fat | ties are thick sausages, real ones are hairlines; noteheads fuse with ledger lines and ties |
| `full_start.png` | look, boxes, readability | closest match of the three | holes of the flats in the key signature are closed |
| `low_beams.png`, `low_slurs.png`, `low_start.png` | same, at low resolution in grey | close in tone and weight | same thin-stroke problem, less visible at this size |
| `stress-clean-boxes.png` | boxes on the clean test page | correct | none |
| `stress-scan_low-seed0-boxes.png` | boxes after rotation | boxes follow | left end of the system is cut by the page edge (problem 6) |
| `stress-scan_low-seed20-boxes.png` | boxes, look | boxes follow | does not look like the real scans |
| `stress-scan_full-seed0-boxes.png` | boxes after rotation and bend | boxes follow | left end of the system cut by the page edge |
| `stress-scan_full-seed20-boxes.png` | boxes, look | boxes follow | does not look like the real scans |

### Does the middle panel look like the left one?

Partly. Overall darkness, staff-line thickness and beam thickness are close. [seen: all six] These differences remain:

1. **Thin strokes are too fat.** In the real scan, staff lines are thick but slurs, ties, hairpins and stems stay thin. The damage thickens everything by about the same amount. Stems look roughly twice as thick as the real ones in `full_slurs.png` (my estimate from the picture). Ties and slurs are the most obvious. [seen: `full_slurs.png`, `full_beams.png`]
2. **Edge roughness has the wrong character.** Real edges have spurs, notches, and bridges where a line meets other ink. The rendered edges have an even, fine wobble everywhere. [seen: `full_beams.png`, `full_start.png`]
3. **No breaks and no blobs at junctions.** Real staff lines break or thin out in places and swell where they cross stems and barlines. Rendered lines are continuous and uniform. [seen: `full_beams.png` left versus middle]
4. **Line thickness does not vary along a line.** Real lines change thickness over a few centimetres. Rendered lines keep one thickness. [seen: `full_start.png`]
5. **Small holes close.** Flats lose their inner hole. The real flats keep a small one. [seen: `full_start.png`]
6. **Glyph shapes.** Real noteheads are rounder and stand clear of the lines. Rendered noteheads in a space fill it and fuse with ledger lines and ties. The treble clef and time digits are a modern font. [seen: `full_slurs.png`, `full_start.png`]
7. **Text style.** Rendered "cresc." and "p" are a heavy modern italic. No real text is visible in these crops to compare against. [seen: `full_beams.png`]
8. **Spacing and density.** The rendered bars are wider and emptier than the real ones in these crops. [seen: `full_beams.png`, `full_slurs.png`]
9. **Specks and stray hairlines.** The real scan has thin stray strokes between staves. The rendered page has none in these crops. [seen: `full_beams.png`, `full_slurs.png`]

### Boxes after thickening

The boxes still enclose their symbols. They are not noticeably loose. Key-signature flats have somewhat wide boxes. In a few places the thickened ink reaches the box edge. I could not confirm ink outside a box. [seen: right panels of all six]

### Anything unreadable to a person?

Nothing fully unreadable. Three cases are close to the limit:

- A natural sign reduced to a blob with two stubs. [seen: `full_beams.png`, middle panel, lower left, before the second note]
- Noteheads on the bottom line fused with tie and staff line into a wedge. [seen: `full_slurs.png`, middle panel, bottom row]
- A staccato dot merged into the top of its notehead. [seen: `full_beams.png`, middle panel, right]

A person reads these from context. A detector trained on boxes gets a distorted shape for the class. [inference]

### The older, basic damage (`m1-damage`)

Boxes follow the symbols after rotation and bend in all four damaged images. [seen] The look is a clean modern print with thin grey lines, even specks and a soft paper shade. It resembles a light photocopy of a new edition. It does not resemble the heavy engraved scans in set B. [seen: `stress-scan_low-seed20-boxes.png`, `stress-scan_full-seed20-boxes.png`]

## Set C: cut model inputs

Blue is target, orange is ignore.

| Image | What I checked | Result | Problems |
|---|---|---|---|
| `sy1-st1-cell-c1-2x.png` | colours, staff height | correct | dynamic "p" of this staff is orange (design point 1) |
| `sy1-st1-cell_margin-c1-2x.png` | same, plus margin | correct | same |
| `sy1-st1-cell-c2-2x.png`, `sy1-st1-cell_margin-c2-2x.png` | chord, rest, neighbour stems | correct | none |
| `sy1-st1-cell-c3-2x.png`, `sy1-st1-cell_margin-c3-2x.png` | dot, slur, tie | correct | none. Curves end inside the bar here, so blue is right. |
| `sy1-st1-window-c1-c2-2x.png` | two-bar window | correct | barline at 59% of the width |
| `sy1-st1-window-c2-c3-2x.png` | two-bar window | correct | barline at 51% of the width |
| `sy1-st1-strip-c1-c2-c3-2x.png` | whole staff | correct | none |
| `trio-st2-cell.png`, `trio-st2-cell_margin.png`, `trio-st2-window.png`, `trio-st2-strip.png` | middle staff as target, staves above and below | correct | none |
| `trio-st5-cell.png`, `trio-st5-cell_margin.png`, `trio-st5-window.png`, `trio-st5-strip.png` | second system, final barline | correct | none |
| `skewed-st1-strip.png`, `skewed-st1-window.png` | bent page | correct | staff lines drift from the dashed guide lines (design point 2) |

Answers to the questions:

- Every symbol of the staff a target? Yes, except dynamics. Clef, key signature, time digits, noteheads, stems, beams, ledger lines, rests, accidentals, dots and curves are blue. [seen: all]
- Anything of the staff wrongly orange? Only the dynamic, if dynamics are meant to be detected. [seen: `sy1-st1-cell-c1-2x.png`, below the first note]
- Any neighbour symbol wrongly blue? No. Stems of the lower staff that reach up towards the target staff are orange. A fermata and a note with ledger line that sit between two staves are orange. [seen: `trio-st5-window.png`]
- Ink with neither colour? Only the staff lines themselves, of the target staff and of the neighbours. Thin neighbour stems look black at page scale but have an orange outline at pixel level. [seen: pixel check on `trio-st2-strip.png`, `trio-st5-window.png`, `trio-st5-cell_margin.png`]
- Symbols cut by the edge: orange. A notehead of the next bar inside the margin is orange. [seen: `trio-st5-cell_margin.png`, right edge]
- Staff lines at the same height in every cut? Yes on straight pages: lines at 320 to 480 px of 800 in all nine images of the first folder. [seen] On the bent page they drift (design point 2).
- Is a two-bar window sensible? Yes. It holds two complete bars. The barline is near the middle when the bars are similar in width (51%). It moves to 59% when the first bar carries clef and time signature. [seen]

Design points to confirm:

1. Dynamics are ignore regions. If the detector should find dynamics, this is wrong; if dynamics count as text, it is right. [seen; intent unknown]
2. On the bent page the cut is straightened by one rotation, not un-bent. At the ends of a strip the ink lines sit about a quarter of a staff space off the guide lines. [seen: `skewed-st1-strip.png`, right end of the top panel] That is half a staff position. It can matter if position is read from height in the cut. [inference]

## Problems ranked by harm to training

1. **Thin strokes too fat in the new damage. Systematic.** Slurs, ties, hairpins and stems are thickened as much as staff lines, and small holes close. The detector learns curve and accidental shapes that real scans do not have. See `full_slurs.png`, middle panel, every tie; `full_start.png`, middle panel, the three flats after the clef. This is the largest gap between training and real pages. [seen; harm is inference]
2. **Repeat dots at an end-repeat barline have no label. Systematic.** They would be trained as background. They look like staccato and augmentation dots, so this teaches the model to drop real dots near barlines. See `barlinemark-crop.png`, the two dots left of the thick line after "Fine"; `volta-crop.png`, the dots at the right end of the first-ending bar. Start-repeat dots are covered by the "repeatstart" box. [seen; harm is inference]
3. **Barline label does not follow a slanted barline. Systematic on rotated pages, as drawn.** The label is a straight vertical line from the top of the system. The ink leans away and is about 12 px off at the bottom staff. See `dmg-trio-full2.png`, every barline, clearest between bar 2 and 3 in the lowest staff. It may be only the debug drawing: in set C the barline ignore boxes do follow the ink on the bent page (`skewed-st1-strip.png`). Needs a check in the data. [seen; cause unknown]
4. **Black band at the bottom of the page. Seen on two pages.** `barlinemark-full.png` has a solid black band, about 6% of the height. `harmonic-tremolo-sq8482283-p0053.png` has a thin strip. If the band is in the training image, it is a large unlabelled dark area. If it is only padding in the debug picture, ignore it. [seen; origin unknown]
5. **Symbols near the reading limit. Occasional.** See "Anything unreadable" above for the three places in `full_beams.png` and `full_slurs.png`. At low resolution, 8th rests and naturals are a few grey pixels (`damaged-scan_low-crop.png`, lower left). Boxes there are correct but the content is weak. [seen]
6. **Old damage moves the system partly off the page. Seen on two of four.** The brace at the left is gone and the clef touches the edge. See `stress-scan_low-seed0-boxes.png` and `stress-scan_full-seed0-boxes.png`, left edge. Symbols cut this way should be dropped or ignored. I could not see how they are labelled. [seen; harm is inference]
7. **Class naming. Systematic, small.** "bracket" is drawn for both tuplet bracket and volta bracket (`tuplet-crop.png`, `volta-crop.png`); colours differ, so they may be separate classes. A double flat above a trill gets staff position 11 (`gracebeam-crop.png`). Fingerings are "other", bar-count numbers are "direction" (`harmonic-tremolo-sq8482283-p0053.png`, `octave-crop1.png`). None is wrong for a detector. [seen]
8. **Debug drawing hides its own numbers. Systematic, review only.** Class names cover position numbers, and notehead type is not shown. This limits what a reviewer can verify. No effect on training. [seen]

One-off or cosmetic: the missing note glyph in the tempo text (`clefchange-sq10406164-p0045.png`, top left).

## What I would fix first

1. Make the engraved damage treat thin strokes differently from staff lines. Keep slurs, ties, hairpins and stems thin, and keep the holes in flats. Add occasional breaks and junction blobs to staff lines.
2. Label the end-repeat dots, in the same way as the start-repeat dots.
3. Check in the label data whether barline geometry follows rotation, and whether the black bottom band exists in the training images.

Then, for review only: draw notehead type, and move class names off the position numbers.
