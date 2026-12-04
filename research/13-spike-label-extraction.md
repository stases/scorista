# 13 - Spike: pixel-accurate symbol labels and staff positions from a renderer

Date: 2026-12-04. This is a hands-on spike, not a literature review. Everything below was run on this machine (Apple M3 Pro, 11 cores, macOS, Python 3.13) unless marked **[not verified]**. Code: `spikes/label_extraction/` (one command: `./run_all.sh WORK_DIR`). Background on Verovio's SVG structure and options is in `04-synthetic-rendering-and-labels.md` and not repeated here.

## Verdict

**The labelling approach works.** With Verovio 6.4.1 we get:

- a box for every drawn symbol that matches the rasterised ink to within about a pixel;
- a staff position for every notehead, which agreed with pitch + clef in **9,829 of 9,829** comparisons.

The comparisons cover 7 scores, 5 music fonts and 2 layout settings, including clef changes, a tenor clef, an octave clef, an 8va line, cross-staff notes and grace notes. Measure, staff and system boxes come straight from the staff-line geometry, and measure crops can be cut with their own symbols. A coverage check found **0 drawn primitives without a label** across 33,646 labelled primitives.

Three caveats:

- **Verovio's own `svgBoundingBoxes` output is not good enough on its own.**
  - It is fine for music glyphs.
  - It is wrong for the first half of any slur or tie broken across systems, and wrong for arpeggios.
  - Barline boxes are about 5 px too tall.
  - Text boxes are off by up to 10.7 px, and lyric syllables get no box at all.

  The prototype therefore computes boxes from the SVG geometry. Each text item is rasterised on its own and its ink is measured.
- **Text costs extra.** Measuring text exactly needs one small rasterisation per text item (about 5 ms each). On a page with lyrics this adds up to 0.8 s.
- **Rasterisation is the main cost.** End to end it takes 0.48 s per A4 page at 300 dpi on one core.

MuseScore and LilyPond are not installed here. There is no `mscore`, `musescore` or `lilypond` on PATH, nothing under `/Applications` or `~/Applications`, and Spotlight finds nothing. Step 6 was therefore skipped, and nothing in this note is about them.

## Setup

- **Environment.** A venv outside the repo with:
  - `verovio 6.4.1`;
  - `svgelements 1.9.6` (exact path and Bezier bounding boxes);
  - `lxml 6.2.1`;
  - `resvg_py 0.5.0` (rasteriser) and `CairoSVG 2.9.1` (second rasteriser, for comparison);
  - `Pillow`, `numpy`, `music21 10.5.2`.

  There is no `rsvg-convert`, `resvg` CLI or `inkscape`. Homebrew `cairo` is present, which is what CairoSVG needs.
- **Rendering.** A4 page (`pageWidth 2100`, `pageHeight 2970`, `scale 100`, `breaks auto`, `footer none`), rasterised **2480 px wide (300 dpi A4)**. That gives a staff space of about 21 px.
- **Test scores.** They were downloaded to a scratch directory outside the repo and treated as data only.

| score | source | why | noteheads | labels (Leipzig) |
|---|---|---|---|---|
| `stress.mei` | hand-written, in repo | key sig A major then B-flat major, ledger lines up to +14, chord, 2 voices, mid-measure tenor C-clef, G8vb clef, 8va line, cross-staff beam, grace note, tie across barline, slur, dots, flags, meter change | 36 | 138 |
| `Accidentals.xml` | verovio.org examples | single staff; quarter-tone, bracketed, parenthesised and editorial accidentals | 12 | 40 |
| `Notations.xml` | verovio.org examples | single-staff melody with ornaments, fermatas, dynamics, tremolos, slur | 22 | 77 |
| `Bach_Invention_No_1_BVW.772.xml` | verovio.org examples | piano, 2 staves, beams, mordents, clef changes in the bass, arpeggio | 467 | 1306 |
| `Schubert_Lindenbaum.mei` | verovio.org downloads | voice + piano, 3 verses of lyrics, triplets, hairpins | 391 | 1175 |
| `schoenberg_op19_2.xml` | music21 corpus (.mxl unzipped) | piano, dense accidentals, clef changes, rests, cross-staff slur | 102 | 374 |
| `mazurka06-2.krn` | music21 corpus (Humdrum **kern**) | piano, 2 pages, 4 sharps, 2 voices per staff, many ledger lines | 789 | 2270 |

I also downloaded `LinesAndScale.xml` but dropped it. It turned out to be percussion plus ukulele tablature, and the staff-position logic assumes 5-line pitched staves.

## How the boxes are computed

Three methods were compared on every label.

1. **Verovio's `svgBoundingBoxes`**: a `g.bounding-box > rect` next to each element.
   - Cheap, but see the failure list below.
   - Measures and systems get empty bounding-box groups.
   - Noteheads have no id or box of their own, so the note's box stands in for them.
   - Text boxes sit inside `<tspan>`s. Lyric syllables have empty ones.
2. **Geometric boxes from the SVG primitives. This is what the prototype uses** (`svglabels.py`). It walks the SVG and accumulates transforms: the `definition-scale` viewBox, then `page-margin translate`, then `use translate/scale`.
   - `<use>` glyph references: the exact outline bbox of the glyph `<path>` in `<defs>`, computed once per glyph with svgelements (true Bezier extrema), then mapped through the transform.
   - `<path>`, `<polygon>`, `<polyline>`, `<rect>`, `<ellipse>`: their own geometry, widened by half the stroke width. For axis-aligned butt-capped lines (stems, staff lines, ledger lines, barlines), the widening is only across the line.
   - `<text>`: rasterised alone. The prototype copies the text element under shallow copies of its ancestor chain, which keeps transforms, classes, the page CSS and fonts. It renders a crop estimated from the anchor and font size, measures the ink, and grows the crop if the ink touches the edge.
   - Each primitive is owned by its innermost labelled group. A beam's polygons go to the beam, not to the notes it contains.
   - Any drawn primitive that no label owns is counted and reported. The count should be 0.
3. **Isolated rasterisation, used as ground truth** (`pixelcheck.py`).
   - Everything is hidden except one label's primitives (`visibility`).
   - Only a crop around the label is rendered (a viewBox on the outer `<svg>`), and the ink box is measured at alpha >= 50 %.
   - This is exact by construction, but costs about 30 ms per label, measured on the Bach page, because resvg parses the whole page each time.
   - That is fine for validation, but too slow to run on every label of a million pages.

Coordinates: PNG pixel = SVG unit × (outer width in px / inner viewBox width) × zoom. At `scale 100`, 10 inner SVG units = 1 px of the outer SVG, and a staff space is 180 units.

## Box accuracy

The geometric box was compared with the isolated-ink box on a random sample of up to 40 labels per class per page, on the first page of each score/font. Errors are in pixels at 300 dpi.

| run | labels checked (non-text) | mean abs edge error | all 4 edges within 1 px | max ink outside the predicted box | max looseness |
|---|---|---|---|---|---|
| 7 scores × Leipzig/Bravura/Leland | 5,175 | 0.27 | 99.3 % | 0.64 | 1.74 |
| 3 scores × Petaluma/Gootville | 1,708 | 0.27 | 99.5 % | 0.63 | 1.43 |
| 3 scores × Bravura/Leipzig, denser layout (`scale 65`, `spacingStaff 6`, thicker staff lines and stems) | 1,038 | 0.30 | 98.9 % | 0.98 | 1.90 |

How to read these numbers:

- A mean error of about 0.27 px is what comparing a fractional box with an integer pixel box produces.
- The predicted box never cuts off ink by more than 0.64 px (0.98 px in the denser layout).
- **Every edge error above 1 px is the box being slightly loose, never too tight.** These errors come from thin tapering tips where anti-aliased coverage drops below 50 %: the bottom of sharps, accent tips, hairpin ends, quarter-rest hooks, tuplet-bracket hooks.
- Mean IoU is low for thin objects (stems and ledger lines about 0.80, barlines 0.87). That is only because a quarter-pixel offset on a 2 px-wide object costs a lot of IoU; their edge errors are as small as for anything else.

Per class, for the Leipzig/Bravura/Leland run:

| class | n | mean abs err | max abs err | edges within 1 px |
|---|---|---|---|---|
| notehead | 690 | 0.25 | 0.58 | 100 % |
| stem | 684 | 0.27 | 0.89 | 100 % |
| beam (group) | 396 | 0.26 | 0.69 | 100 % |
| accidental | 393 | 0.27 | 1.19 | 98.7 % |
| key-sig accidental | 177 | 0.29 | 1.24 | 99.4 % |
| clef | 165 | 0.25 | 0.61 | 100 % |
| time sig | 45 | 0.24 | 0.59 | 100 % |
| rest | 285 | 0.28 | 1.32 | 98.6 % |
| flag | 246 | 0.27 | 0.78 | 100 % |
| dot | 189 | 0.26 | 0.55 | 100 % |
| barline | 315 | 0.26 | 0.62 | 100 % |
| ledger line | 465 | 0.27 | 0.62 | 100 % |
| slur | 297 | 0.27 | 0.98 | 100 % |
| tie | 81 | 0.30 | 0.99 | 100 % |
| tremolo stroke | 21 | 0.30 | 0.64 | 100 % |
| articulation | 285 | 0.28 | 1.74 | 96.1 % |
| hairpin | 39 | 0.41 | 1.28 | 71.8 % |
| dynamics (glyphs) | 87 | 0.26 | 0.64 | 100 % |

Text labels (lyric syllables, directions, tempo, measure numbers, instrument labels, page header) agree with the check by construction, because both come from an isolated render. They are not an independent check.

**Verovio's own text boxes** were measured in an earlier run, before the prototype switched to rendering text. Against the rendered ink, the maximum edge errors were:

| text type | max edge error |
|---|---|
| directions | 10.7 px |
| instrument labels | 9.8 px |
| page header | 9.3 px |
| tempo | 8.6 px |
| measure numbers | 8.0 px |

None of those labels had all 4 edges within 1 px. The bottom edge is typically 7-10 px too low, because the box includes descender space even when the text has no descender. Horizontal errors are up to 8 px: Verovio measures text with its own "Times" metrics (`data/text/Times.xml`), while the rasteriser uses the system Times.

**Verovio's own boxes against the geometric ones**, over all labels (not sampled):

| class | difference |
|---|---|
| glyphs (noteheads, accidentals, clefs, rests, flags, time signatures, dynamics) | within 0.2 px |
| beams, dots, hairpins | identical |
| stems | 0.5-1.1 px |
| barlines | up to 5.3 px too tall |
| brace (`grpSym`) | about 1.1 px |
| tuplet brackets | up to 3.1 px (6.9 px in Petaluma) |
| system-spanning slurs and ties, arpeggios | completely wrong (see the failure list) |

## Staff-position accuracy

Convention: 0 = bottom line, odd = space, even = line. Negative is below the staff, above 8 is above it. So -2 is the first ledger line below and 10 the first ledger line above.

- **(a) Geometric**: `round((y_bottom_line - y_notehead_centre) / (staff_space / 2))`. The line y-coordinates come from the rendered `<path>`s of the notehead's own staff in the same measure.
- **(b) Symbolic**: written `@pname`/`@oct` plus the active clef.
  - The clef comes from `staffDef`, from `<clef>` inside layers, and from `@dis` for octave clefs.
  - Clefs inside layers are resolved by onset time within the measure, so a clef change in one layer applies to the other layers.
  - All of this is read from the MEI that `tk.getMEI()` exports. Its `xml:id`s are identical to the SVG ids (checked).

| run | noteheads | agree | residual abs(raw - round), half-spaces |
|---|---|---|---|
| 7 scores × 3 fonts | 5,457 | 5,457 (100 %) | max 0.070, mean 0.003 |
| 3 scores × Petaluma, Gootville | 1,788 | 1,788 (100 %) | max 0.085 |
| 3 scores × 2 fonts, denser layout | 2,584 | 2,584 (100 %) | max 0.024 |

Positions ranged from -7 to +15, which is up to 3 ledger lines below and 3 above. The residual is far from 0.5, so rounding is never ambiguous.

**The check is sensitive.** On five of the scores in Leipzig (1,785 noteheads), I broke the symbolic side on purpose and counted disagreements:

| symbolic side broken by | disagreements |
|---|---|
| ignoring the 10 in-layer clef changes | 107 |
| ignoring octave-clef `@dis` | 2 |
| using the sounding octave (`@oct.ges`) under the 8va | 3 |
| measuring cross-staff notes against the staff they are encoded in | 6 (of 6 cross-staff noteheads, all runs) |

So each likely culprit named in the brief causes errors when handled naively: clef changes, octave clefs, 8va lines and cross-staff notes. The prototype handles all of them. The 9 grace notes all agreed: cue-size noteheads are still centred on their pitch.

**Secondary check of Verovio's import against music21** (multiset of `(measure, step, octave)`):

| score | matched |
|---|---|
| Accidentals | 12/12 |
| Notations | 22/22 |
| Bach | 467/467 |
| Schoenberg | 102/102 |
| Mazurka | 786/789 |

The 3 Mazurka misses are in the pickup measure: music21 numbers it `0`, and Verovio's MEI measure has no `@n`. They are not pitch errors.

## Measures, staves, systems, crops

- **Staff instance**: the 5 staff-line paths of a `g.staff` inside a `g.measure`. These give the line y-coordinates and the x-extent. Verovio draws staff lines per measure, so this is a per-measure staff box for free.
- **Measure box**: the union of its staff boxes. This covers the staff-line region from barline to barline. A measure "ink" box (everything drawn inside the measure group) is written too.
- **System box**: the union of its measure boxes. There is also a system ink box, and a `systemStartLine` label for the line at the start of the system.
- **Crops**: `measure_crops()` cuts each measure (its staff-line box plus 4 staff spaces above and below) and draws exactly the labels whose SVG ancestor is that measure. See `evidence/schubert_Leland_measure_crops.png`.

Some labels stick out of their measure's crop. Summed over the first page of each score in Leipzig, Bravura and Leland:

| direction | labels |
|---|---|
| horizontal | slurs 54, measure numbers 45, ties 36, lyric syllables 23, dynamics 3, mordent 1 |
| vertical | slurs 12, dynamics 12, articulations 7, beams 6 (the cross-staff beam), stems 5, 8va line 3, fermatas 3, directions 3, accidentals 3, tuplet number 1 |

That is expected. Ties and slurs belong to the measure where they start, measure numbers are centred on the barline, and anything far from the staff falls outside a fixed 4-space margin. A production cropper should either clip labels to the crop or use the measure ink box.

## Fonts

I tested Leipzig, Bravura, Leland, Petaluma (handwritten style) and Gootville. Across fonts:

- the label inventory is identical;
- position agreement is 100 % in each;
- box error is the same (mean 0.25-0.27 px).

The method is font-independent because it reads glyph outlines from the SVG `<defs>`, not from font metadata. Overlays for Leipzig and Petaluma are in `evidence/`.

## Speed

From `bench.py`: single process, 16 pages (8 page renders × 2 fonts), 672 labels per page on average.

| stage | mean ms/page | notes |
|---|---|---|
| Verovio load + layout (amortised per page) | 10 | |
| `renderToSVG` | 13 | |
| label extraction (`parse_page`) | 170 | median 89, max 796 on the Schubert page with 174 lyric syllables; text rendering dominates |
| resvg rasterisation to 2480×3508 PNG | 289 | |
| (CairoSVG instead) | 303 | |
| **total** | **481 ms = 2.1 pages/s per core** | |

- **Throughput**: 100k pages ≈ 13 core-hours; 1M pages ≈ 134 core-hours. That is roughly 1.2 h and 12 h on this 11-core laptop *if* it scales linearly across processes **[not verified: parallel scaling not measured]**.
- **Storage**: PNG output averages 337 KiB per page (RGBA), so 1M pages is about 320 GB. Grayscale output would cut this.
- **Ways to save time**:
  - `shape_rendering=optimize_speed` cut one page from 0.43 s to 0.31 s.
  - `skip_system_fonts` made no difference.
  - Text measuring could be batched: render one text-only layer per page instead of one crop per text item.
  - The isolated pixel check is validation only and is not part of the production cost.

## Failure cases and gotchas actually seen

1. **resvg mis-renders Verovio text.**
   - Verovio puts `font-size="0px"` on `<text>` and the real size on an inner `<tspan>`. resvg then **dropped all lyrics** and printed the composer line with overlapping glyphs.
   - Verovio's bounding-box `<g>` elements sit inside `<text>`/`<tspan>`, which is invalid SVG. resvg then placed the title partly off the left edge of the page.
   - Fix in `svglabels.py`: remove the bounding-box groups and `title.labelAttr`, and delete `font-size="0px"`, before rasterising.
   - CairoSVG rendered the lyrics correctly even with `font-size="0px"` still present. I checked this on the Schubert header and first system, with the bounding-box groups already stripped.
2. **Phantom accidentals.** Kern and MusicXML imports create `g.accid` groups for implied accidentals (`@accid.ges`). These draw nothing but carry a zero-size Verovio bbox. A naive "trust Verovio's box" pass produced 336 phantom accidental labels out of 397 on Mazurka page 1. Fix: only labels that drew something are kept.
3. **System-spanning slurs and ties.**
   - The continuation `<g>` has no `id` attribute; the id appears only as the class token `id-xxx`. The prototype labels it `<id>-cont`.
   - Verovio writes the **continuation's** box into the **first half's** bbox rect. Its box for the first half therefore points at the start of the next system (errors up to 2,250 px).
   - The geometric boxes are correct for both halves.
4. **Arpeggio**: Verovio's bbox is a flat strip at the bottom of the chord (IoU 0.003 with the real symbol). The geometric box is correct.
5. **Cross-staff notes** are nested in the SVG under the staff they are *encoded* in, not the one they are drawn on. The drawing staff must come from MEI `note/@staff`; the prototype does this.
6. **8va vs octave clefs.** This is an encoding trap I fell into myself.
   - Under an `<octave>` line, MEI `@oct` is the *written* octave and `@oct.ges` the sounding one. My first stress encoding put the sounding octave in `@oct`, and Verovio drew C7 with 5 ledger lines under the 8va.
   - For octave clefs (G8vb), `@oct` is the sounding pitch, and the clef's `@dis` shifts the reference.
   - The position rule must handle both cases. Anyone generating MEI or MusicXML programmatically will hit this.
7. **Text has no usable Verovio box.**
   - Lyric syllables have *empty* bounding-box groups.
   - Other text boxes are up to 10.7 px off (see Box accuracy).
   - My first version used Verovio's text boxes. As a result it **silently dropped all 174 syllables** on the Schubert page (only the hyphen connectors were labelled), and also dropped every direction, tempo, measure number and instrument label whose box sat on an inner `<tspan>`.
8. **Unlabelled ink.** Tremolo strokes (`bTrem`/`fTrem`) were also unlabelled at first. I found both this and item 7 by looking at the overlays, not from the numbers. The fix was a coverage check: every drawn primitive must belong to a label. Final count: 0 unlabelled out of 33,646 labelled primitives over all runs.
9. **Beams**: there is one label per `g.beam`, covering all beam lines of the group (for example both lines of a 16th beam). If the detector wants single beam lines, split the polygons; each beam line is its own `<polygon>`.
10. **Verovio warnings.** On `Schubert_Lindenbaum.mei` Verovio warns about:
    - hairpins and a slur that have both `@startid`/`@endid` and `@tstamp`/`@tstamp2`;
    - 4× "Having both @accid or @accid.ges and <accid> child will cause problems".

    The other files load silently. Rendering was unaffected as far as the overlays show.
11. **My own MEI file at first failed to load** (`[Error] No <music> element found in the MEI data`). An XML comment sat before the root `<mei>` element; moving it inside fixed the load.

**Visual inspection.** I opened the overlays of all 7 scores at full resolution and zoomed in on a stem, a half rest, an editorial accidental and dense chords. The boxes are tight. I hand-checked the position numbers against pitch in several measures per score, covering treble, bass, tenor clef, G8vb and ledger lines above and below. See `spikes/label_extraction/evidence/`.

## Which classes are easy or hard

- **Easy (exact from a glyph or simple geometry)**:
  - noteheads (the glyph code also gives black/half/whole);
  - rests, accidentals, flags, dots;
  - key-signature accidentals, individually and as a group;
  - clefs (the glyph gives the clef type);
  - time signatures, stems, barlines, ledger lines, beams, braces;
  - ornaments, fermatas, articulations, dynamics glyphs, tuplet numbers, 8va lines, tremolo strokes.

  Staff lines and staff positions are exact too.
- **Medium**:
  - Ties and slurs: the boxes are exact, but axis-aligned boxes of long curves are mostly empty, and system-spanning ones need the continuation handling.
  - Hairpins and tuplet brackets have thin ends, so their boxes are up to about 1.4 px loose.
  - Beam groups vs single beam lines is a modelling choice.
  - Text of any kind is exact only via a per-item render (about 5 ms per item); Verovio's metadata cannot be used.
- **Not tested**: tablature, percussion staves (dropped), mensural notation, cue-size staves, multi-measure rests over many bars, chord symbols, figured bass beyond one `fig`, orchestral scores with many staves, transposing instruments.

## What a production generator needs beyond this spike

- **Text throughput**: render one text-only layer per page and split it per text item, instead of one crop per item. Or bundle the exact font Verovio measures with and convert text to paths before rasterising.
- **Rest staff positions**: not computed yet. The geometry is there; the symbolic side needs `@loc`/`@oloc`/`@ploc`.
- **Label-schema decisions**:
  - single beam lines or beam groups;
  - per-staff barline segments (Verovio draws a grand-staff barline as 3 paths: one per staff plus the connector);
  - time-signature digits or the whole signature;
  - oriented boxes or polylines for slurs, ties and beams;
  - whether labels outside a crop are clipped.
- **Semantic attributes per label**, taken from the MEI: duration, pitch, voice/layer, onset (`getTimesForElement`), and links such as notehead→stem/beam/accidental/tie. The ids are already shared between the MEI and the SVG, so this is a join, not new extraction.
- **Determinism and regression testing**: set `xmlIdSeed` and pin the Verovio version. The SVG structure this spike relies on is an implementation detail, and several of the quirks above could change between versions (spanning ids, nested bbox groups, `font-size="0px"`, empty syllable boxes). A regression test like `run_spike.py`, including the coverage check, should gate upgrades.
- **Layout variety**: randomise `scale`, page size, the `spacing*` options, line and stem widths, fonts, `breaks` and the number of systems. Only one non-default option set was tested here; positions stayed at 100 % and boxes within about 1 px.
- **Degradation and augmentation**: scan noise, blur, warping and binarisation, with the labels transformed alongside. This spike produces clean renders only.
- **Input robustness**: run the import over a real corpus (for example OpenScore Lieder MusicXML) and log Verovio's import errors and warnings. Use the music21 pitch cross-check as an import-fidelity filter. Only 7 small files were tested here.
- **Throughput**: parallelise across processes. Consider rasterising straight to grayscale or 1-bit, a lower dpi for part of the data, and `optimize_speed` shape rendering. Measure parallel scaling.
- **Multi-page scores**: at most 3 pages per score were processed here. Page-level labels carry measure, staff and system ids, so pages can be stitched together by id.

## Not verified / limits of this spike

- MuseScore and LilyPond: not installed, nothing tested.
- Parallel throughput: not measured. The per-core numbers above are from a single process.
- Box ground truth is "resvg's rasterisation at a 50 % alpha threshold". CairoSVG looked identical on the one page crop I compared by eye; it was not pixel-diffed.
- Text boxes are measured with the same renderer that makes the training image. They are right for that image, but not independently checked.
- 7 scores, 8 pages, about 5.4k labels per font (16k over the three main fonts). This is a feasibility sample, not a corpus-scale validation.
