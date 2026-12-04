# Detection-based OMR: prior work, with a focus on how pitch / staff position is obtained

Compiled 2026-12-04. Scope: detector-centred OMR (object detection, instance segmentation, segmentation plus connected components), the notation-assembly stage that follows it, and how pitch is recovered.

Verification convention used throughout:
- **[read]** means I opened the full text or the page, and the numbers below come from it.
- **[abstract/snippet]** means I only saw an abstract, landing page or search-result excerpt. Numbers from these sources are not independently checked.
- **[not opened]** means the source is mentioned but I did not retrieve it.

## 0. Corrections to the brief

1. **"Toward a More Complete OMR Solution" (Yang et al., ISMIR 2024) does not use DeepScoresV2.** I read the full HTML. It trains YOLOv8l only on MUSCIMA++ v2.0 (140 handwritten pages), on binarised pages with staff lines removed. It has no pitch or staff-position handling at all. It is evidence for "YOLOv8 can detect music primitives" and for "train assembly on detector output", not for pitch.
2. **Pacha and Calvo-Zaragoza (ISMIR 2018, mensural) did not put staff position into the detector's class.** Position is a second, separate CNN run on a 224x448 patch centred on each detection. Merging position into the detector is listed as *future work* in that paper.
3. **I found no work that fully matches the planned architecture** (a detector whose classes are symbol type plus vertical position, evaluated end to end to MusicXML). The closest is Pacioni and Fernandez de Vega (2026, section 1.12), which compares exactly that against type-only detection plus geometry. It is a small study.
4. **I found no RT-DETR OMR paper.** RF-DETR and vanilla DETR appear (sections 1.13 to 1.15). No keypoint or pose-style notehead localisation paper turned up; the nearest analogues are DWD energy-map centres and Hajic's pixel-classify-plus-box-regression.

---

## 1. Annotated bibliography

### 1.1 Pacha, Hajic, Calvo-Zaragoza (2018), "A Baseline for General Music Object Detection with Deep Learning" [read]
- URL: https://repositum.tuwien.at/bitstream/20.500.12708/20052/1/Pacha-2018-Applied%20Sciences-vor.pdf (Applied Sciences 8(9):1488; I could not open the MDPI page, it returned 403).
- Compares Faster R-CNN, RetinaNet and U-Net on DeepScores, MUSCIMA++ and Capitan (mensural). Same 60/20/20 split everywhere, evaluated with the strict COCO protocol (IoU 0.5 to 0.95).
- COCO mAP / w-mAP (%): DeepScores Faster R-CNN 19.6 / 14.4, RetinaNet 9.8 / 1.9, U-Net 24.8 / 23.3. MUSCIMA++ Faster R-CNN 3.9 / 7.9, RetinaNet 7.7 / 4.9, U-Net 16.6 / 33.6.
- The authors say these are far lower than earlier PASCAL-VOC-style numbers (80% on snippets, 76% on full pages) partly because of the stricter metric and split.
- RetinaNet could not detect small objects, and noteheads are the most frequent class in DeepScores. Faster R-CNN ran out of proposals in cluttered regions.
- U-Net with connected components merges overlapping beams and chord noteheads, and fragments long symbols such as barlines and stems.
- Pitch is not addressed. The paper notes that "30+ classes are necessary for pitch and duration inference".

### 1.2 Pacha, Choi, Couasnon, Ricquebourg, Zanibbi, Eidenberger (DAS 2018), "Handwritten Music Object Detection: Open Issues and Baseline Results" [read]
- URL: https://www.cs.rit.edu/~rlaz/files/DAS_2018_paper_59.pdf
- Faster R-CNN with Inception-ResNet-v2, COCO-pretrained, on MUSCIMA++ v1. Best: **80.0% mAP, 93.9% w-mAP** with 71 classes and staff lines present (Table I). With all 105 classes and staff lines present: 69.5% mAP, 93.6% w-mAP.
- Pages are **cropped per staff** (about 200 slices, extending from the bottom of the staff above to the top of the staff below), then cut horizontally to at most 2:1 with about 15% overlap.
- Only annotations with intersection-over-area of at least 0.8 inside the crop are kept as ground truth. Six classes had no fully visible instance in the test crops and were undefined.
- Dropping classes with fewer than 50 samples gave +6% mAP. The authors say there is a minimum of about 20 samples per class for training to be meaningful.
- Removing line-shaped classes (49-class variant) did not help other classes. Removing staff lines had minimal effect.

### 1.3 Tuggener, Elezi, Schmidhuber, Stadelmann (ISMIR 2018), "Deep Watershed Detector for Music Object Recognition" [read]
- URL: https://arxiv.org/pdf/1805.10548
- Fully convolutional net predicting an energy map, a class map and a bounding-box map; objects are recovered as watershed components. Whole pages are processed after interline normalisation (10 px for DeepScores, 20 px for MUSCIMA++). Training uses random 960x960 crops.
- DeepScores (123 classes): the top ten classes hold more than 85% of instances. The paper says "catastrophic imbalance" prevented detecting all classes.
- Rare classes: AP is "almost zero for most of the rare classes". A weighted loss was tried and did not work.
- Strongly detected classes (AP@0.5, Table 1): whole-rest, flat, natural, notehead-full, sharp, stem. On MUSCIMA++ (Table 2, AP@0.25): ledger-line 0.916, staccato-dot 0.830, duration-dot 0.729, 8th-flag 0.706, beam 0.641.
- Bounding-box regression is inaccurate: AP is much higher at overlap 0.25 than at 0.5.
- Authors attribute good staccato-dot detection to detecting in context on full pages rather than on tiny patches. They state that Pacha's snippet R-CNN gets higher scores, but it is "unclear how recognition performance is affected when results of overlapping and potentially disagreeing snippets are aggregated".
- Pitch is not addressed. It is a pure symbol detector.

### 1.4 Elezi, Tuggener, Pelillo, Stadelmann (2018), "DeepScores and Deep Watershed Detection: current state and open issues" [read]
- URL: https://arxiv.org/pdf/1810.05423
- Describes the move to DeepScores-extended: every object gets an onset tag, and **every notehead gets its relative position on the staff and its duration** in the annotation.
- Notehead black "contains more symbols than the rest of the classes combined".
- Imbalance fix: paste 12 synthesised crops of rare symbols (130x80 px) into the top margin of each training page. Also pretrain on fully balanced synthetic scores. Both reported as promising and preliminary.
- A plain printed-and-rescanned version of DeepScores initially produced no detections on test data (overfitting), fixed with L2 regularisation.

### 1.5 Tuggener, Satyawan, Pacha, Schmidhuber, Stadelmann (ICPR 2020), "The DeepScoresV2 Dataset and Benchmark for Music Object Detection" [read]
- URL: https://stdm.github.io/downloads/papers/ICPR_2020.pdf (dataset record: https://zenodo.org/record/4012193).
- 255,385 synthetic pages (dense subset 1,714), about 151M instances, **135 classes**, oriented bounding boxes, onset beat per symbol.
- **Staff position:** "All notehead classes are split into -InSpace and -OnLine subclasses, making subsequent position-based pitch detection more robust against minor perturbations." Every notehead also stores its relative staff position as an extra field. So the dataset class encodes only *on line vs in space*, not the full position. I did not find the numeric range of the stored position field; unverified.
- Baselines, trained on the dense train split, evaluated at full resolution on aligned boxes:
  - Faster R-CNN with HRNet backbone: **mAP 0.700, AP0.5 0.799**; weighted mean 0.608 / 0.676.
  - DWD: mAP 0.203, AP0.5 0.503.
- Selected Faster R-CNN per-class mAP / AP0.5 (Table IV). Noteheads split on/in space are both about 0.93 mAP:

| Class | Instances | Faster R-CNN mAP / AP0.5 |
|---|---|---|
| noteheadBlackOnLine / InSpace | 34,785 / 33,923 | 0.934 / 0.973 and 0.933 / 0.969 |
| stem | 65,088 | **0.004 / 0.013 (effectively missed)** |
| legerLine | 23,809 | 0.656 / 0.854 |
| beam | 18,846 | 0.819 / 0.919 |
| augmentationDot | 5,525 | 0.765 / 0.871 |
| slur | 2,430 | 0.771 / 0.881 |
| tie | 2,532 | 0.698 / 0.859 |
| articStaccatoAbove / Below | 1,193 / 503 | 0.745 / 0.891 and 0.641 / 0.790 |
| accidentalSharp / Flat / Natural | 2,133 / 1,164 / 1,941 | 0.940 / 0.899 / 0.900 |
| restWhole | 94 | 0.069 / 0.085 |
| flag32ndDown, articTenutoBelow | 239, 27 | 0.000 |
| tupletBracket | 25 | 0.468 / 0.684 |

- Authors conclude AP0.5 and mAP "are not well-suited to judge a music object detection system", because DWD stem boxes looked usable but scored near zero.
- Orthogonal boxes are unsuitable for beams, ties and slurs.
- The dataset is synthetic and clean. The authors note generalisation to scans is open.

### 1.6 Tuggener et al. (TISMIR 2024), "Real World Music Object Recognition" [read]
- URL: https://transactions.ismir.net/articles/10.5334/tismir.157
- S2A-Net oriented detector. RealScores is 12,553 annotations over 61 of DeepScoresV2's 136 classes.
- AP at overlap 0.25: baseline 87.6% on DeepScoresV2 but **36.0% on real scans**. The ScoreAug augmentation (synthetic scores laid over scanned blank pages) gets to 56.5%, and ScoreAug plus a full-page fine-tune ("Finalise") 73.7%. Adversarial domain adaptation alone gave 48.9%.
- The 0.25 threshold was chosen because of low overlap on small objects.
- Training used 0.5x scaling and random 1000x1000 crops. The "Finalise" step on full pages was needed "because the models lacked global awareness".
- Reports a steep drop when interline spacing is outside **8 to 12 px**.
- No per-class results. Does not say whether staff position is used.

### 1.7 Hajic and Pecina (2017), "Detecting Noteheads in Handwritten Scores with ConvNets and Bounding Box Regression" [abstract read]
- URL: https://arxiv.org/abs/1708.01806
- Pixel classification plus box regression for noteheads; detection F-score 0.97 on binary MUSCIMA++ images. No staff removal needed.

### 1.8 Hajic, Pecina (ICDAR 2017), "In Search of a Dataset for Handwritten OMR: Introducing MUSCIMA++" [partly read]
- URL: https://arxiv.org/pdf/1703.04824
- Ground truth is a **notation graph**: symbols as vertices with class and position, relationships as edges. The paper states that the graph allows unambiguous inference of pitch and duration. v0.9 had 140 pages, 91,255 symbols, 82,261 relationships. v2.0 per Yang et al.: 91,254 symbols, 82,247 relationships, 163 classes. Staff lines are separate (staff removal output), and pitch is derived deterministically from the graph plus the staff lines.

### 1.9 Hajic, Dorfer, Widmer, Pecina (ISMIR 2018), "Towards Full-Pipeline Handwritten OMR with Musical Symbol Detection by U-Nets" [read]
- URL: https://ismir2018.ismir.net/doc/pdfs/175_Paper.pdf
- U-Net semantic segmentation plus connected components for noteheads, stems, beams, flags, ledger lines, rests, clefs, accidentals, dots, barlines. Binary pairwise classifier for assembly edges (F 0.92), with heuristics to discard obviously wrong edges.
- **Pitch is deterministic:** staff lines are re-introduced (assumed correctly detected via projection heuristic), noteheads connect to stems and ledger lines through the graph, pitch is inferred from position, clef and accidentals.
- **Pitch F-score 0.81 per staff** on 118 test staves (0.83 monophonic; 0.88 ignoring clef errors). Page level with DTW alignment is only **0.59**, "mostly due to the polyphony desynchronization effects of bad duration inference". Mostly monophonic pages: 0.78.
- Training noteheads, stems, beams and flags in one multichannel net worked. Training all classes together hurt. **Clefs** were the worst class and are critical because they shift pitch for everything after them. Clef F-score was 0.16 to 0.49 in the all-classes multichannel setup versus 0.77 to 0.96 with a separate decoder plus oversampling.
- Cites older printed-music pitch accuracies: 96% (GAMUT), 98.7%, 98% (CANTOR), 95%, and 85% joint pitch and duration. I did not check those originals.

### 1.10 Calvo-Zaragoza, Hajic, Pacha (ACM CSUR 2020), "Understanding Optical Music Recognition" [read selectively]
- URL: https://arxiv.org/pdf/1908.03608
- Survey. Makes the point that OMR must convert graphical position into pitch using clef and accidental context. This is the formal justification for a position-then-rules design. It describes the pipeline stages (detection and classification, notation assembly, encoding). I did not find quantitative detection-versus-position comparisons in it.

### 1.11 Pacha and Calvo-Zaragoza (ISMIR 2018), "Optical Music Recognition in Mensural Notation with Region-based CNNs" [read]
- URL: https://ismir2018.ismir.net/doc/pdfs/32_Paper.pdf
- Faster R-CNN (Inception-ResNet-v2) detects 32 classes of handwritten mensural symbols on **camera-captured** pages (60 pages, 15,258 symbols, about 3000x2000 px, downscaled 3x to 1000 px on the long edge).
- **Position** is a second stage: a separate CNN on a 224x448 crop centred on each object, classifying 14 vertical positions (L0..L6 lines and S0..S6 spaces, with ledger lines inserted locally). Accuracy **over 98%** on 1,318 test symbols, with "the few remaining errors mostly human annotation errors".
- Detection: 66% mAP, **76% w-mAP**. Dots, rests and barlines get AP of only 10 to 40%. Dot, semibrevis rest and minima rest are the smallest objects and confused with each other.
- Many boxes were found with IoU just below threshold. The authors flag downscaling as the main loss and suggest an FPN.
- Position is not predicted for beams, barlines, fermatas, time signatures and augmentation dots. Duration handling (beam grouping) is left to the third stage.
- Position-in-detector was explicitly left for future work.

### 1.12 Pacioni and Fernandez de Vega (AI-LEAP 2026, CEUR Vol-4305), "Hybrid AI Approaches for Improving 4-part Harmony Learning. Applications to Handwritten OMR" [read]
- URL: https://ceur-ws.org/Vol-4305/1_paper.pdf (published 2026-10-28)
- The only direct comparison I found of **class-encoded position versus geometry**, same detector (YOLO26), same weights, same hyperparameters, same boxes.
- Corpus: 135 phone images and scans of pencil four-part harmony on pre-printed staves, 4,803 boxes. 95 train, 20 val, 20 test, **split stratified by flat versus visibly curved page**. Whole notes dominate (2,469), then half (1,339), quarter (584), accidentals (409). No eighth notes and only two rests, so out of scope.
- Arm A, "type + position": **67 classes** (observed type x step pairs). **13 have fewer than 10 training examples, 8 fewer than 3.**
- Arm B (hybrid): 6 classes (three heads, three accidentals). Pitch from geometry: Sauvola binarisation, Hough deskew, staff curves fitted per staff with a shared parametric model and Huber IRLS. Head centre found inside the box (the box includes the stem, so its centre is biased by more than a step). Rescaled so one staff space is 24 px; 1600 px input.
- Staff fit: median error 0.93 px (0.19 of a line thickness), acceptable on 39 of 40 pages.
- Results on 476 test notes (a missing note counts as an error):

| | hybrid | 67-class end-to-end |
|---|---|---|
| heads found | 98.9% | 93.3% |
| correct type | 98.3% | 92.2% |
| correct pitch | 91.0% | 88.4% |
| inside the staff (386) | 95.1% | 92.0% |
| on ledger lines (90) | 73.3% | 73.3% |
| type and pitch | **90.3%** | **87.6%** |

- The authors themselves say the 2.7-point gap is not an established ordering: 476 notes, 20 pages, one seed, not matched operating points (the 6-class detector emitted 663 boxes versus 490 for the 67-class one, so recall is not comparable).
- Qualitative finding: the position-class detector "leaves whole chord columns undetected". Ledger-line notes are under a fifth of the notes but carry 56% (hybrid) and 44% (baseline) of errors. Hand-drawn ledger lines are not on the printed grid, so extrapolating the grid fails; counting ledger strokes beside the note was the fix, and fell back to extrapolation on about half of the notes.
- Their earlier attempt used two detectors (symbol and pitch) and "the difficulty proved to be establishing the correspondence between the two sets of detections".

### 1.13 Yang, Zhang, Qiu, Wan, Smith (ISMIR 2024), "Toward a More Complete OMR Solution" [read]
- URL: https://arxiv.org/html/2409.00316v1
- YOLOv8l (COCO-pretrained), binarised MUSCIMA++ v2.0 pages with staff lines removed, about 3500x2000 px. Training: 14 random 1216x1216 crops per page resized to 640x640. Inference: overlapping crops, merge, IoU filter.
- Test mAP / weighted mAP: **163 classes 84.79 / 92.67; 73 "essential" 85.67 / 89.96; 20 primitives 94.22 / 95.72.** The 20-class result beats YOLOv4+CBAM (91.8) by 2.4, but earlier work used MUSCIMA++ v1.0.
- 48 of 163 classes never appear. Top five by frequency are stem, noteheadFull, ledgerLine, beam and staffSpace.
- Assembly: a small MLP over normalised box coordinates plus a class embedding. Match+AUC metric. Training assembly on detector output (and on soft class probabilities) beats training on ground truth: 73 classes 92.44 to 95.00; 163 classes 83.97 to 87.10.
- No per-class AP, no pitch, no MusicXML, single handwritten dataset.

### 1.14 Penarrubia, Garrido-Munoz, Valero-Mas, Calvo-Zaragoza (ISMIR 2023), "Efficient Notation Assembly in OMR" [read]
- URL: https://archives.ismir.net/ismir2023/paper/000020.pdf
- On MUSCIMA++ ground-truth symbols: the earlier CNN assembler (Pacha) F1 93.0% but about 25 minutes per page; best MLP (64,512) F1 91.9% at 176 ms per page. The MLP degrades more slowly as box IoU drops. Efficiency matters for interactive use.

### 1.15 Detection-adjacent and other relevant work
- **Aalborg student report, Braae and Rusbjerg, "DETR for Combined Object Detection and Notation Assembly in OMR"** [read] https://projekter.aau.dk/projekter/files/414945223/mi1014f21_thesis.pdf. Vanilla DETR on MUSCIMA++: **AP 6.97, AP50 19.2**, versus 69.5 for the Faster R-CNN baseline. AP for small objects (APs) is 4.2, APl 28.1. Per-class AP: noteheadFull 2.4, stem 1.0, legerLine 1.1, augmentationDot 0.0, staccato 0.0, slur about 17, beam about 9. Adding a relation head did not help. This is a student report, not peer reviewed.
- **Huang et al. (arXiv 2611.26958, Nov 2026), Schenkerian OMR** [read] https://arxiv.org/html/2611.26958v1. The most recent mixed-detector evidence. YOLOv8L runs on 1216x1216 tiles (stride 960). **RF-DETR runs on full-width strips of height 768** (stride 384) and handles large symbols. On their handwritten Schenkerian set: YOLOv8L mAP50 62.46, RF-DETR 48.40, ensemble 62.89; on symbols with long side above 800 px RF-DETR (67.75) far exceeds YOLOv8L (43.18). MUSCIMA++: ensemble 87.13 mAP50, 97.93 w-mAP50 versus 84.24 / 96.73 for Yang et al. Pitch is from staff position, clef, key and accidentals, but no pitch accuracy is reported. Tile-edge fragments of long symbols have to be removed before the final NMS. Topological-network assembly gets link F1 96.68 on MUSCIMA++.
- **Shatri and Fazekas (KDIR 2024), "Knowledge Discovery in OMR: ... Instance Segmentation"** [read] https://arxiv.org/pdf/2408.15002. Mask R-CNN on DoReMi and MUSCIMA++; best mAP 59.70% (ResNet101). Staff lines and stems are hard for it due to downsampling, so staff detection is classical (Otsu, morphology, contour aspect ratio), run in parallel for pitch. No pitch accuracy reported.
- **Shishido et al. (2021), img2Mxml / MMdA** [read] https://arxiv.org/pdf/2106.12037. The closest published precedent to a **measure-crop plus YOLO** design. YOLOv5x detects measures (classes x0, x1, y0 = measure starting with G clef, F clef, other), mAP@0.5 0.95 from 47 pages; 100% of measures recovered on a PDF page and a phone photo, 94% on a held-out Bach page (1 of 66 mislabelled, 2 fused). Each measure is levelled and resized, then five separate YOLOv5 models (accidental, arm/beam, body, clef, rest) each reach mAP@0.5 of about 0.94 or higher on only 150 to 611 training measures. Staff-line positions are fitted per measure with parameters alpha and beta, and each component is mapped to a staff position. Clef and accidental state are carried left to right in assembly. **No note-level accuracy is reported**, and the evaluation is small (a few pieces).
- **Romao et al. (REIC 2026), hybrid YOLO and Gemini** [read] https://journals-sol.sbc.org.br/index.php/reic/article/download/6891/3850/37494. Three YOLO networks (staff-line detector, a 21-class pitch detector, an 8-class duration detector) plus an LLM for clefs. mAP50 **0.995** for the pitch network, on 137 *synthetic* PrIMuS scores, monophonic. Treat as an upper bound on easy data; no note-level accuracy and no photos.
- **Prionggo and Tanuwijaya (JTMI 2025), "Rule-Based Pitch Inference in OMR on Polyphonic Scores using YOLOv12"** [abstract/snippet only; full text 403] https://jurnal.unmer.ac.id/index.php/jtmi/article/view/16291. Per the search-result abstract: DeepScoresV2-Dense, 30 epochs transfer learning, mAP50 0.75, precision 0.85, **recall 0.58**, rule-based pitch accuracy 0.87 and F1 0.87. Low recall suggests missed noteheads dominate; protocol unchecked.
- **Torras et al. (arXiv 2605.18436, May 2026), MusiCorpus** [partly read; 100k of 164k characters] https://arxiv.org/html/2605.18436. YOLOv12 baseline on 640x640 patches, SMuFL-named primitive classes, no staff-position class. mAP50 on noteheadBlack 0.99 (OmniOMR, 1,794 instances) and 0.87 (Dolores, 52,755); clefs 0.88 and 0.48 (11 and 86 instances).
- **Oemer** [README and source read] https://github.com/BreezeWhite/oemer. Segmentation, not detection: two U-Nets (staff lines plus symbols; noteheads, clefs and accidentals, stems and rests), SVMs for symbol subtypes, deskew, then heuristic assembly. Staff lines come from row-wise pixel peaks, with `unit_size` (staff-line spacing) as the base unit. Each notehead gets an **integer position index** relative to its staff (0 = bottom space), and `build_system.py` converts it with a clef-specific seven-letter lookup (`G_CLEF_POS_TO_PITCH`, `F_CLEF_POS_TO_PITCH`) plus key signature. Augmentation dots come from local pixel density, durations from counting beams and flags near the note group. Only G and F clefs are handled in that lookup. Authors give no accuracy figures and say it takes 3 to 5 minutes on a GPU; successor project homr is said to be better. I did not verify homr.
- **Audiveris** [handbook pages read] https://audiveris.github.io/audiveris/_pages/explanation/steps/ledgers and https://audiveris.github.io/audiveris/_pages/guides/advanced/training. Geometry-first. Staff lines and ledger lines are detected before heads (LEDGERS runs before HEADS), and head scanning is "driven along the staff lines and ledgers". The glyph classifier is a small neural network (one hidden layer) trained on glyph/shape samples. The handbook pages I read do not explain pitch assignment or whether staff position is a classifier input; I could not verify more.
- **TrOMR (Li et al., 2023)** [read] https://arxiv.org/pdf/2308.09370. Not detection-based, but a useful comparison. Staff detection module crops single staves from full pages (precision 98.99%, recall 97.32% on their camera page set), then a transformer predicts separate rhythm, pitch and accidental sequences. Symbol error rate on their own camera dataset full pages (merged pitch and rhythm): **0.027** (about 2.7%). Evaluated on their own data.
- **Marselletti and Pacioni, decentralised OMR with YOLOv9c and FedGP** [snippet only] https://arodes.hes-so.ch/record/17393?ln=FR. mAP50 0.6775 versus 0.6467 for FedAvg at round 8 on a non-IID split. No pitch results seen.
- **M-DETR (Expert Systems with Applications, 2024)** [snippet only; page fetch failed] https://www.aminer.org/pub/65f26bc513fb2c6cf614b247/m-detr-multi-scale-detr-for-optical-music-recognition. Claims 90.6% recognition accuracy on seven small note types, better than Faster R-CNN and YOLOv5. I could not verify the setup.
- **Other full-page/ sequence-based work seen and not used for the answers:** LEGATO https://arxiv.org/abs/2506.19065 (ICLR 2026, ABC output), Rosello et al. https://arxiv.org/abs/2609.05662 (full-page handwritten monophonic), OMR for jazz lead sheets https://arxiv.org/html/2509.05329v1 (sequence model, pitch as tokens).
- **Not opened:** DeepScoresV2-era "Full-page music symbols recognition: state-of-the-art deep models comparison..." (HAL hal-04268139, blocked by bot protection; abstract only via search). A TU Wien 2024 thesis on GNN semantic reconstruction (de Lambertye) and MusiGraph (Baro et al.) appeared in search results only. Mayer et al. pianoform OMR (https://arxiv.org/abs/2403.13763) seen as a snippet only. I found no paper that uses a graph neural network for assembly on detector output beyond the topological network in 2611.26958 and the MLP/CNN pairwise classifiers above.

---

## 2. Answers to the design questions

### a) Class-encoded staff position versus generic detection plus geometry

**What has been tried**
- *Separate position classifier on a crop around each detection* (Pacha and Calvo-Zaragoza 2018): 14 classes, over 98% accuracy on ground-truth symbols from camera-captured manuscripts. This tested position in isolation, not the end-to-end loss from missed or misplaced boxes.
- *Position folded into the detector class:* Pacioni 2026 (67 type x step classes, YOLO26) and the earlier Sharpmony work they cite (reported accuracy below 70%, partly digital corpus). DeepScoresV2 partially does it by splitting noteheads into OnLine and InSpace and storing the exact position as a field.
- *Two separate detectors, one for symbols and one for pitch:* the Pacioni team tried it and found matching the two sets of detections difficult. Romao 2026 splits into pitch and duration YOLOs.
- *Geometry after detection:* Hajic 2018 (U-Net), oemer, Audiveris, Shatri 2024, Prionggo 2025, Pacioni's hybrid, img2Mxml, and the Schenkerian pipeline. This is the dominant approach in the literature.

**Which is more accurate?** Only one controlled comparison exists (Pacioni 2026, section 1.12). Hybrid 90.3% versus class-encoded 87.6% type-and-pitch correct on 476 notes. The authors decline to claim an ordering. Both reach the same 73.3% on ledger-line notes. What is better supported:
- The class-encoded detector lost recall (93.3% vs 98.9% heads found), though at non-matched operating points. It missed whole chord columns.
- The class space is sparse: 67 classes, 13 of which have under 10 training samples.
- Geometric reading needs no position labels and carries over to any staff, but needs an accurate staff fit and a correct head centre inside the box.

**Warped or skewed scans.** The one study that stratified by page curvature is Pacioni's, and the staff curves (a shared parametric model with Huber fit) tracked sloped and curved staves to a median 0.93 px. In that data the geometric route held up on curved pages; a position-class detector must infer "which line" from local appearance alone and has no explicit curvature model. I found no experiment isolating warped versus flat for the class-encoded route. Hajic's pipeline assumed staff lines were correct. The oemer and img2Mxml approaches deskew or level first, then read positions. TISMIR 2024 shows detectors are sensitive to scale: a steep drop when interline spacing leaves 8 to 12 px. Pacioni normalises to 24 px per staff space.

**How many position classes?**
- Pacha mensural: 14 (L0..L6 and S0..S6 in their Figure 2: the five staff lines and four spaces plus ledger positions; the ledger extent per side is my reading of the figure).
- Pacioni: steps 0 to 8 on the five lines, -1 and 9 for the spaces just outside, ledger notes beyond that; 67 observed type-step pairs from a four-part-harmony corpus with whole, half, quarter notes.
- My own arithmetic, not from literature: counting half-line steps from the bottom line, a note position range of about -9 to +17 (27 positions) covers four ledger lines each side. Piano-range music can need up to 9 above treble before an 8va sign, but I found no paper reporting the range actually needed. Unverified.
- Ledger notes are rare (19% of Pacioni's notes) yet generate most errors (56% of hybrid errors), so a class set covering many ledger positions will be very sparse.

**Class imbalance handling in the literature**
- Drop classes under 50 samples (+6% mAP) and aim for at least about 20 per class (Pacha DAS 2018). Yang et al. keep 73 of 163 "essential" classes.
- Paste synthetic rare-symbol crops into training pages and pretrain on balanced synthetic scores (Elezi 2018); loss weighting did not work (Tuggener 2018).
- Separate decoders and oversampling for clefs (Hajic 2018).
- Weighted mAP is reported next to mAP because the gap shows how bad rare classes are (Pacha, Yang).
- Focal loss was suggested (Pacha 2018) but RetinaNet performed worst on small objects in the baseline paper.
- Pacioni's 67-class arm applied no mitigation.

### b) Does cropping to measures help? What is lost at boundaries?

**Evidence for cropping or tiling.** Full pages at native resolution do not fit in detector memory: DWD used random 960x960 crops, TISMIR used 1000x1000, Yang used 1216x1216 downsized to 640, Pacha used per-staff crops. All train on crops; none trains on whole pages in one pass. Pacha's per-staff crops reach 80% mAP (71 classes) but this is not comparable with full-page numbers (different dataset version and metric). Tuggener (TISMIR) explicitly found crop-trained models lacked global awareness and needed a full-page fine-tune. Tuggener (ISMIR 2018) argues full-page detection helps context-dependent classes such as staccato dots.

**Direct comparison of measure crops against full page or tiles:** I found none. The one measure-based system (img2Mxml) reports a measure-detector mAP@0.5 of 0.95 and per-category symbol mAP@0.5 of about 0.94 or higher, but never compares against a non-measure baseline and has no note-level metric.

**What is lost at boundaries (stated by the sources, not measured):**
- Objects that cross crop borders are dropped from ground truth (Pacha: intersection-over-area at least 0.8; six classes disappeared from the test set) or fragment at inference (Schenkerian paper had to filter tile-edge fragments of long symbols; RF-DETR on full-width strips handled phrase slurs and long symbols where YOLOv8L tiles underperformed: 67.75 vs 43.18 mAP50 for L>800).
- Slurs, ties, long beams, hairpins, ottava brackets and tuplet brackets are large or elongated; ties and slurs crossing a barline will be cut in a measure crop. DeepScoresV2 notes orthogonal boxes already work poorly for beams, ties and slurs.
- Clef, key and time context live at the start of a system; a measure crop does not see them. img2Mxml solved this by classifying measures by whether they start with a clef and carrying clef and accidental state left to right in assembly. Hajic found clefs critical because errors shift every following pitch.
- Scale: detectors are sensitive to interline spacing (8 to 12 px in TISMIR; 24 px used by Pacioni). A measure crop that is resized to a fixed size normalises scale automatically (img2Mxml resized and levelled every measure), but the measure width varies widely.
- Accidentals and ties belong to neighbouring measures' notes; pitch inheritance across barlines is only resolved in assembly.

### c) Symbol vocabulary and consistently hard symbols

**Realistic vocabulary:** DeepScores 123 classes; DeepScoresV2 135 (136 per the TISMIR paper); MUSCIMA++ v1 105, v2 163. Practical subsets in published work: 71 classes (Pacha, +6% mAP), 73 "essential" (Yang, mAP 85.7), 49 or 20 primitives (Yang: 94.2 mAP). Romao uses 21 pitch plus 8 duration plus 3 clef classes on synthetic data. A realistic target for a detector is roughly 70 to 135 symbol classes with an explicit "ignore" for the rare tail.

**Consistently hard (evidence):**

| Symbol | Evidence |
|---|---|
| Augmentation dots / staccato | Pacha 2018 mensural AP of 10 to 40% for dots; Faster R-CNN DeepScoresV2 dot 0.765 mAP, staccato 0.64 to 0.75; DWD 0.02 to 0.06; vanilla DETR 0.0 for both. oemer finds dots with a pixel-density heuristic rather than a learned detector. |
| Stems | DeepScoresV2 Faster R-CNN 0.004 mAP despite being the most common class. Thin, tall boxes; also fails in vanilla DETR (AP about 1). Better handled by segmentation (Hajic) or by line geometry. |
| Ledger lines | Good in DeepScoresV2 Faster R-CNN (0.656 mAP) and DWD MUSCIMA++ (AP@0.25 0.916) but in Pacioni's hand-drawn case they cause 56% of errors; overlap noteheads. DWD disabled ledger and staff detection because they share centres with noteheads. |
| Beams, slurs, ties, hairpins | Need oriented or segmentation-style output (DeepScoresV2 conclusion); DWD struggles with angled beams. Faster R-CNN does acceptably when full resolution is used (beam 0.82, slur 0.77, tie 0.70, hairpins 0.75 to 0.81). |
| Small accidentals | In DeepScoresV2 Faster R-CNN, 0.88 to 0.94 for sharp/flat/natural, so not generally hard on clean synthetic data. Rarer ones (double sharp 0.874, double flat 0 instances) vary. |
| Whole rest, rare rests, time-signature digits | restWhole 0.069 mAP in DeepScoresV2 (confused with half rest; shape near-identical); timeSig5 0.009. |
| Tuplets | tuplet3 0.765, tupletBracket 0.468, tuplet5 and above near zero from few examples. Hajic and Pecina state the difficulty is in assembly, not detection. |
| Clefs | Hajic: clefs most affected by imbalance and critical for pitch. MusiCorpus: cClef 0.48 to 0.88 mAP50. Romao delegates clef reading to an LLM for pitch network gains. |
| Grace notes | I found no per-class number. MUSCIMA++ has 348 grace notes of 23,352 notes (DWD paper). |
| Rare classes generally | AP near zero for rare classes in DWD; 48 of 163 MUSCIMA++ v2 classes never occur in the data; at or below about 20 samples training is not meaningful. |

### d) Stems, beams and flags into durations

- **Primitive detection plus assembly** is the dominant pattern: MUSCIMA++ ground truth (noteheads, stems, beams, flags, dots as primitives joined by edges), Hajic 2018, Yang 2024, Penarrubia 2023, DeepScoresV2 (stem, beam, flags with direction and count: flag8thUp, flag16thDown, etc.). Durations are then computed from the graph: notehead type (black, half, whole) plus stem plus the number of flags or beams plus dots.
- **Composite classes** exist: Capitan (note.quarter-up, note.beamedLeft1); in Pacha 2018 the Capitan results are similar across models, except the U-Net gave false positives (eighth notes labelled as quarter notes, since each class detector keys on the notehead); img2Mxml's "body" and "arm/beam" categories (assembly by vertical overlap rules); Romao's 8 duration classes (whole to 64th and dotted), tested only on synthetic monophonic PrIMuS.
- **Geometric counting**: oemer counts beams and flags near each note group and finds dots by pixel density.
- **Where it breaks:** Hajic's page-level pitch F fell to 0.59 mostly from wrong durations desynchronising voices. Box detectors miss stems (DeepScoresV2 Faster R-CNN 0.004). Yang's assembly gains from training on detector output, so noise in primitive detection is tolerated if the assembler sees it. Mean accuracy: Penarrubia F1 93.0 / 91.9 on ground truth; Yang Match+AUC 85.8 to 87.1 on detector output (163 classes). Pacioni sidestepped durations: only whole, half and quarter heads.
- Hu et al. 2026 (string quartets, 3-page late-breaking abstract) uses dynamic programming against the time signature to fix rhythm [abstract only] https://arxiv.org/abs/2610.24530; img2Mxml checks each measure's total duration against its meter [read]. Measure-level meter checking is thus an established, cheap repair.

### e) Reported mAP and end-to-end numbers

Detector metrics (not comparable across rows: different datasets, class sets, IoU thresholds):

| Source | Setting | Metric |
|---|---|---|
| Pacha DAS 2018 | MUSCIMA++ v1, 71 classes, staff-wise crops, Faster R-CNN | mAP 80.0, w-mAP 93.9 |
| Pacha 2018 (Applied Sci.) | DeepScores / MUSCIMA++, COCO metric | Faster R-CNN 19.6 / 3.9 mAP; U-Net 24.8 / 16.6 |
| Pacha and Calvo-Zaragoza 2018 | Mensural, 32 classes, camera | mAP 66, w-mAP 76 |
| Tuggener 2018 DWD | DeepScores, MUSCIMA++ | AP per class only; top classes about 0.8 to 0.98 AP@0.5 |
| DeepScoresV2 | Faster R-CNN HRNet, 135 classes | mAP 0.700, AP0.5 0.799 |
| TISMIR 2024 | S2A-Net, AP@0.25 | 87.6 synthetic; 36.0 real scans; 73.7 with ScoreAug and full-page finetune |
| Yang 2024 | MUSCIMA++ v2, YOLOv8l | 84.79 mAP (163 cls), 94.22 (20 cls) |
| Schenkerian 2026 | MUSCIMA++, YOLOv8L + RF-DETR | 87.13 mAP50 |
| Aalborg report | MUSCIMA++, vanilla DETR | AP 6.97 |
| Shatri 2024 | Mask R-CNN, DoReMi | mAP 59.70 |
| Romao 2026 | Synthetic PrIMuS subset, YOLOv11 pitch net | mAP50 0.995 |

End-to-end pitch or note-level:

| Source | Result | Caveat |
|---|---|---|
| Pacioni 2026 | **90.3%** type and pitch correct (hybrid), 87.6% (position-class YOLO), 476 notes | 20 test pages from one source, one seed, single institution, handwritten pencil on printed staves; whole, half, quarter notes only |
| Hajic 2018 | pitch F 0.81 per staff (0.88 ignoring clef errors); 0.59 page level | Handwritten MUSCIMA++; U-Net, not a box detector |
| Prionggo 2025 | pitch accuracy 0.87, F1 0.87; YOLOv12 recall 0.58 | Snippet only |
| Pacha and Calvo-Zaragoza 2018 | position accuracy over 98% | On ground-truth symbols, not combined with detection errors |
| TrOMR 2023 | symbol error 2.7% merged | Sequence model, own camera data |
| Yang 2024, Penarrubia 2023 | assembly numbers above | Not note-level and no pitch |
| Older printed systems cited by Hajic | 95 to 98.7% pitch | Not re-verified |

No detection-based pipeline reports note-level accuracy on warped phone photos of printed multi-staff scores, which is the planned use case. Every detection paper reports detection metrics, assembly metrics, or a small-scale pitch number on a narrow corpus.

---

## 3. Design implications for the planned system

These are inferences from the evidence above, not results from any single paper.

1. **Treat position classes as a bet, not a given.** The only controlled test (Pacioni 2026) shows the class-encoded detector within noise of geometry on accuracy but with worse recall and a sparse label space. Cheapest hedge: train the detector on **type only plus a coarse position hint** (on-line / in-space, as DeepScoresV2 does, or a position head that does not gate detection), and resolve exact position geometrically from fitted staff lines. Use the predicted position as a cross-check and flag disagreements for review.
2. **Staff-line fit is the real bottleneck for pitch.** Sub-pixel curve fits (shared parametric model plus robust loss) reached 0.19 line thicknesses of median error. A detector box is not a head centre (the stem biases it by more than a step), so localise the head inside the box, or detect noteheads separately from stems.
3. **Do not remove staff lines before the detector if it must infer positions.** Staff removal had minimal effect on detection mAP (Pacha 2018), but a position-aware detector needs line context. If using geometry, staff lines are needed only after detection.
4. **Normalise scale to staff-space units.** Detector accuracy drops outside 8 to 12 px interline (TISMIR); Pacioni used 24 px. Estimate interline per staff from the page, resize crops so it is constant, then crop. This favours staff-level or measure-level crops after normalisation, which is also what img2Mxml does.
5. **Measure crops are plausible but unproven against alternatives.** Pad crops and keep overlap so ties, slurs and beams are not cut; detect these cross-boundary classes on system-width strips (the RF-DETR strip design in the Schenkerian paper is the only published example) or with explicit open-left/open-right classes. Propagate clef, key and time signature from the system start in assembly, as img2Mxml does. Budget an experiment comparing measure crops against system strips, since no paper measured it.
6. **Do not rely on a box detector for stems and beams.** DeepScoresV2 Faster R-CNN misses stems (mAP 0.004); vanilla DETR is far worse for small objects (AP 7 on MUSCIMA++). Prefer: noteheads, flags and rests as detections, stems and beams from segmentation or line-geometry in the crop, then assemble. If DETR-family is wanted, RF-DETR for large or elongated symbols alongside a YOLO for small ones is the only configuration with published support, and it was tested on a small handwritten set.
7. **Vocabulary:** start with about 70 classes (primitives plus accidentals, clefs, time-signature digits, dynamics common set), not 135. Merge or drop classes under about 20 to 50 training samples (Pacha), and oversample or synthesise rare ones (Elezi). Evaluate on weighted mAP as well as mAP.
8. **Clefs and key signatures need their own attention.** They alter every later pitch (Hajic) and are among the least reliably detected primitives (0.48 to 0.88 mAP50 in MusiCorpus). Consider a dedicated classifier at system start, with a consistency check across staves.
9. **Ledger notes need a specific path.** They carry most errors even in the best system (73.3% pitch accuracy, 56% of errors). Count ledger strokes beside the head rather than extrapolating the staff grid, which fails on hand-drawn lines. Ledger lines were detected well in clean data (DeepScoresV2 0.656 mAP, MUSCIMA++ AP@0.25 0.916).
10. **Use measure-level validation to repair errors cheaply.** Sum durations per measure against the time signature (img2Mxml; Hu et al. DP) before writing MusicXML.
11. **Training data.** A model trained only on synthetic DeepScoresV2-style pages collapses on real scans (87.6% to 36.0% AP@0.25). Use the ScoreAug-style approach (synthetic scores over real blank scans, plus warps and perspective) and keep a real, camera-sourced validation set. Report note-level type-and-pitch accuracy, not only mAP; AP0.5 can mislead on thin objects.
12. **Gaps to run yourself:** (i) an ablation of class-encoded position versus geometry on warped printed phone photos with more than 476 notes and matched operating points; (ii) measure crops versus system strips; (iii) YOLO versus RF-DETR on stems, beams and slurs in your own data. The literature does not answer them.
