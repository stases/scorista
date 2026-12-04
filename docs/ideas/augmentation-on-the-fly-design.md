# Scan damage on the fly: design

Recommendation: do it on the fly, as one function that draws a page-level scan per sample and computes only the pixels the model sees (whole page or one cut), with a single `cv2.remap` and scan effects at scan resolution. It needs 6 to 8 CPU loader workers per GPU and no GPU path. Calling the existing library per sample is too slow, and damaging the cut gives the reader the wrong picture.

Date: 2026-12-04. Status: design and CPU measurements; nothing is built. Tags: [measured] = timed for this note; [code] = read in this repository or in the installed Ultralytics 8.4.226; [judgement] = my reading; [estimate] = arithmetic on stated assumptions.

## Recommendation in detail

1. Yes, on the fly, but not by calling the existing library per sample and not by damaging the cut. The library as it is costs 0.5 s per 1500 x 2100 page and 73 ms per 400 x 1280 strip on one core [measured]; that needs about 60 CPUs per GPU for the layout model and about 27 for the reader. The fair share is 16.
2. Build one function that draws a page-level scan per sample and computes only the pixels the model will see: the whole page for the layout model, the footprint of one cut for the reader. One `cv2.remap` does all geometry. Blur, noise, binarisation and JPEG run at scan resolution, then the result is resampled to the model input exactly as inference does. Measured cost per Slurm CPU, under load: 9 to 56 ms per reader strip and 42 to 63 ms per layout page.
3. That fits on 6 to 8 loader workers per GPU. A GPU batch path is not worth building now.
4. Store clean pages as raw arrays, not PNGs. Keep the library's recipes and label maps as the single definition of a damage. Seed every sample from (run seed, epoch, index). Bake the validation sets with the same function.

## Terms

| Term | Meaning |
|---|---|
| clean page | the generator's render: 2480 x 3507 px, 21.25 px per staff space, 8-bit grey |
| scan resolution `s_scan` | px per staff space of the simulated scan; real pages run from about 7 (1024 px copies) to about 33 (originals) |
| scene | everything that defines one simulated scan of one page: `s_scan`, the geometric map, print effects and scan effects |
| view | what one model sees: a page at the layout model's scale, or a cut for the reader |
| cut | a cutter output (`docs/formats.md` section 6): an affine map `to_page` fitted to the staff lines, resampled bilinearly at 20 px per space |
| print effects | ink spread, ragged edges, specks and holes, made on paper before scanning; they act at clean resolution |
| scan effects | blur, paper tone, uneven light, noise, binarisation, JPEG, made by the scanner; they act at scan resolution |
| knob vector | about 15 numbers per sample that summarise its scene, for logging |

## The design in one picture

```
OFFLINE, once per dataset                 LOADER WORKER, per sample (CPU)                           GPU
render (2 s per page)                     seed = (run seed, epoch, index)
  -> page.npy (raw uint8, memory-mapped)    -> scene: s_scan, geometry G, print + scan effects
  -> page_half.npy (half resolution)        -> labels: map points through G (vectorised)
  -> labels.npz: glyph boxes (later hulls), -> view: page (layout) | cut fitted by the cutter on the
     stroke ends + offsets, curve points,       mapped staff lines (reader)
     staff-line polylines, ownership        -> read only the clean pixels the view needs
                                            -> print effects at clean resolution
                                            -> one cv2.remap to scan resolution
                                            -> scan effects at scan resolution
                                            -> resample to the model input (cutter affine /
                                               staff-space resize: the inference code)
                                            -> labels into view pixels; clip; target or ignore
                                            -> image, labels, knob vector  ---------------------->  train step
```

## Where each operation runs

| Operation | Place | Measured cost (one core, single process) | Why there |
|---|---|---|---|
| Render page | offline, render time | 2 s per page (given) | too slow per sample |
| Store page as raw array; half-resolution copy | offline, once per dataset | PNG decode 32 ms per page; a strip's region from a memory map 0.13 ms | the PNG decode alone costs more than all damage of a strip [measured] |
| Glyph outline (convex hull, about 16 points) | offline, render time (generator change) | not measured | makes boxes tight under any map; box corners are enough for a first version [judgement] |
| Random scan staff space `s_scan` | loader, inside the one map | free (part of the remap) | it must come before the scan effects, because noise grain, JPEG blocks and threshold edges live in scan pixels [judgement] |
| Rotation, bend, perspective, shift, page crop | loader, one `cv2.remap` with the scale | 1500 x 2100: map 3 ms + remap 13 ms (library: 219 ms); 400 x 1280: 0.6 + 2 ms (library: 34 ms) | one resampling, as the library already requires; maps built on 16 px blocks are within 0.0024 px of exact [measured] |
| Cutting into cells, windows, strips | loader, after the page geometry: the cutter's own line fit on the mapped staff lines, computed only on the cut's footprint | whole reader view 5 to 29 ms (below) | the reader then sees what inference gives it; damage applied to the cut gives the wrong distribution (next section) |
| Ink spread, print threshold, ragged edges, specks, holes | loader, at clean resolution, on the clean region of the view | 3 x 3 erode 0.08 ms per strip, 1.6 ms per clean page; the branch's FieldNoise and holes 0.8 s and 1.1 s per clean page | physically before the scan. The branch implementation is too slow per sample; a `cv2` rewrite on the region is needed, about 5 to 10 ms per strip [estimate] |
| Blur | loader, scan resolution | `cv2.GaussianBlur` 0.7 ms per strip, 4 ms per 1500 x 2100 (Pillow: 6.5 and 39 ms) | blur width is a property of the scanner, in scan pixels |
| Noise | loader, scan resolution | `cv2.randn` 2.7 ms per strip, 17 ms per page; numpy normal 7 and 45 ms | grain size is in scan pixels |
| Binarisation | loader, scan resolution, after blur and noise | 0.04 ms per strip | edge position depends on blur and threshold together |
| Paper tone, uneven light | loader, as a function of page coordinates evaluated on the region | 1.2 ms per strip | cuts of one page stay consistent; costs nothing extra |
| Bleed-through | loader: mirrored region of another page from the memory map | 0.45 ms per strip | needs random access to other pages, which raw arrays give |
| JPEG | loader, scan resolution, blocks aligned to the scan page's 8 px grid | 1.9 ms per strip, 12 ms per page (`cv2` and Pillow equal) | block size is in scan pixels |
| Resample to the model input | loader, with the inference code (cutter affine, or staff-space resize) | 1.3 ms per strip | training sees the same interpolation as inference |
| Anything on the GPU per batch | nothing now | estimated 5 to 10 ms per batch (appendix E) | the CPU path fits; revisit only if a loader starves |

## Where the simple answer is wrong

1. "Run the library in the loader." Its numpy and Pillow code is 5 to 40 times slower than the `cv2` equivalents (table above, [measured]). The engraved presets on the scan-look branch (work in progress, not merged) cost 2.9 s per page (low resolution) and 15 s (full resolution, which upsamples) [measured]. The recipes and the label map are right; the pixel execution must be replaced. A `cv2.remap` of the same map matches the library's resample within 1 grey level, mean difference 0.0002 [measured].
2. "Damage the cut." At inference the cutter fits the staff lines and straightens them with a vertical shear, not a rotation: its matrix is `[[sx, 0, left], [slope*sx, sy, top]]` [code: `cells/cutter.py`, `_fit`]. A page rotated by θ therefore reaches the reader with level staff lines and stems leaning by θ [arithmetic]. A rotation applied to the cut tilts the staff lines instead, a picture the reader never gets. The current reader augmentation does exactly that (`degrees=1.0` in `AUGMENT`, `reader/train.py`) [code]. A page bend seen through a cut is a near-affine map plus a small sag that the fit cannot remove: up to 0.25 staff spaces over a whole staff, 0.1 over a 1280 px strip piece, 0.01 over one cell, at the library's largest bend [arithmetic, appendix B]. Computing the page scene but only on the cut's footprint gives the exact answer at cut cost.
3. "Apply blur, noise and JPEG to the model input." A 7 px scan is enlarged 2.9 times to the reader's 20 px. Its noise grain, JPEG blocks and binarised edges are 2.9 times coarser than effects applied at 20 px [arithmetic]. Scan effects belong at scan resolution.
4. "Turn Ultralytics' augmentation knobs to zero." `RandomPerspective` still runs and still filters boxes: `box_candidates` drops every box 2 px or less wide or tall, and every box with an aspect ratio of 100 or more [code: `ultralytics/data/augment.py`, `RandomPerspective.apply_instances` and `box_candidates`, `wh_thr=2`, `ar_thr=100`]. At 7 px per space a barline is about 1 px wide [layout report 06], so any thin layout class would vanish silently. The training transforms must be replaced, not tuned.
5. "Drop labels that the crop cuts." The library's `map_box` returns None for any box that leaves the canvas [code: `damage/geometry.py`]. In training that leaves visible ink without a label, which teaches "background". Use the cutter's rule: clip, keep as a target if at least 0.6 of it is visible, otherwise mark it as an ignore region [code: `cells/labels.py`, `annotations`].
6. "Seed from the worker." Ultralytics seeds each worker from torch's initial seed [code: `data/build.py`, `seed_worker`] and reseeds the trainer on resume with `seed + 2 + RANK + epoch` [code: `engine/trainer.py`, `_setup_train`]. Damage drawn from those streams changes with the worker count and on every resume. Seed each sample from (run seed, epoch, index) instead.
7. "BatchNorm statistics are unaffected." `validation_view` copies the training dataset with augmentation off before it re-estimates BatchNorm [code: `reader/train.py`, `validate` and `recalibrate_bn`]. If damage is tied to the augment flag, the statistics come from clean images while validation is damaged. The BatchNorm view must draw damage with a fixed seed.
8. "Let Ultralytics cache images." With augmentation on and no RAM cache, each worker keeps a buffer of up to `min(n, 8 x batch, 1000)` loaded images for mosaic [code: `data/base.py`, `load_image`, `max_buffer_length`]. At 8.7 MB per clean page that is up to 4.5 GB per worker for the reader's batch of 64 [arithmetic]. A RAM cache of damaged images would freeze the damage. Bypass `load_image`; read memory-mapped clean arrays.

## How labels move

One rule for all kinds: map points through the page geometry G, then through the view's map (inverse cut affine, or the staff-space resize), then build the box from the mapped points. Map all points of a sample in one vectorised call. The library's per-box Python loop costs 38 ms for 200 boxes; one vectorised call for the same 800 corners costs 0.14 ms [measured].

| Label | What is mapped | How the box is rebuilt |
|---|---|---|
| Glyph box | its 4 corners plus edge midpoints; later its stored hull | box of the mapped points. Corners overstate the width of a tall glyph by height x sin θ (a clef at 2 degrees: 0.24 spaces) [arithmetic]; hulls remove this |
| Stroke (beam, stem, ledger, hairpin: `segments`) | both ends; the offset vector through the local Jacobian at the stroke's middle | the four corners `p ± o`, `q ± o`; exact for affine maps [code: `docs/formats.md`]. A leaning stem's box is wider because its ink is wider |
| Curve (slur or tie) | 4 control points through the local affine map at the curve's centre; width by the local scale | sample 16 points along it, box ± width/2. The error under bend is far below a pixel over a slur's length [judgement] |
| Staff lines | polylines densified to at most 16 px, every vertex | the cutter fits lines to them (reader); staff and system boxes for the layout model come from the mapped lines ± half a line width |
| Barline, bracket, text, ignore region | as glyph boxes | as glyph boxes |

Cut by the crop or the cut edge: clip the mapped outline to the view. Keep it as a target if the visible share is at least `min_visible` (0.6, as the cutter); otherwise make it an ignore region. Never drop it. Note: the training loss consumes no ignore regions today [code: no ignore handling in `reader/train.py`]; that is a separate change in the loss, not in this module.

Ink spread and tight boxes. Spread by radius r moves every ink edge out by r; a threshold at level L after a print blur σ moves it by σ Φ⁻¹(L/255) (0.32 σ at L = 160) [arithmetic]. Both are symmetric, so centres and staff-line rows do not move. Rule: grow each target box by this sample's expected edge shift, in view pixels, which may be negative. A stroke whose width after the shift falls below 0.5 px becomes an ignore region, because its ink may vanish. Do not grow targets by the scan-look branch's `ink_margin`: it is an upper bound for "is all ink inside the box" checks [code: its docstring], and it would inflate every box.

### One signature for both models

```python
def damaged_view(
    page: CleanPage,          # memory-mapped clean array (+ half-resolution level), staff space, page id
    labels: PageLabels,       # all labels in clean page pixels: points, strokes, curves, boxes, ownership
    view: PageView | CutView, # PageView(model_staff_space, canvas) | CutView(staff, cells, kind, CutParams)
    config: DamageConfig,     # ranges and presets; versioned, hashed
    seed: tuple[int, ...],    # (run seed, epoch, index), fed to numpy.random.SeedSequence
    *,
    back_page: CleanPage | None = None,  # for bleed-through
) -> tuple[np.ndarray, ViewLabels, DamageRecord]:
    """ViewLabels: targets (class, box, staff position, geometry) and ignore boxes in view pixels.
    DamageRecord: the scene as Recipe.to_dict(), the seed, the knob vector."""
```

Inside: sample the scene (a library `Recipe`); compile its geometry (library); map the labels; for a `CutView`, run the cutter's fit and labelling (`cells.cutter._fit`, `cells.labels.annotations`) on the mapped page labels, unchanged; read the clean region; print effects; one remap; scan effects; resample to the view. The cutter code is thus shared by training and inference [judgement].

## Measurements

Node: `all` partition, Xeon Gold 5118, CPU only, 8 Slurm CPUs; all nodes here, `delta` included, count two hardware threads per core [code: `scontrol`]. One thread per process, as in Ultralytics' loader. Source: three rendered quartet pages of the app sample bundle.

| Path | One process | 8 processes on 8 Slurm CPUs: rate, time per sample |
|---|---|---|
| Reader cut, 1280 x 400, scan at 7 px per space | 5.0 ms | 879 per s, 8.6 ms |
| same, scan at 12 | 8.1 ms | 532 per s, 15 ms |
| same, scan at 20 | 15 ms | 274 per s, 29 ms |
| same, scan at 30 | 29 ms | 143 per s, 56 ms |
| Layout page from the half-resolution copy, scan at 7 (821 x 1156) | 22 ms | 188 per s, 42 ms |
| same, scan at 9.1 (1068 x 1502) | 34 ms | 126 per s, 63 ms |
| same, scan at 14 (1643 x 2311) | 84 ms | 50 per s, 161 ms |
| Library `apply_recipe`, 1500 x 2100, size kept | 499 ms | not run |
| Library `apply_recipe`, 400 x 1280 | 73 ms | not run |
| Library, whole clean page to 7 to 10 px per space | 376 ms | not run |
| Library, whole page damaged, then one cut | 215 ms (scan 7), 976 ms (scan 25) | not run |

Eight processes take about twice as long per sample as one, which fits two threads per core [judgement]. The per-Slurm-CPU figures are the ones to size jobs with.

Loader workers per GPU [estimate]:

- Reader, 190 strips per second needed. Half the scans at 7 to 10 px, half at 18 to 33 px gives about 26 ms per sample per Slurm CPU, so 5 workers. Capping the scan render at 20 px (a finer scan is reduced to 20 by the cutter anyway) brings it to about 20 ms and 4 workers. Add about 1 ms per sample for Ultralytics' formatting and collation (not measured) and one CPU for the main process: 6 workers, 8 Slurm CPUs. The current job script gives 6 CPUs and 2 workers (`CPUs // 3`) [code], which would starve the GPU.
- Layout model, 55 to 68 pages per second needed at about 1.5 megapixels (layout report 06, an estimate itself). At 7 to 9 px per space: 16 to 24 pages per second per Slurm CPU, so 3 to 4 workers. If the model runs at 14 px per space, the GPU needs fewer pages (about 25 per second); render the scan at its own resolution and enlarge, as inference would: 2 to 4 workers. Total 6 to 8 Slurm CPUs.
- GPU batch path (appendix E): about 5 to 10 ms per batch against a 330 ms step [estimate, not measured]. It would save most loader CPU time but needs padded per-sample source regions, a JPEG emulation, CPU parity for the baked sets, and the labels stay on the CPU anyway. Not worth it while 8 CPUs per GPU suffice [judgement].

## Reproducibility and bookkeeping

Seeding. Each sample gets `np.random.default_rng(SeedSequence([run_seed, epoch, index]))`. The module never touches global random state. Worker count, worker order and resumes then change nothing. The epoch reaches the workers through the sampler: a small `EpochSampler` in the main process yields `(epoch, index)` pairs with a permutation seeded by (run seed, epoch). It reads the trainer's epoch on its first iteration and counts up after that. This works because Ultralytics 8.4.226 starts the workers lazily, on the first iteration [code: `data/build.py`, `InfiniteDataLoader.__init__`], which comes after `resume_training`.

Replay. Any training sample can be regenerated from (run seed, epoch, index), the module version and the config hash. So no per-sample log is needed.

Logging what the model saw. Each sample returns its knob vector in the batch dict. Ultralytics' collate passes unknown keys through as tuples [code: `YOLODataset.collate_fn`; `Format` keeps other keys]. The trainer's `preprocess_batch` stacks them. Every 1000 steps, log the 5th, 50th and 95th percentiles per knob and the share of samples with binarisation, bleed-through and JPEG to the `damage/` section of W&B. Keep cumulative histograms (about 15 knobs x 20 bins) in the run's state file and the checkpoint metadata. The later error-per-slice table relates errors on fixed sets to these exposure counts.

Fixed validation sets. Bake three, with the same `damaged_view` and seeds (validation seed, 0, index):

1. matched: the training distribution; this keeps curves comparable;
2. sweep: one knob at a time over 4 to 5 levels, the others at their median, for error per damage setting;
3. clean renders, to see forgetting.

The real validation scans stay the real target. Each baked set is a new folder `derived/<name>-damage-v<N>`, never overwritten. It records the module version, config hash, seed, source page ids with their SHA-256, OpenCV and libjpeg versions, and the image checksums. Each image's annotation file holds its `DamageRecord`; page-level sets put it in page.json `render.damage` [code: `docs/formats.md` leaves its fields to the damage task]. A test rebakes 10 samples in the pinned environment and compares bytes. Baking freezes the images against later code changes, which is the reason to bake rather than regenerate with fixed seeds. It costs about 2 CPU-minutes per 5,000 samples [estimate from the table].

## Ultralytics 8.4.226: what to switch off, where to hook, what breaks on resume

All file names are in the installed package and were read for this note [code].

Off: mosaic, mixup, cutmix, copy-paste, flips, `degrees`, `translate`, `scale`, `shear`, `perspective`, `hsv_*`, `bgr`, `multi_scale` (it rescales the batch on the GPU and breaks the fixed staff space; `models/yolo/detect/train.py`, `preprocess_batch`), `close_mosaic` (it resets the loader), `cache`. Set them to 0 even though the hooks below bypass them, so that the run config states what happens. Albumentations is not installed in the lock file, so it is inactive [code: `uv.lock`].

Keep: `rect=True` with a single batch shape, as `StripDataset.set_rectangle` already does. `DetectionTrainer.get_dataloader` turns shuffling off if batch shapes differ, so layout pages are padded to one fixed canvas. Keep `Format`, `collate_fn`, the validator, EMA and the checkpointing in `reader/train.py`.

Hooks, in the `strip_classes()` family of `reader/train.py`, or a page twin for the layout model:

| Override | Ultralytics origin | Change |
|---|---|---|
| `get_labels` | `YOLODataset.get_labels` (`data/dataset.py`) | index of (page, view) pairs from page folders and `labels.npz`, not YOLO text files and `labels.cache` |
| `get_image_and_label` | `BaseDataset.get_image_and_label` (`data/base.py`) | call `damaged_view`; return image, `Instances`, the knob vector; never call `load_image` |
| `build_transforms` | `YOLODataset.build_transforms` calls `v8_transforms` (`data/augment.py`) | training: pad to the fixed canvas, then `Format`; validation: unchanged (baked images) |
| `get_dataloader` (trainer) | `DetectionTrainer.get_dataloader` calls `build_dataloader` (`data/build.py`) | pass `EpochSampler`, `shuffle=False` |
| `preprocess_batch` (trainer) | as above | collect knob vectors for logging |
| `validate` (trainer) | the existing BatchNorm re-estimation | the BatchNorm view draws damage with a fixed seed |

On resume: Ultralytics reseeds torch with `seed + 2 + RANK + epoch` and rebuilds the loaders, so its own shuffle differs from an uninterrupted run [code: `engine/trainer.py`, `_setup_train`]. The epoch-seeded sampler and per-sample seeds make a resumed run see exactly the samples an uninterrupted run would; runs stop only at epoch ends [code: `reader/train.py`]. An out-of-memory retry rebuilds the loaders mid-run (`_build_train_pipeline`); the sampler then rereads the trainer's epoch. What can still break: a change to the damage code or config between a stop and the requeue. Add the module version and config hash to the dataset identity that `plan_start` already checks, so that such a resume refuses to start.

## Staged plan

| Stage | Content | Cost |
|---|---|---|
| 0, now, for the first layout training | raw-array page store with a half-resolution copy; `Geometry` maps on 16 px blocks plus `cv2.remap` inside the library, with a parity test against the current resample (at most 1 grey level); scan effects in `cv2`; `PageView`; vectorised labels with the clip, target or ignore rule; per-sample seeds and `EpochSampler`; replaced `build_transforms`; BatchNorm view with a fixed seed; knob logging; bake script for the matched and clean sets; config hash in the dataset identity | 5 to 6 agent-hours, 0.5 CPU-hours |
| 1, with generator pages for the reader | `CutView` through the cutter's fit and labelling on mapped page labels; stroke and curve rebuild; ink-spread box rule and the thin-stroke ignore rule; sweep validation set; job script to 8 CPUs and 6 workers | 4 to 6 agent-hours |
| 2, after the scan-look branch merges | its print effects (field noise, holes, specks, spread) as `cv2` code on regions, with statistical parity tests against the branch's versions; bleed-through from memory-mapped pages; glyph hulls stored at render time | 4 to 5 agent-hours, plus about 2 for the generator change |
| Separate | loss that skips ignore regions (YOLO26 loss in Ultralytics) | 2 to 3 agent-hours |
| Only if a loader starves | GPU batch path with `grid_sample` | 8 to 10 agent-hours |

What the layout-first training needs from stage 0 now, even before the rest: replace `v8_transforms` (item 4 of "where the simple answer is wrong"), per-sample seeds, damage in the BatchNorm view, raw-array pages, and scan effects at scan resolution.

---

## Appendix A. All timings

Single process, one thread, median of 5 to 25 repeats after a warm-up; 1500 x 2100 and 400 x 1280 inputs are the clean render reduced with `INTER_AREA` and cut; "size kept" recipes are sampled `scan_full` recipes with the scale step replaced by one that keeps the size [measured].

| Operation | 400 x 1280 | 1500 x 2100 | 2480 x 3507 clean |
|---|---|---|---|
| library `apply_recipe`, size kept (13 steps incl. threshold) | 73.0 | 499 | |
| library `Geometry.resample` | 34.2 | 219 | |
| library steps: ThinStrokes / Paper / Exposure / GaussianBlur / MotionBlur / Noise / Speckle / JPEG / Threshold | 15.1 / 1.9 / 0.5 / 6.3 / 3.4 / 7.2 / 0.2 / 2.3 / 0.4 | 95.9 / 27.8 / 2.5 / 43.2 / 22.9 / 59.2 / 1.1 / 14.0 / 2.3 | |
| map at every pixel (numpy, float64) | 15.4 | 147 | |
| map on 16 px blocks + `cv2.resize` | 0.6 | 3.3 | |
| `cv2.remap` bilinear (float maps / fixed-point maps) | 2.1 / 2.0 | 12.8 / 15.3 | |
| `cv2.GaussianBlur` σ 1 / Pillow | 0.67 / 6.5 | 4.2 / 39 | 11.7 / 120 |
| noise: numpy normal / `cv2.randn` int16 / precomputed bank, random offset | 6.9 / 2.7 / 0.35 | 45 / 17 / 1.9 | 138 / 48 / 5.4 |
| `cv2.threshold` / 3 x 3 erode / 5 x 5 irregular erode | 0.04 / 0.08 / 0.15 | 0.28 / 0.47 / 0.87 | 1.1 / 1.6 / 2.7 |
| JPEG q75 encode and decode, `cv2` / Pillow | 1.9 / 2.0 | 11.9 / 11.9 | 30 / 29 |
| paper tone x light field (numpy) / exposure LUT | 1.2 / 0.27 | 10.7 / 1.6 | 63 / 4.4 |
| bleed-through blend | 0.45 | 3.0 | 9.5 |
| `INTER_AREA` reduction to a third | 1.3 | 2.7 | 19.6 |
| decode PNG, Pillow / `cv2`; `np.load` of `.npy`; strip region from a memory map | | | 32 / 35; 2.8; 0.13 |

Scan-look branch, working copy of 2026-12-04, not merged [measured]: `engraved_low` on a whole clean page 2,855 ms, `engraved_full` 15,066 ms (its output is larger than the source), a 400 x 1280 strip with `engraved_full` 919 ms. Its print steps on a clean page: GaussianBlur 119, FieldNoise 802, Threshold 6.5, Spread 14, holes (Blots) 1,186, specks (Blots) 23 ms.

Per-stage profile of the proposed paths, one process, ms per sample [measured]:

| Stage | Reader, scan 7 | Reader, scan 30 | Layout, scan 9.1 | Layout, scan 14 |
|---|---|---|---|---|
| scene, cut fit, regions / read page | 0.73 | 0.76 | 0.54 | 0.64 |
| read + prefilter clean region / compile + prefilter | 0.29 | 0.18 | 1.76 | 0.23 |
| map + remap | 0.87 | 10.3 | 14.3 | 37.4 |
| spread + blur | 0.14 | 3.7 | 2.3 | 6.7 |
| paper x light + noise (bank) | 0.57 | 7.3 | 6.8 | 22.1 |
| threshold + JPEG | 0.75 | 5.7 | 8.1 | 18.4 |
| cutter affine resample | 1.3 | 1.35 | | |
| labels (2,400 / 3,000 points) | 0.30 | 0.37 | 0.29 | 0.37 |

Two things to know: at scan resolutions above the cut's 20 px, the scan region grows (1947 x 656 at 30 px) and dominates. The profile used a float32 noise bank; `cv2.randn` per sample costs about 2 ms more per strip and keeps every sample reproducible from its own seed alone.

## Appendix B. Bend seen through a cut

The library's bend is y = r (2x/W − 1)², with r up to 0.006 W [code: `sample_recipe`]. Its second derivative is 8r/W². The best straight line over a span L misses a parabola by at most (second derivative) L²/16 = (r/2)(L/W)² = 0.003 W (L/W)². With W = 117 staff spaces (the render's width): a whole staff (L about 0.85 W) 0.25 spaces; a strip piece of 1280 px at 20 px per space (64 spaces) 0.105 spaces; a cell of 20 spaces 0.010 spaces [arithmetic]. The cutter fits each strip piece separately [code: `_cuts`]. So cells and windows see an affine map, and strips see a small sag that the reader must tolerate (0.25 spaces is where a pitch step flips, layout report 05). Whole-staff strips would need the warp version of `to_page` that `docs/formats.md` section 6 defers.

## Appendix C. Label details

- Densify before mapping, at most 16 px between points; the remap's 16 px blocks are within 0.0024 px of the exact map, so labels and pixels agree [measured].
- A local Jacobian for stroke offsets: differentiate the map numerically at the stroke's middle (two extra mapped points).
- Boxes smaller than 1 px after mapping: grow to 1 px around their centre. No `box_candidates`-style filter.
- Ownership (target or ignore) is decided by the cutter after damage. A mark that the damage pushes across a cell border changes owner, exactly as it would on a real scan [judgement].
- Layout pages: a page crop of 0 to 0.6 % of the size [code: `sample_recipe`] rarely cuts a staff. Clipped staves below 0.6 visible become ignore regions, which the loss must learn to skip (see the separate stage).

## Appendix D. Ultralytics references (8.4.226, installed package)

- `data/augment.py`: `v8_transforms` (Mosaic, `RandomPerspective`, CopyPaste, MixUp, CutMix, Albumentations, RandomHSV, two RandomFlips); `RandomPerspective.get_params` uses `rect_shape` when present; `apply_instances` clips and filters with `box_candidates(wh_thr=2, ar_thr=100, area_thr=0.10)`.
- `data/dataset.py`: `YOLODataset.build_transforms` forces mosaic, mixup and cutmix to 0 when `rect`; validation uses `LetterBox(scaleup=False)`; `collate_fn` stacks `img`, concatenates `bboxes`, `cls`, and passes other keys as tuples.
- `data/base.py`: `get_image_and_label` calls `load_image`; `load_image` buffers images when augmenting without a RAM cache (`max_buffer_length = min(n, 8 x batch, 1000)`); `cache` is `ram`, `disk` or none.
- `data/build.py`: `build_dataloader` seeds a torch generator from `torch.initial_seed()`; `seed_worker` seeds numpy and `random` per worker; `InfiniteDataLoader` forks workers on first iteration and repeats its sampler forever (`_RepeatSampler`); prefetch factor 4 in training.
- `engine/trainer.py`: `_setup_train` reseeds on resume and calls `_build_train_pipeline` before `resume_training`; the epoch loop resets the loader at `close_mosaic`; an out-of-memory retry rebuilds the pipeline.
- `models/yolo/detect/train.py`: `get_dataloader` turns shuffling off when rect batch shapes differ; `preprocess_batch` applies `multi_scale` on the GPU.

## Appendix E. GPU estimate (not measured)

A batch of 64 strips of 400 x 1280 is 33 megapixels. Bilinear `grid_sample` reads a float grid (8 bytes per pixel), gathers four inputs (mostly from cache) and writes 4 bytes. At about 50 bytes per pixel and roughly 900 GB/s on an RTX 6000 Ada, that is about 1.7 ms. Separable blur, noise, threshold and a `max_pool2d` for spread add 2 to 3 ms. A JPEG emulation (block DCT and quantisation) adds 2 to 5 ms. The total is 5 to 10 ms against a measured step of about 330 ms (3 steps per second), 2 to 3 % of GPU time. All inputs are assumptions. The CPU would still read regions, map labels and pad sources of different sizes per sample.

## Appendix F. Method

Scripts outside the repository, in a scratch environment built with `uv`: Python 3.12, numpy 2.5.5, Pillow 13.0.0, opencv-python-headless 5.1.0.95 (the versions pinned in `pyproject.toml`), Ultralytics 8.4.226 installed without dependencies to read its source. The library was copied from `main` and from the scan-look working copy on 2026-12-04. Jobs: `srun -p all -A basusers --gres=gpu:0 -c 8` on ivi-cn017 (library and single operations) and ivi-cn001 (end-to-end paths and the 8-process runs). Both are shared nodes, so other jobs may have slowed the parallel runs. The proposed reader path was checked by eye on two cuts (scan at 7 and 25 px per space): staff lines level, staff centred in the cut, damage at scan scale. Not measured: Ultralytics' own per-sample formatting cost, any GPU path, the `delta` node's CPUs, print effects rewritten in `cv2`.
