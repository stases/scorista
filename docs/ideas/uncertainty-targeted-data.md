# Data generation aimed at the errors of the cell reader

Research and design note, 2026-12-04. It studies the owner's idea: "how to generate data to fill in the 'uncertainty' regions".

## Conclusion and recommendation

1. Build the loop, but in one simple form: a table of error per slice sets the generator's sampling weights. A slice is a group of cells with shared attribute values; a cell is one staff in one bar. (My reading.)
2. Expect the largest gain on the gap between renders and real scans, not on rare symbols. (My reading; sources in section 3.4.)
3. In M1, store all generator parameters and one attribute row for every rendered cell. All later steps need this record.
4. In M3, run one test at equal training compute: slice-ranked data against static class balancing against more uniform data.
5. Build no learned sampler (reinforcement learning, Bayesian optimisation) unless that test shows a gain above seed noise.

```
 scores of the training works
        │
        ▼
 ┌─────────────┐   cells + parameter record + attribute row   ┌──────────────┐
 │  GENERATOR  │─────────────────────────────────────────────►│ TRAIN READER │
 └─────────────┘                                              └──────────────┘
        ▲                                                            │
        │ sampling share per slice                                   ▼
 ┌─────────────┐   error per slice, with count and trend      ┌──────────────┐
 │ SLICE TABLE │◄─────────────────────────────────────────────│   EVALUATE   │
 └─────────────┘                                              └──────────────┘
        │                                  on: fresh renders of held-out works (exact labels)
        │ slices that no generator             real scans with known MusicXML (bar level)
        │ setting can draw                     a fixed regression set (accept test)
        ▼
 owner's labels in the app, a second renderer or font, fine-tuning on real cells
```

Each claim has a label in brackets. A label at the end of a paragraph covers the paragraph.

| Label | Meaning |
|---|---|
| Measured | a number from a run or a file, with its scope |
| Source | a claim from a paper or page, with a link; it says if I opened it |
| My reading | my judgement |
| Not tested | a proposal that nobody has run |

I ran nothing on the cluster for this note. I read the repository, searched the code, and opened the sources in appendix D.

## 1. Goal

The owner's idea is a closed loop: train a model, find where it fails, generate data for those places, train again. The generator gives exact labels for all that it can draw.

In this note, "the reader" is the detector that reads one cell (model B of the plan). Three questions remain.

1. Where does the reader fail? (Sections 3.1 and 3.2.)
2. How do we state a failure in the generator's parameters? (Section 3.3.)
3. How do we run the loop and keep what already works? (Sections 4 and 5.)

[A second note](infinite-data-random-scores.md) covers the random score sampler. This note gives only the interface to it (section 4.4).

## 2. Definitions

Music terms, each in one line:

| Term | Meaning |
|---|---|
| staff | the five parallel lines that carry the notes of one instrument |
| bar | one time segment of the music, between two vertical barlines |
| cell | one staff in one bar; the unit that the reader sees |
| system | one row of staves that sound at the same time |
| staff space | the distance between two adjacent staff lines; the unit of size |
| notehead | the oval part of a note; its height gives the pitch |
| staff position | integer height of a notehead; 0 = middle line, +1 per step up |
| ledger line | a short extra line for a note above or below the staff |
| clef | the sign at the staff start that maps positions to pitches |
| transposition | a shift of all notes of a part by one fixed interval |
| stem, flag | the thin vertical line on a notehead; the hook on a single stem |
| beam | a thick stroke that joins stems; each added stroke halves the duration |
| partial beam stroke | a short beam stroke that reaches only one stem |
| chord | several noteheads on one stem |
| voice | one melodic line; two voices can share one staff |
| rest | a sign for silence of a given duration |
| accidental | a sharp, flat or natural sign left of a notehead |
| tuplet | a group played in the time of a different count, for example 3 in 2 |
| tie, slur | curved lines that join two notes, or a group of notes |
| octave line | a dashed line marked "8va"; the notes sound one octave away |
| engraving style | the glyph shapes, line widths and spacing rules of one publisher or program |
| music font | one set of glyph shapes for clefs, noteheads, rests and so on |
| plate engraving | print from hand-cut metal plates; the usual source of old editions |
| skew | a small rotation of the page in the scan |
| bleed-through | ink of the reverse side that shows through the paper |

Terms of the loop:

| Term | Meaning |
|---|---|
| reader | the detector that reads one cell (model B of the plan) |
| generator | the renderer that makes page images with exact labels |
| damage pipeline | code that makes a clean render look like a scan (planned for M3) |
| parameter record | all settings and seeds that produced one cell |
| attribute row | one table row of facts about one cell: content, style, damage |
| slice | a group of cells that share one or two attribute values |
| base distribution | the fixed, versioned sampling distribution before any targeting |
| steering data | data that may change the sampling weights |
| regression set | a fixed set; a new reader must not get worse on it |
| sealed test set | the pages of the 7 test quartet works; scored once at the end |
| same-bar render | our render of a bar for which a real scan exists |
| outside the generator's reach | a real appearance that no generator setting can draw |

The formulas of the loop:

```
e_s  = w_s / n_s                       error of slice s
p_s  = max(0, L_s − m) · g_s           priority of slice s
q(s) = p_s^(1/T) / Σ_j p_j^(1/T)       share of the targeted cells that slice s gets
```

- `n_s` = number of reference symbols in slice s.
- `w_s` = number of those symbols that the reader missed or read wrongly.
- `L_s` = lower end of the 95 % interval of `e_s` (formula in appendix E).
- `m` = median of `e_s` over all slices.
- `g_s` = gain factor: 1 in the first round; later, the measured error drop of slice s divided by the mean drop.
- `T` = temperature; a value above 1 flattens the shares. Start at 1.
- `ε` = share of new cells that come from the base distribution. Start at 0.5.
- `c` = cap; no slice gets more than `c` times its base share. Start at 10.

## 3. Analysis

### 3.1 What an uncertainty region is

An uncertainty region is one of two things: a slice with high error, or a real appearance outside the generator's reach. (My reading.)

| Axis | Example region | On demand today? | Parameter | Missing |
|---|---|---|---|---|
| Symbol class | two look-alike rests; flags of very short notes; rare accidentals | Partly: only through the choice of bars | which bars to render | index of bars by content; random score sampler for absent cases |
| Staff position | noteheads three or more ledger lines out | Partly: as written in the corpus | transposition or clef change before the render | that score edit; unclamped positions in the labels |
| Local context | dense chords, two voices, partial beam strokes, accidental clusters, symbols that touch | Partly: as in the corpus; touching through spacing | which bars; `spacingLinear`, `spacingNonLinear`, `measureMinWidth` | the index; measured overlap; one label per beam stroke |
| Engraving style | font, line widths, spacing, beam slope | Yes, inside Verovio: 5 fonts, about 50 options | `font`, `staffLineWidth`, `stemWidth`, `ledgerLineThickness`, `beamMaxSlope` | sampling ranges; label checks over the ranges; any second renderer |
| Image condition | low resolution, blur, skew, bleed-through, broken staff lines | No | none yet | the whole damage pipeline, with logged parameters |
| Stage | layout: many staves, narrow bars; assembly: voices, tuplets; stitching: ties across bars | Labels: yes. Assembly and stitching need no images | which scores; page size; damage rates on symbol lists | symbol-list damage that copies the reader's real errors |

(The table is my reading. The measured facts behind it follow.)

"Today" means branch `m0/generator-port`: whole scores, five fonts, any Verovio option, clean pages at one resolution. It writes no parameter record. (Measured: I read `src/scorista/generator/`.)

The spike's dense-layout run cannot be repeated, because its options were not recorded. (Measured: comment in `tests/generator/test_labels.py` on that branch.)

No damage code exists in any worktree. (Measured: text search for the two libraries that the planning spike used.)

Attributes are of two kinds. A knob is set before the render, for example the font. A measured attribute is computed after the render, for example "two symbols touch". The loop targets a measured attribute by rejection: render, measure, keep the cells that match. (My reading.)

Reweighting cannot add variety. Octave lines occur in about 210 quartet bars, and more weight only repeats those bars. (Measured: 0.16 % of 131,219 bars, reported by the orchestrator.)

New content must come from the random score sampler or from a larger corpus. (My reading.)

Appendix A gives the knobs, their ranges and the known gaps.

### 3.2 How to find the regions

| Signal | Sees | Does not see | Cost |
|---|---|---|---|
| Errors against exact labels on held-out renders | every error, per symbol, inside the generator's reach | anything about real scans | inference only |
| Consistency flags on real scans | errors that break bar arithmetic or column agreement | errors that keep the arithmetic; which symbol is wrong | free at inference |
| Predicted against measured position | a found notehead at the wrong height | missed noteheads; wrong durations | free |
| Two readers, or an ensemble, disagree | unstable readings; real error rate without labels | errors that both readers share | one more training run, or saved snapshots of one run |
| Variance under test-time augmentation | readings near a decision limit (blur, scale) | stable, systematic errors | 4 to 8 more forward passes |
| Calibrated detector score | doubtful boxes, inside the training domain | errors after a domain shift; missed symbols | a labelled calibration set |
| Reading against the known MusicXML of the bar | true errors on real scans, with known content | which box is wrong; bars with wrong alignment | inference plus alignment |
| The owner's corrections in the app | true symbol errors on real scans, with boxes | errors that the owner did not look at | owner time; arrives in M6 |

(The table is my reading. Appendix C gives the basis of each row.)

Exact errors on held-out renders are free and complete. They say nothing outside the generator's reach. (My reading.)

The comparison with known MusicXML is the best real signal. It gives true errors. The same MusicXML gives the content attributes of each bar. (My reading.)

Confidence needs a measurement before any use. The evidence is mixed.

- The maintainer of one tool found "little correlation between confidence and errors" for a sequence decoder. (Source, opened: [pull request 244 of homr](https://github.com/liebharc/homr/pull/244).)
- An active-learning study for music found token confidence "a reasonable proxy", but weak at both extremes. (Source, opened: [arXiv 2611.25975](https://arxiv.org/html/2611.25975).)
- For detectors, calibration after training works inside the domain and fails after a shift. Ensembles hold best. (Sources, abstracts opened: [2405.20459](https://arxiv.org/abs/2405.20459), [1906.02530](https://arxiv.org/abs/1906.02530).)

So the plan's decision stays: uncertainty comes from checks. A detector score may enter as one more feature, only if the signal comparison in section 6 shows a gain. (My reading.)

### 3.3 From a signal to generator parameters

This is the hard step. An error on a real scan has no parameter record. The attribute row splits the problem into three groups. (My reading.)

| Attribute group | Known on a render | Known on a real scan | How to map |
|---|---|---|---|
| Content: classes, positions, chords, voices, beams | yes, from the score | yes for paired scans (from the MusicXML) and for corrected cells | slice and rank; the slice is already a generator request |
| Damage: resolution, blur, skew, contrast, line breaks | yes, if the pipeline logs it | mostly measurable from the staff lines | measure on the scan; match the distributions |
| Engraving style: glyph shapes, widths, spacing rules | yes: font and options | no | nearest renders in feature space; else "outside reach" |

The mapping methods, in the order in which I would build them:

1. Slice by labelled attributes and rank by `p_s`. It works for all attributes on renders and for content on paired scans.
2. Measure damage on each scan from its staff lines: staff space, line thickness, blur width, skew, contrast, gaps.
3. Compare each real bar with its same-bar render. The difference in error is the effect of appearance for that content.
4. Retrieve the nearest renders in the reader's feature space and read their parameter records. A large distance marks "outside reach".
5. Train a small model on renders to predict the knobs from pixels. Apply it to scans.
6. Search the knobs with a bandit or a Bayesian optimiser against real error. Each trial is a training run, so this comes last.

Methods 1 to 3 need no learned component. (My reading. None of the six is tested.)

The output of the mapping is a sampling request in the generator's terms. An example:

```
content:  notehead at position +9 or higher, in a chord of 3 or more
style:    font Leipzig or Leland; ledgerLineThickness 0.15 to 0.35
damage:   source staff space 6 to 9 px; blur width 0.8 to 1.6 px
share:    4 % of the round (base share 0.3 %)
```

A slice is outside the generator's reach when three things hold. Its real error is high. Its error on same-bar renders is low at every damage setting. Two targeted rounds gave no gain on real scans. (My reading.)

### 3.4 The gap between renders and scans

The evidence that this gap is the largest region:

| Training of one music symbol detector | AP on renders | AP on real scans |
|---|---|---|
| clean renders only | 87.6 | 36.0 |
| renders on real blank paper, with blur and rotation | 86.0 | 56.5 |
| the same, plus more training on full pages | 83.3 | 73.7 |
| clean renders plus adversarial adaptation to unlabelled scans | 72.4 | 48.9 |

AP = average precision at box overlap 0.25, in percent. The gain on scans came with a loss of 4 points on renders. (Source, opened: [real-scan study of the DeepScores team](https://transactions.ismir.net/articles/10.5334/tismir.157).)

Two more results point the same way:

- A sequence model fell from 59.9 % to 17.7 % symbol error on scans when simple augmentation was added. (Source, not opened by me: [research/04](../../research/04-synthetic-rendering-and-labels.md) cites it as opened.)
- Ledger-line notes were 19 % of the notes and 44 to 56 % of the errors in one small study of handwritten music. Rare positions matter too, but less. (Source, not opened by me: [research/06](../../research/06-detection-based-omr-literature.md).)

What the loop can do about the gap (none of this is tested):

1. Fit the damage ranges to the measured statistics of steering scans. The cost is CPU time only.
2. Check the fit with a two-sample test on those statistics, not on raw pixels. (Source, first page opened: [degradation model validation, 2000](https://www.haralick.org/journals/i1209.pdf).)
3. Use real blank pages as backgrounds. One public set ships 51 such pages; we have not fetched it.
4. Use paired scans as weak labels: keep a cell when its reading equals the MusicXML bar. Audit accepted and rejected cells by eye.
5. List what is outside reach, with example cells, for the owner.

What the loop cannot do:

- It cannot draw glyph shapes or spacing rules that Verovio does not have. Plate engraving is the main case. (My reading.)
- A discriminator between real and synthetic cells is a poor training target. It can separate them by paper tone alone. Use it as a diagnostic only. (My reading.)

The role of the low test resolution:

- The test scans have a staff space of 6 to 8 px, median 7. The plan's cell size is 18 to 20 px. So each test cell is enlarged about 2.7 times. (Measured: 252 pages, [data manifest](../data-manifest.md).)
- A staff line in our renders is 0.07 staff spaces thick. That is 0.5 px at a staff space of 7 px. (Measured on one render in research/04; the arithmetic is mine.)
- Resolution is not a region to discover. Each input page shows its staff space, and the generator can copy it exactly. (My reading.)
- So sample the source staff space as a damage knob, from 6 to 24 px, then enlarge to the cell size. Report every metric per staff-space bin.
- Some error at 7 px is lost information. No data removes it. The error on same-bar renders at 7 px estimates that floor. (My reading.)
- The piano scans of OLiMPiC are at full resolution. Reduced copies give real low-resolution data outside the test set. (Measured: median system width 2,950 px, data manifest. The use is not tested.)

### 3.5 What the literature says

| Line of work | What applies here | What does not transfer | Basis |
|---|---|---|---|
| Curricula from reinforcement learning | Sample by learning progress, not raw error. Keep a share for old tasks. Widen a range when the model passes at its edge. | Their signal is a return per game level; ours is an error per slice. | 2 full texts and 1 abstract opened |
| Learned simulators | The outer loop "tune the simulator for validation accuracy" works. | Gains were a few points. Each update needs training runs and labelled real data. | 2 full texts and 1 abstract opened |
| Slice discovery | Slicing of a table with a minimum count and a significance test. A budget per slice from learning curves. | Embedding methods serve slices without labels; one benchmark found 36 % of planted slices. | 2 full texts and 3 abstracts opened |
| Active learning, hard examples | Take the middle band of uncertainty, not the extreme. | It saves label cost; our labels are free. Gains over random choice are small or unstable. | 2 full texts and 4 abstracts opened |
| Pseudo-labels, self-training | Gate each pseudo-label with an outside check; correct the class bias. | After a domain shift the teacher makes many false detections. | 1 full text and 3 abstracts opened |
| Documents, music, chemistry | Fit and validate a degradation model; use real paper; choose real images by agreement of several models. | No closed loop for music was found. The one direct test of targeted data was tiny and found no gain. | mixed; see appendix D |

Five lessons that shape the loop (sources and numbers in appendix D):

1. Rank by excess error times progress. Raw error selects noise and cases that cannot be learned.
2. Keep a floor of base data, and measure every slice again in each round. One study found gains only with a priority score and a staleness rule together.
3. Demand a minimum count and a confidence bound for each slice.
4. More weight on the worst group needs strong regularisation or early stopping.
5. A search over augmentation settings rarely beats random settings with one tuned strength.

No source tests this loop for music notation. The nearest are a 2018 trick that pastes rare symbols into page margins, and a 2026 document-parsing report with no ablation. (Sources, opened; appendix D.)

## 4. The loop

### 4.1 Inputs and outputs

| Input | Output of each round |
|---|---|
| scores of the training works, with the index of bar attributes | a reader checkpoint, accepted or rejected |
| the generator with its knob ranges; the base distribution | the slice table: error, count, bound, trend |
| held-out works for fresh evaluation renders | the new sampling shares `q(s)` |
| steering scans; the fixed regression set | the list of slices outside reach |
| the budget: new cells and training steps per round | a short report with overlays of the top slices |

### 4.2 Steps

The steps are a proposal. (Not tested.)

Before the first round:

1. Freeze the split by work: training, held-out, steering, sealed. Store the split file in the repository.
2. Build the index of bar attributes from the MusicXML alone.
3. Fix the base distribution: all training bars, default ranges, and a minimum count per class and position bin.
4. Train the first reader on the base distribution. Build the regression set from held-out works and real steering cells.

In each round:

5. Render fresh evaluation cells from held-out works. Render more for each slice with fewer than 300 reference symbols.
6. Measure the error per slice on these renders. Measure bar agreement per content slice on steering scans. Measure all regression metrics.
7. Open 20 overlays of each of the ten top slices. A label bug looks like a hard slice. Fix bugs first.
8. Compute `p_s` and `q(s)`. Apply the floor `ε` and the cap `c`.
9. Generate the new cells: a share `ε` from the base distribution, the rest by slice. Store all parameter records.
10. Continue training from the last checkpoint on old and new cells. Train a control with base data only and equal steps.
11. Accept the new reader if no regression metric drops by more than twice the seed noise. If one does, halve the targeted share and repeat.
12. Set `g_s` from the difference between the targeted run and the control, on fresh cells.
13. Move each slice that meets the outside-reach rule to the list for the owner.
14. Stop when no slice has `L_s` above 1.5 × `m`, when two rounds gain less than seed noise on steering scans, or after five rounds.

The control doubles the training cost of a round. Keep it for the first two rounds at least. Without it, the worst slices seem to improve by chance alone. (My reading.)

### 4.3 Sizes

- One round adds 20 % of the base set. For a base of 1 million cells, that is 200,000 cells. (My reading; the base size is set in M3.)
- Rendering is not the limit. 200,000 cells are about 3,100 pages, or 1.6 core-hours of clean rendering. (Measured speed: 0.56 pages per second per core, reported by the orchestrator. The arithmetic is in appendix F.)
- A rare slice needs bar-range rendering. Whole pages for a 1 % slice cost 100 times more. (My arithmetic. Bar-range rendering is not tested.)
- Training is the limit. Its cost is not measured yet. The first test in section 6 measures it.

### 4.4 Interface to the random score sampler

The loop steers the sampler's distribution and does nothing else to it. (Proposal.)

- The loop sends: a list of pairs (condition on attributes, target share), the floor `ε`, the number of cells, a seed.
- The sampler returns: cells with a parameter record and an attribute row, in the same schema as corpus cells.
- The sampler also returns the realised share and the acceptance rate of each condition.
- The sampler keeps one fixed, versioned base distribution. The floor `ε` always draws from it.
- The sampler gives the same cells for the same seed.
- When an acceptance rate falls below 1 %, the loop lowers that share and reports the condition.

The second note calls the parameter record a "recipe" and the attribute row "feature tags". Its fixed share of at least one half matches `ε` = 0.5.

### 4.5 Which data may steer the loop

| Data | May steer? | Allowed use |
|---|---|---|
| Renders of training works and of held-out works | yes | training; slice table; regression set |
| OLiMPiC development split: 1,438 real piano systems | yes | real slice table; damage fit; one half held back for the accept test |
| LEGATO Lieder pages of works outside the OLiMPiC test split | yes | real low-resolution check (staff space about 8 px) |
| RealScores: 12 real pages with symbol boxes, not yet fetched | yes, after a check of its terms | signal comparison; blank pages as backgrounds |
| The owner's corrections on pages of works that are not sealed | yes | real labels; real slices |
| The 7 test works: 252 scans, their MusicXML, their renders, any statistic of them | never | scored once, after the loop is frozen |

(The rule is my reading of the split that the critique response asks for. The counts are measured in the data manifest.)

The critique response names three pools. The development pool steers. The adaptation pool gives fine-tune labels. The sealed pool does neither. Near-duplicates of the test works in other corpora follow the rule of the sealed pool.

Two more sets stay sealed: the OLiMPiC test split (1,493 systems), and each Lieder page whose work is in that split. They serve the later piano target. (My reading.)

All real steering data with MusicXML is piano music. The first target is ensemble staves. Section 8 asks the owner about this. (Measured: data manifest.)

One fact from the test set is already known: its staff space of about 7 px. I treat it as a declared requirement, not as a secret. The pipeline measures the staff space of each input page by itself. (My reading.)

## 5. Risks

| Failure | How it shows | Guard |
|---|---|---|
| Noise taken for a hard slice | a slice ranks high once, then not again | at least 300 reference symbols; the bound `L_s`; more evaluation renders before any change |
| Selection effect | the worst slices improve with no new data | judge the gain against the control, on fresh cells |
| Label bug taken for a hard slice | the error stays high whatever is added | open overlays before a slice gets weight |
| Forgetting | regression metrics drop | the floor `ε`; old cells stay in training; the accept test |
| The sampler collapses onto few slices | few slices take most of a round | the cap `c`; a higher temperature `T`; at least 20 active slices |
| Lost information takes the budget | a slice at 7 px stays bad | the gain factor `g_s`; the floor from same-bar renders |
| Outside the generator's reach | high real error, low render error | the outside-reach rule; then owner's labels, a second renderer or font, real fine-tuning |
| More rare symbols, more false detections | precision drops on common cells | count false detections per class on the regression set |
| Test contamination | cannot be seen afterwards | the table in section 4.5; freeze the loop before the sealed test |
| Overfitting to few steering scans | gains on steering scans do not repeat | hold back half of them for the accept test; limit the rounds |

(The table is my reading.)

The first two rows have a cheap cure in the synthetic domain. Evaluation data is free too. Render more held-out cells for a doubtful slice until its interval is narrow. On real scans this is not possible. (My reading.)

## 6. Experiments

The tests are in the order in which I would run them. None is run. GPU-hours assume 8 GPU-hours for one base training run on one RTX 6000 Ada. That number is not measured; the first test replaces it.

| Test | Decision | Drop or simplify when | GPU-hours | Agent-hours |
|---|---|---|---|---|
| Seed noise and timing: three small runs, equal but for the seed | the smallest effect that later tests can detect; the real training cost | never; it is a precondition | 6 | 2 |
| Resolution curve on real scans: OLiMPiC development systems at native size and at staff space 12, 9, 7, 6 px, with same-bar renders | how much error low resolution causes alone; the floor at 7 px | error at 7 px equals error at native size: drop resolution as a damage axis | 2 | 3 |
| Comparison of uncertainty signals, by area under the ROC curve for "this cell has an error" | which signals feed the flags and the loop; whether a second reader is worth its training cost | checks plus position disagreement are within 0.02 of the best mix: add nothing | 4 | 4 |
| Targeted against uniform data: three continuations of one checkpoint, three seeds each | whether a model in the loop beats static balancing | slice-ranked is not better than static balancing on the worst tenth of slices: drop the loop | 18 | 8 |
| Recovery of hidden parameters: a pseudo-real set with one held-out font and hidden damage | whether the mapping of section 3.3 works at all; which method to build | no method ranks the hidden knobs in its first three: drop the mapping | 16 | 8 |
| Fitted against wide damage ranges, scored on held-back real scans | whether a damage fit is worth more than wide random damage | fitted is not better than wide: keep wide ranges, spend effort on real fine-tuning | 24 | 8 |

The total is about 70 GPU-hours and 33 agent-hours. Appendix F gives the design of each test and the arithmetic.

Static balancing is the baseline to beat. It raises each class and each position bin to a minimum count. It uses no model and needs no rounds.

The simplest version worth building first has three parts:

1. The parameter record and the attribute row for every cell (M1).
2. A script that joins predictions to attribute rows and prints the ranked slice table (first M3 checkpoint).
3. One round by hand: the test of targeted against uniform data.

The slice table is useful for error analysis even if the loop is dropped. (My reading.)

## 7. Fit to the plan

| Milestone | Piece of the loop | Change in the task table |
|---|---|---|
| M1 | parameter record; attribute row; index of bar attributes; exact re-render | format owner: one evaluator-only file for both; generator: read and write the record, render a bar range, transpose; one new task for the index |
| M2 | the same slice table over the symbol-damage test | none new; report flag recall and false alarms per slice |
| M3 | logged damage parameters; slice table; static balancing; the first four tests | add these to the M3 table when it is written at the M2 gate |
| M4 | layout attributes in the same table: staves per system, bar width | one line in the layout evaluation |
| M5 | the last two tests; the outside-reach list; weak labels from paired scans | the outside-reach list decides on a second renderer |
| M6 | corrections stored with the model's proposal; a random audit of unflagged cells | two requirements for the review tool |

(The table is my reading.)

What the M1 formats and the generator must record now (field lists in appendix B):

1. A stable cell identity: work, movement, bar index, part, staff, split pool. Bar numbers are not usable as keys. (Measured: data manifest.)
2. The render parameters: generator commit, Verovio version, font, all options, page size, seed, bar range, score edits.
3. The damage parameters, once the pipeline exists: each operation in order, with its values and seed. Also the source staff space in pixels. If damage runs in the data loader, derive its seed from the cell identity and the epoch.
4. The content attributes from the score, and the measured geometry from the labels.
5. All of this in an evaluator-only file. The inference-visible symbol file stays as the critique response asks.
6. A test: a render from the stored record reproduces the labels exactly.

The plan's decided points all stay. This note adds records, one baseline and six tests. It changes no decision of section 1 of `PLAN.md`.

## 8. Open questions for the owner

1. May the loop steer on piano scans while the first target is ensemble staves? The alternative is 20 to 50 scanned pages of quartets outside the 7 test works, supplied by the owner.
2. May the scanned quartet systems of OSSQ-OMR be used for steering, without the 7 test works? Its licence is not stated.
3. Do you accept the 7 px staff space of the test scans as a declared requirement? Or should sharper scans of the 7 works be fetched by hand?
4. How many flagged cells per page will you review? This sets the operating point of the signal comparison.
5. May these tests use about 70 GPU-hours of the shared `delta` budget during M3 and M5?
6. Should the review tool ask you to confirm a few random unflagged cells? This measures the errors that no flag sees.

---

# Appendices

## Appendix A. Taxonomy in detail

### A.1 Content

Content regions come from the score. The generator draws any content that the score holds and that Verovio supports.

| Feature | Share of quartet bars | Bars (my arithmetic) |
|---|---|---|
| tuplets | 11.6 % | about 15,200 |
| grace notes (small ornamental notes with no counted duration) | 5.4 % | about 7,100 |
| second voice on a staff | 1.9 % | about 2,500 |
| clef change inside a part | 1.3 % | about 1,700 |
| octave lines | 0.16 % | about 210 |

(Measured: 196 quartets, 131,219 bars, reported by the orchestrator; I did not repeat the count.)

Three ways to produce content on demand, from cheap to costly:

1. Retrieval draws bars from the index of bar attributes. It needs the index and adds no variety.
2. A score edit transposes a part or changes its clef before the render. This shifts all staff positions. (Not tested.)
3. Synthesis uses the random score sampler. It gives any combination, at the price of less musical content.

Known content that the generator cannot draw today:

- Verovio drops dashed text lines such as a crescendo line. It gave 8,425 such warnings in 160 scores. (Measured: data manifest.)
- One quartet crashes Verovio. A system of 23 staves overflows the default page. (Measured: data manifest.)
- The port labels a beam group as one box. The critique response asks for one label per beam stroke in M1.

### A.2 Engraving style

The port passes any option to Verovio through `make_toolkit(font, options)`. (Measured: I read `render.py`.)

| Knob | Default | Range |
|---|---|---|
| `font` | Leipzig | Leipzig, Bravura, Gootville, Leland, Petaluma |
| `staffLineWidth` | 0.15 | 0.1 to 0.3 |
| `stemWidth` | 0.2 | 0.1 to 0.5 |
| `barLineWidth` | 0.3 | 0.1 to 0.8 |
| `ledgerLineThickness` | 0.25 | 0.1 to 0.5 |
| `ledgerLineExtension` | 0.54 | 0.2 to 1.0 |
| `spacingLinear` | 0.25 | 0.0 to 1.0 |
| `spacingNonLinear` | 0.6 | 0.0 to 1.0 |
| `measureMinWidth` | 15 | 1 to 30 |
| `spacingStaff` | 12 | 0 to 48 |
| `beamMaxSlope` | 10 | 0 to 20 |
| `slurCurveFactor` | 1.0 | 0.2 to 5.0 |
| `slurMidpointThickness` | 0.6 | 0.2 to 1.2 |
| `tieMidpointThickness` | 0.5 | 0.2 to 1.0 |
| `graceFactor` | 0.75 | 0.5 to 1.0 |
| `scale` | 100 | 1 to 1000 |

(Source, opened: [Verovio option reference](https://book.verovio.org/toolkit-reference/toolkit-options.html). The page lists no option for beam thickness.)

What is missing for style:

- No sampling ranges are set. The label checks ran on the default options and on one denser setting only. (Measured: research/13.)
- More fonts are possible. Verovio has an option `fontAddCustom` for other fonts in the same standard. (Source, opened: the option reference. Not tested.)
- No second renderer is installed, neither MuseScore nor LilyPond. (Measured: `docs/cluster.md`.)
- No knob draws plate engraving. This is the main candidate for "outside reach". (My reading.)

### A.3 Image condition

No knob exists today. The table proposes the knobs and a way to measure each one on a real scan. (My reading; nothing here is tested.)

| Damage knob | How to measure it on a real scan |
|---|---|
| source staff space (px) | mean distance of the fitted staff lines |
| ink spread or erosion | staff-line thickness divided by staff space |
| blur width | width of the intensity profile across a staff line |
| skew and curvature | slope and bend of the fitted staff lines |
| contrast and ink darkness | grey levels on the staff lines and between them |
| broken staff lines | share of missing pixels along each fitted line |
| paper texture, bleed-through | grey-level variance between the staves |
| compression | block artefacts at the 8 px grid |

Staff lines are thin, straight and present in every cell. So they serve as a calibration target for the scan. The layout stage fits them anyway.

A learned image refiner is a known alternative. It makes renders look real with an adversarial loss. It can move a small symbol and so break the exact label. (Source, abstract opened: [1612.07828](https://arxiv.org/abs/1612.07828). The risk for small symbols is my reading.)

One study found synthetic down-sampling too simple a model for camera photos of text. The quartet scans may differ: a file can be reduced digitally. Their dataset card does not say. (Source, abstract opened: [2005.03341](https://arxiv.org/abs/2005.03341). Card opened; link in the data manifest.)

### A.4 Stage

For layout, the regions are page features: the number of staves per system, the bar width, omitted staves of silent instruments, and the places where a new system starts. The generator already derives staff, bar and system boxes.

For cell reading, all rows of the table in section 3.1 apply.

For assembly and stitching, the regions are content features, and no image is needed. The M2 round trip and its symbol-damage test are this loop on symbol lists.

One more loop is possible there: fit the symbol-damage rates to the reader's real confusions, so that the assembler meets realistic errors. One study found that an assembler trained on detector output beat one trained on perfect symbols. (Source, not opened by me: [research/10](../../research/10-assembly-evaluation-verification.md).)

## Appendix B. Proposed fields

Parameter record of one cell:

| Field | Content |
|---|---|
| identity | work, movement, bar index, part, staff, split pool |
| software | generator commit, Verovio version, rasteriser version |
| render | font, all options, page size, target width, seed, bar range |
| score edits | transposition interval, clef change, removed voice |
| damage | ordered list of operations, each with its values and seed; background page id |
| source staff space | pixels, before the cell is rescaled |

Attribute row of one cell, content part (from the score):

- count of symbols per class;
- lowest and highest staff position, not clamped;
- largest chord; number of voices;
- beam groups; presence of a partial beam stroke;
- tuplet ratio; grace notes; accidentals, and the largest accidental cluster;
- clef, and a clef change inside the cell; key signature; time signature;
- ties and slurs that leave the cell; octave line; rests by type.

Attribute row of one cell, measured part (from the labels after the render):

- staff space and staff-line thickness in pixels;
- cell width in staff spaces; symbols per staff space of width;
- smallest gap between two symbol boxes; number of box pairs that overlap;
- beam slope; shortest and longest stem.

For a real cell the row has the same columns. The content part comes from the MusicXML or from the owner's correction. The damage part comes from appendix A.3. The style part stays empty.

For a correction in the app, store four more items: the page and cell identity, the reader checkpoint, the symbols before, the symbols after.

## Appendix C. Signals in detail

| Signal | Basis | Note |
|---|---|---|
| Exact errors on renders | Measured labels: 0.27 px mean edge error; 5,457 of 5,457 positions agree (research/13 and the port's tests) | The labels are exact, so no slice has label noise. |
| Consistency flags | Plan; the critique response lists errors that pass all checks | M2 measures flag recall and false alarms per kind of damage. |
| Position disagreement | Plan; one controlled study of the two routes (research/06) | A missed notehead gives no disagreement. |
| Ensemble or two readers | [1906.02530](https://arxiv.org/abs/1906.02530), [2206.13089](https://arxiv.org/abs/2206.13089) (abstracts opened) | Two readers from one generator share its blind spots. |
| Test-time augmentation | [2103.10374](https://arxiv.org/abs/2103.10374) (abstract opened) | As a selection rule it beat random choice by 0.8 to 2.9 mAP. |
| Calibrated score | [2405.20459](https://arxiv.org/abs/2405.20459), [2004.13546](https://arxiv.org/abs/2004.13546) (abstracts opened) | Calibration depends on box position and size; fit it per class. |
| Known MusicXML | Plan (M5); [1904.01941](https://arxiv.org/abs/1904.01941) (full text opened) | A text detector used the same idea with word lengths. |
| Corrections | Viewer design note | The sample is biased toward flagged cells. |

More on confidence in recognition of text and music:

- Text recognisers are "consistently overconfident"; calibration at word level cut the calibration error up to 7 times. (Source, abstract opened: [2012.12643](https://arxiv.org/abs/2012.12643).)
- Confidence as an input raised error-detection F1 in most cases, for example from 0.23 to 0.34. (Source, opened: [2409.04117](https://arxiv.org/html/2409.04117v1).)
- For music detection, wrong boxes "usually have low confidence", by inspection only. A cut at 10 % raised precision on real pages from 35.7 % to 41.9 %. (Source, opened: [the real-scan study](https://transactions.ismir.net/articles/10.5334/tismir.157).)
- The negative report from homr concerns a sequence decoder. A detector score for one small box may behave differently. (My reading; the signal comparison tests it.)

A label-free estimate of real error: the agreement of two networks on unlabelled shifted data tracks their accuracy there. (Source, abstract opened: [2206.13089](https://arxiv.org/abs/2206.13089). Tested on classifiers, not on detectors.)

Which pages to show the owner first is an active-learning question. Two studies chose the middle band of uncertainty, not the worst cases. (Sources, opened: the first two rows of D.3.)

## Appendix D. Sources

Status words: "full" = I opened the full text or most of it; "abstract" = I opened the abstract page only; "summary" = I saw a search summary only; "recalled" = from memory, not opened. All pages were read through a tool that summarises them, so check a number before you quote it elsewhere.

### D.1 Model-guided generation of synthetic data

| Source | What I take from it | Status |
|---|---|---|
| [Learning to Simulate, 2019](https://arxiv.org/abs/1810.02513) | Policy gradient over about 21 simulator parameters (a tally; the paper states no total). Car segmentation on real data: 0.480 with random parameters, 0.579 learned, 0.778 with real training data. 600 iterations, each with several trainings. | full |
| [Meta-Sim, 2019](https://arxiv.org/abs/1904.11621) | Matches feature statistics of renders and real images, plus a task loss on 100 labelled real images. Car detection: 63.7 to 66.7 AP. | full |
| [AutoSimulate, 2020](https://arxiv.org/abs/2008.08424) | A differentiable approximation makes the search up to 50 times faster. | abstract |
| [Automatic domain randomisation, 2019](https://arxiv.org/abs/1910.07113) | Each range widens when performance at its edge passes a threshold and shrinks when it fails. At equal time: 13.3 real successes against 2.7 for fixed ranges. | full (first half) |
| [Active Domain Randomization, 2019](https://arxiv.org/abs/1904.04762) | Uniform sampling of simulator parameters gives weaker, high-variance policies. | abstract |
| [Teacher-Student Curriculum Learning, 2017](https://arxiv.org/abs/1707.00183) | Sample the task with the steepest learning curve; also sample tasks that get worse. | abstract |
| [Prioritized Level Replay, 2021](https://arxiv.org/abs/2010.03934) | Score by learning potential; rank the levels; mix in a staleness term. Test return 128 % of uniform sampling. Gains only with score and staleness together. | full |
| [Generative Teaching Networks, 2019](https://arxiv.org/abs/1912.07768) | A generator trained by gradients through the learner's training. No labels with geometry; does not transfer. | abstract |
| [Closing the Sim-to-Real Loop, 2019](https://arxiv.org/abs/1810.05687) | Adapts the distribution of simulator parameters from a few real runs. | abstract |
| [BayesSim, 2019](https://arxiv.org/abs/1906.01728) | Infers a posterior over simulator parameters from real observations; better than uniform priors. | abstract |
| [RandAugment, 2019](https://arxiv.org/abs/1909.13719) | Random augmentation with no search came within 0.3 mAP of a searched policy on COCO. | abstract |
| [Prioritised training (reducible holdout loss), 2022](https://arxiv.org/abs/2206.07137) | High loss alone selects noisy and unlearnable points. Prefer points that are learnable and not yet learnt. | abstract |
| [Group distributionally robust optimisation, 2020](https://arxiv.org/abs/1911.08731) | Multiply each group weight by exp(step × loss). Works only with strong regularisation or early stopping; small groups need a margin. | full |
| [Targeted against general synthetic data for a detector, 2026](https://neurips.cc/virtual/2026/180063) | 111 images per variant, small detector. No reliable gain of targeted over general data. Too small to settle the question. | poster page |
| [Failure-driven synthesis in a document-parsing report, 2026](https://arxiv.org/abs/2609.36136) | Diagnose errors, generate variants that keep the hard factor, validate on a frozen hard set with regression checks. No ablation and no numbers for this loop. | full (section 2.3.2) |
| [Synthetic data by imitation of failure cases, 2021](https://openaccess.thecvf.com/content/ICCV2021W/AVVision/html/Kishore_Synthetic_Data_Generation_Using_Imitation_Training_ICCVW_2021_paper.html) | Collect detector failures, imitate them with randomised renders, retrain, repeat. | summary (the page refused the fetch) |
| [Targeted Data Generation, 2023](https://arxiv.org/abs/2305.17804) | Keep a generated subgroup only when its expected benefit exceeds its expected harm elsewhere. | abstract |
| [3DB, 2021](https://arxiv.org/abs/2106.03805) | A renderer with controlled scene parameters finds model weaknesses. | abstract |
| [Simulated plus unsupervised learning, 2017](https://arxiv.org/abs/1612.07828) | An adversarial refiner makes renders look real; a term keeps the labels valid. | abstract |

### D.2 Slices

| Source | What I take from it | Status |
|---|---|---|
| [SliceLine, 2021](https://mboehm7.github.io/resources/sigmod2021b_sliceline.pdf) | Slices are conjunctions of attribute values. Score in appendix E. Default minimum size max(32, n/100). | full (PDF text) |
| [Slice Finder, 2019](https://arxiv.org/abs/1807.06068) | A slice must pass an effect-size threshold and a significance test. Many tests need false-discovery control. | full |
| [Slice Tuner, 2021](https://arxiv.org/abs/2003.04549) | One learning curve per slice; an optimiser sets the amount per slice. New data for one slice changes the curves of others. | abstract |
| [Domino, 2022](https://arxiv.org/abs/2203.14960) | Slice discovery in embedding space found 36 % of 1,235 planted slices. | abstract |
| [The Spotlight, 2021](https://arxiv.org/abs/2107.00758) | Finds regions of poor performance in the last-layer representation, with no group labels. | abstract |

### D.3 Active learning and hard examples

| Source | What I take from it | Status |
|---|---|---|
| [Active learning for music recognition, 2026](https://arxiv.org/html/2611.25975) | The most and the least uncertain samples did no better than random choice. Samples near a quartile did best. | full |
| [MolParser, 2024](https://arxiv.org/html/2411.11098v4) | Five models vote; images with agreement between 0.6 and 0.9 go to annotators. Accuracy on real images: 51.9 % to 76.9 %. | full |
| [Robust and reproducible active learning, 2022](https://arxiv.org/abs/2002.09564) | Under strong regularisation, active learning shows little or no gain over random choice. | abstract |
| [Online hard example mining, 2016](https://arxiv.org/abs/1604.03540) | Train on the regions with the highest loss; gains on two detection benchmarks. | abstract |
| [Consistency-based active learning for detection, 2021](https://arxiv.org/abs/2103.10374) | Inconsistency under augmentation as the selection signal: +2.9, +2.8, +0.8 mAP over random choice. | abstract |
| [Plug and Play Active Learning, 2024](https://arxiv.org/abs/2211.11612) | Uncertainty weighted by a difficulty per class, then a diversity step. | abstract |
| [Focal loss, 2017](https://arxiv.org/abs/1708.02002) | A loss that lowers the weight of easy examples. | recalled |

### D.4 Pseudo-labels and self-training

| Source | What I take from it | Status |
|---|---|---|
| [Character-level text detection with weak supervision, 2019](https://arxiv.org/abs/1904.01941) | A model trained on synthetic text makes character boxes on real words. The known word length gives a confidence. Formula in appendix E. | full |
| [Unbiased Teacher, 2021](https://arxiv.org/abs/2102.09480) | Pseudo-labels in detection are biased toward frequent classes; a class-balance loss corrects it. | abstract |
| [Cross-Domain Adaptive Teacher, 2022](https://arxiv.org/abs/2111.13216) | After a domain shift the teacher's pseudo-labels contain many false detections. | abstract |
| [Self-training for text recognition, 2021](https://arxiv.org/abs/2104.13037) | Lines are chosen by confidence. Character error fell by up to 38 % on print and 55 % on handwriting. | abstract |
| [Unsupervised synthetic-to-real adaptation for music, 2024](https://ismir2024program.ismir.net/poster_45.html) | Feature alignment between synthetic and unlabelled real images; early notation only. | summary |

### D.5 Documents and music

| Source | What I take from it | Status |
|---|---|---|
| [Real-scan study of the DeepScores team, 2024](https://transactions.ismir.net/articles/10.5334/tismir.157) | Numbers in section 3.4. 51 blank scanned pages serve as backgrounds. A steep drop outside a staff space of 8 to 12 px. | full |
| [DeepScores: open issues, 2018](https://arxiv.org/abs/1810.05423) | A weighted loss for rare symbols failed. 12 crops of rare symbols per page gave a "preliminary" gain. | full |
| [Degradation model validation, 2000](https://www.haralick.org/journals/i1209.pdf) | Fit a degradation model to real scans; accept it only if a two-sample test cannot tell real from simulated. | first page |
| [Classifier two-sample tests, 2017](https://arxiv.org/abs/1610.06545) | A classifier near chance accuracy means that two samples match. | abstract |
| [Nearest-neighbour detection of outliers, 2022](https://arxiv.org/abs/2204.06507) | The distance to the nearest training features marks inputs outside the training distribution. | abstract |
| [Text super-resolution in the wild, 2020](https://arxiv.org/abs/2005.03341) | Synthetic down-sampling is too simple a model of real low-resolution photos. | abstract |
| [Learn to Augment, 2020](https://arxiv.org/abs/2003.06606) | A small network learns warps that are hard for the text recogniser, jointly with it. | abstract |
| [Pull request 244 of homr, 2026](https://github.com/liebharc/homr/pull/244) | The quoted remark on confidence and errors; an open draft. | full |
| [Calibration of detectors under domain shift, 2022](https://arxiv.org/abs/2209.07601) | A loss term that improves calibration inside and outside the domain. | summary |

I searched once for a closed loop in handwritten mathematics. I found synthetic generation by composition of symbols and no error-driven loop. (Summary only.)

## Appendix E. Formulas

Lower end of the 95 % interval of a slice error (score interval for a proportion), with `e = e_s`, `n = n_s`, `z = 1.96`:

```
L_s = ( e + z²/(2n) − z · sqrt( e(1−e)/n + z²/(4n²) ) ) / ( 1 + z²/n )
```

Two examples for a measured error of 10 %: with 30 symbols, `L_s` = 3.5 %; with 300 symbols, `L_s` = 7.1 %. This is why the loop asks for 300. (My arithmetic.)

Score of a slice in SliceLine, for comparison (Source, full text opened):

```
sc(S) = α · ( ē_S / ē − 1 ) − (1 − α) · ( n / |S| − 1 )
```

- `ē_S` = mean error in slice S; `ē` = mean error over all rows.
- `n` = number of all rows; `|S|` = number of rows in the slice.
- `α` = weight of error against size, between 0 and 1.

SliceLine prefers large slices, because data is scarce there. Our generator can enlarge any slice. So the loop uses a size rule only for the evidence (`L_s`), not for the priority. (My reading.)

The shares `q(s)` in section 2 are proportional to the priority. Prioritized Level Replay found shares by rank better than proportional shares. Switch to rank if few slices dominate. (Source, full text opened; the advice is my reading.)

Reach score of a real cell `x`:

```
r(x) = d_k(x) / median over held-out renders of d_k
```

- `d_k(x)` = distance from `x` to its k-th nearest training render, in the reader's feature space.
- A value of `r` above the 99th percentile of held-out renders marks the cell as outside reach. (Not tested.)

Confidence of a weak label, copied from the text detector in D.4:

```
conf = ( N − min(N, |N − N_read|) ) / N
```

- `N` = number of notes and rests in the MusicXML bar; `N_read` = the number in the reading.
- The text detector used `conf` as a loss weight and replaced labels below 0.5.
- The plan's rule is stricter: keep a cell only when the whole reading equals the bar.

Equal compute means four equal things: the starting checkpoint, the number of gradient steps, the batch size, the number of new cells.

## Appendix F. Tests and sizing

### F.1 Design of each test

#### Seed noise and timing

1. Train three small readers that differ only in the seed.
2. Report the spread of each metric per slice.
3. Report the training speed in cells per second.

#### Resolution curve on real scans

1. Reduce each OLiMPiC development system to the target staff space. Then enlarge it to the cell size.
2. Do the same with its same-bar render.
3. Compare the error of scan and render at each size.

The reader is built for ensemble staves, and piano cells are harder in content. The comparison with the same-bar render removes that content effect. Before M4 no bar boxes exist on real scans, so the score is per system.

#### Comparison of uncertainty signals

The labels come from three places:

- held-out renders give exact symbol labels;
- OLiMPiC gives the truth per bar or per system through its MusicXML;
- RealScores gives symbol boxes on 12 real pages, once fetched.

Score each signal alone, and one logistic mix of all signals. Report the area under the ROC curve and the precision at the owner's review budget.

#### Targeted against uniform data

Start three continuations from one checkpoint, with equal steps and equal counts of new cells. Use three seeds for each.

| Variant | New cells come from |
|---|---|
| control | the base distribution |
| static balancing | a minimum count per class and position bin; no model |
| slice-ranked | the shares `q(s)` from the slice table |

Report four sets: fresh held-out renders, the worst tenth of slices, the regression set, the real steering data.

#### Recovery of hidden parameters

1. One agent builds a pseudo-real set from held-out works, with one held-out font and hidden damage settings.
2. A second agent, without knowledge of the settings, runs the mapping methods of section 3.3.
3. Score the rank that each method gives to the hidden knobs.
4. Score the gap that one targeted round closes, against the gap that uniform data closes.

#### Fitted against wide damage ranges

1. Train one reader with wide hand-set damage ranges.
2. Train one reader with ranges fitted to the staff-line statistics of steering scans. Use equal compute.
3. Score both on the held-back half of the real steering data.
4. Add a search over at most six knobs only if the fit wins.

### F.2 Arithmetic

- Cells per page: 131,219 bars × 4 staves ÷ 8,249 pages ≈ 64. The two counts come from 196 and 195 scores, so this is approximate.
- Render speed: 0.56 pages per second per core × 64 ≈ 36 cells per second per core, clean pages only.
- One round of 200,000 cells: 3,125 pages ÷ 0.56 = 5,580 core-seconds ≈ 1.6 core-hours.
- The damage step will add time. It is not measured.
- Assumed base training run: 8 GPU-hours for about 1 million cells. Not measured.

| Test | Runs | GPU-hours |
|---|---|---|
| Seed noise and timing | 3 runs of quarter size | 6 |
| Resolution curve | inference only | 2 |
| Comparison of signals | inference, augmentation passes | 4 |
| Targeted against uniform | 3 variants × 3 seeds, quarter size | 18 |
| Recovery of hidden parameters | 1 base run without the hidden font; 4 continuations | 16 |
| Fitted against wide damage | 2 variants × 3 seeds, half size | 24 |

The sum is 70 GPU-hours. A knob search in the last test adds about 16. A base reader for the targeting test adds 8 if M3 has none yet.

Agent-hours are working time of one agent per test: 2, 3, 4, 8, 8 and 8. The hidden-parameter test needs two agents, so that one does not know the settings.

## Appendix G. What I did not verify

- I ran no project code and measured nothing new. All "Measured" labels point to files in the repository or to numbers from the orchestrator.
- The render speed on the cluster and the corpus statistics come from the orchestrator's brief. I found no file that records them.
- Every proposal marked "Not tested" is untested: the staff-line measurements, bar-range rendering, the score edits, the reach score.
- The training cost of the reader is an assumption.
- I did not check which OLiMPiC split holds each Lieder work. The split by work needs that join.
- I did not check the terms of RealScores or of OSSQ-OMR.
- The dataset card of the quartet scans does not say how the scans became 1024 px wide. (Opened.)
- Sources with status "abstract" or "summary" may say more, or less, than I report.
