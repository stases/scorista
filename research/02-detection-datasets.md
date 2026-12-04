# 02 - Object-level datasets for music notation detection

Date of research: 2026-12-04. Scope: datasets with boxes, masks or notation graphs. Every URL below was opened (or, where stated, only seen as a search snippet; those are flagged "snippet only").

Legend for "verified": **[F]** = I inspected the data file itself; **[P]** = read in the paper or official page; **[S]** = search snippet only; **[U]** = could not verify.

## 0. Direct answer to the key question

**Yes. DeepScoresV2 already carries the staff position on every notehead, and it also splits noteheads into on-line and in-space classes.** I confirmed this on the data, not from the paper alone.

I downloaded the start of `ds2_dense.tar.gz` (Zenodo 4012193) and parsed the first 146 MB of `deepscores_train.json` (about 560,000 annotations, 863 images). What I found **[F]**:

- Category list: 136 ids in annotation set `deepscores` (the paper and Zenodo say 135; I counted 136 ids, 1..136, including `ottavaBracket`). Another 137-272 ids form the `muscima++` mapping.
- Classes `noteheadBlackOnLine`, `noteheadBlackInSpace`, `noteheadHalfOnLine`, `noteheadHalfInSpace`, `noteheadWholeOnLine`, `noteheadWholeInSpace`, `noteheadDoubleWholeOnLine`, `noteheadDoubleWholeInSpace`, each with a `...Small` variant (ids 25-40). Also `ledgerLine` (id 2) and `staff` (id 135) are separate boxes.
- Every notehead annotation has a `comments` field such as `instance:#00006d;duration:8;rel_position:2;`.
  - `rel_position` is an integer in half-staff-space steps. Even values are on a line, odd values are in a space (matches the OnLine/InSpace class split).
  - I regressed `rel_position` against the notehead box centre relative to the centre of the nearest `staff` box, in units of half a staff space, on 10,809 noteheads. Slope 0.996, intercept 0.04, median residual 0. So **`rel_position` = 0 is the middle (third) staff line, positive is up, one unit is one line/space step**. Ledger-line positions simply continue the integer scale (observed range about -40 to +31).
  - `duration` is present on noteheads (values 1, 2, 8, 16 seen, so it is a note-value denominator).
- The word `onset` does **not** occur anywhere in the 146 MB I parsed, and neither does `pitch`. The ICPR paper and the DoReMi paper both say DeepScoresV2 has "onset beat for all symbols", so onset may be in other files or the complete set. I could not check that (see Unverified).
- Image sizes in the dense train list: 1960x2772 for 1,027 of 1,362 images (the other images have other page sizes up to 2970x4201). File names look like `lg-94161796-aug-gonville--page-3.png`, i.e. LilyPond-rendered with font and augmentation tags **[F]**.
- Boxes: `a_bbox` [x0,y0,x1,y1] axis-aligned and `o_bbox` as 4 corner points (8 numbers). Both are present on every annotation I looked at **[F]**.

So the training target "symbol class x staff position" can be built from DeepScoresV2 with a few lines: class = notehead type (black/half/whole/double whole) + `rel_position` bucket. The staff index for a notehead is not stored directly as a field I could see (it is derivable from the `staff` boxes on the same page).

Caveats: it is clean synthetic rendering only. Clef, key and accidental context is not in the notehead record. Pitch must be computed by your own deterministic step, which is what your plan does anyway.

DoReMi (section 2.2) gives pitch rather than staff position and is a second source.

## 1. Comparison table

| Dataset | Year | Image type | Images | Annotations | Classes | Staff-position / pitch per notehead? | Format | License | Verified |
|---|---|---|---|---|---|---|---|---|---|
| **DeepScoresV2 dense** | 2020 | Synthetic render (LilyPond-style, augmented fonts) | 1,714 | subset of 151 M (count for dense not stated; ~560 k annotations in the first 863 train images) | 135 per paper, 136 ids counted | **Yes: `rel_position` on every notehead; OnLine/InSpace split classes; `duration`** | JSON (OBB format: `a_bbox`, `o_bbox`, `cat_id`), PNG semantic and instance segmentation | CC BY 4.0 | [F] annotations, [P] counts |
| **DeepScoresV2 complete** | 2020 | same | 255,385 | 151 M instances | 135 | Same schema claimed [P]; not inspected (80.9 GB) | same | CC BY 4.0 | [P] |
| DeepScores v1 | 2018 | Synthetic (LilyPond, 5 fonts, 400 dpi) | 300,000 | ~80-100 M | 123 | No staff position evidence found | PNG + XML | not stated on page [U] | [P] |
| **DoReMi** | 2021 | Synthetic (Dorico), binarised 300 dpi 2475x3504 | ~6,432 (only the copyright-free part is public) | ~911,771 | 94 | **Pitch**: `pitch_octave`, `midi_pitch_code`, `normalized_pitch_step`, `onset_beats`, `duration_beats`, `staff_id`; clefs have `clef_stave_position`. No explicit staff position [P] | MuNG-like XML (bbox, mask, in/out links), plus MusicXML, MEI, MIDI, Dorico | repo states none; arXiv paper CC BY 4.0 | [P] |
| MUSCIMA++ v2.1 | 2017/2019 | Handwritten, scanned (CVC-MUSCIMA pages, binarised) | 140 pages (50 writers) | 91,255 symbols; 82,247 relationships | 163 defined, 48 unused, 73 "essential" [P] (other papers say 105-115) | No (notehead classes only, no position) | MuNG XML (bbox, RLE mask, links), measure annotations in JSON/COCO | CC BY-NC-SA 4.0 | [P] |
| MUSCIMA++ measure annotations | 2019 | same 140 pages | 140 | 2,888 system measures, 4,616 stave measures, 883 staves, 484 systems, 94 grand staves (from Dvorak table) | measure/stave/system | n/a | JSON, COCO | CC BY-NC-SA 4.0 | [P] |
| AudioLabs v1 | 2019 | Real scans of printed scores (Wagner, Beethoven, Schubert, Carus) | 940 | 24,329 measure boxes | measures | n/a | CSV, JSON | not stated on the AudioLabs page [U]; OMR-Datasets lists "Mixed" | [P] |
| AudioLabs v2 | 2022-23 | same | 940 | 85,980 (24,186 system measures, 11,143 staves, 50,651 stave measures) | 3 | n/a | CSV, JSON, COCO | "Mixed" | [P] |
| Dvorak et al. layout set (AudioLabs v2 + MUSCIMA++ + OSLiC + MZKBlank) | 2024-25 | scans + synthetic + blank negatives | 7,013 | 99,102 system measures, 275,548 stave measures, 67,064 staves, 23,851 systems, 23,428 grand staves | 5 | n/a | YOLO-style data in repo | repo MIT; source licenses not stated | [P] |
| MusiCorpus | 2026 (arXiv, under review) | Real historical scans, mostly handwritten | 1,309 pages | COCO boxes with SMuFL class names; MuNG + masks for the 100 OmniOMR pages; layout boxes | not stated | No evidence of staff position | COCO, MuNG, MusicXML | CC BY-NC-SA 4.0 | [P] |
| Roboflow Universe sets | 2023-25 | mixed, small | 28 to 4,923 | various | 5 to 87 | A few encode position/pitch in the class (see 2.12) | YOLO, COCO | mostly CC BY 4.0 | [S] only |
| CVC-MUSCIMA | 2011 | Handwritten scans | 1,000 | staff-removal ground truth | n/a | n/a | images | CC BY-NC-SA 4.0 | [P] via OMR-Datasets |
| HOMUS, Rebelo, Capitan, Fornes, Choi | various | isolated symbols (classification, no page context) | 15,200 / ~15,000 / 10,230 / 4,100 / 2,955 | symbol crops | 32 / n/s / 30 / n/s / n/s | n/a | images, text | HOMUS unknown; Rebelo CC BY-SA 4.0; Capitan "free for research" | [P] via OMR-Datasets |

## 2. Notes per dataset

### 2.1 DeepScoresV2
- Paper: Tuggener et al., ICPR 2020 (published 2021), DOI 10.1109/ICPR48806.2021.9412290. I could not open the PDF (host unreachable); facts come from Zenodo and from search-engine summaries of the paper. https://zenodo.org/records/4012193 and https://core.ac.uk/works/68711888
- Zenodo: version 2.0, 2020-09-02. `ds2_complete.tar.gz` 80.9 GB, `ds2_dense.tar.gz` 741.8 MB. CC BY 4.0. Ground truth: non-oriented boxes, oriented boxes, semantic segmentation, instance segmentation. The Zenodo "dense" description: 1,714 "most diverse and interesting" images.
- Annotation format is the OBB format with the Python helper https://github.com/yvan674/obb_anns (JSON with `info`, `annotation_sets`, `categories`, `images`, `annotations`; each annotation has `a_bbox`, `o_bbox`, `cat_id` list per annotation set, `area`, `img_id`, `comments`). `cat_id` is a 2-element list: DeepScores id, then the MUSCIMA++-compatible id. **[F]** for the actual data; the repo page itself does not describe the attributes.
- The three annotation fields I saw in `comments`: `instance:#hex` (all), `duration:N` and `rel_position:N` (noteheads). Beams, stems, slurs, accidentals, clefs and staves carry only `instance`.
- The paper states "onset beat for all symbols and line position for noteheads" (also quoted in the DoReMi paper, https://arxiv.org/pdf/2107.07786). The data I parsed has no `onset` string. Treat the onset claim as unverified.
- Image types: synthetic only. Known issues: heavy class imbalance (noteheads and stems dominate); tiny objects on large pages; domain gap to scans/photos (no degradation in the dense set that I could see beyond font/size variation, unverified); Pacha 2018 found off-the-shelf detectors very weak on the original DeepScores.
- Training results reported:
  - Pacha et al. 2018 (original DeepScores, 100 categories, 87,703 symbols used): Faster R-CNN mAP 19.6 / w-mAP 14.4, RetinaNet 9.8 / 1.9, U-Net 24.8 / 23.3 under COCO-style IoU 0.5:0.95. These are old, with a different split (https://repositum.tuwien.at/bitstream/20.500.12708/20052/1/Pacha-2018-Applied%20Sciences-vor.pdf, Table 2). Pacha notes that noteheads, the most frequent class, are hard for Faster R-CNN and RetinaNet because they are small.
  - DeepScoresV2 baselines in the paper: Faster R-CNN and Deep Watershed Detector. Numbers not read **[U]**.
  - 2025 YOLOv12 + rule-based pitch inference on DeepScoresV2-Dense: pitch accuracy 0.87 and F1 0.87. Abstract only, I could not read the method (https://jurnal.unmer.ac.id/index.php/jtmi/article/view/16291, returned through search snippet, page itself 403). **[S]**
  - A 2023 HAL preprint "Full-page music symbols recognition: state-of-the-art deep models comparison" reports mAP and w-mAP on DeepScoresV2 and MUSCIMA++ (https://hal-cnrs.archives-ouvertes.fr/LETG/hal-04268139v2). The site blocked my fetch, so the models and numbers are **[U]**.
  - Shatri and Fazekas 2024 used Mask R-CNN on DoReMi and MUSCIMA++, not on DeepScoresV2.

### 2.2 DoReMi
- Source: Shatri and Fazekas, WoRMS 2021, arXiv 2107.07786 (CC BY 4.0) and https://github.com/steinbergmedia/DoReMi/. Images are binarised 300 dpi PNG, 2475x3504. Mostly one system per page, up to 6 staves.
- 6,432 images, 911,771 symbols, 94 classes. Public release only has the copyright-free subset (about 600 files withheld). Repo page states no license; the repo page's Releases section looked empty in my fetch, with the copyright-free subset said to be in release v1.0 **[U]** (I did not confirm the release exists).
- Annotation: MuNG-like XML (Top/Left/Width/Height, mask, inlinks/outlinks), plus MusicXML, MEI, MIDI, Dorico files.
- Notehead attributes: `duration_beats`, `onset_beats`, `pitch_octave`, `midi_pitch_code`, `normalized_pitch_step`, `staff_id`, a Dorico event id. Clefs: `clef_type`, `clef_hotspot`, `clef_required_stave_lines`, `clef_stave_position`. Staff lines are annotated as objects (`kStaffLine`, 160,426 instances).
- Notehead classes are `noteheadBlack` (247,741), `noteheadHalf` (8,648), `noteheadWhole` (1,502) etc., **not split by line/space**.
- No explicit staff position, but pitch, clef and staff-line boxes are all present, so staff position can be derived by computing the line/space index from staff-line boxes, or from pitch and clef hotspot. Whether `normalized_pitch_step` is sounding pitch (affected by key/accidentals) or notated step is not stated in what I read **[U]**.
- Results: Faster R-CNN, 71 classes, mAP 57.5-64.9 depending on backbone/pretraining (paper Table II); Shatri 2024 Mask R-CNN (https://arxiv.org/abs/2408.15002): detection mAP50 up to 80.99% (ResNet50, 94 classes), instance segmentation mAP50 up to 59.70%. The 2024 paper itself notes inconsistent image counts across sections (1,348/1,384/1,685), so numbers are loose.
- Known issues: rasterisation shifts boxes (especially staff lines); source music is a software test set with unusual notation; heavy imbalance; one-system pages only, so unlike real pages.

### 2.3 MUSCIMA++ (v1.0, v2.0, v2.1) and MuNG
- https://github.com/OMR-Research/muscima-pp and https://ufal.mff.cuni.cz/muscima. 140 images of CVC-MUSCIMA (20 pages x 7 annotators over 50 writers), 91,255 symbols, 23,352 notes (21,356 full noteheads, 1,648 empty, 348 grace notes). License CC BY-NC-SA 4.0. Latest release v2.1 (v2.0 format change 2019-06-07 renamed classes to SMuFL names; upgrade scripts exist).
- MuNG: each node has Id, ClassName, Top, Left, Width, Height, RLE mask, Inlinks, Outlinks. Edges encode attachment (stem to notehead, sharp to key signature). Allowed edges in a `.deprules` file.
- Class count varies by source: 163 defined in v2.0 with 48 never occurring and 73 "essential" (arXiv 2409.00316), 107 (Pacha 2018), 110 (DoReMi table). Use the v2.0 class file.
- Staff lines: the CVC-MUSCIMA staff-removed images are what detectors train on, and the pages are on 2 types of paper. For your use, MUSCIMA++ gives you handwritten stretch-goal data but no staff position per notehead (staff lines are in the annotation as objects, so derivable).
- Images are not shipped with MUSCIMA++; fetch CVC-MUSCIMA separately (the CVC site failed TLS verification for me, so I relied on the OMR-Datasets summary: 1,000 binary images, 20 pages x 50 writers, staff-removal GT, CC BY-NC-SA 4.0).
- YOLO results: Zhang et al. YOLOv4+CBAM 91.8% on 20 primitive classes (quoted in arXiv 2409.00316). "Toward a More Complete OMR Solution" (https://arxiv.org/abs/2409.00316, authors not captured): YOLOv8-large on v2.0 gets mAP 84.79 / weighted 92.67 (163 classes), 85.67 / 89.96 (73 classes), 94.22 / 95.72 (20 primitive classes); training used random 1216x1216 crops resized to 640x640 from ~3500x2000 binarised, staff-removed pages.
- Pacha 2018 baseline: Faster R-CNN mAP 3.9 / w-mAP 7.9 on MUSCIMA++ (strict COCO metric, small training split, 107 categories). Earlier Pacha DAS 2018 reports ~80% mAP (VOC metric, snippets).
- A DETR master's thesis exists (Aalborg, 2021, https://projekter.aau.dk/projekter/files/414945223/mi1014f21_thesis.pdf) doing detection plus MuNG edges on MUSCIMA++. I did not extract its numbers **[U]**.

### 2.4 Measure / system / staff datasets
- **AudioLabs v1**: https://www.audiolabs-erlangen.de/resources/MIR/2019-ISMIR-LBD-Measures (248 MB zip, Zalkow et al., ISMIR LBD 2019). The page does not give counts or licence. The counts (940 images, 24,329 boxes) come from the OMR-Datasets list.
- **AudioLabs v2**: https://github.com/apacha/OMR-Datasets (README table): 940 images, 85,980 boxes, formats CSV/JSON/COCO. Annotations extended with a neural network on top of v1; systems and grand staves added by hand for the Dvorak set. The OMR-Datasets repo says the AudioLabs v1 box count is measures only; the later workshop paper said v1 had only system measures (https://arxiv.org/pdf/2212.00378, via snippet).
- **MUSCIMA++ measure annotations**: same repo, JSON/COCO.
- **Dvorak, Hajic jr., Mayer (WoRMS 2024), "Staff Layout Analysis Using the YOLO Platform"** (arXiv 2411.15741 proceedings): https://github.com/v-dvorak/omr-layout-analysis. 7,013 images, 5 classes, pretrained YOLOv8 (~50 MB), dataset about 2.5 GB in branch `datasets-release`, repo MIT. Claims in the paper summary (via snippet): similar or better than Pacha's MeasureDetector in- and out-of-domain, >20x faster. The mAP numbers are not on the repo page and I did not read the paper PDF **[U]**.
- **OpenScore Lieder (OSLiC)**: https://github.com/OpenScore/Lieder, CC0 MuseScore sources; annotations of 4,927 images in the Dvorak set were generated from MuseScore files.
- **MZKBlank**: 1,006 non-music pages from the Moravian library used as negatives.
- arXiv 2505.12863 (2025, cross-modal translation of score images, audio and symbolic music) reportedly fine-tunes two YOLOv8-medium models (systems, staff regions) on 1,254 labelled samples. This came only from a search snippet; its abstract page does not mention it, so **[S]**.

### 2.5 OMR-Datasets (Alexander Pacha)
https://github.com/apacha/OMR-Datasets lists 33 datasets (HOMUS, Universal Music Symbol Collection, CVC-MUSCIMA, MUSCIMA++, Mashcima, DeepScores v1/v2, DoReMi, PrIMuS, Baro Single Stave, MSMD, Sheet MIDI Retrieval, AudioLabs v1/v2, OpenScore Lieder/String Quartets, MuseScore, Capitan, SEILS, Rebelo, Fornes, Choi accidentals, Audiveris, Printed Music Symbols, Music Score Classification, OpenOMR, Gamera MusicStaves, Early Typographic Prints, Silva, IMSLP, Byrd, MScoreLib). It is a catalogue plus the `omrdatasettools` downloader, not a dataset. Of these, only DeepScores, DoReMi, MUSCIMA++, AudioLabs, Audiveris (~800 annotations, four synthetic sheets, license inconsistent: AGPL-3.0 vs CC BY-NC-SA on the page) and Capitan/Baro (symbol-level) have object-level annotations. The rest are classification, end-to-end or retrieval sets.

### 2.6 HOMUS, Rebelo, Capitan, Fornes, Choi
All are isolated-symbol classification sets (HOMUS: ~15,200 online-stroke symbols; Rebelo: ~15,000; Capitan: 10,230 mensural symbols over 30 classes; Fornes 4,100; Choi accidentals 2,955 in context). They have no page context, no staff positions, and are of no use for a page-level detector, except as extra symbol crops. Info from the OMR-Datasets table, not from the original sites.

### 2.7 Newer end-to-end sets (not object-level; listed so nobody re-checks)
- OLiMPiC (Mayer et al., arXiv 2403.13763): 17,945 synthetic systems from OpenScore Lieder plus scanned dev/test (1,438 and 1,493 systems), Linearized MusicXML. Sequence labels only.
- OSSQ-OMR (arXiv 2608.10978, Aug 2026): string-quartet system/staff images with LMXE/**kern/ABC labels. Counts conflict between the abstract page (24,544 systems, 98,172 staves) and a search snippet (13,240 synthetic + 11,304 scanned systems). No boxes. CC BY 4.0 shown for the article only.
- VisionScores (arXiv 2506.23030): 24.8k 128x512 system crops, no boxes.
- Sheet Music Benchmark (arXiv 2506.10488): 685 pages, staff-level end-to-end annotations [S].
- Camera-PrIMuS / PrIMuS: monophonic incipits, no boxes.

### 2.8 Newer detection-relevant sets and papers (2023-2026)
- **MusiCorpus** (Torras et al., arXiv 2605.18436, May 2026, under review): 1,309 pages (1,209 Dolores, 100 OmniOMR), mostly handwritten historical Catalan/Czech scans, MSCOCO boxes with SMuFL class names, layout boxes for systems/staves/grand staves/measures, MuNG and masks only for the OmniOMR 100 pages. License CC BY-NC-SA 4.0. Download: http://hdl.handle.net/20.500.12800/1-6147 (LINDAT). Baseline: YOLOv12 on 640x640 patches, per-class mAP50 from about 0.48 (cClef, Dolores) to 0.99 (noteheadBlack, OmniOMR). The paper does not say staff positions are annotated. I did not read the sections on object counts. Useful for the handwritten/historical stretch goal.
- **Authentic-MuNG** (Hajic's group, ICDAR 2026, arXiv 2606.09479): 159 piano systems with MuNG for 59; says nothing about public release **[U]**. Smashcima is a generator for synthetic manuscripts (not a dataset).
- **Pacioni and Fernandez de Vega, AI-LEAP 2026** (CEUR Vol-4305): own corpus of 135 photos/scans of pencil four-part harmony, 4,803 boxes, each note carries type and step (half-spacings from the bottom printed line). Not released as far as I can see **[U]**. Important evidence, see section 3.
- **Romao et al., REIC 2026**: YOLOv8 / YOLOv11 pitch network with 21 classes and an 8-class duration network, trained on 137 PrIMuS scores (digital monophonic); YOLOv11 mAP50 0.995 only when the clef is excluded and handled by Gemini; with clef classes included mAP50 0.78. Dataset release not stated **[U]**.
- **SUSN** (Applied Sciences 13(23), 2023, YOLOv5, labels tied to staff spatial position): MDPI and ResearchGate returned 403, so I only have the search-engine summary: they argue labels must encode the position relationships. Size and availability **[U]**.
- **Staff-aware YOLOX-S + FCOS detector**, and a "YOLOv8 pitch and duration detector across digitally written monophonic scores" (Observatorio, 2024): snippet only; no data release found.

### 2.9 Roboflow Universe sets (all pages returned 403 to my fetch; only search snippets)
- "Sheet Music 2" (sheet-music-quarter-notes): 5 classes (`quarter note -- between lines`, `quarter note -- in line`, `staff`, `treble cleff`, one more), 28 images, CC BY 4.0. https://universe.roboflow.com/sheet-music-quarter-notes/sheet-music-2-does-this-get-more-credits
- "Music Note Classification" (roshans-gaycu): 87 classes with codes like `a1-1`, `g2-3-8`, `rest-4` (pitch letter + duration suffix, my interpretation), 72 images.
- "Sheet Music Player" (roboflow-emily): 4,923 images, "Music Note Detection", classes unknown.
- "music_sheet_v2" (musicsheet): 2,092 images in v4; "MusicSheet Image Dataset" (geret); "SheetMusic" (mmedia, YOLOv8 model); "music2" (31 images, duration/ornament classes).
- Quality is unknown and there are no published papers. Do not use as ground truth.

### 2.10 Hugging Face / Zenodo / Kaggle
- Hugging Face hits are end-to-end or synthetic page sets: `zzsi/openscore` (rendered OpenScore pages with per-page MusicXML), `abhid1234/omr-synth` (30,000 synthetic pages, viewer disabled), `Dddixyy/music-ocr-vectors`. None showed boxes. GrandStaff datasets are on the Hub per a paper's data statement (snippet). I did not open these pages.
- I did not search Kaggle.

## 3. Evidence on the architecture choice (class = symbol x position)

The only direct experiment I found is Pacioni and Fernandez de Vega, CEUR AI-LEAP 2026 (https://ceur-ws.org/Vol-4305/1_paper.pdf), on handwritten photos, tiny data: 95 train images, 476 test notes, same YOLO26 backbone:

| | type-only detector (6 classes) + geometric pitch | 67 classes (type x step) |
|---|---|---|
| heads found | 98.9% | 93.3% |
| correct type and pitch | 90.3% | 87.6% |
| inside staff | 95.1% pitch | 92.0% |
| ledger-line notes | 73.3% | 73.3% |

The authors call the 2.7-point gap not significant (small sample, different operating points), but note that 13 of the 67 combined classes had fewer than 10 training examples and that missed detections cluster in whole chord columns for the combined-class model. Their earlier two-detector variant (symbol detector plus pitch detector) failed on matching the two outputs. This is one small study, so treat it as a caution, not a result: combined classes dilute the data per class, especially for far-ledger positions.

Reading of DeepScoresV2's `rel_position` distribution (partial data, first 863 train images): positions between -10 and +10 hold the bulk; counts fall off quickly beyond about +-14 (e.g. 38 at +16, 1-2 at +22 or more). Most classes at the far ends would have very few examples, even in the 560 k-annotation sample, so a "position bucket" scheme with a clamped range or a "far ledger" bucket (as a separate head or post-step ledger-line counting) is worth planning.

## 4. Recommendation

1. **Primary training set: DeepScoresV2 dense** (741.8 MB, CC BY 4.0) for the detection of symbol type plus position. It is the only open set with per-notehead staff position (`rel_position`), the OnLine/InSpace split, ledger lines and staff boxes as separate objects, and COCO-like JSON with oriented boxes. Build the class set yourself as e.g. `notehead{Black,Half,Whole}` x `rel_position` clamped to about [-12, +12] (with a catch-all far-ledger bucket), and keep accidentals, clefs, rests, stems, beams and flags as ordinary classes. Use the same `rel_position` as a regression or auxiliary target if you try a head that predicts position separately from type.
2. **Do not train on DeepScoresV2 alone.** It is clean synthetic render; your target includes scans and phone photos. Use it for pre-training, then fine-tune on real or heavily augmented data. This does not remove the need for a synthetic generator if you want scan/photo degradation, but you can reuse DeepScoresV2 pages as the base and apply your own augmentation (blur, perspective, lighting, JPEG) instead of building a renderer. You will still want a renderer later for key signatures, rare clefs, and measure-level crops matched to your pipeline; neither DeepScoresV2 nor DoReMi was designed for measure crops, so you will have to crop pages by their staff and barline boxes.
3. **DoReMi** as a second printed source, mainly for pitch and clef ground truth to check your deterministic pitch step, and for more varied engraving. Check the license (none stated) before commercial use. Position needs derivation.
4. **Layout stage (system/staff/measure)**: use the Dvorak et al. layout set and YOLOv8 model (MIT repo, 5 classes, 7,013 images) as the starting point; AudioLabs v2 gives real scans of printed scores. Licenses of the AudioLabs and MUSCIMA++ parts are non-commercial or unclear; verify before shipping a product.
5. **Handwritten stretch goal**: MUSCIMA++ v2.1 (YOLOv8 mAP 84.8 on 163 classes, 94 on 20 primitives) and MusiCorpus. Both are NC-SA.
6. Plan for the license: DeepScoresV2 CC BY 4.0 is the only large permissive set. MUSCIMA++, MusiCorpus, CVC-MUSCIMA are CC BY-NC-SA; DoReMi, DeepScores v1 and several others state no license.
7. Verify DeepScoresV2 more before committing: download the complete set's annotation file (or the dense test json), confirm `rel_position` semantics across all pages (I only checked ~10,800 noteheads with the nearest-staff rule), check for clef changes mid-staff and for 8va/ottava effects on `rel_position` (it is a purely graphical position, so ottava does not matter, but my sample may not cover it), and look at class balance on the full file.

## 5. Unverified / could not open

- DeepScoresV2 paper PDF (host unreachable); DeepScoresV2 baseline mAP numbers; whether `onset` exists anywhere in the data (none in my 146 MB sample); whether the complete set has the same fields as the dense set; the full class frequency table; the exact number of categories (135 vs the 136 ids I counted).
- The partial download is a truncated 32 MB prefix of the dense tar; I deleted it. Stats above come from the first ~65% of the training annotations (863 of about 1,362 images listed), not the test json.
- DoReMi release availability and license; meaning of `normalized_pitch_step`.
- Roboflow pages (403), MDPI SUSN pages (403), ResearchGate (403), HAL full-page comparison paper (bot protection), Pacha's MeasureDetector repo (404), CVC-MUSCIMA site (TLS error), AudioLabs licenses and counts beyond the OMR-Datasets README.
- 2025-2026 mAP numbers from the YOLOv12 pitch paper and the Dvorak paper (abstract/snippet level only).
- Whether Pacioni's, Romao's, SUSN's or Authentic-MuNG data are public: not stated or not found.
- I did not search Kaggle and made a single Hugging Face search. A dataset with per-notehead staff position other than DeepScoresV2 may exist; I did not find one.
