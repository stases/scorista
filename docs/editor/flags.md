# Which bars should say “to check”?

Measured. The new preview catches 601 of 725 wrong-note part-bars on 70 real scans (82.9%). It marks 689 of 6,344 exported part-bars (10.9%).

A part-bar is one instrument in one bar. Recall is the share of wrong reference part-bars caught. Workload is the share of exported part-bars marked.

| Pages | Wrong-note part-bars | Previous recall → new recall | Previous workload → new workload |
|---|---:|---:|---:|
| Haydn Op. 76 No. 2, 26 scans | 298 | 73.2% → 91.6% | 9.6% → 13.1% |
| Dvořák Op. 51, 44 scans | 427 | 59.5% → 76.8% | 6.6% → 9.6% |
| Both works | 725 | 65.1% → 82.9% | 7.7% → 10.9% |
| Damaged renders, 18 quartets | 210 | 61.0% → 97.1% | 8.8% → 16.2% |

My reading. Use the new setting. Of 200 additional reviews, 129 lead to a wrong-note bar. A tested setting reaching 96.0% pooled recall marks 63.6% of the score.

## What the baseline counts

Measured. At base commit `2f8189e`, each scan went through the epoch-33 ONNX reader and the published layout model on CPU. Each page was read alone and exported to MusicXML. The models folder was `layout-v1-reader-v2-a-e033`.

The previous preview showed `bar_duration`, `overlap`, and `empty`. Together they caught 472 wrong-note bars and marked 489. The editor already recorded more reasons. Showing every previous editor reason would catch 637 of 725 (87.9%) and mark 1,313 bars (20.7%).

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

The implementation uses the larger work, Dvořák, for its confidence thresholds. Pooling the two held-out predictions gives 588 of 725 caught (81.1%) at 670 reviews (10.6%). The 82.9% headline applies one fixed setting to both works.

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

The reader checks leave discarded duplicate marks out. The editor keeps its existing unused-mark and low-score findings alongside the more specific reasons.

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

Not tested. Rule discovery used both real works. Only the numerical confidence thresholds were held out for the recommended setting. Independent repertoire, full movements with carried state, and the user's preferred review budget remain unmeasured.

## Reproducing the measurement

Run the CPU job `jobs/flag_study.sbatch` from the checkout. Run `real-read` and `render-read` first. Use `compare` for the standard real MusicXML report. Run `real`, `render`, and `near` on their stage files. Real inputs, including XML, go through the two-work manifest in `realguard`.

The staging root is `$SCORISTA_DATA/tmp/night/side-flags`. Pictures and reports default to `$SCORISTA_LOGS/night/side-flags`. Set `FLAG_PICTURES` to choose another output directory. Run `PYTHONPATH=src python scripts/pipeline_check/flag_curve.py "$FLAG_PICTURES"` with that directory set.

The numbered sheets show the scan, detected marks and a comparator difference. Full-size crops are in `crops/`. The 1,246 crops also cover bars differing only in signs, ties or the initial meter. A missing cell has a labelled neighbouring crop when available.

`silent.csv` indexes every baseline note miss. `per-reason.csv` gives counts and rates at every threshold, alone and with the baseline. `settings.csv` gives both confidence-tuning directions and their render results. `folds.csv` gives the broader exploration in the figure. Confidence thresholds in the curve files are one minus the reader score. The `flag_` prefix identifies an existing editor reason. The study calls `staff_onset` by its evidence name, `onset_votes`.

Run the job with `verify` to repeat assembly and export. The curve script checks the hashes and selection when verification results are present.

Measured. A second assembly and export with the implemented checks produced identical MusicXML hashes on all 88 pages. The emitted review marks matched the measured selection on every part-bar.
