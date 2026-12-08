# Reader run 3: result and what the investigation found

Date: 2026-12-08. State: all six investigators and both verifiers have reported; a recompute with the newer pipeline and two verifiers still run. This page is updated when they finish. The app keeps the current reader (`reader-v2-a`); nothing was swapped.

## Result

Two readers were trained for 30 epochs on quartets, songs and orchestral scores: `reader-v3-b` started from the current reader, `reader-v3-b-scratch` from generic weights. Neither is better through the whole pipeline, and both are worse on real quartet scans.

| Test set (notes F1, whole pipeline) | Pages | Current reader | `reader-v3-b` | From scratch |
|---|---:|---:|---:|---:|
| Real quartet scans | 70 | 0.899 | 0.870 | 0.839 |
| Rendered quartets | 669 | 0.956 | 0.951 | 0.955 |
| Rendered songs | 468 | 0.560 | 0.572 | 0.569 |
| Rendered orchestral scores | 315 | 0.452 | 0.453 | 0.452 |

Source: `$SCORISTA_DATA/runs/reader-v3/reader-v3-b-scratch/RESULT-3way.md`. On its own validation strips the new reader looks good (symbol F1 at epoch 12: quartets 0.946, songs 0.966, orchestral 0.982), so the pooled validation score did not predict the result.

## What was measured

| Question | Finding | Source |
|---|---|---|
| Are the numbers right? | Reproduced twice, byte-identical; the exported model equals the checkpoint on 400 strips; no comparison page was a training page of either reader. | `dg-repro.md` |
| Do training strips differ from the app's strips? | Identical pixels on 570 strips. | `dg-repro.md` |
| Wrong labels or sampling? | None found. Same 20 quartets under both pipelines: boxes equal within 0.2 px, no class lost, strip geometry identical; kinds drawn at exactly one third each, fresh damage every epoch; 210 strips by eye: no label error in quartets and songs, one in orchestral. | `data.md` |
| How much quartet training? | The new reader saw 2.0 million quartet strips, the current one 7.6 million. | `data.md` |
| Staccato dots | Boxes shrank from 7.7 to 4.6 px (median); 7.5% of damaged dots carry almost no ink and stay targets (a NaN path in `ink_kept`). | `data.md` |
| Did the 83 new classes hurt? | Removing all of them recovers 0.016 points. | `dg-vocab.md` |
| Noteheads on real scans | Right positions on 21,049 heads: current 20,479, new 20,470, from scratch 18,971. | `dg-shift.md` |
| Is the refit damage less like real scans? | No: a classifier tells real strips from the refit damage with 58% accuracy, from the old damage with 75% (50% means it cannot tell). Each reader scores best on its own training damage. | `dg-shift.md` |
| Thresholds fitted for the old reader | A cutoff fitted on rendered pages recovers 21% of the loss. | `dg-vocab.md` |
| Box geometry | Putting the current reader's boxes onto the new reader's matched detections recovers 1.04 of the 2.90 lost points; beam boxes alone 0.62. | `dg-vocab.md` |
| Stems | The reported fall of stem recall from 0.98 to 0.70 is a threshold artefact; at a fixed confidence stems are found at 0.995 to 1.000 (see the section on the training curves). | `dynamics.md` |
| Overfitting | The real-scan score is flat from epoch 10 to 30; it does not fall. Only the best and last checkpoints were kept, so the first ten epochs cannot be judged. | `dg-repro.md` |

The reports are in `~/.cache/scorista-agents/v3diag/` (`data.md`, `dg-repro.md`, `dg-shift.md`, `dg-vocab.md`); the scripts and pictures of the last three are in the worktrees `scorista-wt/dg-repro`, `dg-shift`, `dg-vocab`.

## Reading so far (not a measurement)

The warm-started reader finds the same noteheads on real scans as the current one. It loses the music at thin, long marks, beams and probably stems, whose boxes decide the rhythm in the hand-written code after the reader; that code was tuned for the current reader's boxes and is very sensitive (a quarter of one threshold cost 7.8 points in the rule audit). The from-scratch reader is truly worse at seeing real print: the warm start carries knowledge that 30 epochs did not rebuild. Why the boxes of thin marks moved, when the label boxes are equal, is open: the refit damage around thin marks and the 3.8 times smaller quartet exposure are the candidates.

Doubts the verifiers test: the 70 real pages were used to fit damage settings and assembly rules while the current reader was in the loop, so part of its lead may be a home advantage; "the refit damage looks more real" does not prove it is harmless for thin marks; seven things changed at once between the two runs; for songs, "structure errors hide the gain" is not proven.

## Added 2026-12-08, afternoon: the bar-by-bar list of lost bars (`errors.md`)

Of 6,336 part-bars on the real pages, 459 are right only with the current reader and 197 only with the new one (net loss 262). The loss is spread over 60 of 70 pages and all four parts; the five worst pages are all Dvořák and hold 26% of it.

| Mechanism | Part-bars | Measured remedy on the new reader |
|---|---|---|
| The thick bracket at the left edge of a system is read as noteheads and curves; a head before the clef breaks the key signature for the whole system | about 60 to 70 | ignoring marks left of the first clef: +45 bars (current reader +3) |
| Weak false marks (a staccato on the broken end of a slur, short extra beams, extra heads) | 197 lost bars hinge on a mark scored below 0.3 | keeping marks at 0.3 or more: +59 (current reader -17); the best cutoff is 0.3 on each real work separately |
| Both together | | the gap shrinks from 262 to 169 part-bars |
| The tie test in the stitcher sits on two thresholds for this edition; a shift of 1 to 3 px flips it | 37 lost, about 18 gained | a margin in the rule; not tested |
| Smaller staccato dots | 48 lost, about 55 gained | none needed |

Marks left of the first clef occur on 95 of 1,120 real staves with the current reader, 295 with the new one and 445 with the from-scratch one; on 9,216 rendered staves, on none. So the real scans contain things the rendered training strips lack: the heavy bracket, broken slur ends, specks. On rendered quartets the new reader is better than the current one in 18 of 19 scores; one score with an octave line that the stitcher or writer carries over 18 pages accounts for the whole rendered difference (492 part-bars).

This list finds no systematic box shift between the readers (the tie flips are jitter), which differs in emphasis from the box-substitution result above; the verifiers reconcile the two. Reading that follows: the new reader is not a general regression. It is less robust to print features that were never in the training strips, and the current reader's robustness may come from its DeepScores start. Proposed, not run: five epochs from the new reader's best checkpoint with strips widened to the left and a slur-end break as a damage step (about 6 GPU hours).

## Added 2026-12-08, evening: the training curves (`dynamics.md`)

The training is neither overfit nor underfit, and the stem alarm was a counting artefact.

| Measure | Current reader | `reader-v3-b` | From scratch |
|---|---:|---:|---:|
| Quartet clean F1 on the new validation strips (667) | 0.947 | 0.962 | 0.951 |
| Quartet mAP50-95, mean of four damage views | 0.868 | 0.931 | 0.924 |
| Real noteheads at the right position (68 pages) | 0.973 | 0.973 | 0.901 |

On generated quartets the new reader is better than the current one in every view, so the loss on real scans is not weaker quartet training. Validation loss is flat from epoch 2 to 30; no view changes by more than 0.002 per epoch at the end; training and validation strips show no gap for songs, and the same small gap for quartets with both readers (harder validation works). The current reader's own real-scan score fell slightly during its training (0.976 at epoch 10, 0.973 at epoch 40) while its generated validation rose: more rendered training does not improve real scans.

Stems: at a fixed confidence of 0.25, stem recall is 0.995 to 1.000 at every epoch and for every reader. The trainer reports recall at one confidence chosen to maximise the mean F1 over 147 classes (about 0.80), and 28 to 30% of stems score below that; the current reader shows the same pattern on its own validation. The reported fall from 0.98 to 0.70 is that threshold moving, not stems being lost. Recall at a fixed confidence and AP50 should be logged beside the trainer's recall in future runs.

Quartets score lowest on the validation strips because of five harmonic-notehead classes with 12 examples from one score that score zero and cost about 3.4 points of the class mean; over classes with ten or more examples the three kinds are equal (0.989, 0.990, 0.996).

The warm start restarted the full learning-rate warm-up to the from-scratch peak; the quartet views fell below the current reader at epoch 1 and stayed below for 9 to 12 epochs. On real pages the new reader predicts more augmentation dots (1.059 times the expected count against 1.007) and more curves (1.050 against 1.019), which fits the weak false marks of the bar-by-bar list. The from-scratch reader's real notehead score is flat at 0.90 over epochs 10 to 30: more epochs would not close its gap.

Proposed, not run: a gentle fine-tune of the current reader on the mixed set at a tenth of the learning rate (8 epochs, about 4.4 GPU hours), and the standard schedule on the old quartet set alone (10 epochs, about 5.5 GPU hours); together they separate "the re-warm made it forget" from "the new data or labels".

## Added 2026-12-08, evening: the verifier of the interpretation (`verify-logic.md`)

Two conclusions of this page change.

First, the songs and orchestral rows of the result table are not reader numbers. On the training branch the comparison turns the two staves of a piano into two parts and never compares the left hand (44,825 of 137,877 reference notes). Perfect events through that chain score only 0.676; through main's chain 0.974. With main's chain the same stored readings of songs rise from 0.562 to 0.814 notes F1; there the assembly costs 10.2 points and the reader 4.6, almost all in the piano (tuplets, cross-staff beams). The orchestral path with true structure fails to export on the branch for all seven movements. A comparison of the three readers on main's chain is still owed.

Second, part of the current reader's lead on real scans is a home advantage. The assembly rules (stem fallback, flag reach, beam level gap, dot reach, the tie rule, the notehead box narrowing) were fitted on these 70 pages with the current reader's detections.

| Gap on real scans, current minus new reader (notes F1, points) | Both works | Haydn | Dvořák |
|---|---:|---:|---:|
| Assembly as shipped | 2.90 | 2.07 | 3.34 |
| Assembly before any rule fitted on real pages | 1.96 | -2.15 | 4.18 |
| Each reader with rules chosen on the other work | 2.18 | 1.72 | 2.43 |

About 0.7 to 0.9 of the 2.90 points come from the rules. The rest is real and sits mostly in Dvořák (2.4 to 4.4 points under every variant). The box-substitution result of the hand-off investigator carries the same confound: without box truth on scans, "the current reader's boxes are better" and "the rules fit its boxes" cannot be told apart. Of the 445 part-bars only the current reader gets right, 390 have the same noteheads in both readers; the first causes are pitch, clef or key (91), ties (88), articulation (78), extra beam or flag (51). Neither damage reproduces the real spacing of stacked beams (0.925 staff spaces on scans, 0.75 to 0.775 in renders). The shipped score threshold 0.1 and beam level gap 0.4 are off-optimum on a held-out work for all three readers; both readers prefer 0.3 and 0.45.

No configuration was trained twice, so seed noise is unknown; epoch 29 against 30 alone moves the real score by 0.14 points. No real page with truth has escaped the fitting: a clean answer needs new real pages or the sealed test.

The verifier's ranking of causes for the remaining loss (its probability that each carries at least one point): less quartet training at low learning rate 0.55; forgetting through the renewed warm-up 0.45; the rule advantage 0.40; seed noise 0.25; the damage refit 0.15; vocabulary and staccato changes 0.10. Its design to separate them, not started: five trainings of ten epochs from the current reader's best checkpoint over mix, damage and learning rate, one of them a repeat with another seed, about 28 GPU hours in total.

## Added 2026-12-08, night: the verifier of the numbers (`verify-numbers.md`), and the joined reading

The nine key numbers were re-derived with independent code. All hold; three needed new wording (the stem recall, as above; the label boxes are equal on clean strips only: on inked strips, 70% of training, the refit boxes are 1.4 to 2.1 px smaller than the old recipe's on the same strips; of the staccato targets without ink only about a fifth come from the NaN path, the rest are grey dots that pass the ink rule). The box substitution is not an artefact: 94 to 99.7% of the new reader's marks were matched, unmatched ones stayed its own, and the reverse swap loses 1.10 points. The evaluation path moves the current reader from 0.899 (ONNX, CPU) to 0.891 (torch, GPU, half precision) and the new one hardly at all, so the gap is 2.2 to 2.9 points depending on numerics; the ranking is the same.

The verifier's own test: earlier checkpoints of the current reader through the identical chain on the 70 real pages.

| Reader | Notes F1, whole pipeline (%) | Correct noteheads of 21,430 |
|---|---:|---:|
| Current reader, epoch 10 | 86.14 | 21,266 |
| Current reader, epoch 20 | 88.14 | 21,266 |
| Current reader, epochs 30, 33, 40 | 89.15, 89.10, 89.03 | about 21,253 |
| `reader-v3-b`, epoch 29 | 86.91 | 21,257 |

The notehead count is flat over the current reader's training while its pipeline score rises by three points; swapping the boxes of epoch 33 into epoch 10 recovers 2.2 of them. So what improves late in training is the placement of thin marks (stems, beams) and the absence of weak extra marks, not the noteheads. The notehead check cannot see this and is the wrong tool to choose between readers or epochs.

Joined reading of all reports (not a measurement): the new reader sits where the current reader was between its epochs 10 and 20. That matches its exposure: 2.0 million quartet strips are what the current reader had seen at about epoch 10, and the new run also restarted the learning-rate warm-up, so only 0.6 million of them came at a low rate (2.3 million for the current reader). The simplest explanation of the real-scan loss is therefore too little low-rate training on the kind of music the real test contains, on top of a home advantage of about 0.7 to 0.9 points for the current reader, and a real weakness on print features absent from the renders (the bracket, broken slur ends). The from-scratch reader is worse for a different reason: it lacks what the current reader inherited from its first training on another data set. This reading predicts that continuing `reader-v3-b` at a low learning rate with more quartet strips recovers most of the gap; the diagnostic trainings test it.

## Added 2026-12-08, night: the fair comparison on main's pipeline (`RESULT-analysis.md` on branch `v3/reader`, f3d61f0)

| Pages, notes F1 | Current reader | `reader-v3-b` | From scratch | What holds the kind back |
|---|---:|---:|---:|---|
| 70 real quartet scans (branch pipeline) | 0.899 | 0.870 | 0.839 | weak extra marks of the new reader |
| 669 rendered quartet pages, main | 0.951 | 0.946 | 0.950 | one score with octave lines |
| 468 rendered song pages, main | 0.814 | 0.833 | 0.829 | assembly: 0.872 even from the true marks |
| 315 rendered orchestral pages, main | 0.837 | 0.841 | 0.840 | writer or reference: 0.864 even from the true events |

Main's page-side fixes alone move the current reader from 0.56 to 0.81 on songs and from 0.45 to 0.84 on orchestral scores. On main's pipeline the new reader is better than the current one on songs by 1.9 points and equal on orchestral scores; with true layout and true parts, songs reach 0.826 and 0.844, orchestral 0.842 and 0.843, so the structure decisions now cost 0.2 to 1.4 points on these rendered pages. The ceilings are elsewhere: for songs the assembly loses ten points on perfect marks (tuplets, several voices and cross-staff beams in the piano); for orchestral scores even the true events reach only 0.864 (pitch and octave differences of transposing parts between writer and reference; not checked part by part).

On real quartet scans 97.7% of the new reader's marks equal the current reader's; it adds 2,059 marks of its own against 992 (curves, beams, articulations, hairpins, noteheads, accidentals), and classes common in songs and orchestral music appear on quartets (bass-clef changes 9 to 37, double flats 18 to 34). The same excess shows on generated quartet strips, so it comes from the training mix. Re-tuning thresholds and assembly constants brings the new reader to 0.881 at most; tuned on rendered pages only, 0.877.

Options named by that report: use the current reader for quartets and the new one for songs (no GPU time); a quartet-heavier mix or a short quartet fine-tune of the new reader (about 5 GPU hours); work on the song assembly, the largest lever for songs; a check of orchestral transposition between writer and comparison; a guard for octave lines in the stitcher. Ruled out by the measurements: longer training as such, a start from generic weights, threshold re-tuning as the fix.

## Open, and what comes next

Still running: the comparison with main's newer pipeline and with true layout and true instrument rows (`RESULT-analysis.md` on branch `v3/reader`), and the two verifiers (`verify-numbers.md`, `verify-logic.md`).

Proposed, not started, each waits for the owner's word: a quartets-only training with the new loader (about 4.5 GPU hours), to separate "too few quartet strips" from "new quartet data"; a paired five-epoch training that changes only the two inked damage recipes (about 6 GPU hours); a small set of diagnostic trainings that separates the top three of the seven differences (designed by the second verifier).

A clean answer on real scans needs pages on which nothing was fitted: the pilot set of 17 public-domain works (`docs/general/real-test-links.md` on branch `night/general`) or the sealed quartets.
