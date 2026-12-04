# 06 - Layout model: risks and experiment plan

Date: 2026-12-04. Task: the sceptic and the planner. No job was run and no page image was opened for this report.

## Conclusion

1. The main risk is not the network. It is that two numbers the layout stage must deliver (staff-line height to under 1 px, and the exact count of staves and bars) are not what box detectors or their usual metric (mAP) measure.
2. Expect a detector trained on generated pages to find 92 to 96% of layout objects on real scans at a loose overlap test, and to place them too loosely for the reader. That is what the one published render-to-scan test shows.
3. 7 px per staff space is not too low for a layout detector (the published one saw about 3 px). It is too low to tell a barline from a stem by thickness. That must come from extent and from agreement across staves.
4. Cost does not separate the candidates: 3 to 40 GPU-hours to train, under 1 s per page on a Mac CPU for the small and medium ones.
5. First experiment: score what exists on the 70 validation pages against counts taken from their MusicXML, at three input scales. No training, no labelling, 0.2 GPU-hours, 3 agent-hours.

Terms, once. A staff is five parallel lines. A staff space is the distance between two adjacent lines; it is the unit of size (7 px on the test scans). A system is the group of staves played together, one row of the score. A barline is a thin vertical line that ends a bar. A stem is the thin vertical line attached to a note. A brace or bracket is a vertical mark at the left edge that groups staves. A cell is one staff in one bar.

## The risks in one table

| Risk | Evidence | Shows first as | Cheapest test |
|---|---|---|---|
| Boxes found but too loose | Published detector, trained on renders, tested on scans: staff boxes mAP50 0.939, mAP50-95 0.584 | Pitch off by one step at the ends of a staff | Experiment 5 |
| A missed or extra staff shifts every row | No source; arithmetic: 99% staff recall gives 85% fully right pages at 16 staves | Whole system assigned to wrong instruments | Experiment 1 |
| Barline against stem at 1 px | Arithmetic from engraving widths, section 2 | Extra narrow bars in one staff | Experiment 2 |
| Real pages unlike AudioLabs | Measured here: at most 5 staves per system, mostly piano, no ensemble layout | Systems split or merged on ensemble pages | Experiment 1 |
| Validation is two editions | 70 pages = 2 works (26 + 44 pages) | Good validation number, poor sealed test | Experiment 4 (cross-work) |

Tags used below: **[measured here]** = measured in this project; **[opened]** = a source I opened for this report; **[via report]** = quoted from another project report whose author opened it; **[judgement]** = my reasoning, no evidence.

## 1. From generated pages to real scans

### What the sources report

| Task | Trained on, tested on | Result | Tag |
|---|---|---|---|
| Music layout (YOLOv8m, 640 px) | 4,927 renders + 140 handwritten pages, tested on 940 real scans | all classes mAP50 0.943, mAP50-95 0.722; staff measures 0.921 / 0.535 | [opened] |
| Same, other direction | real scans + handwritten, tested on renders of songs | staff measures 0.580 / 0.249; staves 0.829 / 0.334; systems 0.978 / 0.949 | [opened] |
| Same, in domain | random 90/10 split | all 0.991 / 0.954 | [opened] |
| Music symbols (not layout) | clean renders, tested on 12 real pages | AP 87.6 on renders, 36.0 on scans; 56.5 with real paper, blur, rotation; 73.7 with full-page training | [opened] |
| Document layout | one corpus to another (PubLayNet to DocLayNet) | 93 in domain, 30 across | [opened] |
| Document layout | 300k synthetic pages, then full real fine-tuning | +1.2 to +2.6 mAP over no pretraining | [opened] |
| Scene text detection | synthetic only, tested on real (ICDAR 2015) | F1 58.0 to 67.8, against 81.4 with real training | [opened] |
| Scene text detection | synthetic, then real fine-tuning (MLT 2017) | 74.1, against 70.1 real only | [opened] |
| Table structure | one corpus to another (ICDAR 2013) | exact match 64.7%; 75.3% after the label conventions were aligned | [opened] |

Links are in the appendix. All numbers are self-reported.

### What I read from this

- The gap has two parts. Finding objects transfers well (0.92 to 0.96 at overlap 0.5). Placing them tightly does not (0.53 to 0.86 at the strict average). [opened; the split into two parts is my reading]
- The brief says staves transfer well. That holds only at the loose test. Held-out staff boxes fall from 0.888 to 0.584 and 0.334 at the strict average. [opened]
- Part of the strict-test gap is label convention, not vision. The table study gained 10 points by aligning conventions alone. AudioLabs system-measure boxes sit about 4 px inside the outer staff lines [measured here]; our generator's boxes are exact. Mixed without harmonising, they teach two answers.
- Synthetic pretraining adds little once real data is plentiful (+1 to +3). Its value is in the low-data case, which is ours. No opened source measures that case for music layout. [judgement]
- The published detector was trained at 640 px [opened: its released training arguments]. On a thin staff box of about 12 px, a 1 px error already costs overlap 0.85. Its strict numbers are partly a resolution limit. [judgement]

### What drives the gap, in my expected order

| Page property | Why it matters | Narrowed cheaply by | Tag |
|---|---|---|---|
| Staff size relative to the page | One music-symbol detector fell steeply outside 8 to 12 px staff space | Rescale every page to one staff space before the model, in training and in use | [opened] for the drop; [judgement] for layout |
| Number of staves per system | AudioLabs has at most 5; quartets have 4 with joined barlines; orchestra 12 to 20 | Generated ensemble pages; this is the one thing the generator fully fixes | [measured here] + [judgement] |
| Engraving style | One renderer; old editions have heavier lines, other braces, tighter spacing | Verovio line-width and spacing options; a few real pages per style | [judgement] |
| Scan damage | +20 AP for symbols from paper, blur, rotation; a text model fell from 59.9% to 17.7% error with simple augmentation | Downscale, blur, JPEG, small rotation, real paper. The generator has none yet | [opened], [via report: research/04] |
| Label convention | 10 points in the table study | One written box convention; convert AudioLabs to it | [opened] |

The gap I expect for a model trained on generated pages plus AudioLabs, tested on the real quartet pages, before any correction: systems and staves found on nearly all pages; bar count per system right on 80 to 95% of systems; staff-line height not usable from boxes. The first two figures are a guess from the table above. Experiment 1 replaces the guess.

## 2. Resolution

### What 1024 px and 7 px mean

| Input scale | Staff space | Staff height | Thin barline | Megapixels |
|---|---|---|---|---|
| 640 px long side (as the published detector was trained) | 3.1 px | 12 px | 0.5 px | 0.29 |
| 1280 px long side (shrinks these pages) | 6.2 px | 25 px | 0.9 px | 1.2 |
| Native, 1024 x 1440 | 7 px | 28 px | 1.05 px | 1.5 |
| Upscaled 2x | 14 px | 56 px | 2.1 px | 5.9 |
| Reader scale (20 px) | 20 px | 80 px | 3 px | 12 |

Barline width uses Verovio's default, 0.15 staff spaces; staff line 0.075; stem 0.10; thick barline and bracket 0.5 [opened: Verovio options, widths given in half staff spaces]. Real editions differ. I did not measure the scans.

Note: in Ultralytics, `imgsz=1280` sets the long side. These pages are 1440 px long. Training "at 1280" would shrink them by 11%. Native needs `imgsz=1440`.

### Per kind of model

| Model kind | Coarsest and finest grid | What 7 px means | Tag |
|---|---|---|---|
| YOLO26 box detector | strides 8, 16, 32; a stride-4 variant exists as a config with no pretrained weights | A staff is 3.5 grid cells high. Fine as an object. Box edges are good to a fraction of a cell, about 1 to 2 px = 0.15 to 0.3 staff spaces | [opened] for strides; [judgement] for edge precision |
| Segmentation at page resolution | per pixel | Staff lines and barlines are 1 px ridges. Thickness carries almost no signal; position does | [judgement] |
| Transformer detector | stride 16 to 32 features; RF-DETR runs at a fixed square 384 to 880 px | A fixed 704 px square gives 3.4 px per staff space. Needs a variant that takes 1440 px | [opened] for sizes |
| Classical projection | per pixel, sub-pixel by peak fit | Works at 7 px on renders (93% precision, 89% recall for bars) | [measured here, 16 rendered pages] |

Objects per page matter too. YOLO26's end-to-end head and the transformer detectors return at most 300 objects [opened]. A quartet page has about 175 if every cell is a box. An orchestral page with 20 staves and 8 bars per system passes 300 at two systems. Predicting staves and system-wide barlines, then intersecting them, needs N + M objects, not N x M. [judgement; the count is arithmetic]

### Barlines against stems after blur

A stem is about as long as a staff is high (3.5 against 4 staff spaces). At 7 px both are about 1 px wide: 1.05 px against 0.7 px. After a blur of 0.6 px (my assumption for a scan reduced to 1024 px), the peak darkness is about 62% for the barline and 44% for the stem. Ink variation is larger than that difference. [judgement; arithmetic on assumed blur]

So thickness cannot separate them at this scale. What can: a barline runs exactly from the top line to the bottom line, has no notehead at its end, and stands at the same x in every staff of the system. The last cue is the strongest and is free in ensemble scores. A model that sees one staff at a time gives it up.

### What accuracy the reader needs

| Quantity | Needed | Why | Can a box give it? |
|---|---|---|---|
| Staff-line height | about 0.15 staff spaces = 1 px | One pitch step is half a staff space; the decision edge is a quarter (1.75 px) | No. Overlap 0.93 on a 28 px staff is already a 1 px error per edge |
| Staff tilt | under 0.1 degree, or line positions per bar | 0.1 degree over 900 px moves a line by 1.6 px | No. A box has no tilt |
| Barline x | half a staff space = 3.5 px (the plan's target) | Assigns symbols to bars | Yes |
| Count of staves, systems, bars | exact | One miss shifts every row or column after it | Yes, but mAP does not test it |

All four rows are arithmetic and judgement. The consequence: the detector gives coarse boxes and counts; the five line positions come from a line fit inside each staff box (projection or a line heat map, with a sub-pixel peak). Any candidate without that step fails row one.

### Does upscaling help?

Upscaling adds no information. It can still help a box detector, because box-edge error is tied to the grid cell, and 2x input halves that error in staff spaces. It should not help a per-pixel method. It costs 4x compute. [judgement]

The stronger lever is to fix the staff space, not the page width. The music-symbol study saw a steep drop outside the trained 8 to 12 px [opened]. A user's 300 dpi scan has about 20 px. So: measure the staff space, rescale to one training value, then run the model. Whether that value is 7, 10 or 14 px is what Experiment 2 settles. Tiling is not needed: a page fits in one pass even at 2x, and tiles cut systems.

## 3. Failure modes specific to scores

"Gen" = more generated pages can fix it. "Real" = needs real labelled pages. "Rule" = a check outside the model. All fix columns are judgement.

| Failure | In the metrics | In the app | Fix |
|---|---|---|---|
| Stem read as barline | Bar count too high; extra bars in one staff only | A sliver of a bar inside a real bar | Gen with 7 px damage; Rule: same x in all staves |
| Systems merged or split | Systems per page wrong; staves per system 8 or 2 instead of 4 | One frame around two rows, or a row cut in half | Gen with varied spacing; Real for old-edition left edges |
| Hidden staff (a resting instrument left out of one system) | Layout metrics stay perfect; row-identity accuracy drops | Viola row labelled cello from one system on | Neither. It is a mapping problem; needs instrument names, clefs and a row-identity metric |
| Brace or bracket read as barline | Bar count +1 on every system; first bar under 2 staff spaces wide | A sliver at the left edge of each row | Gen; Rule: minimum bar width |
| First-bar clutter (clef, key and time signature) | Left-edge error large in column 0 only; double barline counted twice | First cell starts after the clef | Gen; needs one written convention for where bar 1 starts |
| Multi-bar rest (one drawn bar that stands for several) | Geometry right; bar count against MusicXML wrong | Bar numbers drift after it | Neither. Cell-to-bar mapping; rare in full scores |
| Lyrics and dynamics between staves | Staff boxes too tall; systems split in vocal music; text blocks missed | Text frame merged with a staff | Gen for music; Real for text fonts |
| Page with a different number of staves (movement start, title, indented first system) | Errors cluster on first pages of movements | First system frame includes the title | Gen if titles and indents are rendered; Real for title type |
| Two-page scan | Half the systems, each twice as wide | One row spans the gutter | A page splitter before layout; Gen by pasting pages |
| Skew and curvature | Staff-box overlap falls with angle; pitch errors at both ends of a staff | Lines drift off the drawn staff toward the edge | Gen for training; the output must be line positions, not a box |

Three things the validation set cannot show. It holds only eight movement starts (two works, four movements each) [measured here: manifest]. Every page is a single page 1024 px wide [measured here], so two-page scans never occur. Quartet scores rarely hide a staff [judgement]. Experiment 6 covers these with built pages.

## 4. Where real labels come from

### How many corrected pages

| Source | Setting | Finding | Tag |
|---|---|---|---|
| Few-shot music layout, 2023 | old manuscripts, 256 px patches from one page | 16 to 32 patches: staff layer F1 82.9 to 85.5, against 79.1 with all 10 pages | [opened] |
| Music layout with augmentation, 2022 | old manuscripts | 64 real pages with augmentation: mean F1 up to 71.6 | [via report: research/09] |
| Measure detector, 2021 | 47 full-score pages, fine-tuned | mAP50 0.95; tested on one piece | [via report: research/09] |
| Full-page music transcription | under 100 real pages, or 59 systems | error 88.0 to 41.3 | [via report: research/04] |
| General detectors, 100 datasets | 10 instances per class | YOLOv8: 20 to 24 mAP, against 55 to 57 with full data | [opened] |
| Few-shot detection benchmark | 1 to 30 shots | first-run numbers overestimate; 1-shot average 15 points below the first run | [opened] |

My estimate: 20 to 40 corrected pages of one edition adapt a model that was pretrained on generated ensemble pages. A page carries 8 to 20 staves and about 20 barlines per system, so one page is many examples. This is a guess. No opened source measures it for printed-score layout. The 10-instance result warns that a handful of pages will not do, and the few-shot benchmark warns to repeat each small draw. Experiment 4 measures the curve.

### Which pages to correct

1. On pages with MusicXML, the error is known without looking: the predicted counts of systems, staves and bars either match the file or not. Correct mismatching pages first.
2. On pages without MusicXML, use disagreement: detector against the classical script, and against the bar count of a cheap vision-language model (right on 94% of systems [measured here, 128 systems on renders]).
3. Add one page per movement start and per distinct look, chosen before seeing any model output.

One layout study saved about a third to a half of the labelled objects by choosing uncertain objects rather than random pages, with mixed results across datasets [opened]. Treat selection as a modest gain.

### How not to test on corrected pages

- Assign each page a role by work, before the first correction, in a file in the repository. A test fails if a training list touches an evaluation page or any sealed work.
- Pages picked because the model failed are biased. They may train. They may not be the evaluation set. Evaluation pages are whole works, every page.
- A label made by fixing model A's proposal favours model A. Evaluation labels start from a neutral proposer (the classical script), and edges snap to ink.
- With two validation works, cross-test: adapt on the 26-page work, test on the 44-page work, then swap. That is the only way to see whether adaptation carries to another edition.
- The five sealed works get no corrections, ever. On them, layout is judged by MusicXML counts and by the end-to-end number only.

## 5. Cost and budget

Base for scaling [measured here]: the reader run, YOLO26 small, batch 64 of 1280 x 400 px strips, 3.0 to 3.4 steps per second, 27 to 28 GB. That is about 100 megapixels per second and 0.85 GB per megapixel of batch. I scale by pixels and by published FLOPs. Scaling is an assumption; full pages load slower than strips.

| Candidate | Training, 20,000 pages x 30 passes | GPU memory | Mac CPU per page | Basis |
|---|---|---|---|---|
| Small: YOLO26 small, native 1440 px | about 3 GPU-hours | 20 GB at batch 16 | 0.2 s (0.03 s Core ML) | measured rate; Apple M4 table |
| Small, 2x upscaled | about 11 GPU-hours | 20 GB at batch 4 | 0.9 s (0.1 s Core ML) | same, x4 pixels |
| Medium: YOLO26 medium, or a U-Net segmenter, native | 6 to 10 GPU-hours | 30 to 40 GB at batch 16 | 0.5 to 0.7 s | FLOPs ratio 3.3 for medium; U-Net is my estimate |
| Medium, 2x upscaled | 25 to 40 GPU-hours | batch 4 | 2 to 3 s | same, x4 pixels |
| Large: transformer detector with a convolutional backbone, native | 40 to 60 GPU-hours | not known | 0.5 to 0.6 s if it exports | judgement: 2x per step, 2 to 3x more passes |

Sources [opened]: Apple M4, 640 px, 8 CPU threads: YOLO26 small 60 ms, medium 137 ms; Core ML half precision 7.9 and 14.3 ms. Server CPU: small 87 ms, medium 220 ms; small segmentation 118 ms. On a graphics card, a medium transformer detector takes 5.4 ms against 4.4 ms for YOLO26 medium. The published YOLOv8m layout detector took 0.83 s per page on a 2016 server CPU.

Reading: a 20-page score takes 4 to 20 s on the Mac for the small and medium candidates. Training any of them is under two GPU-days. Cost is not the deciding factor. The owner's Mac chip is not recorded, and export of transformer detectors to Core ML is unverified.

## 6. Experiment plan

Order: cheapest decisive first. GPU-hours on one RTX 6000 Ada (48 GB). Agent-hours are agent working time.

| # | Question | Data and metric | GPU-h / agent-h | Result that changes the plan |
|---|---|---|---|---|
| 1 | How wrong is what exists, on real pages, and does input scale matter? | 70 validation pages. Truth: counts of systems, staves per system, bars per system from each page's MusicXML. Run the published detector at 640, native and 2x, and the classical script | 0.2 / 3 | Staves and systems right on 99% of pages: the model only has to solve barlines. 2x beats native by over 3 points on bar count: fix staff space at 14 px everywhere |
| 2 | Is 7 px a floor that no data removes? | Train YOLO26 small on about 5,000 generated ensemble pages. Test on held-out renders reduced to 20, 14, 10, 7, 5 px staff space with blur, each also upscaled 2x. Metrics: bar count per system, barline x error and staff-line error in staff spaces | 4 / 6 | Errors at 7 px on renders above target: change the formulation, not the data. Upscaled equals native: stop considering upscaling |
| 3 | What does a real geometric label cost, and how far off is the generated-only model? | The owner corrects 10 pages of each validation work from neutral proposals; minutes per page are logged. Same metrics as 2, now on real pages | 0 / 4, plus 1 to 2 owner-hours | Model already inside targets: skip 4. Over 10 minutes per page: fix the app's editing before asking for more |
| 4 | How many corrected pages, and does adaptation carry across editions? | Fine-tune with 0, 5, 10, 20, all pages of one work; test on the other; swap. Three random draws per size. With and without AudioLabs | 8 / 6, plus 2 to 4 owner-hours | Gain within a work but not across: adaptation is per edition, so the app needs quick per-score tuning. AudioLabs hurts ensemble pages: drop it |
| 5 | End-to-end: what does predicted layout cost the reader? | (a) Held-out damaged renders: reader accuracy per reference notehead with true layout against predicted layout. (b) The test-role validation work: share of cells whose notehead staff positions equal those derived from MusicXML, with corrected layout against predicted layout. Swap one predicted part at a time (staves, line fit, barlines) | 1 / 8 | Loss under 1 point: layout is done; stop. Loss sits in the line fit: work on geometry, not the detector |
| 6 | Which failures can the validation set not see? | Built stress pages: skew 0 to 3 degrees, curvature, two-page spreads, 12 to 20 staves, hidden staves, title pages; real song scans for lyrics. Count accuracy per failure | 1 / 6 | A failure above 5%: add a pre-step (page split, deskew) rather than more training |

Total: about 15 GPU-hours, 33 agent-hours, 3 to 6 owner-hours. The owner-hours are a guess; Experiment 3 measures them.

Notes on the plan.

- Experiment 1 overlaps with the parallel measurement of the existing detector. If that report has these counts at three scales, take them and start at 2.
- Experiment 2 needs scan damage in the generator. Downscale, blur and JPEG are enough for it.
- Experiment 5(b) needs no assembler. It needs clefs, which the MusicXML holds.
- The validation set is small. About 245 systems (my estimate from 2 to 5 per page) cannot tell 98% from 96%: 240 of 245 right gives an interval of 95.3 to 99.1%. Report intervals, and count errors rather than percentages.

## 7. Where I reasoned without evidence

- The expected gap on quartet pages (section 1, last paragraph).
- The blur of the scans and all darkness figures in section 2.
- Box-edge precision of 1 to 2 px, and that 2x upscaling halves it in staff spaces.
- Every "Fix" entry in section 3.
- 20 to 40 pages for adaptation; minutes per corrected page.
- Training cost of the segmenter and the transformer detector; linear scaling of CPU time with pixels.

## 8. What I could not verify

- I opened no scan. Staff space, page size and work counts come from the data manifest.
- The resolution and staff space of the AudioLabs pages. If they differ much from 7 px, mixing them needs rescaling.
- Line widths in real old editions. Verovio's defaults stand in for them.
- Whether Verovio can leave out resting staves and draw multi-bar rests through our generator.
- Whether transformer detectors export to Core ML; which chip the owner's Mac has.
- The 2022 and 2021 low-data results in section 4 and the augmentation figures: quoted from project reports, not reopened.

One observation outside my task, from the Slurm log in the shared log folder (read only): the reader run on the `classes` label set (job 313037) reached mAP50 0.947 at epoch 3, then validation fell to 0.059, 0.007 and 0 at epochs 4 to 6 while its training loss kept falling. The `positions` run (313038) is healthy at 0.980. I did not touch either run. The layout runs should keep the best checkpoint and stop on a validation collapse.

## 9. Questions only the owner can answer

1. Will you correct layout on the validation pages (10 per work first, perhaps all 70)? May agents make the first pass by eye, with you spot-checking?
2. Of the two validation works, may both train after correction (cross-tested), or must one stay evaluation only?
3. Is 7 px the real use, or a quirk of this test set? If your own scans are 300 dpi, the design point moves to about 20 px.
4. Are two-page scans, hidden staves and orchestral pages in scope for the first layout model, or later?
5. How many pages are you willing to correct for a new score before the model must be right?
6. Which Mac, and is Core ML acceptable or must it be plain CPU?
7. Must the first layout model find text blocks, or can text wait?

## 10. First experiment

Experiment 1: the published detector at 640 px, native and 2x, plus the classical script, on the 70 validation pages, scored against system, staff and bar counts from the MusicXML. 0.2 GPU-hours, 3 agent-hours, no training, no labelling. It replaces the guessed gap with a number and says whether input scale is in play.

## Appendix A. Sources

Opened for this report:

- Staff layout analysis with YOLO, 2024 workshop proceedings, pp. 18-22: https://arxiv.org/pdf/2411.15741 (tables III to VI read from the PDF text). Released training arguments (`imgsz: 640`, 1,500 epochs, batch 16, mosaic on): https://github.com/v-dvorak/omr-layout-analysis/releases/tag/ola-v1.0
- Real-world music object recognition, 2024: https://transactions.ismir.net/articles/10.5334/tismir.157 (the abstract says 73.3, its table 73.7; test pages given as 12 and as 14)
- DocLayout-YOLO and DocSynth-300K: https://arxiv.org/html/2410.12628v1
- DocLayNet (cross-corpus table, learning curve flat near 80% of 80,863 pages, annotator agreement 82 to 83): https://ar5iv.labs.arxiv.org/html/2206.01062
- UnrealText (synthetic scene text): https://ar5iv.labs.arxiv.org/html/2003.10608
- Aligning benchmark datasets for table structure recognition: https://ar5iv.labs.arxiv.org/html/2303.00716
- Few-shot layout analysis of music score images, 2023: https://archives.ismir.net/ismir2023/paper/000011.pdf
- Roboflow100-VL (10-shot against full fine-tuning): https://arxiv.org/html/2505.20612 (first 100,000 characters read)
- Frustratingly simple few-shot object detection: https://ar5iv.labs.arxiv.org/html/2003.06957
- Object-level active learning for layout annotation: https://ar5iv.labs.arxiv.org/html/2010.01762
- YOLO26 model page (speeds, 300-object limit, stride-4 config without weights): https://docs.ultralytics.com/models/yolo26/ ; model config (strides 8 to 32, `reg_max: 1`): https://raw.githubusercontent.com/ultralytics/ultralytics/main/ultralytics/cfg/models/26/yolo26.yaml
- Core ML page with Apple M4 timings: https://docs.ultralytics.com/integrations/coreml/
- RF-DETR benchmark page (input sizes, T4 latencies): https://rfdetr.roboflow.com/latest/learn/benchmarks/
- Verovio options (line widths, spacing, `condense`): https://book.verovio.org/toolkit-reference/toolkit-options.html
- oemer README (a training-data bug made its model predict barlines at stem length): https://github.com/BreezeWhite/oemer

Project files used: `HANDOFF.md`, `PLAN.md`, `TODO.md`, `docs/cluster.md`, `docs/critiques/RESPONSE.md`, `docs/data-manifest.md`, `docs/ideas/README.md`, `docs/ideas/uncertainty-targeted-data.md`, `research/04`, `research/08`, `research/09`, `research/15`, and the reader runs' Slurm logs.

## Appendix B. Arithmetic

- Scales: page 1024 x 1440 px, staff space 7 px. Long side 640 gives 7 x 640 / 1440 = 3.1 px.
- Darkness of a line of width w after Gaussian blur sigma: erf(w / (2.83 sigma)). With sigma 0.6 px: barline 1.05 px gives 0.62, stem 0.7 px gives 0.44, staff line 0.53 px gives 0.34.
- Tilt: 900 px x tan(0.1 degree) = 1.6 px; at 1 degree, 15.7 px = 2.2 staff spaces.
- Pages fully right: 0.99^16 = 0.85; 0.999^16 = 0.98.
- Objects on a quartet page: 5 systems x (1 system + 4 staves + 6 system bars + 24 cells) = 175.
- Training rate: 64 x 1280 x 400 px = 32.8 megapixels per step x 3.0 to 3.4 steps per second = 98 to 111 megapixels per second. Native page 1.47 megapixels: up to 68 pages per second; I used 55. 600,000 page passes / 55 = 3 hours.
- Mac time: 640 x 640 = 0.41 megapixels; native page is 3.6 times that, 2x page 14.4 times. Small model: 60 ms x 3.6 = 0.22 s; x 14.4 = 0.86 s.
- Interval for 240 of 245: Wilson, 95%, gives 95.3 to 99.1%.
