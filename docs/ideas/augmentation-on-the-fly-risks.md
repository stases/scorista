# Scan damage on the fly: the case against, and what survives it

Date: 2026-12-04. Role: the sceptic. A second study designs the best on-the-fly module; this one looks for where on-the-fly damage is wrong, risky or not worth it here. No training was run. One CPU timing job and one small order-of-operations check were run (appendix B).

Tags. **[source]** = a page I opened (appendix C). **[project]** = this repository's files, logs or code. **[measured here]** = measured for this note. **[judgement]** = my reasoning, no evidence.

## Verdict

**On the fly for some operations, baked for others.**

- **Bake, once per clean page, with a few draws per page (start with 4):** the engraving weight (it lives in the renderer), the print step (blur, smooth noise, threshold, ink spread, holes, specks at the clean page's resolution), the page geometry (scale to the target staff space, fan, bend, skew, crop) and the final bilevel or grey reduction. In short: the whole `engraved_*` recipe, with labels mapped and the recipe written to `page.json`. Reader cuts are cut from these damaged pages.
- **On the fly:** photometric operations at the model's input size (contrast, exposure, additive noise, mild blur, JPEG, specks) and a small affine jitter (translation, a few percent of scale). Each costs 2 to 60 ms and either moves no label or moves it by a pure affine map.

Why, in one line each:
1. The damage that closes the measured gap costs seconds per page today, not milliseconds: 4.3 s per `engraved_low` draw on one core, 2.4 times the cost of rendering a new page **[measured here]**.
2. That damage only makes physical sense on the whole page, before the cut and before any rescale **[measured here, toy; judgement]**.
3. The current trainer's safeguards would silently measure the clean distribution under on-the-fly damage **[project: code read]**.

The owner's instinct is right for the cheap scan effects. It is not yet justified for the expensive print effects. The weaker objections (reproducibility, validation drift, resume) are engineering. They are fixable, and fixing them is cheap.

## The objections in one table

| # | Objection | Evidence | Survives? | Severity here |
|---|---|---|---|---|
| 1 | On-the-fly pushes toward cheap transforms; the gap is in expensive ones | Real lines are 0.25 to 0.33 staff spaces thick, against 0.075 for renders **[project]**. The fitted `engraved` presets need print steps at page resolution **[project]**. These cost 0.6 to 1.1 s per step per page **[measured here]** | Yes | High |
| 2 | Wrong order of operations after a cut or rescale | The reader sees a 7 px scan enlarged 2.86 times. Page-first damage gives a staff line of 0.30 or 0.45 staff spaces, depending on sub-pixel phase; the same damage after the cut gives 0.10 to 0.30 **[measured here, toy]**. The reader trainer already rotates cuts by up to 1° **[project]**, which no cut ever shows | Yes | High for the reader, medium for layout |
| 3 | Labels go wrong silently | The damage presets need labels grown by a computed `ink_margin` **[project]**. Ultralytics drops boxes 2 px or narrower after its affine step **[project: library code]**. Thresholding can erase a staff line that its label still claims **[judgement]**. Training plots are off, and logged samples are read from disk, not from the loader **[project]** | Partly: the risks exist baked too, but on the fly nobody sees them | Medium-high |
| 4 | Lost reproducibility and analysis | Per-sample recipes exist and can be replayed **[project]**. Ultralytics' worker random state is not keyed to the sample; a resume replays the first epoch's random stream **[project: library code]** | Weakly: fixable with a per-sample seed | Low-medium |
| 5 | Validation drifts away from training | Presets are being refitted today **[project]**. The fixed baked validation set has no link to the ranges **[project]**. BatchNorm re-estimation uses clean training images **[project: code read]** | Yes, until versioned | Medium |
| 6 | Throughput and failure in practice | Layout would need about 236 cores per GPU at 4.3 s per page; the share is 16 **[measured here + project estimate]**. RAM cache and persistent workers interact with damage **[project: library code]**. The collapse was not caused by augmentation outliers **[project]** | Yes, for page-level damage | High for layout |
| 7 | More draws per page is worth less than more pages | No study compares online and offline augmentation at equal compute for documents or OMR **[searched]**. Augmentation multiplicity helps at fixed updates **[source]**. Reusing expensive upstream data costs little accuracy **[source]** | Open; one experiment settles it | Unknown |

## 1. Realism against variety

- The measured gap is a weight gap, not a noise gap. Real staff lines are 0.25 to 0.33 staff spaces thick, with ragged edges and beams fused to the lines; Verovio draws 0.075 **[project]**. A staff space is the distance between two adjacent staff lines, the unit of size.
- Two things close that gap. The first is the engraving weight, set as renderer options plus beam thickening in `engraving.py` on branch `m1/scan-look`. It is fixed when the page is rendered and cannot change per sample in a loader **[project]**. The second is the print step of the `engraved_*` presets: blur, smooth noise, threshold, spread and blots, applied in the clean page's own pixels before the scan geometry **[project]**.
- The cheap effects matter least. The geometry prototype lost almost nothing to rotation up to 2°, curvature, blur, noise and JPEG **[project: docs/layout/README.md]**. The generic `scan_low` preset even thins strokes (`ThinStrokes`), the opposite direction from the real pages **[project]**.
- The variety budget goes to the wrong axis. With a fixed pool of P clean pages, on-the-fly damage gives endless damage draws but only P engraving draws, and engraving weight is the axis that differs most from the real scans **[judgement]**.
- Counterpoint, taken seriously: nothing forces an on-the-fly module to skip the print step. It is just slow (objection 6). The risk is a drift in what gets built, not a law **[judgement]**.

## 2. Order of operations

- The reader trains on cuts (cells, two-bar windows, strips) that the cutter resamples to 20 px per staff space, after an affine fit to the five staff lines that removes tilt **[project: cells/README.md]**. On the real pages the cutter enlarges a 7 px scan by 2.86 times.
- Physically, three things happen in this order: printing and the bilevel scan (at 29 to 34 px per staff space for these editions), then reduction to 7 px, then the cutter's enlargement. Thresholding and ink spread at 20 px after the cut skip the 7 px quantisation.
- Toy check **[measured here]**: one synthetic staff line, eight sub-pixel phases, seen at 20 px per staff space. Page-first (threshold at 7 px, then enlarge) shows 0.30 or 0.45 staff spaces, jumping with the phase. Cut-first (the same blur and threshold at 20 px) shows 0.10 to 0.30. These are two different distributions. Only the first resembles the 7 px pipeline. One line and one threshold were tested; this is an illustration, not a calibration.
- Geometry after the cut is wrong in a different way. The cutter removes tilt, so a real cut has only the residual curvature left after a line fit. The reader trainer's Ultralytics jitter rotates strips by up to 1° **[project: `AUGMENT` in reader/train.py]**. Over a 1,280 px strip that moves the ends by 22 px, 1.1 staff spaces, a tilt no real cut shows **[arithmetic]**.
- Bend applied to a short cut degenerates. A page-scale bow over a two-bar window is nearly a straight line, which the cutter's fit would have removed anyway **[judgement]**.
- Does doing it right force the expensive path? For the reader, yes: page-level print and geometry first, then the cutter on the damaged page with the mapped staff lines. A local version is possible (crop the page region with a margin, damage it, cut it), but it still costs about 0.27 s per cut for `engraved_low` on a 1,280 × 400 crop **[measured here]**. For the layout model the whole page is the sample, so the path is page-level by definition.

## 3. Label exactness

- Ink grows beyond its box. The `engraved` presets come with an `ink_margin` rule: every mapped box must grow by a derived number of pixels, because blur followed by threshold and spread moves ink edges **[project: m1/scan-look, uncommitted]**. A loader that maps boxes but forgets this margin trains slightly tight boxes, with no error raised.
- Ultralytics drops thin boxes after its affine step. `box_candidates` keeps a box only if its width and height are both strictly over 2 px and its area keeps 10% **[project: Ultralytics 8.4.226 code]**. At 20 px per staff space a default Verovio stem is 2 px wide, so stems can disappear from the targets on some draws and not others. Not measured on our data; count it.
- A label can survive while its ink does not. Threshold and `ThinStrokes` can erase a staff line of about 0.5 px at 7 px per staff space, while its label stays and teaches the model to see ink that is not there **[judgement]**. This project already had that bug once: invisible notes with labels, caught only by an image check **[project: M0 gate, CLAUDE.md]**.
- Crops: `map_polyline` drops any label cut by the page edge, while its ink stays. The result is an unlabelled mark trained as background **[project: damage/geometry.py]**. At page level the crop margins are small (0.4 to 0.6%), so the effect is rare.
- How anyone notices. With baked data, the generator's pixel check (label against ink) can run over every damaged page once. On the fly, nobody sees the samples: the trainer sets `plots=False`, which turns off Ultralytics' training-batch images, and its "sample images" are read from the files on disk, i.e. the clean pages, not from the loader **[project: reader/train.py]**. This is the strongest on-the-fly-specific part of objection 3.

## 4. Reproducibility and analysis

- The library already supports replay: `Recipe.to_dict()` plus a seed regenerates a draw exactly **[project]**. So on-the-fly data need not be irreproducible.
- The default plumbing is not reproducible, though. Ultralytics seeds each worker's random state once per loader. Its loader is persistent across epochs. A resume builds a new loader from the same fixed seed, so after a requeue the damage stream restarts as in epoch 0 **[project: ultralytics/data/build.py]**. Changing the worker count or the batch size changes every sample's damage.
- The error-per-slice loop measures errors on fixed held-out data, so its measuring side does not break **[project: docs/ideas/uncertainty-targeted-data.md]**. What breaks is decision 5 ("every rendered cell records all generator settings"): a training page's `damage` field would stay null, and the "nearest training renders" step has no record to read **[project: decisions.md, formats.md]**.
- Per-batch parameter statistics cannot replace the record. They lose the link between a sample, its settings and its error **[judgement]**. A per-sample log of (sample id, epoch, seed, recipe, per-sample loss) can replace it, and it would even give more draws to regress error on settings than a baked set does. Ultralytics returns a batch-summed loss, so this needs a custom hook **[judgement]**.
- Verdict on 4: real cost, fixable. Use a seed derived from (run seed, sample id, epoch) in the main process.

## 5. Validation and model selection

- Drift is concrete today. The `engraved` presets are being fitted to the real pages right now. Any baked validation set made with `scan_low` or with today's ranges goes stale tomorrow, and curves across that change are not comparable **[project]**.
- BatchNorm re-estimation would measure the wrong thing. Before every validation the trainer re-estimates the EMA model's BatchNorm statistics on 640 training images with validation transforms (`validation_view` sets `augment = False` and swaps in the validation transforms) **[project: reader/train.py]**. With damage in the training transforms, those 640 images are clean. Statistics fitted on clean images, applied to damaged validation images, can depress validation scores. They also make `val/bn_drift_sd`, the early warning for stale statistics, large for a harmless reason **[judgement]**.
- Model selection. `best.pt` is chosen on rendered validation data. With damage this selects for our synthetic damage, not for real scans **[judgement]**. The 70 real validation pages exist and have MusicXML counts **[project]**.
- Version together: the damage code commit, the preset name and a hash of its ranges, the renderer and engraving ranges, and the validation set's id. All of these go into the run config and into the validation set's manifest, with a refusal to start, or a loud warning, when they differ. This applies to baked data too.

## 6. Throughput and failure in practice

- Cost per draw, one core of the `all` partition (Xeon Gold 5118), synthetic 2,480 × 3,508 page **[measured here]**:

| Preset | Page | 1,280 × 400 cut |
|---|---|---|
| `scan_low` | 0.67 s | 37 ms |
| `scan_full` | 3.9 s | 0.20 s |
| `engraved_low` | 4.3 s | 0.27 s |
| `engraved_full` | 31 s | 1.8 s |

  Where `engraved_low` spends its time on a page: smooth noise 0.86 s, hole blots 0.56 s (a max filter), geometry 1.1 s (warp plus minification). The photometric steps at output size take 2 to 60 ms each. A page render costs about 1.8 s (0.56 pages per second per core) **[project: M0 gate]**. Decoding a baked damaged page from PNG costs 3 to 5 ms **[measured here]**.
- What the GPU consumes. The layout model is estimated at about 55 pages per second **[project: report 06, scaled, not measured]**. At 4.3 s per page that is about 236 cores per GPU, against a fair share of 16. Even a tenfold speed-up needs 24 cores. The reader consumes about 200 strips per second **[project: measured rate]**: `scan_low` on cuts fits in about 8 cores, page-first `engraved_low` does not (about 40 cores, at 20 strips per page) **[arithmetic]**.
- The code can be made faster (OpenCV remap, coarse-grid noise), and the delta CPUs may be faster than this node. Neither has been measured **[judgement]**.
- Ultralytics pitfalls **[project: library code]**:
  - Damage placed inside `load_image` gets frozen by `cache=ram`, which stores the first draw for the whole run.
  - The persistent loader never sees changes made in the main process, such as an epoch counter or a new range, unless `reset()` is called.
  - With `rect=True`, an image that outgrows its precomputed batch shape is letterboxed down, which silently changes the staff space.
- The collapse. The collapse diagnosis found the stored BatchNorm means 3 to 5 standard deviations off, with no single training strip, clean or augmented, that far out **[project: collapse diagnosis log]**. Augmentation did not cause it. Heavier, more varied damage raises the batch-to-batch spread of activation statistics, so stale running statistics become more likely at a high learning rate. The guard against that (re-estimation) is mis-aimed under on-the-fly damage (section 5) **[judgement]**.

## 7. Literature and the economics of one more draw

- OMR detection, online: ScoreAug composites renders onto 51 real blank scanned pages "on-the-fly", with blur, rotation, brightness and contrast. It raised AP on real scans from 36.0 to 56.5, and to 73.7 with full-page training; renders fell from 87.6 to 83.3 **[source]**. The operations are cheap, and the real paper probably carried much of the gain **[judgement]**.
- OMR, offline: Transcoda runs its degradation in a "multi-stage offline pipeline". Removing the degradation worsens OMR-NED from 65.76 to 76.95 **[source]**. SMT++ generates pages during training with a curriculum (implied, not stated outright) **[source]**. OLiMPiC's simple augmentation cut scanned SER from 59.9 to 17.7% **[project: research/04]**.
- So both routes work in OMR. None of these papers compares them **[searched; none found]**.
- General results:
  - Several augmentation draws per image lower test error even at a fixed number of updates **[source: Fort et al., abstract]**.
  - Augmentations can be worth more than extra real data when they are diverse, mainly on small and medium data **[source: Geiping et al., abstract]**.
  - Reusing expensive upstream outputs ("data echoing") matches the baseline with less upstream compute **[source: Choi et al., abstract]**.
  - Read together: a new draw on an old page is worth something, but echoing an expensive page is cheap and loses little **[judgement]**.
- Document damage libraries are slow per page: Augraphy's own benchmark lists 0.09 to 0.83 images per second for its page-level effects (BookBinding, BadPhotoCopy, Letterpress, NoiseTexturize) on two cores **[source]**.
- The economics here. The brief priced a damage draw at milliseconds. That holds only for photometric operations at output size. The draws that model the measured gap cost 2.4 times a new page today **[measured here]**. A new page brings new content and a new engraving draw. A new damage draw brings neither. With fitted, narrow presets, the extra value of draw number 5, 10 or 30 on the same page is probably small **[judgement]**. Experiment below.

## Conditions that would change the verdict

1. The experiment below shows that a fresh draw every epoch beats 4 baked draws per page on the real validation pages by more than the noise between seeds. Then invest in fast page-level damage and move geometry on the fly.
2. A page-level `engraved` draw, including decoding, falls to about 0.25 s per page per core on delta's CPUs, and the layout model's real consumption is measured. Then 16 cores feed a GPU, and the cost objection falls.
3. The renderer outputs separate ink layers per class (staff lines, stems, beams, glyphs), so that stroke weight becomes a per-sample dilation per layer. Then the realism axis can vary per sample, and on the fly gains its strongest argument.

## Safeguards before trusting the first on-the-fly (or hybrid) run

1. A sample dump. At step 0 and every 1,000 steps, write 32 training samples exactly as the model sees them, after every Ultralytics transform, with boxes drawn and their recipe and seed beside them. Log them to W&B. An agent opens the first dump before the run is allowed past epoch 1.
2. A parity test. For a fixed (sample id, seed), the loader's image and labels equal those of the reference path (`sample_recipe` → `apply_recipe` → `map_box`), and then the cutter, bit for bit. Run the generator's label-against-ink check on the dumped samples: every label has ink, and no large ink component lacks a label or an ignore box.
3. Per-sample seeds: derived from (run seed, sample id, epoch) in the main process and passed with the index. Log (id, epoch, seed) per batch. The epoch counter continues across a resume.
4. Label accounting: targets per class before and after the damage and the Ultralytics affine step. Alert when any class loses over 1%. Boxes grow by `ink_margin`.
5. BatchNorm re-estimation on damaged training samples with fixed seeds, not on clean ones.
6. Versioning: damage commit, preset, range hash and engraving ranges stored in the run config and the validation manifest; a mismatch stops the run.
7. Placement: damage after any cache read; image size fixed before batch shapes; an assert that the staff space after letterboxing is within 2% of the target.
8. Model selection and stopping also on the 70 real validation pages (counts and line offsets), not only on rendered validation data.

## The experiment that settles the main open point

Question: at equal training steps, is a fresh draw every epoch worth more than a few baked draws per page, and is a new page worth more than either?

Key trick: a fresh draw every epoch with no repeats is statistically the same as baking E draws per page for E epochs. So all arms can be baked, and the result says what on the fly would buy, without building it first.

| Arm | Clean pages | Draws per page | Page views |
|---|---|---|---|
| A, equivalent to on the fly | 2,000 | 30 (one per epoch) | 60,000 |
| B | 2,000 | 4 | 60,000 |
| C | 2,000 | 1 | 60,000 |
| D, more pages | 8,000 | 1 | 60,000 |

- Model: the layout detector (YOLO26 small, then the line fit), `engraved_low` damage, 2 seeds per arm.
- Scored on the 70 real validation pages: system, staff and bar counts against MusicXML, plus staff-line offset in staff spaces (many lines per page, so more statistical power than counts). Also scored on held-out damaged renders.
- Decision:
  - A beats B beyond seed noise: on-the-fly page damage is worth making fast.
  - A ≈ B: bake about 4 draws per page.
  - D beats A: spend CPU on new pages and engravings, not on new draws.
- Cost **[arithmetic, from the measured rates]**: rendering 8,000 pages is about 4 CPU-hours. Damage is about 100 CPU-hours, most of it in arm A, about an hour on 120 delta cores. Training is 8 short runs of about 0.5 GPU-hour each, about 4 GPU-hours, plus about 6 agent-hours. The same design works for the reader once real cuts can be scored.

Until then: the first layout run that was switched to on-the-fly damage should not be read as evidence, for or against, until safeguards 1, 2, 5 and 6 exist.

---

## Appendix A. Detail behind the objections

**Engraved preset order** (branch `m1/scan-look`, uncommitted): GaussianBlur, FieldNoise, Threshold, Spread and two Blots in the clean page's pixels; then Scale, Warp (fan plus bow and S modes), Rotate, Translate and Crop as one map; then Threshold(128) for the bilevel variant or Exposure for the grey 7 px variant. The order is right: print, then scan. It is also what makes the preset page-level and slow.

**Ultralytics details read** (8.4.226): `RandomPerspective.box_candidates(wh_thr=2, ar_thr=100, area_thr=0.1)`, with strict `>` on width and height. `BaseDataset.load_image` returns `self.ims[i]` when it is cached. `InfiniteDataLoader` keeps one persistent iterator and is reset only on `reset()`. Workers are seeded from `torch.initial_seed()`; the loader generator is seeded with a constant plus the rank plus the seed. In the reader trainer, `plots=False`, and `choose_samples` picks files from the image folder.

**What on the fly does well, stated fairly.** No storage. No re-bake when ranges change. Unlimited draws of continuous scan geometry (real staves fan and bend continuously). A natural fit with Ultralytics' own cheap transforms. With per-sample logging, possibly better damage-to-error analysis than a baked set. Re-baking is the owner's speed concern. In wall time it is modest here: 20,000 pages × 4 draws × 4.3 s = 96 CPU-hours, under an hour on 120 cores of the data node, in one job.

## Appendix B. Measurements made for this note

- Timing job: one core, `all` partition (Intel Xeon Gold 5118, 2.3 GHz), Python 3.12, damage code from branch `m1/scan-look` (uncommitted, read only). Synthetic page 2,480 × 3,508 px at 21 px per staff space: staves with 0.075-space lines, noteheads and stems every 2.2 spaces. Cut: the top-left 1,280 × 400 px of that page.
  - 6 page draws and 20 cut draws per preset; medians reported. The job ran the script twice, and the two medians agree within 1%.
  - Real pages are denser in ink. Time is mostly per pixel, so the error should be modest **[judgement]**.
  - Delta's CPUs were not timed.
- Step profile: one `engraved_low` draw and one `scan_low` draw on the same page, timed step by step (figures in section 6).
- Order toy: one staff line, 8 sub-pixel phases.
  - Page-first: box reduction to 7 px per staff space, threshold 160, bilinear enlargement to 20 px.
  - Cut-first: bilinear to 20 px, Gaussian blur of 0.05 staff spaces, threshold 160.
  - Thickness: rows darker than 64 in a 100-column band, divided by 20, giving page-first 0.30 / 0.30 / 0.30 / 0.45 / 0.45 / 0.45 / 0.45 / 0.45 and cut-first 0.10 / 0.20 / 0.15 / 0.15 / 0.25 / 0.20 / 0.20 / 0.30 staff spaces.
- The scripts are in the agents' cache folder for this task (`aug-risks`), not in the repository.

**Arithmetic.**
- Layout loader budget: 16 cores / 55 pages per second = 0.29 s per page. At 4.3 s per page: 4.3 × 55 = 236 cores.
- Reader: 64 × 3.0 to 3.4 steps per second = 192 to 218 strips per second. `scan_low` on cuts: 0.037 × 200 = 7.4 cores. Page-first `engraved_low` at 20 strips per page: 0.21 s × 200 = 43 cores.
- Rotation: 1,280 × tan 1° = 22 px = 1.1 staff spaces at 20 px.
- Experiment damage: 60,000 + 8,000 + 2,000 + 8,000 draws × 4.3 s ≈ 93 CPU-hours.

## Appendix C. Sources opened

- Real-world music object recognition (ScoreAug), TISMIR 2024: https://transactions.ismir.net/articles/10.5334/tismir.157
- Transcoda, 2026: https://arxiv.org/html/2605.10835
- Sheet Music Transformer++: https://arxiv.org/html/2405.12105v4
- Fort et al., Drawing multiple augmentation samples per image during training efficiently decreases test error (abstract): https://arxiv.org/abs/2105.13343
- Geiping et al., How much data are augmentations worth? (abstract): https://arxiv.org/abs/2210.06441
- Choi et al., Faster neural network training with data echoing (abstract): https://arxiv.org/abs/1907.05550
- Tremblay et al., Training deep networks with synthetic data: bridging the reality gap by domain randomization (abstract): https://arxiv.org/abs/1804.06516
- Augraphy README with its per-augmentation benchmark (Augraphy 8.2, Tobacco3482, two-core Xeon Gold 6226R): https://github.com/sparkfish/augraphy
- Searched, nothing found: a study comparing online and offline augmentation at equal compute for document or music images.

Project files used: `docs/decisions.md`, `docs/gates/M0.md`, `docs/ideas/` (README and both studies), `docs/formats.md`, `docs/layout/README.md`, `docs/layout/06-risks-and-experiment-plan.md`, `research/04-synthetic-rendering-and-labels.md`, `src/scorista/damage/`, `src/scorista/cells/` (commit 23114b4), `src/scorista/reader/train.py`, `docs/cluster.md`, branch `m1/scan-look` (uncommitted damage presets and `engraving.py`), the collapse diagnosis log, and Ultralytics 8.4.226 source.
