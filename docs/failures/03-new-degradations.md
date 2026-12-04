# New degradations that move rendered pages towards the real scans

**Result.** Build three new steps, in this order: strong joint fill (ink squeeze where strokes meet, radius 0.15-0.25 sp), strong regional inking (pale and heavy regions before the print threshold) and low edge bumps (medium-scale ragged edges). They are the only steps that made rendered patches measurably harder to tell from the scans (realism network ensemble -5.4 points for joint fill; run-length classifier -5.5 for regional inking and -5.6 for low edge bumps; noise about 2.5 and 1 points). Joint fill also breaks the reader the way the scans do (clefs, accidentals, rests, flags lost in fused ink). Line wobble, pinholes, full-strength edge bumps, aliasing and every stack containing line wobble made renders *easier* to spot: drop them. Renderer changes (narrow hairpins, short ledger lines, period text faces) are motivated by the failure report, not by this patch probe; per-glyph jitter as built moved renders slightly *away* (+2.2) and teaches the reader nothing, so it is optional.

Tags: **[measured, n]** a number with its sample; **[seen]** visible in a named image; **[judgement]** my reading. Terms, once: a *staff space* (sp) is the distance between two staff lines; a *stem* is the thin vertical stroke of a note; a *beam* is the thick bar joining short notes; a *ledger line* is a short line above or below the staff; a *hairpin* is the long wedge for louder or softer; *base* below means the branch's best look (heavy engraving + `engraved_full`), the reference every step is added to.

## The one table

Realism: accuracy of a classifier telling real from rendered 128 px patches, change when the step is added to the base (negative = harder to tell = closer to the scans). Mean ± sd of the paired difference over seeds. "LR" is the run-length logistic regression (stable, sd 0.1-0.4 points); "CNN" the four-layer network (unstable, sd 1-6 points). Round 1: 5 seeds, 17 variants. Round 2 (bold where it exists): 10 seeds, same test patches for all seeds, plus an ensemble over seeds with a page bootstrap. Reader: recall on 30 heavy renders with exact labels, base print stage alone vs plus the step (accidentals / clefs / noteheads with the right staff position).

| rank | step | target failure (report 01 mode) | cost class, ms per 400x1280 strip / per page (1 core) | realism change, round 1: LR; CNN | realism, round 2 | reader on heavy renders (acc / clef / position) | risk |
|---|---|---|---|---|---|---|---|
| 1 | joint fill, strong (radius 0.15-0.25 sp) | heads fused with stems and lines, clefs and key signatures missed, beam slabs (4, 6, 7) | loader, 5.5 / 460 | (default radius) +1.0 ± 0.2; -1.5 ± 1.9 | **ensemble -5.4 [-6.7, -4.0]; CNN -3.1 ± 4.1; LR +2.7 ± 0.2** (default radius: -0.4; +0.4; +1.0) | 0.52 → 0.27 / 0.84 → 0.62 / 0.73 → 0.71 (default radius) | fills beam gaps next to stems; closes small counters |
| 2 | regional inking (pre-threshold) | pale, broken regions; heavy regions where everything fuses (2, 3, 4) | loader, 6.5 / 221 (grey page) | -2.3 ± 0.4; -0.6 ± 5.6 | default: -0.2; LR -2.2 ± 0.3. **strong (sigma 0.3-0.5): ensemble -2.5 [-4.5, -0.5]; LR -5.5 ± 0.3** | 0.52 → 0.50 / 0.84 → 0.84 / 0.73 → 0.69 | a pale region can delete a dot or a thin tie: its label then has no ink |
| 3 | edge bumps, low (sd 0.01-0.025 sp) | ragged staff lines read as beams and ledger lines (2, 3) | loader, 4.8 / 401 | (full strength) -3.5 ± 0.2; +7.9 ± 3.1 | **low: ensemble -1.6 [-4.4, 1.0]; CNN -1.6 ± 3.6; LR -5.6 ± 0.4** (full: +6.8; +8.3; -3.4) | full strength: 0.52 → 0.21 / 0.84 → 0.24 / 0.73 → 0.27 | at full strength it destroys the reader's input; keep it low |
| 4 | narrow hairpins (Verovio `hairpinSize` 1-2 units, default 3) | hairpins that look like extra staff lines; duplicate boxes (9) | renderer, free | not measured | - | - | none known |
| 5 | short ledger lines (`ledgerLineExtension` 0.3-0.5; the branch draws 0.54-0.75) | wrong staff position above the staff (1, 3) | renderer, free | not measured | - | - | none known |
| 6 | period text faces (C059, P052, URW Bookman for Times) | expression text missed by the layout model (12) | renderer, SVG edit, free | -0.2 ± 0.2; +1.5 ± 1.2 | ensemble +1.7 [1.1, 2.3]; LR -0.2 (text + old rest: +0.3) | not measured (reader ignores text) | none: text boxes are measured from the drawn text |
| 7 (optional) | per-glyph jitter (rotation sd 1.5°, scale sd 3%, offset ≤ 0.06 sp) | hand-punched symbols vary in tilt and size | renderer, SVG edit, free | +0.1 ± 0.1; +2.2 ± 0.9 | **ensemble +2.2 [1.6, 2.9]; CNN +3.0 ± 2.9**; LR +0.2 | 0.52 → 0.52 / 0.84 → 0.84 / 0.73 → 0.73 | none seen; teaches little |
| - | show-through | not seen on these pages | loader, 1.3 / 148 | -1.1 ± 0.3; -2.5 ± 2.2 | - | - | invisible after the threshold; acts as a mild random thickening |
| - | line breaks, hairs, pencil | breaks, hairs and one pencil mark are rare on these pages | loader, < 5 / < 400 | -0.8 to -0.5; ±1 to 3 | +0.8 / +0.8 ensemble; LR -0.7 / -0.6 | no change | none; cheap, low value |
| drop | line wobble | uneven, wavy staff lines | loader, 5.0 / 636 | **+6.8 ± 0.4; +9.8 ± 3.2** | **ensemble +11.4 [9.1, 14.0]**; LR +6.8 | small | makes renders easier to spot |
| drop | pinholes | white pinholes in black (Haydn) | loader, 2.8 / 131 | **+5.9 ± 0.3; +7.3 ± 3.7** | **ensemble +7.8 [5.8, 9.8]**; LR +5.9 | noteheads 0.96 → 0.65 | salt texture the scans do not have |
| drop | aliasing on a coarser grid | stair steps | loader, 1.5 / 97 | +0.8 ± 0.2; +4.4 ± 6.4 | - | hairpins 0.32 → 0.04 | the scans are on their native grid (measured) |
| drop | plain closing (control for joint fill) | as joint fill | loader, 0.4 / 43 | +2.8 ± 0.2; +0.4 ± 5.9 | ensemble +0.6; LR +2.9 | accidentals 0.52 → 0.20 | fills every narrow gap, not only junctions |
| drop | black border | not seen on these pages | loader, 0.3 / 19 | +0.5 ± 0.3; +2.3 ± 5.2 | - | - | - |
| drop | six-step stack (jitter + regional + joint fill + wobble + breaks + bumps + pinholes) | all | loader | **+9.5 ± 0.2; +12.3 ± 2.8** | see `recipe` below | - | inherits the wobble and pinhole artefacts |

Timings: one CPU core (delta node, `OMP_NUM_THREADS=1`, `cv2.setNumThreads(1)`), median of 9 (strip) and 3 (page) runs. The page is a bilevel 4783 x 6468 page at 30.9 px per space (31 Mpx, three times the branch's timing page); the strip is 400 x 1280 at 20 px per space. Every step meets the strip target (under 20 ms). Five miss the 100 ms page target at this size; they are morphology on the whole page and scale with pixels. On the same page reduced to 10 Mpx (the size of the branch's timing page) **[measured]**: joint fill 126 ms, strong joint fill 100 ms, edge bumps 145 ms, regional inking 85 ms; the strong joint fill takes 5.1 ms per strip and 443 ms per 31 Mpx page, low edge bumps 4.9 and 419. On layout pages at 9 px per space all are far under target (about a tenth of the pixels). Two ways to meet the page target if needed: run the structure openings at half resolution, or apply the steps per strip in the reader's loader.

**Round 2 in short [measured, 10 seeds, 30 rendered and 35 real test pages, 4800 + 4800 test patches].** Ensemble = the 10 networks' mean probability on one fixed test set; the interval is a bootstrap over test pages and does not include training noise. Text faces change only text, which few patches contain, yet moved the ensemble by +1.7 while text faces plus old rest moved it by +0.3: so ensemble differences under about 2.5 points are noise. Clear results: strong joint fill -5.4 (closer), strong regional inking -2.5 with LR -5.5 (closer), low edge bumps LR -5.6 (closer for run lengths, network unchanged); line wobble +11.4, pinholes +7.8, full edge bumps +6.8 (further away). My first combined `recipe` (jitter + regional inking + joint fill + line wobble + low edge bumps) was +9.4 because it still contained line wobble. Round 3 (recipes without wobble: regional strong + joint fill strong + low edge bumps, with and without jitter, and replicates of the three winners; job 314098) and a reader probe of the tuned steps (job 314090, `reader_eval_heavy2.json`) were still running when this report was written; their results land in `realism3/accuracy.json` and `reader_eval_heavy2.json` in the scratch folder.

## What the real pages show that the base does not produce

Looked at 28 full-resolution crops over 6 pages of both works, cut through realguard (`$SCORISTA_LOGS/failures/invent/real/`), next to the same kind of window of `clean`, `heavy`, `heavy+engraved_full` and `heavy+engraved_low` renders (`$SCORISTA_LOGS/failures/invent/render/`). Each line: the property, where I saw it, whether the base has it, and where it would be made.

| property of the real print | seen in | in the base? | can be made in |
|---|---|---|---|
| White windows between lines, stems and beams are rounded rectangles: concave corners filled with ink (ink squeeze) | `H01b_dense_8ths_staccato`, `H17b_ledger_lines`, `D41d_hair_mark` | partly: corners are sharper | loader (joint fill) |
| Noteheads fused to stems and to the lines they touch; ledger lines fused to heads into a "comb" | `H17b`, `H01e` | no | loader (joint fill) + renderer (short ledgers) |
| Edges wobble at 0.2-0.5 sp scale with 1-2 px amplitude, with small spurs on staff lines | `D41d`, realism montage `m1-scan-look/realism/heavy_engraved_full_surest_real.png` | no: only 1 px roughness | loader (edge bumps) |
| Regions printed pale: staff lines and barline break into dashes, text hairlines break | `D41a_pale_region` (right barline dashed), `D14a_title_tempo_text` ("con moto" letters broken) | no: thinning patches are 0.4-1 sp, not regions | loader before the threshold (regional inking) |
| Regions printed heavy: everything in a bar fuses | `H01f_slanted_16th_beams`, `H01b` | partly (spread patches) | loader (regional inking) |
| Staff lines of uneven thickness along and between lines | all crops | yes (16% vs 14% variation, branch measurement) | covered |
| Slight waviness of ruled lines | `D41d` | no; my line wobble prototype made things worse | not solved |
| Bilevel stair steps | all crops | yes: the scans are on their native 600 dpi grid. Identical neighbouring rows at even and odd offsets 0.052/0.051 (Haydn p1), 0.011/0.005 (Dvořák p14), no column pairs: no upsampling **[measured, 4 pages]** | covered |
| Dvořák pages have almost no one-pixel ink runs: 0.43% of row runs [0.31-0.52%] against 5.2% [2.5-9.8%] on Haydn and 0.89% on the base **[measured, 44 + 26 + 30 pages]** | `corner_metric.json` | no: a smoothing (despeckle) step of the scan | loader: a 1 px open-close, not prototyped |
| Pinholes in large black areas (Haydn) | branch realism montage | partly (holes) | my prototype looked like salt and failed |
| Specks, a stray hair-like mark | `D41d` (a mark between staves) | yes (specks) | loader (hairs), rare |
| Hairpins long (8-10 sp) and narrow (opening about 0.4-0.6 sp), looking like extra lines | `D27a_riten_dense_beams`, `D14c_hairpins_slurs`, `D41a` | no: Verovio opens them to 1.5 sp | renderer option |
| Ledger lines short and thick, sticking out little past the head | `H17b` | no: the branch draws 0.54-0.75 sp extension | renderer option |
| Notehead shape: larger, more oval, tilted, with a tail into the stem; varies from note to note | `H01b`, `H17b`, `H17e_quarter_rests` | no: one modern glyph, identical copies | renderer (jitter; shape needs a font) |
| Old engraved clefs with filled loops; heavy sharps | `H01a_system_start`, `H01e` | no; Verovio 6.4.1 ships Leipzig, Bravura, Leland, Gootville, Petaluma, all modern (`glyph_sheet.png`) | renderer: a custom SMuFL font through `fontAddCustom`, none found |
| Quarter rest in the modern zig-zag shape | `H17e_quarter_rests`, `D41e_rests` | yes | the old quarter rest (SMuFL U+E4F2) is *not* what these editions use |
| Text: bold Clarendon-like instrument names and bar numbers (Haydn), Scotch roman title (Dvořák), Palatino-like footer, old italics for "cresc.", "dim." | `H01a`, `D14a`, `H17c_bottom_edge_pageno`, `D14c` | no: Times / Nimbus Roman | renderer (text faces); old italic not available |
| Courtesy accidental in square brackets `[♮]` | `D27b_beam_stacks_tenuto` | in the vocabulary (bracket.left) | covered |
| Plate number "E.E. 6065", page numbers, running footer "Op. 76, No. 2  129" | `D14d_plate_number`, `D27d_page_corner`, `H17c` | no | renderer or loader text in the margins (layout text labels) |
| A dashed rule at the foot of a page (edge of a pasted plate) | `H17c` | no | rare; not worth a step |
| Tight spacing, symbols colliding in dense bars | `D41b_dense_16ths_accidentals`, `D27a` | no (layout) | renderer (`spacingLinear`, `spacingNonLinear`) |
| Beams one sp apart | known from the branch | no (0.14 vs 0.34 sp gap) | renderer SVG edit (open point on the branch) |
| Show-through, gutter shadow, black scanner border, pencil | none seen in the 8 overview pages; one pencil mark reported on Dvořák p3 by report 01 | - | low priority |
| Skew, stretch, staff fan and bend | branch measurement | yes (warp) | covered |

## Feasibility by stage (step 2)

- **Loader (image operations on the rendered page):** every pixel step here keeps the pixel grid, so labels do not move. Each takes the image, the staff space, a generator and strength ranges in staff spaces. All meet 20 ms per strip. Pre-threshold steps (regional inking, show-through, pencil) must run before the print threshold of `engraved_*`, so they belong inside the damage recipe, not after it.
- **Renderer (SVG before rasterising):** `svglabels.parse_page` accumulates every `transform` down to each `<use>` glyph and takes the glyph's outline box from `<defs>`; text boxes are measured by rasterising each `<text>` alone with the same renderer. So any edit of the SVG string before `parse_page` keeps labels exact: per-glyph transforms (done: `jitter_svg`), a swapped glyph definition (done: `oldstyle_svg`), `font-family` of text (done), stroke widths (the branch's `engraving.apply_svg` already does this). Rotated glyphs get the axis-aligned box of the rotated outline box, at most a few percent larger at 3°. The notehead's staff position is unaffected while its vertical offset stays under a quarter of a space (jitter is under 0.04 sp).
- **Verovio options, free:** `hairpinSize` (1.0-8.0 units, default 3), `ledgerLineExtension` (0.2-1.0), `spacingLinear` / `spacingNonLinear`, `fontAddCustom` for another SMuFL font. resvg on the nodes draws C059, P052, URW Bookman, Nimbus Roman and D050000L; it draws nothing for Utopia, Bitstream Charter and Century Schoolbook L **[measured]**.
- **Offline:** nothing here needs it. A real engraved music font would (designing or converting one).

## The prototypes (step 3)

Module: `$HOME/.cache/scorista-agents/failures/invent/degrade.py` (numpy + OpenCV, one function per step). Renderer edits: `render_variants.py` in the same folder. Triptychs (real crop | base | base + step, same window of one render; `_zoom` versions at full resolution): `$SCORISTA_LOGS/failures/invent/triptychs/`.

- **joint fill.** Finds horizontal strokes (opening with a 1.2 sp horizontal line), vertical strokes (the same, vertical) and blobs (opening with a 0.44 sp disc); a closing with a disc of the drawn radius is kept only within that radius of a meeting of two kinds (horizontal with vertical or blob, vertical with blob), in smooth patches. **[seen]** `tri_joint_fill_..._zoom.png`: the corners of the white windows round off; `tri_joint_fill_strong_..._zoom.png` (radius 0.15-0.25 sp) is the first picture whose windows look like the Haydn ones next to it. Honest limit: real windows are rounder and the scan's beams are farther apart; next to a stem the fill also bridges two close beams. Labels: ink only grows inside the radius of existing ink; the branch's `ink_margin` must add the radius.
- **regional inking.** Ink darkness on the grey clean page multiplied by exp(sigma x smooth noise) with a correlation of 3-15 sp, before the threshold. **[seen]** `sheet_sq7284122_s0_p1_pre.png`: a sharp sign breaks into pieces in a pale patch, like the dashed barline of `D41a`. `tri_regional_ink_...png` shows little in its window: the field is large-scale. Labels: unchanged; a pale region can delete a dot (the branch's `ink_px` check catches it).
- **edge bumps.** Every edge moves in or out by a smooth field of 0.15-0.4 sp correlation through the signed distance to the edge. **[seen]** `tri_edge_bumps_..._zoom.png`: lines and heads get a lumpy outline. Measured too strong at sd 0.02-0.05 sp (reader breaks, network spots it); `edge_bumps_low` (0.01-0.025 sp) in round 2. Labels: ink stays within 3 sd of the clean ink.
- **line wobble.** Top and bottom edges of horizontal strokes move by smooth integer fields. First version (0.03-0.07 sp) cut lines and made blobs (`test/sheet_sq7284122_s1_p3.png`); the reduced one (0.01-0.03 sp) looks subtle by eye but measurably *worse* (white notches next to protected stems, my guess). Dropped.
- **line breaks.** White gaps across staff lines at 0.3-4 per 100 sp of line, and cuts in thin strokes, more where thinner. Matches the real rate (0.64 per 100 sp, branch) but invisible in a window (`tri_line_breaks_...png`) and without effect on either probe.
- **aliasing.** Area-reduce by 0.5-0.75, threshold, enlarge by nearest neighbour. Not motivated: the scans are on their native grid (above).
- **pinholes.** White dots 0.4-1.2 px in solid ink. **[seen]** `tri_pinholes_..._zoom.png`: salt in every head and line; the Haydn crop next to it has none. Dropped.
- **hairs, border, show-through, pencil.** Thin curved dark or light lines; a black band at a page edge; a mirrored, blurred page added faintly before the threshold (gone after it, `sheet_..._pre.png`); Hershey script digits and ticks in grey near noteheads. Cheap; nothing on these pages asks for them.
- **per-glyph jitter.** Every `<use>` gets `translate(dx,dy) <its transform> rotate(a) scale(s)`. **[seen]** `jitter_check.png` (label boxes follow the moved heads), `tri_jitter_..._zoom.png` (subtle).
- **text faces, old quarter rest.** `font-family` of Verovio's text set to C059, P052 or URW Bookman; the quarter-rest glyph definition replaced by U+E4F2 from the same font. **[seen]** `glyph_sheet.png`, `tri_textface_...png` (P052 bold differs little from Nimbus Roman bold), `tri_oldstyle_...png`: the old rest is wrong for these editions (`H17e_quarter_rests`).

## The probes (step 4)

**Realism.** `realism_probe.py` reuses the branch's `scripts/scan_look/realism.py` function by function (read-only copy at commit ac52d54): 30 px per space, 128 px patches with at least three mostly-ink rows, real pages only through `realguard` (both validation works, alternate pages to train and test: 35 + 35), renders split by score. Renders: 60 new pages (30 `render_train` scores, two pages each, engraving and staff space as the branch), each variant replaying the same `engraved_full` recipe and seed, so a variant differs from the base only by its step. One change for speed: the branch's run-length histogram loops over all runs once per patch (quadratic); a bincount gives identical histograms (checked) in linear time. With 60 pages the base is easier to spot than in the branch's 30-page test (network 75.8 ± 3.3 vs 64.9 ± 0.7): more training patches make a stronger classifier, so compare differences, not levels.

Noise. The network differs by 3-6 points between seeds on the *same* data (GPU training is not deterministic, and seeds change the training subset), so single-step differences under about 4 points are noise for it. The logistic regression varies by 0.1-0.4 points, so its differences above about 1 point are real for that classifier; it only sees run-length statistics, so it is blind to shape. Round 2 fixes the test patches across seeds, uses 10 seeds and scores the seed ensemble with a page bootstrap.

**Reader.** `reader_eval.py` runs the first reader (positions checkpoint) on the generator's staves and matches with `scorista.viewer.compare.match` (IoU 0.5, score 0.25). Two sets, both pixel-only so labels are exact:
- 30 pages of `rendered/m1-first-v2` (split `render_validation`, Verovio's thin default drawing, 21 px per space): clean, then the print stage of `engraved_full` without its geometry, then print + each step.
- 30 of my heavy renders (the branch's engraving, 29-34 px per space): heavy, print, print + each step, and the jitter render + print.

| set, variant | noteheads | position right | rests | accidentals | clefs | flags | dots | slurs/ties | hairpins | ledgers | beams | false boxes per page |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| m1-first-v2 clean | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.99 | 1.00 | 0.70 | 0.64 | 70 |
| m1-first-v2 print | 0.84 | 0.57 | 0.67 | 0.78 | 0.99 | 0.86 | 0.86 | 0.72 | 0.02 | 0.65 | 0.52 | 385 |
| heavy, no damage | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.86 | 0.98 | 0.98 | 0.99 | 0.72 | 183 |
| heavy print (base) | 0.96 | 0.73 | 0.64 | 0.52 | 0.84 | 0.56 | 0.61 | 0.58 | 0.32 | 0.93 | 0.43 | 366 |
| + joint fill | 0.93 | 0.71 | 0.47 | 0.27 | 0.62 | 0.29 | 0.44 | 0.57 | 0.31 | 0.90 | 0.37 | 299 |
| + closing | 0.93 | 0.72 | 0.45 | 0.20 | 0.52 | 0.29 | 0.26 | 0.54 | 0.27 | 0.88 | 0.36 | 310 |
| + edge bumps (full) | 0.61 | 0.27 | 0.10 | 0.21 | 0.24 | 0.13 | 0.24 | 0.37 | 0.03 | 0.84 | 0.29 | 321 |
| + pinholes | 0.65 | 0.39 | 0.46 | 0.40 | 0.73 | 0.43 | 0.51 | 0.58 | 0.29 | 0.91 | 0.34 | 336 |
| + regional inking | 0.94 | 0.69 | 0.62 | 0.50 | 0.84 | 0.54 | 0.60 | 0.61 | 0.24 | 0.93 | 0.44 | 378 |
| + line wobble | 0.95 | 0.70 | 0.62 | 0.47 | 0.82 | 0.52 | 0.56 | 0.59 | 0.20 | 0.87 | 0.42 | 408 |
| + line breaks | 0.95 | 0.70 | 0.62 | 0.51 | 0.84 | 0.55 | 0.59 | 0.57 | 0.33 | 0.93 | 0.46 | 386 |
| + aliasing | 0.92 | 0.72 | 0.57 | 0.51 | 0.83 | 0.44 | 0.58 | 0.44 | 0.04 | 0.96 | 0.34 | 287 |
| + hairs | 0.96 | 0.73 | 0.64 | 0.52 | 0.84 | 0.56 | 0.60 | 0.59 | 0.32 | 0.93 | 0.44 | 371 |
| jitter render + print | 0.96 | 0.73 | 0.63 | 0.52 | 0.84 | 0.54 | 0.59 | 0.59 | 0.32 | 0.93 | 0.43 | 365 |

Recall at score 0.25, 30 pages each; truth counts on the heavy set: 8020 noteheads, 1502 rests, 2102 accidentals, 440 clefs, 722 flags, 581 dots, 1500 slurs and ties, 276 hairpins, 2179 ledger lines, 1372 beams. Stems are left out: their boxes do not match the reader's convention (recall 0.01-0.85 depending on the set). Full numbers: `reader_eval.json`, `reader_eval_heavy.json`.

What this says **[judgement]**:
- The base print stage alone already reproduces the scan failures of report 01 on heavy renders: the right staff position drops from 99.7% to 73%; false beam boxes rise from 36 to 117 per page, false ledger lines from 3 to 35, false noteheads from 0.4 to 35 (`extra_per_page` in the json). So the branch's presets are the main lever; training on them is the first fix, and every new step is on top.
- Joint fill (and closing) cut accidentals, clefs, rests and flags by a further quarter to a half, the same classes report 01 finds missing on Haydn (clefs 0 of 22, key signatures 0 of 22). These are the steps the reader does not yet survive and that look like the scans.
- Edge bumps at full strength and pinholes break noteheads and positions more than any scan does; jitter, hairs and line breaks change nothing (the reader already survives them, so they teach little).

## Recommendation (step 5)

Order to build in `src/scorista/damage/` after the other agent's fix round is merged:

1. **Joint fill** as a print-stage step after `Spread` (radius 0.1-0.25 sp, kept in 60-100% of the page by smooth patches). Add its radius to `ink_margin`. Test: it never adds ink farther than the radius from existing ink, and it never adds ink where only one stroke kind is near (two parallel beams far from a stem stay apart).
2. **Regional inking** as a pre-threshold step (a smooth multiplicative field on ink darkness, sigma 0.15-0.35, correlation 3-15 sp). It only moves which pixels pass the existing threshold, so the existing margin bound holds if the field is bounded (clip at 3 sd).
3. **Edge bumps** at low amplitude (sd 0.01-0.025 sp, correlation 0.15-0.4 sp), after the threshold of the print stage; margin plus 3 sd.
4. Renderer, in `pagesettings`: `hairpinSize` drawn from 1.0-2.0 units, `ledgerLineExtension` from 0.3-0.5 (lower the engraving range), text face drawn from Nimbus Roman, C059, P052, URW Bookman; per-glyph jitter only at low probability (measured +2.2 away from the scans; my guess: offsets open hairline gaps between head and stem).
5. Cheap extras at low probability: line breaks, hairs. A 1 px despeckle (open-close) with probability 0.3 to match the Dvořák scans' smooth edges (measured property, not prototyped).

Do not build: line wobble, pinholes, coarse-grid aliasing, plain closing, black border, show-through, the old quarter rest.

**Proposed training recipe** (starting point for the next layout and reader runs; per page unless noted):

| step | probability | range |
|---|---|---|
| branch engraving (renderer weights) | 1.0 | as `engraving.RANGES`, but ledger extension 0.3-0.5 |
| narrow hairpins | 0.7 | `hairpinSize` 1.0-2.0 units |
| period text face | 0.5 | C059, P052, URW Bookman (else Nimbus Roman) |
| per-glyph jitter (optional; measured slightly away from the scans) | 0.2 | rotation sd 1.5° (clip 3°), scale sd 3%, offset sd 0.01 / 0.02 sp (smaller x offset: keep heads on their stems) |
| regional inking (pre-threshold) | 0.6 | sigma 0.15-0.5, correlation 3-15 sp |
| `engraved_full` / `engraved_low` print stage | 0.8 | branch ranges |
| joint fill | 0.7 | radius 0.10-0.25 sp (two thirds of pages at 0.15-0.25), keep 0.6-1.0, patch 1-4 sp |
| edge bumps | 0.5 | sd 0.01-0.025 sp, correlation 0.15-0.4 sp |
| line breaks | 0.3 | 0.3-4 per 100 sp of line; thin strokes 0-3 per 100 sp |
| hairs | 0.1 | 0-1.5 per 1000 sp² |
| branch geometry and final threshold or grey reduction | as branch | as branch |

Keep 20% of pages undamaged (clean or heavy only), so the models keep their clean accuracy.

## What did not work, and limits

- Line wobble, pinholes, full-strength edge bumps and both stacks (six-step `combo` +12.3 network / +9.5 LR; `recipe` +9.4 ensemble) made renders easier to spot; the stacks inherit line wobble. Stacking every plausible step is not a recipe; the proposed recipe above is untested as a whole until round 3 reports.
- The old quarter rest (U+E4F2) is not what these two editions print.
- Utopia does not render through resvg on the nodes; the first text-face run fell back silently on some pages (fixed, re-rendered).
- The realism network is too unstable for single-step decisions; only large changes (stack, wobble, pinholes) are clear on it. A patch classifier also does not see shapes larger than 4 sp (glyph style, spacing, hairpins), so renderer changes show little on it whatever their value.
- The label-free "closable ink" number (ink a closing would add) does not separate the base from the scans: base 2.0% at radius 0.1 sp, Haydn 1.6% [1.1-2.5], Dvořák 2.1% [1.9-2.3] **[measured, 30 / 26 / 44 pages]**. Joint fill's case rests on the pictures and the reader probe, not on this number.
- The reader probe runs on the generator's staves, not on predicted ones, so layout errors do not enter. Stems and beams are scored with a box convention that does not fit thin strokes.
- Only two works, both validation; the sealed test works may show borders, show-through or pencil that these do not.

## Appendix: files

- Prototypes and scripts: `$HOME/.cache/scorista-agents/failures/invent/` (`degrade.py`, `render_variants.py`, `degrade_pages.py`, `realism_probe.py`, `reader_pages.py`, `reader_pages_heavy.py`, `reader_eval.py`, `time_ops.py`, `corner_metric.py`, `alias_check.py`, `glyph_sheet.py`, `montage.py`, job scripts `job_cpu.sbatch`, `job_gpu.sbatch`; branch code snapshot at ac52d54 in `snap/`).
- Results: `realism/accuracy.json` (round 1), `realism2/accuracy.json` (round 2), `reader_eval.json`, `reader_eval_heavy.json`, `corner_metric.json` in the same folder; `timing.json` and all rendered variants in `$SCORISTA_DATA/tmp/failures-invent/` (`renders/`, `pages/`, `reader/`, `reader_heavy/`).
- Images: `$SCORISTA_LOGS/failures/invent/` (`real/` 28 crops, `render/` same-window render crops, `triptychs/`, `overview/` gridded pages, `glyph_sheet.png`, `jitter_check.png`, `reader_heavy_truth_check.png`, `test/` first contact sheets, realism montages in `realism*/` of the scratch folder).
- Jobs (delta): renders 314027, 314038; degradation 314039, 314074, 314097; timing 314040; realism 314069 (round 1), 314078 (round 2), 314098 (round 3, pending); reader 314035, 314070, 314090 (pending); metric 314086.
