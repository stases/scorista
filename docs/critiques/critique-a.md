# Scorista plan critique A

## Ranked findings

The ordering, likelihoods and costs below are my judgments. “First visible” means the earliest gate where someone could discover the problem. Report numbers identify the numbered research reports. Measurements attributed to their authors are distinct from the scorer tests I ran.

### 1. M5 can train on the very music used to declare a win.

**Verified.** M1 renders about 100 OpenScore quartets, M2 debugs against them, and M5 both scores 252 quartet pages and proposes fine-tuning on cells matching their references. The 252 are pages selected from OpenScore itself. Each scan has a MuseScore rendering of the same transcription. Report 11 §5(a) explicitly calls for withholding the corresponding synthetic scores and PDMX copies. The plan specifies no such partition. [LEGATO quartet dataset card](https://huggingface.co/datasets/guang-yang/OpenScore-StringQuartets)

**Judgment.** High likelihood, critical cost. Even development of rules on a test work compromises the comparison. The actual number of overlapping works needs a join. **First visible at** M0, when both catalogues arrive.

**Change.** Freeze a work-and-edition split in M0 before choosing the 100 scores. Group all movements, pages, editions used for the same work, renderings, augmentations and near-duplicate PDMX scores together. Use disjoint real development and adaptation pools. Reserve final works for a single frozen comparison and report their count alongside the page count. If all 252 must remain the public test, source adaptation examples elsewhere.

### 2. A completely reversed melody already earns 100% exact measures and note F1 in the baseline spike.

**Verified by running the scorer.** I passed three in-memory MusicXML predictions to the baseline spike’s `evaluate()`. The reference was one bar of four quarter notes, C4 D4 E4 F4. The summary uses mapped pitch-duration F1. The scorer pools pitch-duration counts and optimises the staff mapping. Report 10 §B.2 also warns that musicdiff ignores voicing by default. [/home/thadziv/GitHub/scorista-wt/critique-a/spikes/baseline_eval/evaluate.py](/home/thadziv/GitHub/scorista-wt/critique-a/spikes/baseline_eval/evaluate.py) · [musicdiff comparison options](https://github.com/gregchapman-dev/musicdiff)

| Prediction | Mapped F1 | Exact measures | Bar duration OK | Extra notes reported separately |
|---|---:|---:|---:|---:|
| Identical | 1.00 | 1.00 | 1.00 | 0 |
| F4 E4 D4 C4 | 1.00 | 1.00 | 1.00 | 0 |
| Identical plus an invented four-note part | 1.00 | 1.00 | 1.00 | 4 |

**Judgment.** High likelihood if these scripts carry forward, critical cost. Both errors survive a 99% gate. A different implementation in M2 could avoid them. **First visible at** M0, reproduced above.

**Change.** Make the M2 evaluator pass a small mutation suite before any milestone uses its numbers. Match events one-to-one on part, staff, rational onset, spelled pitch and duration. Count every predicted part and measure. Define bar equality on declared notation fields including rests, chord membership, voice continuity up to consistent renaming, and spanner endpoints. Keep alignment-tolerant scores as diagnostics. Require equivalent encodings to pass, and the two wrong examples above to fail.

### 3. The first detector can be selected entirely on synthetic engraving despite available real symbol labels.

**Verified.** M3 specifies DeepScoresV2 and five-font renders. M4 first tests real layout and M5 tests the full pipeline. Reports 06 §1.6 and 11 §1 identify RealScores. The authors report 12,553 manual symbol annotations across 61 classes and exclude handwriting. At overlap 0.25 the same detector’s baseline AP was 87.6% on synthetic pages and 36.0% on real pages. Table 3 gives 56.5% on real pages with ScoreAug and 73.7% after the additional full-page training step. These are detection results from another model. The paper’s introduction says 14 pages and §4 says 12 sheets. The authors link a release. [RealScores paper, §§4 and 6.1](https://transactions.ismir.net/articles/10.5334/tismir.157) · [Authors’ release instructions](https://raw.githubusercontent.com/raember/s2anet/TISMIR_publication/README.md)

**Judgment.** High likelihood, high cost. Changing fonts leaves an engraver’s spacing and grouping conventions intact. Waiting until M5 to discover a missed class would send work back to M1. **First visible at** M0 when assembling the benchmark, M3 on the first trained reader.

**Change.** Prepare a real development panel before M1. Use RealScores as a separate detector benchmark subject to its asset terms, and manually map a small set of development quartet bars to their XML. At the first M3 checkpoint run identical weights on paired MuseScore renders and scans using hand-checked cells for both. Compare per-class recall, ledger pitch and onset-aware note F1. Repeat with predicted crops to measure the additional layout loss. This measures the cost of the approved synthetic-first order without moving production model training into M1.

### 4. M2 can reconstruct source annotations that a detector could never supply.

**Verified.** M1 calls for ownership and open spanners. Report 13, “Failure cases” and “What a production generator needs,” describes stable IDs shared between MEI and SVG, continuation IDs derived from the first segment, and source joins for voice, onset, duration and attachments. The spike can assign unknown groups an `other:` class. Its zero-unlabelled-ink count establishes ownership of drawn primitives. It does not test whether their label describes enough visible information for assembly. Reports 04 §1.8 and 10 §A.1 also identify losses during MusicXML import.

**Judgment.** Medium-high likelihood, critical cost. A shared ID can silently solve a tie across systems. Conversely, an invisible encoding choice can make source-exact reconstruction impossible. Neither outcome tells us whether assembly from visible marks works. **First visible at** M1 at the format review.

**Change.** Define the M2 input as the exact fields a future inference stage promises to emit. Give marks opaque fresh IDs, shuffle their order and retain visible geometry and local continuation evidence. Keep source IDs, target relations, hidden voices and timing in an evaluator-only sidecar. Gate on invariant output after relabelling and on a source-to-render audit that distinguishes visible information lost on import, equivalent encodings and actual assembly errors.

### 5. A bar can be a sound output unit even when its crop cuts away the evidence needed to read it.

**Verified.** Report 13, “Measures, staves, systems, crops,” counts 54 slurs and 36 ties extending horizontally beyond measure crops across the three main fonts on first pages. A four-space vertical margin still clipped beams, stems and octave lines. These are repeated renderings of a small score sample, using whole-measure crops across staves. Report 06 §1.2 found six classes with no fully visible test instance under a crop inclusion rule. The plan commits the M1 cutter and M2 stitcher before the M3 crop comparison.

**Judgment.** High likelihood, high cost. A shared barline can split a spanner, and adjacent cells can each report the same mark. Comparing independently resized strips and bars would confound context with pixels per staff space and detection limits. **First visible at** M1.

**Change.** Keep one output per staff-bar and give the reader a reversible map to the page and access to neighbouring context. Before fixing the margins, compare tight bars, padded bars with one owner, and overlapping staff strips decoded back into the same bars. Hold source works, effective interline resolution, detection capacity and training budget fixed. Choose by boundary-event recall, duplicate rate, correctly joined spanners and final exact bars on development scans. This is the measurement that would justify changing the §1 input-unit decision.

### 6. A dataset-level licence line cannot support the planned training, review bundles and release.

**Verified.** M0 makes acquisition the gate. M4 trains on AudioLabs and M1 exports pages for local review. Report 11 §1 records CC BY-NC-SA annotations in AudioLabs v1, Carus images included by permission, and mixed provenance for v2. Report 03 §§2.1–2.2 distinguishes orchestral scores from annotations. PDMX’s authors describe the no-conflict flag as agreement between two metadata sources. Report 03 counted 70,437 entries marked non-original among 77,354 deduplicated, no-conflict entries. The flag records uploader metadata. The rights in the underlying arrangements were not verified. [PDMX release notes](https://zenodo.org/records/15571083) · [Hauptstimme’s separate score, annotation and code licences](https://github.com/MarkGotham/Hauptstimme#licence)

**Judgment.** Exposure depends on the owner’s intended uses. High likelihood of unresolved assets, high cost if discovered after training or bundling. Accepting YOLO’s AGPL resolves a different decision. **First visible at** M0.

**Change.** Give the manifest a use decision by component and source edition, covering evaluation, training, sending images to the hosted auditor, and redistribution of samples or weights. Record attribution, evidence and unresolved terms. Have training and bundle builds select the approved rows for their purpose. Begin with the clearly sourced subset while other components are investigated.

### 7. Exact position classes can lower head recall before the geometry check gets a vote.

**Verified.** Report 06 §1.12 describes 476 test notes on 20 handwritten harmony pages, one seed, three note values and different operating points. The combined classifier found 93.3% of heads versus 98.9% for type plus geometry, with entire chord columns missed and 13 of 67 combined classes below ten training examples. Report 02 §§0 and 3 finds a long tail in a partial DeepScoresV2 sample. The 87.6% versus 90.3% joint scores do not establish equivalence or an ordering for printed quartets.

**Judgment.** Medium-high likelihood, high cost. Geometry cannot rescue a head the detector never proposes. Agreement on surviving heads selects the easier cases. **First visible at** M1 in the class counts, and at M3 in head recall.

**Change.** Preserve exact step as an annotation. Before adopting the joint class assignment for production, compare the same YOLO26 on type × step, type only plus fitted geometry, and type with an on-line/in-space cue plus geometry. Match operating points by false heads per staff and use the same head centres and staff fits for geometric decoding. Select by correct type and pitch per *reference* head, entire-chord recall and the joint error table for the two position readings, split by seen versus rare steps.

### 8. Clamping far ledger positions makes the disagreement flag ambiguous where pitch is least reliable.

**Verified.** Plan §§2 and 8 require both an integer position check and a clamped class range. Report 06 §1.12 reports 73.3% pitch accuracy for **both** arms on 90 ledger notes. Report 13, “Staff-position accuracy,” uses generator-known drawing staff and line geometry, including for cross-staff notes. Its reported bottom-line range of −7 to +15 becomes −11 to +11 in the project convention. Report 02 §0 observed a wider range in DeepScoresV2.

**Judgment.** High likelihood for out-of-range heads, high local cost. An overflow class only specifies a bound. Also, a local staff-spacing error grows with extrapolation distance. A 5% overestimate of spacing turns a true step +16 into about +15.24 before rounding, even with a perfect centre. **First visible at** M1 when encoding the clamp.

**Change.** Store the unclamped step and drawing-staff identity as truth, signed overflow as a distinct prediction, and a fitted-step residual in staff-space units. For overflow, test compatibility with the bound and read the local ledger strokes beside the head. Compare that estimate with pure grid extrapolation on clipped and unclipped upper/lower ledger bins, first with true and then fitted staves. Report wrong-but-agree and missing-head counts as well as disagreements.

### 9. A single box around a beam group discards the evidence used to assign individual durations.

**Verified.** Report 13, “Failure cases,” item 9, says one label encloses all beam polygons. A partial secondary beam can flag just one end of the group. Report 06 §1.5 gives Faster R-CNN stem mAP of 0.004 and beam mAP of 0.819. It also notes that thin objects can score poorly on overlap despite usable localisation. Plan M3 defers choosing the thin-shape method until after the M2 assembler consumes these inputs.

**Judgment.** High likelihood, high cost. A perfect enclosing box leaves beam multiplicity at each stem unresolved. For a two-pixel-wide stem shifted sideways one pixel, IoU is only one-third even when the intended attachment is clear. **First visible at** M1 when flattening the geometry.

**Change.** Define per-stroke beam segments and stem endpoints in staff units at M1, with curves or endpoints for ties and slurs. Use the existing SVG polygons for truth. Compare the box-only and stroke representations on beamed eighth/sixteenth mixtures through the same M2 assembler. Gate on attachment precision/recall, beam count at each stem and resulting durations. These measures also compare a later geometric line finder against a learned mask.

### 10. The 95% damaged-cell flag target rewards flagging every clean cell.

**Verified.** Plan M2 tests deletions, shifts and relabellings and sets only a hit-rate target. The checks in §2 include meter, column length, positions and bar count. Swapping two same-duration notes, or removing one head from a chord, can preserve all four checks. Legitimate pickups can fail a naive meter check. Report 07 §4 describes unflagged voice errors and report 15 §7 documents a merged pickup.

**Judgment.** Certain that always-flag passes this criterion, high cost in review time. Conversely, 95% may be unattainable at a useful review load if blind errors dominate. **First visible at** M2.

**Change.** Replace the single threshold with error recall at an owner-set review budget. Score clean controls, legal exceptions, realistically clustered faults and incorrect but metrically valid bars. Count pages and reference cells that disappeared before review. Report fraction sent to review, precision of flags, and residual wrong bars among auto-accepted bars for each fault family.

### 11. The real-scan loop promotes agreement with a bar transcription into unverified detector labels.

**Verified.** M5 proposes accepting cells that match the known MusicXML. The quartet card supplies page-level XML and a filename. It supplies neither real cell boxes nor attachment truth. Report 01 §2 says OSSQ-OMR required over 100 hours of layout correction for its system/staff pairing. Report 11 §2 distinguishes matching an edition from matching its system breaks. [LEGATO quartet dataset structure](https://huggingface.co/datasets/guang-yang/OpenScore-StringQuartets)

**Judgment.** High likelihood, high cost. Matching a repeated empty bar can validate the wrong cell. Even a correctly aligned and transcribed bar can have a misplaced stem box. Selection by agreement preferentially keeps easier scans and notation. **First visible at** M1 in a manual pairing sample, before M5 fine-tuning.

**Change.** Pilot weak supervision on adaptation-only works. Anchor the first and last written measure of each system by part, mark ambiguous alignments, and audit random samples of accepted *and rejected* cells against the ink. Estimate alignment precision, per-class box precision and acceptance by difficulty. Promote labels only for tasks the audit supports and require improvement over a frozen synthetic-only reader on disjoint real development works.

### 12. The layout gate can pass while a system is assigned to the wrong instrument.

**Verified.** M4 targets a 98% correct bar count and a half-space barline tolerance, and also owns row-to-part mapping. A swapped viola/cello row leaves every barline x unchanged. Report 15 §§6.1 and 7 documents correct counts with misplaced boundaries, false splits from aligned stems and a missed pickup. Report 09 §1.4 reports staff-measure mAP50–95 of 0.249 on held-out OSLiC. M4 gives no row-identity or staff-line-fit target.

**Judgment.** High likelihood, high cost. An identity swap or a bad staff fit can damage the next system’s pitches, even beyond the initial crop error. A half-space error in barline **x** says nothing about pitch precision in **y**. **First visible at** M1 when defining annotations for the real panel.

**Change.** Define M4 success on matched, ordered cells labelled with persistent part identity. Count missing and invented cells, row swaps after suppressed staves, barline precision/recall at the stated x tolerance and local staff-fit y error in interline units. Measure note loss on the same pages with predicted versus reference layout. Keep the count audit as a diagnostic.

### 13. The narrow M2 and M5 denominators can certify quartets while leaving the ensemble target untested.

**Verified.** M2’s 99% target applies to single-voice bars even though two voices, transposition, tuplets and repeats are planned. M5 evaluates only quartets. Report 13, “Which classes are easy or hard,” lists transposing instruments, many-staff orchestral scores and long multimeasure rests among untested cases. Report 11 §1 counted 843 Wagner pages among AudioLabs’ 940 source pages. Those are layout annotations with many pages from one cycle.

**Judgment.** High likelihood, high cost for an owner expecting orchestral parts. Easy common bars dominate a micro-average. A row re-entering on a later page may require instrument or transposition state invisible on that page. **First visible at** M1 during the corpus inventory.

**Change.** Specify the M2/M5 coverage table in M1. Count independent works and examples of each promised behaviour, including two voices, clef changes, tuplets, transposing parts, multirests and omitted/re-entering staves. Include at least one multi-page orchestral development fixture with a reference part map. Publish exact bars per work and per feature with denominators and missing strata. Limit the M5 claim to the strata that were actually measured.

### 14. Deferring the first real baseline to M5 leaves “beat the best” undefined until the end.

**Verified.** Report 07 §2 gives opposite rankings under two author-run protocols and reports 54 of 252 quartet pages with no Audiveris output in one run. Report 05 §2.10 says the 31.6 comparison for LEGATO 2 was imported from a paper. The baseline spike README specifies ten piano systems, and its runner dispatches homr, oemer and copisteria. M5 calls for full quartet pages and Audiveris. Report 14 contains no performance results.

**Judgment.** High likelihood, high cost. DPI, tool version, failure policy, aggregation and changing the competing tool can move the target after a model is built. A marginal win on correlated pages may be noise. **First visible at** M0 during harness inspection.

**Change.** At M1/M2, freeze the primary metric, software/weight versions, per-tool scale settings chosen on development pages, and an all-inputs failure policy. Run a small quartet development baseline through SLURM as soon as scoring works. For M5 compare the frozen tools on identical untouched pages, give timeout/invalid/empty counts, and report a paired difference with uncertainty resampled by work and an owner-set meaningful margin.

### 15. Downloading the quartet repository does not establish that the M1 renderer can read it.

**Verified.** OpenScore distributes quartet source in MuseScore format and documents batch MusicXML conversion. Report 03 §§2.2 and 4 calls for this conversion. The cluster report’s “Software” section says MuseScore is absent. M0 requires corpus files and a working port of a spike whose seven sources were XML, MEI or kern. None of those tests exercises a native OpenScore-to-MusicXML conversion. [OpenScore quartet source and conversion instructions](https://github.com/OpenScore/StringQuartets)

**Judgment.** High likelihood of an untested dependency, moderate cost if caught in M0, high if silent conversion loss becomes M2’s accuracy ceiling. **First visible at** M0.

**Change.** Require a versioned headless converter or a matched, verified MusicXML source to pass one real quartet through to the raster in M0. Compare original and converted part/staff counts, written measures, repeats and spanners and retain conversion warnings. Count successful distinct works after splitting and conversion before scheduling the 100-score gate.

## Handoff claim audit

I checked the following handoff statements against the named report sections. Linked primary sources are ones I opened. The three scorer cases above are local measurements. Dataset counts and model scores below come from their cited sources.

| Handoff claim | Check and disposition |
|---|---|
| §4.1, no per-symbol boxes on real printed scans anywhere | **Contradicted.** Report 01 §3’s narrower gap combines boxes **and** staff-position labels. Reports 06 §1.6 and 11 §1 identify RealScores. Its authors explicitly excluded handwriting and give 12,553 annotations. Exact step coverage and the release’s asset terms need inspection. [Paper §4](https://transactions.ismir.net/articles/10.5334/tismir.157) |
| §4.1, DeepScoresV2 dense is 742 MB, CC BY 4.0, 136 classes, with positions on every head | **Size and licence confirmed, vocabulary needs qualification.** The deposit lists 741.8 MB, 1,714 dense images and 135 classes. Report 02 §§0–2.1 counted 136 category IDs in the header and checked the position convention on 10,809 heads within a partial read of about 560,000 annotations. Treat the observed IDs and the publication count separately. The sample is not a full-corpus completeness test. [DeepScoresV2 deposit](https://zenodo.org/records/4012193) |
| §4.1, PDMX v9 has 254,077 MusicXML scores | **Rows overstated as usable files.** Report 03 §2.1 counted 254,077 CSV rows. The deposit says 42 corrupt originals lack MXL, PDF and MIDI, confirms 31,221 licence conflicts and recommends the 222,856-row subset. Report 03’s 77,354 additionally applies deduplication. Use valid MXL, deduplication and the intended-use decision as separate filters. [PDMX v9 deposit](https://zenodo.org/records/15571083) |
| §4.1, the three OpenScore corpora are CC0 | **Supported for score transcriptions, scope matters.** Report 03 §§1 and 2.2 identifies Hauptstimme for orchestra. Its maintainers distinguish CC0 scores, CC BY-SA annotations and MIT code. The Quartet repository independently states CC0 for scores. [Hauptstimme](https://github.com/MarkGotham/Hauptstimme#licence) · [OpenScore String Quartets](https://github.com/OpenScore/StringQuartets) |
| §4.1, LEGATO has 252 quartet and 64 Lieder scan pages paired with XML | **Confirmed at page level.** Reports 01 §2 and 11 §1 agree. Both cards show gated access and CC BY 4.0. Report 11 records automatic gating. Lieder masks the voice part and v1.2 corrects 12 camera images, so the revision affects a benchmark. [Quartet card](https://huggingface.co/datasets/guang-yang/OpenScore-StringQuartets) · [Lieder card, Versions](https://huggingface.co/datasets/guang-yang/OpenScore-Lieder) |
| §4.3, the evidence for 1280 px and for a small-symbol advantage | **Scope mismatch.** Report 08 §2.3 cites a COCO ablation. The primary table gives small-object AP of 27.3 to 36.0 with distribution focal loss, and 27.9 to 35.9 without. Separately, report 08 lists 87.4 versus 60.6 as overall mAP50 on 73 MUSCIMA++ classes for YOLOv8L and RF-DETR with different input treatments. Neither number establishes a winning resolution for printed bar crops. [YOLO26 paper, Table 3](https://arxiv.org/html/2606.03748) |
| §4.4, 87.6% versus 90.3% on type plus pitch, both 73.3% on ledger notes | **Numbers match** report 06 §1.12. Ledger accuracy is pitch on 90 notes, the joint figures are on all 476. Different detector operating points and one seed leave the ordering unresolved. This check is against the report. |
| §4.5, measure performance falls from 0.954 to 0.25 | **Different denominators.** Report 09 §1.4 gives 0.954 for all classes in-domain and 0.249 for staff measures on held-out OSLiC. The corresponding in-domain staff-measure value is 0.930. The transfer problem survives the correction. |
| §4.7, augmentation cuts real-scan error from 59.9% to 17.7% | **Confirmed for one specific metric and task.** Report 04 §5.2 and the OLiMPiC paper’s Table 3 give 59.90% to 17.72% full LMX symbol error for the Zeus system reader. Full MusicXML TEDn was 44.41% to 18.40%. Neither effect is a measured YOLO26 benefit. [OLiMPiC paper, Table 3](https://arxiv.org/html/2403.13763v1) |
| §§4 and 5.4, fourteen reports and no report 14 | **Contradicted on inventory, correct about missing results.** All fifteen numbered files exist. Report 14 contains a title, date, laptop/CPU setup, references to the tool survey and spike code, a scratch-data note and the literal marker `__RESULTS_PLACEHOLDER__`. There is no results table or measured baseline in it. [/home/thadziv/GitHub/scorista-wt/critique-a/research/14-spike-baseline-tools.md](/home/thadziv/GitHub/scorista-wt/critique-a/research/14-spike-baseline-tools.md) |

## Questions only the owner can answer

- Which outputs must be shareable or commercially usable, and may real scans from each source be included in a Mac review bundle or sent to the hosted text auditor?
- Is the first acceptance claim limited to quartets, or must it include orchestral parts with transposition and changing staff counts? Which visible notation must a person be able to edit correctly in the exported score?
- How many bars per 100 can a reviewer inspect, and what residual rate of wrong pitches or rhythms among accepted bars is tolerable?
- Must all 252 public quartet pages stay untouched for comparison? What independent real repertoire and human annotation time can be reserved for development?
- What reduction against the strongest available baseline is large enough to justify continuing, and how should transcription quality and correction time be weighted?

## Cheap experiments before M1 or M2

Each is a time-boxed pilot. Use development works, keep the prospective final works sealed, and run any rendering or OMR inference through a CPU or GPU SLURM job.

| When and budget per experiment | Experiment | Decision it informs |
|---|---|---|
| Before M1, 45 agent-min | Join LEGATO quartet filenames to OpenScore work/edition IDs after download. Report distinct works, editions, ambiguous matches and usable works remaining for M1. | Reserve the benchmark before generating even one evaluation-derived training crop. |
| Before M1, 45 agent-min | Take one native quartet source through conversion and rendering. Compare counts in the source, MusicXML and renderer export and inspect one repeat or spanning mark on the raster. | Choose the converter and identify the first irreversible loss. |
| Before M1, 45 agent-min | On two development works, mark four staff-bars per work on the scan and its paired render. Record staff spacing, adjacent barlines, written bar identity, boundary-crossing ink and any transcription discrepancy. | Test whether real reference cells and a paired domain-gap measurement are feasible. |
| Before M1, 40 agent-min | On available DeepScoresV2 dense labels, count heads by type × exact step × source score. Check positions against the owning staff on a small upper/lower ledger sample, including close adjacent staves. | Choose overflow handling and identify class combinations that cannot support a comparison. |
| Before M2, 45 agent-min | Give a reader only shuffled, anonymised symbol records for two short beamed-and-tied bars from the spike. Have them reconstruct durations and ties by hand, first from group boxes, then with stroke endpoints and neighbouring context. Check against the hidden source links. | Determine which missing geometry or context forces an M1 format change. |
| Before M2, 40 agent-min | Extend the in-memory scorer counterexamples with a shifted rest, a deleted chord head, a broken tie, a pickup and equivalent XML divisions. Record metric changes and which planned checks could fire on each. | Establish what “exact” means and the observable ceiling of the damage flags. |
| Before M2, 45 agent-min, one bounded CPU job | After a baseline tool is installed, give it one paired development quartet scan and render with the same score. Cap each run at ten minutes. Include invalid or missing output in the result. | Check that the input, part mapping and scoring protocol work before scheduling a full comparison. |
