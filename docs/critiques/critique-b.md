# Critique B — what would invalidate the first accuracy result?

## Ranked findings

The likelihood and cost ratings below are my judgements about following the plan as written. “First shows” names the earliest gate at which someone could demonstrate the failure. Reported measurements belong to their authors unless I identify a check I ran.

### 1. The available scorer gives full credit to a melody played backwards.

**Verified.** I ran the baseline evaluator on two in-memory MusicXML scores. Each had one violin, one 4/4 bar and four quarter notes. The reference was C4 D4 E4 F4 and the prediction was F4 E4 D4 C4. It returned `F1_pd=1.0`, `exact_measures=1.0` and `dur_ok=1.0`. It counts pitch-duration multisets, chooses the staff mapping that maximises matches, and omits surplus staves from precision. M2 promises a new scorer, but its 99% gate leaves “exact” unspecified. The standard musicdiff configuration also ignores voice and chord membership. [Plan, M2 and M5](../../PLAN.md) · [Spike evaluator, metric definitions](../../spikes/baseline_eval/evaluate.py) · [musicdiff CLI options](https://github.com/gregchapman-dev/musicdiff#usage)

**Inference and judgement.** A passing round trip could preserve all four notes while getting every onset wrong. Likelihood high if spike metrics are reused. Cost critical because every later model comparison inherits the error. **First shows at M1**, when defining an event.

**Plan change.** Make the first M2 deliverable a tested definition of an exact bar. Compare part, logical bar, rational onset, written pitch, duration, rest, chord/voice membership and incident span endpoints. Allow a consistent renaming of voice IDs. Require the reversal, a local voice swap, a missing tie and a surplus part each to fail, and an equivalent chord serialization to pass. Publish conventional OMR-NED separately for external comparison.

### 2. A staff-bar crop loses evidence for a tie or slur, while the generator can accidentally give the stitcher the answer.

**Verified.** In report 13's three-font first-page sample, 54 slur labels and 36 tie labels extended horizontally beyond even the **whole-measure** crop. Its system continuations carry the original renderer ID in a class token. Spike JSON exposes those IDs. M1 asks for ownership and open ties/slurs, while the two M2 staff-state and stitching briefs both claim ties across bars. A tie affects sounding duration as well as printed notation. [Report 13, “Measures, staves, systems, crops” and failure 3](../../research/13-spike-label-extraction.md) · [Label spike, JSON fields](../../spikes/label_extraction/README.md) · [Plan, M1–M3](../../PLAN.md) · [MusicXML tie notation](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/tied/)

**Inference and judgement.** Clipping two curves between the same chord columns can leave multiple plausible partners. Joining on a shared renderer ID would conceal that ambiguity until inference. Likelihood high, cost critical once crops and labels have been generated at scale. **First shows at M1.**

**Plan change.** Keep the cell as the delivery unit and give one stitching owner responsibility for resolving spans. Specify page-coordinate curve fragments with visible endpoint, direction, boundary and candidate anchors, plus an unresolved state. Keep gold partner, parent and voice IDs in the evaluation data. Test the same passages with randomised opaque IDs and identical notehead scale under tight crops, overlapping crops and staff strips. Decide the required reading context from exact endpoint-pair recall, duplicates and unresolved spans, stratified by bar, system and page break. This directly tests the independence assumption in plan §1.

### 3. The rhythm gate can pass while the assembler has learned neither beamed durations nor two-voice timing.

**Verified.** The spike labels an entire beam group with one box, including groups with multiple beam lines. M1 checks that every primitive belongs to a label. M2 promises two voices, but its numerical exit criterion covers only single-voice bars. Report 10 describes joint voice/onset decoding and reports 65.9% perfect measures for a linear-equation approach versus 83.0% for guided search on a rendered test set. Report 07 identifies implicit tuplets as a recurring error across tools. [Report 13, failure 9](../../research/13-spike-label-extraction.md) · [Report 10, A.1–A.2](../../research/10-assembly-evaluation-verification.md) · [Report 07, §4](../../research/07-existing-omr-tools.md) · [Plan, M1–M2](../../PLAN.md)

**Inference and judgement.** A group box can enclose an eighth-note beam and a local sixteenth-note hook without saying which stems the hook reaches. A beat-sum constraint cannot distinguish exchanging two equal-duration notes between voices. Enforcing a full bar per voice can also invent rests in a pickup or a partial second voice. Likelihood high, cost high. **First shows at M1.**

**Plan change.** Move one difficult two-voice bar through M1 and M2 before batch rendering. Preserve beam levels, segment endpoints and stem candidates, then decode voice, chord, onset and duration together in exact fractions under the active meter. Add separate gates with counts for shared heads/opposing stems, partial voices, pickups, grace notes and explicit/implicit tuplets. Score equivalent voice renumberings consistently and flag genuine ambiguities. A category with zero examples cannot pass.

### 4. M5 can train on the very works and scans used to claim it beats the baselines.

**Verified.** M1 renders roughly 100 OpenScore quartet scores. M5 scores all 252 LEGATO quartet pages, then proposes keeping bars that match their known XML and fine-tuning on them. The dataset card identifies OpenScore as the source, pairs a scan and render per page, and supplies a composition/page identifier. Report 11 explicitly calls for keeping the synthetic versions of evaluation works out of training. I did not establish the actual overlap between planned selections. [Plan, M1, M3 and M5](../../PLAN.md) · [Report 11, §5(a), hold-out hygiene](../../research/11-imslp-datasets.md) · [LEGATO quartet data card](https://huggingface.co/datasets/guang-yang/OpenScore-StringQuartets)

**Inference and judgement.** Page splits allow neighbouring pages, re-engravings and font variants of the same movement on both sides. Selecting fine-tuning examples by reference agreement on test pages spends the test set. Likelihood high, cost critical because an independent headline number would require new held-out music. **First shows at M0**, before choosing the M1 scores.

**Plan change.** Freeze a work/edition split manifest in M0, propagate its IDs to crops and renders, and check PDMX duplicates against it. Reserve a real development pool for inspection, alignment and pseudo-labels. Run the final pipeline and frozen baselines once on the same untouched works, with failed pages in the denominator. If the owner wants all 252 pages as the public comparison, source adaptation pages elsewhere.

### 5. The viewer can meet its cluster-side build gate without ever opening the owner's score on their Mac.

**Verified.** Plan §1 requires a downloadable viewer and later editor using local files. M1 specifies build/start commands but its exit criterion only says the viewer opens the renders. The handoff records an 18 GB Apple Silicon Mac with 527 MB free during planning. Report 13 measured 337 KiB per page PNG before crops, overlays and metadata. Current Mac free space and installed runtimes are unknown. [Plan, §1 and M1](../../PLAN.md) · [Handoff, §§3 and 8](../../HANDOFF.md) · [Report 13, “Speed”](../../research/13-spike-label-extraction.md)

**Inference and judgement.** A Linux-built native dependency, cluster-absolute image path or externally loaded asset can break the only viewer that counts. Shipping every font and precomputed crop makes even a small review unnecessarily expensive. Likelihood medium-high, cost high because the owner loses both inspection and milestone sign-off. **First shows at M1.**

**Plan change.** Make an actual Mac trial the first M1 viewer deliverable. Build one selectable score into a relocatable bundle with local assets, a versioned manifest, page images and cell-to-page transforms. Record download and unpacked sizes. Have the owner move the unpacked folder, disconnect, launch with the documented command, inspect a ledger note and a boundary tie at zoom, then click back from crop to the same page mark. At the first editing gate, return one saved correction keyed to the same page, schema version and coordinates.

### 6. Row-to-part assignment happens after the first milestone that needs it for pitch and bar numbering.

**Verified.** M2 carries clef, key, time, transposition and octave lines along a staff across systems. Mapping rows when resting parts disappear is an M4 task. Report 09 notes that empty staves are inconsistently labelled and that a wrapped measure can produce two boxes. Report 13 did not test long multirests, transposing instruments or many-staff orchestral pages. [Plan, pipeline stages 4–5 and M2/M4](../../PLAN.md) · [Report 09, §§1.6 and 5](../../research/09-layout-staff-measure-segmentation.md) · [Report 13, “Which classes are easy or hard”](../../research/13-spike-label-extraction.md)

**Inference and judgement.** When the viola vanishes, a persistent row ordinal can give the cello the viola's clef. A multirest spanning four bars can advance a visual cell counter by one. Both errors can survive a duration check. Likelihood high on orchestral pages, cost high. **First shows at M1.**

**Plan change.** Put a map from visible row segments to persistent parts and from visual cells to logical bar ranges ahead of state propagation. Use perfect maps in M2 and inferred maps in M4. Gate it on a hidden/re-entering row, split bar, multirest and a transposing part with a mid-bar clef change. Check written pitch, sounding transposition and exact bar address on the first note after each boundary.

### 7. A page matched to MusicXML does not identify a scan box as a trusted training label.

**Verified.** LEGATO supplies a page scan, render, XML and filename. Its published schema contains no bar boxes. Report 01 describes over 100 hours of manual layout reconciliation for OSSQ-OMR across 93 scanned scores. A separate paper reports 12 real printed sheets with 12,553 symbol annotations, so there is a small independent source for a symbol check. [LEGATO schema](https://huggingface.co/datasets/guang-yang/OpenScore-StringQuartets) · [Report 01, “OSSQ-OMR”](../../research/01-paired-datasets.md) · [RealScores, §4](https://transactions.ismir.net/articles/10.5334/tismir.157)

**Inference and judgement.** Two adjacent rest bars can both agree with the reference after an off-by-one split. A correct note sequence also leaves the coordinates of a stem, dot or neighbour's slur unverified. Trusting only easy agreements would under-represent difficult bars. Likelihood high, cost high. **First shows at M1** on a real development page.

**Plan change.** Bring forward a small editable alignment task before M2. Map development-page cells to part and logical bars with an explicit ambiguous/unmatched option. For pseudo-label acceptance, audit a sample of accepted **and rejected** boxes and endpoints against the scan. Report coverage by difficulty and geometric precision separately from transcript agreement. Only accepted training-split labels enter M5 adaptation.

### 8. The 95% damaged-cell target rewards flagging the entire score.

**Verified.** M2 specifies recall on deliberately damaged cells with no clean-cell false-alarm target or review budget. Report 15 also observed systems with the correct count and systematically misplaced barlines. [Plan, §2 and M2](../../PLAN.md) · [Report 15, §§6.10 and 7](../../research/15-spike-vlm-bar-decomposition.md)

**Inference and judgement.** Flagging every cell achieves 100% recall. Conversely, losing an accidental or changing a slur endpoint can leave duration, staff position and count unchanged. Likelihood high, cost high for the review queue. **First shows at M2.**

**Plan change.** Gate the flags on clean controls and musically wrong examples, including onset-preserving pitch errors, balanced voice swaps, misplaced barlines and lost spans. Report error recall at an owner-chosen number of cells reviewed per page, false alarms on clean pages and the fraction of unflagged cells still wrong. Count harmless pixel perturbations separately.

### 9. M3 tests its reader on ideal crops before anyone measures the layout errors it must tolerate.

**Verified.** The accuracy ladder switches layout after training the cell reader. Report 09's out-of-domain staff-measure result is 0.249 mAP50–95 on held-out OSLiC. M4's bar-count and barline-x targets do not test local staff-line y error. The spike's VLM ground truth was system-spanning and its classical baseline was tuned on the test pages. [Plan, M3–M4 and §7](../../PLAN.md) · [Report 09, §1.4](../../research/09-layout-staff-measure-segmentation.md) · [Report 15, §§2 and 9](../../research/15-spike-vlm-bar-decomposition.md)

**Inference and judgement.** A one-half-space vertical shift can change the measured note position by one step with every barline counted correctly. The M4 drop will mix geometry, OCR, part assignment and reader sensitivity. Likelihood high, cost high if crop policy or training must be redone. **First shows at M1.**

**Plan change.** Keep the perfect-data build order and add paired evaluation inputs derived from the same development pages. Measure real crop-edge and line-fit residuals on a handful of manually checked systems. Replay them in M2/M3 and report symbol retention, staff-step errors and exact-bar loss while changing horizontal cuts, vertical fit, text and row mapping one at a time.

### 10. The proposed bulk store is invisible to the partition recommended for long training jobs.

**Verified.** The cluster inspection puts the shared-home filesystem at 39 GB free and local NVMe at 644 GB free on the single delta node, with no cluster-wide scratch. My login-shell check also showed 39 GiB available and no NVMe mount there. The storage rule reserves 20 GB on home. Report 13's 337 KiB/page implies about 32 GiB for **100,000 PNGs alone**. PDMX v9 lists a 1.9 GB MXL archive and a 225.4 MB index within the 14.4 GB release. [Cluster, “Storage” and “How to choose”](../cluster.md) · [Report 13, “Speed”](../../research/13-spike-label-extraction.md) · [PDMX v9 file inventory](https://zenodo.org/records/15571083)

**Inference and judgement.** A renderer on the default CPU partition cannot directly populate delta-local storage. An all6000 trainer cannot open those shards. Simultaneous caches, extraction and five-font renders could exhaust home well before a final-size estimate predicts it. Likelihood high at scale, cost high. **First shows at M0** when budgeting environments and fetches.

**Plan change.** Require a measured data-placement budget before fan-out. Reuse a compatible environment, take only needed PDMX assets, and measure compressed, expanded and peak working bytes for one render shard. Keep manifests and bounded shards/checkpoints on shared storage within the reserve. Either render and train together on delta or demonstrate staged, checksummed reads on all6000 with a bounded working set. Job-local RAM-backed scratch must fit the job's memory allocation.

### 11. Agent concurrency overstates the GPU capacity available to the project.

**Verified.** The cluster report gives delta an eight-GPU per-user ceiling shared with other projects, all6000 a two-GPU ceiling, and the default partition a mix of 11 and 24 GB card models. The listed VRAM figures are nominal. Default wall time is 15 minutes. A read-only queue snapshot showed one three-GPU delta job running and another three-GPU job pending under the account user. Pending requests consume no running allocation. [Cluster, “Partitions this account can use” and “How to choose”](../cluster.md) · [Plan, §3 and M3](../../PLAN.md)

**Inference and judgement.** Fifteen agents can prepare experiments but cannot each launch a 48 GB training job. A large array can compete with the owner's queued work. Likelihood high, cost medium-high in delay and interrupted runs. **First shows at M0** in job templates.

**Plan change.** Give the orchestrator one submission budget per account and partition that accounts for other running and planned work. Require explicit partition, account, GPU type/count where needed, memory and wall time. Throttle arrays and checkpoint at shard boundaries. Set 1280-pixel batch size and concurrent trials from one measured training step on the intended card and storage path; publish peak VRAM and samples/s.

### 12. Cross-review on isolated branches can approve incompatible stages.

**Verified.** M1 assigns schema, vocabulary, generator, cutter, validators and viewer concurrently. Plan §§3–4 name a single format owner and opposite-model review. The M1 table assigns a blanket review to Opus, although several producers are Opus-authored. On this cluster Astra hands back uncommitted changes, and agents with data access can write into the same external data root. A branch diff alone omits untracked additions and external artifacts. [Plan, §§3–4 and M1 task table](../../PLAN.md) · [Cluster, “Agents”](../cluster.md) · [Project instructions, cross-review and isolation](../../CLAUDE.md)

**Inference and judgement.** Reviewers can approve a producer and consumer with passing private fixtures that disagree on coordinates or ownership. Two jobs can also publish competing versions of a dataset under the same name. Likelihood high, cost high during M1 integration. **First shows at M0** during handback.

**Plan change.** Have the format owner and one consumer land one versioned, end-to-end fixture before parallel implementation. For each handback the orchestrator captures the full tracked and untracked change set, names the opposite-model reviewer for that exact snapshot, and runs a real producer-to-consumer test on the combined revision. Publish data from task-specific staging to a manifest only after checksum validation. Keep the existing owner milestone approvals.

### 13. Deferring the first real baseline run to M5 defers discovery that the harness evaluates a different task.

**Verified.** Report 14 has no measurements. Its spike README describes ten OLiMPiC **piano systems**, while M5 needs quartet **pages**. The runner implements homr, oemer and copisteria; M5 requires Audiveris. The TEDn adapter selects the predicted part with the most notes for a piano-only reference. It cannot establish full-quartet accuracy in that configuration. Report 07 records different tool rankings under different scorers. [Report 14](../../research/14-spike-baseline-tools.md) · [Baseline spike, data and run instructions](../../spikes/baseline_eval/README.md) · [Runner](../../spikes/baseline_eval/run_tools.py) · [TEDn adapter](../../spikes/baseline_eval/tedn.py) · [Report 07, §2](../../research/07-existing-omr-tools.md)

**Inference and judgement.** A late tool-installation or part-selection failure can invalidate a claimed win after months of engineering. Likelihood high, cost high for the comparison. **First shows at M0** on the first real development page.

**Plan change.** Put one serial SLURM baseline smoke run on the M0/M1 dependency list as soon as development scans are accessible. Trace all four parts from one input through exported XML and frozen scoring, with tool version, timeout, peak memory and an explicit score for missing output. Validate each required tool adapter on this development fixture before expanding to M5's blind set.

## Handoff factual checks

The local checks below compare the handoff with the named report. Links to outside sources identify pages or metadata I opened. These checks cover source claims and denominators, not replication of published training or access to gated score files.

| Handoff claim | What the check establishes |
|---|---|
| §§4 and 5.4 count fourteen reports and say report 14 does not exist. | **Mismatch.** I counted 15 tracked numbered reports, 01 through 15. Number 14 contains a title, date, Apple M3 Pro/11-core/macOS 26.6 CPU-only setup paragraph, pointers to the survey, code and scratch storage, then the literal `__RESULTS_PLACEHOLDER__`. The no-results statement is accurate. The README describes a sample and scripts, with no measured baseline table. [Report 14](../../research/14-spike-baseline-tools.md) · [Baseline README](../../spikes/baseline_eval/README.md) |
| §4.1 says there are no per-symbol boxes on real printed scans anywhere. | **Contradicted.** Report 01 §3 qualifies the particular gap as boxes *with staff-position labels*. Report 06 §1.6 and the RealScores authors document 12 non-handwritten sheets, 12,553 object annotations and 61 classes. This establishes boxes; staff-position labels and paired MusicXML on those sheets remain unverified. [Report 01](../../research/01-paired-datasets.md) · [Report 06](../../research/06-detection-based-omr-literature.md) · [RealScores paper, §4](https://transactions.ismir.net/articles/10.5334/tismir.157) |
| §4.1 gives DeepScoresV2 dense as 742 MB, 136 classes, with the position convention checked on roughly 560,000 annotations. | **Size confirmed; two denominators need qualification.** The release lists 741.8 MB, 1,714 dense images and 135 classes. Report 02 counted 136 category IDs in the JSON prefix. The prefix contained about 560,000 objects; its middle-line convention was fitted on **10,809 noteheads**. Tie the mapping to the parsed annotation set at a pinned release. [Report 02, §0](../../research/02-detection-datasets.md) · [DeepScoresV2 release](https://zenodo.org/records/4012193) |
| §4.1 describes 254,077 MusicXML scores in 14.4 GB of PDMX. | **Qualified.** Report 03 counted 254,077 CSV rows. The publisher confirms 222,856 conflict-free entries and 42 corrupt source scores missing the MXL and other derived files. The 14.4 GB includes 9.6 GB of PDFs. Count successfully importable MXL members for the render budget. [Report 03, §2.1](../../research/03-symbolic-corpora-and-scans.md) · [PDMX v9, description and files](https://zenodo.org/records/15571083) |
| §4.1 lists 252 real quartet pages with MusicXML under the LEGATO account. | **Confirmed at page level.** The publisher gives 252 examples, scan/render pairs, XML and a composition/page filename. Report 01 uses the older account spelling, which redirected to the handoff's account. The card confirms a gated dataset and CC BY 4.0. It supplies no cell-alignment field. [Report 01, LEGATO](../../research/01-paired-datasets.md) · [Quartet data card](https://huggingface.co/datasets/guang-yang/OpenScore-StringQuartets) |
| §4.1 says the OpenScore repositories contain fewer scores than the metadata suggests. | **Counting only one format understates the quartet inputs.** Report 03 §2.2 counted 122 uncompressed MuseScore files. I counted a complete upstream Git tree at revision `2614b0b`: 122 MSCX, 74 MSCZ and 196 MXL files. The latter are candidates for M1 without a MuseScore conversion step. Tree counts do not verify successful import or unique-work count. [Report 03](../../research/03-symbolic-corpora-and-scans.md) · [Pinned upstream tree](https://api.github.com/repos/OpenScore/StringQuartets/git/trees/2614b0b2958dd1ce3f52e172a43e5f4d0e29570f?recursive=1) |
| §4.5 describes measure-box transfer as 0.954 falling to 0.25. | **Different denominators.** Report 09 §1.4 gives 0.954 for all classes in-domain, 0.930 for staff measures in-domain and 0.249 for staff measures on held-out OSLiC renders, all mAP50–95. The comparable staff-measure drop is 0.930 to 0.249. [Report 09, tables III–IV](../../research/09-layout-staff-measure-segmentation.md) |
| §4.6 says both musicdiff and OLiMPiC TEDn require Python 3.12+. | **Mismatch.** Report 10 B.1 attaches that minimum to musicdiff. OLiMPiC's own setup lists Python 3.8 and 3.10 as tested and documents standalone TEDn dependencies. Python 3.12 for the project is consistent with musicdiff. [Report 10](../../research/10-assembly-evaluation-verification.md) · [OLiMPiC authors' setup and TEDn instructions](https://github.com/ufal/olimpic-icdar24#after-cloning) |
| §5.1 reports 9,829 agreeing noteheads and 7,921 sampled box checks. | **Totals confirmed, with scope limits.** Report 13's position rows sum to 9,829 across fonts/layouts of seven scores. Its three non-text box samples sum to 7,921. The text-box reference uses the same isolated rasterisation as the label. These comparisons do not verify voice assignment, beam multiplicity or span pairing. [Report 13, “Box accuracy” and “Staff-position accuracy”](../../research/13-spike-label-extraction.md) |
| §5.3 says Haiku counted bars correctly on 94% of systems and read printed text correctly. | **Count confirmed with its sampling unit; text needs a qualification.** Report 15 gives 120/128 system observations for the full-page measures prompt, with repeated runs on clean/damaged variants of eight scores. The crop result is separately 63/64. It records inferred labels on blank areas and two null Sonnet titles on clipped, degraded quartet pages. No text-role accuracy was measured. [Report 15, §§2, 6.1 and 6.10](../../research/15-spike-vlm-bar-decomposition.md) |

## Questions only the owner can answer

- Which counts as a successful first export for your work: faithful printed notation, correct playback, or both? Which voice, slur, repeat and transposition errors would disqualify an otherwise correct score?
- Do you want the headline number on all 252 public quartet pages, or may we reserve some whole works for development and report the blind subset separately?
- Which macOS version and local runtimes can the viewer assume, how large a download/unpacked bundle is acceptable, and can you try the first bundle at the M1 gate?
- How many cells per page, or minutes per score, are you willing to spend reviewing flags? If a part or tie remains ambiguous, should the exporter emit a marked provisional reading or wait for your correction?
- How much delta capacity and local NVMe space may Scorista use when your other jobs are queued?

## Cheap experiments before M1 or M2

Each estimate is a cap on active agent time, with zero GPUs except the optional resource probe. Queue delay is separate. A missing dependency at the cap is itself a result.

| When and budget | Experiment | Decision it settles |
|---|---|---|
| Before M1, 45 min | Join the quartet data-card filenames, when available, to the upstream MXL work/edition IDs. Inspect three paired pages including a system break. List collisions, unresolved IDs and unattached bars. | Which works can enter development and which page-to-bar links need human correction. |
| Before the M1 schema freeze, 45 min | On an existing spike page, mark both endpoints of ten boundary-crossing curves. Hand the stitcher anonymous fragments once as tight crops and once with the neighbouring system. Count unique correct pairs, duplicate and undecidable endpoints. | Minimum retained crop context and fields needed for spans. |
| Before M2, 50 min | Hand-encode a two-voice pickup, a partial beam with a hook and a tie through a system break. Exchange equal-duration events, remove the tie, and consistently rename voices as a control. Compare normalised onsets and endpoint pairs alongside the spike metrics. | Whether the proposed exactness contract rejects each substantive edit and accepts equivalent XML. |
| Before M2, 35 min | Take ten clean bars and ten matched corrupted copies. Alter five with beat-preserving errors and five with duration violations. Count clean alarms, missed errors and review load at a fixed threshold. | Whether the consistency checks can support the proposed review workload. |
| Early M1, 40 min plus a short owner trial | Package one dense page, its neighbour and exported annotations. Measure bytes; move and launch offline on the owner's Mac and verify three overlay-to-crop correspondences at zoom. | Whether the bundle, launch command and coordinates work on the actual device. |
| Before M1, 30 min active | Through a short CPU job on each intended partition, check shared and node-local path visibility and peak memory while staging one small existing shard. Project peak bytes including extraction and caches. If a reader is available before M2, profile one 1280-pixel batch under a 10-minute, one-GPU limit. | Feasible render/training partition and shard size before bulk allocation. |
| Before M2, 45 min active | Run one available baseline serially under SLURM on one development quartet page. Inspect part count, one cross-bar tie and the scorer's treatment of a deliberately missing output. Record time, peak RSS and installation blockers. | Whether the M5 input, adapters and failure denominator work end to end. |
