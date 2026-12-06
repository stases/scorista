# Identifying orchestral staves across pages

Measured. Assembled notes F1 rose from 0.5934 to 0.7992 across 315 rendered pages. All seven movements improved. The matcher identified 6,060 of 6,061 detected staff rows.

| Validation movement | Pages | Review | Printed names branch | New assignment and writer |
|---|---:|---:|---:|---:|
| Beethoven Op. 21/1 | 65 | 0.8483 | 0.8483 | 0.9287 |
| Beethoven Op. 21/2 | 22 | 0.8242 | 0.8242 | 0.9698 |
| Beethoven Op. 21/3 | 17 | 0.6639 | 0.8062 | 0.8435 |
| Beethoven Op. 21/4 | 33 | 0.7364 | 0.8120 | 0.9273 |
| Brahms Op. 98/1 | 105 | 0.6841 | 0.6841 | 0.7320 |
| Brahms Op. 98/2 | 17 | 0.1256 | 0.1256 | 0.6377 |
| Brahms Op. 98/4 | 56 | 0.3025 | 0.3025 | 0.7105 |
| All notes pooled | 315 | 0.5934 | 0.6085 | 0.7992 |

Measured. The three columns found 38,927, 39,918 and 52,425 notes. Each had 65,511 output notes against 65,682 expected. Exact part-bars rose from 23,677 to 29,058 of 35,600.

F1 counts a match on sounding pitch, onset, duration and grace status. It equals twice the matches divided by the combined reference and output note counts.

## Changing only staff identity

Measured. Giving predicted staves their true identities gains 0.1526 pooled F1 in the review pipeline. The three constant-roster movements gain zero. Their remaining losses have other causes.

| Movement | Predicted pages, guessed IDs | Predicted pages, true IDs | True pages, guessed IDs | True pages, true IDs |
|---|---:|---:|---:|---:|
| Beethoven 21/1 | 0.8483 | 0.8483 | 0.8659 | 0.8659 |
| Beethoven 21/2 | 0.8242 | 0.8242 | 0.8526 | 0.8526 |
| Beethoven 21/3 | 0.6639 | 0.8435 | 0.6650 | 0.8446 |
| Beethoven 21/4 | 0.7364 | 0.8529 | 0.7392 | 0.8577 |
| Brahms 98/1 | 0.6841 | 0.6841 | 0.7434 | 0.7434 |
| Brahms 98/2 | 0.1256 | 0.5938 | 0.6256 | 0.7801 |
| Brahms 98/4 | 0.3025 | 0.7079 | 0.6570 | 0.7870 |
| Pooled | 0.5934 | 0.7460 | 0.7398 | 0.8040 |

Measured. The table keeps each page arm's system grouping and bar decisions fixed. All four columns use the old writer and receive no text. On true pages, the builder sees the original cells and events with only the staff IDs removed.

Measured. Row accuracy counts detected staves. The score F1 denominator includes all reference notes. Each predicted middle line matched a distinct true line on the same page. The largest distance was 0.713 staff spaces. Only the part ID crossed into the oracle arm.

Measured. Three Brahms detector boxes combine successive systems. The same instrument recurs within each box. The old builder keeps the first reading of a duplicated part-bar. This leaves 64,940 notes with oracle IDs, against 65,511 with guessed IDs.

Measured. Directly setting or clearing IDs through the old public entry point reproduced 27 of the 28 score cells above. Clearing them also enables system joins. On true Beethoven 21/3 that path scored 0.1749, bringing the pooled true-pages/guessed-IDs corner to 0.7192.

My reading. That extra loss belongs to grouping. The fixed-system comparison isolates assignment. The review's 0.9167 is a mean over single-page comparisons against processed true pages. Its pooled page F1 is 0.8854. Neither uses the full OpenScore score as its reference.

## What the true pages lose

Measured. Supplying only the source MusicXML transposition to each true-page output raises F1 from 0.8040 to 1.0000. All 12,875 previously missed notes match. Every reference part in this panel has at most one distinct interval.

| Part kind | Notes lost to keyed interval | Notes lost to octave-only interval | Key metadata differences | Clef metadata differences |
|---|---:|---:|---:|---:|
| Flute | 0 | 0 | 1,105 | 0 |
| Oboe | 0 | 0 | 1,073 | 0 |
| Clarinet | 3,832 | 0 | 1,032 | 0 |
| Bassoon | 0 | 0 | 1,209 | 84 |
| Contrabassoon | 0 | 0 | 60 | 0 |
| Horn | 2,968 | 3,023 | 745 | 4 |
| Trumpet | 1,010 | 0 | 544 | 0 |
| Trombone | 0 | 0 | 207 | 0 |
| Timpani | 0 | 0 | 61 | 0 |
| Violin | 0 | 0 | 1,504 | 0 |
| Viola | 0 | 0 | 669 | 20 |
| Cello | 0 | 0 | 673 | 14 |
| Double bass | 0 | 2,042 | 587 | 0 |
| Total | 7,810 | 5,065 | 9,469 | 122 |

Measured. Key, clef and other causes each account for zero remaining missed notes in every row. The supplied true events already specify their written pitches. Key and clef metadata still change exact-bar results. Printed accidentals, ties and meter also enter that measure.

Measured. The review supplied events without links to marks or timed signs. The fallback mistook ordinary note accidentals for signatures and moved some opening signs to the bar end. The stitcher now uses the page assembler's sign ownership and onsets for these legacy pages. It retains the original events.

Measured. With true IDs and printed names from the true text, the revised writer scored 0.8637. Key differences fell to 56 and clef differences to two. This diagnostic gives the writer more information than the app receives.

## Following a reduced system

The opening system supplies the ordered roster when it shows the full ensemble. A later fuller system can supply missing rows. An anonymous box larger than the opening gives unreliable bracket and key evidence.

The recognizer checks the complete printed name and its owner. English, French, German and Italian aliases map abbreviations to instruments. Player numbers distinguish violin I and II. “a 2” means both players. “Vc. e Cb.” identifies a shared cello and bass line.

On export, a project with the revised reader rechecks older automatic labels from saved pixels and preserves manual corrections. Without the reader, previously verified labels remain usable.

An explicit name or part ID anchors a row. Three uniquely identified labels in the same increasing order can corroborate an abbreviated system on its first appearance. Shorter automatic readings retain the existing repeated-system check. Conflicting readings can leave a part unnamed.

A bracket or brace can narrow the candidate rows to an instrument family. Labelled neighbours locate that family when several groups share a shape. A confirmed keyboard brace keeps two adjacent staves together, subject to stronger name and ID evidence.

For each visible row, the dynamic program either takes the next available roster row or skips it. A skip leaves a resting part. The program retains the two highest-scoring distinct assignments at each step. This gives the exact two leaders without enumerating all subsets.

A compatible printed identity scores 16 points, family-group membership 4, clef 2 and written key 1. Contradictions subtract the corresponding weight. Missing evidence contributes zero. Order is mandatory. With equal staff counts, there is exactly one ordered assignment.

When the leaders differ by at most one point, the first differing staff keeps the higher slot. The system gets a `parts` flag. Its bar index identifies where to inspect. A clearly assigned reduction still gets a hidden-staves flag.

Measured example. Beethoven 21/3, page 3 shows 11 of the opening 18 rows. “Ob 1” and “Ob 2” identify roster rows 3 and 4. Exactly two opening rows precede them. This puts the two unread top labels on flute 1 and flute 2.

“Bsn 1” and “Bsn 2” identify rows 7 and 8. The bracketed strings occupy rows 14 through 18. The two clarinets, two horns, two trumpets and timpani receive rests. All eleven assignments agree with the position-matched IDs.

If an oversized box restarts the printed order, the matcher checks for repeated independent instruments on both sides. A cut must leave room for each reduction and preserve every observed bracket. The largest intervening staff gap breaks a boundary tie. A layout flag records the split.

## Playback pitch and conflicting evidence

The writer keeps the printed notes. It writes the sounding interval separately in MusicXML. Keyed A and B-flat clarinets, F/E/E-flat horns and B-flat/D/E/E-flat trumpets have explicit candidate intervals.

At least two named concert-pitch parts must corroborate the interval. A strict majority must agree at each signature change. The writer carries each signature until its next change. Conflicting signatures or any part or layout doubt withhold the interval for the score. On Brahms 98/2, the predicted layout needed splits. All 401 row IDs scored correctly, yet the writer withheld intervals. Its true-layout export with printed names scored 0.9748.

A named piccolo in an ordinary treble clef sounds one octave higher. Double bass and contrabassoon in an ordinary bass clef sound one octave lower. An explicit octave clef already moves the pitch. The writer requires compatible clefs throughout to add an instrument octave.

Measured. Beethoven writes the double bass with an ordinary bass clef and a downward octave interval. Brahms writes its octave in the clef. Applying both would lower the Brahms bass twice. The named C horns in these references sound an octave low. The printed “C Horn” alone leaves high versus low C unresolved.

Measured. Brahms 98/1 opens with one sharp in the concert parts and four flats in both E trumpets. The reference specifies a rising major third. Those signatures do not corroborate that interval. The A clarinets' rendered signatures agree for 432 bars, then coincide with the concert signature for nine bars. The source retains its A-clarinet interval.

My reading. A separately keyed brass staff, a keyless natural horn and a conversion discrepancy can all defeat a common-key check. These disagreements remain visible. The writer leaves these intervals unresolved.

## Tuning and held-out movements

Measured. Each fit tried bracket weights 4, 6 and 8, crossed with near-tie margins 0, 1 and 2. The objective was correctly assigned physical staff rows. Names, clefs and signatures retained their prespecified weights.

| Movements used to choose costs | Held-out movements | Correct rows | Correct rows in reduced systems | Held-out assembled F1 |
|---|---|---:|---:|---:|
| Beethoven 1, 3 and Brahms 1, 2 | Beethoven 2, 4 and Brahms 4 | 2,104/2,105 | 1,018/1,019 | 0.8319 |
| Beethoven 2, 4 and Brahms 4 | Beethoven 1, 3 and Brahms 1, 2 | 3,956/3,956 | 446/446 | 0.7775 |

Measured. All nine settings tied on each fit. Ties preferred the smallest bracket weight and a margin of one point, the weight of a key signature. Both fits selected 4 and 1. Only the positional evaluator sees true IDs.

Measured. The one incorrect row was staff 5 on Brahms 98/4, page 13. It went to clarinet 1 instead of clarinet 2. Its system received a `parts` flag. The other 1,464 rows of reduced systems matched. Full systems contributed 4,596 rows.

My reading. These splits test cost selection within two symphonies. The parser, repair rules, confidence checks and playable intervals were developed with access to validation findings. The folds share composers, instrumentation and engraver. They provide no independent estimate for a new symphony.

## Regression panels and smoke inputs

| Panel | Pages | Notes F1 before and after | Exact part-bars before and after | Changed part-bars |
|---|---:|---:|---:|---:|
| Rendered quartets, 18 scores | 595 | 0.9176 | 41,265/47,196 | 0 |
| Rendered songs, 20 scores | 56 | 0.8503 | 1,664/2,123 | 0 |
| Guarded quartet scans, two works | 70 | 0.8885 | 4,616/6,336 | 0 |

Measured. Every serialized part-measure matched after XML canonicalization, including unscored markings. This held against the review baseline and the printed-names branch. The changed part-bar list is empty for every work.

Measured. An intermediate rule trusted a five-row box in a quartet with 244 four-row systems. It changed 3,172 output part-bars and introduced differences in 219 previously clean reference part-bars. Another trial carried keys forward from uncertain row assignments. The final rule requires an identified larger roster for bracket and signature evidence. A later key is learned only on an identified staff. These guard failures informed the rule.

Measured. On Linux, the bundled engine with the original smoke models reproduced all four reference MusicXML files and all five symbol files byte for byte. With the optional printed-name reader installed, the five symbol files and the title-and-music export still matched byte for byte.

| Smoke input with the optional reader | Intended XML differences from the committed reference, in part order |
|---|---|
| Trio image | Names become Violin, Viola, Violoncello. |
| Quartet PDF | Names become Violin 1, Violin 2, Viola, Violoncello. |
| Orchestral image | Names become Fl 1, Ob 1, Cl 1, Bsn 1, Hn 1, Hn 2, Vln 1, Vln 2, Vla, Vc, Cb. Part 11 gains a downward octave. |
| Title-and-music PDF | Identical bytes. |

Measured. Removing those name replacements and the bass's transpose element makes the four XML trees equal. The bass keeps its written notes. Its interval has diatonic and chromatic zero and an octave change of −1.

Measured. The full CPU test suite passed 1,391 tests. Three slow rendering tests and three tests requiring PyTorch were skipped.

Not tested. There are no real orchestral scans in validation. The 70 guarded pages contain quartets. The panel has no piccolo. Its playback rule has a synthetic test. Coverage of the new multilingual spellings on damaged scans remains unmeasured. Mac hardware, Core ML and signed-app execution were outside this Linux reference run.

## Reproducing the comparisons

Use the CPU allocation in the supplied job. Run each mode after its inputs finish. The checkout needs the final layout-review prediction cache, the existing printed-name weights and the pinned validation renders. The real scan reader resolves each page and its MusicXML through the validation guard.

```sh
mkdir -p "$SCORISTA_LOGS/night/orch-parts"
for mode in cache labels corners fixed attribution before after original guards folds known smoke
do
    sbatch --wait -o "$SCORISTA_LOGS/night/orch-parts/$mode-%j.out" jobs/hidden_parts.sbatch "$mode"
done
```

The cache mode reassembles stored layout and symbol predictions. It runs the starting branch's name reader on the matching pixels. The labels mode repeats recognition with the revised vocabulary. Sealed split tables and sealed works are unnecessary.

The corners and fixed modes use the review stitcher at commit `08b4a1e`. The before mode uses the printed-names branch at `1aaaaf8`. Rendered comparisons use the review evaluator at `1e59dff5`. The guarded comparison uses the original real-page measure, one page at a time.

The attribution mode changes only the interval on the old true-page export. The known mode supplies the new writer with true pages, true IDs and printed instrument strings. The guards mode compares each output part-measure in both baselines against the final export.
