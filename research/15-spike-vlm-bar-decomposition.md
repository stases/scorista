# 15 - Spike: can a cheap general VLM decompose a page into measures?

Date of experiment: 2026-12-04. Scripts: `spikes/vlm_bars/` (see its README). All numbers below come from runs made in this session; nothing is quoted from elsewhere.

## 0. Bottom line

1. **Full measure boxes from a whole page: not usable as the stage-1 source of coordinates.** On 16 pages (8 scores, clean + degraded), Claude Haiku 5.5 found 92% of system-spanning measures at IoU 0.5 but only 64% at IoU 0.75. Sonnet 5.5 was worse: 86% and 55%. Barline x is usually close (median error 2-3 px at 150 dpi), but the tail is long: 14-23% of edges are off by more than 10 px, and the vertical extent of boxes is off by a median of 11-14 px. On dense piano and single-staff pages, IoU-0.75 recall falls to 16-40%.
2. **The errors are not a fixable coordinate drift.** A separable scale-plus-offset fit (per axis, fitted on other pages) changed nothing: for example Haiku R@0.75 went from 0.64 to 0.60, and even a per-page oracle fit only reached 0.64. Scales were within 1% of 1.0. The model sees the page at native resolution (1240x1754, about 2.8k image tokens, no downscaling), so this is not a resize problem. The errors are local: the model sometimes lays down an evenly spaced grid of barlines instead of reading the real ones (section 7).
3. **The two cheap models are not stable run to run.** Same page, same prompt: per-system measure counts were identical in only 11-14 of 16 page pairs, and only 79-87% of boxes agreed with each other at IoU 0.75.
4. **System boxes only: good for count and order, mediocre for geometry.** Both models got the number of systems right on 62-64 of 64 page runs (one prompt variant had 2 misses), but only 68-84% of system boxes reached IoU 0.75. My classical script got 100% of systems at IoU 0.75 with mean IoU 0.97.
5. **Counting measures per system is the VLM's strongest skill.** Haiku with the full-page `measures` prompt had the right count on 120/128 systems (94%), Sonnet on 105/128 (82%). My classical script had 47/64 (73%). A right count does not mean right positions: in one Haiku run on the Joplin page, systems had the right count while the barlines were on a fixed grid.
6. **Best VLM set-up: classical system detection, then ask the VLM per system crop.** With system crops from the classical detector, Haiku returned the right measure count on 63/64 systems, found 100% of measures at IoU 0.5, put 92% of barline edges within 10 px, and cost about $0.002 per page. This is the one configuration where a cheap VLM adds something: it beat my quick classical barline finder on recall (1.00 vs 0.89) but not on precision of the positions (90th-percentile edge error 8.5 px vs 4.5 px).
7. **Titles and instrument names: reliable.** Both models read every printed title and staff label correctly on all 8 scores (including a German title with umlauts and `ß`). The one exception: Sonnet returned `null` for two quartet titles on degraded pages, where the title is cut at the page edge. Where nothing was printed they inferred plausible labels ("Voice", "Piano") or completed a title cut at the page edge; that is inference, not reading, and should be flagged as such.
8. **Cost:** Haiku about $0.002 per page call at list price and 13-14 s median latency (it thinks for ~2.5k tokens by default). Sonnet about $0.010-0.014 per page call and 4-5 s. Sonnet was not more accurate than Haiku on this task.
9. **More thinking is not the fix.** At `--effort max`, Haiku got every measure count right (46/46 systems) but its boxes were no tighter (R@0.75 0.61), and it took ~200 s per page. Sonnet at max effort was tighter on the sparse pages it finished (R@0.75 0.91), but it timed out or ran out of budget on 5 of 11 pages, mostly the dense ones, at $0.23-1.17 per page (section 6.8).
10. **Verdict for stage 1:** do not use a general VLM to produce measure boxes. Use a dedicated detector or classical staff/barline geometry for coordinates. A cheap VLM is usable for (a) reading titles, composers and instrument names, (b) counting measures per system as an independent check on the detector, (c) flagging pages or systems where the detector and the VLM disagree. Table in section 8.

Sample size is small: 8 scores, 16 pages, 172 measures per condition, all engraved by Verovio from MusicXML. The degraded pages are synthetic. Treat the numbers as directional (section 9).

## 1. Question

The proposed pipeline sends a page to a cheap general vision-language model (Claude Haiku or Sonnet class), takes back bounding boxes for every bar, crops each bar and sends the crop to a fine-tuned object detector. The question: can the VLM localise measures accurately and reliably enough to be that first stage, and how does it compare with a trivial classical method?

## 2. Test set

Eight scores from the music21 corpus (local copies, no downloads), page 1 of each, rendered with Verovio 6.4.1 (A4, scale 40, automatic system breaks) and rasterised with resvg to 1240x1754 px, i.e. about 150 dpi.

| id | piece | layout | systems | staves/system | measures | measures/system | group |
|---|---|---|---|---|---|---|---|
| S1 | Foster, Jeannie with the light brown hair (lead sheet, lyrics, chord symbols) | single staff | 5 | 1 | 35 | 7 | dense |
| P1 | Joplin, Maple Leaf Rag | piano grand staff | 6 | 2 | 36 | 5-7 | dense |
| P2 | Clara Schumann, Polonaise op. 1/1 | piano grand staff | 6 | 2 | 26 | 4-5 | sparse |
| V1 | Schubert, Der Lindenbaum | voice + piano | 4 | 3 | 14 | 2-6 | sparse |
| V2 | R. Schumann, Dichterliebe 2 | voice + piano | 3 | 3 | 18 | 6 | dense |
| Q1 | Beethoven, op. 18/1, mvt 1 | string quartet | 3 | 4 | 20 | 6-7 | dense |
| Q2 | Mozart, K. 80, mvt 1 | string quartet | 3 | 4 | 13 | 4-5 | sparse |
| C1 | Bach, BWV 66.6 | SATB chorale (4 staves) | 2 | 4 | 10 | 5 | sparse |

"Dense" means at least 6 measures per system on average.

**Ground truth** comes from the Verovio SVG. In each `g.measure`, every `g.staff` holds its five staff-line paths, and these span exactly the measure's width. So a per-staff measure box is the extent of those lines (top line to bottom line, left to right barline), a system-spanning measure box is the union over the staves, staff and system boxes are unions over measures, and barline x is the right edge of each measure. The first measure of a system starts at the system's left edge (clef and key signature included). I drew the ground truth on several pages and checked it by eye before using it (piano, quartet, single staff, song, and degraded pages).

**Degraded copies:** rotation of 1.1-1.9 degrees (random sign), grey paper tone with an illumination gradient, Gaussian blur (sigma 0.7-1.1), Gaussian noise (sigma 9), JPEG quality 35. Boxes are transformed by rotating the four corners and taking the axis-aligned box, so degraded ground-truth boxes are slightly larger than the ink.

**What is scored:** system-spanning measure boxes, i.e. one box per bar per system, covering all staves. That is the natural "bar crop" for a downstream detector. Per-staff measure boxes were extracted too, but the VLMs were not asked for them. They would score worse, because the boxes are shorter and the VLM's vertical error is the larger one (section 6.4).

## 3. How the models were queried

- **CLI route.** `claude` was **not on PATH**. The Claude Code binary bundled with the VS Code extension (`~/.vscode/extensions/anthropic.claude-code-2.1.335-darwin-arm64/resources/native-binary/claude`, v2.1.335) was installed and already signed in, and `-p` worked headless. I used that binary. No API key was looked for or used. Images went in through `--input-format stream-json` as a native base64 image content block, with `--tools ""` (no tools, so no Read-tool resizing), a one-line custom `--system-prompt`, `--strict-mcp-config`, `--no-session-persistence`, and `--model claude-haiku-5-5` or `claude-sonnet-5-5`. Default effort was used, except in the max-effort run (section 6.8).
- **Image size the model receives.** Measured from billed input tokens: a 28x28 image gives ~1.06k input tokens (prompt plus CLI overhead); a 620x877 image adds ~735 tokens; the 1240x1754 page adds ~2.8-2.9k tokens (about 750-770 px per token); a 2480x3508 image is capped at ~4.8k tokens. So the 150-dpi page (2.2 MP, long edge 1754) is **not downscaled** by either model; the cap (~2576 px long edge / ~3.7 MP) only applies to larger inputs. Coordinates are therefore in the frame of the image as sent. The CLI adds roughly 0.7-1k tokens of its own context to each call; a direct API call would be slightly cheaper (section 6.11).
- **Prompts** (exact text in `query_vlm.py`):
  - `measures`: states the image size and axes, defines system and measure, asks for one box per measure spanning all staves of its system, grouped by system, plus title and instrument names, JSON only.
  - `barlines` (easier formulation): per system, a box, the number of staves and the x of every barline (final barline included, start line excluded). Measure boxes are derived from consecutive barlines and the system box.
  - `measures_nodims`: as `measures` but without stating the image size (clean pages only, 1 run). This tests whether the model has its own coordinate-frame drift.
  - `crop` (hybrid, section 6.9): one crop per system, from the classical detector's system boxes plus a 40 px margin; asks only for barline x positions and the staff count.
- **Runs:** `measures` and `barlines` × 2 models × 16 pages × 2 repeats (128 calls); `measures_nodims` × 2 models × 8 clean pages (16 calls); `crop` × 2 models × 64 systems (128 calls); `measures` at `--effort max` on 11 pages per model (22 calls; cut down from 32 because the runs were so slow). Up to 6 calls ran in parallel, so latencies are under light concurrent load. At default effort no call failed. At max effort, 4 Sonnet calls timed out at 900 s and 1 stopped at the $1 budget with no answer. Total spend for the spike was about $7 in recorded calls, plus the unrecorded cost of the 4 timed-out Sonnet calls (at most about $1 each). One Sonnet crop reply corrected itself mid-answer ("Wait - I need to correct this ...") and contained two JSON objects; the parser takes the last complete one.

## 4. Classical baseline

`classical_baseline.py`, about 200 lines, numpy/scipy only:

1. Darkness relative to a local paper estimate (max filter plus mean filter), median-subtracted.
2. Deskew: choose the angle in [-3, 3] degrees (0.1-degree steps) that maximises the sharpness of the horizontal projection.
3. Staff lines: local maxima of the row projection (2-row window). Staves: 5 peaks at uniform spacing (6-25 px). Weak intermediate peaks (beams, ledger lines) may be skipped, and each line must be at least half as strong as the strongest.
4. Systems: consecutive staves are joined if a vertical line connects them near their left end.
5. Barlines: columns inside a staff band with ink over at least 90% of the band height and at most 9 px wide, with little ink just left or right (to reject stems with noteheads). The column must appear in every staff of the system (within 3 px). It must also either stop at the outer staff lines (a stem would not) or run through the gap between staves (piano-style barlines). For single staves, the column must be unbroken over the whole height.
6. Boxes are rotated back into the original image frame.

Caveat: I tuned this script over about ten iterations on these same 16 pages, so its numbers are optimistic. It is still a fair picture of what roughly 1-2 hours of classical work gives. It is not a strong classical OMR system: there is no grand-staff/brace analysis, no handling of measures broken by clef changes, and repeat barlines are merged by distance.

## 5. Scoring

- Predicted and ground-truth measure boxes on a page are matched one-to-one by the Hungarian algorithm on IoU. TP@t counts matches with IoU >= t. Precision = TP / predicted, recall = TP / GT. Missed = GT minus TP@0.5; invented = predicted minus TP@0.5. mIoU is the mean IoU of matches at >= 0.5.
- Systems are matched the same way. A GT system's measure count is "right" if the matched predicted system (IoU >= 0.3) has the same number of measures.
- Edge errors: |dx| of the left and right edges and |dy| of the top and bottom edges, over matches with IoU > 0.2.
- Affine drift: least-squares x' = a·x + b and y' = c·y + d over matched edges. Applied (i) globally, fitted on the other 15 pages (leave-one-page-out), and (ii) per page as an oracle fitted on that page's own matches.
- Consistency: run 1 against run 2 on the same page and prompt.
- Cost: tokens and USD as reported by the CLI. "List $ no cache" recomputes it as input × list input price + output × list output price (Haiku 5.5 $0.10/$0.50 per M tokens, Sonnet 5.5 $2/$10), because the CLI writes a 1-hour prompt cache, which costs more on a single call.

How strict is IoU 0.75? For a 150-200 px wide, 150-400 px tall system-spanning box, IoU 0.75 allows roughly 15-25 px of combined error. For a single-staff box (43 px tall) it allows only about 5-10 px vertically.

## 6. Results

### 6.1 All pages (system-spanning measure boxes)

Counts for VLM rows include both repeats (2 × 172 GT measures per condition), except `measures_nodims` (1 run, clean only) and `crop` (1 run).

| method | GT | pred | P@.5 | R@.5 | P@.75 | R@.75 | mIoU | missed | invented | systems w/ right count |
|---|---|---|---|---|---|---|---|---|---|---|
| classical baseline | 344 | 329 | 0.93 | 0.89 | 0.91 | 0.87 | 0.96 | 38 | 23 | 47/64 |
| Haiku 5.5, measures | 688 | 692 | 0.92 | 0.92 | 0.63 | 0.64 | 0.80 | 54 | 58 | 120/128 |
| Haiku 5.5, barlines | 688 | 693 | 0.90 | 0.91 | 0.62 | 0.63 | 0.82 | 63 | 68 | 114/128 |
| Haiku 5.5, measures, no size given | 172 | 166 | 0.90 | 0.87 | 0.63 | 0.61 | 0.81 | 22 | 16 | 27/32 |
| Sonnet 5.5, measures | 688 | 676 | 0.87 | 0.86 | 0.56 | 0.55 | 0.78 | 98 | 86 | 105/128 |
| Sonnet 5.5, barlines | 688 | 680 | 0.83 | 0.82 | 0.58 | 0.57 | 0.80 | 122 | 114 | 102/128 |
| Sonnet 5.5, measures, no size given | 172 | 167 | 0.75 | 0.73 | 0.45 | 0.44 | 0.76 | 47 | 42 | 25/32 |
| Haiku 5.5, per-system crop (hybrid) | 344 | 345 | 1.00 | 1.00 | 0.89 | 0.89 | 0.88 | 0 | 1 | 63/64 |
| Sonnet 5.5, per-system crop (hybrid) | 344 | 340 | 0.98 | 0.97 | 0.83 | 0.82 | 0.86 | 12 | 8 | 58/64 |

The easier `barlines` formulation did **not** help; it was slightly worse for both models. Telling the model the image size helped Sonnet (R@0.5 0.73 → 0.84 on clean pages) and made little difference for Haiku.

### 6.2 Clean vs degraded

| method | clean R@.5 | clean R@.75 | clean counts | degraded R@.5 | degraded R@.75 | degraded counts |
|---|---|---|---|---|---|---|
| classical baseline | 0.89 | 0.88 | 26/32 | 0.89 | 0.85 | 21/32 |
| Haiku, measures | 0.89 | 0.62 | 56/64 | 0.96 | 0.65 | 64/64 |
| Haiku, barlines | 0.89 | 0.62 | 53/64 | 0.92 | 0.63 | 61/64 |
| Sonnet, measures | 0.84 | 0.49 | 54/64 | 0.88 | 0.60 | 51/64 |
| Sonnet, barlines | 0.79 | 0.55 | 52/64 | 0.86 | 0.60 | 50/64 |
| Haiku, crop | 1.00 | 0.99 | 31/32 | 1.00 | 0.79 | 32/32 |
| Sonnet, crop | 0.97 | 0.90 | 29/32 | 0.97 | 0.74 | 29/32 |

The VLMs were not hurt by the degradation; nominally they did better on degraded pages. Do not read much into that. The clean-side gap is mostly two bad clean runs on the Joplin page (section 7), and degraded ground-truth boxes are axis-aligned boxes of rotated rectangles, so they are larger and IoU is more forgiving. For the crop rows the opposite artefact applies: measure y is copied from the system box, which on a rotated page is taller than each measure's own box. That explains the drop from 0.99 to 0.79 at IoU 0.75; at 0.5 there is no drop. The classical baseline survives 1-2 degrees of rotation only because it deskews first.

### 6.3 Dense vs sparse, and by layout

| method | sparse R@.5 / R@.75 | dense R@.5 / R@.75 | single staff R@.5 / R@.75 | piano R@.5 / R@.75 | song (3 st.) R@.5 / R@.75 | quartet/chorale R@.5 / R@.75 |
|---|---|---|---|---|---|---|
| classical | 0.94 / 0.93 | 0.86 / 0.83 | 0.81 / 0.79 | 0.86 / 0.82 | 1.00 / 1.00 | 0.91 / 0.90 |
| Haiku, measures | 0.99 / 0.75 | 0.88 / 0.57 | 0.84 / 0.32 | 0.88 / 0.40 | 1.00 / 0.97 | 1.00 / 0.99 |
| Haiku, barlines | 0.99 / 0.75 | 0.86 / 0.56 | 0.84 / 0.57 | 0.84 / 0.29 | 0.98 / 0.84 | 1.00 / 1.00 |
| Sonnet, measures | 0.98 / 0.69 | 0.79 / 0.46 | 0.66 / 0.16 | 0.82 / 0.27 | 0.95 / 0.91 | 1.00 / 0.99 |
| Sonnet, barlines | 0.93 / 0.70 | 0.76 / 0.50 | 0.49 / 0.19 | 0.82 / 0.33 | 0.97 / 0.92 | 0.99 / 0.97 |
| Haiku, crop | 1.00 / 0.99 | 1.00 / 0.83 | 1.00 / 0.50 | 1.00 / 0.98 | 1.00 / 1.00 | 1.00 / 1.00 |
| Sonnet, crop | 0.97 / 0.94 | 0.96 / 0.76 | 0.97 / 0.47 | 0.93 / 0.83 | 0.98 / 0.98 | 1.00 / 0.97 |

The pattern is clear. On tall, sparse systems (quartet, chorale, song: 3-4 staves, 2-7 wide measures) both VLMs are essentially perfect at IoU 0.5 and near-perfect at 0.75, because a few pixels of error hardly matter on a 350 px tall box. On dense piano and single-staff pages, which make up most real piano and solo repertoire, IoU-0.75 recall falls to 16-40%.

### 6.4 Where the error is: horizontal vs vertical

Edges of matched measures (IoU > 0.2):

| method | edges | abs dx median | abs dx p90 | dx <= 5 px | dx <= 10 px | abs dy median | abs dy p90 | dy <= 5 px |
|---|---|---|---|---|---|---|---|---|
| classical | 636 | 1.3 | 4.5 | 0.91 | 0.93 | 0.5 | 1.4 | 0.94 |
| Haiku, measures | 1368 | 2.4 | 19.2 | 0.72 | 0.84 | 11.7 | 36.8 | 0.34 |
| Haiku, barlines | 1348 | 2.3 | 14.2 | 0.74 | 0.86 | 10.6 | 39.2 | 0.37 |
| Sonnet, measures | 1318 | 3.2 | 24.1 | 0.63 | 0.78 | 14.1 | 36.2 | 0.19 |
| Sonnet, barlines | 1306 | 3.4 | 26.3 | 0.60 | 0.77 | 12.9 | 32.8 | 0.22 |
| Haiku, crop | 688 | 2.3 | 8.5 | 0.78 | 0.92 | 1.2* | 19.5* | 0.60* |
| Sonnet, crop | 678 | 3.5 | 16.5 | 0.65 | 0.81 | 1.2* | 19.4* | 0.60* |

\* In the crop set-up, y comes from the classical system box, not from the VLM.

A staff space here is about 10.8 px. When the VLM is right, it is within a quarter of a staff space horizontally. But the 90th percentile is 1.5-2.5 staff spaces off, and the vertical extent is off by about a staff space at the median. For crops sent to a detector that is a real problem: a 10-35 px vertical error cuts off ledger-line notes or includes the neighbouring staff, and a 15-25 px horizontal error moves a note or a barline into the wrong crop.

### 6.5 Systems only

| method | sys R@.5 | sys R@.75 | sys mIoU | pages with right #systems | pages with right total #measures |
|---|---|---|---|---|---|
| classical | 1.00 | 1.00 | 0.97 | 16/16 | 8/16 |
| Haiku, measures | 0.99 | 0.84 | 0.87 | 32/32 | 29/32 |
| Haiku, barlines | 0.99 | 0.79 | 0.85 | 30/32 | 25/32 |
| Sonnet, measures | 0.98 | 0.68 | 0.82 | 32/32 | 23/32 |
| Sonnet, barlines | 0.93 | 0.74 | 0.82 | 32/32 | 20/32 |

System count and reading order are reliable, with one exception. In one Haiku run on the Dichterliebe page (V2, `barlines` prompt) it split each voice+piano system into a "voice system" and a "piano system" (6 systems instead of 3, every measure listed twice). In this engraving the voice staff is not bracketed to the piano, and in the other 3 runs on that page Haiku grouped the systems correctly. System geometry from the VLM is loose: mean IoU 0.82-0.87, against 0.97 for the classical script.

### 6.6 Coordinate drift: does an affine fix help?

| method | x scale | x offset (px) | y scale | y offset (px) | R@.75 raw | R@.75 global affine (LOO) | R@.75 per-page oracle affine |
|---|---|---|---|---|---|---|---|
| Haiku, measures | 1.005 | -0.8 | 0.992 | +12.5 | 0.64 | 0.60 | 0.64 |
| Haiku, barlines | 1.001 | -1.3 | 0.994 | +9.8 | 0.63 | 0.54 | 0.63 |
| Haiku, measures, no size | 1.012 | -8.6 | 0.990 | +13.0 | 0.61 | 0.49 | 0.57 |
| Sonnet, measures | 1.006 | -3.7 | 0.995 | +9.7 | 0.55 | 0.56 | 0.56 |
| Sonnet, barlines | 1.003 | -1.5 | 1.000 | +9.3 | 0.57 | 0.58 | 0.55 |
| Sonnet, measures, no size | 1.008 | -3.0 | 0.990 | +15.3 | 0.44 | 0.43 | 0.41 |

There is a small systematic vertical bias: predicted top and bottom edges sit 5-9 px above the true ones on average. Scale errors are under about 1%. Correcting for these does not raise IoU-0.75 recall at all; it sometimes lowers it. The error is local and random (wrong barline, box stretched to include ledger notes or lyrics, a whole system shifted by half a staff), not a global mis-registration. Leaving out the image size does not create a scale error either; it just adds noise.

### 6.7 Consistency across two runs

| method | pages | identical per-system counts | mean IoU run 1 vs run 2 | boxes agreeing at IoU >= .75 |
|---|---|---|---|---|
| Haiku, measures | 16 | 14/16 | 0.89 | 0.87 |
| Haiku, barlines | 16 | 12/16 | 0.87 | 0.84 |
| Sonnet, measures | 16 | 13/16 | 0.87 | 0.82 |
| Sonnet, barlines | 16 | 11/16 | 0.86 | 0.79 |

The two runs differ in count on 2-5 of 16 pages and in geometry on 13-21% of boxes. Example: Haiku on the clean Joplin page got 1/6 system counts right in run 1 and 4/6 in run 2.

### 6.8 More thinking (`--effort max`)

The `measures` prompt was rerun with `--effort max`, one run per page, with a 900 s timeout and a $1 per-call budget. Because the runs were so slow, this was cut down to all clean pages plus the C1/P1/P2 degraded pages.

- **Haiku, max effort, 11 pages:** right measure count on 46/46 systems (default effort on the same pages: 40/46 and 44/46). R@0.5 0.97 (default 0.91-0.93). But R@0.75 0.61 (default 0.59-0.66), and system boxes at IoU 0.75 got worse: 0.70 vs 0.76-0.87. Mean ~49k output tokens (almost all thinking), median 200 s, $0.01-0.04 per page.
- **Sonnet, max effort:** of 11 pages attempted, 4 timed out at 15 minutes (P1, P2, S1 and V2 clean, i.e. the dense pages) and 1 hit the $1 budget with no answer (P2 degraded). On the 6 pages that did return (mostly sparse ones), it beat its own default-effort runs: R@0.75 0.91 vs 0.80-0.83, mIoU 0.91 vs 0.84-0.85, counts 20/20 vs 16/20. That took 170-740 s and $0.23-0.98 per page, about 50k thinking tokens.

So thinking longer fixes counting and, for Sonnet, some geometry, but it costs 10-50× more and takes minutes per page. On the dense pages where help is needed most, Sonnet often did not finish at all. Not a practical stage-1 setting.

### 6.9 Hybrid: classical systems, VLM barlines per system crop

Each system crop (classical system box plus a 40 px margin, native resolution) is sent separately, and the model returns barline x positions. This removes the two weak spots of the full-page set-up: the vertical extent (it comes from staff geometry) and global layout reasoning. The model only has to read barlines along one strip.

- Haiku: right count on 63/64 systems, R@0.5 1.00 with 1 invented measure, |dx| median 2.3 px, 92% of edges within 10 px, p90 8.5 px.
- Sonnet: 58/64 counts, R@0.5 0.97, p90 16.5 px.
- Cost: Haiku $0.0019 per page at list price (sum of ~4 calls of ~1.5k input tokens each), Sonnet $0.016. Latency per call is ~5 s for Sonnet and 5-25 s for Haiku. The calls for one page can run in parallel.

This is the most useful VLM result in the spike, but notice what it does: the classical code supplies systems and vertical extents, and the VLM supplies barline positions. Those are slightly less precise than the classical barlines (p90 8.5 vs 4.5 px), but none are missing (the classical script missed 11%). In a production pipeline the natural use is as a cross-check on, or a gap-filler for, a dedicated barline/measure detector. It should not be the source of crop coordinates.

### 6.10 Titles and instrument names

Checked by eye against the page images and the MusicXML credits:

- Printed titles: read correctly by both models on all 8 scores, clean and degraded: "Maple Leaf Rag", "Jeannie with the light brown hair", "Polonaise in E-flat major, Op. 1 No. 1", "II. Aus meinen Tränen sprießen". On the quartet pages Verovio's title is cut at the page edge ("o. 1 mvmnt 1", "Major, K.80, mvmnt.1"); the models transcribed the visible fragment. Sonnet returned `null` for two degraded quartet titles.
- Staff labels: "Soprano/Alto/Tenor/Bass" and "Violin I/Violin II/Viola/Cello" were read exactly. "Piano", "Voice", "Pno." were handled correctly.
- Inference instead of reading: for Dichterliebe (no labels printed) both models answered ["Voice", "Piano"]. For the lead sheet Haiku said "voice" and Sonnet returned []. For "…ndenbaum" (title cut at the left edge) Haiku answered "Lindenbaum". Useful, but downstream code should treat these as guesses unless the text is visible.

### 6.11 Cost and latency per page

| method | wall s median | wall s p90 | input tokens | output tokens (thinking) | CLI-reported $ | list $ without cache |
|---|---|---|---|---|---|---|
| Haiku, measures | 14.3 | 27.3 | 4006 | 3052 (2624) | 0.0024 | 0.0019 |
| Haiku, barlines | 13.2 | 23.5 | 4046 | 2642 (2395) | 0.0022 | 0.0017 |
| Sonnet, measures | 4.7 | 12.3 | 3985 | 565 (195) | 0.0165 | 0.0136 |
| Sonnet, barlines | 4.1 | 5.0 | 4025 | 216 (0) | 0.0139 | 0.0102 |
| Haiku, crop (per page, ~4 calls) | 22.7 (sequential sum) | 34.7 | 6027 | 2505 (2351) | 0.0033 | 0.0019 |
| Sonnet, crop (per page) | 13.4 (sequential sum) | 23.1 | 5943 | 417 (273) | 0.0282 | 0.0161 |

About 0.7-1k of the input tokens per call is Claude Code overhead; through the API directly a page call would be ~3.1k input tokens. Rough cost per 1,000 pages at list price: Haiku about $2, Sonnet about $10-14. Haiku 5.5 thinks for about 2.5k tokens by default (adaptive thinking, default effort), which makes it slower than Sonnet. Sonnet mostly answered without thinking.

## 7. Failure cases

Overlays (red = ground-truth measures; magenta/cyan fills = predicted measures, alternating):

- `spikes/vlm_bars/overlay_haiku_joplin_clean.png`. **Template grid.** Haiku, `measures`, clean Joplin, run 1. In five of six systems the predicted measure left edges are the same numbers (117, 265, 397, 553, 690/697, 850, 1000), whatever the music. The model laid an evenly spaced 7-column grid over the page instead of reading barlines. The boxes of system 3 also start about 50 px (almost 5 staff spaces) above its top staff line. Only 1/6 systems had the right count, and R@0.75 was 0.06. Run 2 on the same page gave 4/6 counts and R@0.75 0.25.
- `spikes/vlm_bars/overlay_sonnet_foster_clean.png`. **Drift on a single staff.** Sonnet, `measures`, clean lead sheet. Boxes sit about 10 px low. Barlines drift by up to ~50 px (system 1, second barline at x≈193 instead of 242), but the count is right in most systems. In systems 2-3 the first measure starts after the clef (x≈70 instead of 30). R@0.5 0.69, R@0.75 0.00.
- `spikes/vlm_bars/overlay_classical_joplin_degraded.png`. The classical baseline on the degraded Joplin page, for comparison: boxes are tight where they are right. In system 3 it misses three barlines around the clef change and makes a narrow false measure there. In systems 4 and 5 it adds false splits where chord stems in both staves line up and pass for a barline. These errors are discrete: whole barlines missing or added, not loose geometry.
- **Pickup measure merged.** Sonnet on clean Dichterliebe, both runs and both full-page prompts (and the clean crop): the 1/8 pickup at the start is merged into bar 1, giving 5 measures in system 1 instead of 6. On the degraded copy it usually lost a measure in system 3 instead. Haiku got every V2 count right with the `measures` prompt.
- **Voice/piano split into separate systems** (Haiku, V2, one of four runs): 6 systems instead of 3, every measure duplicated (section 6.5).
- **Self-correcting output** (Sonnet crop on Q1): two JSON objects in one reply. A strict JSON parser would have failed.

## 8. Verdict by role in stage 1

| role | usable? | evidence |
|---|---|---|
| Full measure boxes from a page, used as crops for the detector | **No** | R@0.75 0.55-0.64 overall, 0.16-0.40 on piano and single-staff pages; vertical error median ~1 staff space; 13-21% of boxes change between identical runs; affine correction does not help. |
| System boxes only | **Count yes, geometry no** | Number of systems right on 62-64/64 page runs; system mIoU 0.82-0.87 vs 0.97 classical. Fine as a sanity check on system count and reading order; take geometry from staff-line detection. |
| Counting measures per system | **Yes, as a check** | Haiku 94% of systems (full page) and 98% (per-system crop), better than my quick classical script (73%). Not a substitute for localisation: right counts can sit on wrong positions. |
| Sanity-checking a dedicated detector | **Yes** | Use count agreement per system (and coarse barline x within ~10 px) to flag systems for review. Cheap: about $0.002 per page with Haiku. Expect ~2-6% false alarms from the VLM's own mistakes, and use a second run or the crop set-up to confirm. |
| Barline x per system, given system crops | **Possible as a gap-filler** | Haiku on crops: 100% recall at IoU 0.5, p90 edge error 8.5 px. Good enough to propose a missing barline for a detector or classical step to refine; not good enough for final coordinates. |
| Reading titles, composers, instrument names | **Yes** | All printed titles and labels correct on 8/8 scores; flag inferred labels. |

Recommendation: stage 1 should be geometric. Use a dedicated layout detector (doc 09) or staff-line/barline geometry for systems, staves and measures. Put a cheap VLM (Haiku-class) beside it, not in front of it: one call per page for metadata and per-system measure counts, and optionally one call per system crop to cross-check barlines. Sonnet-class models brought no accuracy gain here at 5-7× the price.

## 9. Caveats

- **Small sample.** 8 scores, 16 page images, 172 GT measures per condition, 2 repeats. Differences of a few points between prompts or models are within run-to-run noise (section 6.7). The large effects (IoU 0.5 vs 0.75, sparse vs dense, full page vs crop, VLM vs classical vertical precision) are well outside it.
- **Synthetic, clean engraving.** All pages are Verovio renders of MusicXML in one font and one layout engine. The degradation is synthetic (rotation, blur, noise, JPEG, grey paper). Real scans (bleed-through, curved pages, handwriting, older engraving) are not tested and would likely hurt the classical script more than the VLMs.
- **Classical baseline tuned on the test pages** (section 4), so it is optimistic. A properly built classical or learned detector should do better on barlines than my script.
- **Ground-truth convention:** boxes run from the top staff line to the bottom staff line. A model that includes ledger-line notes or lyrics is penalised vertically even if its box is useful as a crop. The measured vertical error is real (median 11-14 px), but part of it is this convention. Degraded-page GT boxes are axis-aligned boxes of rotated rectangles.
- **Prompting was not optimised.** Two main formulations plus two variants. Other tricks (gridlines drawn on the image, asking for staff-line y first, structured outputs, few-shot examples, tiling) might help. The crop result suggests that tiling/zooming is the lever, which is what a dedicated detector already does.
- **Models and harness:** Claude Haiku 5.5 and Sonnet 5.5 via the Claude Code CLI with default effort unless stated, on 2026-12-04. The CLI adds its own context and uses prompt caching, so its token counts and costs differ slightly from direct API calls.
- **Not tested:** per-staff measure boxes from the VLM, more than one page per score, multi-page consistency, very large orchestral systems, and Opus- or Fable-class models.

## 10. Reproduce

See `spikes/vlm_bars/README.md`. In short: build a venv with `verovio resvg-py pillow numpy scipy music21`. Copy a few MusicXML files into their own directory. Then run `make_testset.py corpus pages`, `classical_baseline.py` per page, `query_vlm.py` per page/model/prompt, `crop_systems.py` + `query_vlm.py ... crop` + `assemble_crops.py`, then `score.py pages runs base score.json` and `tables.py`.
