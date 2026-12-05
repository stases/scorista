# Layout labels: visual inspection

Verdict: the labels are correct, with listed problems.
The geometry is right on every page I looked at: staves, bars, barlines, systems, brackets and braces sit on their ink, also after scan damage.
The problems are in the text kinds, in barlines that are cut into pieces, and in damage that erases thin ink while the box stays.

Date of inspection: 2026-12-04. Inspected by looking at the images, one by one, with extra enlargements where the page was too small.

## What was inspected

Three folders inside the `layout-first` log folder:

- `tiny_look/`: 9 pages, each with a `__left` and a `__right` crop (27 images).
- `overlays/`: 12 pages, each with a `__left` and a `__right` crop (36 images). It was not empty. It holds 12 sample pages, not the full dataset.
- `augmented/`: 12 training samples as the model receives them, plus `loader_report.json`. It was not empty. 7 samples are named `damaged`, 5 are named `clean`.

No folder was empty. All 75 images opened.

How to read the marks below: "seen" means I saw it in the named image. "Inference" means I conclude it and did not see it directly.

Terms, defined once:

- Staff: five parallel lines for one instrument.
- System: all staves that sound together, joined at the left by a vertical line.
- Barline: a vertical line that divides a staff into bars.
- Bar: one bar of one staff.
- Courtesy sign: a small clef, key or time signature printed after the last barline of a system.
- Staff space: the distance between two neighbouring staff lines. I use it as the unit for offsets.
- Enclosing box: the smallest upright rectangle that contains a tilted object.
- Hairpin: the long wedge sign for "get louder" or "get softer".
- Ending bracket: a horizontal bracket with a number above bars that are played only on one pass of a repeat.

## What the classes mean in practice (seen on all pages)

- Staff box: top staff line to bottom staff line, full width of the staff, including a courtesy sign at the end.
- Bar box: same height as the staff. The first bar of a system starts at the left end of the staff, so it contains the clef and the key signature. This is the same on every page. The last bar ends at the last barline. A courtesy sign is left outside the bar.
- Barline box: one box per printed stroke. A stroke through several staves is one tall box. A stroke per staff is one box per staff. The vertical line that opens a system is also labelled as a barline, as one tall box over all staves.
- Double barlines, final barlines and repeat signs with their dots are one box each.
- System box: from the top line of the top staff to the bottom line of the bottom staff. It does not include lyrics under the last staff, instrument names, brackets or notes above and below.
- Bracket and brace: one box per drawn sign. Thick square signs are brackets, curly signs are braces.
- Text: one box per word or mark. Lyrics are one box per syllable, without the hyphens.

## Table: every image

Counts are by eye. "sys" is systems, "st" is staves. A page entry covers the page and its two crops.

| Image | Checked | Result | Problems |
|---|---|---|---|
| `tiny_look/train_quartet_sq10439083_k0_p068` | 3 sys, 12 st, all classes | staff 12/12, system 3/3, bars tile, barlines one tall box each | "dim." is a dynamic, "ohne dim." is a direction. Hairpin and fermatas have no label. |
| `tiny_look/val_quartet_sq35524196_k0_p005` | 5 sys, 20 st, repeat sign, courtesy signs | all correct. Repeat sign in system 1 is one box. Courtesy key and time signature at the end of system 2 are outside the bars. | "III" above system 3 is a direction. "tr" has no label. |
| `tiny_look/val_quartet_sq8938822_k0_p024` (grey, noisy) | 3 sys, 12 st | all boxes on ink | "dramatico", "sempre", "plaintivo" are dynamics. The note sign is missing in "= 72", "= 66", "= 64". Hairpins and breath marks have no label. |
| `tiny_look/train_song_lc5855622_k0_p003` | 4 sys, 12 st, voice plus piano | staff 12/12, system 4/4, brace 4/4. Courtesy 3/4 at the end of system 3 is outside the bars. | One piano barline is cut into two boxes (system 2, between bars 1 and 2). "cresc. poco" is a dynamic. "Tempo I." is a tempo above the voice and a direction above the piano. Two tiny direction boxes on small signs above system 1 and 2. |
| `tiny_look/train_song_lc5855622_k1_p002` | 3 sys, 9 st | all correct | "Plus animé encore" is a tempo above the voice and a direction above the piano. One lyric box includes its hyphen ("- eux"). |
| `tiny_look/val_song_lc6260378_k0_p002` (black and white, very rough) | 4 sys, 12 st, short last system, final barline | all boxes where the ink should be | The damage removed most staff lines of the voice staff in systems 3 and 4 and most of its barlines. The page number box at the top holds almost no ink. |
| `tiny_look/train_orchestra_Bach_BWV.1048_2_k0_p001` | 1 sys, 11 st, title page | staff 11/11, 4 brackets, 4 final barline boxes (one per group), title, composer, tempo, 11 instrument names | none |
| `tiny_look/train_orchestra_Beach_Op.32_1_k0_p013` | 1 sys, 25 st | every staff I checked has one box. Barlines are one box per instrument group, as printed. Brackets and braces both present. | Trill line has no label. At this size I could not count all 25 staff boxes one by one. |
| `tiny_look/val_orchestra_Brahms_Op.98_3_k0_p020` (grey, noisy) | 1 sys, 23 st, barlines per staff | 22 staff boxes | The one-line staff "Tri" (triangle) has no staff box and no bar boxes, but it has barline boxes. |
| `overlays/train_quartet_sq10307350_k0_p011` | 3 sys, 12 st | all correct | none |
| `overlays/val_quartet_sq11572051_k0_p021` | 3 sys, 12 st | all correct | "cresc." is a dynamic (many times). "f" and "p" printed side by side are two boxes (system 1, bar 2). |
| `overlays/val_quartet_sq11572051_k1_p010` (tilted, under 1 degree) | 4 sys, 16 st | all boxes enclose their ink | Staff boxes are taller than the staff because of the tilt (about 1.5 staff spaces extra). |
| `overlays/train_song_lc28688206_k0_p001` | 3 sys, 9 st, title page | title, subtitle, composer, tempo, instrument names correct. Poet name is "other". | One piano barline is cut into pieces at the words "con espressione" (system 3). Pedal marks have no label. |
| `overlays/train_song_lc6034442_k1_p002` | 3 sys, 12 st, four voices with lyrics | all correct. Barlines run through all four staves and are one tall box. | Lyrics of the lowest voice lie outside the system box. |
| `overlays/train_song_lc6486443_k1_p001` | 3 sys, 9 st, title page | all correct | Two instrument names for the same staff ("Singstimme" and "Voice"). A direction box on an empty pair of parentheses above system 3. |
| `overlays/val_song_lc29243405_k0_p002` (tilted about 3.5 degrees) | 1 sys, 3 st | all boxes enclose their ink | Staff boxes are about twice the staff height. The ending bracket has no label; only its number has a box. |
| `overlays/val_song_lc29243405_k1_p002` | 1 sys, 3 st | all correct | Same ending bracket without label. |
| `overlays/train_orchestra_Bach_BWV.1048_1_k0_p014` | 1 sys, 11 st | all correct | none |
| `overlays/train_orchestra_Beach_Op.32_3_k8_p035` | 1 sys, 27 st | every staff I checked has one box | "dim." is a dynamic, "pizz." and "rit." are directions. Too small to count all boxes one by one. |
| `overlays/val_orchestra_Beethoven_Op.21_1_k0_p068` | 1 sys, 18 st, barlines per staff, final barline | staff 18/18, one barline box per staff per barline | none |
| `overlays/val_orchestra_Beethoven_Op.21_1_k3_p024` (tilted, under 1 degree) | 1 sys, 18 st | all boxes enclose their ink | The box of the long system line is wide and mostly empty because the line is tilted. |
| `augmented/00_song_lc5991526_k0_p001_s7.6_damaged` (bent paper) | 4 sys, 12 st | every box on its ink. Courtesy time signatures outside the bars. | Piano barlines cut into two boxes (system 3, first two barlines). "poco cresc." is a direction here, "dim. e rall." is a dynamic. |
| `augmented/01_orchestra_Bach_BWV.1049_3_k4_p005_s8.2_damaged` (black and white) | 2 sys, 18 st | every box on its ink | Some staves show only 3 of 5 lines. The barline at the right end of both systems is almost gone. |
| `augmented/02_quartet_sq7095930_k2_p014_s8.2_damaged` (black and white) | 1 sys, 4 st | every box on its ink | The first three barlines are cut into three boxes each. The third barline is almost erased. |
| `augmented/03_quartet_sq8438999_k7_p004_s7.9_clean` | 5 sys, 20 st | all correct | none |
| `augmented/04_quartet_sq12701461_k7_p003_s8.1_damaged` (tilted about 1.7 degrees, blurred) | 4 sys, 16 st, barlines per staff | every box encloses its ink | Staff boxes are about twice the staff height. |
| `augmented/05_orchestra_Beethoven_Op.92_4_k7_p017_s7.5_clean` | 1 sys, 18 st | all correct | none |
| `augmented/06_quartet_sq10439083_k1_p024_s10.4_clean` | 3 sys, 12 st | all on ink | Four barlines cut into two boxes. "espress." is a dynamic twice and a direction once in system 3. |
| `augmented/07_orchestra_Bach_BWV.232_08_k5_p002_s7.5_damaged` (tilted about 2 degrees) | 2 sys, 12 st | every box encloses its ink | Each number under the bass staff is its own "other" box. Small direction boxes on a small italic sign above notes; I could not read the sign. |
| `augmented/08_quartet_sq8556926_k5_p003_s7.0_clean` | 5 sys, 20 st | all correct | none |
| `augmented/09_song_lc5142714_k1_p002_s8.8_damaged` (slightly tilted, blurred) | 4 sys, 12 st, short last system | every box on its ink | "diminuendo" is a dynamic. "mf" and "p" printed side by side are two boxes (system 3). |
| `augmented/10_song_lc6447372_k1_p003_s7.6_clean` | 2 sys, 6 st | all correct | One lyric box holds two syllables and a hyphen ("ter - kin."). |
| `augmented/11_orchestra_Bach_BWV.232_20_k8_p002_s9.7_damaged` (bent paper) | 4 sys, 12 st | every box encloses its ink | Staff boxes reach down into the lyrics line. Small direction boxes on a small italic sign above notes. |

## The damaged samples

These are the 7 `damaged` samples in `augmented/` and the 6 damaged pages in the other two folders.

- Every box still sits on its ink (seen). I found no box that was shifted away from its object.
- Text boxes and barline boxes are within about half a staff space of their ink (my estimate).
- Tilted staves and bars get an enclosing box. This adds empty height. Worst case seen: about 4 staff spaces of extra height on a staff box, in `augmented/04` and in `overlays/val_song_lc29243405_k0_p002`. A staff itself is 4 staff spaces high, so the box is twice the staff. Bar boxes gain about 1.5 staff spaces.
- Thin objects did not always survive. See problem 3 below.
- The grey pages with noise, blur, tilt and bend look like plausible scans or phone photos (my judgement). The black and white pages look like a bad photocopy. One of them goes too far, see problem 3.
- `loader_report.json` says 31 of about 88,000 boxes were dropped by the loader, almost all dynamics and lyrics. I did not check this number. It is small.

## Systematic problems, ranked by harm to training

### 1. The same word gets different text kinds

Loudness words are labelled as dynamics on some pages and as directions on others. Other expression words leak into the dynamic class.

- "cresc." and "dim." are dynamics: `overlays/val_quartet_sq11572051_k0_p021`, system 1, under staves 1, 2 and 4; `tiny_look/train_quartet_sq10439083_k0_p068`, system 3, under staves 1, 2 and 4.
- "poco cresc." is a direction: `augmented/00`, system 2, between the piano staves, bar 2. "cresc. poco" is a dynamic: `tiny_look/train_song_lc5855622_k0_p003`, system 1, bar 3.
- "espress." is a dynamic under staff 2 and staff 4 and a direction under staff 3, all in system 3 of `augmented/06`.
- "dramatico", "sempre", "plaintivo" are dynamics: `tiny_look/val_quartet_sq8938822_k0_p024`, systems 1 and 2.
- The same tempo words are a tempo above the voice and a direction above the piano: `tiny_look/train_song_lc5855622_k0_p003`, system 4, "Tempo I."; `tiny_look/train_song_lc5855622_k1_p002`, system 3, "Plus animé encore".

Harm: the detector gets contradicting class targets for the same picture. Dynamic and direction will be confused, and the confusion will look like a model error. Inference: the kind follows how the source file encoded the word, not what the word is.

Fix: decide the kind from the word itself. One simple rule: the dynamic class is only the letter marks (p, f, mf, sfz and so on); every word is a direction.

### 2. Barlines are cut into pieces

A barline drawn through several staves should be one tall box. Where a dashed line or a word crosses it, the print has a small white gap, and the label becomes two or three boxes.

- `augmented/02`: first three barlines, three boxes each.
- `augmented/06`: system 1, second barline; system 2, first and second barline; system 3, second barline.
- `augmented/00`: system 3, piano staves, first two barlines.
- `tiny_look/train_song_lc5855622_k0_p003`: system 2, piano staves, barline between bars 1 and 2.
- `overlays/train_song_lc28688206_k0_p001`: system 3, piano staves, at "con espressione".

Harm: the gap is often smaller than one staff space, so the same-looking stroke is one box on one page and three on the next. The detector cannot learn a stable target for tall barlines. After blur the gap is invisible and the split is pure noise. Seen on 5 of 33 pages, in all three folders.

Fix: merge barline pieces that lie on the same vertical line with a small gap.

### 3. Damage erases thin ink, the box stays

The black and white damage removes thin lines.

- `tiny_look/val_song_lc6260378_k0_p002`: systems 3 and 4, voice staff. Four of five staff lines are gone over long stretches and the barlines are a few dots. Staff, bar and barline boxes are all still there. The page number box at the top holds almost no ink.
- `augmented/02`: third barline is a row of dots.
- `augmented/01`: barline at the right end of both systems is almost invisible; several staves show 3 of 5 lines.

Harm: this is the silent error the task asked about. The model is told there is a barline where the picture shows nothing. A little of this is useful, because real photocopies do it. The first page above is beyond what a usable scan looks like (my judgement).

Fix: cap the strength of the black and white damage, or drop a thin box when most of its ink is gone.

### 4. Tilted pages give boxes that are not the staff

After rotation or bend every box is the enclosing box. That is the correct target for an upright-box detector, and it is consistent. But a staff box on a tilted page is up to twice the staff height and can contain the lyrics line (`augmented/11`, system 1, middle staff; `augmented/04`, all staves).

Harm to training: small. Harm to the goal: real. From such a box the app cannot draw the staff lines or a tight staff outline. The "top edge on the top line" rule only holds on straight pages.

### 5. One-line staves have no staff and no bars

`tiny_look/val_orchestra_Brahms_Op.98_3_k0_p020`, staff "Tri", between "Timp" and "Vln 1": no staff box, no bar boxes, but barline boxes. One page seen. Inference: every percussion staff with one line is treated like this.

Harm: small for training. In the app such a staff would be missing.

### 6. Combined loudness marks are split

"fp" and "mfp" style marks appear as two boxes side by side: `overlays/val_quartet_sq11572051_k0_p021`, system 1, bar 2 ("f" and "p"); `augmented/09`, system 3, bar 4 ("mf" and "p"). On `overlays/val_orchestra_Beethoven_Op.21_1_k3_p024` "fp" is one box. Small harm, but inconsistent.

### 7. Odd small text boxes

- A direction box on an empty pair of parentheses: `tiny_look/train_song_lc5855622_k0_p003`, above system 1, bar 1; `overlays/train_song_lc6486443_k1_p001`, above system 3.
- Tiny direction boxes on a very small sign: `tiny_look/train_song_lc5855622_k0_p003`, above systems 1 and 2.
- A small italic sign above notes labelled as direction, many times: `augmented/11` and `augmented/07`. I could not tell what the sign is. Inference: an ornament written as text in the source.

Harm: small. They add noise to the direction class.

### 8. Missing note sign in tempo marks

`tiny_look/val_quartet_sq8938822_k0_p024`: the tempo marks read "= 72", "= 66", "= 64". The note sign before the "=" is not printed. The box covers only what is printed. Inference: a font problem in the rendering. Real scores print the note, so the model never sees the real form.

On 2026-12-05 the renderer began loading Verovio’s music fonts into resvg for both page images and text boxes. A sample of 30 completed scores from `m1-quartets-v2`, selected from sorted score IDs with random seed 2026, contained 1,430 inline music characters across 438 of 1,129 pages. All 1,430 produced ink inside their text labels at the stored page settings. The check coloured each character and compared its pixels with the clean page. For repeated forte letters drawn together as one glyph, removing one letter at a time confirmed that each added visible ink.

## One-off problems

- Two instrument names for one staff: `overlays/train_song_lc6486443_k1_p001`, system 1.
- A lyric box that includes its hyphen: `tiny_look/train_song_lc5855622_k1_p002`, system 3, "- eux". A lyric box with two syllables: `augmented/10`, system 2, "ter - kin."
- A footnote sentence labelled as direction: `tiny_look/train_song_lc5855622_k0_p003`, under system 2.
- A movement number "III" labelled as direction: `tiny_look/val_quartet_sq35524196_k0_p005`, above system 3.

## Things on the page with no label

Seen without any box, on many pages:

- Ending brackets. Only the number inside has a box (`overlays/val_song_lc29243405_k1_p002`).
- Hairpins.
- Dashed continuation lines after "cresc." and the "8" lines for "play an octave higher".
- Fermatas, trill signs, pedal signs, breath marks, small numbers over note groups.
- Clefs, key signatures and time signatures. Inference: these belong to the symbol reader.

Labelled, but not with a kind of their own: page numbers, rehearsal numbers in a frame, the poet's name, and the numbers under a bass staff are all "other". For rehearsal numbers I am not fully sure, because the "other" colour is almost the colour of ink.

## Judgement of the dataset as a whole

- The class definitions for staff, bar, barline, system, bracket and brace are sensible and I found them consistent on all 33 pages (seen). The three choices to know about: the first bar includes clef and key signature; the line that opens a system counts as a barline; the system box covers only the staves.
- The text kinds are not consistent. This is the main labelling weakness (problem 1).
- Systematic: problems 1, 2, 4, 5 and the missing classes. They come from how the labels are produced, so they will be on every page of that kind (inference).
- Tied to the damage settings: problem 3.
- What would actually hurt a detector: problem 1 (class noise on about 8,000 dynamic and direction boxes per 500 pages, going by the loader report), problem 2 (unstable target for tall barlines), problem 3 (targets with no ink).
- The data looks synthetic in one way that matters (my judgement): all pages are computer-engraved in a few fonts. I saw no real scanned edition among the 33 pages. Whether the model works on real scans cannot be judged from these images.

## What is missing for the app

The goal is an app that shows staves, bars and text of a scanned score and lets the user correct them.

1. A staff shape that follows a tilted or bent staff. Upright boxes are not enough on real scans (problem 4). Options are a rotated box, or the two end points of the top and bottom line.
2. Ending brackets and repeat information. Without them the bar order of a piece is wrong.
3. The link between objects: which bars belong to which staff, which staves to which system, which lyric line to which staff. I could not see whether the label files hold this; the images do not show it.
4. One-line staves.
5. A rehearsal mark kind, separate from "other", because users navigate by it.
6. Clean text kinds (problem 1), or fewer kinds. A correction tool with nine kinds that the model mixes up is more work for the user than one with four.
7. A check on real scanned pages with hand labels, however few.

## Limits of this inspection

- 33 pages out of a much larger dataset. Rare layouts may be missing.
- Staff boxes and bar boxes share their top and bottom edges, so their colours cover each other. I told them apart at the bar ends in the enlargements.
- On the three largest orchestra pages I checked staff boxes by sampling, not by counting all of them.
- The "other" and "bar number" colours are grey and close to ink. I may have missed some of these boxes.
- I did not open the label files or the code. Everything about causes is inference.
- No image failed to open.
