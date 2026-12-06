# From the page to MusicXML: first end-to-end numbers

Measured on 2026-12-05 on the branch `m2/integration` (main with assembly, score, service, editor and evaluation merged), with the layout model `layout-pages-v1-inked-yolo26s` and the second symbol reader copied during its training (`reader-v2-a`, about epoch 13 of 40, `weights/reader-v2/service/reader-v2-a-last-integration.pt`). Every number compares MusicXML with MusicXML through `scorista.eval.compare_musicxml` (docs/eval.md): a note is found when the other side has a note of the same sounding pitch, onset, duration and grace flag; a part-bar is exact when all its events and signs match. What that comparison ignores is listed in docs/eval.md (among others slurs, dynamics, directions, beams, stems, layout, repeats and endings).

## Rendered validation scores (clean engravings)

All 18 render_validation scores of `m1-quartets-v2` (595 pages), each score as one document against its source MusicXML (`scorista.eval.round_trip`, mode `predicted-to-musicxml`). The predicted run folders are written by `scripts/pipeline_check/predict_rendered.py` (`jobs/predict_rendered.sbatch`).

| Input to assembly | Notes F1 (precision, recall) | Part-bars exact |
|---|---|---|
| True layout, predicted marks | 0.964 (0.964, 0.963) | 44,358 of 47,196 (94.0%) |
| Predicted layout and marks (the whole pipeline) | 0.955 (0.958, 0.951) | 44,004 of 47,196 (93.2%) |

Largest differences with the true layout: pitch 2,081, missing notes 1,998, articulations 1,844, extra notes 1,732, durations 1,061, onsets 1,013, ties 667. With the whole pipeline: missing notes 3,899, pitch 2,308, extra notes 1,896, articulations 1,866, durations 1,013, onsets 934, ties 713; no stage failed on any score. These pages are clean renders of the kind the reader was trained on (other scores); they say what the pipeline does when the image is easy.

## Real scans (the two validation works)

The 70 pages of Haydn Op. 76 No. 2 (IMSLP28078, 26 pages) and Dvořák Op. 51 (IMSLP407265, 44 pages), through `realguard` only. Each page alone goes through the whole pipeline (layout model, line fit, barlines, reader, assembly, checks, stitcher, writer) and is compared with that page's LEGATO MusicXML (`scripts/pipeline_check/real_to_musicxml.py`, `jobs/real_to_musicxml.sbatch`).

| | Pages | Notes F1 (precision, recall) | Part-bars exact |
|---|---|---|---|
| Both works | 70 | 0.779 (0.789, 0.770) | 3,996 of 6,336 (63.1%) |
| Haydn | 26 | 0.716 | 1,410 of 2,316 (60.9%) |
| Dvořák | 44 | 0.812 | 2,586 of 4,020 (64.3%) |

Median page F1 0.81. Best pages: Dvořák p034 (0.991), Dvořák p018 (0.966), Haydn p021 (0.959), Dvořák p032 (0.947), Haydn p017 (0.935). Worst: Haydn p006 and p012 (0: the MusicXML writer stopped on a duration of 1/256 it cannot write, so the page counts as empty), Haydn p013 (0.396), p015 (0.506), p022 (0.573). Differences by kind: onset 1,880, missing notes 1,407, extra notes 1,399, duration 1,127, articulation 808, pitch 644, tie 507, time 260.

How a page is read on its own: a page begins in the middle of the piece. Clef and key are printed at the start of every system and are read from there. The time signature is printed only where it begins or changes, so most pages have no printed meter; the stitcher then writes the meter it infers, and the page's MusicXML states none, which the comparison counts as `time` differences (260 of them). Parts are paired in order: the four staves of each system, top to bottom, are the four parts on both sides. Bars are matched by the comparison's own alignment, not by number.

What this does not measure: slurs, dynamics, hairpins, text and directions, beams as drawn, repeats and endings (all ignored by the comparison); pages with hidden staves (none here); the sealed test works (never opened). The reader is a training checkpoint; its final weights will change the numbers.

A change found while measuring: on scans the reader's notehead boxes are wider than the heads, so the stems at their edges were not attached and notes lost their beams and flags. Narrowing each notehead box to the columns its ink fills (`scorista.pipeline.marks.head_columns`) raised the real-page notes F1 from 0.212 to 0.779 and the exact part-bars from 1,635 to 3,996.
