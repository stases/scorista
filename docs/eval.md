# Evaluation: comparing events and MusicXML, and the round trip

The instruments of milestone M2 that measure the path from marks to MusicXML (`docs/editor/PLAN.md`): two comparisons, a runner that applies them to a rendered set, a tool that damages marks on purpose, and the self-checks that show the comparisons report what they should. Code in `src/scorista/eval/`, tests in `tests/eval/`.

| Name | What it does |
|---|---|
| `scorista.eval.compare_musicxml(expected, got) -> report` | Two MusicXML files of one score, note by note (`musicxml.py`). |
| `scorista.eval.compare_events(expected, got) -> report` | Two events.json of one page, cell by cell (`compare.py`). |
| `scorista.eval.round_trip` | The runner over a rendered set; `jobs/round_trip.sbatch <set> <mode>`. |
| `scorista.eval.mark_damage.damage_marks(symbols, layout, delete=, shift=, relabel=, seed=)` | Deleted, moved or relabelled marks at given rates. |
| `scorista.eval.inject` | Known errors and harmless rewrites of a MusicXML file or an events.json, for the self-checks. |
| `scorista.eval.selfcheck` | The self-check on real scores; `jobs/eval_selfcheck.sbatch`. |
| `scorista.eval.musicxml_events` | The older independent check of the generator's score.json against the source (`jobs/check_events.sbatch`); its reader and note-type table are reused here. |

Terms used below. A voice is one line of music within a staff (a staff can hold two at once, for example a melody with stems up and an accompaniment with stems down). A chord is several notes struck together in one voice. A tie joins two notes of the same pitch into one longer sound. Spelling is the letter and accidental a pitch is written with: E sharp and F sound the same but are spelled differently (enharmonic). A grace note is a small ornamental note that takes no time of its own in the notation. A clef, a key signature and a time signature set how a staff is read; a change of one inside a piece is a change.

## 1. `compare_musicxml`

Inputs: the expected file and the found file, each a path (`.mxl` or `.musicxml`), the file's text, or a parsed root element. A found file that cannot be read (not XML, a broken archive, divisions of zero or less, a duration that is not a number) is scored as empty (every expected note missing, every bar not exact) with the error in `problems`; an expected file that cannot be read raises.

`compare_musicxml(expected, got, single_page=True)` is for a page read alone: a time signature stated at the very first bar by only one side is not counted. A page that shows no meter at its start leaves the reading pipeline to assume one, while the page's MusicXML may or may not state one; without the option that one assumption counts as a `time` difference in every part. Off by default; a time change anywhere else, or one both sides state with different values, still counts.

### Reading and normalising

Both files go through the same reader (`musicxml.parse`), which turns each part and bar into a list of events (a note, a chord or a rest, with onset, duration, voice, staff, grace flag, notes and articulations) and a list of clef, key and time changes. What it normalises:

- Times are exact fractions of a whole note, whatever `divisions` says, and the reading position moves in exact time, so divisions may change inside a bar. A note's duration is its notated value: type, dots and tuplet ratio, read for every chord member on its own (a chord member of another length is a note of its own at the chord's onset). The `duration` element (what is heard) places notes in time; where it differs from the notated value by a tick or more it is compared on its own, as `sounding duration`: only a value the divisions cannot express (a triplet in divisions not divisible by 3) may be rounded, by less than a tick. A note without a type takes its value from `duration` (whole-bar rests, writers that leave types out). An onset follows the notated values of its voice and falls back to the reading position where the two disagree by more than the rounding the writer actually made on the notes since they last agreed.
- A bar's length is the furthest point its notes, rests, backups and forwards reach; two lengths that differ by more than the rounding of inexpressible values in the two bars are a `bar length` difference (an extra beat of silence in a pickup bar, a heard duration that overruns the bar).
- Pitch: notes are matched on sounding pitch, the written pitch moved by the part's `transpose` (chromatic, diatonic, octave change), with fractional alterations (quarter tones) kept. Another spelling of the same sound is the separate difference `spelling`. The printed accidental (`accidental` element) is compared by name only.
- Voices are compared up to a consistent renaming within each staff of a part and bar; a note on another staff of the part is `staff`. Rests are paired preferring the mapped voice, so two voices written in the other order compare as equal.
- A tie start or a tie stop written as `tie`, `tied` or both is one tie start or stop. Both are compared: a deleted tie stop is heard (the notes are struck again) and counts as `tie`.
- Hidden notes and rests (`print-object="no"`) are dropped. So are the rests of a voice that has no note in the bar, however that silence is written (hidden or visible rests, `forward`, a whole-bar rest): a silent voice compares as silence.
- Clef, key, time and transposition: only changes are kept. A sign restated at a system start or as a courtesy sign is not a change. A change written at the very end of a bar (after its last note) counts as the first thing of the next bar. A key given for one staff (`number`) of a part with several staves is that staff's; a time signature is read whole (`3/8+2/8` is not `3/8+2/4`).

### What it ignores

Never read, so never a difference: `divisions` itself; the `duration` element within rounding of the notated value; voice numbers (up to renaming); hidden notes and rests; rests of silent voices; how a tie is written; restated signs; layout and appearance (page and system breaks, positions, stem directions, beams, notehead shapes, sizes, colours, fonts); tuplet brackets and numbers; grace slashes; cue flags; accidental attributes (cautionary, editorial, parentheses); key mode; the time signature's symbol (common or cut time); slurs, dynamics, hairpins, tempo marks and other directions and words, ornaments other than tremolos, fingerings, arpeggios, lyrics; technical marks other than up-bow, down-bow, harmonic, open string, stopped and snap pizzicato (these count as articulations); barline styles, repeats and endings; how multi-bar rests are grouped; octave lines as lines (the pitch in `pitch` is compared, so a lost octave line shows as `octave` differences); part names, instruments, credits, metadata and measure numbers. The same list is in the report (`ignored`).

Not handled, and reported in `problems` rather than dropped silently: notes without pitch (percussion; they are left out, so they show as missing), keys without `fifths`, time signatures without beats, grace notes without a type. Score-timewise MusicXML raises. A part with two staves (piano) is read, with the staff kept on every event; it is covered by small tests only, among them the MusicXML writer's two-staff part read back (`tests/stitch/test_parts.py`).

### Alignment and matching

Parts are paired by id when every found part's id is an expected one (a part in another place is one `part order` difference), else in order, which `problems` says; a part on one side only is one `missing part` or `extra part`. Bars are aligned across all parts at once by dynamic programming: matching an expected bar with a found bar earns 0.5 plus the number of notes and rests the two bars share (in every part), leaving a bar unmatched earns nothing, and the alignment may drift up to 10 bars from the diagonal beyond the difference in bar counts. So a lost or added bar is one `missing bar` or `extra bar`, and the bars after it still compare with their partners. Because the alignment can hide a shift, the report also gives `same_index_exact` (the exact bars when every expected bar is compared with the found bar of the same index, without alignment) and `moved` (how many bar columns the alignment matched to another index). Where a found part is shorter than the others, its absent bars are `missing bar` for that part, never empty bars that match.

Inside each pair of bars (one part in one bar) the events are matched in this order (`compare.compare_unit`):

1. A note is found when the other side has a note with the same sounding pitch, onset, duration and grace flag. Found notes are the true positives of the note precision, recall and F1. A found note can still differ in `spelling`, `tie` (tie start) or `accidental display`.
2. Of the notes left over, pairs with the same onset, duration and grace flag are pitch errors: `octave`, `alter` or `pitch` (definitions below).
3. Then pairs with the same pitch, onset and grace flag: `duration`.
4. Then pairs with the same pitch, duration and grace flag, nearest onset first: `onset`.
5. Then pairs with the same pitch, onset and duration: `grace`.
6. What is left is a `missing note` or an `extra note`.

Rests are matched the same way on onset and duration. Voices are mapped one to one, first from the notes and rests that occur exactly once on both sides, then over all paired events; a paired event in another voice than the mapped one is one `voice` difference. Chords and articulations are compared over the paired events.

A note with two things wrong (say pitch and duration) is not paired by any rule, so it counts as one missing and one extra note. A wrong duration in the middle of a voice moves the onsets of the notes after it, which then count as `onset` differences; the comparison does not try to undo such a cascade.

### Difference kinds

| Kind | Meaning |
|---|---|
| `pitch` | A note at the right time and length has another letter, so it sits on another line or space of the staff. |
| `octave` | Same letter and alteration, another octave. |
| `alter` | Same letter and octave, another sharp, flat or natural: the sound differs by semitones. |
| `spelling` | Same sound, another spelling (E sharp for F). The note counts as found. |
| `duration` | Same pitch and onset, another length. |
| `onset` | Same pitch and length, another position in the bar. |
| `grace` | A grace note on one side is a normal note on the other. |
| `missing note`, `extra note` | A note on one side only (not paired by any rule above). |
| `missing rest`, `extra rest`, and `duration` or `onset` of a rest | The same for rests of voices that hold notes. |
| `tie` | A found note starts a tie, or ends one, on one side only. |
| `sounding duration` | A paired note or rest lasts another time when heard (its `duration` element) while its notated value is the same. |
| `accidental display` | A found note prints another accidental, or one side prints one and the other none. |
| `voice` | A paired event is in another voice than the rest of its voice's events. |
| `chord` | An expected chord was found split over several events, or a found event joins notes of several expected events. |
| `articulation` | A paired event has other articulations (staccato, accent, bowings and so on). |
| `clef`, `key`, `time`, `transpose` | A change on one side only, or the same change at another onset, or another value at the same onset; each is one difference. |
| `bar length` | The bar reaches further on one side (beyond the rounding of inexpressible values). |
| `staff` | A paired event is on another staff of the part. |
| `part order` | The parts are paired by id and the found file has them in another order. |
| `missing bar`, `extra bar` | A whole bar (all parts) on one side only, or a bar of one part where the found part is shorter. Its notes count in the note recall or precision, but not as `missing note` or `extra note`. |
| `missing part`, `extra part` | A whole part on one side only. |

### Numbers in the report

- All expected and found counts (notes, rests, bars, bars of one voice) are taken from the whole of each file before alignment, so nothing the found file lacks (a bar, a part, the whole file) leaves a denominator.
- `notes`: expected, got, found (true positives), precision = found / got, recall = found / expected, F1. A note is one notehead's pitch at one onset with one duration; chord members are separate notes, a tied note is two notes, rests are not notes, and grace notes are notes with the grace flag in the key.
- `rests`: the same for rests of voices with notes.
- `bars`: a bar here is one part in one bar (so a quartet bar is four). `exact` counts expected bars with no difference of any kind, clef, key and time changes included; `exact_notes` counts expected bars whose notes are all found and that have no extra note (spelling, ties, accidentals, voices, rests and signs may still differ). Shares are of the expected bars; lost bars and parts count as not exact. `single_voice` and `single_voice_exact`: the expected bars of at most one voice, and how many are exact. `same_index_exact` and `moved`: see the alignment above.
- `differences`: count per kind; `mismatches`: every difference with part, bar index (0-based, in the expected file), measure number, the found file's bar index, staff, and readable `expected` and `got`.

### Fermatas and tremolos in development

The `notation` report uses the same part pairing and bar alignment as the historical comparison. It does not change `differences`, `bars.exact`, `bars.exact_notes` or note precision and recall. Counting the signs separately keeps old runs comparable. A four-beat bar can get every onset right and still lose all its tremolos.

- `notation.exact_bars` counts bars that pass the existing exact test and have equal sets of these two signs.
- `notation.fermata` and `notation.tremolo` give expected, output and matched counts, precision, recall and F1. `notation.mismatches` reports missing and extra signs, with one-based parts, zero-based bar indices and fractional onsets. A missing part or bar keeps its expected signs in the denominator.
- Identity includes part, aligned bar, staff, onset and owner (note, grace or rest). Tremolo identity adds single/start/stop and stroke count. A pair contributes two endpoints. Repeating the same sign on several members of a chord counts once. The metric does not distinguish simultaneous voices of the same kind on one staff, fermata shape or placement.
- Hidden notes are skipped. A visible fermata on an otherwise silent rest still counts. Barline fermatas and unrelated ornaments remain out of scope.

The [December review](app/editor-v2/REVIEW-020.md) gives the paired measurements and shows why `bars.exact` alone missed the regressions.

## 2. `compare_events`

The same matching one level lower: two events.json contents of one page, compared cell by cell (cells by id). Events the score hides (`visible` false) are dropped from both sides, since no reader can see them. Voice numbers are compared up to a renaming within each cell; ids, the order of events and the order of a chord's notes are ignored. There are no signs in the events of version 1, so `clef`, `key` and `time` do not occur; a cell on one side only is `missing cell` or `extra cell` and its notes count as missing or extra notes in the F1.

The assembler reads marks before any clef or key is applied, so its notes have a staff position and a printed accidental but no pitch (the events format of `m2/assembly`: `step`, `alter` and `octave` null, `position` and `accidental` set). `compare_events(expected, got, by_position=True)` matches every note on staff position instead of sound (with `by_position` left at None it does so when any found note has no pitch), and the expected events must then carry positions: `compare.with_marks(events, symbols, truth)` gives the ground-truth events as their marks show them, with each note's position (`position_from_pitch` of its notehead in truth.json), its printed accidental (the accidental mark truth.json links to it, as a MusicXML name), and the articulations whose glyphs are on the page, glyph by glyph: a name drawn with several glyphs is split into them (`detached-legato` into `staccato` and `tenuto`, on both sides), and a glyph the page does not draw is not expected (the renderer draws nothing for some MusicXML articulations, such as `other-articulation`; breath marks and caesuras, which truth.json links to no event, count when their cell holds one). It returns the events and the number of articulation glyphs it dropped, which the runner reports. Expected notes without a notehead (so without a position) cannot be scored: they are left out of the counts and reported as `unscorable`; a found note without a position never counts as found. The runner's `marks-to-events` mode always matches on position. Printed accidentals are compared only where both sides state them.

The difference kinds are those of section 1. Matched on position, `pitch` is a staff-position error (the note was read on another line or space) and `octave` a position off by a multiple of seven; `alter` and `spelling` do not occur. Matched on sound, `pitch` and `alter` mean what they mean for MusicXML.

The report has `cells` (expected, got, exact, exact share, exact on notes), `notes` and `rests` as above, `differences`, `per_cell` (exact, exact on notes and counts per kind of every cell), `mismatches` (each with its cell), `matched_on`, `unscorable` and `problems` (expected notes without a notehead, which cannot be placed) and `fields_not_compared`: every field of a cell, event or note that this comparison does not read is named there, so nothing is left out silently. On the draft format of `m2/assembly` these are the cell's `signs` and `spans` (clef, key and time read in the cell; ties and slurs with their notes), and per event `type`, `dots`, `tuplet`, `whole_bars`, `stem`, `beams`, `tremolo`, `notations` and the links `marks` and `head`. Their effect on onsets and durations is measured; the fields themselves are not.

## 3. The round trip

    sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/round_trip.sbatch <set> <mode> [options]

Runs on `delta` (the data is there), 4 CPUs. Modes:

| Mode | Stages run | Compared with | Measures |
|---|---|---|---|
| `events-to-musicxml` | `stitch.build_score`, `export.musicxml` on the truth layout, events, text and symbols of every page | the source MusicXML (`<score>/<score>.mxl`) | the score task |
| `marks-to-events` | `assemble.assemble_page` on the truth layout and symbols | the truth events.json of the page, with the positions, printed accidentals and drawn articulations of its marks (`with_marks`); notes matched on staff position | the assembly task |
| `marks-to-musicxml` | assembly, then stitching and export | the source MusicXML | both |
| `predicted-to-musicxml` | as above, on predicted symbols from `--predictions <run folder>` | the source MusicXML | the real path with perfect layout |

Options: `--split` (default `render_validation`; use `render_train` while developing), `--scores` (some scores only; a requested score without a complete rendered variant stops the run, since its truth is missing; without `--scores` the scores of the split that the set holds no render of are named in the report as not rendered), `--damage delete=R,shift=R,relabel=R` (damage the marks before assembly; with `scorista.checks.flags` present, the report adds how many damaged and undamaged cells were flagged), `--omr-ned` (musicdiff's number, below), `--stand-in identity|corrupt`, `--out`. Without `--out` the report goes to `$SCORISTA_DATA/derived/round_trip/<set>/<split>/<mode>[-<stand-in>][-damage]/`: `report.json`, `report.md` (totals, injected against found counts for `corrupt`, damage counts, kinds with counts, a row per score, up to 12 examples per kind spread over scores) and `mismatches.jsonl` (every difference with score, page, bar index and number, part, and the cell for events).

A stage that raises, or returns output that cannot be read (events without the shape `compare.check_events` asks for, MusicXML the reader refuses), is scored as empty output (every expected note missing, every bar not exact, OMR-NED 1), never skipped, so failed scores stay in every denominator; the error is in the score's problems and the report counts stage failures. `build_score` is called with one (layout, events, text, symbols) per page: the plan names three, the stitcher on `m2/score` also reads the marks. A predicted page without symbols is read as a page without marks and named in the score's problems.

Stand-ins replace every stage of the mode until the stages exist: `identity` passes the truth through (truth events as the assembly's output, the source MusicXML as the export), so it proves the runner's plumbing and that the comparison of the truth with itself is clean; `corrupt` then injects one error of every kind (`inject.EVENT_ERRORS` per page, `inject.ERRORS` per score, each in a place of its own) and the report sets the injected counts next to the found ones.

## 4. The damage tool

```python
from scorista.eval.mark_damage import damage_marks, damaged_cells
damaged, log = damage_marks(symbols, layout, delete=0.05, shift=0.05, relabel=0.05, seed=1,
                            size=(page['width'], page['height']))
cells = damaged_cells(log)   # cells a check should flag
```

Every mark draws one uniform number: below `delete` it is deleted, below `delete + shift` it moves, below `delete + shift + relabel` it gets another class, else it stays; so each rate is the share of marks with that damage and the three exclude each other. The same seed gives the same damage. A moved mark goes half a staff space up, down, left or right, chosen at random among the moves that keep it on the page when the page `size` is given (none left: it stays); a mark without a staff drawn for a move stays as it is, keeps its stated `position` (so a notehead moved up or down disagrees by one step with the position measured from the staff lines) and gets the cell the anchor rule gives (it may land in the next cell). A relabelled mark gets another class of its family from vocabulary `glyph-1` (a black notehead may become a half notehead, an eighth rest a quarter rest), keeping the `small` variant; families with one class (stems, beams, ledger lines, curves, dots) are never relabelled, so the relabel rate is a share of all marks of which only some can change (on the fixture page 69 of 136 marks can; a requested 30% relabelled 14.9% of all marks). The result is a valid symbols.json of kind `prediction`, changed marks by `rule`, the rule in `edited_by`. The log has one entry per damaged mark: `op`, `mark`, `cls`, `cell`, and `new_cls` or `new_cell`.

What the tool does not model: a mark the reader adds that is not on the page (an extra mark), a wrong staff, and errors in stroke geometry other than a shift.

## 5. OMR-NED through musicdiff

musicdiff 6.0 (with music21 10.5.2 and converter21 4.0.2) installs cleanly from PyPI with Python 3.12. It is the optional dependency group `musicdiff`, installed into its own environment `.venv-eval` (so that `make test`, which syncs `.venv` without the group, does not remove it); `jobs/round_trip.sbatch` builds it when given `--omr-ned`, and `scorista.eval.selfcheck.omr_ned(got, expected)` returns its OMR edit distance and OMR-NED.

OMR-NED is musicdiff's edit distance between the two scores' symbols divided by the symbols of both (a lower number is better, 0 is equal). It counts symbols, not notes: one injected wrong pitch cost an edit distance of 6 in both files measured, because the pitch, the accidental and the beam and stem around it are separate symbols. It is a second number for comparison with published OMR results, not the diagnostic one.

Cost, measured on `delta` CPU (one core per score): 9.4 s for a Mozart movement of 16,483 symbols (3,408 notes) against itself, 17 to 44 s for others in the self-check; on the first real export of the score task, 4 to 368 s per score and about 25 minutes of CPU for 17 validation scores, against about 2 s per score for `compare_musicxml`. On 1 of 18 validation scores musicdiff itself failed (it printed no result); the report counts such failures. An empty or unreadable output (a failed stage) is given OMR-NED 1 without running musicdiff, so the mean over scores keeps failed scores in it; a score on which musicdiff itself fails is left out of the mean and counted.

## 6. Self-checks

`tests/eval/` (fast, no data): the comparisons of a file with itself are perfect; every injected error kind (`pitch`, `octave`, `alter`, `duration`, `sounding duration` (a doubled `duration` element of a bar's last note), `missing note`, `extra note`, `tie` (a lost tie start, and separately a lost tie stop), `voice`, `key`, `missing bar`, `extra bar` in MusicXML; `pitch`, `duration`, `missing note`, `voice`, `chord` in events), at four random places each, is reported as exactly that kind with count one at the right part and bar or cell; every harmless rewrite (the file as a writer at three times the divisions would write it, appearance stripped, ties written as `tied` only, voices 1 and 2 swapped, clef, key and time restated every 7 bars, hidden rests written as `forward`, and all of them together) compares as equal; plus spelling, accidental display, articulation, a clef change at another onset, a change at a bar's end, a time signature, a missing part, an unreadable file and unpitched notes. The test file is `tests/data/eval_cases.musicxml` (two parts, four bars, written for this) and the fixture page. `tests/eval/test_review_cases.py` holds the cases of the cross-review of 2026-12-05 in which the first version gave a wrong answer (a shortened chord member, 480 against 500 ticks, an extra beat of silence in a pickup, a transposed part, a quarter-tone, divisions changed inside a bar, composite meters, a note or key on another staff, voices written in the other order, a lost first part, parts in another order, a part without bars, an absent bar, rests of a lost bar, one-voice bars of a lost part, a shifted score, unreadable output, the single-page meter, compound articulations, unplaced notes, damage shifts, a requested score without truth, a failed export, OMR-NED of an unreadable export, unreadable assembly output); each test fails on the first version.

`jobs/eval_selfcheck.sbatch` runs the same on real scores of the quartet set, three places per error kind, and adds a re-export through music21 (a second MusicXML writer) and musicdiff. Results are in section 7.

## 7. Results

### Self-check on real scores

SELF_CHECK_RESULTS

### Stand-ins on the validation set

The runner with `--stand-in identity` and `--stand-in corrupt` on the 18 rendered validation scores of `m1-quartets-v2` (595 pages; one of the 19 validation scores has no render), 2026-12-05:

| Mode | Identity | Corrupt: injected and found |
|---|---|---|
| `events-to-musicxml`, `marks-to-musicxml` | no difference | 18 each of pitch, octave, alter, duration, missing note, extra note, missing bar, extra bar, key; 17 tie; 10 voice: all found, plus one extra rest (an injection into a silent voice, since excluded) |
| `marks-to-events` | no difference | 595 pitch, 595 duration, 595 missing note, 417 chord, 50 voice: all found, nothing else |

### First measurements of the other tasks' code

Measured on 2026-12-05 on the 18 validation scores, with read-only copies of the committed packages of `m2/assembly` (c53532c) and `m2/score` (2c5d4e9) laid over this branch (nothing merged). Reports under `$SCORISTA_DATA/derived/round_trip/m1-quartets-v2/render_validation/first-1205-1329/` and `first-1205-1332/`.

| Measurement | Notes F1 | Exact | Remarks |
|---|---|---|---|
| Assembly, truth marks to events (`marks-to-events`) | 0.9947 (171,840 notes; matched on position, onset and duration) | 46,621 of 47,196 cells (98.78%) | the largest kinds: articulation 1,391 (950 of them `other-articulation` in one score), onset 400, missing note 380, extra note 348 |
| Score, truth events to MusicXML (`events-to-musicxml`) | 0.9917 | 46,670 of 47,196 bars (98.89%); bars of one voice 98.89% | pitch 1,347 in one score (a viola passage after a clef change), octave 75 in one score, clef 39, time 14 |
| Assembly with 2% of marks deleted, 2% moved and 2% relabelled | | 73.0% of damaged cells flagged; 1.7% of undamaged cells flagged | by kind in the report; noteheads 85 to 100%, stems 83 to 100%, accidentals, clefs, ledger lines, curves and articulations under 5% |

The both-stages mode (`marks-to-musicxml`) and the predicted mode need assembly and score in one tree, which exists only after a merge; they were proven with stand-ins only. OMR-NED of the score task's export (commit 56e9b42, an earlier one): mean 0.034 over 17 scores, musicdiff failed on one.
