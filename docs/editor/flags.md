# Which bars should say “to check”?

The measurements below describe the **preview** and its original thresholds. The [December review of the correcting editor](../app/editor-v2/REVIEW-020.md) measures the separate queue in Review notes. In development a loose single tremolo stroke also counts as `unused_note_mark`. The editor checks faint attached tremolos and fermatas, competing noteheads and credible page-length warnings when the meter is missing. A tie across a system break is flagged at its starting bar. Whole-score notices stay out of the bar count.

Measured. With thresholds tuned on one quartet and tested on the other, the preview caught 588 of 725 wrong part-bars (81.1%). It flagged 670 of 6,344 exported part-bars (10.6%). A part-bar is one instrument in one bar.

We chose the rules after inspecting misses from both works. Only the two thresholds for uncertain noteheads and beams were held out. The in-sample result applies the shipped thresholds to both works, including the work used to tune them.

| Setting on the 70 real pages | Wrong-note part-bars caught (recall) | Exported part-bars flagged (workload) |
|---|---:|---:|
| Held-out thresholds, pooled across both works | 588 / 725 (81.1%) | 670 / 6,344 (10.6%) |
| In-sample, shipped thresholds | 601 / 725 (82.9%) | 689 / 6,344 (10.9%) |
| Previous preview | 472 / 725 (65.1%) | 489 / 6,344 (7.7%) |

My reading. With the shipped thresholds, 129 of the 200 additional reviews lead to a wrong-note bar. A tested setting reaching 96.0% pooled recall marks 63.6% of the score.

## What the baseline counts

Measured. At base commit `2f8189e`, each scan went through the epoch-33 ONNX reader and the published layout model on CPU. Each page was read alone and exported to MusicXML. The models folder was `layout-v1-reader-v2-a-e033`.

The previous preview showed `bar_duration`, `overlap`, and `empty`. Together they caught 472 wrong-note bars and marked 489. The editor already recorded more reasons. Showing every previous editor reason would catch 637 of 725 (87.9%) and mark 1,313 bars (20.7%).

Measured. The shipped thresholds have the following workload on each work and on the rendered controls.

| Pages | Wrong-note part-bars | Previous recall → shipped recall | Previous workload → shipped workload |
|---|---:|---:|---:|
| Haydn Op. 76 No. 2, 26 scans | 298 | 73.2% → 91.6% | 9.6% → 13.1% |
| Dvořák Op. 51, 44 scans | 427 | 59.5% → 76.8% | 6.6% → 9.6% |
| Damaged renders, 18 quartets | 210 | 61.0% → 97.1% | 8.8% → 16.2% |

Haydn reproduces 73% for the preview. The [M1 gate](../gates/M1.md) also reports 73.0% for rendered cells with injected mark damage. That experiment counted whether a cell had been damaged. This study counts whether its exported music is wrong.

The evaluator matches sounding pitch, onset, duration, and grace status, including missing and extra notes. A reference bar absent from the export counts as wrong. We used its part pairing and bar-column alignment. The stitcher's cell mapping connects a flag to the exported part and bar. Several findings in one part-bar count once.

There were 6,336 reference and 6,344 exported part-bars. Eight extra exported bars contribute to workload. Four exported part-bars had no layout cell. Three contained a note error and could receive no cell flag. Every page exported successfully. Notes F1 was 0.8885.

Full musical exactness is a separate endpoint. With single-page meter handling, the flags caught 475 of 1,538 non-exact bars before and 633 afterwards (30.9% → 41.2%). Ties, articulations, rests and signs count here. With the evaluator's default meter handling, 1,721 bars differed and the flags caught 475 → 634. The default comparison found 4,615 exact bars. [Evaluator definitions](../eval.md)

## Transfer between works

Measured. Each tuning run used all pages of one work and then applied the same thresholds to the other. The structural checks were fixed. For confidence, we searched pairs of maximum accepted scores for noteheads and beams, including disabling either check.

The recommended objective gives one caught wrong-note bar the value of four reviews. We maximized caught bars minus one quarter of marked bars, breaking ties towards fewer marks. The second objective chose the smallest workload reaching 95% recall on the tuning work.

| Thresholds tuned on | Objective | Maximum head / beam score | Tuning recall / workload | Other work recall / workload | Damaged render recall / workload |
|---|---|---|---:|---:|---:|
| Haydn | Four reviews per catch | 0.65 / off | 92.3% / 13.3% | 73.8% / 9.1% | 97.1% / 16.0% |
| Dvořák | Four reviews per catch | 0.50 / 0.35 | 76.8% / 9.6% | 91.6% / 13.1% | 97.1% / 16.2% |
| Haydn | Reach 95% in tuning | 0.85 / 0.88 | 95.3% / 15.7% | 79.2% / 16.8% | 97.1% / 16.5% |
| Dvořák | Reach 95% in tuning | 0.93 / 0.94 | 95.1% / 79.2% | 97.3% / 36.4% | 97.6% / 22.4% |

The shipped thresholds come from the larger work, Dvořák. In the held-out rows, Haydn contributes 273 catches and 304 reviews. Dvořák contributes 315 catches and 366 reviews.

![Recall versus review workload on the two held-out works and for individual reasons](flags-curve.png)

Measured. The left panel also allows other mark families and editor findings. Starting with the old preview, each step buys the most new catches per new review on the tuning work. Each step must add at least five catches there. Points use increasing workload budgets on that work. The right panel shows both works pooled. Each point adds one reason to the previous preview. The [per-reason curve data](flags-per-reason.csv) include both works separately and the damaged renders.

## Which reasons earn a review

Measured. Each row below uses only the named reason on the 70 real scans. The last column shows what it adds to the three old reasons. Rows overlap.

| Reason in the preview | Wrong-note bars caught / bars marked alone | Additional catches / additional reviews |
|---|---:|---:|
| `bar_duration` — voice ends at the wrong time | 468 / 476 | Already shown |
| `overlap` — one voice overlaps itself | 0 / 0 | Already shown |
| `empty` — no notes or rests read | 4 / 13 | Already shown |
| `repaired` — assembly chose a different tuplet reading to fill the bar | 48 / 53 | 48 / 53 |
| `no_head` — a stem lacks a notehead | 25 / 35 | 13 / 22 |
| `no_stem` — a notehead lacks its required stem | 68 / 90 | 18 / 38 |
| `staff_onset` — other staves place the same printed column on a different beat | 264 / 270 | 33 / 39 |
| `unused_note_mark` — an accidental or stem attaches to nothing | 124 / 139 | 30 / 45 |
| `weak_notehead` — reader score at most 0.50 | 39 / 45 | 24 / 30 |
| `weak_beam` — reader score at most 0.35 | 75 / 94 | 16 / 35 |

A `staff_onset` finding requires two other single-voice staves to agree within 0.6 staff spaces horizontally. A staff supplies at most one vote. Grace notes and whole-bar rests supply none. No peer can support the disputed onset. The mark identifies the first conflicting notehead in the cell.

The reader checks leave discarded duplicates out. When a specific finding covers a general one, its `also` field keeps the general reason code for counting. A confidence finding keeps the numeric reader score in `score`.

The editor shows one row per marked symbol, including pages saved with separate general and specific findings. Independent reasons about the same symbol share that row’s tooltip. Findings about the whole bar or a group of marks keep their own rows.

The scan tooltip shows “Check this bar” followed by the first stored reason selected for preview. Older projects show their stored tuplet repairs, missing stems and missing noteheads. These findings already pinpoint the same printed features. The three rows above show the additional wrong bars each catches. Opening the preview uses the saved findings directly.

## All 253 silent wrong-note bars

Measured. The baseline missed 80 Haydn bars and 173 Dvořák bars. All 253 were inspected on the scan with detected marks overlaid. The index records page, part, aligned bar, crop, comparator differences and every tested warning present at the audit cutoffs.

The first applicable difference groups were rhythm, voice or event count (131), alteration (74), octave (26), and other pitch (22). These counts partition the misses. The evidence groups below overlap. At the listed audit cutoffs, 92 misses had none of the recorded clues.

| What a check could see | Silent wrong-note bars with the clue | What the pictures or controls showed |
|---|---:|---|
| Weak accepted head or beam | 39 | Extra chord heads and uncertain beams can leave a bar's total duration intact. |
| A rejected detection | 18 | A separate reader pass retained scores from 0.02 to below 0.10. We excluded candidates whose box intersection covered at least 40% of its union with a same-family accepted detection. All six families added eight catches for 85 reviews beyond the recommended setting. |
| Beat disagreement or consecutive short bars | 41 | 33 had a beat disagreement. Eight had consecutive half-length bars despite agreement across staves. The latter rule added one hit beyond the recommended setting. |
| Head position or a large melodic excursion | 13 | Ten had a head centre at least 0.65 staff positions from its class. Three leapt seven diatonic steps away from both neighbours. The leap rule cost 70 reviews. |
| Below the normal quartet instrument's lowest pitch | 0 | This diagnostic supplied instrument identities from the known quartet order. The page reader generally lacks those identities. |
| Contradictory key evidence | 5 | Three had a signature with unexpected letter positions. Four had an isolated key change affecting a subsequent pitch. Two bars met both tests. |
| Beam geometry or a beam and flag on one stem | 9 | Eight had an attached beam at least 1.5 staff spaces thick. One had both beam and flag. These clues added two hits beyond the recommendation. |
| An unresolved tie | 22 | Showing the stitcher's unresolved-tie finding cost 346 extra reviews. It caught 187 additional full-exactness errors, including the 22 with wrong notes. |
| A variation between identical flanking bars | 0 | We required at least three events and exactly one differing event in the middle bar of the same staff row. |
| Other existing evidence | 69 with repaired timing or a missing head/stem | An unused accidental or stem also identified 30 misses. Groups overlap with the weak marks and beat disagreements above. |

My reading. On Dvořák page 19, the cello plays a run in treble clef. The reference sounds it an octave below the export. Across the work, 25 silent cello bars included an octave difference. A physically playable pitch and a smooth melody give little warning there.

Dvořák page 43 shows a different failure. Several staves agree on a short duration while four printed eighths are read as sixteenths. On Haydn page 22, visibly beamed figures recur while the exported reading introduces triplet durations. A timing repair is worth surfacing even when the repaired bar adds up.

## Exact-truth damage control

Measured. We used the first page of the first rendered variant of each of the 18 validation quartets. The expected notes came from the corresponding measures in the source MusicXML. Both layout and marks came from the damaged image. No truth layout entered inference.

Scores were sorted by ID. Even indices got full-resolution inked damage and odd indices got low-resolution inked damage. Each index seeded both the recipe and pixel effects.

| Fixed setting | Pages | Wrong-note bars caught | Part-bars flagged |
|---|---:|---:|---:|
| Full-resolution inked damage | 9 | 122 / 127 | 147 / 696 |
| Low-resolution inked damage | 9 | 82 / 83 | 91 / 776 |
| Combined | 18 | 204 / 210 | 238 / 1,472 |

Not tested. Independent repertoire, full movements with carried state, and the user's preferred review budget remain unmeasured.

## Reproducing the measurement

Run the CPU job `jobs/flag_study.sbatch` from the checkout. Run `real-read` and `render-read` first. Use `compare` for the standard real MusicXML report. Run `real`, `render`, and `near` on their stage files. Real inputs, including XML, go through the two-work manifest in `realguard`.

The staging root is `$SCORISTA_DATA/tmp/night/side-flags`. Pictures and reports default to `$SCORISTA_LOGS/night/side-flags`. Set `FLAG_PICTURES` to choose another output directory. Run `PYTHONPATH=src python scripts/pipeline_check/flag_curve.py "$FLAG_PICTURES"` with that directory set.

The numbered sheets show the scan, detected marks and a comparator difference. Full-size crops are in `crops/`. The 1,246 crops also cover bars differing only in signs, ties or the initial meter. A missing cell has a labelled neighbouring crop when available.

`silent.csv` indexes every baseline note miss. `per-reason.csv` gives counts and rates at every threshold, alone and with the baseline. `settings.csv` gives both confidence-tuning directions and their render results. `folds.csv` gives the broader exploration in the figure. Confidence thresholds in the curve files are one minus the reader score. The `flag_` prefix identifies an existing editor reason. The study calls `staff_onset` by its evidence name, `onset_votes`.

Run the job with `verify` to repeat assembly and export. The curve script checks the hashes and selection when verification results are present. After a run with `--no-pictures`, the sheet, tile and crop columns in the silent-bar index are blank.

Measured. After the sentence and editor changes, assembly and export reproduced the original MusicXML SHA-256 on all 70 scans and 18 damaged renders. Every part-bar kept its review selection. Both tuning directions, the fixed setting, and all 1,980 original per-reason measurements matched.

## What the musician reads

The examples use the first beat of the bar as beat 1. Simple meters count the printed beat unit. Compound meters such as 6/8 count dotted beats. The sentence counts in quarter notes when a part lacks a known meter or the beat unit changes inside the bar.

| Reason code | Previous sentence | Current sentence |
|---|---|---|
| staff_onset | This note starts at 3/8. Other staves read 1/4 at the same printed position. | This note starts on beat 2½. Other staves place it on beat 2. (4/4) |
| bar_duration | the bar lasts 1/2 of a whole note, its time signature or the other staves 3/4 | This bar lasts 2 beats. Expected 3 beats. (3/4) |
| bar_duration | voice 1 ends at 1/2 of a whole note; its marks end it at 3/4 | Voice 1 lasts 2 beats. The printed rhythm gives 3 beats. (3/4) |
| bar_duration | voice 2 runs past the bar | Voice 2 continues past the barline. |
| overlap | voice 1 has two notes sounding at once | Two notes in voice 1 overlap. |
| empty | no notes or rests read in this bar | No notes or rests were found in this bar. |
| weak_notehead | The reader scored this notehead 0.41. | Check this notehead against the scan. |
| weak_beam | The reader scored this beam 0.30. | Check the number of beams here. |
| low_score | the reader is unsure of this rest.quarter (0.32) | Check this rest against the scan. |
| unused_note_mark | This accidental belongs to no note: a note may be missing or wrong. | Check which note this accidental belongs to. |
| unused_note_mark | This stem belongs to no note: a note may be missing or wrong. | Check for a missing notehead at the end of this stem. |
| unattached | a slur whose start touches no note | Check the start of this slur. It does not meet a note. |
| unattached | a beam mark that no note, rest or sign uses | Check where this beam belongs. |
| layout | Page or system message stored in the layout | The checks pass through the stored message. New layouts use the sentences below. |

The following sentences come from reading the marks and the voices. Numbers and sign names are examples. For an unused stem or accidental, the specific attachment sentence takes precedence over the generic one.

| Reason code | Previous sentence | Current sentence |
|---|---|---|
| ambiguous | one glyph read as rest.half and as rest.quarter | Check this rest. The same sign has two possible readings. |
| unattached | a grace slash near no grace note | This slash has no grace note beside it. |
| ambiguous | two noteheads drawn over each other | Two noteheads appear in the same spot. Check the pitch. |
| position | a notehead between line and space (read 2, drawn at 2.5) | This notehead lies between a line and a space. Check the pitch. |
| ambiguous | a notehead touches two stems equally | Check which of these two stems belongs to the notehead. |
| unattached | a stem with no notehead at its end | Check for a missing notehead at the end of this stem. |
| unknown | a rest of unknown value | Check the length of this rest. |
| ambiguous | noteheads of two kinds on one stem | These noteheads share a stem but have different shapes. Check the chord. |
| no_stem | a black notehead without a stem | This notehead needs a stem. Check the note value. |
| ambiguous | two different flags on one stem | This stem has two different flags. Check the note value. |
| ambiguous | a diamond notehead on a stem: a half or a quarter | Is this diamond notehead a half note or a quarter note? |
| ambiguous | a half notehead with 3 beams or flags | The notehead shape and the beams or flags suggest different note values. |
| no_head | a stem whose end has no notehead | Check for a missing notehead at the end of this stem. |
| unattached | a flag on no stem | This flag has no stem. |
| unattached | a dot next to no note or rest | This dot has no note or rest beside it. |
| unknown | a clef on no staff line | Check which staff line this clef marks. |
| unattached | an accidental over an ornament, near no note | Check which note carries the ornament under this accidental. |
| unattached | an accidental attached to no note | Check which note this accidental belongs to. |
| unknown | accidentals before the first note that form no key signature | Check the opening accidentals. They do not form a standard key signature. |
| ambiguous | where the key signature ends and the note's accidentals begin | Check where the key signature ends and the first note’s accidentals begin. |
| ambiguous | an accidental before the first note: key signature or the note's | Does this accidental belong to the key signature or to the first note? |
| unknown | time signature digits in one row only | Only one row of the time signature is visible. Check the meter. |
| unattached | a digit that is not half of a time signature | Check whether this digit belongs to the time signature. |
| unknown | a time signature of 0 | The time signature appears to contain a zero. Check the meter. |
| unattached | a caesura after no note | Check which note comes before this caesura. |
| unattached | a fermata over or under no note | Check which note this fermata belongs to. |
| unattached | a tremolo stroke on no note | Check which note carries this tremolo stroke. |
| unattached | a tremolo beam between no two notes | Check which two notes this tremolo beam connects. |
| ambiguous | a tuplet number 3 without bracket or beam: read over the 3 notes nearest it | This tuplet has no bracket or beam. Check the group of 3 nearest notes. |
| ambiguous | a tuplet number 3 over a beam of 6 notes: read over the 3 it is centred on | Check which 3 notes under this beam belong to the tuplet. |
| ambiguous | a tuplet number 3 over a beam of only 2 notes | The tuplet says 3, but the beamed group looks too short. |
| unknown / unattached | a tuplet number 3 over no group of notes | Check which notes belong to the tuplet marked 3. |
| ambiguous / unattached | a tuplet number 3 over notes another number governs | Two tuplet numbers cover these notes. Check the grouping. |
| unattached | a beam without its stroke or curve: where it ends is unknown | Check the ends of this beam. |
| unknown | a cell standing for 4 bars without marks: read as a multi-bar rest | Check the multibar rest. This empty stretch was read as 4 bars. |
| unknown | 128 ways to read the bar's tuplets: too many to try, read as printed | Check the tuplets. The printed numbers allow too many rhythms to compare. |
| repaired | read 2 beamed groups without a number as triplets so that the bar adds up | To fill the bar, the reading treats 2 unnumbered beamed groups as triplets. |
| ambiguous | two columns at one time | Notes printed in different places start together. Check the rhythm. |
| ambiguous | voice 1 overlaps itself in time | Two notes in voice 1 overlap. Check their timing. |
| unknown | an event without a readable value | Check the duration here. The note or rest was given a quarter-note value. |
| repaired | read a 4 as 4 in the time of 6 so that the bar adds up | To fill the bar, the reading treats the tuplet marked 4 as 4 notes in the time of 6. |

### Page and system findings

| Reason code | Previous sentence | Current sentence |
|---|---|---|
| layout | a barline at x 600 is seen on 1 of 2 staves only; not used | Check for a missing barline 60% across the page. It was seen on 1 of 2 staves. |
| layout | five lines at y 300-380 without a staff box and joined to no staff; not read | Check for an omitted staff 30% down the page. A set of five lines appears on its own. |
| layout | 1 staff(s) found from their lines; the layout model gave them no staff box | Check the staff count. 1 staff was identified from the staff lines alone. |
| layout | a staff box at y 560-616 holds no five-line staff (a one-line staff?); it is not read | Check for an omitted part 50% down the page. There is no five-line staff pattern there. |
| layout | the layout model split a system that a line or bracket joins | Check the system grouping. A line or bracket joins these staves. |
| layout | the layout model joined two systems; a system divider stands between them | A divider suggests these staves belong to separate systems. |
| layout | the layout model joined staves that no line joins and whose barlines do not align; split | Check the system break. These staves have barlines that do not line up. |
| layout | the left line stops between these staves and the gap is wider than inside the system; the layout model joined two systems; split | Check the system break. The left line stops here and the gap widens. |
| layout | unresolved: the left line stops between two staves of this system, but neither the barlines, a divider nor the gap tell two systems apart | Check whether a new system begins where the line joining the staves stops. |
| layout | staves joined only by their barlines, which align | Only the aligned barlines suggest these staves belong to one system. |
| layout | no system box of the layout model holds these staves | Check which staves belong together in this system. |
| layout | the staves of this system have different numbers of bars: [2, 3] | Check the barlines. Bar counts from the top staff down are 2, 3. |
| layout | the layout model saw staves it was unsure of; none could be read | Check the staff lines. No staff on this page could be read. |
| layout | a short stretch without notes before a repeat sign is read as a bar | Check the short empty bar before a repeat sign. |
| layout | the layout model saw this page at 2.0 px per staff space and it is too large to read in tiles (90); staves may be missing | The staves are small on this page. Check for missing parts. |
