# Failure modes on real scans, by eye

**Result.** On real scans the reader's worst error is not a missing box: it puts the notehead on the wrong staff line, almost always one line too high (64 of 226 noteheads I checked, in a sample tilted toward hard passages). The cause I can see is that thick, ragged staff lines get read as ledger lines and as beams, which then also hides noteheads, clefs and key signatures. The Haydn scan (staff lines about 0.3 staff spaces thick) fails several times more often than the Dvořák scan (about 0.15 to 0.2), so line weight and fused ink are the first things training pages must show.

Everything below is from looking at prediction images. No job was run, no ground truth was used. Tags: **[seen]** = visible in a named image, **[counted]** = my count over the inspected regions, **[judgement]** = my interpretation.

## What was inspected

- 57 enlarged regions from 10 real pages (25 Haydn Op. 76 No. 2, 32 Dvořák Op. 51), each about 900 x 500 px of the 3000 px page, enlarged 1.6 times. 5 extra close-ups for counting staff positions.
- 4 regions and 1 whole page from the 3 clean rendered pages (prediction and truth).
- 3 app screenshots of a Haydn scan, 4 real and 2 rendered pages from the layout failures folder.
- All crops are in `$HOME/scorista-logs/failures/visual/`. Crop script: `$HOME/.cache/scorista-agents/failures/visual/crop.py`.

Terms, once: a *staff* is the five lines; a *staff space* is the distance between two lines; a *ledger line* is a short extra line for notes above or below the staff; a *beam* is the thick bar joining short notes; a *stem* is the thin vertical stroke of a note; a *clef* is the big sign at the staff start that fixes which pitch each line means; a *key signature* is the group of sharps or flats after it; an *open notehead* is the hollow one of long notes; a *slur* or *tie* is a curved line over notes; a *hairpin* is the long wedge for louder or softer; a *barline* is the vertical line between bars. *Staff position*: 0 on the middle line, +1 per line or space upward.

## The one table

Counts are regions with at least one clear case, out of 57 real regions (H = of 25 Haydn, D = of 32 Dvořák).

| # | Failure mode | Model | Regions | What the picture looks like there | On clean renders? | Fix lies in |
|---|---|---|---|---|---|---|
| 1 | Notehead found, staff position wrong (mostly one line too high) | reader | 19 (H 9, D 10); 64 of 226 noteheads checked | Note on or above the top line, thick short ledger lines, a staff-line piece between two stems that looks like a ledger line | No (0 wrong in 4 regions) | damage + engraving |
| 2 | Staff lines boxed as long "beam" boxes | reader | about 50 (H 25, D 25) | Staff line as thick as a thin beam, ragged edge, long empty stretch | No | damage |
| 3 | Staff-line pieces boxed as ledger lines | reader | about 47 (H 23, D 24) | Short thick dash of staff line next to a notehead, between two stems | No | damage + engraving |
| 4 | Filled notehead missed | reader | 46 (H 24, D 22) | Head fused with stem, staff lines and beam into one blob; white gaps shrunk to small windows | No | damage + engraving |
| 5 | Open notehead missed | reader | 12 of about 16 regions that contain one | Hole nearly closed by ink, or cut in two by a thick staff line | No | damage + engraving |
| 6 | Clef and key signature not boxed | reader | 14 of 14 system starts; Haydn clefs 0 of about 22, Dvořák about 16 of 19 | Old engraved clef, loops filled with ink, fused with the lines; flats squeezed against it | No (all boxed) | engraving + damage |
| 7 | Beam slab: 2 or 3 beams and the staff lines merged into one black block | reader | 10 (H 10, D 0) | Solid block with a few white slits; in one place grey dither | No | damage + engraving |
| 8 | Notehead box on something else (rest, repeat barline, clef, letter, hairpin tip) | reader | 9 | Any compact black blob one staff space high | Not seen | damage |
| 9 | Duplicate boxes on one slur, tie, hairpin or beam; two notehead boxes with different numbers on one head | reader | about 28 (H 10, D 18) | Long thin stroke crossing staff lines | Yes, milder (slurs, hairpins) | not a scan problem |
| 10 | Staff box too long sideways | layout | all 14 real pages | Staff ends at a thick bracket or barline, then white margin | No (tight) | engraving / page layout |
| 11 | Barline missed, or one staff of a system loses bars | layout | 4 of 4 layout failure pages, 2 regions | Barline crossed by a hairpin, accent or slur; thick repeat barline with dots; stems as thick as barlines | Rare (1 short invented bar) | engraving + damage |
| 12 | Expression text not boxed ("cresc.", "dim.", "arco", "pizz.") | layout | 12 of about 20 regions with such text | Fat old Roman type, or italic with broken strokes, close to the staff | No (boxed) | engraving (fonts) |
| 13 | System box missing or shifted | layout | 2 pages missing one system; shifted on all | Indented first system with instrument names; heavy left bracket | No | engraving / page layout |

## The five that cost most

### 1. Wrong staff position, one line too high (reader)

- **[counted]** I read the staff position off the picture for 226 noteheads and compared with the printed number. 64 were wrong: Haydn 37 of 109, Dvořák 27 of 117. About 60 of the 64 were too high, nearly all by exactly 2 (one line). The sample is biased: I went looking in ledger-line passages.
- **[seen]** `H013_poszoom_x420_y385.png`: staff lines are at the blue top and bottom lines and three between. All five boxed heads read 2 too high (the head on the middle line is labelled 02, the head on the top line 06). Short orange ledger-line boxes sit on real staff lines next to them.
- **[seen]** `D009_poszoom2_x470_y360.png`: four notes above the staff. The left two are labelled 10 and 09, true 8 and 7. The right two are correct. Under the left two the reader drew a ledger-line box on the top staff line; under the right two it did not.
- **[seen]** Whole groups shift together: `H008_ledger_x500_y2050.png` (two groups of three on the first ledger line, all labelled 08, true 6), `D009_slurs_x300_y3040.png` (second staff, every head 2 or 4 too high).
- **[seen]** Notes inside the staff in open spacing are mostly right: `H005_dyn_x700_y2100.png`, `D003_beams_x1250_y1280.png`, `D012_start_x220_y420.png`. Notes below the staff with ledger lines are mostly right: `D013_ledger_x300_y560.png`.
- **[judgement]** The reader seems to place a note by counting lines near it. When a staff-line piece is taken for a ledger line, the count is one too many. This links mode 1 to modes 2 and 3. It is a hypothesis; the pictures show the co-occurrence, not the mechanism.
- **Clean pages:** not seen. `R1pred_ledger_x1400_y1780.png` has notes up to position 12, all right.

Training page must show: noteheads on and just above the top line where the staff line is 0.25 to 0.35 staff spaces thick; ledger lines as thick as the staff lines, short, sticking out only 0.3 staff spaces past the head and touching it; notes packed 1.5 to 2 staff spaces apart so that the staff line between two stems is a short dash; stems 0.15 to 0.2 staff spaces thick. Thickness is a property of the damage. Ledger length, note spacing and stem weight are properties of the engraving.

### 2. Missed noteheads in fused ink (reader)

- **[counted]** At least one missed head in 46 of 57 regions. Haydn: often a third to a half of the heads in a dense bar. Dvořák: a few per region.
- **[seen]** `H005_start_x220_y320.png`: first beamed group, four heads, none boxed. `H012_ledger_x1500_y3000.png`: a rising run of about 14 high notes, 5 boxed; heads with 3 or 4 ledger lines have become "fishbone" blobs. `H012_calm_x300_y2500.png`: 4 notes with flags, 1 boxed.
- **[seen]** Open noteheads: `D013_calm_x1500_y2400.png` (3 of 8 missed), `H005_calm_x200_y3000.png`, `D012_calm_x700_y3300.png` (whole note under the bottom line, no box).
- **[seen]** Clean pages: every head boxed in the 4 regions.
- **[judgement]** In the Haydn scan the head is not an ellipse on thin lines. It is a bulge in a black grid, and the white between two lines is a row of small rounded windows.

Training page must show: filled heads touching the stem and both neighbouring staff lines with no white gap; heads 1.2 to 1.3 staff spaces wide; white gaps between lines reduced to about 0.65 staff spaces; open heads whose hole is a thin slit or closed, and open heads on a line cut into two half-moons; stacks of 3 or 4 ledger lines merged with the head and stem. Ink spread is damage. Head size, wall thickness of open heads and ledger spacing are engraving.

### 3. Staff lines read as beams and as ledger lines (reader)

- **[seen]** The app screenshot `scans-val_zoom.png` names the classes: the selected long box along a staff line is "beam, score 0.43", and the symbol list of one bar is mostly "ledger line". In the page images these are the long and the short thin orange boxes. I could not read the class of every orange box, only its shape.
- **[counted]** Long boxes along staff lines: all 25 Haydn regions, about 25 of 32 Dvořák regions. Short ledger-like boxes on staff lines: about 47 of 57.
- **[seen]** Worst in bars with little in them: `H005_start_x220_y320.png` (second staff, one whole rest, five long boxes), `H013_beams_x400_y3040.png` (two empty staves full of long boxes), `H013_slurs_x1600_y600.png`. The Dvořák scan with thinner lines is nearly free of it in empty bars: `D003_calm_x250_y560.png`.
- **[seen]** Clean pages: none.
- **[judgement]** In clean renders a beam is about 8 times thicker than a staff line. In the Haydn scan the ratio is about 2. The reader has learned "thick horizontal bar = beam" and "short thick dash = ledger line".

Training page must show: staff lines 0.2 to 0.35 staff spaces thick with a wavering edge and wavering thickness along the line, including whole empty bars of them; beams only 1.5 to 2.5 times thicker than the staff lines; staff lines with small breaks and nicks. This is a property of the damage and can be added to any clean render (the branch's ink spread and heavier engraving go this way; the pictures say the upper end, 0.3 and more, is needed).

### 4. Clefs and key signatures not boxed (reader)

- **[counted]** Haydn: 0 of about 22 clefs boxed, 0 of about 22 key-signature signs. Dvořák: about 16 of 19 clefs, about a fifth of the flats.
- **[seen]** `H005_start_x220_y320.png`, `H008_start_x300_y360.png`, `H012_start_x280_y360.png`, `H013_calm_x250_y1500.png`: no box on any clef. `D003_start_x220_y1250.png`: clefs boxed, the three flats of each staff not. `D006_start_x180_y1300.png`: a notehead box (04) on the treble clef.
- **[seen]** Clean pages: clef and every flat boxed (`R1pred_start_x200_y1000.png`, `R3pred_a_x250_y500.png`).
- **[judgement]** Few boxes are lost, but each one changes the pitch of every note on the staff, so the cost is high.

Training page must show: clefs drawn in the old engraved style (fat spine, loops partly filled with ink, fused with the lines they cross); flats with the bowl filled, sharps as a black knot; key signature squeezed within 0.2 staff spaces of the clef and of each other. Glyph shape is engraving (the renderer's music font). The fill-in is damage.

### 5. Layout: barlines missed where something crosses them, staff boxes too long, text missed (layout)

- **[seen]** Barlines: `H008_dyn_x700_y360.png` has two barlines with accent wedges printed across them and no barline box. `real_Haydn_Op76No2_p017.png` (layout failures folder): repeat barline with dots in the third system not boxed, the last staff of the first system gets 3 bars instead of 7. `real_Dvorak_Op51_p029.png`: 3 instead of 5 bars in one staff where slurs and hairpins cross.
- **[seen]** Staff boxes: on every real page they run past the staff end by about 30 to 200 px of the 3000 px page (1.5 to 10 staff spaces), left or right. `D013_ending_x2000_y3120.png` shows four at once. On clean pages they are tight.
- **[seen]** Text: `H013_start_x220_y380.png` ("arco" twice, no box), `H012_beams_x500_y2140.png` ("pizz."), `D003_start_x220_y1250.png` ("cresc." twice), `D006_dyn_x800_y420.png` ("cresc." unboxed and two notehead boxes on its letters). Larger upright text is found ("Allegro assai.", "poco a poco rit. e dim.").
- **[seen]** System box: missing for one system on `real_Haydn_Op76No2_p001.png` and `..._p017.png`.
- **[judgement]** The overlong staff box probably costs the reader little. The missed barlines cost bars directly.

Training page must show: barlines with hairpins, accents and slurs printed across them; repeat barlines (thick plus thin plus two dots); barlines only as thick as the stems next to them; a heavy bracket and a thick final barline with white margin beyond; first systems indented with instrument names to the left; expression words in a fat old Roman face and a worn italic, set close under the staff. All of this is engraving and page layout, except the wear on the type, which is damage.

## What I recommend showing in training pages, in order

1. Staff lines 0.2 to 0.35 staff spaces thick, ragged, with thickness varying along the line, on full pages including empty bars. Damage. Addresses modes 2, 3, and by my hypothesis 1.
2. Ink spread strong enough to close the gap between head, stem, line and beam, to nearly close open heads, and to merge 2 or 3 beams with the lines. Damage. Addresses modes 4, 5, 7.
3. Thick short ledger lines, tight note spacing and thicker stems. Engraving. Addresses modes 1 and 3.
4. An old engraved clef and accidental style, with tight key signatures. Engraving. Addresses mode 6.
5. For the layout model: symbols crossing barlines, repeat barlines, heavy brackets, margins and indents that vary, old text faces. Engraving and page layout. Addresses modes 10 to 13.

## What I could not judge

- Completeness of missed-notehead counts in dense bars: the overlay covers the ink.
- Staff positions to better than plus or minus 1 where a box hides the line. The 64 of 226 figure is from a biased sample and from my eye, not from labels.
- The class of most orange boxes. Only the app screenshot gives names, for one Haydn page.
- Which score threshold the page images use, so I cannot say which false boxes a threshold would remove.
- Whether the upward position error comes from the picture alone or also from how the strip is cut. The staff boxes looked well placed vertically where I checked.
- Stems: missed on clean pages too (known), so I did not count them.
- Only two works. The Haydn page is the heavy extreme, the Dvořák page a moderate one.

## Appendix A: per page notes

All files are in `$HOME/scorista-logs/failures/visual/`. H = Haydn Op. 76 No. 2, D = Dvořák Op. 51. Six region types: start (clefs, key signature), beams, slurs, ledger, dyn (dynamics and text), calm.

**H p005** (`H005_*`)
- start: 3 clefs and flats unboxed; first group of 4 heads missed; second staff (whole rest) has 5 long boxes on staff lines; heads on the top line labelled 06, on the first ledger line 10.
- beams: about half the heads boxed; 09 for a true 7, 10 for a true 6; beam boxes cover whole groups.
- slurs: slurs and "mf" boxed; long boxes along lines in every staff; chords below the staff read right (-8).
- ledger: staccato dots boxed; heads below the staff mostly right; staff box sticks out left.
- dyn: "fz" boxed; repeated chords right (0, -3, 5); beams boxed.
- calm: clefs unboxed; whole and half notes mostly unboxed; 8 equal repeated notes, 3 boxed, labelled 04, 04, 06.

**H p008** (`H008_*`)
- start: clefs unboxed; fermatas boxed; long boxes everywhere.
- beams: thick double beams in one box; heads above the staff 2 too high.
- slurs: slurs and dots boxed; several chord heads missed; 12 for heads with two ledger lines.
- ledger: see mode 1; first heads of groups missed.
- dyn: two barlines crossed by wedges, no barline box; several heads missed.
- calm: a quarter rest boxed as notehead -06; half notes missed; viola staff box starts far left of the staff.
- volta: thick repeat barline gets notehead boxes (-04); whole notes just under the bottom line labelled -04 (true -5); 4 of 6 fermatas boxed; staff boxes run about 90 px past the end.

**H p012** (`H012_*`)
- start: clefs and sharps unboxed; eighth rests unboxed; viola staff, 4 notes, none boxed, covered by long boxes.
- beams: triple beams fused into slabs, mostly unboxed; "pizz." unboxed, the letter z boxed as a symbol.
- ledger: 5 of about 14 heads boxed; 07 for a true 5; beam slab unboxed.
- slurs: best Haydn region; a descending run under the staff flattened to -04 three times; one notehead box on a beam.
- dyn: notehead box on the double barline; naturals of the key change unboxed; a grey dithered beam block with nothing detected; duplicate boxes on a long slur.
- calm: 1 of 4 flagged notes boxed; rests unboxed.

**H p013** (`H013_*`)
- start: see mode 1; "arco" unboxed twice.
- beams: heads below the staff right (-6, -8); two empty staves full of long boxes.
- slurs: long slurs lost among strip boxes; several heads missed.
- ledger: below-staff heads right; beams as slabs.
- dyn: "pizz." unboxed three times; letter boxes on z.
- calm: clefs unboxed; long boxes in all three staves.

**D p003** (`D003_*`)
- start: clefs boxed; 0 of 6 flats; "cresc." unboxed twice; 3 heads missed; positions right.
- beams: nearly complete and right; 3 short false ledger boxes.
- slurs: hairpins doubled or missed; a pencil mark at the right is ignored (good).
- ledger: 4 or 5 of 8 heads above the staff too high (08 for 6, 11 for 5 or 6).
- dyn: "cresc." boxed twice; an accent pair unboxed; 3 or 4 heads missed.
- calm: clean; whole notes right; no long boxes in empty bars.

**D p006** (`D006_*`)
- start: notehead box on a treble clef; staff boxes stick out left; positions mostly right.
- beams: heads on the top line labelled 06 twice; "dim." unboxed, letters boxed as symbols.
- slurs: viola staff covered in long boxes; several heads missed.
- ledger: two boxes with 10 and 12 on one head; half-note chord, 1 of 3 boxed.
- dyn: two notehead boxes on the letters of "cresc."; notehead boxes on hairpin tips.
- calm: long boxes in a rest bar; a sharp and its note missed.
- hairpin: 3 of 4 hairpins boxed; positions right.

**D p009** (`D009_*`)
- start: see mode 1 close-ups.
- beams: dense cello staff nearly complete; in the staff below, 3 or 4 of 9 high heads too high.
- slurs: tied whole note and grace notes unboxed; key signature unboxed; second staff all heads too high.
- ledger: about half the heads above the staff too high; a doubled, smeared "dim." unboxed.
- dyn: long boxes in a rest bar.
- calm: fine apart from 2 long boxes.

**D p013** (`D013_*`)
- start: "cresc." unboxed twice; one head 2 too high.
- beams: scale run mostly right; whole and half notes missed; 3 boxes on one tie.
- slurs: about 5 of 14 heads missed under slurs.
- ledger: below-staff positions right (-7, -9, -8).
- dyn: good; text boxed; a trill sign unboxed.
- calm: 3 of 8 open heads missed; 4 boxes on one tie.
- ending: 4 staff boxes run 60 to 200 px past the final barline; fermatas boxed.

**D p012, D p030** (`D012_*`, `D030_*`)
- p012 start: sixteenth run complete and right. dense: fused long boxes, "dim." printed over the staff unboxed. calm: whole notes missed.
- p030 start: time signature boxed; long boxes on the second staff. dyn: two hairpins and an accent unboxed. beams: good, about 4 of 30 heads missed.

**Clean rendered pages** (`R1pred_*`, `R1truth_*`, `R2pred_*`, `R2truth_*`, `R3pred_*`)
- Every notehead boxed with the right number, clefs and key signatures boxed, ledger lines boxed singly, no long boxes on staff lines.
- Stems mostly unboxed (known). Slurs and hairpins sometimes boxed twice. Letters of "dolce" boxed as symbols. One short invented bar in two staves of rendered page 1.
- Staff lines are hairlines, notes sit about 3 staff spaces apart, and nothing touches. The scans differ on all three.

## Appendix B: how the two scans differ to the eye

- Haydn: lines about 0.3 staff spaces thick, edges ragged, heads and stems swollen, white between lines reduced to rounded windows, beams merged. Almost every failure mode is at its worst here.
- Dvořák: lines about 0.15 to 0.2, small nicks and specks, heads clear. Detection is good; the remaining errors are positions above the staff, open heads, key signatures, text and duplicates.
- **[judgement]** Failure rate follows line weight and ink fusion more than anything else I could see. Tilt, bend and noise played no visible role on these pages.
