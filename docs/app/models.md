# The models in the app

Measured on 2026-12-05 on branch `sa/models`. The app carries the layout model and the symbol reader as two ONNX files with a manifest, and runs them with ONNX Runtime on the CPU, without PyTorch. This file says where they come from, how they are run, how closely they match the torch models of the cluster, how fast they are and what the smaller variants would cost.

## What is in a models folder

`manifest.json`, `layout.onnx` and `reader.onnx`. The manifest (`"format": 1`) gives for each model the file, a name and version, its sha256, the input it expects and the output it gives (`input`), its class names (14 for the layout model, 232 for the reader), and in `source` the checkpoint it was exported from (path under `$SCORISTA_DATA`, sha256, run, epochs), the commit of the export code and the versions of Ultralytics, torch and the ONNX opset; at the top `built` and the ONNX Runtime version. `scorista.infer.load(folder)` checks the format number and the type of every field, that every `input` is exactly what the code feeds and decodes, that each file is a plain file name inside the folder (no path, no `..`, no link leading out), the sha256 of each file, the class names stored in each file against the manifest, and the graph itself: one input `images` with 3 channels, one output of 4 + classes rows (the one-to-many head; an end-to-end table of 6 columns is refused), stride 32 and not end-to-end in the stored metadata. It refuses the folder with `ModelsError` on any difference.

The folder built today is `$SCORISTA_DATA/models/layout-v1-reader-v2-a-e020/`: the layout model `layout-pages-v1-inked-yolo26s-best.pt` (59 epochs) and the reader `reader-v2-a` after 20 of its 40 epochs. The files are 38.7 MB (layout) and 39.1 MB (reader). A copy for the build is on the orphan branch `models` of the repository (only these three files).

## Export

`scripts/export_models/export.py` (job `jobs/export_models.sbatch`, CPU only, in an environment of its own, `$SCORISTA_DATA/envs/export-<checkout>`, with the `train` and `export` groups of `pyproject.toml`):

- `snapshot` copies `best.pt` and `last.pt` of the running reader run once each to `$SCORISTA_DATA/weights/reader-v2/snapshots/reader-v2-a-e<epochs>-<best|last>.pt` and reads everything from the copies. The epoch comes from the checkpoint; for a finished run, whose stripped checkpoints say epoch -1, it is the row of the checkpoint's own `train_results` whose validation numbers match its `train_metrics`. It takes the newer of the two unless it is worse on validation mAP50-95 or mAP50. Today both were epoch 20 with the same numbers (mAP50-95 0.92085, mAP50 0.96945 on the clean validation strips): `reader-v2-a-e020-last.pt`.
- `export` copies each checkpoint once into its work folder and reads only that copy (conversion, epoch, sha256 and the parity check), so a live run that replaces the original meanwhile cannot mix two checkpoints in one folder. It checks the checkpoint's class names and their order against the repository's own lists (`scorista.layout.labels.CLASSES`, `src/scorista/reader/classes_v2.json`), then runs Ultralytics 8.4.226's ONNX export (FP32, opset 18 stated explicitly, onnxslim) with dynamic image size and batch. Both checkpoints have the YOLO26 one-to-one branch, but both say their head is not end-to-end, so the torch path decodes the one-to-many head with NMS; the export keeps that head (`nms=None`) and `scorista.infer` does the NMS. The Ultralytics metadata are cut down to names, stride, task, image size and version (no paths, dates or training arguments), the files are searched for paths, the user name and host names, and on the fixture page the outputs are compared with the torch model on the CPU, with the ONNX files on the CPU provider: the layout boxes after decoding, paired both ways, and the reader's raw output on 16 strip windows, every score of every anchor and the boxes of every anchor that either side scores above 0.1 (non-finite values fail). Largest difference 0.0005 px for the layout boxes, 0.00014 px and 0.00001 in score for the reader. Two exports of the same checkpoints give the same bytes (sha256): onnxslim's shape annotations of intermediate values, the only part that varied between runs (2,033 or 2,199 entries; weights and nodes were always the same), are left out. Two export jobs must not run at once in one checkout: they share the environment, and two simultaneous `uv sync` runs broke one of them.
- `publish` commits the three files to the branch `models` from a worktree of its own and pushes it, as author `scorista models` with the repository owner's GitHub no-reply address (no person's name, no host name). The first commit, fdcbab0, still names the compute node in its author address; it was not rewritten, since that needs a force push.
- `all` does `snapshot`, then `export` into `$SCORISTA_DATA/models/layout-v1-<snapshot>/`, and with `--publish` also `publish`.

When the reader run has finished, from the repository root:

```
export SCORISTA_DATA=/nvmestore/$USER/scorista SCORISTA_LOGS=$HOME/scorista-logs
sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/export_models.sbatch all --publish
```

A finding on the way: the docstring of `scorista.layout.predict` said the layout model runs with its one-to-one head without NMS. The checkpoint's head is not marked end-to-end, so the torch path has always run class-aware NMS at IoU 0.7 on the one-to-many head; the docstring now says so and the IoU is a named constant.

## The ONNX path

`scorista.infer` (no torch, no Ultralytics; numpy, Pillow, OpenCV and ONNX Runtime): the page is scaled and padded exactly as in `scorista.layout.predict` (`prepare`), the strips are cut and windowed exactly as in `scorista.reader.predict` (`read_page`, `window_batch`, the seam ownership and the merge of duplicates across windows); only the network call and the decoding differ. The decoding (`scorista.infer.decode`) does what Ultralytics' `non_max_suppression` does: best class per anchor above score 0.1, at most 30,000 candidates, class offset 7,680 px, greedy NMS in float32 with torchvision's arithmetic (a box goes when its IoU with a kept better box exceeds the threshold), 800 boxes at most for the layout and 300 per window for the reader.

`scorista.pipeline.load_models(folder)` picks this path when the folder holds `manifest.json`, and the torch path (`layout.pt` and `reader.pt` in the folder) otherwise. Importing `scorista.pipeline`, `scorista.service`, `scorista.assemble`, `scorista.stitch`, `scorista.export`, `scorista.checks` and `scorista.infer` imports neither torch nor Ultralytics (`tests/infer/test_infer.py` blocks both and imports them in a fresh interpreter).

Run settings for the app: ONNX Runtime's CPU provider; one strip window per reader call and the memory arena off, which cut the peak memory of a whole page from 4.6 GB (16 windows a call, as the torch path) to 1.3 GB at the same speed (below); threads per call at most 8, also when more are asked for, by default the cores the process may use (the CPUs of the process's affinity on Linux, all cores elsewhere; on Apple silicon every core is a physical one), and the same cap for OpenCV. A session never falls back to the CPU provider alone: not when it is made (the first provider must be the requested one) and not when a run fails (ONNX Runtime's retry on the CPU is switched off). The provider comes from `SCORISTA_PROVIDER` (`cpu` by default, `coreml` only on macOS and only when the installed ONNX Runtime has it; any other case fails with a message, no fallback).

ONNX Runtime 1.32 sends usage telemetry to a Microsoft collector (`mobile.events.data.microsoft.com`) unless the environment variable `ORT_DISABLE_TELEMETRY=1` is set before it is imported; `disable_telemetry_events()` alone does not stop it (found by the engine task under strace). `scorista.infer` sets the variable when it is imported, before ONNX Runtime is, and refuses to make a session when ONNX Runtime was imported before it; a test checks the order. With the variable set, a read of two pages under an empty home folder created no telemetry store. What the runs of this task sent before the fix, as far as the event names and fields in the 1.32 library and its local queue (`~/.cache/Microsoft/DeveloperTools/.onnxruntime/onnxruntime.db`) show: a device id kept in that folder (created in October by an earlier use of ONNX Runtime on this account), session ids, the full path of the Python executable (which holds the user name and the data folder), the kernel version, CPU model, core count, memory size and whether it runs in a container or virtual machine; per model session the model's file name (`layout.onnx`, `reader.onnx`), graph name, producer (PyTorch 2.15.0), opset map, ONNX Runtime version, execution provider and fields for hashes of the graph and of the weights; per run, counts and durations. No page images, model outputs or stage files are among the fields. The source of ONNX Runtime 1.32 could not be read (its repository did not answer), so this list comes from the library's strings and the queued events, not from documentation.

## Parity with the torch models

40 validation pages: 20 real scans (10 of Haydn Op. 76 No. 2, 10 of Dvořák Op. 51, through `realguard`, evenly spread) and 20 rendered pages of `m1-quartets-v2` render_validation (evenly spread over its 18 scores). Each page went through the whole pipeline (layout model, line fit, barlines, reader, assembly, stitcher, MusicXML of the page alone) with the same reader checkpoint (epoch 20): torch on the CPU in FP32 (8 threads), torch on the GPU as the service runs it today (autocast, half precision), and ONNX Runtime on the CPU. Boxes and marks are paired by class and box (IoU at least 0.5); the largest coordinate and score differences are over the pairs. The reader is also compared on the same strips (the staves of the torch CPU run's layout), which separates the reader from the layout. `scripts/export_models/parity.py`; results in `$SCORISTA_DATA/derived/sa_models/parity-e020/compare.json`.

| | Torch CPU FP32 against ONNX | Torch GPU half against ONNX |
|---|---|---|
| Layout boxes (6,918) | all paired; largest difference 0.67 px, score 0.0001 | 10 unpaired on 8 pages; one box 218 px off, score 0.013 |
| Reader on the same strips (47,484 detections) | all paired; 0.21 px, score 0.0001 | 751 unpaired on 36 pages; scores up to 0.52 apart |
| Marks of the whole pipeline (47,484) | all paired; up to 10.9 px and 0.16 in score, on low-score marks such as an ending bracket (0.47) and dashes (0.23) on a page whose staff lines moved by 0.01 px | 973 unpaired on all 40 pages |
| layout.json | 23 of 40 identical; the others differ by 0.01 px in a staff line or barline coordinate | none identical |
| events.json | same notes on 40; 2 pages give two marks their ids in the other order | none identical |
| MusicXML of the page | identical on 40 of 40 | identical on 11 of 40; median notes F1 0.988 between the two on the other 29, lowest 0.733 (Haydn p015) |

A page counts as identical only when both sides wrote MusicXML; no page failed on either side. Torch in FP32 on the CPU is the reference the ONNX files are held to, not the GPU in half precision that the service uses today: the release decision accepts FP32. The ONNX models agree with torch in FP32 to rounding. What differs from today's service is half precision on the GPU, and it differs as much from torch on the CPU as from ONNX: torch GPU against torch CPU gives the same row as the right-hand column. The app's settings (one window a call, no memory arena) give stage files identical to those of 4 windows a call on all 40 pages.

One part of the pre-processing is not under this check on the Mac: strips of staves that are not straight and level (scans) are resampled with `cv2.remap` (cubic). OpenCV 5.1 computes it in float32 with FMA on x86 and, where the CPU has half-precision arithmetic (Apple silicon), with FP16 weights, so the Mac's strips of scans may differ slightly from the cluster's. A numpy replacement would not be exact to either, so it was not made, and OpenCV stays. Rendered pages, such as the fixture page, have level staves, whose strips Pillow cuts without OpenCV.

## The 70 real pages, end to end

As in `docs/editor/end-to-end.md` and `docs/editor/real-rhythm.md`: each page alone through the whole pipeline, compared with its LEGATO MusicXML by `scorista.eval.compare_musicxml` (`scripts/pipeline_check/real_to_musicxml.py`, now also with `--models`). Results under `$SCORISTA_DATA/derived/sa_models/real70/`.

| Reader, run | Notes F1 | Part-bars exact of 6,336 |
|---|---|---|
| Epoch 13, stored predictions of `m2/integration` re-measured on this branch | 0.863 | 4,457 (70.3%) |
| Epoch 13, torch GPU half, read again on this branch | 0.863 | 4,457 (70.3%) |
| Epoch 13, torch CPU FP32 | 0.870 | 4,493 (70.9%) |
| Epoch 13, ONNX Runtime CPU | 0.870 | 4,491 (70.9%) |
| Epoch 20, ONNX Runtime CPU (the models folder) | 0.872 | 4,569 (72.1%) |

The documented 0.863 and 4,458 bars are reproduced (one bar fewer). With the same checkpoint, ONNX and torch in FP32 differ on 2 of the 70 pages (one articulation, one accidental: two bars); both are 0.007 above the GPU in half precision. The epoch-20 snapshot adds 78 exact part-bars over epoch 13 in the same setting. The two ONNX rows were read with 16 windows a call and the memory arena on; the app's settings give identical stage files (above).

## Speed, memory and size

`scripts/export_models/speed.py`: 10 of the 40 pages (5 real, 5 rendered, 4183 to 5164 px wide), ONNX Runtime with the app's settings, in a job with exactly N CPU cores (AMD EPYC 9354), threads set to N for ONNX Runtime and OpenCV. Seconds per page are for the whole read (layout model, line fit, barlines, reader, marks), not assembly; the memory peak is the process's peak resident memory after loading both models and reading all 10 pages.

| Cores | Seconds per page, median (range) | Layout model | Reader | Peak memory |
|---|---|---|---|---|
| 1 | 13.0 (11.1 to 16.6) | 1.5 | 10.4 | 1.29 GB |
| 4 | 7.6 (6.3 to 9.5) | 0.9 | 5.6 | 1.28 GB |
| 8 | 4.9 (4.0 to 6.1) | 0.6 | 3.3 | 1.27 GB |

For comparison on the same 40-page set: torch on 8 CPU cores 6.3 s per page, torch on one RTX 6000 Ada 2.2 s. Reader windows per call, on 4 cores: 1 window 7.4 s and 2.0 GB peak with the memory arena (1.3 GB without, 7.6 s), 2 windows 8.1 s and 2.2 GB, 4 windows 7.9 s and 2.5 GB; 16 windows on 8 cores 5.2 s and 4.6 GB. Loading both models takes 0.15 GB.

Over a longer run, the 70 real pages read one after the other in one process with the app's settings (8 cores) peaked at 1.31 GB, with symbols.json identical on all 70 pages to the earlier run with 16 windows a call. How an Apple CPU compares is not measured. A Mac with 7 to 8 GB has room for 1.3 GB a page; the batch stays at one window. From 1 to 8 cores a page gets 2.6 times faster (13.0 to 4.9 s); more than 8 cores were not measured, and the threads are capped at 8.

## Smaller files (not built into the app)

Made from the FP32 folder by `speed.py variants`, measured as above (speed on 8 cores, 6 pages) and for parity on the 40 pages against the FP32 ONNX files.

| Variant | Files (layout + reader) | Seconds per page, 8 cores | Against FP32 ONNX |
|---|---|---|---|
| FP32 (the app) | 38.7 + 39.1 MB | 4.9 | |
| Weights stored as FP16, cast to FP32 at load | 19.8 + 20.0 MB | 5.4 | MusicXML identical on 19 of 40 pages (median notes F1 between the two 0.995 on the others, lowest 0.759); 132 marks unpaired |
| FP16 arithmetic | 19.8 + 19.9 MB | 5.9 | identical on 10 of 40 (median 0.991, lowest 0.729); 461 marks unpaired |
| 8-bit weights, dynamic quantisation | 10.5 + 10.6 MB | 19.4 | identical on 2 of 40 (median 0.963, lowest 0.521); 515 layout boxes and 738 marks unpaired |

None is worth building. Storing the weights in FP16 halves the files but is not rounding: Ultralytics' checkpoints hold FP16 weights, but the export folds the batch normalisation into the convolutions, and those weights do not fit FP16. The 8-bit file is four times slower on the CPU (ONNX Runtime's integer convolutions) and moves results the most. 78 MB of models is small next to the rest of the app.

## CoreML on the Mac (not run here)

Nothing here can run macOS. What must be shown on a Mac before `SCORISTA_PROVIDER=coreml` may become the default: that the CoreML provider takes the models at all (ONNX Runtime 1.32 wheels for arm64 need macOS 14), that it gives the same boxes and marks as the CPU provider to rounding, and how fast and how large in memory it is. The check, from the repository with the engine's Python (any environment with the `infer` group), on the fixture page and any other page images at hand:

```
python -m scorista.infer.compare --models <models folder> \
    --image tests/data/fixtures/trio/pages/0001/page.png --provider coreml
```

It first runs each model once on CoreML with ONNX Runtime's profiler and prints how many of the graph's kernels each provider ran and for how long; when CoreML ran none, the check fails, since the session would then have run on the CPU and agreed trivially. Then it loads the folder twice, on the CPU provider and on CoreML, reads every page with both (the reader on the staves of the CPU run's layout, so that both read the same strips), prints one JSON line per page (boxes and marks paired, unpaired classes, largest box and score differences) and exits with status 1 when they differ by more than 0.5 px or 0.01 in score. CoreML runs in half precision on the Neural Engine and GPU unless told otherwise, so differences of the size of the GPU column above are likely; until the check passes, the CPU provider stays the default.

## The final reader (2026-12-06)

The run `reader-v2-a` ended after 40 epochs. Its `best.pt` is epoch 33 (validation mAP50-95 0.93292, mAP50 0.97819) and its `last.pt` epoch 40 (0.93157, 0.9752); both were snapshotted once, exported (export code at 31b279b; the raw check on the fixture page within 0.00013 px and 0.00001 in score), and read on the 70 real pages through the ONNX path with the current code, next to the epoch-20 folder read again with the same code.

| Reader | Notes F1 | Part-bars exact | Exact, single-page option | Haydn F1, exact | Dvořák F1, exact |
|---|---|---|---|---|---|
| Epoch 20 (released 0.1.x) | 0.872 | 4,569 (72.1%) | 4,746 (74.9%) | 0.829, 72.8% | 0.895, 71.7% |
| Epoch 33 (`best.pt`) | 0.888 | 4,604 (72.7%) | 4,787 (75.6%) | 0.836, 72.9% | 0.916, 72.5% |
| Epoch 40 (`last.pt`) | 0.886 | 4,576 (72.2%) | 4,757 (75.1%) | 0.839, 72.9% | 0.912, 71.8% |

Epoch 33 against epoch 20, differences by kind: onset 179 fewer, extra notes 100 fewer, durations 64, bar lengths 63, missing notes 61, pitch 58 and accidentals 29 fewer; articulations 27 more. Epoch 40 is close to epoch 33 and slightly below it on the whole set (more articulation and pitch differences). Epoch 33 is published: `$SCORISTA_DATA/models/layout-v1-reader-v2-a-e033/` and commit 08ce192 on the branch `models`. Its parity on the 40-page set against torch FP32 on the CPU: all 6,918 layout boxes and 47,280 marks paired (largest differences 0.67 px and 4.0 px, scores 0.0001 and 0.061; on the same strips 0.44 px and 0.0001), MusicXML identical on 40 of 40 pages, no page failed.
