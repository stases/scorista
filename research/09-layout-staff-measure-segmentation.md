# 09 - Page layout, staff geometry and measure segmentation

Date of research: 2026-12-04. Every URL below was opened in this session unless marked "(snippet only)" or "(not opened)". Where something could not be verified it is said so in the text and collected in the last section.

## 0. Bottom line

1. A dedicated YOLOv8m layout detector exists with MIT-licensed code, a ~50 MB pretrained model, five classes (system, staff, grand staff, staff measure, system measure) and in-domain mAP50-95 of 0.954. It runs in 0.83 s per page on an old Xeon CPU. This is the strongest ready-made stage-1 component found.
2. The same paper shows large out-of-domain drops for measure boxes (staff-measure mAP50-95 0.20-0.25 on OpenScore Lieder renders, 0.49-0.54 on AudioLabs v2, 0.03-0.17 on handwritten MUSCIMA++). The detector output must be verified with barline and staff-line evidence, not trusted.
3. The only published VLM test of music-page layout I found (OmniScore-Bench, Nov 2026) tested frontier models, not Haiku/Sonnet. The best models reach ~98-99 region-F1 on system/staff boxes and 90-94 on measure boxes. A strong Claude model (Opus 5.5) got 94.0 on measures but only 86.7 on systems/staves. Cheap-tier models were not tested, and the IoU threshold for the region metric was not stated for T2 (see section 4).
4. Claude's own documentation says its coordinate outputs are "approximate", asks for absolute pixels, and says small elements lose precision when the page is downscaled. A full A4 page sent as one image gives an interline of roughly 8-13 px in what the model sees (computed in section 4.3). That is the wrong resolution for tight measure boxes.
5. Recommendation: dedicated detector plus classical/segmentation staff geometry for all coordinates. A VLM is optional and belongs only in audit and semantic roles, with identifier-based questions, never as the source of box coordinates.

## 1. Measure / system / staff detection with deep learning

### 1.1 Waloschek, Hadjakos, Pacha (ISMIR 2019) and MeasureDetector

- Paper: https://archives.ismir.net/ismir2019/paper/000014.pdf (opened; text extracted locally).
- Task: detect measures in whole score images, then align measures across editions with a metric-learning embedding (triplet loss).
- Detector: Faster R-CNN in the TensorFlow Object Detection API, one class (system-measure style boxes). Backbones ResNet50, ResNet101, Inception-ResNet-V2. Input resized to at most 1024 px on the longest edge. IoU threshold 0.6 for NMS, up to 600 detections per image.
- Data: 8,251 pages with 81,124 annotated measures, made by musicologists for digital editions, plus IMSLP pages and 140 MUSCIMA++ pages. The annotations are rough: "many bounding boxes contain small overlaps with adjacent measures". Annotated with the Android app Vertaktoid.
- Result: 78.7% AP (COCO, IoU 0.5:0.95) on a 10% random test split for the Inception-ResNet-V2 model. No per-class precision or recall is reported. The paper shows qualitative detections on typeset and handwritten scores "without the need for preprocessing".
- Measure ordering: detections are not guaranteed to come in musical order, so they are sorted with numbering rules from Mexin et al.
- Measure repeats: the paper notes handwritten sources use excessive measure-repeat abbreviations, which are meaningless without context. That is a problem for embedding, not for the detector.
- Code: https://github.com/OMR-Research/MeasureDetector (opened). MIT licence, copyright Pacha / Waloschek 2019. The README gives no metrics and no downloadable weights; it points to TF model-zoo COCO checkpoints for fine-tuning. It supports three annotation types: staff lines, staff measures, system measures. The 2024 paper below says it was last updated in 2020, on TF 1.13.1 and Python 3.7.
- Nothing in the paper addresses pickup measures, measures spanning staves, or measures broken across systems explicitly. I found no evidence either way, so these are untested assumptions for any detector trained on these data.

### 1.2 Kletz and Pacha, "Detecting Staves and Measures in Music Scores with Deep Learning" (WoRMS 2021)

- Source: https://arxiv.org/pdf/2212.00378 (proceedings of the 3rd WoRMS, opened; paper text extracted).
- Faster R-CNN in Detectron2 (ResNet-50, ResNet-101, ResNeXt-101-32x8d). Three classes: staves, (stave) measures, system measures.
- Reported: mAP over 75% when all three classes are detected together, over 90% when detected individually, on MUSCIMA++ plus AudioLabs v2.
- They created AudioLabs v2 by predicting stave measures with a MUSCIMA++-trained model, grouping by y-coordinate into staves, intersecting with the original system-measure boxes, then manually correcting. The release is at https://github.com/apacha/OMR-Datasets/releases/download/datasets/AudioLabs_v2.zip (URL quoted from the paper; the file itself not downloaded).
- Caveat stated by the authors: the MUSCIMA++ staves are synthetic, binarised and homogeneous, so the handwritten data are unrealistically clean for staff lines.
- Related-work claim in the same paper: older approaches to staves on rotated, skewed camera images "are far from ideal"; classical measure detection relied on staff detection plus barline candidates filtered by heuristics, and needed human input.

### 1.3 AudioLabs Measure Bounding Box Annotations

- Page: https://audiolabs-erlangen.de/resources/MIR/2019-ISMIR-LBD-Measures (opened). Annotations for several hundred pages of Wagner's Ring, Beethoven piano sonatas, Schubert Winterreise and Carus pieces, 248 MB zip, with a Jupyter notebook. The page states no licence and no staff/system annotations.
- Poster/paper: Zalkow, Villar-Corrales, Tsai, Arifi-Muller, Muller, "Tools for Semi-Automatic Bounding Box Annotation of Musical Measures in Sheet Music", ISMIR 2019 LBD (found in search; poster link https://www.audiolabs-erlangen.com/content/05_fau/assistant/zalkow/01_publications/2019_poster_ZalkowVTAM_BoundingBox_ISMIR-LBD.pdf, not opened).
- Version 2 (940 images; system measures 24,186, staff measures 50,064, staves 11,143, systems 5,376, grand staves 5,375) is described in https://arxiv.org/pdf/2411.15741 (section 1.4). Grand-staff and system boxes were added manually.
- Egozy: I searched for "Egozy" measure/bar-line detection and found nothing attributable to that name. I could not verify any Egozy work. Not reported.

### 1.4 The 2024 update: YOLOv8m layout analysis (best ready-made option)

- Paper: Dvorak, Hajic jr., Mayer, "Staff Layout Analysis Using the YOLO Platform", WoRMS 2024, inside https://arxiv.org/pdf/2411.15741 (opened, pp. 18-22).
- Repo: https://github.com/v-dvorak/omr-layout-analysis (opened). MIT licence; pretrained YOLOv8 model about 50 MB on the releases page; datasets-release branch about 2.5 GB; COCO and YOLO format converters. Training/evaluation releases: https://github.com/v-dvorak/omr-layout-analysis/releases/tag/evaluation-release (link taken from the paper; not opened).
- Classes: staff, grand staff, system, staff measure, system measure. The repo README says systems are built by taking staves at roughly the same height and connecting them; only staves containing music count as valid.
- Training data: AudioLabs v2 (940 images), MUSCIMA++ (140), OpenScore Lieder renders "OSLiC" (4,927 images), plus 1,006 blank/non-music pages from the Moravian Library (negative samples). Total 7,013 images, about 489k boxes.
- Metric: pycocotools mAP50 and mAP50-95.

In-domain (90/10 random split), YOLOv8m versus Pacha-style Faster R-CNN, from Table III of the paper:

| class | R-CNN mAP50 | R-CNN mAP50-95 | YOLOv8m mAP50 | YOLOv8m mAP50-95 |
|---|---|---|---|---|
| system measures | 0.989 | 0.943 | 0.987 | 0.975 |
| staff measures | 0.979 | 0.831 | 0.989 | 0.930 |
| staffs | 0.980 | 0.854 | 0.989 | 0.888 |
| systems | 0.990 | 0.947 | 0.990 | 0.986 |
| grand staff | 0.996 | 0.931 | 1.000 | 0.993 |
| all | 0.987 | 0.901 | 0.991 | 0.954 |

Out-of-domain (train on the other sets, test on the held-out one), YOLOv8m staff-measure and system-measure rows, mAP50 / mAP50-95:

| held-out set | staff measures | system measures | all classes |
|---|---|---|---|
| OSLiC (Table IV) | 0.580 / 0.249 | 0.554 / 0.571 | 0.790 / 0.579 |
| AudioLabs v2 (Table V) | 0.921 / 0.535 | 0.934 / 0.770 | 0.943 / 0.722 |
| MUSCIMA++ (Table VI) | 0.420 / 0.174 | 0.153 / 0.123 | 0.449 / 0.303 |

Observations (mine, from those tables):
- Systems and grand staves transfer well (OSLiC systems 0.978 mAP50, 0.949 mAP50-95). Measure boxes transfer badly. In-domain numbers (0.93-0.98 mAP50-95) say little about a new publisher's engraving style.
- The authors say the out-of-domain MUSCIMA++ result is "nowhere near usable overall" and that YOLO "does significantly worse" than R-CNN in some out-of-domain settings, so they "do not advocate phasing out the MeasureDetector completely".
- Speed on CPU (Xeon E5-2620 v4): 21.33 s per image for Pacha's R-CNN versus 0.83 s for YOLOv8m. On GTX 1080 Ti, 0.42 s per image end to end (0.16 s inference). Memory 50 MB versus 220 MB.
- Faster R-CNN overlap problem: for 98% of grand staves the grand-staff box equals the system box. R-CNN confidence on both drops (sometimes below 0.5) in that case; YOLOv8 does not show this. That is directly relevant to piano music.
- Classes were chosen to match the structures needed downstream: "staff measure" (one measure on one staff) and "system measure" (all measures of a system played in parallel) give vertical linking for free, as long as the system-measure box is predicted correctly.
- The authors state their own premise: errors in staff layout "are extremely expensive to fix manually and lead to many compounding errors downstream", so layout is worth verifying interactively before expensive recognition.
- Dataset caveats: the OSLiC annotations come from MuseScore SVG output, so they are pixel-accurate but synthetic; MUSCIMA++ systems "may exclude parts of staves".

### 1.5 Other measure-detector evidence

- img2Mxml (Listen to Your Favorite Melodies...): https://arxiv.org/pdf/2106.12037 (opened). YOLOv5x fine-tuned on 47 full-score images (416 x 416 input), three measure classes by first-clef type (x0, x1, y0); mAP@0.5 = 0.95. On an unseen Bach Menuet, "about 94% of the measures were correctly recognized", but 1 of 66 measures was labelled as two classes, 2 measures were fused, and one measure included an adjacent note. Pages are levelled first with Canny plus Hough. Tiny evaluation; no precision/recall at tight IoU.
- Castellanos et al., "Region-based Layout Analysis of Music Score Images": https://arxiv.org/pdf/2201.04214 (opened). Compares Faster R-CNN, RetinaNet, SSD and a selectional auto-encoder on historical manuscripts. The relevant finding is that COCO mAP does not always correlate with downstream transcription quality, and that a semi-synthetic augmentation lets a few real pages suffice (mF1 up to 71.6% with 64 real pages and augmentation). Not directly comparable to printed-score layout.
- Castellanos, Gallego, Fujinaga, few-shot layout analysis (ISMIR 2023): https://archives.ismir.net/ismir2023/paper/000011.pdf (snippet only, not opened). Reported by a poster snippet as FM1 = 65.5% with 32 annotated patches on one page.
- OpenScore string quartet dataset (OSSQ-OMR), https://arxiv.org/abs/2608.10978 (abstract opened, full text extracted): three sequential YOLOv8 models (system detection on the page; staff-height regression on the system crop; staff detection on the resized crop). Pages rasterised at 300 DPI for synthetic scores, "native resolution" for IMSLP PDFs. Notes that segmentation choices "substantially affect results".
- U-MusT (the cross-modal paper, https://arxiv.org/pdf/2505.12863, opened): fine-tuned YOLOv8-medium for systems (1,306 labeled samples) and for a "staff" region around clef/key signature, then resizes every system crop so staff height is 18 px. Authors note it "significantly improves upon our previous rule-based method".
- Roboflow Universe "measure-detection" dataset (192 images) appeared in a search result only (snippet only).
- Vigliensoni, Burlet, Fujinaga optical measure recognition (classical: staff detection plus barline-candidate filtering heuristics): poster at ddmal.music.mcgill.ca returned 404 when opened; only described secondhand in the Kletz paper. Not verified further.
- Pretrained weights: MeasureDetector - none in repo (README). omr-layout-analysis - yes, ~50 MB YOLOv8. I found no 2025-2026 measure-specific detector with weights beyond this.

### 1.6 How the open problems in the brief are (not) covered

| topic | evidence found |
|---|---|
| Grand staff (piano brace) | explicit class in the YOLOv8 model; R-CNN confidence collapses when grand staff box equals system box (Dvorak 2024) |
| Orchestral bracket / multi-staff systems | "system" class, built from staves at the same height; no orchestral-specific accuracy reported. AudioLabs includes Wagner's Ring (large orchestral systems) in the training data, but no per-genre breakdown |
| System breaks | handled implicitly: measures are annotated per system, so a measure that wraps is two boxes. No paper evaluates linking the two halves |
| Repeat barlines | no detector paper reports a repeat-specific result. Treat as unverified. A repeat barline is a barline for boxing purposes |
| Pickup measures | no evidence found |
| Measures spanning staves | this is exactly the "system measure" class; reported numbers above |
| Bar-line detection as such | oemer and homr segment barlines with U-Nets (section 2.3); Smude segments bar lines as a class; classical barline methods were not found in recent literature in this search |

## 2. Staff-line detection and staff geometry

### 2.1 Classical methods

- Dalitz, Droettboom, Pranzas, Fujinaga, "A Comparative Study of Staff Removal Algorithms", TPAMI 2008: self-archived PDF https://lionel.kr.hs-niederrhein.de/~dalitz/data/publications/tpami-staffremoval.pdf (opened locally). Compares skeleton-based, Carter, Roach-Tatem (improved), line tracking (run-length and second-chord variants) and Fujinaga's projection method on computer-generated scores under rotation, curvature and "typeset emulation" defects. Their conclusion: "there is no clearly best algorithm with respect to all three error metrics". They also note that all algorithms depend on an accurate estimate of staffline height and staffspace height, and that none works unchanged on single-line staves (percussion).
- Cardoso, Capela, Rebelo, Guedes, Pinto da Costa, "Staff Detection with Stable Paths", TPAMI 2009: abstract opened at https://repositorio.upt.pt/entities/publication/090ea399-f415-42c2-b3fb-e980faf83c3f/full. It is a "general-purpose, knowledge-free method", designed for lines affected by curvature, discontinuities and inclination, and the abstract claims it "consistently outperforms well-established algorithms". I could not open the paper body, so datasets and numbers are not verified.
- ICDAR/GREC 2013 staff-removal competition (semi-synthetic CVC-MUSCIMA with local noise and 3D distortion; 6,000 images, 4,000 train / 2,000 test): described via search results (https://hal.archives-ouvertes.fr/hal-01006096 and https://hal.archives-ouvertes.fr/hal-01006092, snippets only). A claim that a morphological method won with a mean score of 0.97 comes from the author's poster (https://www.lrde.epita.fr/~theo/posters/geraud.2014.icip_poster.pdf, snippet only). Not verified from the organisers' paper.
- Run-length staff height / space estimation in practice: Audiveris builds a "combo histogram" of white runs plus adjacent black runs; the interline is its peak (typically near 21 px), line thickness is the first peak of the black-run histogram (about 3 px), and beam thickness the second (about 12 px). Source: https://audiveris.github.io/audiveris/_pages/explanation/steps/scale (opened). oemer's README describes extracting staff lines by "counting pixels row by row" and estimating a unit size (https://github.com/BreezeWhite/oemer, opened).
- Hough and projection profiles: used for page-level levelling in img2Mxml (Canny + Hough) and described in the Shatri-Fazekas survey (https://arxiv.org/pdf/2006.07885, opened) as the standard deskew approach (rotation that maximises horizontal projection, Hough). Fine for global rotation; the survey and Kletz both state they do not solve curved pages.

### 2.2 Deep segmentation and complete tools

- oemer (https://github.com/BreezeWhite/oemer, opened): MIT licence. Two U-Nets, one separating staff lines from other symbols, one predicting noteheads, clefs/accidentals, stems/rests; SVM for symbol subtypes. Trained on CVC-MUSCIMA and DeepScores-extended. Dewarp is on by default: `estimate_coords(staff)` then `dewarp(...)` applied to all prediction maps and each image channel (source: https://raw.githubusercontent.com/BreezeWhite/oemer/main/oemer/ete.py, opened). The README suggests `--without-deskew` first if errors occur and says handwritten scores will probably not work. No resolution handling is documented; the README does not publish accuracy.
- homr (https://github.com/liebharc/homr, opened): AGPL-3.0. Reuses oemer-style U-Nets, finds anchors (clefs, barlines), estimates unit size per staff ("accommodates camera perspective variations and non-uniform staff spacing"), reconstructs the five lines, merges grand staves and braces, dewarps each staff, then a TrOMR-derived transformer. No benchmark numbers on the README. Not supported: octave lines, octave clefs, beams (per README), glissandos. The oemer README describes homr as "more robust to image quality" (paraphrase of what the page said, not a measured comparison).
- Smude (https://www.github.com/sonovice/smude, opened): Python library to binarise and dewarp smartphone photos of sheet music. Pipeline: page ROI, Sauvola binarisation, one U-Net classifying upper staff line / lower staff line / bar line, vanishing-point estimation, spline fits per staff line, dewarp based on Meng et al. (TPAMI 2012). Trained on thousands of MuseScore scores rendered with Verovio and artificially warped (ocrodeg). Licence is AGPLv3 with the Commons Clause (not usable commercially). No accuracy numbers. README says blurry images will likely fail, and it works best on cylindrical curvature (bound books).
- 2017 mobile-camera paper: RANSAC detection of curved staff lines, staves split into sub-areas, bi-quadratic rectification (https://link.springer.com/10.1007/s11042-017-5169-9, snippet only).
- Bootleg-score work from Columbia-affiliated authors (https://arxiv.org/pdf/2004.10347, snippet only): staff-line detection kept local because lines are not straight or equally spaced under camera distortion; releases a 2,000-image phone-photo dataset. I did not open the paper.
- MusiCorpus (https://arxiv.org/abs/2605.18436, opened): 1,309 historical, mostly handwritten pages with MusicXML and symbol annotations (May 2026, under review). Useful as a hard handwritten test set; it does not describe layout or staff-line evaluation on the abstract page.
- DeepScoresV2 (https://doi.org/10.5281/zenodo.4012192 and https://arxiv.org/pdf/1804.00525): the search results gave 255,385 images and "typically 1,894 x 2,668 pixels at 400 dpi", but I could not open the paper text to confirm these numbers; only the abstract (300,000 sheets, ~100M objects for the first DeepScores) was opened.
- CVC-MUSCIMA: 1,000 handwritten sheets by 50 writers, built for writer identification and staff removal; 12,000 images with the 11 Dalitz distortions (https://l3i.univ-larochelle.fr/app/uploads/sites/12/2024/05/LNCS_2013_MusicComp_v2.pdf, snippet only).

### 2.3 Is staff removal still useful?

- Shatri and Fazekas survey (https://arxiv.org/pdf/2006.07885, opened, section 4.1): some work keeps staff lines because removal "is very complex and often ends up being inaccurate and passes errors to the following stages"; "Recent object detection studies show that removing staff lines does not add much improvement to this stage"; and "it is still far from being accurate in handwritten sheet music".
- The 2024 "Toward a More Complete OMR Solution" paper (https://arxiv.org/html/2409.00316v1, opened; code at github.com/guang-yng/completeOMR) is a counter-example: it still removes staff lines in preprocessing before YOLOv8l symbol detection on MUSCIMA++, so removal remains in some pipelines.
- My conclusion: for deep detectors, removal is not needed for symbols. What is still needed is staff-line geometry (line positions and local interline) to compute vertical staff position. So keep the lines, extract their geometry, and do not remove them from the pixels you feed a detector. This is an inference from the survey plus how oemer, homr and Smude use line segmentation for geometry only.

## 3. Preprocessing

### 3.1 Resolution and interline normalisation

- Audiveris: "expects an interline value not too far from 20 pixels" (https://audiveris.github.io/audiveris/_pages/explanation/steps/scale, opened). The snippets page (https://audiveris.github.io/audiveris/_pages/guides/specific/snippets, opened) shows the engine complaining about "a too low interline value of 9 pixels". A search summary quoted an older scanning guide with "about 20 pixels" and 300 DPI for A4 or 400 DPI for small symbols, but both scanning-guide URLs returned 404 or 401 when I opened them, so that wording is not verified (https://audiveris.github.io/audiveris/_pages/main/scanning and https://bacchushlg.gitbooks.io/audiveris-5-1/content/main/scanning.html). The Book-parameters page (https://audiveris.github.io/audiveris/_pages/guides/main/book_parameters, opened) states interline is "expressed in number of pixels" and only becomes a manual input for one-line staves.
- U-MusT resizes system crops to 18 px staff height, i.e. about 4.5 px per interline (https://arxiv.org/pdf/2505.12863, opened); the OSSQ-OMR dataset resizes so noteheads are 4-5 px high (https://arxiv.org/abs/2608.10978). That is the scale for a transformer reading a whole system, versus about 20 px for a classical symbol engine. These are two different regimes; the layout and staff-line stage needs the larger one, and a downstream recognizer can be fed a rescaled crop.
- Practical rule I recommend: measure the interline once (run-length histogram), then rescale each page (or each staff) so interline is a fixed value in the 16-24 px band for stage 1, and again to the recognizer's native scale for stage 2. Per-staff scaling matters on photos, as homr does by estimating unit size per staff.
- PDF rasterisation: OSSQ-OMR rasterises MuseScore PDFs at 300 DPI (A4) (https://arxiv.org/abs/2608.10978). My arithmetic, assuming a typical engraved staff space of about 1.75 mm (assumption, not sourced): 20 px per space needs about 290 DPI. Do not fix a DPI blindly: render at 300 DPI, measure the interline, and resample.

### 3.2 Binarisation

- Sauvola is the default adaptive baseline (Smude uses it; the SAE paper treats Sauvola/Wolf as the standard baselines): https://ar5iv.arxiv.org/html/1706.10241 (snippet only).
- Learned binarisation for music: Calvo-Zaragoza et al. pixel-wise CNN binarisation, https://grfia.dlsi.ua.es/repositori/grfia/pubs/361/pixel-wise-binarization.pdf (snippet only); domain-adaptive SAE for music (ISMIR 2021, https://archives.ismir.net/ismir2021/paper/000009.pdf, snippet only); and a 2024 evaluation of deep binarisers (https://arxiv.org/pdf/2401.11831, snippet only). I did not open the numbers. Thin staff lines are the main risk with global thresholds; U-Net line segmentation (oemer, Smude) works on grayscale/colour and sidesteps explicit binarisation.
- homr's README suggests removing the background of scans first because preprocessing "can improve the results" (opened).

### 3.3 Dewarping photographed pages

- UVDoc (https://arxiv.org/html/2302.02887v2, opened; code https://github.com/tanguymagne/UVDoc, opened, MIT, weights in the repo): 8 M parameters (DewarpNet 86.9 M, DocTr 26.9 M, DocGeoNet 24.8 M). Corrected UVDoc-benchmark MS-SSIM/AD from the repo README: DewarpNet 0.589/0.193, DocTr 0.697/0.160, UVDoc 0.785/0.119. The paper introduces a line-straightness metric (average std of line coordinates after unwarping; lower is better): UVDoc 1.82 horizontal, 2.48 vertical. Training data include text-to-image-generated music sheets (as one document type among others). Limitation stated: assumes a height-field page with no occlusion or foldover; shading effects remain.
- DocTr and DewarpNet are the comparison baselines in these tables. D2Dewarp (https://arxiv.org/html/2507.08492v2, opened, July 2025) reports better OCR metrics but the authors state code and weights are not yet released, and on DocUNet it does not lead MS-SSIM or LD. I did not verify whether weights were later published.
- Do these preserve staff lines? No evaluation on staff-line straightness or interline preservation for DocTr, DewarpNet, UVDoc or D2Dewarp was found. All the metrics are image similarity, OCR error and straight-line (LD) metrics on text pages. UVDoc's straightness metric is the closest proxy. Treat any claim of staff-line preservation as unverified, and measure it yourself (staff-line residual curvature after dewarp).
- Music-specific dewarpers are staff-line driven: Smude (spline fits to U-Net staff lines), oemer (staff-map-driven grid), homr (per-staff perspective correction), and the 2017 RANSAC paper. These use the lines themselves as the rectification signal, which is the better signal for this problem than text-line texture flow (UVDoc itself notes that text-flow methods are less suited to pages with sparse text).
- 2025-2026 dewarping models beyond those above: a SyntheticDoc dataset paper appeared in a search result (https://arxiv.org/pdf/2609.15503, snippet only). Not evaluated.

## 4. VLMs returning bounding boxes on dense documents

### 4.1 What the vendors say

- Anthropic, Coordinates and bounding boxes: https://platform.claude.com/docs/en/build-with-claude/vision-coordinates (opened).
  - "Claude works best with absolute pixel coordinates." It "does not work well" with normalised 0-1000 coordinates.
  - Coordinates are pixel positions "in the image Claude processes", i.e. after resizing; an A4 page at 130 DPI (1075 x 1520) is resized to 924 x 1307 on the standard tier.
  - "Small elements lose precision when an image is downscaled: for fine targets, crop the region of interest and send the crop."
  - PDFs are rasterised server-side at dimensions you do not control, so returned coordinates "can't be reliably mapped back onto the page"; rasterise yourself and pre-resize.
- Anthropic, Vision: https://platform.claude.com/docs/en/build-with-claude/vision (opened, saved text). Tiers: high-resolution tier "Claude 4.7 and later models" with 2,576 px long edge and 4,784 visual tokens; standard tier "All other models" with 1,568 px and 1,568 tokens. Limitations: "Claude's coordinate and localization outputs are approximate" and counting "might not always be precisely accurate, especially with large numbers of small objects". I infer Haiku 5.5 and Sonnet 5.5 are in the high-resolution tier because they are listed after 4.7; the doc lists them as supported but I did not see the tier table name them explicitly.
- Google Gemini image understanding: https://aistudio.google.com/docs/image-understanding (opened). Boxes are `[ymin, xmin, ymax, xmax]` normalised to 0-1000, descale yourself; Gemini 2.5+ can also return segmentation masks; images over 384 px are tiled at 768 x 768 with 258 tokens per tile.
- OpenAI: https://developers.openai.com/api/docs/guides/images-vision (opened). "The model struggles with tasks requiring precise spatial localization"; for coordinate-sensitive tasks resize images to the detail-level limits first and map coordinates back. The doc does not document a bounding-box output format. Patch tokens: ceil(w/32) x ceil(h/32), times a model multiplier (1.2 for gpt-6-astra, per the doc).

### 4.2 Independent evaluations

- Music-score layout, the one directly relevant benchmark: OmniScore-Bench, https://arxiv.org/pdf/2611.17870 (opened, Nov 2026; 3,000 questions, 12 VLMs, no LLM judge). Tasks T2.1 (locate systems and staves on the page, with parent system) and T2.2 (locate measure regions across each system, with parent system and left-to-right order). Region F1; for T1 the stated IoU threshold is 0.5. I did not find the threshold stated explicitly for T2, and I could not confirm whether T2.2 is run on full pages or on crops. Results (Table 2, region F1):

| model | T2.1 systems/staves | T2.2 measures |
|---|---|---|
| GPT-6.1 Sol | 98.9 | 98.2 |
| GPT-6 Astra | 98.6 | 98.4 |
| Gemini 4 Argon | 98.8 | 97.4 |
| Claude Opus 5.5 | 86.7 | 94.0 |
| Claude Fable 5.1 | 88.3 | 86.6 |
| Qwen 3.8 Max | 86.5 | 84.4 |
| Kimi K3.1 Pro | 94.0 | 91.5 |
| Gemini 3.8 Flash | 24.4 | 21.7 |
| DeepSeek V4.1 Flash | 36.0 | 41.4 |

  The authors also note Gemini 3.8 Flash climbs from 24.4 to 68.8 on T2.1 after a Markdown code fence is stripped: output-format failure, not perception, was a large part of the weak scores. Claude Haiku and Sonnet were not tested. Source images include AudioLabs measure-annotation pages (369 questions), Winterreise/Peters scans, MuseScore renders and CVC-MUSCIMA handwriting. Symbol-level boxes are very different: Opus scores 7.9 on notehead localisation versus 89-91 for GPT-6.1 Sol and GPT-6 Astra.
  Caveat: the authors say some T2 questions "supply object identities or structural givens", so scores can measure association rather than independent recovery.
- General detection, same-day leaderboard: Roboflow Vision Evals, https://playground.roboflow.com/arena/object-detection (opened; last evaluated 27 Nov 2026). RF-ODv2 mAP@50 (not music, not dense documents): GPT-6.2 Astra 68.6, Gemini 4 Carbon 68.7, Claude Fable 5.2 62.4, Claude Opus 5.5 50.7, Claude Sonnet 5.5 46.5, Claude Haiku 5.5 42.4, Gemini 3.8 Flash 52.3. Each configuration is run once, at "Low" effort. Cost and speed in the https://playground.roboflow.com/arena/ocr overview table are blended OD+OCR per-sample figures (for example GPT-6.2 Astra $0.045 and 13.2 s, Claude Opus 5.5 $0.021 and 7.6 s, Gemini 4 Carbon $0.014 and 22 s); Sonnet 5.5 and Haiku 5.5 had no cost/speed row.
- Older, informal: https://www.s-anand.net/blog/llms-still-do-not-locate-bounding-boxes-well/ (opened, Nov 2024): 13 models, subjective 1-5 ratings; "None of the models did a good-enough job"; Claude 3 Haiku scored 1/5 for positions; gridlines with labelled axes improved results for chatgpt-4o-latest, Gemini 1.5 Flash and Claude 3.5 Sonnet. A 2024 Roboflow note reported that repeated runs of Claude 3 Opus gave different coordinates for the same object (https://roboflow.com/blog/claude-3-opus-multimodal, snippet only).
- Counting: https://arxiv.org/html/2512.15254v1 (opened). Claude 4.5 Sonnet, Gemini 2.5 Pro and GPT-5 on category-agnostic counting up to 40: accuracy on FSC-147 0.21 / 0.51 / 0.20; Claude "tends to underestimate scenes with many objects, while GPT-5 tends to overestimate". Relevant to measure counting.
- Gemini detection on COCO, a blog benchmark: Gemini 2.5 Pro about 0.34 mAP, Gemini 3 Pro Preview about 0.41 mAP, 3.63 s per image (https://engineered.at/articles/is-gemini-2-5-good-at-bounding-boxes-sort-of, opened). Asking for masks in the JSON caused "infinite loops". A Google developer forum report that `thinking_budget > 0` hurt document boxes is anecdotal (https://discuss.ai.google.dev/t/gemini-flash-2-5-for-bounding-box-detection-performs-worse-when-using-thinking/87422, snippet only).
- Zero-shot detection on out-of-distribution classes remains weak: RF100-VL (https://arxiv.org/abs/2505.20612, opened) states that VLMs "still struggle to generalize to out-of-distribution classes".
- Document layout specifically: OmniDocBench (https://arxiv.org/pdf/2412.07626, snippet only) found general VLMs often lag specialist pipelines on standard documents; I did not find a Claude-inclusive layout-detection mAP comparison.
- Other music-VLM work: Calvo-Zaragoza et al. at WoRMS 2024 ("Can multimodal large language models read music score images?", inside https://arxiv.org/pdf/2411.15741, opened) tested GPT-4V, Gemini, Llama 3.2, Mistral 7B and Claude 3.5 on three small crops and found all of them unable to transcribe; some got key and texture right. LEGATO 2 (https://arxiv.org/abs/2607.05769, abstract opened) processes a page "system-by-system" with system-level segmentation, but it is an autoregressive VLM for transcription; weights and layout metrics were not stated on the page. MSU-Bench (https://arxiv.org/abs/2511.20697, snippet only) tests score understanding from ABC and PDF, not layout.
- So: has anyone used a VLM for music layout? OmniScore-Bench measured it for twelve models. I found no system that uses a Claude/GPT/Gemini model in production for music measure boxes, and no published Haiku/Sonnet-tier result.

### 4.3 Cost and latency, with explicit assumptions

My arithmetic, using Anthropic's own resize rule (https://platform.claude.com/docs/en/build-with-claude/vision-coordinates) and prices from https://platform.claude.com/docs/en/about-claude/pricing (opened): Haiku 5.5 $0.10 in / $0.50 out per MTok (prompts up to 100k), Sonnet 5.5 $2 / $10, Opus 5.5 $4 / $20; batch halves these. Output assumed at 2,000 tokens (JSON boxes for ~40 measures plus staves); this is my assumption.

| A4 page rendered at | tier the model sees | visual tokens | interline in the model's image (1.75 mm staff space assumed) |
|---|---|---|---|
| 150 DPI (1240 x 1753) | standard (resized to 924 x 1306) | 1,551 | ~7.7 px |
| 150 DPI | high-res (not resized) | 2,835 | ~10.3 px |
| 300 DPI (2481 x 3507) | high-res (resized to 1624 x 2296) | 4,756 | ~13.5 px |

Cost per page with these token counts: about $0.001-0.0015 (Haiku 5.5), $0.023-0.030 (Sonnet 5.5), $0.046-0.059 (Opus 5.5). Latency: no Claude-specific per-page figure measured here; the Roboflow table above gives 7-39 s per sample for frontier models at "Low" effort on mixed tasks. A dedicated YOLOv8m costs a GPU or CPU second and no per-call fee (measured 0.42 s GPU, 0.83 s CPU on 2016-2017 hardware).

### 4.4 Failure modes (documented versus inferred)

Documented in sources above: approximate coordinates, drift from server-side resizing and padding (Anthropic), non-determinism across runs (Roboflow 2024 note, snippet only), output-format failures that zero out a score (OmniScore: Gemini 3.8 Flash), undercounting of many small objects (Claude, counting paper), degraded performance when "thinking" is on (forum anecdote), loops when asked for extra fields (blog).
Inferred by me, not measured: dropped measures when a system has many narrow measures, boundaries snapping to wrong barlines because barlines are 1-3 px at the model's scale, and boxes that cut through a clef or key signature at a system start. These are the failures a measure-crop pipeline cannot tolerate, so they need a pilot before anyone relies on a VLM.

### 4.5 Honest comparison

| criterion | YOLOv8m layout detector | VLM boxes (Haiku/Sonnet class) | VLM boxes (frontier tier) |
|---|---|---|---|
| In-domain accuracy | mAP50-95 0.954 (all), 0.93 staff measures | not measured by anyone found | OmniScore region F1 94-98 on measures, IoU stricter than 0.5 unmeasured |
| Out-of-domain | measure boxes drop to 0.20-0.54 mAP50-95 | not measured | OmniScore pages mixed domains and handwritten; Opus 94 on measures |
| Tight crops | trained for them, 0.93-0.99 at IoU 0.5-0.95 | docs say approximate; resolution-limited | likely better; unmeasured at tight IoU |
| Determinism | yes | no (run-to-run variation reported) | no |
| Cost per page | ~0 marginal | ~$0.001-0.03 | $0.02-0.06 on Roboflow blended figures |
| Needs training data | yes (but weights exist) | no | no |
| Fails loudly? | confidence scores | JSON can be wrong and plausible | same |

For a pipeline that must hand clean measure crops to a symbol detector, the detector wins on reliability and cost. A cheap VLM may be fine as a cross-check, not a source of truth.

## 5. Reading order and structure

- Staves to systems: staves at the same vertical band joined into a system, as in the omr-layout-analysis README; Kletz and Pacha bootstrapped staves from measure y-overlaps. Both are heuristics on boxes, so skew is a risk; grouping should use barlines crossing staves as a second signal. homr merges grand staves and braces from clef/barline anchors (opened README).
- Linking measures vertically: the "system measure" class gives a box spanning all staves in a measure; staff-measure boxes inside it give per-staff measures. The 2024 paper motivates this as a sanity check on de-synchronised parts. img2Mxml aligns measures pairwise by vertical sort and horizontal overlap and eliminates misidentified overlaps.
- Ordering systems and measures: Waloschek et al. sort detections using Mexin et al.'s measure-numbering rules because detectors return boxes unordered (ISMIR 2019 paper). The Dvorak README does not describe ordering. Systems across pages are in page order then top to bottom; multi-column or facing-page layouts were not found treated in any music paper.
- Instrument labels, titles, lyrics: not part of any layout detector found. Castellanos et al. treat lyrics and text regions as layout classes only on historical manuscripts (opened). Negative samples (blank/cover pages) in MZKBlank are the only text-class handling in the YOLOv8 work. LEGATO 2 includes embedded text such as titles in its output (abstract only). This is where a VLM or OCR is plausibly useful, because the target is semantic, not geometric.
- Multimeasure rests and empty staves: OmniScore's prompt explicitly keeps a compressed multimeasure-rest as one region with its span; no detector paper handles them. Dvorak counts "only staves containing music" as valid, so empty staves are inconsistently labelled.
- Provided identifiers help VLMs: OmniScore T2.3 and the counting results show scores jump when object identities are supplied. Expect a VLM to be far better at "which of these 12 numbered boxes is a title" than at "draw every measure".

## 6. Recommended stage-1 design

1. Ingest. Rasterise PDFs yourself (never send a PDF to a model if you need coordinates). Start at about 300 DPI, keep the original raster as the coordinate frame for everything downstream. Keep a record of all transforms (deskew, dewarp, scale) so boxes can be mapped back.
2. Page conditioning. For clean renders/PDF scans: global deskew by projection or Hough, binarise only for measurement (Sauvola), keep grayscale for models. For photos: page-boundary crop, then either UVDoc (MIT, 8 M params) or a staff-line-driven dewarp (Smude-style spline fit is AGPL+Commons Clause, so reimplement or avoid; oemer's grid dewarp is MIT). Gate any dewarp with a measured staff-line straightness and interline-consistency check, because no one has published staff-line preservation numbers. Fall back to per-staff local rectification (homr approach) when page-level dewarp leaves residual curvature.
3. Scale. Estimate interline by run-length histogram, then rescale to about 20 px (the Audiveris working point). Re-estimate per staff on photos.
4. Layout detector. Run the YOLOv8m omr-layout-analysis model (five classes) on the page, fine-tune on your own pages as soon as you have a few hundred annotated ones. Rely on system, grand staff and staff boxes (high transfer); treat measure boxes as proposals. Use NMS settings that preserve grand-staff/system overlaps.
5. Staff geometry. Within each staff box, segment staff lines with a small U-Net (oemer/homr-style; or train on the MuseScore/OpenScore renders you already can generate) and classical run-length checks; fit five polylines or splines per staff, per-staff interline and local skew. This gives vertical staff position and a tight staff crop that is independent of the detector box quality.
6. Barline evidence. Detect barlines in the system crop (U-Net barline channel as in Smude/homr, plus classical vertical run checks across the full system height). Re-snap each measure boundary to the nearest barline that spans the right staves; flag measures with no barline support, measures narrower than a threshold in interlines, or counts that differ between staves in a system. Repeat barlines and double barlines collapse to one boundary; pickup measures and a measure split by a system break are unverified in the literature, so make them explicit cases in your own test set.
7. Structure. Build the hierarchy page -> systems -> staves -> measures using system-measure boxes for vertical linking. Order systems top to bottom and measures left to right; carry over measure indices across system breaks. Produce a confidence per object and a list of failed checks.
8. Output for the symbol detector: per-measure crops cut from the dewarped, interline-normalised image with a margin, plus the staff-line polylines inside each crop so vertical staff position can be computed exactly.

### 6.1 Where a VLM belongs

- Does not belong: producing system, staff or measure boxes as the source of truth. Reasons: Claude's docs call coordinates approximate and resolution-limited, no cheap-tier result exists, run-to-run variation, and the detector's measured cost and accuracy are better.
- May belong, with numbered-box prompts and crops (each below the standard-tier long-edge limit, ideally a single system at a time):
  - Auditing: send the detected boxes drawn and numbered on the page and ask for "missing, merged or split measures" and for non-music regions (title, composer, lyrics, page number). Treat answers as flags for human review or second-pass detection, never as automatic corrections. Counting is a known weak point (Claude underestimates dense scenes).
  - Semantics that boxes cannot supply: instrument names and part labels at the left of each system, tempo/title text, whether a page is a score, part or cover.
  - Hard-page fallback: if barline checks fail on a system, a frontier-tier model asked to propose barline x-positions on a single system crop (sent at native resolution, pixel coordinates, with a ruler overlay) is a plausible rescue. This is a hypothesis; it should be piloted on 50 hard systems before adopting.
- Pilot to decide: run the omr-layout-analysis model, a Haiku 5.5 / Sonnet 5.5 audit pass, and (optionally) a Sonnet 5.5 whole-page box request on 100 held-out pages across engraved scans, phone photos and handwritten, and compare measure recall at IoU 0.5 and 0.75. That experiment is cheap (about $0.001-0.03 per page by section 4.3) and is the only way to know where Haiku/Sonnet sits, since the published numbers skip them.

## 7. Could not verify / open items

- Egozy: no work by that name found on measure or bar-line detection.
- Cardoso et al. stable paths: abstract only; datasets and numbers not seen. Dalitz comparison: conclusions seen; per-algorithm error rates not extracted.
- Audiveris scanning guide (DPI and "about 20 pixels" wording): both scanning URLs failed; the 20-pixel figure rests on the SCALE page ("not too far from 20 pixels"), the 300/400 DPI figures rest on a search snippet.
- Whether OmniScore-Bench T2 uses IoU 0.5, and whether T2.2 is page-level or crop-level; Claude Haiku/Sonnet performance on layout; any VLM numbers at IoU above 0.5.
- Whether Haiku 5.5 and Sonnet 5.5 are on the high-resolution tier (inferred from "4.7 and later").
- Staff-line preservation by DocTr, DewarpNet, UVDoc, D2Dewarp (no published result; D2Dewarp weights unreleased as of its v2).
- Handling of pickup measures, repeat barlines and measures broken across systems in any detector: no evidence found.
- Weights or licences: AudioLabs licence (page states none); OSLiC and MuseScore-derived data licensing; DeepScoresV2 resolution (snippet only).
- Not opened (snippet only): ISMIR 2023 few-shot layout paper, SAE binarisation numbers, ICDAR 2013 competition results, SMB results for Audiveris/oemer/homr (the SMB paper, https://arxiv.org/html/2506.10488v2, opened, evaluates only a Sheet Music Transformer baseline on staff regions and states it assumes "a previous LA step", which is a useful reminder that recognisers still expect layout analysis to have been done).
- Model names in the Roboflow and OmniScore results (GPT-6.x, Gemini 4, Claude Fable 5.x) were taken as published on those pages; I did not independently verify each model's existence beyond Anthropic's pricing and vision docs, which do list Claude Fable 5.2, Opus 5.5, Sonnet 5.5 and Haiku 5.5.
