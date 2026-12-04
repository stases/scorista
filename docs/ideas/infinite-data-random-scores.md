# Random scores as training data: the "infinite data" idea

- Conclusion: the claim holds for the cell reader, holds partly for layout, and fails for anything that learns rhythm or musical context.
- Recommendation: adopt random scores as about half of a mixture with real-corpus renders, never as the only data.
- First step: build the sampler now and use it as an endless test generator for the M2 round trip. That needs no GPU.

| Stage | What it must learn | What random content teaches | Verdict |
|---|---|---|---|
| Layout detector | Page structure: systems, staves, barlines, text blocks | Notes are harmless filler. Random page layouts teach nothing useful | Random notes yes, random layout no |
| Cell reader | Symbol shapes, height on the staff, short-range context | Shapes and geometry correctly. Class frequencies and co-occurrence wrongly | Yes, in a mixture |
| Cell assembler, rule-based (M2) | Nothing; it is code | Not applicable | Ideal as a test generator |
| Cell assembler, learned (M6) | Which rhythms are valid and which are likely | Validity, if the grammar enforces it. Likelihood wrongly | Harmful alone |
| Stitching | State along a staff; partners of ties and slurs | Correct, if long-range links are sampled coherently | Good as tests |

Design report for the owner, 2026-12-04. It changes nothing in `PLAN.md`. The table is my reading; section 3 argues it.

Every claim below carries a label:

- "Measured": a number from this project, with its scope in brackets.
- "From a source": a linked paper or page. "Opened" means I read it.
- "My reading": my judgement.

Three points behind the recommendation, all my reading:

- Volume is not the gain, because real content is already plentiful. The gains are rare-symbol coverage, zero test contamination and zero licence burden.
- The bigger risk is the single renderer. Random notes do nothing against it.
- No published work reports numbers for random content on a symbol detector. Experiment 1 would be new evidence.

## 1. Goal

Decide whether scorista should train on procedurally sampled scores, for which model, and in what form.

In scope: the unconditional sampler and the endless-stream regime. Generation aimed at model uncertainty is the companion report's topic; section 4.7 gives the interface.

## 2. Definitions

A lookup table. Skip it and return when a term is unclear.

| Term | Meaning |
|---|---|
| Staff | The five horizontal lines that music is written on |
| Bar (measure) | A time slice of music between two vertical barlines |
| Cell | One staff in one bar. The project's unit of work |
| System | Staves that sound together, read left to right as one line of the score |
| Strip | The image of one system, rendered without the rest of the page |
| Staff position | Integer height of a note: 0 on the middle line, +1 per line-or-space step up |
| Ledger line | A short extra line for a note above or below the staff |
| Clef | Sign at the staff start that maps positions to pitches |
| Key signature | Sharps or flats at the staff start that apply to every bar |
| Accidental | A sharp, flat or natural sign in front of one note |
| Time signature | Two digits that fix how much duration a bar holds |
| Notehead, stem, flag | The oval; its vertical line; a hook on the stem that halves the duration |
| Beam | A thick line joining several stems. It replaces flags |
| Rest | A symbol for silence with a duration |
| Tuplet | A group in an irregular division, for example three notes in the time of two |
| Grace note | A small ornamental note with no counted duration |
| Tie, slur | A curve joining two notes of equal pitch; a curve over different notes |
| Voice | One independent line of music. Two voices can share a staff |
| Chord | Several noteheads on one stem |
| Octave line | A bracket that means "play an octave away from what is written" |
| Engraving | The typesetting of music: spacing, glyph shapes, line widths |
| Renderer | Software that engraves a score file into an image. Here Verovio |
| MEI, MusicXML | Two XML score formats. Verovio loads both |
| Prior | What a model expects before it looks: class frequencies and co-occurrence |
| Real-corpus render | An image rendered from the score of a real composition |
| Real-statistics data | Data whose notes come from real music: held-out real-corpus renders or real scans |
| Grammar-valid random score | Sampled notation that obeys notation rules and carries no musical intent |
| Recipe | Everything needed to redraw a sample: sampler version, seed, settings, renderer options |
| Pool | A stored set of rendered samples that training reads from |
| px, dpi | Pixels; pixels per inch of paper |
| Error rate | Share of wrong symbols. Lower is better |
| mAP, AP | Detection accuracy on a 0 to 100 scale. Higher is better |

## 3. Analysis: is the claim true?

### 3.1 What others measured

| Finding | Numbers | Setting | Label |
|---|---|---|---|
| Random beat real at equal count; half-and-half beat both | Error 0.284 random, 0.337 real, 0.260 mixed; 63,000 staves each | Handwritten single-voice staves, sequence model | From a source, opened: [Mashcima thesis](https://github.com/Jirka-Mayer/BachelorThesis) |
| Random content hits a floor when images are otherwise identical | 11.5% at 150,000 random scores; 3.3% with about 1,170 real ones; 50 real staves cut 17% to 10% | Printed chords on one staff, sequence model | From a source, opened: [homophonic study](https://link.springer.com/article/10.1007/s13735-023-00278-5) |
| A mixture keeps both prior and coverage | Known words: 93.7 word list, 83.2 random, 93.0 mixed. Unseen words: 61.0, 73.3, 80.1 | Text recognition, 7M images per set | From a source, opened: [vocabulary study](https://arxiv.org/abs/2005.03959) |
| Random layouts do not help a layout detector | mAP change −0.8 to +1.0; structured layouts +0.4 to +1.6 | Document layout, 300,000 pages | From a source, opened: [DocLayout-YOLO](https://arxiv.org/abs/2410.12628) |
| One renderer transfers badly without render randomisation | 89.7 falls to 72.1 on a second renderer | Chemistry diagrams | From a source, opened: [MolScribe](https://arxiv.org/abs/2205.14311) |

- From the sources: rows 1 and 2 disagree on which is better alone. They agree that a mixture wins.
- My reading: row 1 tests on hard real handwriting, where coverage matters. Row 2 tests on clean renders, where the prior matters.
- From sources (appendix A): published OMR systems render real music with random engraving. None samples the notes.

### 3.2 Stage by stage

#### Layout detector

- My reading: it learns page structure. Notes are texture between barlines, so random notes are harmless.
- From a source, opened (row 4): random layouts did not help. Sample the page plan from a layout grammar fitted to real pages.

#### Cell reader

- My reading: the renderer applies the same engraving rules to any content. Shapes and geometry are right even for meaningless music.
- My reading: the priors are wrong: class frequencies, typical positions, accidentals given the key. Priors matter most on ambiguous images.
- From a source (project note `research/06`, not re-opened): ledger-line notes were under a fifth of notes and 44 to 56% of errors.
- My reading: random sampling fills exactly that tail. A real corpus cannot supply it in bulk.

#### Cell assembler

- My reading: the rule-based version needs no training data. Random valid bars are property tests: each must survive the round trip.
- My reading: the learned version must know which rhythms are likely, to repair a missed dot. Random rhythm teaches the wrong likelihood.
- From a source, opened (row 2): its authors blame the 11.5% floor on "the underlying (musical) language model".
- From a source, opened (row 1): the random-only model wrote impossible time signatures on 5 of 7 staves. The real-trained one made none.

#### Stitching

- My reading: stitching is mostly code. It needs long scores with coherent links, and rare events on demand.
- Measured (this milestone, 131,219 quartet bars, reported to me): clef changes in 1.3% of bars, octave lines in 0.16%, multi-bar rests in about 0%.

### 3.3 Wrong priors that random content teaches

| What | Wrong how | Who is hurt | Fix |
|---|---|---|---|
| Class frequencies and positions | Flat instead of long-tailed; far ledger notes as common as mid-staff notes | Cell reader: false rare symbols on blurry input | Mixture; thresholds set on real-statistics data; position is also measured from the lines |
| Spacing and density | Every bar equally busy | Cell reader, layout | Sample a density per score; fit it to the corpus |
| Beaming | One fixed rule, for example one beam group per beat | Cell reader, slightly | Sample a beaming convention per score |
| Second voice | Two unrelated lines that collide | Cell reader, assembler | Templates: held note plus moving line; parallel rhythm; shared notehead |
| Rhythm patterns; accidentals against key | All subdivisions equally likely; double flats beside double sharps | Learned assembler, stitching checks | Train the assembler on real statistics; key-aware accidental rule |

The table is my reading. I saw the accidental clash in my own prototype render (appendix D).

Where random content is actively harmful:

- My reading: random-only training of any model that uses context. That includes a second, sequence-style reader.
- From a source, opened (row 1): uniform random symbols without a grammar. They "cannot be rendered and are nonsensical".
- From a source, opened (row 4): random page layouts. "Random layouts is unsuitable for document pre-training."
- My reading: random data as a test set or for checkpoint selection. It measures fit to the sampler, not to music.

### 3.4 What "infinite" buys

- From a source, opened ([Deep Bootstrap](https://arxiv.org/abs/2010.08127)): with fresh samples every step, training optimises the population loss of the stream directly.
- My reading: nothing can be memorised, so validation on the stream is uninformative. Select checkpoints on real-statistics data only.
- From sources, opened (row 2; [detection study](https://arxiv.org/abs/1804.06516)): returns flatten early. Ten times more random scores gave under 1 point. Detection saturated near 10,000 to 50,000 images.
- My reading: real content is not scarce either. PDMX alone should yield tens of millions of cells (not measured).
- My reading: "infinite" buys control and cleanliness, not accuracy through volume. Experiment 2 tests this.

## 4. Design

### 4.1 What "random" should mean

| Approach | Covers | Cannot cover | Use it for |
|---|---|---|---|
| Uniform random symbols | Isolated shapes; perfect class balance | Valid bars, beams, stems, collisions. Often cannot be rendered | Pasting rare glyphs into pages, nothing else |
| Grammar-valid random music | Any construct and any rare case on demand | Conventions that nobody wrote into the grammar | Random half of the cell-reader mixture; all tests |
| Statistics-matched sampling | Real first-order priors, cheaply | The tail: it reproduces the corpus's rarity | Default probabilities of the sampler; assembler training |
| Mutated real scores | Real co-occurrence and layouts; forced tails by transposition and clef swaps | Constructs absent from the corpus. Inherits import noise and test-work contamination | Real half of the mixture |
| Cell-only sampling, no page | Fastest; exact control | Neighbours at crop edges, barlines through staves, layout, stitching | Not recommended as a source |

- My reading (the table too): build one sampler, not five. Each choice mixes a corpus-fitted probability with a uniform one, by one weight.
- My reading: weight 0 is statistics-matched sampling. Weight 1 is flat random music. Quotas add the tail on top.
- From a source, opened (vocabulary study): gains from the random share stopped near 50%. Start there.
- From a source, opened ([SMT++](https://arxiv.org/abs/2405.12105)): mutation has precedent. That system transposes and distorts real excerpts.

### 4.2 The sampler

```
 seed + settings
     │
     ▼
 1 score skeleton    parts, clefs, key signature, time signature, number of bars
 2 bar texture       one voice | two voices | whole-bar rest | chords
 3 rhythm tree       bar → beats → halves | thirds | dotted pairs | rests
 4 positions         a walk on staff positions, with quotas for far ledger lines
 5 accidentals       drawn only where key and bar state require; rare ones by quota
 6 links and marks   ties, slurs, tuplets, grace notes, clef changes, octave lines
 7 validator         exact bar sums, every link has a partner, legal ranges
     │
     │  event list = ground truth for assembly and stitching
     ├──► MEI text ──► generator (Verovio + resvg) ──► image + symbol labels ──► checks
     └──► MusicXML  (reference for the M2 round trip)
```

What the sampler guarantees (my reading; full rules in appendix C):

- Bar durations add up, in exact fractions, per voice.
- Beams follow the metre: a beam group is a subtree of the rhythm tree.
- Voices are consistent: each voice fills its bar.
- Accidentals agree with the key signature and with earlier accidentals in the bar.
- Ties and slurs have partners: a tie joins the next note of equal pitch in the same voice.

Two facts behind the design:

- Measured (one bar, by me): Verovio adds no beams by itself. Four eighth notes without a beam element drew four flags.
- My reading: sample staff positions, not pitches. Position is what the detector sees, and it is where the tail lies.

Settings (my reading): one probability per construct, the corpus-against-uniform weight, the position step distribution, a quota per class and position.

### 4.3 What must be covered

| Feature | Rate in the quartet corpus | Proposed sampler rate |
|---|---|---|
| Second voice on a staff | 1.9% of bars | 10 to 15% |
| Clef change inside a part | 1.3% | 5% |
| Octave lines | 0.16% | 2 to 3% |
| Multi-bar rests | About 0% | 1 to 2% |
| Tuplets; grace notes | 11.6%; 5.4% | Keep; add nested tuplets near 1% |
| Three or more ledger lines; rare clefs; six or seven sharps or flats; double accidentals | Not counted | Quota per class and position |
| Chords of four or more heads; two voices sharing a notehead | Not counted | Quota per class |

- Measured (this milestone, 131,219 bars, reported to me): the middle column.
- My reading: the right column holds starting values. Set quotas so each class-and-position pair has a few thousand examples.
- My reading: notes written on a neighbouring staff, as in piano music, wait for the piano milestone.

### 4.4 The engraving side

#### What Verovio can vary

- Measured (option list of 6.4.1, read by me): spacing, staff size, page size, a dozen line widths, beam slope, slur and tie shape, five fonts.
- Appendix B lists about 60 useful options with their ranges.
- Measured (by me, one score): `unit` changes staff size against the page. At 6 a system held 5 bars; at 12 it held 3.
- Measured (this milestone, reported to me; repeated by me on one score): `scale` alone changes no layout.
- My reading: options change proportions, not rules. Accidental stacking, beam slopes, collision handling and glyph designs stay Verovio's.

#### What a second renderer adds

- My reading: different rules. That is the part options cannot reach.
- From a source, opened ([PyPI metadata](https://pypi.org/pypi/lilypond/json)): LilyPond ships as a Linux wheel. It needs no root on the cluster.
- My reading: owning the sampler removes the weak converter. The sampler writes LilyPond input directly from its event list.
- From a source (project note `research/04`, not run): LilyPond can tag drawn objects in its SVG. Boxes then come from geometry, as now.
- From sources ([homr notes](https://github.com/liebharc/homr/blob/main/Training.md), opened; `research/04`): MuseScore runs from an AppImage. Its route to per-symbol labels is unproven.
- My reading: order of work is Verovio options first, then one LilyPond trial. MuseScore only if errors point to it.

#### How labels stay exact

Three checks exist: every drawn mark has a label; position from the lines equals position from pitch and clef; sampled boxes match the ink.

- Measured (this milestone, reported to me): labels come from drawn geometry. Mean edge error is 0.27 px.
- My reading: options therefore cannot pull labels away from the ink. The run below supports that on a small sample.
- Measured (by me: 20 strips, 12 randomised options, five fonts, login node): 0 unlabelled marks in 6,241 labels. Both position routes agreed on 1,666 of 1,666 noteheads.
- Not measured: the box-against-ink check on random scores. I opened one strip by eye and no label overlay.
- My reading: run the three checks on every rendered batch and reject a batch that fails. The position check works for any renderer.

#### Scan-like damage

It is an interface only: `(image, boxes, seed) → (image, boxes)`. My reading: store clean renders and apply damage in the loader. `research/04` covers the rest.

### 4.5 Output format and generator changes

- My reading: emit MEI for rendering. It is Verovio's native format, and it states beams, stems and clef changes explicitly.
- Measured (by me, 12 random four-staff scores): all 12 loaded with an empty Verovio log.
- Measured (by me, one score): the sampler's ids came out as SVG group ids, 48 of 48. Events join to symbol labels by id.
- My reading: write MusicXML from the same event list. The M2 round trip compares against it.

The generator needs six small changes (my reading):

1. Load a score from a string, not only from a file path.
2. Take renderer options and a raster resolution per sample. The width is fixed at 2480 px today.
3. A one-system mode. Measured (by me, one score): `systemMaxPerPage` 1 with `adjustPageHeight` gave six strips from 24 bars.
4. Store a recipe per sample. Pixels become a cache.
5. Run the three checks per batch and reject failures.
6. Write the sampler's events to the evaluator-only file. They do not depend on Verovio's import.

### 4.6 Speed, storage, and what "infinite" means here

| Quantity | Value | Label |
|---|---|---|
| Full-page path | 0.56 pages per second per core; about 89,000 cells per CPU-hour | Measured (this milestone) times measured (by me: 44 cells per random page) |
| One-system path, 300 dpi | About 125,000 cells per CPU-hour | Measured (by me, login node, one process, 20 strips), scaled to cluster speed |
| One-system path, 12 px staff space | About 213,000 cells per CPU-hour | Same; one strip timed |
| Storage per million cells | 4.9 GB of clean greyscale images at 300 dpi; 2.9 GB at 12 px; 0.7 GB of labels | Measured (by me, 96 cells) |
| One GPU consumes | 300 to 1,000 cells per second | My reading; not measured |
| One GPU's 16 cores produce | 560 to 940 clean cells per second | From rows 2 and 3 |

Is the one-system path valid and faster?

- My reading: valid for the cell reader. A system keeps true neighbours on all four sides.
- My reading: not valid for layout or stitching, which need pages. A single-bar render is not valid at all: its crop edges are empty.
- Measured (by me, 6 renders at 300 dpi): rasterising costs about 0.12 s per megapixel for pages and strips alike. Skipping the page saves little.
- Measured (this milestone, and by me): label parsing fell from 0.63 s per page to 0.065 s per strip. Random scores carry no text.
- My reading: the savings are no text and a lower raster resolution. Together they give about 2.4 times.

What "infinite" means on this cluster (my reading unless marked):

- Realistically, "infinite" means that no cell is seen twice. For the cell reader that is borderline feasible: a GPU's own CPU share roughly feeds it.
- Not measured: damage cost, parallel scaling, the trainer's real consumption. Experiment 0 measures all three.
- A 100 GPU-hour run sees about 180M cells. Keeping them would need about 520 GB. Keep recipes instead.
- From a source (`docs/cluster.md`): data lives on one node, limited to 8 running jobs and 128 CPUs. Render in one many-core job, not a job array.
- Start with a fixed pool of 1M to 3M cells, because experiments need equal, repeatable sets. Go online only if experiment 2 says so.
- The layout detector needs no stream. A pool of 30,000 to 100,000 pages costs 15 to 50 CPU-hours.

### 4.7 Interface to the companion idea (targeted generation)

All four points are my reading.

- The sampler's settings are a plain table of probabilities and quotas. A targeting module only rewrites that table.
- The sampler also accepts a forced cell, for example "flat on position −6, alto clef, inside a beam".
- Every cell carries its recipe and feature tags, so errors can be counted per setting.
- A fixed unconditional share, at least half, keeps targeting from drifting the prior. Test sets never change.

## 5. Risks, ranked

| Rank | Risk | Why it ranks here | Test that shows it |
|---|---|---|---|
| 1 | Shortcut features of the one renderer | Largest documented effect; endless data from one renderer invites longer overfitting | Experiment 5: DeepScoresV2 pages and a held-out font, against held-out Verovio renders |
| 2 | Low-resolution real test pages | Certain: the staff space is about 7 px. Ambiguity favours priors and can hide every other effect | Experiment 5: shrink held-out renders to 7 px; see whether the random-against-real gap grows |
| 3 | Wrong prior lowers accuracy on real music | Likely for random-only; small in a mixture, by the vocabulary study | Experiment 1: mixture against real-only on common classes; rare-class false alarms on real pages |
| 4 | Assembler learns rhythm from noise | Large if done, and avoidable by design | Experiment 4: repair accuracy on held-out real bars |
| 5 | Evaluation contamination | Random data lowers it; the real half can still leak | Join training scores to work ids; compare the 7 test works with other held-out works on clean renders |

The ranking is my reading. Evidence and remarks:

- Risk 1. From a source (project note `research/06`, not re-opened): a detector fell from 87.6 to 36.0 AP between synthetic pages and real scans.
- Risk 2. From the same note: detectors dropped steeply outside a staff space of 8 to 12 px. A higher-resolution real set is needed.
- Risk 3. My reading: a label-free signal exists. Count notes whose predicted and measured positions disagree, on any real page.
- Risk 5. Measured (this milestone): 197 of 209 DeepScoresV2 test pieces also sit in its training split. Fit sampler probabilities on training works only.
- A smaller sixth risk, my reading: sampler bugs. Symbol labels stay right, since they come from geometry. Event labels can be wrong; the validator and round trip catch that.

## 6. Experiments

GPU-hours assume 500 cells per second on one RTX 6000 Ada. That figure and all sizes are my reading; experiment 0 replaces them.

| # | Experiment | Size | Decision it settles | Result that stops it |
|---|---|---|---|---|
| 0 | Speed and validity: 100,000 strips in one 32-core job; one short training run | 1 GPU-hour, 15 CPU-hours, 8 agent-hours | Pool or online; all sizes below | Over 5% of random scores fail the checks after two repair rounds |
| 1 | Content at equal sample count: real-corpus renders, random scores, half-and-half; 1M cells each | 6 runs, 35 GPU-hours, 12 agent-hours | Whether to adopt, and the random share | Mixture worse than real-only on both real tests, with no gain on rare classes |
| 2 | Equal compute and scaling: random pools of 30,000 to 3M cells, never-repeat, real-only, mixture | 8 runs, 90 GPU-hours, 6 agent-hours | Pool size; whether to build online generation | Curve flat beyond 1M cells: keep the pool, drop online generation |
| 3 | Which grammar rule matters: five random sets, one rule relaxed in each | 5 runs, 28 GPU-hours, 5 agent-hours | Where sampler work pays; whether statistics matching is needed | No set moves real-test accuracy beyond seed spread: keep the simplest grammar |
| 4 | Rhythm prior for the assembler: a small rhythm model fitted on real, random, or both | 0 to 2 GPU-hours, 5 agent-hours | Training data for the learned assembler | Random-only repairs clearly worse and the mixture no better: real statistics only |
| 5 | Renderer and resolution: hold out one font; add low-resolution damage | 3 runs, 17 GPU-hours, 6 agent-hours | LilyPond trial now or later; working resolution | Cross-renderer drop over 10 points: build the second renderer before more data work |

Total: about 170 GPU-hours and 42 agent-hours. Appendix F holds the protocol. The three points that matter most:

- Tests are always real-statistics data: held-out real-corpus renders, DeepScoresV2 cut into cells, real scans. Never the random stream.
- Experiment 1 holds the detector, engraving options and damage equal. Only the notes differ.
- I would drop the whole idea for training if experiment 1 stops as described. Random scores would remain as tests.

## 7. Fit to the plan

The decided points in `PLAN.md` section 1 stay. Random scores fit "build on perfect generated ground truth first".

| Milestone | Piece | Change to the task tables |
|---|---|---|
| Now, or at the start of M1 | First sampler version, validator, MEI output, string loading in the generator | One new task (design work, Opus) |
| M1 | Randomised renderer options with the three checks; one-system mode; recipes | Extend the batch-rendering task |
| M1 | Coverage table: random scores fill features with zero real examples | Add to the accepted change on coverage |
| M2 | Round trip on random scores, per feature; damage test on random bars | One new row; the exit criterion on real scores stays |
| M3 | Experiments 0, 1, 2, 3 and 5. The mixture is the first data step | Fetch PDMX after experiment 1, not before |
| M4 | Pages with random notes and structured layouts, as extra training pages | One comparison with and without them |
| M6 | Experiment 4 decides the learned assembler's data | One line in the M6 plan |

Two rows of the plan's risk table change (my reading):

- "Rare position classes starve": the response becomes quotas in the sampler, checked on real ledger-line notes.
- "Only one renderer": test it in M3 with DeepScoresV2 and a held-out font. Do not wait for M5.

Buildable now, without waiting (my reading):

- The first sampler version. It needs only the standard library and touches no stage format.
- The option table of appendix B with the three checks around it.
- The converter from DeepScoresV2 to cells, and a class-by-position frequency table from it and from the OpenScore training works.

## 8. Open questions for the owner

Remarks inside the questions are my reading.

1. Is a mixture acceptable, or is independence from every corpus a goal in itself? The evidence favours the mixture.
2. How many of the 128 CPUs on the data node may rendering use while training runs?
3. May a LilyPond trial start in M3? LilyPond is GPL software, used here as an external tool.
4. Which real pages form the development set? Every experiment here needs one (`docs/critiques/RESPONSE.md`, question 2).
5. Should PDMX wait for experiment 1? If OpenScore plus random scores suffice, PDMX's licence caveats can wait.
6. Can higher-resolution scans of the 7 test works be downloaded by hand? At 7 px per staff space the test may separate nothing.

---

## Appendix A. Sources

Web pages were read through a fetch tool that summarises them; quotes are that tool's. Three PDFs I read as extracted text: the vocabulary study, the Mashcima thesis, the homophonic study.

OMR, opened:

| Source | What I took from it |
|---|---|
| [Homophonic OMR with synthetic music generation, 2023](https://link.springer.com/article/10.1007/s13735-023-00278-5) | A random note generator. Error 17.3% at 1,500 scores, 12.4% at 15,000, 11.5% at 150,000. Real content: 3.3%, trained on 60% of 1,954 staves. 50 real staves cut 17% to 10%. 400 real staves plus synthetic: 4.6%, against 6.4% real-only. Train and test images were made the same way, so the gap is content only. The pitch method mattered: the worst gave about 40% error |
| [Mashcima bachelor thesis, 2020](https://github.com/Jirka-Mayer/BachelorThesis) | Random staves in which "duration per measure is not correct, pitch is almost random". Errors 0.337, 0.284, 0.260, 0.251 for real, random, half-and-half, and both in full. Time-signature mistakes on 0, 5, 1 and 2 of 7 staves. The author credits class balance |
| [SMT++ full-page OMR](https://arxiv.org/abs/2405.12105) | Real excerpts, distorted by "transposition, rythm and offset distortions". Synthetic-only error 38.9 and 65.4% on two real sets; 14.1 and 25.8% after fine-tuning on under 100 pages |
| [Full-page handwritten monophonic OMR](https://arxiv.org/abs/2609.05662) | Real bars recombined at random. "What matters most in synthetic data is page layout and notation conventions, not visual resemblance to handwriting" |
| [Transcoda](https://arxiv.org/abs/2605.10835) | 216,298 real sources, no sampled notes. Removing sample concatenation cost 14.3 points on real scans |
| [MusiXQA](https://arxiv.org/abs/2506.23009) | Random notes from chord heuristics. "The generated notes do not need to be musically coherent". No real-scan test, so no evidence either way |
| [OMR for real-world manuscripts](https://arxiv.org/abs/2606.09479) | Realistic glyphs gave 12 to 13 points before fine-tuning and nothing after fine-tuning on 59 real systems. One standard deviation on a 50-system test was 4.2 points |
| [DeepScores: open issues](https://arxiv.org/abs/1810.05423), [Deep Learning in the Wild](https://arxiv.org/abs/1807.04950) | A detector pretrained on "fully synthetic scores where the classes are fully balanced". Rare symbols: "we automatically compose music containing those symbols". Preliminary gains; no numbers |
| [copisteria](https://github.com/kobimusic/copisteria) | 31,800 pages from 28,000 real scores in random engraving styles. Renderer not published. Staff space 10.6 px at inference |
| [homr training notes](https://github.com/liebharc/homr/blob/main/Training.md) | Real content. Two renderers: MuseScore run from an AppImage; Verovio with random font and size |
| [Active learning for OMR](https://arxiv.org/abs/2611.25975) | Selects real pages to label. Belongs to the companion report |

Other fields, opened:

| Source | What I took from it |
|---|---|
| [On vocabulary reliance, 2020](https://arxiv.org/abs/2005.03959) | 7M images per set. Most local model: 92.3 word list, 84.2 random, 91.2 mixed on known words. Gains stop near 50% random |
| [What is wrong with scene text recognition comparisons](https://arxiv.org/abs/1904.01906) | 20% of two synthetic sets (81.3%) beat all of either one (80.0, 75.6). From 20% to 100% of the data: 81.3 to 84.1%. "The diversity of training data can be more important than the number of training examples" |
| [Real datasets only for scene text](https://arxiv.org/abs/2103.04400) | 276,000 real images matched 16M synthetic. At equal size, synthetic was about 10 points lower |
| [SynthTIGER](https://arxiv.org/abs/2107.09313) | Fixing the length distribution gave +2.1 points. Guaranteeing rare characters gave +1.0 to +2.5 |
| [MolScribe](https://arxiv.org/abs/2205.14311) | One million real molecules, not random graphs. Without render and molecule augmentation: 89.7 to 72.1 on a second renderer |
| [DocLayout-YOLO](https://arxiv.org/abs/2410.12628) | Random-layout pretraining: 0.0, +1.0, −0.8, −0.3 mAP on four sets. Structured layouts: +1.6, +1.3, +0.4, +0.4 |
| [Domain randomisation for detection](https://arxiv.org/abs/1804.06516) | Saturation near 10,000 images with pretrained weights, 50,000 without. With fine-tuning on real data it beat real-only by 2.1 AP |
| [Structured domain randomisation](https://arxiv.org/abs/1810.10093) | Placement by scene structure: 65.6 AP. Uniform placement: 38.8. 25,000 images each |
| [Deep Bootstrap](https://arxiv.org/abs/2010.08127) | Fresh samples every step: generalisation "is largely determined by ... optimization speed in online learning" |
| [Verovio book, fonts](https://book.verovio.org/advanced-topics/smufl.html), [PyPI: lilypond](https://pypi.org/pypi/lilypond/json) | Only Bravura and Leipzig cover every glyph; custom fonts load from a zip after preprocessing. A Linux wheel of LilyPond exists |

Not opened by me:

| Source | Status |
|---|---|
| Real-scan detection study: 87.6 to 36.0 AP; the 8 to 12 px finding; no detections on a rescanned set | Project note `research/06`, which opened it |
| Position-class study: ledger-line error share; 13 of 67 classes under 10 examples; the floor of 20 to 50 examples per class | Project note `research/06`, which opened it |
| PrIMuS, GrandStaff, DeepScores, DoReMi, SMB, LEGATO, OLiMPiC: all render or scan real music | Project notes `research/01`, `04`, `12` |
| Chemistry model: over 91% on renders, under 16% on real images | Project note `research/12`, which opened it |
| [RanDepict](https://link.springer.com/10.1186/s13321-022-00609-4): one of three chemistry renderers picked at random per image | Search summary only |
| [Scaling laws of synthetic images](https://arxiv.org/abs/2312.04567): synthetic images scale worse than real ones | Search summary only |
| [MathWriting](https://arxiv.org/abs/2404.10690) and a [CROHME augmentation paper](https://doi.org/10.1007/s11390-021-0722-4): synthetic formulas help; the formulas come from real text | Search summary only |
| [Patent on online OCR data generation](https://patents.google.com/patent/US11295155): no sample trained on twice; generation on CPU beside GPU training | Search summary only |
| MJSynth (a 90,000-word list), SynthText (real text placed in scenes), TRDG (word lists or random strings) | Recalled, not checked |
| The published Mashcima paper (ICDAR 2021) | Paywalled; I read the thesis it builds on |

Searches that found nothing: numbers for random or grammar-sampled scores on a symbol detector; a study of never-repeat rendering against a fixed pool.

## Appendix B. Verovio 6.4.1 options worth randomising

Measured: read from `getAvailableOptions()` of the installed toolkit. Format: range (default). A star marks options I randomised in the 20-strip check.

| Group | Options |
|---|---|
| Staff size | `unit`* 4.5 to 12 (9). `scale` 1 to 1000 (100) changes pixels only |
| Page | `pageWidth` 100 to 100000 (2100); `pageHeight` 100 to 60000 (2970); four margins 0 to 500 (50); `landscape`; `adjustPageHeight`; `systemMaxPerPage` 0 to 24; `breaks` none, auto, line, smart, encoded; `justifyVertically`; `noJustification`; `minLastJustification` 0 to 1 (0.8) |
| Horizontal spacing | `spacingLinear`* 0 to 1 (0.25); `spacingNonLinear`* 0 to 1 (0.6); `measureMinWidth` 1 to 30 (15); `evenNoteSpacing`; `spacingDurDetection`; left and right margins per element type, 0 to 2 |
| Vertical spacing | `spacingStaff`* 0 to 48 (12); `spacingSystem` 0 to 48 (4); `spacingBraceGroup`, `spacingBracketGroup` 0 to 48 (12); four `justification*` factors |
| Line widths | `staffLineWidth`* 0.1 to 0.3 (0.15); `stemWidth`* 0.1 to 0.5 (0.2); `barLineWidth`* 0.1 to 0.8 (0.3); `thickBarlineThickness` 0.5 to 2 (1); `ledgerLineThickness`* 0.1 to 0.5 (0.25); `ledgerLineExtension`* 0.2 to 1 (0.54); `bracketThickness` 0.5 to 2; `hairpinThickness`, `octaveLineThickness`, `tupletBracketThickness`* 0.1 to 0.8 |
| Beams | `beamMaxSlope`* 0 to 20 (10); `beamFrenchStyle`; `beamMixedPreserve`; `beamMixedStemMin` 1 to 8 (3.5) |
| Slurs and ties | `slurCurveFactor` 0.2 to 5 (1); `slurMargin` 0.1 to 4; `slurMaxSlope` 30 to 85 (60); `slurMidpointThickness` 0.2 to 1.2 (0.6); `slurEndpointThickness` 0.05 to 0.25; `slurSymmetry` 0 to 1; `tieMidpointThickness` 0.2 to 1 (0.5); `tieMinLength` 0 to 10 (2) |
| Glyphs | `font`*: Leipzig, Bravura, Gootville, Leland, Petaluma; `fontAddCustom`; `engravingDefaults`; `graceFactor`* 0.5 to 1 (0.75); `useBraceGlyph` |
| Marks | `dynamDist` 0.5 to 16; `hairpinSize` 1 to 8 (3); `staccatoCenter`; `tupletAngledOnBeams`; `tupletNumHead`; `multiRestStyle` |
| Page furniture | `header`, `footer`; `mnumInterval` 0 to 64; `systemDivider`; `condense` none, auto, encoded |
| Content | `transpose` (whole score); `transposeToSoundingPitch` |

- From a source (project note `research/04`, not re-opened): one published pipeline used `scale` 52 to 84, staff spacing 4 to 20, system spacing 3 to 10, minimum bar width 6 to 18.
- Measured (by me, one 24-bar score): `spacingLinear` 0.5 with `spacingNonLinear` 0.8 gave one bar per system on eight pages. Keep the pair lower or widen the page.
- Not tested: `transpose`, which could make transposed copies of real scores without new code. Not tested: `condense`, which may hide resting staves.
- My reading: MEI attributes add control per object, for example stem direction and staff size per staff. I did not test which ones Verovio honours.

## Appendix C. Sampler rules in detail

All of this is my reading: a specification to build from, not a tested design.

- Skeleton: 1 to 8 parts; bracket or brace groups; barlines through a group; a clef and a position range per part.
- Skeleton, continued: key signature from seven flats to seven sharps; a weighted list of time signatures; changes of both by setting; an optional short first bar.
- Rhythm tree: a node becomes one event, two halves, three thirds (a tuplet), a dotted pair, or a pair tied across the split.
- Recursion stops at a shortest duration. Rarer splits have their own small probabilities: five, six or seven parts; a tuplet inside a tuplet.
- Beams: maximal runs of events shorter than a quarter note inside one beam unit. The unit is a beat, half a bar or a bar, sampled per score.
- Beam options: beams over rests; flags only.
- Second voice, from templates: parallel rhythm a third or sixth away; a held note against a moving line; a shared notehead on a unison; free.
- Positions: the next position is the last one plus a step. Steps mix repeats, single steps, leaps and octave leaps.
- Each part has a home register. Excursions push to the far ledger range under a quota.
- Chords: two to five heads. Interval lists include seconds, which force side-by-side heads.
- Pitch follows from position and clef. An accidental is drawn when the pitch differs from the key signature and the bar's earlier accidentals.
- Extra accidentals that only remind the player appear by setting.
- Links: a tie to the next note of equal pitch in the voice; slurs over 2 to 12 events; hairpins.
- Octave lines span 1 to 8 events. Positions under them are computed with the shift.
- Marks: articulations, dynamics, fermatas, trills, tremolo strokes, tempo words, rehearsal letters.
- Clef changes at a barline or inside a bar. Later positions are computed under the new clef.
- Score level: hidden resting staves, multi-bar rests, repeat barlines and endings.
- Validator: exact fractions; partner checks; range checks; positions re-derived from pitch and clef. Then an empty Verovio log and the three checks.
- A rejected sample is logged with its reason. Rejections are sampler bugs or grammar gaps.
- From a source (project note `research/13`, not re-run): an octave line and an octave clef store the octave differently in MEI. The validator guards against that trap.
- Statistics-matched part: fit position steps, rhythm pairs and accidental-given-key counts on training works. A small n-gram model is enough.

## Appendix D. Measurements made for this report

Scope: the login node, one process, a few seconds of CPU. No jobs were submitted. Nothing here is a cluster benchmark.

The label checks imported the generator from its port branch (`m0/generator-port`) while that branch had uncommitted edits in progress. Repeat them on the merged code.

- A prototype sampler of about 110 lines: rhythm tree, position walk, chords, six accidental states, staccato, optional second voice, four clefs, fifteen key signatures, five time signatures. It is scratch code, not project code.
- 12 random scores (24 bars, four staves): all loaded with an empty Verovio log. Load and layout took 0.039 s per score.
- First pages of those scores held 36 to 72 cells, median 44, in three systems.
- 20 strips from 10 scores (two to five staves) with 12 randomised options and all five fonts: 6,241 labels, 0 unlabelled marks.
- Same strips: position from the lines equalled position from pitch and clef on 1,666 of 1,666 noteheads. Positions ran from −20 to +14.
- Same strips: the largest rounding residual was 0.149 of a step. The limit is 0.25; `research/13` saw 0.085. Worth a look.
- Timing: A4 page raster 0.96 s (one page; the cluster figure is 1.07 s). Strip at 2480 px wide: 0.31 to 0.35 s (five strips).
- Timing, continued: the same strip at a 12 px staff space took 0.157 s (one strip). Label parsing took 0.065 s per strip (20 strips).
- Size: greyscale PNG 4.9 KB per cell at 300 dpi, 2.9 KB at a 12 px staff space. Labels: 0.7 KB per cell compressed (six strips, 96 cells).
- `unit` 6, 7.5, 9, 10.5, 12 gave 5, 4, 4, 3, 3 bars on the first system and 1, 2, 2, 3, 4 pages. `scale` 60 and 100 gave the same layout.
- Four eighth notes without a beam element: 0 beams, 4 flags.
- Sampler ids found as SVG group ids: 48 of 48 (one score).
- By eye: I opened one rendered strip. It reads as valid notation. I saw a beamed tuplet made of rests, a chord on five ledger lines, and clashing accidentals.
- Not measured: parallel scaling, damage cost, trainer consumption, the box-against-ink check on random scores, cells per page of real quartets.

## Appendix E. Arithmetic behind section 4.6

- Full page: 0.56 pages per second × 44 cells = 25 cells per second per core = 89,000 per CPU-hour.
- Login node against cluster: 0.96 s against 1.07 s for one A4 raster. I scale my timings by 1.11.
- Strip at 300 dpi: 0.37 s raster + 0.07 s labels + 0.02 s layout = 0.46 s for 16 cells. That is 35 cells per second, or 125,000 per CPU-hour.
- Strip at a 12 px staff space: 0.17 + 0.07 + 0.02 = 0.27 s for 16 cells. That is 59 cells per second, or 213,000 per CPU-hour.
- 16 cores: 560 to 940 cells per second. One GPU at an assumed 500 cells per second consumes 1.8M cells per hour.
- 100 GPU-hours × 1.8M = 180M cells. Rendering them fresh costs 850 to 1,450 CPU-hours. The GPUs' CPU share is 1,600 CPU-hours.
- 180M cells × 2.9 KB = 520 GB. The data disk had 644 GB free, shared (`docs/cluster.md`).
- A 3M-cell pool at a 12 px staff space: about 9 GB of images and 2 GB of labels, from 14 to 24 CPU-hours.
- Experiment 0: 100,000 strips × 0.46 s = 13 CPU-hours. It yields 1.6M random cells, enough for experiment 1.
- Experiment sizes: 10M cell views at 500 cells per second = 5.6 GPU-hours; 20M = 11 GPU-hours.

## Appendix F. Experiment protocol

All of this is my reading.

- Experiment 1: three training sets of 1M cells. Two seeds per set. 10M cell views per run.
- In experiment 1 the real set repeats its notes in new renderings. The random set never repeats. That difference is the question.
- Tests for experiments 1 to 3: held-out real-corpus renders; DeepScoresV2 cut into cells; real scans.
- DeepScoresV2 comes from another rendering pipeline (`research/04`). It doubles as the cross-renderer test. Check that claim for the dense subset first.
- Real scans need symbol boxes or the M2 logic. RealScores has boxes; its licence is unchecked (`docs/critiques/RESPONSE.md`, point 8).
- Report every test in buckets: notes in the staff, one or two ledger lines, three or more, rare classes.
- Score per reference notehead: correct type and position. This is the accepted change 12 in `docs/critiques/RESPONSE.md`.
- Experiment 2 fixes 20M cell views per run. Only the number of unique cells changes: 30,000, 100,000, 300,000, 1M, 3M, never-repeat.
- Experiment 3 relaxes one rule at a time: bar sums; beams on the metre; the position walk (uniform instead); key-aware accidentals; flat class frequencies (corpus-matched instead).
- Experiment 4 scores the likelihood of held-out real bars, and repairs of real bars with one symbol deleted. It reuses the M2 damage test.
- Experiment 5 reuses the experiment 1 models for the cross-renderer gap. It adds three runs: one font held out; with and without low-resolution damage.
- Low-resolution damage: render, shrink to a staff space of 5 to 9 px, enlarge to the working size.
- Bootstrap real-scan results by work, not by page. Seven works give wide intervals.
- Select every checkpoint on held-out real-corpus renders. Never on the random stream.
