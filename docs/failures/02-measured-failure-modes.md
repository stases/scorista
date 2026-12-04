# Failure modes on the real scans, measured against the music

On the 70 real validation pages the reader gets 60% of noteheads at the right staff position against 99% on the clean engraving of the same pages; it finds only 3 to 35% of the expected accidentals, key signatures, flags and hairpins, and paints ledger lines and ties onto the staff lines.
Most of the notehead damage comes from the crisp, ragged bilevel texture of the scan: a light blur of the scan before reading brings correct noteheads from 63% to 92%. The missing accidentals, key signatures and flags do not come back with blur; they are a glyph-shape and weight gap, and no existing degradation reproduces them.
Of the existing degradations, the branch preset `engraved_full` matches the real error pattern best (rank correlation 0.80), then ragged threshold (0.64) and noise (0.57); geometry, JPEG, paper, bleed-through, specks and thin strokes change almost nothing.

Words used: a *staff space* (sp) is the distance between two staff lines. A *bar* is the music between two barlines on one staff. A *staff row* is one instrument's staff in one system (a system is one line of the score, four staves here). The *clean twin* is LEGATO's MuseScore engraving of the same page, with the same system breaks, at 1024 px wide (about 7 px per staff space). *Expected* counts come from the page's MusicXML, *predicted* counts are reader boxes with score >= 0.25.

## The table

761 staff rows that both models read in all three versions of a page (measured). "Clean render" is the reader on 30 of our generator's validation pages at 30 px/sp, with exact labels (measured, recall at IoU >= 0.5, 0.3 for thin classes).

| class | expected | scan, full res | scan, 1024 px | clean twin | scan / twin | clean render recall | scan predictions under 0.25 |
|---|---|---|---|---|---|---|---|
| notehead | 16,458 | 15,471 | 17,315 | 16,612 | 0.93 | 1.00 | 20% |
| rest | 2,463 | 1,101 | 1,434 | 1,628 | 0.68 | 1.00 | 63% |
| accidental (in the bar) | 1,803 | 624 | 469 | 1,816 | 0.34 | 1.00 | 48% |
| key-signature accidental | 1,374 | 55 | 52 | 1,262 | 0.04 | (with accidental) | 28% |
| clef | 762 | 408 | 654 | 750 | 0.54 | 1.00 | 26% |
| time-signature digit | 58 | 19 | 10 | 61 | 0.31 | 1.00 (n = 16) | 85% |
| stem | 15,587 | 2,875 | 2,763 | 56 | 51 | 0.01 | 34% |
| beam | 4,964 | 4,986 | 5,057 | 5,893 | 0.85 | 0.66 | 42% |
| flag | 1,574 | 253 | 229 | 1,675 | 0.15 | 1.00 | 48% |
| augmentation dot | 466 | 326 | 226 | 514 | 0.63 | 1.00 | 25% |
| slur | 2,605 | 2,505 | 3,106 | 3,264 | 0.77 | 1.00 (slur + tie) | 40% |
| tie | 677 | 1,921 | 552 | 880 | 2.18 | | 71% |
| ledger line | 4,905 | 9,928 | 4,954 | 6,066 | 1.64 | 0.98 (precision 0.74) | 46% |
| staccato | 3,685 | 2,456 | 2,331 | 3,248 | 0.76 | 1.00 | 10% |
| accent | 376 | 280 | 363 | 446 | 0.63 | 1.00 | 13% |
| dynamic letter | 1,646 | 2,115 | 1,943 | 2,357 | 0.90 | | 15% |
| hairpin (cresc./dim. wedge) | 334 | 11 | 173 | 259 | 0.04 | 0.99 | 39% |
| tremolo stroke | 130 | 0 | 0 | 20 | 0 | 0.88 | |
| all classes | | | | | | | 38% (twin 10%) |

Counts are not matches: an extra box and a missed one cancel in a count. Noteheads are therefore also matched by sequence (next table). Figure: `$SCORISTA_LOGS/failures/measure/figures/per_class_ratio.png`.

Noteheads, matched bar by bar by edit distance (3,581 bars that are reliable and segmented in all three versions, 13,849 expected noteheads; measured):

| | scan, full res | scan, 1024 px | clean twin |
|---|---|---|---|
| right position | 60.2% | 90.4% | 99.0% |
| wrong position | 24.4% | 6.1% | 0.5% |
| missed | 15.4% | 3.5% | 0.5% |
| extra (per expected note) | 9.6% | 8.5% | 1.1% |
| bars with every notehead right | 26% | 64% | 94% |

## Failure modes, ranked by what they cost

1. **Noteheads one step too high (reader).** Measured: 24.4% of noteheads get a wrong staff position on the full-resolution scans. Half of these (1,656 of 3,373) are exactly one staff space too high (+2 positions); a note on the middle line is read on the line above. The error grows from the bottom of the staff to the top: 3% at position -4 (bottom line), 29% at 0, 38% at +4, 47% at +6. Seen in `crops/wrong_position_*_S.png`. It is not the staff-line fit: refitting the lines with a comb fit changed wrong positions from 23.5% to 24.6% (5,301 bars). It is the texture: the same scans blurred by 0.08 sp drop it to 5.6% (20 pages, 1,160 bars).
2. **Noteheads missed.** Measured: 15.4% on scans, 0.5% on the twin. Haydn 23%, Dvořák 9%. Blur brings it to 2.7%.
3. **Duplicate noteheads.** Measured: 69% of the extra noteheads on scans sit on top of another predicted notehead (IoU > 0.3) with a different position. The position is part of the class, so class-aware NMS keeps both. Judgement: this is a symptom of 1, and also a pipeline choice (class-agnostic NMS for noteheads would remove it).
4. **Ledger lines painted on staff lines.** Measured: 4,172 of 15,102 ledger-line boxes lie inside the staff, where no ledger line exists; one or more in 33% of scan bars, 2% at 1024 px, 0% on the twin. Ledger lines overall: 2.0 times the expected count. Seen in `crops/ledger_in_staff_*_S.png` and `debug/dbg_Haydn_Op76No2_p005_320_S.png`.
5. **Ties along staff lines (the "long false boxes").** Measured: 1,481 tie boxes wider than 4 sp and thinner than 1 sp lie on the staff, against 271 on the twin; 16% of scan bars have one (1.8% at 1024 px). Ties overall 2.8 times expected. They track thickness variation along the lines (below). Seen in `crops/tie_on_line_*_S.png`.
6. **Accidentals, key signatures, flags gone.** Measured: accidentals 0.35 of expected, key signatures 0.04, flags 0.16, also at 1024 px (0.26, 0.04, 0.15), while the twin has 1.01, 0.92, 1.06. Blur does not help (accidentals 0.30 to 0.15, flags 0.15 to 0.08). Seen in `crops/key_signature_missed_0_S.png` against `..._C1k.png`: the heavy engraved flats sit fused in thick staff lines and are not boxed at all. Judgement: the old engraved glyph shapes and weight are outside what the reader saw (DeepScores, modern fonts).
7. **Rests.** Measured: the reader misses 8th rests even on the clean twin (53% found) and 16th rests (0%); on scans 8th rests 29%, quarter 64%, whole rests 24% (twin 94%: the whole rest hangs from a thick line and merges with it).
8. **Clefs and hairpins.** Measured: clefs 0.54 of expected (Haydn misses 78% of system-start clefs, Dvořák 26%); hairpins 0.03. Both come back with blur (clefs 0.94, hairpins 0.51).
9. **Stems: not a scan problem.** Measured: the reader finds 1% of stems on clean renders and 0.4% on the twin; it finds more on scans (18%) because scan stems are thick. The cause is the training data, as the brief said.
10. **Layout: one bar too few per staff row.** Measured: bar count right in 65% of staff rows on scans, 75% at 1024 px, 94% on the twin; every wrong row has exactly one bar too few (380 rows). In 128 rows where the prototype's barlines are right, about half have a bar with no box (mostly in the middle of the row) and half have two bars merged into one box. Staves are found (1,112 of 1,120). On the clean twin the layout model misses 26% of the staves (297 of 1,120), a separate failure on small MuseScore pages.
11. **Scores collapse.** Measured: 38% of reader predictions on scans score under 0.25 (median 0.34), 27% at 1024 px, 10% on the twin (median 0.82). On the twin most classes peak at 0.8-0.9; on scans rests, accidentals, beams, flags, slurs and ties have no peak at all, they decay from 0.1 (`figures/score_calibration.png`). Noteheads keep a weak peak at 0.85.

## What in the picture drives which error

Per bar of the full-resolution scans (5,304 reliable bars; Dvořák 3,466, Haydn 1,838), 15 local properties were measured from the image (definitions in the appendix) and related to each error type: error rate by quintile of each property (`out/relate/quintiles.csv` in the scratch folder, `figures/quintiles.png`) and one gradient-boosted classifier per error type, cross-validated by page, ranked by permutation importance (drop in ROC AUC).

| error (share of bars where it can occur) | AUC | strongest properties, measured effect bottom to top quintile |
|---|---|---|
| tie along a staff line (16%) | 0.78 | thickness variation along the lines 2% to 30%; edge roughness 4% to 25%; edition (Dvořák 23%, Haydn 3%) |
| ledger line inside the staff (33%) | 0.74 | staff-line thickness: thin lines worse, 49% at 0.15-0.21 sp to 13% above 0.28 sp; thickness variation 16% to 46%; roughness 26% to 39% |
| notehead wrong position (50%) | 0.70 | notes per staff space of width 11% to 25% of notes; ink density 16% to 23%; ink fused with lines 14% to 22% |
| notehead missed (34%) | 0.70 | edition (Haydn 23%, Dvořák 9% of notes); specks (top quartile 24% against 13%); skew 12% to 21% |
| extra notehead (27%) | 0.73 | ink density 7% to 12%; fusion 7% to 12%; beams and ledger notes present |
| accidental missed (72% of bars with one) | 0.77 | ledger notes present; edition; ink density 50% to 85%; fusion 56% to 83% |
| flag missed (85%) | 0.72 | edition; fusion and ink density top quintile 94% and 97% |
| dot missed (48%) | 0.68 | staff-line thickness 31% to 80%; ink density 25% to 78% |
| clef missed (45% of first bars) | 0.82 | edition (Haydn 78%, Dvořák 26%); place on the page |
| rest missed (74%) | 0.58 | weak: top quintile of fusion and ink 85% |
| layout bar count wrong (30% of rows) | 0.86 | bar width: 64% wrong under 17 sp per bar, 8% over 30 sp; cello row 52% against 22% |

What this says (judgement): within the scans the local properties explain only part of the errors (AUC 0.58-0.86), and the edition (two works, two engravers and scanners) is always among the top features. The strongest single lever is not in the table because it hardly varies between bars: the bilevel, ragged edge texture. Removing it with a 0.08 sp blur fixes most notehead, ledger, tie, clef and hairpin errors (20 pages, measured):

| 20 pages, 1,160 reliable bars | right position | wrong | missed | bars with ledger in staff | bars with tie on line | clef | accidental | flag |
|---|---|---|---|---|---|---|---|---|
| scan, full resolution | 63.1% | 22.7% | 14.2% | 26.6% | 7.4% | 0.52 | 0.30 | 0.15 |
| same, blur 0.08 sp | 91.6% | 5.6% | 2.7% | 0.3% | 0.4% | 0.94 | 0.15 | 0.08 |
| same, area-downscaled to 14 px/sp | 68.3% | 20.5% | 11.2% | 24.6% | 6.4% | 0.57 | 0.37 | 0.22 |
| same, area-downscaled to 7 px/sp | 88.9% | 8.2% | 2.9% | 5.8% | 3.4% | 0.78 | 0.48 | 0.25 |
| clean twin | 99.1% | 0.6% | 0.3% | 0.0% | 5.6% | 1.00 | 0.99 | 1.09 |

So a degradation must reproduce, in order: ragged bilevel stroke edges with thickness that varies along each line (drives positions, ties, ledgers); heavy glyphs fused with thick lines (drives accidentals, flags, dots, rests); dense bars. Blur at test time is also a cheap fix to try for the notehead modes (judgement; it would cost accidentals and flags).

## Which existing degradation reproduces the real damage

Probe: 30 rendered validation pages (4 scores) with exact labels, scaled to 30 px/sp, each degradation alone at three strengths, the reader on the true staff lines carried through the damage, the layout model on the page (1,920 runs, measured). Each degradation's error pattern is the change of the predicted-to-true count ratio per class (13 classes, stems left out) plus the change of notehead wrong-position, missed and extra rates, against the undamaged page. The real pattern is the same quantities, scan against clean twin. Similarity is Spearman's rank correlation of the two 16-number vectors; "size" is the vector's length (under 0.3: the degradation barely changes the reader). Best strength per degradation; full list in `out/probe/probe.json`, figure `figures/probe_similarity.png`.

| degradation (best strength) | rank corr. | size | notehead wrong / missed / extra change | verdict (judgement) |
|---|---|---|---|---|
| branch preset `engraved_full` (3 seeds) | 0.79-0.80 | 2.7-3.3 | +30-35 / +12-14 / +9-10 points (real +24 / +15 / +9) | best model of the damage; reproduces the one-step-up shift (+2: 1,186-1,321 of the wrong positions), hairpins, excess ledgers, layout bars right 0.81-0.86 |
| ragged threshold (field noise 35 then threshold, branch) | 0.64 | 0.53 | +16 / +2 / +9 | reproduces the +2 shift (879 of its wrong positions) and nothing else; the core of the preset |
| Gaussian noise sigma 15 | 0.57 | 1.37 | +22 / +3 / +8 | same +2 shift, plus rest loss; real scans have no grey noise, so judged a proxy for edge roughness |
| blur 0.12 sp | 0.54 | 11.7 | +28 / +23 / +6 | harmful at this strength: wrong positions are +-1 (not +2), accidentals -4.7 log, dots, staccato, ledgers wiped out |
| noise sigma 40 | 0.53 | 17.2 | +53 / +96 / 0 | harmful: misses almost every notehead |
| threshold at 100 | 0.47 | 0.10 | +4 / 0 / +2 | barely changes anything |
| thinning 0.1 sp (branch) | 0.39 | 11.2 | +77 / +65 / +5 | harmful: the layout model finds no staff at all |
| ink spread 0.15 sp (branch) | 0.32 | 5.4 | +1 / +1 / +14 | partly useful: the only one that lowers accidentals (-0.43) and flags (-0.45) a little, but kills dots and staccato (-2.5, -1.3) |
| heavier engraving (painted staff lines 0.30 sp, stems, ledgers) | 0.11 | 0.41 | +6 / +1 / +6 | makes stems detectable (+4.9 log), a little +2 shift; otherwise little |
| holes, specks, speckle, motion blur, paper, JPEG, exposure >= 0.6, bleed-through, thin strokes | -0.6 to 0.48 | <= 0.5 | ~0 | useless for training the reader at these strengths |
| rotation, bend, perspective, warp | -0.6 to -0.2 | <= 0.1 | 0 | no effect on the reader here, because it reads on the true staff lines; rotation 2 deg drops layout staff recall to 0.40 (partly my axis-aligned staff-box test) |

Real failure modes that no single existing degradation reproduces at a realistic strength (measured: best same-direction effect among degradations that do not wreck the page):

- accidentals and key signatures lost (real -1.5 log ratio; preset -0.13; only blur 0.12 sp and noise 40 go further, by destroying everything);
- flags lost (real -1.9; preset -0.03);
- clefs lost (real -0.6; preset -0.06) and whole rests lost (scan 24% found);
- ties along staff lines (real tie count x2.8; preset curves +0.23 log);
- the score collapse for rests, accidentals, beams and flags (real share under 0.25 up by 0.33-0.45; preset 0.10-0.23);
- one bar too few per layout row at the real rate (real 94% to 65%; preset 100% to 82%);
- dense bars: the probe's rendered pages are less dense than the Eulenburg scans (noted by the scan-look study), and notes per staff space is the top driver of wrong positions.

Judgement: the missing ones share a cause the pixel degradations do not touch: engraved glyph shapes (flats, sharps, flags, clefs, rests of 19th-century plates) drawn heavy and fused into heavy staff lines. That calls for render-time changes (other music fonts or glyph outlines thickened per symbol, heavier staff lines through glyphs) more than for pixel damage, plus patchy line thickness for the tie and ledger modes.

## What is weak in this method

- Counts, not matches, for every class except noteheads. A miss and a false box in the same row cancel. Row "exact" shares are in `out/summary.json`.
- The clean twin is a different engraving (MuseScore, modern font) at 7 px/sp, not the scan's engraving at full resolution. "Scan against twin" therefore mixes scan damage, engraving style and resolution. The 1024 px scan column separates resolution from the rest, the blur test separates texture from shape; nothing here separates engraving style from scan damage for accidentals and flags. The layout model misses 26% of the twin's staves, so the common rows are 761 of 1,120.
- Expected counts are exact only for what MusicXML states. Unreliable: dynamics (printed letters versus the transcriber's choice; "dim." contains an m the reader boxes), beams (DeepScores beam units; the twin shows 1.19 times my count), ledger lines (chords of a second; the twin shows 1.24 times), slurs and ties at system breaks, tremolo strokes. Bars with two voices, backups, grace or cue notes, hidden notes, clef changes inside the bar, tremolo or arpeggio marks (3.9% of bars) are left out of the notehead sequence; the derived positions agree with MuseScore's own note positions in every bar (0 disagreements).
- Rows need the geometry prototype to find exactly four staves per system (68 of 70 scan pages). Bars need the layout model's or the prototype's bar count to be right (1,007 of 1,088 scan rows).
- Picture properties vary little within the scans; the two works are two editions and two scans, so edition, staff space in pixels and roughness are confounded. Permutation importance among correlated features is unstable; the quintile tables are the more robust reading.
- The probe reads on true staff lines (no line-fit errors), starts from 15 px/sp renders scaled up to 30 px/sp, applies one step at a time (only the preset combines them), and paints heavier engraving onto lines, stems and ledgers instead of rendering it (glyphs are not heavier). The similarity is a rank correlation over 16 numbers; differences under about 0.2 are noise (judgement; the three preset seeds spread by 0.01).
- The staff-line fit of the pipeline deviates from a comb refit by more than 0.5 sp somewhere on 8% of scan staves (measured on 1,122 staves); this did not change notehead results.

## Appendix

### How the expected counts were derived (from each page's MusicXML, a MuseScore 3.6 export)

- Systems start at the first measure and at every `new-system` or `new-page` print; every system has the four parts as staff rows (all 70 pages).
- Notehead: every `note` with a `pitch`, not grace, not cue, not `print-object="no"`; head type from `type`.
- Staff position: diatonic step of the pitch minus that of the clef's reference pitch (G4, F3, C4, shifted by `clef-octave-change`) plus 2 x (clef line - 3), with the clef in force at that note. Cross-check: MuseScore writes `default-y` per note; it is a constant offset per staff row from the derived position, and no note in any of the 6,336 bars disagrees with that offset by more than a quarter step. No octave lines occur on these pages.
- Sequence per bar: chords in onset order, each chord's notes from the lowest; predicted noteheads ordered by x, those within 0.5 sp in one column, ordered from the lowest. Positions beyond +-12 become the reader's "above" and "below" tokens. Edit distance with unit costs gives right, wrong-position (substitution), missed (deletion) and extra (insertion) counts.
- Rest: every visible `rest`; accidental: every `accidental` element of a counted note; clef: one per staff at a system start plus each clef element later; key signature: |fifths| accidentals at each system start, at a key change the new |fifths| plus cancelling naturals; time signature: one glyph per digit where a `time` element stands; stem: one per chord of half or shorter; flag: one per chord of an eighth or shorter without `beam`; beam: one per `begin` or hook at any level; dot: every `dot` of every counted note; tie: every tie start plus a half tie at a system start; slur: every start plus a stop whose start is in another system; dynamic letters: the letters p, m, f, s, z, r of each `dynamics` child; ledger lines: per chord, for its outermost notes beyond +-6.
- Reliable subset for the sequence: 6,090 of 6,336 bars (excluded: backup 104, hidden notes 83, tremolo 62, grace 43, arpeggio 35, two voices 31, forward 7, clef change inside the bar 2).

### Rows, bars and assignment

The geometry prototype (as on main) finds the staves on each image scaled to 16 px/sp; when it finds 4 x systems staves they are the staff rows in page order. The pipeline of main then runs unchanged: layout model at 9 px/sp, staff boxes with score >= 0.5, the prototype's lines inside them, the reader on 400 px strips at 20 px/sp, class-aware NMS 0.7. Bars of a row: the layout model's bar boxes (score >= 0.5, duplicates merged) when their number is right, else the prototype's barlines when theirs is; a symbol goes to the bar that holds its box centre. Scan rows segmented: 1,007 of 1,088 (708 by the layout model, the rest by the prototype).

### Picture properties (per bar, full-resolution scan, ink = grey < 128)

staff-line thickness (median vertical run through the fitted line centres where the run is under 0.6 sp; scan median 0.27 sp); thickness variation along the lines (coefficient of variation of those runs; 0.23); fusion (share of line samples whose run is 0.6 sp or more, ink of a symbol merged with the line; 0.14); line breaks; edge roughness (rms of bare line edges around a one-space running median; 0.023 sp); ink density in the staff band +-1 sp (0.30) and in the 4 sp above and below; specks (components under 0.03 sp^2 per 100 sp^2); skew and bend of the middle line over the bar; spread of the four line gaps; distance to the page edges; staff space in pixels; and from the MusicXML notes per staff space of width, beams, slurs, ties, ledger notes, chords, text, accidentals, first bar of the system.

### Probe details

Pages: 8, 7, 7, 8 pages spread over the four validation scores of `rendered/m1-first-v2`, title pages skipped. Strengths in sp at 30 px/sp: blur 0.03/0.06/0.12; motion blur 0.1/0.25/0.5; noise 5/15/40 grey levels; JPEG 70/40/15; exposure contrast 0.8/0.6/0.4; paper (tone, shade) 0.95/0.05, 0.9/0.15, 0.8/0.3; threshold 100/160/220; thin strokes 10/40/160 spots per Mpx, radius 0.3 sp; speckle 0.0001/0.0005/0.002; bleed-through 0.05/0.12/0.25 (next page); rotation 0.5/1/2 deg; bend 0.002/0.006/0.012 of the width; perspective 0.002/0.004/0.008; branch steps from commit ac52d54 of `m1/scan-look`, imported read-only: ragged threshold (field noise 10/20/35, scale 0.1 sp, then threshold 128), ink spread 0.04/0.09/0.15, thinning 0.03/0.06/0.10, holes 25/100/400 and specks 2/10/50 per 1000 sp^2, warp fan 0.2/0.5/1.0 deg with bends 0.05/0.1/0.2 sp, the `engraved_full` preset with seeds 1-3; heavier engraving painted from the true geometry (staff lines 0.15/0.22/0.30 sp, stems 0.14/0.18/0.24, ledgers 0.15/0.20/0.27). The clean baseline: noteheads 99.9% recall and precision, stems 1.4% recall, beams 66% recall, ledger precision 74%; layout staves and bar counts all right.

### Where things are

- Images: `$SCORISTA_LOGS/failures/measure/` with `crops/` (three worst scan bars per failure type, each next to the same bar of the clean twin; boxes with score >= 0.25, noteheads red with their position, extra noteheads magenta, fitted staff lines green, expected and predicted positions in the header), `figures/`, `probe_samples/` (a crop of every probe variant), `debug/` (the crops used to check the matching and the line fit).
- Scripts and intermediate files: the task's scratch folder `scorista-agents/failures/measure/` in the user cache: `scripts/expect.py` (MusicXML expectations), `infer.py` (both models on the three versions), `frame.py` (rows, bars, edit distance), `props.py`, `relate.py`, `refit.py`, `infer_res.py`, `probe.py`, `probe_analyse.py`; results in `out/` (`summary.json`, `relate/`, `probe/probe.json`, `inside.json`).
- Jobs ran on `delta`, one GPU at a time: inference (314003), probe (314048), CPU jobs for properties, refit and resolution variants.
