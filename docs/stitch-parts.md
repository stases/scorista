# Staff rows to parts: what the stitcher does, for any ensemble

Date: 2026-12-06. Branch `fix/orch-stitch` (from main 698e87d). Code: `src/scorista/stitch/build.py`, `src/scorista/stitch/parts.py`, `src/scorista/export/musicxml.py`. Tests: `tests/stitch/test_parts.py`. Measurement: `scripts/pipeline_check/orch_stitch.py`, `jobs/orch_stitch.sbatch`.

The owner's report: on an orchestral score each staff is read right, but in the exported score the staves do not sound together; one part plays while all others rest, then another. The screenshot of his Mozart Symphony No. 40 (`$HOME/scorista-logs/orch/owner/app-screenshot-symphony40-p2.png`) shows eight bars in which only the first part has notes (the flute's entry) and every other part rests, then a system with rests in every part.

## 1. What the code did before (main 698e87d)

The stitcher gets the pages of a document in order. Where the layout gives each staff its part (ground truth, the generator), it uses those parts. The pipeline never gives them (`pipeline/layout.py` writes `part: null`), and no text reader exists, so in the app every staff's part was decided by the rules below.

Bars. Without bar indices in the layout (always so in a prediction) every system is a stretch of time after the one before. All staves of one system start at the same bar; the next system starts after the longest of them.

Parts. The parts were the staves of the document's first system, in order. Then, system by system:

| Case | What the code did |
|---|---|
| A system with as many staves as the score has parts | Each choice of parts was scored and the best taken; with no names and the same clefs this is the order from the top. |
| A system with fewer staves than the score has parts | Every subset of the parts of that size, in order, was scored: +1 when a staff's start clef equals the clef the part had last, −1 when it differs, ±2 for a printed name (only with text, which the app never has). The best subset was taken; a tie was flagged (`"parts"`) and the subset highest on the page taken. Parts left out got whole-bar rests, without a flag. The number of subsets grows as "n choose k": 18 parts and a system of 9 is 48,620 subsets, 40 and 20 is 1.4 × 10¹¹ (the build never ends). |
| The first system has N staves and a later one M > N | The M − N extra parts were added at the end of the score, flagged, and the later system matched by subsets. Bars before it are rests in the added parts. |
| A page yields one "system" per staff | Each one-staff system is a stretch of time of its own. Its staff went to the first part whose last clef equals its clef (ties flagged). So a page of a treble, treble, alto, bass score gives: part 1 plays the first staff while all others rest, then part 1 plays the second staff, then part 3 the alto staff, then part 4 the bass staff, one after another. |
| Two staves joined by a brace (piano, harp) | Two parts of one staff each. The writer wrote "every part is one staff". The source MusicXML has one part with two staves, so the comparison pairs every part after it wrongly. |
| Instrument names printed only on the first system | Names (with text only) come from the first system; later systems print none or abbreviations and add no evidence. In the app there is no text, so all names are null and the writer wrote an empty part name. |
| An orchestral score hides resting staves on later systems | Matched by subsets on clefs as above, flags only for ties. In an orchestra many parts share a clef, so a system that shows, say, the strings only was matched to the top treble parts (flutes, oboes) whenever the clefs allowed it, flagged as a tie but with the music in the wrong rows. |
| A part named as a transposing instrument (clarinet, horn, trumpet, contrabass, ...) | Flagged by the stitcher, and the writer refused the whole score (`ExportError`). With the truth text of the orchestral renders every one of them was refused (`Contrabass` alone suffices). In the app (no names) nothing was flagged and the parts were written at written pitch without a word. |

## 2. The reproduction

Built inputs, `tests/stitch/test_parts.py` (each test fails on the old code, except the guard that a solo part stays one part):

- `test_split_system_below_a_full_one_is_joined`: Mozart's eleven staves (flute, oboe, clarinet, bassoon, two horns, two violins, viola, cello, bass; clefs G G G F G G G G C F F). Page 1 reads them as one system, page 2 as eleven one-staff systems of three bars each. Old code: 3 + 33 bars; page 2's first three bars have notes in part 1 only (the flute), the next three bars are the oboe's, again in part 1, and so on: every staff alone, laid one after another in time. When the oboe rests on that page, its "system" is a system of rests in every part. That is the screenshot's picture exactly: eight bars where only the flute's entry sounds, then a system of rests everywhere. The layout that makes it: page 1 read with all its staves (which fixes eleven parts), and on page 2 no staff in any system box, so each staff is a system of its own. With the oboe resting on page 2, the old code gives (rows = parts, columns = bars, `-` = rest): bars 4 to 6 notes in part 1 only, bars 7 to 9 rests in every part, then the clarinet's staff again in part 1, the bassoon's in part 4, and so on. In the screenshot page 2 starts at bar 22, although its first printed bar is 8: 21 bars precede it where page 1 prints 7, so page 1 too came out as more than one system (three pieces of 7 bars give 21; this is inference, the owner's stage files are not here).
- `test_staves_cut_off_below_a_system_box_are_joined`: the failure seen on rendered orchestral pages (`docs/inspection/orchestra-layout.md`: the system box stops short on 7 of 23 pages): a system of nine staves, then its last two staves as systems of one staff. Old code: the two bottom staves follow the system in time, in the first parts with their clef.
- Another way to the same picture with a right layout: hidden staves matched to the wrong rows (`test_clefs_that_fit_several_parts_are_flagged`, `test_hidden_staves_matched_by_clefs`). That puts music in the wrong part at the right time; it does not lay staves one after another in time. Only systems that are too small (the layout's fault) do that.

On rendered orchestral scores (section 5) the same is measured with the layout split as the pipeline splits it (`short`: the last two staves of each system cut off; `fragments`: every staff alone).

## 3. The rules now

These hold where the layout gives no parts (every prediction). Where it gives them (ground truth) nothing changed.

Joined systems (`parts.join_split`). Two systems that are vertical neighbours on one page are one system when all of this holds, and the join is flagged (`"layout"`, naming the systems):

- nothing the stitcher can read says otherwise (`_against_join`): a lower system as full as the fullest never continues a smaller one above it (a solo passage followed by the tutti); two full systems are two systems unless their clefs or names differ (a quartet read as violins / viola and cello halves); two systems that the page reader formed itself (`by` "model", no `flags`) stay apart, and so do two whose own left lines (`left_line`, docs/formats.md) each join their staves and neither reaches the other; the lower one does not repeat the staves the upper one starts with; no instrument name appears in both; their printed bar numbers (where text is read) do not differ;
- their staves start and end at the same x, within one staff space;
- their barlines stand at the same x, within half a staff space (the start line and a barline at the right end left out, each position once, since a barline drawn within groups may be several objects at one x); a lower system that only rests may show fewer barlines, each at one of the upper's (a multi-bar rest);
- the gap between them is no larger than the largest gap between two neighbouring staves inside any system of several staves in the document;
- notes that start at the same time in the same bar (after its first beat) stand at the same x, within one staff space, for at least half of such onsets of the two neighbouring staves: a system aligns its staves' notes, two systems of other music do not (needs the page's marks; without them this test is passed);
- and there is enough evidence: at least two barlines inside the system, or a brace or bracket box of what is joined so far that reaches into the lower system, or one barline and at least two onsets that align.

How often this goes wrong was measured on two sets, by asking the rule about every pair of neighbouring systems as if both were fragments. Consecutive real systems of different music, 5,675 rendered quartet pages, 14,224 pairs: edges and barlines alone pass 409 pairs (2.9%); with the gap and the onsets 29 pairs (0.20%), which would be wrong joins if those systems had come out split. Real fragments, the six orchestral scores of section 5 with every system cut above its last two staves, 248 pairs: 238 joined (96%); the 10 others were not examined one by one (an earlier count of this kind found them in systems with at most one barline inside and no bracket over the cut). In a document the rule is asked only where a system is smaller than the fullest, so the 0.20% applies only at fragment boundaries. What is only flagged and not joined: a system of one staff whose barlines stand elsewhere, or that stands further away (`test_systems_with_other_barlines_are_not_joined`, `test_a_wider_gap_than_inside_systems_keeps_systems_apart`).

A document in which every system has one staff is a solo part or a layout that found no system box at all; there is no gap inside a system to compare with. There only runs of at least three neighbouring one-staff systems that pass the other tests are joined (`parts.RUN`), never a pair: two systems of a solo part may share their barlines by chance, three in a row less often (`test_page_without_any_system_found_is_joined_by_runs`). Measured on the quartet renders as a stand-in for solo parts (no solo renders exist): of 8,597 runs of three consecutive real systems, 57 (0.66%) pass both links and would be joined wrongly. Neighbours that share edges and barlines but are not joined are flagged (`"layout"`, "read one after the other") wherever one of them is smaller than the fullest system, or every system has one staff.

What the layout lacks for a surer rule: whether a system's start line and barlines continue on the page beyond its top and bottom staff (the ink in the gap to the neighbouring system). Inside one system the left line joins all staves; between two systems there is no ink. The pipeline measures barline ink only between the staves of the system it built (`find_barlines`), so a staff split off below a short system box loses exactly this evidence. A field per system such as "ink continues above / below" (or barline `ink` measured to the neighbouring staves whatever system they fell into) would let the stitcher join on what is printed rather than on coincidence of positions.

The score's parts. The fullest system after joining (the first one with the most staves) gives the rows. A brace over exactly two of its staves makes one part of two staves when it is one instrument: where the system's staves carry instrument-name boxes (the layout model finds them; no text is needed), one of the two has one; without name boxes, the upper staff starts in a treble or C clef and the lower in a bass clef. A brace also joins two instruments (violins I and II in Bach's BWV 232/13, two horns), which stay two parts (`test_brace_over_two_instruments_keeps_two_parts`). Every other staff is a part. A system with as many staves is read in order from the top; a printed name or a known part id that contradicts that order is flagged (`"parts"`). Where some staves' parts are known (a layout edited in part), they are evidence (±10) in the same matcher; only a layout in which every staff's part is known takes the old path. The fullest system is checked: staves whose clefs (and names) repeat one sequence (two systems read as one) and a brace over other than two staves (an organ) are flagged.

A system with fewer staves. Its staves are matched to the rows in order (an order-keeping match found by dynamic programming, `parts.align`, so 40 rows and a system of 20 staves are matched in a fraction of a second, `test_many_parts_are_matched_quickly`). Evidence per staff and row: a printed name (±2, with text only), the clef (+1 when the staff's start clef is the row's clef on the fullest system or the clef the row had last, −1 otherwise). A braced pair goes to a part of two staves. Of equal matches the one higher on the page is taken. The match is flagged as uncertain (`"parts"`, with the system and its first bar) when:

- another match is as good (`names and clefs fit N ways`);
- the chosen match contradicts a clef or a name;
- the system has one staff in a score of three or more ("more likely a misread layout");
- it is the document's first system (scores print every staff on their first system);
- its braces fit no part of two staves.

Every other system with fewer staves is flagged `"hidden staves"`, also when printed names confirm its staves: the parts it does not show are filled with rests there. This is what an engraving that hides resting staves gives, and also what a layout that dropped staves gives (the inspection found 1 to 10 staves dropped on 9 of 23 pages). Without a text reader nothing on the page tells the two apart; printed names at the staves would.

Names printed on a system whose match is the only one the evidence allows name their parts when these have none yet (a clarinet named only on a reduced opening keeps its name and its transposition flag).

Cross-staff notes. A note whose head is drawn on another staff (a piano's upper voice on the bass staff) is pitched in the clef that staff starts with, and flagged (`"note"`): the score cannot show it on the other staff.

Two-staff parts. The score's part has `staves: 2`; its events, clef changes, directions and lines carry `staff`; the voices of the second staff are numbered from 5; a key or time both staves state is the part's, without a staff (MusicXML: no `number`). `staff` and `beams` are each optional on an event, so score.json written before has stayed valid. The writer writes `<staves>2</staves>`, clefs with `number`, and `<staff>` on every note, forward and direction. The evaluation already reads such parts; `test_two_staff_part_reads_back_through_the_evaluation` shows it compares the writer's two-staff part with itself as exact and reports a note moved to the other staff as one `staff` difference. Nothing in `scorista.eval` had to change.

## 4. Names and transposition

Names. The layout model finds text boxes with the role `instrument_name` and the staff they belong to (`assign_text_owners`); the strings would come from text.json, which only the generator writes. No OCR exists in the pipeline, so in the app every part name is unknown. The writer now names such parts "Part 1", "Part 2", ... (never an instrument). What a name would need: a text reader for the name boxes (short words and abbreviations, often with a flat sign: "B♭ Cl.", "Hn. 1"), and a matcher of abbreviations to full names; `names.name_key` knows only the string families (violin, viola, cello) and compares other names by their first word, which fails on "B♭ Clarinet 1" against "Cl." (first words "b" and "cl"). A field the layout lacks for this: none; text.json carries the strings.

Transposition. The pages print written pitch, and the score model holds written pitch. The rule now: the writer always writes, at written pitch, without a `<transpose>` element. A part whose name reads as a transposing instrument is flagged (`"transposition"`), and so is a score of five parts or more without names (any of them could be a clarinet or a horn; a quartet, a song or a piano trio has none). Why not refuse, as before: refusing loses all the music of the score for the sake of the playback pitch of a few parts, and the user who wants the notation back gets nothing. Written pitch is the faithful notation: opened in a notation program, every staff looks as printed. What is wrong is playback of the transposing parts (a B♭ clarinet sounds a tone too high) until the user sets the instrument; the flag says so. Writing a `<transpose>` element needs the instrument and its key, i.e. a read name.

## 5. Measured

### Orchestral scores rendered with full truth

Numbers of the final code (after the fix round below; reports `report-before.json` and `report-r2-after.json`). Six OpenScore orchestral movements, rendered by the generator with every staff shown (seed 1, Beethoven Op. 68/3 seed 2), 104 pages in total, and the song fixture `tests/data/layout_song.musicxml` (voice and piano on a braced pair of staves, one page, seeds 1 and 2): Bach BWV 1048/3 (11 staves, 18 pages), BWV 232/13 (8 staves, 5 pages), BWV 1049/2 (9 staves, 7 pages), Beethoven Op. 93/3 (18 staves, 17 pages), Op. 21/3 (18 staves, 20 pages), Op. 68/3 (17 staves, 37 pages). Each score is one document, through assembly (truth marks), stitcher and writer, against its source MusicXML with the transpositions removed (written pitch, what the pages print). Rows right: staves whose part is the truth's. Results under `$SCORISTA_DATA/tmp/orch/stitch/rendered/`.

Eight documents (six movements and two song renders), 21,755 notes, 10,121 part-bars, 1,773 staves.

| What the stitcher is given | Notes F1 before → after | Part-bars exact before → after | Staves in the right part | Staves in a wrong part with no flag on their system | Documents with the right parts / bars per part (after) |
|---|---|---|---|---|---|
| `truth`: truth layout with parts, truth text (names) | 0.650 → 0.994 (3 scores refused before) | 15.4% → 98.0% | (given) | (given) | 6 / 8 of 8 (the two songs: the truth layout has the piano as two parts) |
| `blind`: truth layout without parts, no text | 0.994 → 0.994 | 97.96% → 98.00% | 1,771 → 1,773 | 2 → 0 | 8 / 8 |
| `condensed`: resting staves hidden | 0.869 → 0.870 | 80.4% → 80.4% (every reduced system now flagged `"hidden staves"` or `"parts"`) | 1,215 → 1,217 of 1,398 | 2 → 0 (the piano again; 181 wrong, all in flagged systems, before and after) | 8 / 8 |
| `short`: last two staves of every system split off | 0.831 → 0.990 | 83.9% → 97.7% | 1,525 → 1,760 | 40 → 0 (13 wrong: 9 in `"parts"` systems, 4 in joined ones) | 6 / 3 |
| `fragments`: every staff a system of its own | 0.084 → 0.940 | 5.0% → 96.9% | 124 → 1,717 | 1,649 → 0 (56 wrong: 30 in `"parts"` systems, 26 in flagged joins) | 5 / 4 |

How to read it. `blind` is the case the app meets when the layout is right: the brace rule makes the songs' piano one part of two staves (6 → 8 documents with the right parts; the 2 staves "in a wrong part" before are the piano's left hand as a part of its own); the orchestral movements come out the same as before. `short` and `fragments` are the owner's failure: before, the split-off staves followed their system in time (F1 0.83 and 0.08); now they are joined. What is left there: in Bach BWV 1048/3 two real systems of a page were joined into one of 22 staves where every staff was alone (both systems' barlines coincide; flagged as a join), and systems with no barline inside and no bracket over the cut stay apart (flagged `"parts"`). `condensed` is where clefs alone cannot tell parts apart (most orchestral staves are treble): 13% of the shown staves land in a wrong part, every one of them in a system flagged as uncertain; there is no gain without names.

### The other task's orchestral pages, with the pipeline's own layout and marks

Task orch-pipeline rendered 52 orchestral pages with truth (a selection of pages of Beethoven Op. 21/1 with and without hidden staves, Bruckner 5/1, Haydn 104/1, Bach BWV 1049/1, the 20-staff fixture and an eleven-part Mozart-like cut of Op. 21/1 with two systems per page; A4 at 2480 px and 30 px per staff space, clean and damaged) and ran the pipeline on them (`$SCORISTA_DATA/tmp/orch/runs/before/`, ONNX models e033). Each page is its own document, compared with the same page through stitcher and writer from its truth (layout with parts, events, marks), `single_page` on. Songs are left out here (that reference has the piano as two parts). Reports: `$SCORISTA_DATA/tmp/orch/stitch/report-pages-{before,after}.json`.

| 52 pages | Notes F1 before → after | Part-bars exact before → after | Pages with the right part count |
|---|---|---|---|
| Truth marks, layout without parts | 0.981 → 0.981 | 4,787 → 4,787 of 5,100 (93.9%) | 52 → 52 |
| The pipeline's layout and marks | 0.579 → 0.595 | 2,964 → 2,850 of 5,100 (58.1% → 55.9%) | 16 → 19 |

Where it changed (predicted): better on the pages where the system box stopped short (Beethoven Op. 21/1 page 1, 17 + 1 staves: 18 parts instead of 17, +4 exact; Bach 1049 page 1, 9 + 8 + 1: +9; the Mozart-like page 2: +4 and +8). Worse on the pages where the layout put staves of two systems into one system box (the Mozart-like page 3, a box of 13 staves over a page of two 11-staff systems, and Haydn 104 page 3, 16 + 1 + 1 + 1 + 1 staves for a page of 13 parts): there the old code laid the leftover staves one after another in time and the new code joins them into the system they belong to, which then sounds with the box's merged system (−11 to −46 exact per page). Both outputs are wrong on those pages; the new one flags them (`"parts"`, contradicting clefs). The difference in exact bars is all on these six page variants. A merged box is not detected (section 7).

### Both fixes together: the page side (`fix/orch-pipeline` 5a1ee24, merged) and this stitcher

The same pages, read by the merged page side (run `$SCORISTA_DATA/tmp/orch/runs/final2/`, whose stage files the merged branch's `read_page` writes; the stitcher does not change them). Song pages are compared with the song's source MusicXML where the page holds the whole song (6 of the 9 song pages; the 3 pages of `song_guitare` hold only part of it and are not measured), since the truth layout has the piano as two parts. Reports `report-pages-r2-{main,pipeline-only,both}.json`.

| Pages, the pipeline's layout and marks | main (both old) | page fix only (stitcher of main) | both fixes |
|---|---|---|---|
| 52 orchestral: notes F1 | 0.579 | 0.936 | 0.936 |
| 52 orchestral: part-bars exact of 5,100 | 2,964 (58.1%) | 4,385 (86.0%) | 4,385 (86.0%) |
| 52 orchestral: pages with the right part count | 16 | 52 | 52 |
| 6 song pages: notes F1 | 0.668 | 0.661 | 0.942 |
| 6 song pages: part-bars exact of 138 | 63 (45.7%) | 61 (44.2%) | 119 (86.2%) |
| 6 song pages: pages with the right part count | 0 | 0 | 6 |
| The rebuilt Mozart page (`a4/mozart_like11/clean/0003`, 2 systems of 11 staves): notes F1, exact of 110 | 0.036, 41 (13 parts, systems 13 + 1 × 6) | 0.965, 109 (11 parts, 11 + 11) | 0.965, 109 |

With the page side's systems right, the stitcher's part rules change nothing on the orchestral pages (in order, every system full or flagged), and its joins are not needed there; the songs gain from the piano read as one part on two staves. With truth marks and the layout without parts the 6 songs go from 0.713 and 50% exact to 1.000 and 100%.

### The quartet numbers

| Measurement | Before (698e87d) | After |
|---|---|---|
| Rendered validation quartets, truth marks through assembly, stitcher and writer (`round_trip --mode marks-to-musicxml`, 18 scores, 595 pages) | F1 0.9872, 46,202 of 47,196 part-bars (97.89%) | F1 0.9872, 46,202 of 47,196 (97.89%) |
| The 70 real validation pages from the stored predictions of the final reader (`sa_models/real70-final/e033-best`) | F1 0.888, 4,604 of 6,336 (72.7%), as documented | the MusicXML of all 70 pages identical to before except the part names, which the comparison ignores: the same numbers |

The brief's 97.84% for the quartet round trip was not reproduced at 698e87d; that commit gives 97.89% both before and after. The real pages were not compared with their LEGATO MusicXML again: `scripts/pipeline_check/real_to_musicxml.py compare` stops at 698e87d because the guard (`realguard.read_real`) opens only the validation images, not the LEGATO MusicXML its manifest names. Instead, the old code's MusicXML of the 70 stored predictions was checked identical to the stored `page.musicxml` files behind the documented 0.888 and 72.7% (70 of 70), and the new code's MusicXML identical to the old one up to `<part-name>` (70 of 70).

### Fix round after the cross-review

The cross-review (`~/.cache/scorista-agents/orch-stitch/review.out.md`) reproduced silent errors; each now has a test in `tests/stitch/test_parts.py` that fails on the code before the round:

| Finding | Now |
|---|---|
| A quartet read as two systems of two staves (the largest in the document): two parts over six bars, no flag | Two full systems whose clefs or names differ may be joined (`test_quartet_split_into_two_halves_of_equal_size_is_joined`) |
| One box holding two quartet systems: eight parts, no flag | The fullest system is checked for a repeated clef and name sequence and flagged (`test_one_system_holding_two_quartet_systems_is_flagged`); it is not taken apart |
| Violin I and Violin II shown in turn on systems of three staves: Violin II's music in Violin I, no flag | A printed name or known part id contradicting the order is flagged also when the counts match (`test_violins_in_turn_on_systems_of_equal_size_are_flagged`); the music stays in the first violin's part, flagged |
| A dropped sounding staff of a named quartet: rests inserted silently | Every system with fewer staves is flagged `"hidden staves"` (`test_printed_names_confirm_hidden_staves`) |
| A cross-staff piano note: D3 written as B4, no flag | Pitched in the clef of the staff its head is on, flagged (`test_cross_staff_note_takes_the_clef_of_the_staff_it_is_drawn_on`) |
| A piano's key written on staff 1 only | A key or time both staves state is written without a staff (`test_braced_pair_is_one_part_on_two_staves`) |
| score.json of main no longer valid | `staff` and `beams` each optional (`test_score_without_staff_fields_still_validates`) |
| 40 parts, one known part id: 1.4 × 10¹¹ subsets | Partly known ids go through the same matcher (`test_partly_known_part_ids_are_matched_quickly`) |
| Solo followed by tutti joined | A full system never continues a smaller one above it (`test_solo_system_above_a_full_one_is_not_joined`) |
| Two reduced systems close together joined | Systems the page reader formed itself (`by` "model", no `flags`) are not joined (`test_systems_the_page_reader_formed_are_not_joined`); without that field the join can still happen, flagged |
| Solo systems with printed bars 1, 4, 7 joined into three parts | Differing printed bar numbers veto a join (`test_printed_bar_numbers_keep_solo_systems_apart`); this needs read text, which the app does not have |
| A barline moved 25 px survived every test | `test_a_moved_barline_keeps_systems_apart` |
| A split-off multi-bar rest with fewer barlines: three bars inserted | A lower system that only rests may show a subset of the barlines (`test_split_off_multibar_rest_is_joined`) |
| Barlines drawn per group as several objects at one x: not joined | Columns are counted once per position (`test_barlines_drawn_per_group_count_once`) |
| An organ's three-staff brace: three parts, no flag | Flagged (`test_organ_brace_over_three_staves_is_flagged`) |
| A clarinet named only on a reduced opening lost its name and its transposition flag | Names of a match that is the only one the evidence allows name their parts (`test_name_on_a_reduced_opening_names_its_part`) |
| Repeated system ids across pages lost a printed bar 20 | Joins are kept per page (`test_system_ids_repeated_on_another_page_keep_their_joins`) |
| The measurement script failed on a multi-bar rest | Barlines without crossings are dropped when splitting, and the column test skips them |

The join error rates of section 3 were measured again with the final code: unchanged (29 of 14,224 pairs, 238 of 248 fragments, 57 of 8,597 runs). The vetoes above make joins rarer; their own false-veto rate was not measured.

## 6. What the app should show

When the score carries a flag of kind `"parts"`: one sentence, and the bars to look at.

> Some systems show fewer staves than the score has parts, and Scorista could not tell for sure which instrument each staff is: check the parts in bars 12, 47 and 80.

When it carries `"hidden staves"` only: "Some systems show fewer staves than the score; Scorista took the missing parts as resting there (bars 12, 47). If a staff was missed, add it on the page." When it carries `"layout"` joins ("read as one system"): nothing beyond the page view, where the joined system is what the user sees. When it carries a `"layout"` flag "read one after the other" (neighbours that look like one system but were not joined; it names the page, not a bar): "On page 3 some staves may belong to the system above them; check that page." The `bar` of a flag is a bar index; the bar number to show is `bars[bar].number` of the score. When it carries `"transposition"`: "Notes are exported as printed; transposing instruments (clarinets, horns, trumpets) may play back at the wrong pitch until their instrument is set."

The service already returns these: `GET /project` gives `score_flags`, the stitcher's flags of the last MusicXML export, each with `kind`, `part`, `bar` (for `"parts"` and `"hidden staves"` the first bar of the system) and `detail`. The app shows none of them today (`app/src` does not read `score_flags`). The flags exist only after an export, since score.json is made there.

## 7. What is not done or not proven

- The generator cannot render pages that hide resting staves (every page with `hide_empty_staves` failed on Verovio's system divider, a glyph without a class), and Brahms Op. 45/1, Bruckner WAB 105/3b and Boulanger failed to render for other reasons. Hidden staves are measured by removing resting staves from the truth layout (`condensed`), not on real engravings of them. No orchestral score with a piano or harp rendered (Brahms Op. 45/1 has a harp and failed); the brace rule is measured on the song fixture (one page, two seeds) and on Bach BWV 232/13, whose brace joins two violin parts (kept as two parts).
- Joining relies on positions: barline columns, the gap, and the x of notes of one onset. Two different systems that agree on all of them would be joined (0.20% of neighbouring quartet systems would, section 3); each join is flagged.
- A layout system that holds staves of two real systems (the system box reaching into the next system: page `18` of the inspection, the Mozart-like page 3 and Haydn page 3 of section 5) is not taken apart: its staves become rows of the score and the two real systems sound together. Notes of one onset that stand at other x inside a system would show it, but on the 70 real quartet pages, read by the pipeline, that test fires between 20 of 840 neighbouring staves of genuine systems (2.4%, reading errors move onsets), so it is not used to split; it is used only, as a majority, to refuse a join.
- Without names the match of a reduced system rests on clefs, which in an orchestra are mostly treble: it is flagged rather than right.
- `names.name_key` does not match orchestral abbreviations to full names (section 4); untested beyond strings, since no text reader exists.
- Nothing was measured on real orchestral scans (none may be fetched), nor on the owner's file (not on the cluster).
