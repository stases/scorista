# Plan critiques: summary and orchestrator's response

Milestone M0, 2026-12-04. Two Astra 6.2 agents attacked the plan independently: [critique A](critique-a.md) (focus: data, detector, evaluation; 15 points) and [critique B](critique-b.md) (focus: assembly, order, workflow; 13 points). Nine of the points appear in both, which leaves 19 distinct points. They are grouped below by what they would change.

How to read the labels. "Verified by the agents" means the agent ran something or opened the source; the orchestrator did not repeat it unless stated. "Response" is the orchestrator's judgement, not a measurement. Nothing here changes `PLAN.md`; the proposed changes at the end wait for the owner.

## Summary table

| # | Point | Raised by | Shows at | Response |
|---|---|---|---|---|
| 1 | The spike's scorer gives a reversed melody a perfect score; "exact bar" is undefined | A2, B1 | M2 | Accept |
| 2 | M5 can train and tune on the works it is tested on; no train/test split exists | A1, B4 | M1 | Accept |
| 3 | M2 can pass by using renderer IDs that a detector never has | A4, B2 | M1 | Accept |
| 4 | A bar crop cuts ties, slurs and beams; the crop format is fixed before it is tested | A5, B2 | M1 | Accept in part |
| 5 | One box per beam group loses the information that sets note durations | A9, B3 | M1 | Accept |
| 6 | The M2 target covers only single-voice bars | A13, B3 | M2 | Accept |
| 7 | The "flags fire on 95% of damaged cells" target is passed by flagging everything | A10, B8 | M2 | Accept |
| 8 | The first real-scan check comes only at M5; real symbol labels exist (RealScores) | A3, B9 | M3 | Accept in part |
| 9 | The baseline comparison is undefined until M5; the spike harness tests a different task | A14, B13 | M5 | Accept in part |
| 10 | Matching a bar to its MusicXML does not make its boxes trusted labels | A11, B7 | M5 | Accept, at M5 planning |
| 11 | Row-to-instrument mapping is needed by M2 but built in M4; layout targets ignore it | A12, B6 | M2, M4 | Accept |
| 12 | Position as class can lower notehead recall; clamping far ledger notes makes the flag ambiguous | A7, A8 | M1, M3 | Accept in part |
| 13 | A dataset-level licence line is too coarse for training, bundles and release | A6 | M0 | Accept; needs the owner |
| 14 | OpenScore download does not prove the renderer can read the scores (MuseScore absent) | A15 | M0 | Check now |
| 15 | The Mac viewer has no acceptance test on the owner's Mac | B5 | M1 | Accept |
| 16 | Storage: bulk data on one node, long training on another | B10 | M3 | Settled by the owner's decision, with one consequence |
| 17 | 15 agents do not mean 15 GPU jobs; arrays compete with the owner's other work | B11 | M3 | Accept |
| 18 | Cross-review on isolated branches can approve stages that do not fit together | B12 | M1 | Accept |
| 19 | Factual mismatches in `HANDOFF.md` | A, B audits | now | Accept; corrections listed below |

## The points, with evidence and response

### 1. The scorer and the meaning of "exact"

Both agents ran `spikes/baseline_eval/evaluate.py` on a one-bar reference (C4 D4 E4 F4) and its reversal (F4 E4 D4 C4). The scorer returned note F1 1.0 and exact-measure rate 1.0. An invented extra part also left the score at 1.0. The cause: the scorer compares bags of (pitch, duration) and ignores onset order and surplus staves. `musicdiff` in its default setting ignores voice and chord membership.

Response: accept. Two independent runs agree, and the mechanism is plain from the code. The spike scorer is reference code and was never meant to become the M2 harness, but the plan's M2 exit criterion ("99% of bars round-trip exactly") does not say what "exactly" compares, so the gap is in the plan. Proposed change: the first M2 deliverable is a written definition of an exact bar (part, bar, onset as an exact fraction, written pitch, duration, rests, chord membership, voice up to consistent renaming, tie and slur endpoints) plus a mutation suite the evaluator must pass before any milestone uses its numbers: the reversal, a voice swap, a missing tie and a surplus part must fail; an equivalent re-encoding must pass. OMR-NED is reported next to it for comparison with other work.

### 2. Train/test separation

M1 renders about 100 OpenScore quartets, M2 debugs rules on them, M5 scores the 252 LEGATO quartet pages, and the M5 pseudo-label loop fine-tunes on cells from those same pages. The LEGATO pages come from OpenScore. `research/11` section 5(a) already asks for a hold-out; the plan has none. Neither agent measured the actual overlap.

Response: accept, and treat it as the most important structural change. It costs little now and cannot be repaired after M5. Proposed change: before the M1 scores are chosen, join the LEGATO page names to OpenScore work IDs and freeze a split by work (not by page) into three pools: development (rules, inspection, pseudo-labels), adaptation (fine-tuning), and a sealed test pool that is scored once. The split file lives in the repo and its IDs travel with every render and crop. PDMX near-duplicates of test works are excluded in M3. Owner's question: how many of the 252 pages may leave the headline number to serve as development and adaptation data.

### 3. Renderer information leaking into M2

The generator knows which SVG group belongs to which MusicXML note, which voice a note is in, and which two fragments are the same slur. If the M2 input carries these IDs, the round trip can succeed with information no detector produces.

Response: accept. This is the main way M2 could give a false pass. Proposed change for M1's format: the symbol file holds only what an inference stage promises to emit (class, geometry, position, visible continuation evidence), with fresh opaque IDs in shuffled order. Source IDs, voices, onsets and partner links go into a separate evaluator-only file. The M2 round trip must give the same output after IDs are relabelled.

### 4. What a bar crop cuts off

`research/13` counted 54 slurs and 36 ties that extend beyond even a whole-measure crop on its first-page sample (three fonts, a small score sample), and a four-space vertical margin still clipped beams, stems and octave lines. The plan fixes the cutter in M1 and compares cells with strips only in M3.

Response: accept in part. The cell stays the unit of output: that is the owner's design decision and neither critique brings a measurement against it. What changes is that the reader's input need not equal the tight cell. Proposed change: the M1 cutter produces crops with a configurable context margin and a reversible map back to the page, with one owning cell per symbol; spans that leave a cell are recorded as fragments with a visible endpoint and an "unresolved" state. The tight-versus-padded-versus-strip comparison stays in M3, at equal staff-line spacing so that context is not confused with resolution. Not accepted: moving that comparison before M1, since it needs a trained reader.

### 5. Beams

The spike labels a whole beam group with one box. A group with a partial second beam (an eighth and two sixteenths) then has no record of which stems the second beam reaches, and that is what sets the durations.

Response: accept. The fix is cheap at the source because the generator has the polygons. Proposed change for M1: beam segments are stored per stroke with endpoints, stems with endpoints, in staff-space units. Whether the detector later predicts strokes, masks or boxes is the M3 thin-shape question; the ground truth must not lose the information first.

### 6. The M2 target is too narrow

"99% on single-voice staves" can pass with no working two-voice logic, tuplets, pickups or transposition, though the task table promises them.

Response: accept. Proposed change: M1 produces a coverage table (how many works and bars contain each promised behaviour: two voices, clef change, tuplet, pickup, grace note, transposing part, multi-bar rest, hidden staff), and M2 reports exact bars per feature with its count. A feature with zero examples cannot pass. The 99% single-voice target stays as one row.

### 7. The flag target

A check that flags every cell fires on 100% of damaged cells. The target has no false-alarm side. Some errors (two equal-length notes swapped, one chord note dropped, a changed accidental) pass all four planned checks.

Response: accept. Proposed change: report flag recall on damaged cells together with the share of clean cells flagged and the share of unflagged cells that are still wrong, per kind of damage. The owner sets the review budget (cells per page). This also tells us honestly which errors the checks cannot see.

### 8. Real scans earlier

The plan first meets a real scan in M4 (layout) and M5 (pipeline). Critique A points to RealScores (self-reported: 12,553 manual symbol boxes, 61 classes, 12 to 14 printed pages; baseline detector AP 87.6% on synthetic against 36.0% on real pages). `HANDOFF.md` says no such data exists; that statement is wrong (see point 19).

Response: accept in part. The synthetic-first order is a made decision and stays. A small real development panel alongside it is cheap and catches a missing class before M5. Proposed change: fetch RealScores in M1 after checking its terms (not verified: licence and whether positions are labelled) and use it as a detector benchmark at the first M3 checkpoint. Not accepted for now: hand-labelling cells on development quartet pages before M1; that is review-tool work and fits better once the viewer exists.

### 9. Baselines earlier

`research/14` is an empty shell. The spike harness scores ten piano systems, not quartet pages, has no Audiveris adapter, and picks one part per score. Tool rankings in `research/07` flip between scoring protocols.

Response: accept in part. Proposed change: when the M2 evaluator exists, run one baseline tool on one development quartet page through Slurm, end to end, to prove the input format, part mapping and failure handling. Freeze tool versions, settings and the rule that a failed page counts as a failed page. The full comparison stays in M5.

### 10. Pseudo-labels

A cell that reads the same as its MusicXML bar can still be the wrong cell (two adjacent bars of rests) and its boxes can still be wrong.

Response: accept; it shapes M5, which is planned in detail at the M4 gate. Recorded so that the M5 loop includes an audit of accepted and rejected cells by eye and uses only the development and adaptation pools from point 2.

### 11. Row-to-instrument mapping

M2 carries clef and key along a staff across systems, which needs to know which row is which instrument when a resting part is hidden. The mapping is built in M4. The M4 targets (bar count, barline position) cannot see a swapped row or a bad staff-line fit.

Response: accept. Proposed change: the M1 layout format carries a map from visible rows to persistent parts and from visual cells to bar numbers (a multi-bar rest is one cell and several bars); M2 uses the perfect map; M4 adds targets for row identity and for staff-line fit error in staff spaces.

### 12. Position classes and the ledger clamp

In the one controlled study (476 notes, handwritten, one seed) the position-as-class detector found 93.3% of noteheads against 98.9% for type plus geometry, and a missed head cannot be rescued by the geometry check. A clamped class says only "beyond the range", so a disagreement flag there is ambiguous.

Response: accept in part. Position obtained twice is a made decision and stays. Proposed change: ground truth always stores the unclamped position; M3 compares three class designs on the same data (type × position, type only, type × line-or-space) by correct type and pitch per reference notehead, not per detected one. The compare is an M3 experiment, so no decision moves.

### 13. Licences per use

Found in M0 by the fetch agents and confirmed here: AudioLabs v2 annotations are CC BY-NC-SA 4.0 (non-commercial, share-alike) and 80 of its 940 page images are "provided by kind permission of Carus"; the layout detector's code is MIT but its checkpoint states AGPL-3.0; PDMX's "no licence conflict" flag rests on uploader metadata.

Response: accept. The manifest gets a column per use (evaluate, train, show in a review bundle, send to a hosted model, redistribute). The orchestrator cannot fill in the owner's intent. Owner's question: is this project personal and non-commercial, and will weights or review bundles be shared with others?

### 14. Can the renderer read OpenScore?

Critique B counted the upstream quartet repository: 122 `.mscx`, 74 `.mscz` and 196 `.mxl`. If the 196 MusicXML files load in Verovio, no MuseScore is needed.

Response: check now, inside M0. The OpenScore fetch agent was asked to count formats; the generator port can render one real quartet from the fetched `.mxl`. Reported at the M0 gate.

### 15. Acceptance test on the owner's Mac

The M1 exit criterion says the viewer "opens" the renders, which a Linux build can satisfy.

Response: accept; it matches the owner's request of 2026-12-04. Proposed M1 exit test: the owner downloads one bundle, moves it, starts it offline with the documented command, zooms into a ledger-line note and a tie at a system break, and clicks from a cell crop back to the same mark on the page. Bundle size is reported. Owner's question: macOS version, and which runtimes may be assumed (a browser only, or Python).

### 16. Storage

The critique was written before the owner's decision of 2026-12-04 to put all data on `/nvmestore`. That settles where data lives. Its consequence stands: every job that reads data runs on `delta`, so training cannot use `all6000`, and scorista shares the 8-GPU, 8-job limit on `delta` with the owner's other projects.

Response: recorded in `docs/cluster.md`. Before M3, measure the size of one render shard and project the total.

### 17. GPU budget

Response: accept. The orchestrator keeps one submission budget for `delta`, counts the owner's other jobs first, throttles arrays, and sizes batch and trial count from one measured training step. Already hit in M0: the `all` partition's limit of 8 running jobs queued the fetch jobs.

### 18. Cross-review and integration

Parallel branches with private fixtures can each pass review and still disagree on coordinates or ownership. Astra's work arrives uncommitted, so a branch diff alone can miss files.

Response: accept. Proposed change for M1: the format owner and one consumer land one small end-to-end fixture (one page, all stage files) before the parallel tasks start, and every task tests against it. The orchestrator commits the full change set of an Astra agent before review (done in M0) and runs the combined tests after each merge.

### 19. Corrections to `HANDOFF.md`

| Statement in `HANDOFF.md` | What the audits found |
|---|---|
| 4.1: no per-symbol boxes on real printed scans anywhere | Wrong. RealScores has them (self-reported 12,553 boxes). The true gap is boxes with staff positions and paired MusicXML. |
| 4 and 5.4: fourteen reports, no report 14 | Fifteen files exist. Report 14 holds a title, a setup paragraph and the literal `__RESULTS_PLACEHOLDER__`. "No results" is correct. |
| 4.1: DeepScoresV2 has 136 classes, positions checked on about 560,000 annotations | The Zenodo record says 135 classes; the data holds 136 category IDs, 115 of them used. The position convention was fitted on 10,809 noteheads, not 560,000. M0 fetch: all 356,686 noteheads carry a position. |
| 4.1: PDMX has 254,077 MusicXML scores | 254,077 rows; 42 have no MusicXML; 222,856 without licence conflict. The 14.4 GB includes 9.6 GB of PDFs; the MusicXML archive is 1.9 GB. |
| 4.3: small-object accuracy 27.3 to 36.0 from 640 to 1280 px; YOLO 87.4 against RF-DETR 60.6 on small symbols | The first is a COCO result. The second is overall mAP50 on 73 MUSCIMA++ classes with different input handling, not small symbols only. Neither shows the best resolution for printed bar crops. |
| 4.5: measure boxes fall from 0.954 to 0.25 | Different denominators. Like for like, staff-measure mAP falls from 0.930 to 0.249. The conclusion stands. |
| 4.6: both evaluation tools need Python 3.12 | Only `musicdiff` does. The OLiMPiC TEDn code lists Python 3.8 and 3.10. |
| 4.1: OpenScore repositories hold fewer files than claimed | For quartets the count depends on the format: 122 `.mscx`, 74 `.mscz`, 196 `.mxl` upstream. |

Confirmed as stated: the LEGATO page counts and licence, the 87.6% against 90.3% study (with its limits), the augmentation result (for one system and metric), the label-extraction totals, and the Haiku bar-count figure (120 of 128 system observations).

These corrections are not applied to `HANDOFF.md`, which is a record of the planning session. They are recorded here.

## Proposed changes to the plan, for the owner to accept or reject

None of these reopens a decision in `PLAN.md` section 1. They change exit criteria and add tasks.

| Milestone | Change | From point |
|---|---|---|
| Before M1 | Freeze a split by work into development, adaptation and sealed test pools | 2 |
| Before M1 | Render one real OpenScore quartet from its `.mxl` | 14 |
| M1 formats | Inference-visible fields only in the symbol file; source IDs in an evaluator-only file | 3 |
| M1 formats | Per-stroke beams and stems; span fragments with an unresolved state; unclamped positions | 4, 5, 12 |
| M1 formats | Row-to-part map and cell-to-bar map in the layout file | 11 |
| M1 start | One end-to-end fixture lands before the parallel tasks | 18 |
| M1 exit | Coverage table of notation features; viewer test on the owner's Mac | 6, 15 |
| M1 data | Fetch RealScores after checking its terms; manifest gets per-use licence columns | 8, 13 |
| M2 start | Definition of an exact bar and a mutation suite for the evaluator | 1 |
| M2 exit | Exact bars per feature; flag recall with false-alarm rate and residual error | 6, 7 |
| M2 | One baseline tool on one development page, end to end | 9 |
| M3 | Compare three class designs per reference notehead; compare crops at equal staff spacing | 4, 12 |
| M4 exit | Row identity and staff-line fit targets | 11 |
| M5 | Audit accepted and rejected pseudo-labels; score the sealed pool once | 2, 10 |

## Questions only the owner can answer

1. Is the project personal and non-commercial, and will weights, review bundles or scans be shared with anyone? (Sets what AudioLabs and similar sets may be used for.)
2. May part of the 252 real quartet pages be reserved for development and fine-tuning, with the headline number on the rest?
3. What counts as a correct export: the printed notation, correct playback, or both?
4. Which macOS version, and may the viewer assume Python, or only a browser?
5. How many flagged cells per page are acceptable to review?
