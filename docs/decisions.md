# Decisions

The owner's decisions, newest section last, each with its date and what it changes. Agents read this file before they plan work; a decision here overrides `PLAN.md` where the two differ. The words in quotation marks are the owner's.

## 2026-12-04, during milestone M0

Data and cluster.
- All data lives on `/nvmestore` on the `delta` partition ("lets put all on nvmestore").
- Scorista may hold 4 GPUs on `delta` for now.
- Training logs stay on the forge W&B host, entity `ai_ecg`, project `scorista`.

Use of the project.
- "It is personal, i do not intend to share anything, and even if we did later, it would be non commercial open source project". Non-commercial data may therefore be used for training; attribution and share-alike apply if anything is ever shared.

Split.
- One fixed split into train, validation and test, by work, never by page; each part mixes eras.
- Real scans: validation is Haydn Op. 76 No. 2 and Dvořák Op. 51 (70 pages); the sealed test, scored once, is Elgar Op. 83, R. Strauss Op. 2, Schubert D. 810, Beethoven Op. 18 No. 1 and the Grosse Fuge (182 pages). The sealed works are never opened, rendered for training, or used to steer anything.
- Rendered data: the other quartet scores, split by score, about 90% train and 10% validation, in proportion per composer. Other works by composers of the test set may be used for training.
- Status: "confirmed for now".
- The owner will download the seven original scans by hand from IMSLP for a full-resolution test; no script fetches from IMSLP.

What counts as correct.
- An exported bar is correct when both the printed notation and the sound match ("maybe both for now and we can relax it later").
- No fixed number of flagged bars per page: the app shows everything and highlights the bars that the checks find problematic.

The app.
- It runs locally on the owner's Mac. Design: "simple, yet very aesthetically pleasing", light mode by default with a dark mode, no slogan or filler text, not the default look of AI-made interfaces. Details in `docs/viewer-design.md`.
- The model's output is "the ansatz that we can accept or fix manually and export": the owner corrects proposals in the app before export.
- The page counter counts the pages of the opened bundle ("1 / 3"), not the pages of the full score.

Stage file formats of M1. All five changes proposed by the plan critiques are accepted:
1. The symbol file holds only what a model can see; information that only the score knows (which fragments form one slur, voices, onsets) goes to a separate file that only the evaluator reads.
2. Beams and stems are stored stroke by stroke with their endpoints, not as one box per beam group.
3. The layout file carries a map from the visible rows of each system to persistent instruments, and from visual cells to bar numbers.
4. One end-to-end example page with all stage files is built before the parallel tasks start, and every task tests against it.
5. Every rendered cell records all generator settings that produced it and one row of attributes.
The other nine proposed plan changes in `docs/critiques/RESPONSE.md` are still open.

First detector training.
- Start it before the M0 gate, with W&B logging, a `main` section for headline scores, sample images with boxes about every 1000 steps, and diagnostics per symbol group for future runs.
- The run with the dataset's own classes broke and is dropped ("Drop it"); the run that reads the staff position as part of the class continues.
- Reader input version 2 is parked in `TODO.md` ("lets wait for this").

Process.
- Stop after each milestone "for my approval / questions / decision making". M0 is finished; M1 waits for the summary of the layout study and the owner's approval.
- Updates to the owner: fewer and slower; one summary per topic rather than one message per agent report.

Open on this date: whether the reader's input is one bar or a staff strip, and when to test it; the remaining nine plan changes; three app details (the red for a disagreeing notehead, overlay line width at high zoom, trackpad and title-bar behaviour on the Mac).

## 2026-12-04, M0 gate

- M0 is approved and M1 starts ("Yeah please do"), beginning with three steps in order: the split file, the stage file formats, one end-to-end example page. The parallel M1 tasks start after these exist.
- The data part of the layout model (layout labels from the generator, the four generator gaps named in `docs/layout/README.md`, scan damage that moves labels with the pixels) is part of M1. Training the layout model stays after the rendered pages exist.
- Working design for the layout model, from the five reports in `docs/layout/`: a YOLO26 detector for coarse boxes (system, staff, bar, bracket, text blocks by kind), then a line fit for the five staff lines, then barlines confirmed by a vote across the staves of a system. The alternative for the exact lines, a pixel-level network, is tried only if the line fit fails on real scans.
- Reader input: test single bar, single bar with margin, two-bar sliding window and staff strip on generator data; the owner does not consider this a major question.

## 2026-12-04, M1 formats

- Slurs and ties are one class, `curve`: the model reports a curved line, and the rules decide which it is (same pitch at both ends is a tie). General rule for classes: two marks that look different have different classes; two that look the same have the same class wherever they occur.
- The hidden answer file (`truth.json`) may be read by the evaluator, by the data tools that decide which training data to make more of, and by the app when it shows ground truth. No model and no assembly or stitching stage reads it.

## 2026-12-04, training data

- Scan damage is applied on the fly in the data loader, fresh for every sample in every epoch, not baked into the training images ("this should be done MUCH faster, it can be probably done ON the fly as part of dataloader"). Training pages are stored clean. Validation sets stay fixed and baked with a fixed seed, so that curves are comparable. Rendering a page stays an offline step.

## 2026-12-04, first layout run and the first goal for the app

- The first layout training run is without scan damage ("layout run should be without damage please"). Random rescaling of pages stays, since it is resolution and not damage. Damage stays available as an option for later runs.
- First goal for the app: see the models' predicted boxes in the app, on test or validation pages that are reasonably close to the training data ("not some random ugly scan"), and also on a real scan, so that both can be compared ("maybe we can show both"). A MusicXML export is not the first goal.

## 2026-12-04, first end-to-end look

- Before further analysis, run both models (layout model and symbol reader) on pages and show the result in the app against the correct labels, with the correct labels as a layer that can be switched on and off ("GT should be toggleable so I can see that against"). Real scans have no box labels; for them the app shows the clean engraving of the same page from the dataset as a reference picture.

## 2026-12-05, training with scan damage

- The scan damage as shown on the damage page is accepted for now ("Yes looks good fine for now").
- Symbol reader: damage is drawn in the data loader. Mix per training strip: clean 20%, black-and-white scan (`engraved_inked_full`) 50%, grey low-resolution scan (`engraved_inked_low`) 20%, generic (`scan_low`) 10%.
- Layout model: print damage is applied offline, several versions per page, stored at the layout resolution; geometry stays fresh in the loader. This amends the 2026-12-04 decision for the layout model only, because the print steps need about 30 px per staff space and the layout model sees about 9.
- Validation is reported separately for clean strips and for each damaged version with fixed seeds ("not just clean"), plus the real validation pages compared with their MusicXML every 10 epochs.
- The 22 scores of the quartet render that need new classes or format changes are left out for now.
- Visual inspectors check labels and damage before a run starts. The reader run and the layout run may start without a further question once their data pass the inspection.

## Open, to decide with the owner (noted 2026-12-06; nothing here is decided or started)

The owner asked to write these down and to discuss them later ("this is a decision for tomorrow"). No training run starts and the sealed test works stay closed until he decides.

- A new reader run with one box per beam line and with articulation classes. Reason: on the 70 real validation pages the largest remaining rhythm error is two beams read as one (220 part-bars), and articulations differ in 358 part-bars. Related items already noted in `TODO.md`: refit the inked damage presets on the 30 px renders, ignore regions that grow with the ink, repeat dots.
- The tie-or-slur rule in the score step. Reason: 327 part-bars differ only in a tie; the stitcher decides tie against slur with its own thresholds and overrules assembly.
- The sealed test works, opened once, for an honest number. Reason: all real-scan numbers so far come from the two validation works (Haydn Op. 76 No. 2, Dvořák Op. 51), which were also used to fit the damage and the assembly rules.
- Smaller open points: the GitHub setting that lets the workflow create release pages (Settings > Actions > General > Workflow permissions); the PyMuPDF licence (AGPL) if the app is ever distributed; whether the correction mode comes back into the app.

## 2026-12-06: sealed-work guard and the pilot folders

The owner decided: the sealed-work guard (`scripts/scan_look/realguard.py`) may also open the MusicXML of the pages of the two validation works (the files the manifest names, nothing else). The sealed test works stay closed as before. This lets the end-to-end comparison on the real validation pages run.

The owner decided: the two pilot folders `tmp/v3/gen-orch/pilot-01` and `pilot-02`, which hold six sealed orchestral movements, are not deleted. They stay out of training, evaluation and inspection.

## 2026-12-06, evening: the night's work

The owner decided: if the visual inspection of the training strips finds a label error with a clear cause, it is fixed with a test and reader run 3 starts without a further question. The run waits for him if an error has no clear cause, touches more than about one strip in twenty, or if a kind of score fails its audit after the full render.

He asked for a study of a second layout run with more music, with the bars as the measure, and for an in-depth design of a correcting editor for the next app version (select a bar, go bar by bar, change or draw marks, redraw bar boxes, ask for a re-read of a bar). The design is a document and a mockup; nothing of it is built before he has seen it. Side work on its own branches: better automatic marks for doubtful bars, instrument names for the parts, a study of the tie-or-slur rule.

Open, found on 2026-12-06 by the layout study (`docs/layout/run2.md` on branch `l2/layout`): the first layout training set was built before the splits for songs and orchestral works existed. It holds 89 training pages from ten orchestral movements that were sealed later, and 86 pages from ten movements that are now validation. The layout model has therefore seen pages of those ten sealed movements; the symbol reader has not. The owner decides whether those movements stay in the sealed test for the reader only, or are replaced.

Open, 2026-12-07: the branch `night/orch-parts` (parts across pages of an orchestral score; reviewed, ready to merge) rests on the reader of printed instrument names, which bundles a small third-party text-recognition model (Latin PP-OCRv5 as an ONNX conversion, Apache 2.0 stated on its page, converter unnamed; `docs/stitch-part-names.md` on the branch). The owner decides whether that model may go into the app as it is, or after converting the original weights ourselves. Until then the branch stays unmerged.

## 2026-12-07, morning

The owner decided: the project stays private for now. The text-recognition model for printed instrument names (Latin PP-OCRv5 as the third-party ONNX conversion, Apache 2.0) is bundled as it is; the branch with the parts across pages is merged. If the app is published later, the licence notes of that day apply: PyMuPDF and the Ultralytics-trained models are AGPL, so a permissive release needs replacements.

The owner decided (2026-12-07): the first user of the correcting editor is a player who wants the right notes. Notes, rhythm and playback come first; edition-quality signs (every articulation, slur and text) and training-data export are later steps. Design: `docs/app/editor-v2/README.md` on branch `night/editor-v2`.

## 2026-12-07, generality

The owner does not want rules fitted to single examples; the Shostakovich excerpt he supplied is a check only and is never tuned on. He will supply public-domain scans for a real test across kinds; the orchestrating session gives him the links. Parked by him, to be raised again later: the small step "laws of notation and abstaining" (refuse an invalid time signature; keep the page order and ask when the mapping of staves to instruments is uncertain). The joined study is `docs/general/README.md` on branch `night/general`.

The owner decided (2026-12-07): orchestral scores are handled in the assisted way in the next version. The app proposes the structure (which staves form a system, which staff is which instrument); where it is unsure it changes nothing and asks, and the user confirms or corrects once. Quartets, piano music and songs stay automatic.

The owner left the design of "unsure" to the orchestrating session, with one condition: it must be a switch, so that the automatic behaviour can be restored in the app. Chosen: the first version asks in three cases that need no tuned number (two mappings of a system's staves fit equally well; a printed label could not be read; a system shows fewer staves than the instrument list and no label decides which). A calibrated probability with a threshold from a target error rate follows once real pilot pages exist to set it. The app gets a setting "Instrument rows: ask when unsure / decide automatically"; "automatic" is today's behaviour, unchanged. Not built yet.

The owner approved the build of the editor's first version with the assisted mode for orchestral scores (2026-12-07). It is built on branch `ed/main`; the contract is `docs/app/editor-v2/BUILD.md` there. No release and no merge into main before he has tried it.
