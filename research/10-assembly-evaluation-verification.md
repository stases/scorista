# 10. Assembly, evaluation, verification

Research date: 2026-12-04. Scope: (A) reconstruction from detections to MusicXML, (B) evaluation, (C) analysis-by-synthesis and model-in-the-loop repair.

Conventions used below:
- **[opened]** means I opened the page or PDF and read the content the cited claim comes from.
- **[snippet]** means I only saw a search-result snippet; treat as unverified.
- **[my proposal]** means it is my design suggestion, not something a source says.
- Fetches were summarised by a small model, so exact numbers should be re-checked in the paper before being quoted externally.

---

## A. Reconstruction, notation assembly and semantics

### A.1 What the literature and code actually do

**Notation graph assembly (symbol-pair relation classification)**

| Work | What it does | Status / licence | URL |
|---|---|---|---|
| MUSCIMA++ (Hajič jr., Pecina) | Defines the notation-graph formulation: symbols as nodes, binary relationships (notehead-stem, notehead-beam, etc.). v0.9 has 140 pages, 91,255 symbols, 82,261 relationships. Handwritten only. | Dataset CC BY-SA 4.0 [opened] | https://arxiv.org/abs/1703.04824 |
| Pacha, Calvo-Zaragoza, Hajič jr., ISMIR 2019, "Learning notation graph construction for full-pipeline OMR" | Learns the pairwise assembly instead of hand-written rules; evaluated on detector output, with some degradation vs gold objects. | [snippet] only (search result describing it; the page I tried to open, ir.webis.de, returned 404). Treat details as unverified. | https://ir.webis.de/anthology/2019.ismir_conference-2019.6 |
| Yang et al., "Toward a More Complete OMR Solution" (2024) | YOLOv8-l detector (94.22 mAP on 20 primitive classes) plus a small MLP that classifies every pair of detected symbols (bbox + class, optionally soft class probabilities) as related or not. Trained on *detector output*, with ground-truth relations transferred through max-weight bipartite matching. Proposes Match+AUC. Match+AUC on MUSCIMA++ v2.0 test: 163 classes 83.97 (GT-trained baseline) -> 87.10 (pipelined + soft labels); 73 classes 92.44 -> 95.00. Explicitly does not cover the encoding stage (graph -> music format). | Code at https://github.com/guang-yng/completeOMR : **no licence file, no weights** [opened]. Paper https://arxiv.org/html/2409.00316v1 [opened] | |
| de Lambertye (TU Wien thesis 2024), GNN link prediction | GraphSAGE x3, kNN candidate graph (k=14). Trained on Musigraph (single-measure monophonic) and MUSCIMA++/DoReMi. Author reports results are unstable (MER 0.47-2.1 vs ~25 with another LR scheduler) and that no shared metric exists. Read only the first 100k characters; results chapter/conclusion truncated. | Code https://github.com/GregoireLamb/music_semantic_reconstruction (licence not checked) [opened thesis text] | https://repositum.tuwien.at/bitstream/20.500.12708/202594/4/de%20Lambertye%20Gregoire%20-%202024%20-%20Music%20Semantic%20Reconstruction%20with%20Deep%20Learning...pdf.txt |
| Penarrubia et al., ISMIR 2023 (CNN over image pairs decides whether two nodes are related) | I only have the search description. The PDF fetched as unreadable binary. | [snippet] | https://archives.ismir.net/ismir2023/paper/000020.pdf |

Takeaway: published assembly work is almost entirely on handwritten MUSCIMA++ and monophonic measures. I found no verified 2025-2026 GNN assembly paper on printed, polyphonic, grand-staff music. The "full-pipeline" trend in 2024-2026 went the other way (see A.3). Our situation (detections with boxes, classes and staff positions) matches the Yang et al. setup closely: a pairwise MLP over (box geometry, class, staff position) is the cheapest thing that is known to work.

**Existing tools' assembly designs**

- **Audiveris** (AGPL-3.0 [opened https://github.com/Audiveris/audiveris]). Symbol Interpretation Graph: vertices are "Inter" interpretations, edges are "Relation"s; support relations (e.g. head-stem) and exclusions; per system, the strongest interpretations survive [snippet from search results; my fetch of https://audiveris.github.io/audiveris/_pages/main/sig returned 404, so I did not read the page]. Step list [opened handbook index https://audiveris.github.io/audiveris/_pages/handbook]: LOAD, BINARY, SCALE, GRID, HEADERS, STEM_SEEDS, BEAMS, LEDGERS, HEADS, STEMS, REDUCTION, CUE_BEAMS, TEXTS, MEASURES, CHORDS, CURVES, SYMBOLS, LINKS, RHYTHMS, PAGE. The RHYTHMS step page says "Documentation not yet provided" [opened https://audiveris.github.io/audiveris/_pages/explanation/steps/rhythms/], so how it verifies measure durations and assigns voices has to be read from source (not done). Export is MusicXML 4.0 of a subset of the data; external OCR for text.
- **oemer** (MIT [opened https://github.com/BreezeWhite/oemer]). Hand-written assembly after two UNets: staff lines, noteheads, grouping into chords by vertical distance/overlap, stem direction refines groups and can split melodic lines, SVM for clefs/accidentals/rests, dots and beams/flags counted to get rhythm type, then sort by x into measures and align tracks by beat position. Beat adjustment only adds beats or rests, so a measure can only get longer; there is no repair of over-full measures. README admits some rules are only in the source and points to homr as the more robust successor.
- **homr** (AGPL-3.0 [opened https://github.com/liebharc/homr]). Segmentation finds staves, then a per-staff transformer (TrOMR-derived) emits symbols including durations, rests and tuplets; MusicXML is generated from the token sequence. Assembly is therefore mostly inside the model. Not supported per IDEAS_FOR_CONTRIBUTORS.md [opened https://github.com/liebharc/homr/blob/main/IDEAS_FOR_CONTRIBUTORS.md]: octave shifts (8va), octave clefs (notes come out an octave off), glissando, three voices on one staff, duplets in 6/8; lyrics and dynamics not mentioned.

**Voice separation**

- Karystinaios, Foscarin, Widmer (IJCAI 2023): voice separation as link prediction on a note graph; code public [snippet]. https://arxiv.org/abs/2304.14848
- Foscarin, Karystinaios, Nakamura, Widmer, "Cluster and Separate" (ISMIR 2024): GNN with three heads (staff, voice edge, chord clustering) on quantised piano scores; chord notes pooled, then linear assignment to resolve voice merge/split. Voice F1 96.6 (J-Pop, private) and 89.9 (DCML Romantic, public); staff accuracy 96.3 / 91.0 [opened https://arxiv.org/html/2407.21030v1]. Code https://github.com/CPJKU/piano_svsep : MIT, takes MusicXML, outputs MEI with voice and staff assigned [opened]. Caveat for us: it needs *quantised* onsets and durations as input, i.e. rhythm must already be resolved. In OMR the usual order is the reverse (voices from stems/beams/x-alignment first, then durations). Useful as a post-hoc check or for staff assignment of cross-staff material, not as the first stage.
- Rule-based, from oemer: chords by vertical overlap + stem direction, extra melodic lines split off.
- Two-stage structure decoding (Xu, Li, Hou, arXiv 2604.20522v2): treats voice assignment and intra-measure timing jointly per measure. "BeadSolver" is a probability-guided tree search over event chains, guided by a ~3.24M-param transformer; output is voice chains, tick positions (1920 ticks per whole note) and corrected durations. Consistency terms: ticks roughly monotone with x position, durations self-consistent in a voice, voices parallel and non-intertwining, tuplets/grace/whole-measure rests. On a 107-score LilyPond-rendered test set: greedy 50.5% perfect measures, "linear equations" 65.9%, BeadSolver 83.0%, multipass 86.8%; replacing the learned picker by rules drops to 56.7%. No licence stated for code; demo on Hugging Face (k-l-lambda/starry). Training data was rendered, not real scans. [opened https://arxiv.org/html/2604.20522v2; read first 100k of 184k characters]. This is the closest published match to what we need for rhythm/voice repair.

**Rhythm consistency / repair**

- Cuthbert and Church, ISMIR 2014 / MIT thesis: probability model using rhythmic self-similarity across measures and parts to fix measures whose durations conflict with the time signature; implemented in music21; on 37 polyphonic pieces reduced incorrect rhythms by 19% on average (range 2-36%) [opened abstract https://dspace.mit.edu/handle/1721.1/138048; the ISMIR PDF itself was unreadable].
- Jin and Raphael, ISMIR 2015, "Graph-based rhythm interpretation": notes/rests as vertices with voice and timing edges [snippet only; the PDF host was down]. https://www.ismir2015.uma.es/articles/226_Paper.pdf
- I searched for ILP / dynamic-programming formulations specifically and **found none in the OMR literature**. BeadSolver (above) is search-based; Audiveris source is the other place to look. Anything ILP/DP-shaped below is [my proposal].

**Pitch, accidentals, ties, octave lines, transposition, pickups (MusicXML side, from the W3C spec)**

- Pickup measure: `number="0"` and `implicit="yes"` [opened https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/measure-partwise/].
- `<tied>` is the notated tie, `<tie>` is the sound; start/stop on same-pitch notes; `type="continue"` is for a tie divided by a system break, with Bézier data [opened https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/tied/]. Spec page does not discuss barlines explicitly.
- `<octave-shift>`: size 8/15/22, types up/down/stop/continue; the pitch data in `<note>` stay the reference values and the display is shifted [opened https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/octave-shift/]. Direction convention (8va is `type="down"`) is easy to get backwards; verify with a render.
- `<transpose>` (diatonic, chromatic, octave-change, double) per part or per staff; spec wording is "what must be added to a written pitch to get a correct sounding pitch" [opened https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/transpose/]. I did not independently verify which pitch (written or concert) tools expect in `<pitch>`; test round-trip in MuseScore and Verovio before committing.
- music21 helpers [opened https://www.music21.org/music21docs/moduleReference/moduleStreamMakeNotation.html]: `makeMeasures` does not fill incomplete measures; `makeRests(fillGaps=True)`; `makeTies` splits notes that overflow a barline and ties the pieces (it creates ties, it does not read them); `makeTupletBrackets` needs coherent tuplets and does not handle nesting; accidental state is passed measure to measure in `makeAccidentalsInMeasureStream`. The page does not document carry-over rules in detail, so write and unit-test your own accidental-carry logic (see A.2).

**Libraries (licences)**

| Library | Licence | Notes |
|---|---|---|
| music21 | BSD 3-clause; Python 3.12+ for v10 [opened https://github.com/cuthbertLab/music21] | Heavy; musicdiff depends on it |
| partitura | Apache 2.0; reads MusicXML, kern, MIDI, MEI; writes MusicXML, MIDI, WAV [opened https://github.com/CPJKU/partitura] | Good for note arrays and performance alignment; I could not confirm a `note_array` API from the README alone |
| Verovio | LGPL (GPL-3.0 also listed in repo) [opened https://github.com/rism-digital/verovio] | Engraves to SVG; imports MusicXML directly to MEI (default) or via Humdrum; MXL support only basic single-file archives; unsupported elements are dropped [opened https://book.verovio.org/toolkit-reference/input-formats.html] |
| LMX linearizer (`app.linearization` in ufal/olimpic-icdar24) | MIT code; dataset and Zeus model CC BY-SA [opened https://github.com/ufal/olimpic-icdar24]. Separate PyPI package `linearized-musicxml` and mirror github.com/OMR-Research/lmx exist [snippet; PyPI page failed to load] | |
| Python MusicXML schema libraries (e.g. `musicxml` on PyPI) | **Not checked** | |

### A.2 Which intermediate representation?

Evidence for the choice:
- Sequence-model OMR targets differ: LMX (MusicXML tree linearised, 224-token vocab, drops durations and reconstructs, drops ~4% non-semantic nodes, no nested tuplets) [opened https://arxiv.org/html/2403.13763v1]; **kern (SMT/SMB, kern output often not convertible: SMT++ outputs failed to convert to MusicXML 92.9% of the time on camera scans in Legato's evaluation) and ABC (Legato, ICLR 2026; conversion always succeeded) [opened https://arxiv.org/html/2506.19065v1]; Cecilia (compact canonicalised MusicXML, 27.7x shorter than MusicXML, keeps lyrics and layout) [opened https://arxiv.org/html/2611.27465]. None of these is an assembly IR; they are model output vocabularies.
- The LMX paper observes that one recognition mistake can make MusicXML invalid and unusable in editors [opened, https://arxiv.org/html/2403.13763v1]. So the final MusicXML must come from a typed IR through a validating writer, never from string concatenation.
- Audiveris's SIG shows the value of keeping *competing interpretations with weights and support/exclusion edges* until a late reduction step, rather than committing early.

**Recommendation [my proposal]: three layers, only the last one is MusicXML.**

1. **Detection graph (layer 0).** Nodes = detections (id, class, bbox, staff, staff-position, confidence, page/system/measure index). Edges = typed candidate relations (notehead-stem, stem-beam, notehead-flag, notehead-dot, accidental-notehead, tie/slur endpoints, ...) with probabilities from a pairwise classifier. Keep alternatives; run a constrained decode (each notehead at most one stem per side, each accidental at most one head, etc.). Everything downstream keeps back-pointers to node ids so errors can be localised and rendered/highlighted (needed for part C).
2. **Score IR (layer 1), per measure per staff, quantity-based, not XML-shaped.**
   - `Event` (note-chord or rest): onset and duration as exact `Fraction` of a whole note; list of `Pitch(step, alter, octave)` plus the original staff position, clef, and the accidental/key provenance; tuplet ratio; grace flag; source node ids; per-field confidences and alternatives (duration candidates from beams/flags/dots).
   - `Voice` = ordered list of events with explicit voice id per staff, plus a `cross-staff` flag for beamed groups spanning a grand staff.
   - `Spanner` objects (tie, slur, hairpin, 8va, volta, pedal) as separate records with start/end event refs that may live in different measures/systems; partially resolved spanners (start with no stop) are first-class, so a tie or slur crossing a system break is a pair of half-spanners that a cross-system pass joins.
   - Measure-level: expected duration (from active time signature), `implicit` flag, repeat/volta/barline attributes, clef/key/time changes with their position.
   - Part-level: instrument and transposition.
3. **Writer.** Deterministic IR -> MusicXML emitting `divisions`, `backup`/`forward` for voices, `<tie>`+`<tied>`, `<octave-shift>`, `<transpose>`, `implicit="yes"` for pickups. Validate against the MusicXML 4.0 XSD, and round-trip through a second reader (music21 or partitura) in CI. music21 is fine as a *reader/validator and as the base for evaluation*; I would not make `music21.stream` the working IR because it has no place for competing interpretations or provenance and its makeNotation helpers assume well-formed input (e.g. `makeMeasures` does not fill, `makeTies` assumes room).
4. Optionally also emit LMX or a similar linearisation from the IR for training/eval tooling compatibility (LMX linearizer is MIT).

Do not use MEI as the IR: Verovio is excellent as a *renderer* (needed in C), but its MusicXML import is documented as limited and drops unsupported content, and it is LGPL.

### A.3 Where the field has moved

2025-2026 end-to-end models (Legato, Legato 2, Cecilia-OMR, Transcoda, Zeus, SMT++) skip explicit assembly. They emit a symbolic string and convert. This matters because it gives a baseline we should compare against: detector + assembly must beat these on our target material (printed, system-level) to be worth the engineering. The one verified sign that explicit structure is still valuable is the 2026 BeadSolver paper, which argues pure local classification and pure rules both hit a ceiling for polyphonic timing, and gets the biggest gain from the learned search.

- Legato 2 (Yang, Zheng, Ebert, Smith; arXiv 2607.05769): system-level YOLO segmentation + autoregressive VLM, system-level ABC, embedded text transcribed; trained exclusively on synthetic PDMX-Synth; code and data "upon publication", weights not mentioned [opened https://arxiv.org/html/2607.05769; last ~10k chars unread]. Beats Audiveris on title/composer text CER.
- Cecilia-OMR (Dai et al., arXiv 2611.27465): OpenScore-normalised OMR-NED 0.2232 vs 0.2998 for Legato 2; includes lyrics metrics; no code link found [opened].
- Transcoda (arXiv 2605.10835): 59M params, normalised **kern, grammar-constrained decoding, synthetic training; 18.46% OMR-NED on a new synthetic benchmark; 63.97% on historical Polish scans vs 80.16% SMT++ [abstract opened https://arxiv.org/abs/2605.10835; no code link on the page].

### A.4 Cross-measure, cross-system, text

- Ties and slurs across barlines/systems: model as half-spanners (above); on emission, tie start/stop on same-pitch notes; use `continue` only for system-break Bézier data if wanted. Not found in any assembly paper I opened; Audiveris has a PAGE step and a CURVES step but I could not read what they do.
- Volta, repeats, clef/key changes at line ends, courtesy accidentals: I found **no paper** that addresses these in an OMR assembly context. homr lists repeats/volta/codas as supported at token level; oemer does not mention them.
- Lyrics/text: Audiveris uses external OCR; Legato 2 transcribes titles/composer/annotations and reports lower CER than Audiveris and Gemini on those [opened]; Cecilia has lyric-attachment tokens and reports separate lyric CER [opened]. Lyric syllable-to-note attachment (hyphens, melismas, `<extend>`) is not covered by anything I read.
- Transposing instruments/8va: homr cannot do 8va or octave clefs (above). I found no paper that handles 8va in assembly. Recommend deriving 8va spans from detections (bracket/line symbols + `8va` text) and applying them as a layer-1 pass over affected events.

### A.5 Recommendations (A)

1. Adopt the three-layer design above. Make the layer-1 IR the single source of truth; MusicXML is a pure function of it.
2. Assembly model: pairwise relation classifier (MLP or small transformer over geometry + class + staff position) trained on *our own detector's output* (Yang et al. result: training on detector output beats training on GT, 83.97 -> 87.10 on 163 classes), with the soft-class-probability input. Generate relation labels by rendering from MusicXML with known layout [my proposal: needs a renderer that exposes element ids; Verovio SVG output carries element ids, not verified here].
3. Do chords, stems/beams/flags, dots, accidentals with deterministic geometry first (oemer-style rules) and let the classifier arbitrate ambiguous cases; keep the oemer lesson that duration rules (beam/flag count + dots) are cheap and mostly right.
4. Rhythm repair per measure per staff: choose per-event duration among candidates (from flag/beam/dot hypotheses and tuplet hypotheses) minimising summed negative log confidence, subject to (a) each voice summing to the active measure duration (or flagged as pickup/incomplete), (b) onset ordering consistent with x-order across voices/staves (BeadSolver's "tick twist" idea), (c) beam groups consistent with tuplet ratios. Exhaustive/DP per voice is tiny at measure scale. [my proposal; BeadSolver and Cuthbert are the nearest published baselines.] Fall back to flagging the measure when no assignment fits within a cost threshold, rather than silently padding (oemer pads).
5. Use the self-similarity prior of Cuthbert and Church as an extra cost term (rhythm of a measure resembles the same measure in other parts/repeats) [opened abstract only].
6. Voices: first pass from stem direction + x-overlap + staff; use "Cluster and Separate" (MIT) as a *post-hoc audit* on the quantised result, not as the producer.
7. Accidentals: implement carry-over (per measure, per octave-pitch, cancelled by barline, key signature as base, tie across barline carries) yourself with unit tests; do not rely on music21's makeAccidentals. Emit explicit `<accidental>` only when displayed in the image; derive `<alter>` from the resolved state.
8. Defer volta/repeat/clef-at-line-end/8va/transposition to a second phase but reserve fields in the IR now.
9. Baseline to beat: run Legato 2 (once released), Zeus/OLiMPiC and Audiveris/homr on the same pages and compare with the B metrics.

---

## B. Evaluation

### B.1 Metrics and what benchmarks use

| Metric | Definition (as read) | Used by | Implementation, licence |
|---|---|---|---|
| **SER / LER / CER** | Edit distance on token sequence / lines / characters, normalised by reference length | OLiMPiC/GrandStaff (Zeus), SMT, SMB baselines | trivial to implement; format-dependent (favours the format the model trains on; failed conversions count as empty) [opened Legato 2506.19065] |
| **TEDn** | Tree edit distance on MusicXML (Zhang-Shasha, O(m²n²)) with all `<note>` subtrees flattened to lower note cost; defined in Hajič jr. et al. and reimplemented by Mayer et al. Per page normalised by deletion cost of the full reference tree, so empty output = 100% (as described in Cecilia) | OLiMPiC (full-MusicXML and LMX-subset variants), Legato, Cecilia | `app.evaluation` in https://github.com/ufal/olimpic-icdar24 , **MIT**; 30-120 s per system, run system-wise; Legato truncates trees to <6000 nodes [opened both] |
| **OMR-NED** | (I + D) / (N₁ + N₂); insertions/deletions of musical objects, a substitution = 1 D + 1 I; counted per category (pitch, accidental, tie, notehead, flags/beams, dots, articulations, ornaments, grace, dynamics, clef, key/time signature, slurs, ottava, directions, arpeggios, chord symbols, lyrics, endings); symbols defined in visual notation, not in any encoding; matching limited to notes with same pitch at same measure offset | SMB (ISMIR 2025), Legato/Legato 2, Cecilia, OSSQ-OMR, Transcoda | **musicdiff** (derived from Foscarin's music-score-diff), **MIT**, Python 3.12+, music21 >= 10.5.0, converter21 >= 4.0.2; outputs visual/text/JSON `omrned`; ignores voicing by default; `notestaffposition` option compares staff position instead of pitch to avoid cascading clef/key errors [opened https://github.com/gregchapman-dev/musicdiff, https://arxiv.org/html/2506.10488v2]. No release/version could be confirmed from the repo page. |
| **Match+AUC** | Detection + assembly joint metric: global optimal matching of detections to GT, then AUC of relation precision-recall over thresholds | Yang et al. 2024 | completeOMR repo, no licence stated [opened] |
| **mAP** | Standard detection metric (COCO-style) | Yang et al. report 94.22 mAP on 20 classes | n/a |
| **MV2H** | Multi-pitch, Voice, Meter, note Value, Harmony; supports score-to-score non-aligned evaluation (`-a/-A`), MusicXML via MuseScore 3 conversion | AMT, not OMR | Java canonical, **MIT** [opened https://github.com/apmcleod/MV2H]; pyMV2H Unlicense per libraries.io [snippet], slower, no multi-tempo/chords [snippet] |
| **Note-level P/R/F1 (onset+pitch+duration)** | In mir_eval: note correct if pitch, onset (and optionally offset) match within tolerance, in Hz and seconds | AMT | mir_eval (https://github.com/craffel/mir_eval); **licence not verified here**; API is in Hz/seconds, so convert score time to seconds or write ~30 lines yourself on score-time |
| **Measure-level exact match** | no standard. BeadSolver reports "perfect", "voice match", "tick exact" measure tiers [opened 2604.20522v2]; OSSQ aggregates OMR-NED at part and system level | | write own |

**What the benchmarks use**
- **SMB** (Martinez-Sevilla et al., ISMIR 2025): 685 pages, 4,039 regions, **kern encoding, HF `PRAIG/SMB`; metrics OMR-NED (primary) and SER; dataset licence not stated on pages I opened (paper CC BY 4.0; KernScores source scans public domain where available). Baseline SMT region-level OMR-NED 57.4 (pianoform kern) to 94.1 (monophony kern) [opened https://arxiv.org/html/2506.10488v2]. Zenodo DOI listed: 10.5281/zenodo.17811446 (contents not checked).
- **OLiMPiC** (Mayer et al., ICDAR 2024): 17,945 synthetic systems, 182 LMX tokens in the dataset (224-token vocabulary overall); scanned dev 1,438 / test 1,493; CC BY-SA, http://hdl.handle.net/11234/1-5419. Metrics: SER, LER, CER on LMX; TEDn on full MusicXML and on the LMX-covered subset. Zeus: synthetic SER 11.29%, TEDn full 13.74%; scanned with augmentation TEDn full 18.40%, LMX 14.85% [opened https://arxiv.org/html/2403.13763v1].
- **OSSQ-OMR** (Kim et al., arXiv 2608.10978): 116 OpenScore string quartets paired with IMSLP scans, 24,544 system images, LMXE/kern/ABC; OMR-NED via musicdiff, no TEDn; benchmark code https://github.com/MALerLab/string-quartet-omr-benchmark; licence not stated [opened https://arxiv.org/html/2608.10978v1]. Legato scored 36.1% (synthetic) and 66.3% (scanned) system-level on it.
- **Cecilia** adds rendered-layout metrics (system-break and page-break F1, measure/staff/text IoU, normalised position error) comparing MuseScore renders of prediction and reference with identical settings [opened https://arxiv.org/html/2611.27465].

### B.2 Normalisation before comparing MusicXML

Documented in sources:
- OLiMPiC: canonicalise with MuseScore 3.6.2 (within-chord note order, voice numbering); child order per the MusicXML spec; authors say a dedicated canonicaliser should replace MuseScore. Canonicalisation lives in `TEDn_lmx_xml.py` [opened].
- Cecilia: strips encoding/source/identification children, device routing, MIDI channel, playback overrides, volume/pan/elevation; normalises instrument ids, attribute order, line endings, whitespace, negative-zero attributes; keeps notes, lyrics, titles, credits, tempo, layout and non-printing elements [opened].
- OSSQ-OMR: removes invisible elements and their associated `backup`/`forward`; round-trips checked with OMR-NED [opened].
- musicdiff: voicing ignored by default; optional staff-position-based comparison [opened]. TEDn: note flattening [opened].
- Legato: text content (titles, lyrics, expressions) not evaluated in TEDn/OMR-NED [opened].

[My proposal] for our own evaluator, in order:
1. Parse both with the same reader; resolve `divisions` to exact fractions of a whole note.
2. Drop layout: `default-x/y`, `relative-x/y`, page/system `<print>` breaks (unless evaluating layout), `print-object="no"` items and the `backup`/`forward` they induce, colours, fonts, ids, credits.
3. Renumber voices per staff by (lowest onset, then highest pitch) or compare voice-agnostically; renumber staves; sort notes within a chord by pitch.
4. Make ties explicit from either `<tie>` or `<tied>` but compare once.
5. Keep spelling (step+alter+octave) as the primary comparison, because OMR reads a notated accidental; report a secondary pitch-class/MIDI-pitch score so key-signature errors (which cascade into wrong accidentals) can be separated from pure spelling errors. musicdiff's `notestaffposition` option is the existing hook for that.
6. Expand repeats only for the playback-oriented secondary metric; keep them as symbols for the notation metric.
7. Normalise tuplets to (actual, normal, type) and grace notes to a flag, since durations are often absent.
8. Normalise rest placement (display-step/octave) and whole-measure rests (`measure="yes"`).
9. Drop beam elements if beams are derivable, but keep beam-group membership as a separate score since beams are a recognised category in OMR-NED.
10. Make sure unparseable output is scored as 100%, not skipped (Legato's SMT++ comparison shows conversion failures dominate otherwise).

### B.3 Recommendations (B)

1. Report three numbers per page and per system: **OMR-NED** (musicdiff, MIT; per-category breakdown is the diagnostic tool), **TEDn** (olimpic code, MIT; run on system crops because of O(m²n²)), and a **note-level F1** (onset, pitch spelled, duration, voice-agnostic) implemented on your own normalised IR so it is fast enough to use in CI and as a training signal. Also report measure-level exact match on the normalised form.
2. For the assembly stage alone, use Match+AUC-style joint detection+assembly scoring and per-relation PR curves; mAP for the detector.
3. Pick benchmarks that fit: OLiMPiC (grand-staff/piano systems, CC BY-SA) and SMB (full pages, **kern) for external comparability; OSSQ-OMR/OpenScore Lieder+Quartets for printed multi-instrument pages. Beware that SMB uses kern, so predicted MusicXML must go through converter21/musicdiff paths that are known to work; test this before trusting numbers.
4. Build a held-out **own** test set with MusicXML ground truth rendered via a *different* engine than the training renders, plus a small set of real scans, because synthetic-only evaluations overstate (Transcoda: 18.46% on synthetic vs 63.97% on historical scans; Mayer et al. note the test set of 50 systems implies ~8.4 SER minimum meaningful difference [opened 2606.09479]).
5. Pin musicdiff and music21 versions: musicdiff requires Python 3.12+ and music21 10.5+ and I could not confirm a tagged release.
6. MV2H is optional; its value is voice/meter/value breakdown for score-to-score comparison, but it needs MuseScore 3 conversion and Java.

---

## C. Analysis-by-synthesis and model-in-the-loop repair

### C.1 What I found

**Render-and-compare for verification.** I found **no 2023-2026 paper that renders the predicted score and automatically compares it to the input image as an error detector**. What exists:
- Sheet Music Transformer papers show rendered predictions with errors highlighted for *qualitative analysis*, and note a case where a prediction is visually identical to the input though the transcription differs [snippet from https://arxiv.org/html/2402.07596v2; I did not open that paper]. That visual-identity case is a warning: pixel comparison cannot catch enharmonic/duration-equivalent differences.
- Cecilia renders prediction and reference with MuseScore using the same settings and compares layout geometry (system/page breaks, measure/staff/text IoU, position error) [opened]. This is render-vs-render, with a reference score, not render-vs-input.
- A Japanese patent (display of original and synthetic image side by side) and a 2017 Stanford CS231n report (re-create the measure and compare visually) are the older precedents [snippets].

**LLM/VLM correction and verification.** I found **no verified work using an LLM/VLM to correct OMR output**.
- MusiXQA (Chen et al.): GPT-4o gets 4.0% accuracy on OMR-style questions and 5.5% on chords, 68.9% on OCR; a LoRA-tuned Phi-3 with kern+ reaches about 68% on OMR [opened https://arxiv.org/html/2506.23009]. Frontier VLMs cannot reliably read scores.
- Legato 2 goes the other way: its transcription is supplied as context to GPT-5 / Gemini 3.1 Pro, lifting Gemini on SSMR-Bench from 71.4% to 92.7% [opened]. OMR helps the LLM, not vice versa.
- OmniScore-Bench (3,000 questions, 12 VLMs, six aspects, 24 subtypes) exists; I only read the abstract page https://arxiv.org/abs/2611.17870 (full PDF exceeded size limits/unreadable), so I cannot say what it concludes about verification.
- "StaffGuard", a transformer post-processor for OMR symbolic output, appears in a University of Innsbruck thesis [snippet only; PDF unreadable] https://ulb-dok.uibk.ac.at/ulbtirolhs/download/pdf/12353929. Unverified.
- LEGATO notes **kern is fragile to missing tabs, ABC more robust; the LMX paper notes one error can invalidate MusicXML [opened]. This argues for a typed IR plus a validating writer rather than LLM repair of XML.

**Confidence estimation and flagging.**
- homr PR #244 (open draft, Nov 26 2026) adds per-note decoder softmax probability and margin over runner-up. The maintainer says he found "little correlation between confidence and errors" and that the transformer "can be wrong while highly confident" [opened https://github.com/liebharc/homr/pull/244]. This is the only direct OMR evidence I found, and it is negative for raw decoder confidence.
- Tuggener et al., TISMIR 2024 ("Real world music object recognition"): model ensembles with prediction fusion that give a confidence rating per prediction; adversarial domain adaptation raises 36.0 -> 48.9 mAP on real IMSLP/Petrucci data; augmentation scheme 36.0 -> 73.3 [snippet; PDF fetch timed out]. Code raember/s2anet branch TISMIR_publication [snippet].
- Non-OMR practice (confidence + stability + consistency checks for routing to review) is established but I did not find an OMR validation of it.
- Structural consistency (measure duration vs time signature, voice overlaps, impossible accidentals) is a signal that needs no model confidence; BeadSolver's "tick twist" and quality score are examples of such diagnostics [opened].

**Self-training / pseudo-labelling on unlabelled scans.** I searched specifically and found **no OMR paper that uses it**. What exists:
- Tuggener et al. (adversarial domain adaptation, above).
- Mayer et al. 2026 (arXiv 2606.09479): Smashcima-rendered synthetic manuscripts plus fine-tuning on 59 real systems; SER 41.3 -> 33.2 best; explicitly lists unsupervised domain adaptation as future work [opened https://arxiv.org/html/2606.09479v1].
- Legato / Legato 2 / Transcoda: synthetic-only training transfers to real scans; Legato 2 fine-tunes only the system segmenter on 512 IMSLP pages [opened]. SMT++ uses curriculum learning with synthetic + real [snippet].
- Adjacent evidence from OCR (AT-ST) says self-training gave negligible gains on printed text in prior work [snippet] — a caution, not evidence about music.

**Human-in-the-loop correction.**
- Audiveris ships an editor ("OMR editor to correct remaining errors") [opened https://github.com/Audiveris/audiveris].
- Neon/Neon2 + Rodan (DDMAL) correct square-notation OMR output in the browser via Verovio; Neon2 highlights wrong-staff and misclassified items [snippet; relevant only as an interface idea, not CWMN].
- ISMIR 2020 "Data quality matters: iterative corrections on a corpus" quantifies how MIR results change across correction rounds of OMR MusicXML for Mendelssohn quartets [snippet, https://archives.ismir.net/ismir2020/paper/000235.pdf].
- MIT thesis on validating OMR with MIDI data [URL returned HTTP 429, not read] https://dspace.mit.edu/bitstream/handle/1721.1/127516/1193029222-MIT.pdf
- I found **no quantitative post-correction time/effort study** for modern OMR.

### C.2 Recommendations (C)

1. Do **not** build verification on pixel diff of render vs input as the first line. Better order [my proposal]:
   1. *IR consistency checks* (free, high precision): measure sums, beam/tuplet consistency, accidental/key plausibility, spanner endpoints resolved, no overlapping events in a voice, pitch range per clef.
   2. *Symbol-level re-detection check*: render the IR with Verovio or MuseScore (with element ids), run our own detector on the render, match against the input detections with the same Hungarian matching used in Match+AUC, and flag unmatched or class-mismatched symbols per measure. This compares symbol sets in a shared representation instead of pixels, so it is robust to engraving differences, and every flagged symbol has a back-pointer. It uses machinery we already have. It still cannot detect a systematic detector error (same mistake on both sides), and the SMT visual-identity example shows semantic-equivalent errors will pass.
   3. *Layout-aligned metrics* à la Cecilia (measure/staff boxes on the render vs input) only for gross failures like missing measures or wrong system breaks.
2. Confidence: calibrate on held-out pages by logistic regression on [detector score, relation probability, rhythm-repair cost, consistency-check hits, ensemble disagreement]; do not trust decoder softmax alone (homr maintainer's finding). Report calibration as AUROC of "measure has at least one error" using musicdiff per-measure output as label.
3. LLM/VLM: treat as optional and late. If tried, use it as a *proposer of alternatives for flagged measures* with the constrained IR validator accepting or rejecting, never as a free rewriter. Evidence that frontier VLMs read scores reliably is absent (GPT-4o 4.0% on OMR tasks in MusiXQA). Evidence that OMR text *helps* VLM reasoning is positive (Legato 2).
4. Self-training: no OMR evidence either way; the most credible near-term path is synthetic-render pretraining plus small real fine-tuning (Mayer et al. 2026; Legato 2 uses real data only for the segmenter). If we attempt pseudo-labels on IMSLP scans, only keep pages where IR checks pass and re-render-match score is above a high threshold, and measure the change on a fixed human-verified real set. Treat as an experiment.
5. Review UI: highlight flagged symbols on the source image by node id, offer the competing alternatives retained in layer 0/1 (duration candidates, accidental on/off), and re-run rhythm repair after each edit. Audiveris's editor is the closest open reference (AGPL; study, don't copy).

---

## Could not verify / gaps

- Pacha et al. 2019 and Penarrubia et al. 2023 content (page 404 / PDF unreadable); Jin and Raphael 2015 (host down); Cuthbert ISMIR 2014 PDF unreadable (abstract read from MIT DSpace).
- Audiveris SIG page (404 on fetch) and the RHYTHMS step page ("Documentation not yet provided"); Audiveris voice/rhythm logic would need a source read.
- Licences not verified: mir_eval, LMX PyPI package, `musicxml` Python library, completeOMR (none stated), music_semantic_reconstruction, SMB dataset, OSSQ-OMR dataset/code, Legato code (repo URL only from paper: https://github.com/guang-yng/legato; weights/licence unstated), Zenodo 10.5281/zenodo.17811446 contents.
- No tagged release/date confirmable for musicdiff, Verovio, music21, partitura, homr, Audiveris from the pages opened.
- OmniScore-Bench, Cecilia (last 48k chars), Legato 2 appendix, BeadSolver (last 84k chars), and de Lambertye thesis results chapters not fully read.
- No literature found for: ILP/DP rhythm repair in OMR, GNN assembly on printed polyphonic scores, automatic render-vs-input verification, LLM-based OMR correction, self-training/pseudo-labels for OMR, and quantitative OMR post-correction effort. Absence is relative to my searches, not proof.
- The `<pitch>` written-vs-sounding convention with `<transpose>` and the direction convention of `<octave-shift>` were read from the spec summary but not tested in a renderer.
