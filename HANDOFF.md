# scorista handoff

Written 2026-12-04 at the end of the planning session on the owner's laptop, so that work can continue in a new session on the cluster with the same context. Read this first, then `PLAN.md`.

## 1. How to resume

1. Clone the repo on the cluster and open a Claude Code session in it. `CLAUDE.md` loads automatically and points here.
2. Confirm the prerequisites in section 9 (logins, Hugging Face access).
3. Start milestone M0 in `PLAN.md`. Stop at the end of each milestone for the owner's approval.

State at handoff: planning is complete and approved. No pipeline code exists. Three experiments were run; their code is in `spikes/` and their reports in `research/`. Nothing is running in the background.

## 2. What the owner wants

An optical music recognition system of their own: sheet music as PDF or PNG in, MusicXML out, robust to input that is not vector graphics (scans, photos). They do not trust hosted OMR tools and want to train their own model, on their own GPU cluster.

The owner's design ideas, which the plan keeps:

- Decompose a page into bars, and read each bar with an object detector fine-tuned for the purpose (a recent YOLO or a DETR-style model).
- The detector's basic category is where on the five lines a symbol sits, including above and below; the clef then translates that position into a pitch.
- Make it modular and "atomistic": in a score with seven instruments, read each instrument's each bar independently, so the system does not care how many instruments there are.
- Detect text as well: tempo markings, instrument names and so on.
- A model such as Claude Haiku or Sonnet takes part as an agent in the pipeline.
- A review tool in which the pipeline proposes and a person corrects: move the boxes for instrument rows and bars, check clefs and tempo, and see the notes the system is unsure of marked for attention.
- Build first on ground-truth data without models, then add models.

## 3. Decisions made, and why

| Decision | Why |
|---|---|
| The unit is a cell: one staff in one bar | The owner's requirement; it also lets real-scan accuracy be checked bar by bar against known MusicXML |
| A general vision model does not supply coordinates; it audits bar counts and reads text | Measured in this session: its boxes are too loose and vary between runs (section 5.3) |
| Staff position is both predicted as a class and measured from the staff lines | The one controlled study found the two routes about equal; using both gives an error flag (section 4.4) |
| Assembly gets serious effort and is built before any model | The literature and tool surveys agree that rhythm, voices and linking symbols are where pipelines fail |
| Build on perfect generated data first, then swap in models one stage at a time | Tests the hardest logic early and shows which stage loses accuracy |
| Ensemble staves first, piano next | Simplest cells, and real scans with MusicXML exist for quartets but not for solo piano |
| Scans and rasterised PDFs first, phone photos later | No phone-photo test set exists anywhere; it would have to be made |
| YOLO26, AGPL accepted | Best evidence on small symbols; the owner accepted the licence |
| Everything on the cluster | The laptop had 527 MB of disk free and ran out of memory during an experiment |
| Review tool: read-only viewer early, editable layout review next, flagged cells later | It is needed for debugging anyway, and corrections become real-scan training labels |
| Up to 5 Opus 5.5 high and 10 Astra 6.2 high agents at once; stop at each milestone | The owner's budget and choice |
| The repo carries a written handoff, not the raw transcript | The owner's choice; the transcript contains personal details |

## 4. Findings from the research

Fourteen reports are in `research/`. Each ends with a list of what its author could not verify; read that list before relying on a number. Figures quoted from papers and project READMEs are self-reported unless stated otherwise.

### 4.1 Data

- **Per-symbol labels with staff position already exist.** DeepScoresV2 (dense version: 742 MB, CC BY 4.0, 136 classes) stores a `rel_position` on every notehead, 0 on the middle line, checked by the research agent on about 560,000 annotations from the data itself. Noteheads are already split into on-line and in-space classes. It is clean synthetic rendering only. (`research/02`)
- **Scores to render:** PDMX v9 has 254,077 MusicXML scores (14.4 GB, CC BY 4.0); 222,856 have no licence conflict, 77,354 after deduplication, and 91% of those are arrangements whose public-domain status rests on uploader claims. The OpenScore corpora (Lieder, String Quartets, Orchestra) are CC0; the repos hold fewer files than their metadata claims. (`research/03`)
- **Real scans with MusicXML:** two LEGATO sets on Hugging Face, `guang-yang/OpenScore-StringQuartets` (252 pages) and `guang-yang/OpenScore-Lieder` (64 pages), CC BY 4.0, gated with automatic approval. OLiMPiC ships a 1.59 GB tarball with IMSLP PDFs for 200 Lieder scores and a system-level mapping. Others: SMB (685 pages, non-commercial, gated), OSSQ-OMR (about 11,300 scanned quartet systems, licence not stated). (`research/01`, `research/11`)
- **Gaps:** no open real-scan ground truth for solo piano; no real phone-photo set with ground truth; no per-symbol boxes on real printed scans anywhere. (`research/01`)
- **Layout data:** AudioLabs v2 has 85,980 measure, staff and system boxes on 940 real scans (licence unconfirmed). (`research/02`, `research/09`)
- **IMSLP:** publishes no dataset. Every OpenScore Lieder score (1,462) and quartet score (196) records the IMSLP file it was transcribed from. Its robots rules, tightened on 2026-11-04, disallow the download handlers, image paths and file pages; metadata through the API and manual downloads are fine. One 2026 paper obtained 9.7M pages by asking IMSLP. An Internet Archive collection of about 27,500 IMSLP items exists. (`research/11`)

### 4.2 Competing approaches

- **End-to-end image-to-sequence models** do well on synthetic pages and badly on real scans until fine-tuned on real data: for example 6.9% symbol error on synthetic, 38.9% and 65.4% on two real sets, 14.1% and 25.8% after fine-tuning on under 100 pages. They drift over a page, loop, and often emit output that will not convert to MusicXML. Even their authors segment the page first. (`research/05`)
- **General vision-language models cannot transcribe music:** error of 89 to 94 on a 0 to 100 scale. (`research/05`)
- **Existing open tools:** no independent benchmark exists. Self-reported error on one set of real piano scans: `homr` 48.3%, Audiveris 62.6%. `homr` is maintained and built for camera input; `oemer` is dormant. Audiveris project files expose per-symbol boxes and staff geometry and could serve as a weak labeller; it is AGPL. (`research/07`)
- **copisteria** is the closest existing system to this design: a detector with about 270 position-aware classes, a small learned layer, algorithmic decoding, Apache-2.0. It self-reports the best real-scan numbers found (an OMR-NED error of 8.6 on quartet scans, against 31.6 for the next-best published system). Single author, unreplicated, and another project's benchmark ranks it differently. Inspect and measure it in M5. (`research/05`, `research/07`, `research/12`)

### 4.3 Model choice

- **Detector:** YOLO26 at 1280 px or more. Small-object accuracy rose from 27.3 to 36.0 going from 640 to 1280 px, while a larger backbone mostly helped medium and large objects. In the one sheet-music comparison found, a YOLO model beat RF-DETR on small symbols (87.4 against 60.6) and lost on very large thin ones. DETR-family models default to 300 detections per image. No framework was found with a ready attribute head for position. Permissive alternatives if ever needed: D-FINE, RF-DETR Nano to Large. (`research/08`)
- **More compute does not remove the data limit.** The one general model with a published sheet-music result gained nothing from 3B to 10B parameters. In chemical-structure recognition, a fine-tuned 7B model scored over 91% on renders and under 16% on real images. (`research/12`)
- **Recommended strategy:** the detection pipeline, with the hardest assembly rules later replaced by a small learned layer and hard checks kept; optionally a second independent reader per system to flag disagreements and pseudo-label real scans. (`research/12`)

### 4.4 Detection-based OMR

- The only controlled comparison of position-as-class against detect-then-measure (2026, YOLO26): 87.6% against 90.3% of notes correct on type and pitch, on 476 notes; the authors do not claim an ordering. The class version missed whole chord columns and had 13 of 67 classes with under 10 training examples. Both got 73.3% on ledger-line notes. (`research/06`)
- Box detectors do poorly on stems and other thin shapes. (`research/06`)
- Detectors are sensitive to staff-line spacing, and training on synthetic data alone drops sharply on real scans. (`research/06`)
- No paper compares single-bar crops with whole pages or tiles. No detection pipeline reports note-level accuracy on warped phone photos. (`research/06`)

### 4.5 Layout

- An MIT-licensed YOLOv8m layout detector with weights exists (`v-dvorak/omr-layout-analysis`): systems, staves, grand staves, measures; 0.83 s per page on CPU. Its measure boxes transfer badly to unseen layouts (0.954 falling to 0.25); systems and staves transfer well. (`research/09`)
- Existing systems normalise staff-line spacing to a fixed size, around 18 to 20 px. Staff removal is not needed for deep detectors, but staff-line geometry is. (`research/09`)

### 4.6 Assembly, evaluation, verification

- Recommended structure: a graph of detections with competing candidate links, a score model with exact fractional durations, and a validating MusicXML writer. (`research/10`)
- A learned per-measure rhythm repair method reports 83% perfect measures against 66% for a simple equation-based fix. (`research/10`)
- Evaluation tools: OMR-NED through `musicdiff` and TEDn through the OLiMPiC code, both MIT, both needing Python 3.12 or later. (`research/10`)
- No published work was found on rendering the output and comparing it with the scan, on LLM correction of OMR output, or on self-training for OMR. The `homr` maintainer reports that decoder confidence barely correlates with errors. (`research/10`)

### 4.7 Synthetic rendering

- Published results: simple augmentation cut real-scan error from 59.9% to 17.7% in one system; in another, removing any single augmentation cost 11 to 14 points. (`research/04`)
- Verovio renders five fonts (Leipzig, Bravura, Gootville, Leland, Petaluma). Augraphy's default paper overlay nearly erases the ink unless changed. MuseScore and LilyPond were not installed, so their label routes are documented only. (`research/04`)

## 5. Experiments run in the planning session

### 5.1 Label extraction from renders (`spikes/label_extraction/`, `research/13`)

Works. Renders with Verovio 6.4.1 and computes each symbol's box from the drawn geometry.

- Boxes: mean edge error 0.27 px at 300 dpi on 7,921 labels; 99.3% within 1 px on every edge.
- Staff positions: measured and pitch-plus-clef agree on 9,829 of 9,829 noteheads, across 7 scores and 5 fonts. Deliberately breaking the pitch side produces disagreements, so the check is meaningful.
- Verovio's own bounding boxes are wrong for slurs and ties crossing a system break, arpeggios, barlines and text, and absent for lyrics; the prototype does not use them.
- About 2.1 pages per second per core; parallel scaling not measured.
- The first version silently missed all lyrics and tremolo strokes. Only looking at the overlays caught it.
- The planning session opened two of the overlay images and confirmed boxes and positions by eye.
- Limits: one renderer, seven scores. Positions count from the bottom line here; the plan uses the middle line as 0.

### 5.2 Verified by running code in the rendering report (`research/04`)

Verovio's bounding-box option, the id link from MusicXML notes to SVG groups (observed, not documented, so pin the version), and box-preserving augmentation with Augraphy and Albumentations.

### 5.3 Bar detection by a general vision model (`spikes/vlm_bars/`, `research/15`)

A general model should not produce the bar boxes. On 16 pages (8 scores, clean and damaged, exact ground truth):

- Haiku 5.5 found 92% of bars at a loose overlap test and 64% at a tight one; Sonnet 5.5 found 86% and 55%. On piano and single-staff pages the tight figure was 16 to 40%.
- The errors are not a fixable offset, and two identical runs agreed on bar counts for only 11 to 14 of the 16 pages.
- A 200-line classical script, tuned on the same pages, found every system and bars at 93% precision and 89% recall.
- Useful roles: counting bars per system (Haiku right on 94% of systems), reading printed text (all correct, though it also guessed labels not on the page), and listing barlines inside a system crop (right count on 63 of 64 systems). About $0.002 per page with Haiku; Sonnet cost five to seven times more with no gain.
- Limits: 172 bars per condition, simulated damage, one renderer.

### 5.4 Baseline tools on real scans (`spikes/baseline_eval/`)

Not completed. The agent was interrupted twice and then stopped because three parallel `oemer` runs exhausted the laptop's memory. The evaluation scripts are in the folder; no results exist and there is no report 14. It moves to milestone M5.

## 6. What the planning session itself verified

Most findings above come from research agents' reports. The planning session directly checked only these: the `codex` access error (section 8), two label-extraction overlays, the memory incident, the repo's visibility and push access, and that the files pushed contain no email address or home-directory paths.

## 7. Open questions

- Do single-bar cells beat whole-staff strips? Untested anywhere; compared in M3.
- Is the symbol vocabulary enough to rebuild a score (voices, tuplets, cross-staff notes)? Answered by the M2 round trip.
- How good are existing tools, and copisteria in particular, on our pages? M5.
- Can Haiku assign text roles reliably, and is asking it narrow questions about a flagged cell useful? Reading text was tested; roles and flagged-cell questions were not.
- Can an existing annotation tool serve as the review tool? A short look is part of M1.
- Is a second renderer needed for engraving variety? Decide from real-scan errors.
- Should the owner ask IMSLP for research access to a large unlabelled pool? The owner's call; not needed before M5.
- Cluster hardware: GPU type and count are not yet known.

## 8. Environment notes

- **`codex` and Astra 6.2.** On the laptop, `codex` (codex-cli 0.153.4) was logged in with a ChatGPT account that could not use `gpt-6.2-astra`: the API answered "not supported when using Codex with a ChatGPT account". The owner intends to log in again with access. The owner refers to the `codex` CLI as "claudex".
- **Claude Code on the laptop** ran inside the VS Code extension; there was no `claude` command on the PATH. One experiment used the extension's bundled binary and spent roughly $7 to $11 of the owner's usage.
- **The laptop** is an 18 GB Apple Silicon machine that was nearly out of disk. Its session scratch directory holds 3.8 GB of temporary experiment files that can be deleted; nothing in it is needed.
- **Not installed on the laptop:** MuseScore, LilyPond, `uv`, an SVG rasteriser on the PATH. The cluster environment must provide Python 3.12 or later, Verovio, a rasteriser (`resvg` worked best in the experiment, after two patches described in `research/13`), and Ultralytics.

## 9. What the owner needs to provide

1. Claude Code installed and logged in on the cluster.
2. `codex` installed and logged in on the cluster with access to `gpt-6.2-astra`.
3. A Hugging Face login on the cluster, for the two gated real-scan sets.
4. GPU type and count, or permission for the session to inspect the cluster and find out.
