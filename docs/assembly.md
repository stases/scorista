# Assembly: the marks of a cell read as notes and rests

`scorista.assemble.assemble_page(layout, symbols)` turns the marks of a page (symbols.json) into its events.json: per cell, the notes and rests with onsets, durations and voices, chords, the signs printed in the cell (clef, key, time) and the ties and slurs that start in it. `scorista.checks.flags(layout, symbols, events)` lists, per cell, what is doubtful and why. Both are rules, written and measured on rendered ground truth (milestone M2 of `PLAN.md`, the assembly task of `docs/editor/PLAN.md`). The file format is `docs/formats.md`, section 10.

Assembly reads only layout.json and symbols.json. It passes staff positions, not pitches: the score stage applies the clef, the key, octave lines and the accidentals of the bar.

## How a cell is read

Code: `src/scorista/assemble/cell.py` (one cell) and `page.py` (the page). Distances are in staff spaces of the cell's staff; each threshold is a named constant at the top of `cell.py`, set from measurements on training pages of `m1-quartets-v2`.

Marks the reader found twice are read once: two stem marks on one line (within 0.25 space) that overlap over at least half the shorter become one stem spanning both, and a notehead that covers another of the same class at the same position (box overlap at least half) goes with it; two noteheads over each other at different positions are flagged. A stem, beam or curve without geometry (a box only) is read as nothing and flagged, since where it ends is unknown.

A notehead belongs to the stem whose centre line touches its left or right edge (within 0.3 space) and whose length covers its centre (within 0.6 space); when two stems qualify, the one the head lies inside wins, then the nearer. Heads on one stem are one chord. Heads without a stem that overlap in x are one chord (whole notes). The stem direction is up when the heads sit at the stem's lower end.

The value of a chord comes from its heads (black a quarter, hollow a half, whole, double whole) halved once per beam level and per flag stroke. A beam stroke counts for a stem when its end reaches the stem's x (within 0.35 space) and its height there lies at the stem's free end, not among the heads; strokes at one height are one level (the pieces Verovio draws per pair of notes). A hollow diamond (a harmonic) takes its value from beams and flags, and is a half without them (flagged as ambiguous: it could be a quarter). Augmentation dots belong to the item whose right edge lies 0.1 to 1.2 spaces to their left at the height of one of its heads (within 0.8 space); a second dot follows the first. Rests take their value from their glyph.

Accidentals: an accidental between parentheses is a note's (cautionary) and its gap is measured from the right parenthesis. The others left of the first note of the cell are split into a key signature and the first chord's accidentals. The first chord's must sit at its heads' positions, stand within 0.6 space of each other and further from the key signature, and reach to within one space of the heads; the rest is the key signature, whose value counts sharps or flats (naturals before them dropped). A time signature between them closes the key signature. The split is flagged when the key signature ends within 0.8 space of the note's accidentals, or when a key accidental lies within 1.05 spaces of a head at its position (where the measured ranges of key and note accidentals meet). Clefs, keys and time signatures printed before a repeat barline that opens the first bar of a staff belong to that bar. Every other accidental belongs to the nearest head to its right at the same position (gap up to 2.2 spaces). Measured on training pages: a note's accidental lies 0.24 to 1.9 spaces before its head, a key signature's at least 1.02 spaces before any head of its position.

Clefs give sign, line (from their position) and octave (8va, 8vb). Time signatures are two rows of digits on the staff, the upper row the beats; common and cut time are 4/4 and 2/2.

Articulations (staccato, accent, tenuto, wedge, marcato, soft accent, harmonic, open string, bow marks) belong to the chord whose column, widened by 0.6 space, holds their centre, nearest vertically; fermatas and ornaments (trill, turn, mordent) the same, rests included, written as `notations`. A breath mark or caesura belongs to the item to its left, or to the last item of the cell before when it lies past the barline.

Tremolo strokes on a stem (`tremolo.N`) make a single tremolo. If a stem is absent, the fallback looks for a note within one staff space horizontally and four spaces vertically from its head box. This accommodates strokes beside whole notes. A more distant stroke remains unattached and enters review. Each note in a two-note tremolo lasts half its written value. The [December review](app/editor-v2/REVIEW-020.md) describes how the score preserves both kinds and what happens if an edit separates a pair.

Grace notes are chords of small noteheads. They do not advance time: a grace note takes the onset and voice of the next main item to its right.

Tuplet numbers (one or more `tuplet` digit marks side by side) govern the items under their bracket; or else the beam group they are printed over (every note joined to it through beam strokes, and rests within it or beside it): all of it when it holds n, or 2n, 3n equal notes centred under the number, else the n notes centred under it; or else the n items nearest the number. A choice that is not n equal notes centred under the number, a beam of fewer than n notes, and a second number over notes another number governs are flagged. The ratio is n in the time of 2 for 3, 4 for 5, 6, 7, 3 for 2 and 4, 8 for 9 to 13; for 4 (3 or 6) and 7 (4 or 8) the other ratio is tried when the bar does not add up.

## Voices and onsets

One voice unless two items share a column: their heads or rests overlap in x, or two stems of opposite direction stand on one line. Then stems up are voice 1 and stems down voice 2; a stemless chord or a rest sharing a column takes the voice its height gives against its partner; another rest is voice 2 when it is placed low on the staff. Columns are read left to right: a column starts when every voice in it is free and after the column before (a voice that skipped time has an unprinted space there). Afterwards, an item of voice 2 printed while voice 1 is silent joins voice 1, which is how the scores write a passage where only one voice plays.

A voice that consists of a single whole (or double whole) rest without dots is a whole-bar rest: `whole_bars` 1, lasting the bar. A cell that stands for n bars and holds no notes is a multi-bar rest lasting n bars.

## Bar lengths and repairs

The length a bar should have: under a time signature printed on this page for the part (carried to the right and down the page), that length, or a shorter one the certain readings of the column's staves agree on (a pickup bar); staves that agree on more are wrong and flagged. Without one, what the other staves of its column agree on, counting only staves whose reading no tuplet choice could change; else a shorter length all its staves agree on (a pickup bar); else the most common length of the page's bars before its first time signature, trusted when it is clearly the most common (at least four bars and twice the next length).

When a bar's reading does not match a trusted length, the bar is read again with the other ratios its tuplet numbers allow and with every beamed group of three (or six, nine) equal notes without a number as triplets (scores often print the number only on the first groups); the first reading that adds up exactly is kept and flagged as `repaired`. At most 64 readings are tried; a bar with more is read as printed and flagged.

A whole-bar rest lasts the page's time signature, else the usual length of the page's bars. The page does not know a time signature printed on an earlier page; the score stage should replace the length of every `whole_bars` rest by the time signature in force.

## Ties and slurs

Each curve is attached at both ends. A tie starts at the right side of its head (from 0.25 space inside to 0.9 space outside its right edge, or after the head's dots) and at most 1.2 spaces above or below its centre, and ends the same way at the left side of a head at the same staff position. Measured on training pages: tie starts lie 0.24 space right of the head and 0.25 space above or below it (1.1 when the head has a dot), slur starts 0.63 space left of the head's right edge (over its centre) and 1.1 or more above or below. Any other curve is a slur, attached at each end to the note beside which (within 1 space) and above or below which (within 4.5 spaces, stems included) the end lies. A fragment that leaves the system (`open`) keeps that end empty and is read as a tie or slur from the end it has; its note gets `tie` set when it is a tie, and the stitcher joins it with the fragment on the next system.

## Checks

`flags` returns `{cell, kind, marks, text}` per finding:

| Kind | Fires when |
|---|---|
| `layout` | What the page reader doubts about a system (the system's `flags` in layout.json, docs/formats.md: its staves, staves found or lost, its barlines and bars), on the first cell of its top staff; and about the page (the layout's `flags`), without a cell. |
| `bar_duration` | The events of a voice end before or after the bar's length (as above, times the bars a cell stands for), a second voice runs past the bar, or a voice ends elsewhere than its marks make it end and not at the bar's end (an edit). Computed on the events given, so it also checks an edited bar. |
| `overlap` | Two events of one voice sound at once. |
| `no_stem` | A black or hollow notehead without a stem. |
| `no_head` | A stem whose notehead end has no notehead within 0.5 space. |
| `position` | A notehead whose centre lies more than 0.35 staff positions from the position it carries (between a line and a space). |
| `unattached` | A stem, beam, flag, dot, accidental, articulation, tuplet number, tremolo stroke (also marked `unused_note_mark` in a cell), clef or time digit that no event, sign or span uses (a stroke or curve without geometry among them), and a tie or slur whose end touches no note on its system. |
| `ambiguous` | Two readings the rules cannot tell apart: a head between two stems, two noteheads over each other, a diamond head on a stem, heads of two kinds on one stem, two columns at one time, a voice overlapping itself, a key signature split from a note's accidentals, a tuplet number's notes. |
| `repaired` | A tuplet reading chosen because it makes the bar add up. |
| `unknown` | Marks that read as nothing: a time signature of one row, accidentals before the first note that form no key, a tuplet number over no notes, a rest of unknown value, a bar with too many tuplet readings to try. |
| `low_score` | A mark that assembly reads and the reader scored below 0.5, unless it is a second find of a mark already read (merged, see below). Marks without a score (ground truth, or a writer that leaves the field out) never fire. |
| `empty` | A cell with no events. |

The preview also checks agreement between printed note columns, unused accidentals or stems, and weak notehead or beam detections. See the [reason codes and validation results](editor/flags.md).

## Measurement

`python -m scorista.assemble.measure` (job `jobs/assembly_measure.sbatch`) runs assembly and checks on rendered pages with the ground-truth layout and marks, and compares each cell with the ground-truth events: kind, onset, duration, voice up to renaming, grace, the staff positions of the notes (a truth note's position is its notehead's, joined through truth.json), tie starts, and articulations as sets. Pitch, the new M2 fields, signs and spans are not compared. Events the score hides are left out of the truth; cells that hold any are counted apart. `--damage delete|shift|relabel --rate r` first deletes each mark with probability r, shifts it by up to half a space in x and y (a notehead's position measured again), or relabels it to another class of its family.

Development used random render_train pages (150, then 400). Results on all 595 render_validation pages of `m1-quartets-v2` (18 scores, 47,196 cells), commit aaf0df5, job 316712:

| Measure | Value |
|---|---|
| Cells exact, all | 46,642 of 47,196 (98.83%) |
| Cells exact, one voice | 46,515 of 46,993 (98.98%) |
| Cells exact, one voice, not counting the 185 cells whose ground truth holds an articulation the page does not print | 99.37% |
| Cells exact, two or more voices | 127 of 203 (62.6%); 106 of 147 (72.1%) without hidden events |
| Notes with the right onset and duration | 170,892 of 171,808 (99.47%) |
| Cells flagged although read right (false alarms) | 471 of 46,642 (1.0%), 374 of them `repaired` |
| Cells read wrong and flagged | 170 of 554 (31%) |

Remaining mismatches, by first category: articulation in the ground truth without a mark on the page 185; tie read as slur or the reverse 124 (ties drawn from the centre of close notes, open fragments); tuplet duration 71 (tuplets with a rest outside the beam, numbers over long beams); hidden events 44; dotted duration 44 (dots after a flag, dots of small rests); notes grouped differently 30 (two whole notes of two voices in one column read as a chord); onset 27 (two voices); articulation placement 18; other durations 7; fingered tremolo 4. Three crops per category were looked at.

Damaged marks (same pages; a cell is damaged when one of its marks is):

| Damage | Cells exact | Damaged cells read wrong | of those flagged | silent, of which by damage no check can see |
|---|---|---|---|---|
| delete 1% | 90.4% | 4,057 | 90.3% | 393, 329 |
| delete 3% | 76.8% | 10,611 | 90.0% | 1,059, 827 |
| delete 10% | 48.6% | 23,982 | 91.2% | 2,121, 1,603 |
| shift 1% | 95.0% | 1,915 | 88.6% | 218, 14 |
| shift 3% | 88.0% | 5,333 | 90.0% | 531, 80 |
| shift 10% | 70.3% | 13,820 | 91.9% | 1,126, 422 |
| relabel 1% | 94.8% | 1,916 | 82.9% | 328, 311 |
| relabel 3% | 87.8% | 5,304 | 85.4% | 773, 715 |
| relabel 10% | 66.5% | 15,488 | 87.8% | 1,885, 1,633 |

"No check can see" counts lost or relabelled articulations, curves, ledger lines and hairpins: the bar still adds up and nothing is left unattached. The other silent cases are mostly a notehead deleted from a chord or shifted by one staff position. Flags fire on 1.0 to 2.0% of undamaged cells at 1% and 3% damage, 5.2% at 10% deletion (a damaged staff changes the bar length its column agrees on).

On reader predictions (reader-v2-a, last checkpoint of 2026-12-05 12:48, copied before reading; 40 validation pages, ground-truth layout, marks with score at least 0.25, boxes turned into strokes and curves by a rough rule because the reader gives no endpoints): 2,776 of 2,976 cells exact (93.3%), 10,414 of 11,496 notes with the right onset and duration (90.6%), flags on 87% of the cells read wrong and on 22.6% of the cells read right. Most errors are beams whose slope the box-to-stroke rule guessed wrong (a 16th read as a 32nd).

## Not handled

- Hidden events (rests the score does not print, invisible voices): nothing to read; their cells count apart.
- Articulations the ground truth holds but the page does not draw (Verovio prints no glyph for some MusicXML articulations, such as `other-articulation`).
- A tuplet whose rests stand outside its beam, and tuplets written without a number whose groups are not three or six equal beamed notes (for example a rest and two eighths).
- Nested tuplets; tuplet numbers above 13; the 4-in-6 and 7-in-8 readings only when the bar asks for them.
- Two voices where both voices change stem direction, more than two voices, a rest of an absent voice printed at the centre of the staff (it goes to voice 1), and chords shared by two voices on one notehead.
- Grace notes after their main note (Nachschlag) are read as preceding the next note; a grace note under a main beam can count that beam.
- A diamond notehead on a stem without beams or flags: read as a half note, flagged.
- Ties drawn from the centre of a head (Verovio does so between two close notes): read as slurs.
- Multi-bar rests: glyph-1 has no class for the bar of a multi-bar rest, and the 22 scores that print them are not rendered. A cell whose layout says it stands for n bars and that holds no notes is written as one rest with `whole_bars` n, lasting n bars of the page's length, and flagged.
- Cross-staff notes and beams (piano), clef changes inside a bar before grace notes, key changes inside a bar, additive time signatures (3+2/8).
- Repeat signs, voltas, octave lines, dynamics and hairpins are not read here (they belong to the score stage or are text).
