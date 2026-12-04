# 01 - Candidate networks for the layout model

Date: 2026-12-04. Part of the layout model study. Web survey only; no jobs were run and nothing was measured on our data.

## Conclusion

1. No box detector can deliver staff-line positions to the accuracy the reader needs. Only a dense model at full resolution (a heatmap per line, then a sub-pixel peak fit per column) can. Every open OMR system that outputs exact lines does it this way or classically.
2. First pick: a U-Net from `segmentation_models_pytorch` (MIT), with an output at stride 1. Its heads: a staff-line centre heatmap, a barline heatmap, and masks for staff, system, brace and bracket regions. Train it on our generator's exact line geometry.
3. Second pick: YOLO26 detect (already working here, AGPL) for the objects that are boxes by nature: systems, staves as objects, braces, brackets, text blocks. Train with `rect=True` at about 1536 px so the 1024-px pages are not shrunk.
4. Third pick, as the one-network rival to test against the pair: YOLO26-pose with one object per staff and 5 x K keypoints (each line's y at K fixed x positions). It is unproven for sub-pixel work, and its keypoint loss must be retuned.
5. Do not use DETR-family detectors, document-layout models, SAM-family models or table models as the main network. They add nothing for 1-px lines. Two of them are worth borrowing as head designs: UFLD-style lane anchors and SEMv3 table separators.

Terms, one line each. A **staff** is five parallel horizontal lines. A **staff space** (ss) is the gap between two neighbouring lines (about 7 px on our real pages). A **system** is the group of staves played together. A **barline** is a thin vertical line that ends a **bar** (also called a measure). A **brace** `{` or **bracket** `[` at the left joins staves into groups. A **grand staff** is two staves joined by a brace (piano).

## Which formulation gives what

| Formulation (example model) | Line positions | Barlines (1-3 px wide) | Our verdict |
|---|---|---|---|
| Dense heatmap at stride 1 (U-Net) | Sub-pixel, curved, per column | Yes, as a vertical heatmap | **Core of the layout model** |
| Axis-aligned box detector (YOLO26 detect, RT-DETR, D-FINE, RF-DETR) | Only the outer edges of a straight staff | Only if the box is padded wide, then snapped to ink | Use for systems, braces, text |
| Oriented box (YOLO26-OBB) | Same as a box, but rotated | Same | Only for skew; deskewing first is simpler |
| Keypoints per staff (YOLO26-pose, UFLD/SEMv3-style heads) | Sub-pixel in principle, at K fixed x positions | Two keypoints per barline | Test as the rival |
| Instance masks (YOLO26-seg, Mask2Former, SAM) | No: masks are at stride 4 | No | Not for lines |

Why boxes fail on lines. A 1-ss error at 7 px/ss is 7 px. For a staff box about 30 px tall, getting both outer lines within 0.1 ss (0.7 px) needs IoU above about 0.95 (my arithmetic). The published layout detector reaches staff mAP50-95 of 0.888 in domain and 0.334 out of domain (self-reported, see appendix C1). Most out-of-domain staff boxes are therefore off by several pixels. A box also assumes the five lines are straight and evenly spaced.

Why skew and curvature matter. A skew of 1 degree across a 900-px staff moves the line by 15.7 px, which is 2.2 ss (my arithmetic). An axis-aligned box then grows from 30 to about 46 px tall. Deskewing fixes a global angle, but page curvature on scans remains. Only a per-column fit follows it.

## Ranked shortlist

| Rank | Repository and checkpoint | Licence | Fine-tuning entry point | Output head for our classes |
|---|---|---|---|---|
| 1 | `github.com/qubvel-org/segmentation_models.pytorch` v0.6.0. Encoder `resnet34` with ImageNet weights. Optional warm start: homr's `segnet_308` (an smp U-Net, ResNet18) | MIT. homr weights are AGPL-3.0 | `smp.Unet("resnet34", encoder_weights="imagenet", in_channels=1, classes=C)` in our own PyTorch loop. homr's Lightning training class is a working precedent | About 7 channels at stride 1: staff-line centre heatmap, staff-middle-line distance, log staff space, barline heatmap, staff mask, brace/bracket mask, text mask. A fixed post-process finds line peaks, groups them in fives, and fits a spline |
| 2 | `github.com/ultralytics/ultralytics` 8.4.226, `yolo26m.pt`. Alternative warm start: the layout detector's `ola-layout-analysis-2.0-2025-03-09.pt` (YOLO11m) | AGPL-3.0 (accepted) | `YOLO("yolo26m.pt").train(data=..., imgsz=1536, rect=True, max_det=1000)` | Detect head with these classes: system, staff, brace, bracket, text block, plus barline as a box padded to a fixed width of about 1 ss |
| 3 | Same repository, `yolo26m-pose.pt` | AGPL-3.0 | Same call with `kpt_shape: [5*K, 3]`, `fliplr: 0`, and a `kpt_oks_sigmas` list in the dataset YAML | Pose head. One object per staff. Keypoint (i, k) is line i at the k-th fixed fraction of the staff length, with K = 8 to 16 |

**Why rank 1 first.** It is the only formulation that delivers what the reader needs: line rows to sub-pixel accuracy on curved scans. Every open system that outputs exact lines uses a U-Net plus a fit, or classical ink analysis: homr, oemer, Smude, the sheet-music-scanner finder and copisteria (appendix C). The scanner finder (MIT, a 1.56 M-weight U-Net) reports a line error of 0.42 ss after the U-Net and 0.02 ss after refining on the ink. Its author reports both numbers on synthetic photos, and the test set is not named.

**Why rank 2.** Systems transfer well across layouts as boxes (out-of-domain system mAP50-95 0.949 in the published detector). Text blocks and braces are box-shaped. The toolchain already runs here.

**Why rank 3 only as a rival.** I checked the source for three things:
- The YOLO26 keypoint loss divides the squared error by the box area times sigma squared.
- For non-COCO layouts the default sigma is 1/number-of-keypoints.
- On a 900 x 30 px staff, a 1-px error barely moves that loss.

Custom sigmas are supported, so this can be fixed (source in appendix A1). Nobody has published sub-pixel keypoint accuracy on long thin objects.

## Judgement against our specifics

| Our condition | Dense U-Net (rank 1) | YOLO26 detect (rank 2) | YOLO26-pose (rank 3) |
|---|---|---|---|
| 1024-px pages at 7 px/ss, 1-px lines | Fine at stride 1. Lines 7 px apart stay separate. I would upsample to about 10 px/ss (copisteria runs at 10.6 px/ss) | Fine for staves and systems. Barlines need padded boxes. Use `rect=True` or the page shrinks to 5 px/ss | Keypoints are continuous, so fine in principle |
| 300-dpi renders (about 21 px/ss) | Rescale to the same px/ss as the scans; train on a range of 6 to 12 px/ss | Same rescale, or the built-in `tile=[h, w]` | Same rescale |
| 8 to 30 staves per page | No limit; grouping is a post-process | Raise `max_det` above 300; the NMS-free head is capped at 300 | Up to 30 objects, so no issue |
| Exact line rows | Per-column peak fit plus a spline over about 900 columns | No | Only at K points; the spline between them is assumed |
| Skew and curvature | Followed per column | Boxes grow with skew | Followed at K points |
| Bleed-through (show-through ink from the reverse side) | Learnable with augmentation | Learnable | Learnable |
| Mac CPU inference | About 1 s per page (my estimate) | About 0.8 s for m at 1024 x 1472 (scaled from the docs) | Similar to detect |

## What changed since research/08 and research/09

- **The layout detector has a newer release.** `ola-v2.0` (2025-04-13) is YOLO11m, trained with an extra data set, with no published evaluation. Our on-disk copy is the v1 YOLOv8m. The v2 checkpoint's metadata says AGPL-3.0, although the repository is MIT.
- **Ultralytics 8.4.217 added rectangular tiles.** The argument is `tile: True | int | [h, w]`, with `tile_overlap`. I verified this in `default.yaml`.
- **RF-DETR is now 1.13.0** (on PyPI today). Its training docs say the resolution must be divisible by 56, where research/08 said 32. The resolution is still square.
- **DocLayout-YOLO has a successor** (arXiv 2610.28171, 20 Oct 2026): axis-attentive layers and a `release-v2` branch. It is still AGPL. Research/08 had it only from a search snippet.
- **New music-layout resources:**
  - the sheet-music-scanner finder (MIT): a learned line finder;
  - LS-YOLO: system and staff-height detectors; code MIT, checkpoints AGPL;
  - the LEGATO 2 system detector: mAP50-95 0.804, self-reported;
  - homr 0.7.1: a small CNN that decides which staves form a system or grand staff.
- **Audiveris refuses our pages.** Its source rejects an interline below 11 px. Interline is Audiveris' word for the staff space. Our 7 px pages are below that limit, so they need upscaling before any Audiveris comparison.

## What I could not verify

- No Mac CPU timing exists for any candidate at our page size. All Mac numbers above are scaled from vendor x86 CPU figures, or are my FLOP estimates.
- The scanner finder's 0.02 ss figure: test set not named, synthetic only. Its PyTorch weights may not be public (the card describes Core ML files).
- homr's `segnet_308` zip: I confirmed only that it exists (53 MB, HTTP HEAD). I did not inspect what it contains. homr publishes no staff-line accuracy.
- How the YOLO26 trainer passes `kpt_oks_sigmas` from the dataset YAML into the loss. I saw it read in `val.py` and in the loss; the wiring in the trainer is unchecked.
- Accuracy and input size of `ola-v2.0`. Any published sub-pixel staff-line error from a learned model other than the scanner finder.
- WoRMS 2025/2026, ISMIR 2026, ICDAR 2025 and TISMIR could not be searched fully (DBLP blocked).

## The first experiment

**What.** Train the rank-1 U-Net (ResNet34, 1 input channel) on about 5,000 generator pages of quartet and orchestral scores. Augment with downscaling to 6 to 12 px/ss, skew, curvature, blur and bleed-through. Train three heads: staff-line heatmap (Gaussian, sigma about 0.7 px), barline heatmap, staff mask.

**How to score it.**
- Line-row error in ss, on held-out renders that have exact ground truth.
- On the 70 validation scans (Haydn Op. 76 No. 2 and Dvořák Op. 51): staves per system and bars per system against the MusicXML.
- Compare against the spike's classical script and against `ola-v2.0` staff boxes.
- Open the overlays by eye.

**Cost.** Rendering takes about 2.5 CPU-hours at 0.56 pages per second per core, so about 10 minutes on 16 cores. Training plus evaluation is about 3 GPU-hours on the RTX 6000 Ada (my estimate). About 4 agent-hours for the heatmap target writer, training loop, peak-fit post-process, scoring and overlays.

---

## Appendix A. Box detectors

Sources were opened unless marked (snippet). Numbers are self-reported by the vendors.

### A1. Ultralytics YOLO26: detect, OBB, segment, pose

- **Licence and version.** AGPL-3.0 or Enterprise. 8.4.226 is the latest on PyPI (checked today). Sizes n to x. Tasks: detect, segment, OBB, pose, semantic segmentation. https://docs.ultralytics.com/models/yolo26/
- **Detect speed** (CPU ONNX / T4 TensorRT, 640 px): n 38.9 / 1.7 ms, s 87.2 / 2.5 ms, m 220 / 4.7 ms. A 1024 x 1472 page has 3.7 times the pixels of 640 x 640. So m costs about 0.8 s on their CPU (my scaling).
- **Pose** (opened https://docs.ultralytics.com/tasks/pose/): YOLO26m-pose has 21.5 M parameters and runs 218 ms on CPU ONNX and 5.0 ms on a T4 at 640. Custom keypoint counts use the YOLO pose format. From the source on the main branch:
  - `val.py` reads `kpt_oks_sigmas` from the dataset YAML and otherwise uses `ones(nkpt)/nkpt` for non-COCO layouts.
  - `loss.py` computes the keypoint term as `d / ((2*sigma)^2 * area * 2)`.
  - `PoseLoss26` adds an RLE (residual log-likelihood) term.
  - My arithmetic: with K=10 keypoints and a 900 x 30 box, a 1-px error gives e of about 0.0005. That is almost no gradient. Set sigmas near 0.005 to make a 1-px error count.
- **OBB** (https://docs.ultralytics.com/tasks/obb/): labels are four corners. The angle range is [-pi/4, 3pi/4), so both 0 and 90 degrees are away from the wrap. The docs say nothing on thin objects. Speed at 1024 px (DOTA): m 579 ms CPU, 10.2 ms T4.
- **Segment:** `mask_ratio: 4` in `default.yaml`, so masks are trained at stride 4. A 1-px line 7 px from its neighbour gets 1.75 mask cells per staff space. That gives a region, not a line.
- **Rectangular input:** `rect=True` keeps the long side at `imgsz` and switches mosaic off. Shuffle stays on if all pages share one aspect ratio (subagent's reading of `detect/train.py`, not re-checked by me).
- **YOLO27:** preview only, "no launch date". https://docs.ultralytics.com/models/yolo27/

### A2. DETR family (all bbox only, all square-centric configs)

| Model | Repository and weights | Licence | State |
|---|---|---|---|
| RT-DETRv4 | `github.com/rt-detrs/rt-detrv4`, Google Drive | Apache-2.0 | ECCV 2026; COCO-JSON configs |
| D-FINE | `github.com/Peterande/D-FINE`, GitHub releases | Apache-2.0 (Obj365 weights may carry dataset terms) | Last push 2026-10-05; also in HF transformers |
| DEIMv2 | `github.com/Intellindust-AI-Lab/DEIMv2`, HF | Custom, non-commercial | Active |
| RF-DETR | `github.com/roboflow/rf-detr`, PyPI `rfdetr` 1.13.0 | Apache-2.0 for N/S/M/L detection, all Seg, Keypoint (preview); PML 1.0 for the others | Very active; square input, divisible by 56 |
| RT-DETRv2-OBB | HF `RicePasteM/RT-DETR-OBB` (from the RiO-DETR repo) | Apache-2.0; RiO-DETRv2 itself is AGPL | Oriented boxes on DOTA; no music use |

- **Fine-tuning.** All take COCO JSON. RT-DETR, D-FINE and DEIM use YAML configs and `torchrun`. RF-DETR has the cleanest API (`model.train(dataset_dir=..., resolution=...)`).
- **Speed.** T4 latency is 2 to 13 ms at 640.
- **Our judgement.** These add nothing for 1-px lines. The 300-query default is fine for systems and staves. They are a licence-safe fallback only, and the licence does not matter for this project.
- **Evidence on music.** The one head-to-head on music symbols (arXiv 2611.26958, research/08) had RF-DETR losing on small symbols and winning on very long ones. Barlines are long but 1 to 3 px wide, which no box handles well.

## Appendix B. Document-layout, dense, line and table models

### B1. Document-layout detectors

No document-layout model I checked lists sheet music among its classes or names it in its training data. I found no paper that fine-tunes one on sheet music. What transfers is low-level: ink on paper, thin strokes, page geometry.

- **DocLayout-YOLO v1 and v2.** AGPL. A fork of Ultralytics at an older version. Weights at HF `juliozhao/DocLayout-YOLO-DocStructBench` and `juliozhao/DocLayout-YOLO`. Trained at imgsz 1024 to 1600.
  - The v2 paper (arXiv 2610.28171) adds attention along page rows and columns. That suits staves (rows) and barlines (columns).
  - Possible use: a warm start for rank 2. Expect version-pinning friction.
- **Docling layout models.** `docling-project/docling-layout-heron` (RT-DETRv2) and `-egret-medium` (D-FINE). Apache-2.0. Trained at 640 x 640 on 150-dpi pages. No fine-tuning recipe is published. DocLayNet mAP is about 0.77. CPU time is 0.33 s per image on 4 threads.
- **PaddlePaddle PP-DocLayoutV3.** Apache-2.0 on its Hugging Face card. Outputs boxes, mask polygons and reading order; masks are 200 x 200 per query. PaddleX lists a V4 with quadrilaterals and page-warp parameters, but I found no weights. Could matter later for phone photos.
- **DiT** (old Detectron2 stack) and **LayoutLMv3** (weights CC BY-NC-SA): not relevant.

### B2. Dense segmentation

- **segmentation_models_pytorch.** MIT, v0.6.0, last push 2026-11-30, 12 architectures and hundreds of timm encoders. Fully convolutional: any input with sides divisible by 32. homr's segmentation model is built on it (verified in `training/architecture/segmentation/model.py`).
- **SegFormer.** NVIDIA's licence is non-commercial (weights too). Output at stride 4.
- **Mask2Former.** Repository archived on 2025-01-01. **OneFormer:** MIT, inactive. **EoMT** (CVPR 2025): MIT, DINOv2/v3 backbones, masks at stride 4. All three are good for blobs and poor for 1-px lines.
- **SAM 2.** Apache-2.0. **SAM 3:** custom SAM licence, gated, 848 M parameters. Both promptable, with masks at roughly stride 4 (not verified). Not a page parser.
- **DINOv3.** Custom licence, gated. A feature extractor only.

### B3. Line, lane and keypoint heads (design ideas, not pretrained candidates)

- **UFLD v2** (MIT). Row and column anchors with classification over position bins plus an expectation, which gives sub-cell output. The geometry is "y at fixed x", which is exactly our staff-line format.
- **CLRNet / CLRerNet** (Apache-2.0) and **BezierLaneNet** (in pytorch-auto-drive, BSD-3). Built for 4 or 5 lanes, not 150 lines 7 px apart.
- **Line-segment detectors.** HAWP, DeepLSD and ScaleLSD (MIT) return unordered segments that would break at every notehead. The useful idea is DeepLSD's distance-field target.
- **MapTR** (MIT, polyline set prediction). Could serve as "one query per staff, 5 x K y-values". It is heavier than rank 3 for the same idea.

### B4. Text-line and baseline detectors

- **DBNet in PaddleOCR** (Apache-2.0; PP-OCRv6 released 2026-06): for text blocks and lyrics, not for lines.
- **Kraken `blla`** (Apache-2.0). Vectorises a baseline heatmap into polylines. Trained with `ketos segtrain` on PageXML. This is the closest existing tooling to a staff-line target, but it works at a downscaled resolution.
- **Laypa** (MIT, Detectron2). Usable. dhSegment (GPL-3.0) and ARU-Net (archived) are not.
- **Connectivity-aware text-line segmentation** (arXiv 2508.19162): a topology loss against merged or broken lines. It could apply to neighbouring staff lines.

### B5. Table-structure models

- **Table Transformer** (MIT code; archived 2026-09-21), **TableFormer** (Docling, MIT), **UniTable** and **SPRINT** (MIT). All output cell or row boxes or a structure sequence, not separator lines.
- **SEMv3** (arXiv 2405.11862; code licence not stated). Regresses each separator's y at fixed x = 32j. It reports F1 of 95.1 on WTW. Its row branch maps to staff lines and its column branch to barlines. It is the most relevant table design to copy.

## Appendix C. What OMR systems use for layout today

| System | Formulation | Lines and barlines | Reported accuracy (self-reported) | Licence and state |
|---|---|---|---|---|
| `v-dvorak/omr-layout-analysis` | YOLO boxes: system, staff, grand staff, staff measure, system measure. v1 YOLOv8m at 640; v2.0 (2025-04-13) YOLO11m | Boxes only | v1: in-domain mAP50-95 0.954 overall, staves 0.888. Out of domain (held-out renders): staves 0.334, staff measures 0.249, systems 0.949. v2.0 has no evaluation | Code MIT; v2.0 weights stamped AGPL |
| homr 0.7.1 (2026-11-10) | smp U-Net ResNet18, 6 classes, 320-px windows on a page resized to 1920 px wide; DeepScoresV2 training | Line fragments become five polylines through anchors (clefs, barlines). Barlines from the stem channel, kept if they span the staff. Piecewise-affine dewarp. A new small CNN groups staves into systems | No layout metric | AGPL-3.0; very active |
| oemer 0.1.8 | Two U-Nets on 256-px windows | Row-sum peaks per horizontal zone, linear fit; barlines from height and angle | None | MIT; dormant, points users to homr |
| Audiveris 5.11.0 | Classical | Run-length histograms give the staff space. Line filaments become splines. Barline peaks are checked across staves; braces and brackets are searched at the left | None; rejects a staff space under 11 px | AGPL-3.0; active |
| MeasureDetector (ISMIR 2019) | Faster R-CNN, one class (system measure), long edge at most 1024 | Boxes only | 78.7% AP@[.5:.95] on 8,251 pages | MIT, TF 1.13 |
| Staves and measures with Faster R-CNN (WoRMS 2021, arXiv 2212.00378) | Detectron2 Faster R-CNN | Boxes only | Staves 93-94 mAP alone, 77-80 when trained jointly | No licence file |
| copisteria (`kobimusic/copisteria`) | Classical lines; CenterNet detector (stride 4, 270 classes incl. barlines and measure boxes) at 10.6 px/ss | Straight lines from row ink coverage (`vision/page/staves.py`, opened: "Staff lines from the ink, without a model"). Bars by voting over measure-box edges, barlines and ink strokes | Whole-pipeline OMR-NED 8.6 on quartet scans; no layout metric | Apache-2.0 code and weights |
| sheet-music-scanner (HF card) | U-Net, 1.56 M weights, whole photo at 768 x 1024. Per pixel: on-staff, nearness to the middle line, log staff space | Middle lines traced, five lines placed, then refined on the full-resolution ink | Line error 0.42 to 0.02 ss (synthetic, test set unnamed) | MIT; single-staff parts only |
| Smude | U-Net: upper line, lower line, barline; splines; dewarp | Splines | None | AGPLv3 + Commons Clause |
| LEGATO 2 (arXiv 2607.05769) | YOLOv8m system detector at 800 px, boxes widened to the page edges | System top and bottom only | mAP50-95 0.804 on 204 images | Code not yet released |
| LS-YOLO (`MALerLab/ls-yolo`) | YOLOv8: systems on the page; staff-height boxes in a system crop | Boxes only | None published | Code MIT, checkpoints AGPL |
| Staff-line removal with selectional auto-encoders (2017) | Small fully convolutional net at stride 1 | Pixel labels for staff lines | F-measure 99.1 on ICDAR/GREC 2013 | GPL-3 code |

The pattern: box detectors for systems and measures, and pixels plus a fit (or classical ink analysis) for the lines themselves. No public model learns exact line rows end to end from a full printed page.

## Appendix D. Speed estimates (not measured)

| Model, input | RTX 6000 Ada | Mac CPU |
|---|---|---|
| YOLO26m detect, 1024 x 1472 | well under 50 ms (T4 at 640 is 4.7 ms) | about 0.8 s (vendor x86 CPU 220 ms at 640, scaled by pixels) |
| YOLO26s detect, same | under 20 ms | about 0.3 s |
| U-Net ResNet34, 1024 x 1472, stride-1 output | under 30 ms | about 1 s (about 150 GMAC by my count; this assumes 150-300 GFLOP/s) |
| Classical spike script | not applicable | under 1 s per page (not timed in research/15) |

## Sources opened

Ultralytics: docs pages for yolo26, pose, obb, segment, train and yolo27; source files `default.yaml`, `models/yolo/pose/val.py` and `utils/loss.py` on the main branch; the PyPI JSON.

Repositories: qubvel-org/segmentation_models.pytorch, liebharc/homr (README, `training/architecture/segmentation/model.py`, `homr/segmentation/config.py`, `homr/main.py`), v-dvorak/omr-layout-analysis (releases API), kobimusic/copisteria (`src/copisteria/vision/page/staves.py`), MALerLab/ls-yolo (README), opendatalab/DocLayout-YOLO, roboflow/rf-detr, Peterande/D-FINE.

Other: huggingface.co/gregology/sheet-music-scanner; arXiv API records for 2610.28171, 2405.11862, 2508.19162 and 2610.16862.

The remaining sources in appendices A to C were opened by three research sub-agents. Each reported its URL as opened, and I list those claims as theirs:
- docs.ultralytics.com OBB and segment pages;
- the RT-DETRv4, DEIMv2 (with its LICENSE.md), RiO-DETR, ai4rs and LibreYOLO repositories;
- the Docling Hugging Face cards and arXiv 2509.11720;
- the PaddleOCR / PaddleX layout pages and PP-DocLayoutV3 on Hugging Face;
- the DiT and LayoutLMv3 cards;
- the SegFormer LICENSE, Mask2Former, OneFormer, EoMT, SAM 2 / SAM 3 and their licences, and DINOv3;
- UFLD v2, CLRNet, CLRerNet, LaneATT, pytorch-auto-drive, LETR, HAWP, DeepLSD, ScaleLSD and MapTR;
- MMPose, MMOCR, PaddleOCR, Kraken, Laypa, dhSegment and ARU-Net;
- table-transformer, docling-ibm-models, UniTable, SPRINT, TFLOP and SLANeXt;
- the SEMv3 HTML and the 2017 staff-removal auto-encoder paper (GRFIA PDF);
- the oemer source, the Audiveris handbook and `ScaleBuilder.java`;
- MeasureDetector and the ISMIR 2019 paper, OMR-MeasureRecognition, and the LEGATO 2, OSSQ-OMR, MusiCorpus, SMB and Smude pages.
