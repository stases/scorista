# Assembly: the marks of a cell read as notes and rests

`scorista.assemble.assemble_page(layout, symbols)` turns the marks of a page (symbols.json) into its events.json: per cell, the notes and rests with onsets, durations and voices, chords, the signs printed in the cell (clef, key, time) and the ties and slurs that start in it. `scorista.checks.flags(layout, symbols, events)` lists, per cell, what is doubtful and why. Both are rules, written and measured on rendered ground truth (milestone M2 of `PLAN.md`, the assembly task of `docs/editor/PLAN.md`). The file format is `docs/formats.md`, section 10.

Assembly reads only layout.json and symbols.json. It passes staff positions, not pitches: the score stage applies the clef, the key, octave lines and the accidentals of the bar.

## How a cell is read

Code: `src/scorista/assemble/cell.py` (one cell) and `page.py` (the page). Distances are in staff spaces of the cell's staff; each threshold is a named constant at the top of `cell.py`, set from measurements on training pages of `m1-quartets-v2`.

A notehead belongs to the stem whose centre line touches its left or right edge (within 0.3 space) and whose length covers its centre (within 0.6 space); when two stems qualify, the one the head lies inside wins, then the nearer. Heads on one stem are one chord. Heads without a stem that overlap in x are one chord (whole notes). The stem direction is up when the heads sit at the stem's lower end.

The value of a chord comes from its heads (black a quarter, hollow a half, whole, double whole) halved once per beam level and per flag stroke. A beam stroke counts for a stem when its end reaches the stem's x (within 0.35 space) and its height there lies at the stem's free end, not among the heads; strokes at one height are one level (the pieces Verovio draws per pair of notes). A hollow diamond (a harmonic) takes its value from beams and flags, and is a half without them (flagged as ambiguous: it could be a quarter). Augmentation dots belong to the item whose right edge lies 0.1 to 1.2 spaces to their left at the height of one of its heads (within 0.8 space); a second dot follows the first. Rests take their value from their glyph.

Accidentals: those left of the first note of the cell are split into a key signature and the first chord's accidentals. The first chord's must sit at its heads' positions and reach to within one space of them; the rest is the key signature, whose value counts sharps or flats (naturals before them dropped). A time signature between them closes the key signature. Every other accidental belongs to the nearest head to its right at the same position (gap up to 2.2 spaces). Measured on training pages: a note's accidental lies 0.24 to 1.9 spaces before its head, a key signature's at least 1.02 spaces before any head of its position.

Clefs give sign, line (from their position) and octave (8va, 8vb). Time signatures are two rows of digits on the staff, the upper row the beats; common and cut time are 4/4 and 2/2.

Articulations (staccato, accent, tenuto, wedge, marcato, soft accent, harmonic, open string, bow marks) belong to the chord whose column, widened by 0.6 space, holds their centre, nearest vertically; fermatas and ornaments (trill, turn, mordent) the same, rests included, written as `notations`. A breath mark or caesura belongs to the item to its left, or to the last item of the cell before when it lies past the barline.

Tremolo strokes on a stem (`tremolo.N`) make a single tremolo. Tremolo beams between two notes make a fingered tremolo: each of the two notes lasts half its notated value.

Grace notes are chords of small noteheads. They do not advance time: a grace note takes the onset and voice of the next main item to its right.

Tuplet numbers (one or more `tuplet` digit marks side by side) govern the items under their bracket, or else the n items of the beam group they are printed over whose centre is nearest the number, or else the n items nearest the number. The ratio is n in the time of 2 for 3, 4 for 5, 6, 7, 3 for 2 and 4, 8 for 9 to 13; for 4 (3 or 6) and 7 (4 or 8) the other ratio is tried when the bar does not add up.

## Voices and onsets

One voice unless two items share a column: their heads or rests overlap in x, or two stems of opposite direction stand on one line. Then stems up are voice 1 and stems down voice 2; a stemless chord or a rest sharing a column takes the voice its height gives against its partner; another rest is voice 2 when it is placed low on the staff. Columns are read left to right: a column starts when every voice in it is free and after the column before (a voice that skipped time has an unprinted space there). Afterwards, an item of voice 2 printed while voice 1 is silent joins voice 1, which is how the scores write a passage where only one voice plays.

A voice that consists of a single whole (or double whole) rest is a whole-bar rest: `whole_bars` 1, lasting the bar.

## Bar lengths and repairs

The length a bar should have is, in order: what the other staves of its column agree on, counting only staves whose reading no tuplet choice could change; a shorter length all its staves agree on (a pickup bar); the time signature printed on this page for the part, carried to the right and down the page; the most common length of the page's bars before its first time signature. The first and third are trusted; the fourth when it is clearly the most common (at least four bars and twice the next length).

When a bar's reading does not match a trusted length, the bar is read again with the other ratios its tuplet numbers allow and with every beamed group of three (or six, nine) equal notes without a number as triplets (scores often print the number only on the first groups); the first reading that adds up exactly is kept and flagged as `repaired`.

A whole-bar rest lasts the page's time signature, else the usual length of the page's bars. The page does not know a time signature printed on an earlier page; the score stage should replace the length of every `whole_bars` rest by the time signature in force.

## Ties and slurs

Each curve is attached at both ends. A tie starts at the right side of its head (from 0.25 space inside to 0.9 space outside its right edge, or after the head's dots) and at most 1.2 spaces above or below its centre, and ends the same way at the left side of a head at the same staff position. Measured on training pages: tie starts lie 0.24 space right of the head and 0.25 space above or below it (1.1 when the head has a dot), slur starts 0.63 space left of the head's right edge (over its centre) and 1.1 or more above or below. Any other curve is a slur, attached at each end to the note beside which (within 1 space) and above or below which (within 4.5 spaces, stems included) the end lies. A fragment that leaves the system (`open`) keeps that end empty and is read as a tie or slur from the end it has; its note gets `tie` set when it is a tie, and the stitcher joins it with the fragment on the next system.

## Checks

`flags` returns `{cell, kind, marks, text}` per finding:

| Kind | Fires when |
|---|---|
| `bar_duration` | The events of a voice end before or after the bar's length (as above), or a second voice runs past the bar. Computed on the events given, so it also checks an edited bar. |
| `overlap` | Two events of one voice sound at once. |
| `no_stem` | A black or hollow notehead without a stem. |
| `no_head` | A stem whose notehead end has no notehead within 0.5 space. |
| `position` | A notehead whose centre lies more than 0.35 staff positions from the position it carries (between a line and a space). |
| `unattached` | A stem, beam, flag, dot, accidental, articulation, tuplet number, tremolo stroke, clef or time digit that no event, sign or span uses, and a tie or slur whose end touches no note on its system. |
| `ambiguous` | Two readings the rules cannot tell apart: a head between two stems, a diamond head on a stem, heads of two kinds on one stem, two columns at one time, a voice overlapping itself. |
| `repaired` | A tuplet reading chosen because it makes the bar add up. |
| `unknown` | Marks that read as nothing: a time signature of one row, accidentals before the first note that form no key, a tuplet number over no notes, a rest of unknown value. |
| `low_score` | A mark the reader scored below 0.5. Marks without a score (ground truth, or a writer that leaves the field out) never fire. |
| `empty` | A cell with no events. |

## Measurement

`python -m scorista.assemble.measure` (job `jobs/assembly_measure.sbatch`) runs assembly and checks on rendered pages with the ground-truth layout and marks, and compares each cell with the ground-truth events: kind, onset, duration, voice up to renaming, grace, the staff positions of the notes (a truth note's position is its notehead's, joined through truth.json), tie starts, and articulations as sets. Pitch, the new M2 fields, signs and spans are not compared. Events the score hides are left out of the truth; cells that hold any are counted apart. `--damage delete|shift|relabel --rate r` first deletes each mark with probability r, shifts it by up to half a space in x and y (a notehead's position measured again), or relabels it to another class of its family.

Results on the 595 render_validation pages of `m1-quartets-v2` are in the final report of the task and in the job's `summary.json`; development used 150 random render_train pages.

## Not handled

- Hidden events (rests the score does not print, invisible voices): nothing to read; their cells count apart.
- Articulations the ground truth holds but the page does not draw (Verovio prints no glyph for some MusicXML articulations, such as `other-articulation`).
- A tuplet whose rests stand outside its beam, and tuplets written without a number whose groups are not three or six equal beamed notes (for example a rest and two eighths).
- Nested tuplets; tuplet numbers above 13; the 4-in-6 and 7-in-8 readings only when the bar asks for them.
- Two voices where both voices change stem direction, more than two voices, a rest of an absent voice printed at the centre of the staff (it goes to voice 1), and chords shared by two voices on one notehead.
- Grace notes after their main note (Nachschlag) are read as preceding the next note; a grace note under a main beam can count that beam.
- A diamond notehead on a stem without beams or flags: read as a half note, flagged.
- Ties drawn from the centre of a head (Verovio does so between two close notes): read as slurs.
- Multi-bar rests: glyph-1 has no class for the bar of a multi-bar rest, and the 22 scores that print them are not rendered. A cell whose layout says it stands for n bars and that holds no marks is written as one rest with `whole_bars` n and flagged.
- Cross-staff notes and beams (piano), clef changes inside a bar before grace notes, key changes inside a bar, additive time signatures (3+2/8).
- Repeat signs, voltas, octave lines, dynamics and hairpins are not read here (they belong to the score stage or are text).
