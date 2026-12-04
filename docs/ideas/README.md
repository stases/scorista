# Training on generated data: conclusions so far

Date: 2026-12-04. This note records what the project concluded about two ideas of the owner: an endless stream of generated training data ("infinite data"), and generating data aimed at the places where a model is weak. It is a summary. The evidence, sources and proposed experiments are in the two studies next to this file: [infinite-data-random-scores.md](infinite-data-random-scores.md) and [uncertainty-targeted-data.md](uncertainty-targeted-data.md).

Nothing here has been tested on our own models yet. The studies read the literature and ran small checks of the generator; they trained nothing. Every conclusion below is a reading until the experiments at the end have run.

## Terms

The generator is the program in `src/scorista/generator/`. It renders a score with Verovio and derives an exact box, class and staff position for every drawn symbol, so its labels cost nothing. A cell is one staff in one bar, the unit the reader model sees. The reader is the object detector (YOLO26) that finds the symbols in a cell. A random score is a score sampled by a program under the rules of notation, with no musical intent. A slice is a group of cells that share attribute values, for example "notehead on a far ledger line inside a dense chord".

## The two ideas in one picture

```
 real scores (finite) ─────┐
                           ├─► GENERATOR ─► images + exact labels ─► train READER
 random scores (endless) ──┘        ▲                                     │
                                    │                                     ▼
                     raise the share of weak slices ◄── error per slice on held-out data
```

The random-score sampler supplies new content. The error table steers what the sampler and the generator produce. Both studies say that at least half of the sampling must stay unsteered.

## Conclusions on endless random data

Random scores are valid training data for the reader, because reading a symbol is a local visual task. They are not valid as the only data. In every study the report opened, a mixture of random and real content beat either one alone; one study on handwritten staves reports error 0.284 for random only, 0.337 for real only and 0.260 for half and half, at 63,000 staves each. A second study, on printed chords with identical rendering, found that random content alone stopped improving at 11.5% error, against 3.3% with about 1,170 real scores. No source tested random content on a symbol detector, so our own comparison would be new evidence. The planned form is therefore about half random scores and half renders of real music.

Random content teaches symbol shapes and staff positions correctly. It teaches class frequencies and typical symbol combinations wrongly, which is why the mixture is needed. It must not train anything that learns rhythm or musical context, such as a later learned assembler: a model trained on random rhythm learns habits that real music does not have.

More volume is not the gain. Reported returns flatten early, under one point for ten times more data. What random data buys is coverage of rare cases on demand (far ledger lines, rare clefs, dense chords, nested tuplets), no overlap with the sealed test works, and no licence question.

Random page layouts are of no use to a layout model. The page structure must stay realistic even when the notes are random.

A first sampler works with the generator. A 110-line prototype wrote random scores of which 12 of 12 loaded cleanly; 20 rendered strips in five fonts gave no unlabelled mark in 6,241 labels, and 1,666 of 1,666 noteheads agreed between the two position readings. That is a small sample from one process. The estimated rate is 125,000 to 213,000 cells per CPU-hour, which means the CPU cores that come with one GPU can feed it; this rate is an estimate and was not measured in parallel.

The sampler's first use needs no GPU: it is an endless test generator for the round trip of milestone M2 (score in, score out).

## Conclusions on data aimed at weak regions

The loop is worth building only in its simplest form: measure the error per slice on held-out data, raise the sampling share of the weak slices, retrain, and check a fixed regression set so that nothing else got worse. No learned sampler (reinforcement learning, Bayesian optimisation, bandits) is built unless a test at equal compute shows that slice-ranked data beats plain class balancing by more than the noise between seeds.

The largest weak region is expected to be the difference between renders and real scans, not a rare symbol. One published music-symbol detector rose from 36.0 to 56.5 AP on real scans through real paper backgrounds with blur and rotation, and to 73.7 with more full-page training, and lost about 4 points on renders on the way (87.6 to 83.3). Forgetting is therefore real, and the fixed regression set is required.

An error on a real scan maps back to generator settings in three ways. Content is known from the MusicXML of the paired scan, so slicing by content is direct. Scan damage can mostly be measured from the staff lines (staff space, line thickness, blur, skew, breaks) and fitted. Engraving style has no setting beyond Verovio's five fonts and its layout options, so it ends in a list of cases the generator cannot reach. Those need the owner's corrections in the app, a second renderer, or fine-tuning on real pages.

Reweighting alone adds no variety. Octave lines occur in about 210 of 131,219 quartet bars, so more of them must come from the random sampler, not from drawing the same bars more often.

The real scans that may steer the loop are piano music (OLiMPiC and the Lieder pages) and, under the split the owner confirmed for now on 2026-12-04, the two real validation quartets. The study was written before that split and counted all seven quartet works as sealed. The five sealed test works never steer anything.

## What both studies say matters more than the notes

The single renderer and the realism of scans are larger risks than the choice of notes. Random notes do nothing against a narrow engraving style. More fonts or a second renderer are added only if errors on real scans point to symbol shapes.

## What this requires now

Milestone M1 must record, for every rendered cell, all generator settings that produced it and one row of attributes (classes present, position range, context, font, layout options, damage settings). Without this record neither idea can be evaluated or steered later. The generator also needs scan-damage code and an index of bars by content; both are missing today.

## Experiments that decide

1. Real, random and half-and-half training data for the reader at equal sample count and equal compute, tested on held-out renders of real music, on DeepScoresV2 and on the real validation scans. The first step renders 100,000 random strips and runs one short training; about 1 GPU-hour, 15 CPU-hours.
2. Three readers that differ only in the seed, to measure the noise per slice; about 6 GPU-hours.
3. Three continuations of one checkpoint at equal compute: more plain data, fixed class and position balancing, slice-ranked data; about 18 GPU-hours. If slice-ranked data does not beat fixed balancing on the worst tenth of slices, the loop is dropped.

The two studies propose more tests than these three, about 170 and 70 GPU-hours in total. All GPU figures rest on assumptions nobody has measured yet (8 GPU-hours for one base training run in one study, 500 cells per second of training in the other). The first detector run on DeepScoresV2 will give that number.

## Addendum, 2026-12-04: where scan damage runs

The owner decided that scan damage runs on the fly in the data loader. Two analyses followed: a design with measurements ([augmentation-on-the-fly-design.md](augmentation-on-the-fly-design.md)) and a critical review ([augmentation-on-the-fly-risks.md](augmentation-on-the-fly-risks.md)). They agree on more than they differ.

Agreed. Damage is sampled per sample as a scan of the page, not as a distortion of the model's input: geometry on the page, blur, noise and JPEG at the scan's own resolution, then the resize to the model input with the inference code. Rotating or blurring a cut after it has been straightened and rescaled produces pictures no real cut shows. Validation sets are baked once with the same code and versioned with the damage ranges. Each sample is seeded from the run seed, the epoch and the sample index. Ultralytics' own training transforms are replaced, not tuned, because one of them drops every box 2 px or less wide even when all augmentation settings are zero.

Measured (one CPU core). The existing library takes about 0.5 s per page; the same geometry as one OpenCV remap takes about 16 ms. A full page view for the layout model costs 22 to 84 ms depending on scan size, a reader cut 5 to 29 ms, so 3 to 8 loader workers feed one GPU and no GPU implementation is needed. The print effects of old engravings (ink spread, binarisation, blots) cost 3 to 31 s per page in their first, unoptimised form.

The open point. Whether those print effects can be made fast enough for the loader, or should be baked in a few versions per clean page. The design proposes computing them only on the region the model sees; the critic proposes baking about four versions per page until an experiment shows that fresh draws beat a few fixed ones. The experiment that settles it trains the same model at equal steps on 2,000 pages with 30 draws each, 4 draws each, 1 draw each, and on 8,000 pages with 1 draw each, and scores all four on the 70 real validation pages; about 4 GPU-hours.

Safeguards required before an on-the-fly run counts as evidence: a dump of samples exactly as the model receives them, with boxes, opened by a person or an agent; a parity test against the reference library; BatchNorm re-estimation on damaged samples; counts of targets per class before and after the transform chain.
