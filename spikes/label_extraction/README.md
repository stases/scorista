# Label-extraction spike (Verovio -> pixel boxes + staff positions)

Feasibility prototype for the synthetic OMR training-data generator. Findings
are in [`research/13-spike-label-extraction.md`](../../research/13-spike-label-extraction.md).

What it does, per score x music font x page:

1. Lays the score out with Verovio (A4, `scale=100`) and rasterises the SVG with
   resvg at 2480 px width (300 dpi A4).
2. Walks the SVG and computes an exact geometric ink box for every drawn symbol
   (`svglabels.py`): glyph outline bboxes for `<use>` glyph references, stroke-aware
   geometry for paths/polygons/ellipses. Each `<text>` is rasterised alone in a small
   crop and its ink box measured (Verovio's own text boxes are wrong or missing).
   Measure, staff (lines) and system boxes come from the staff-line geometry. The
   report also counts drawn primitives that no label owns (should be 0).
3. Computes every notehead's staff position twice (`staffpos.py`): from the rendered
   notehead centre against its staff's rendered lines, and from written pitch + active
   clef in the MEI that Verovio exports (same ids as the SVG). Reports all disagreements.
4. Re-rasterises a sample of labels in isolation (everything else hidden, crop only)
   and compares the predicted box with the tight box of the inked pixels (`pixelcheck.py`).
5. Writes overlays, measure crops, per-page label JSON and `report.txt`.

## Run

One command (creates a venv, fetches the scores, runs the spike and the benchmark;
WORK_DIR must be outside the repo):

```sh
./run_all.sh /tmp/label-spike
```

Or step by step:

```sh
VENV=/path/to/venv            # keep it outside the repo
python3 -m venv $VENV && $VENV/bin/pip install -r requirements.txt
DATA=/path/to/scores          # outside the repo
./fetch_scores.sh $DATA       # 5 small files from verovio.org + 2 from the music21 corpus
$VENV/bin/python run_spike.py --out /tmp/spike-out scores/stress.mei $DATA/*.xml $DATA/*.mei $DATA/*.krn
$VENV/bin/python bench.py scores/stress.mei $DATA/*        # throughput only
```

Options: `--fonts Leipzig,Bravura,Leland` (any Verovio font: also Petaluma, Gootville),
`--max-pages 3`, `--pixel-per-class 40`.

## Files

| file | purpose |
|---|---|
| `svglabels.py` | SVG walk -> `Label` boxes, staff instances, measure/system boxes |
| `staffpos.py` | geometric and pitch+clef staff positions |
| `pixelcheck.py` | rasterisation and isolated-ink box check |
| `overlay.py` | draws boxes and position numbers |
| `run_spike.py` | the whole pipeline + report |
| `bench.py` | pages/second |
| `run_all.sh`, `fetch_scores.sh` | one-command runner, test-score download |
| `scores/stress.mei` | hand-written stress test: clef change, tenor clef, G8vb clef, 8va, cross-staff beam, grace note, key/meter change |
| `evidence/` | overlays and a measure-crop sheet from one run |

Label JSON per page: `labels[]` with `cls`, `id` (Verovio/MEI id), `box` (px, x0 y0 x1 y1),
`vrv_box`, `glyph` (SMuFL code point), `measure`, `staff`, `system`, and for noteheads
`staff_position` (0 = bottom line, even = line, odd = space, negative = below, >8 = above)
and `staff_position_symbolic`; plus `staves` (5 line y-coordinates per staff per measure),
`measures` (`box` = staff-line extent, `ink` = all drawn content) and `systems`.

Overlay colours: red noteheads with position number (red thick box + `geo/sym` = mismatch),
blue stems, dark blue beams, orange accidentals, purple clefs, light-blue measure boxes,
yellow system boxes, grey "other" classes.
