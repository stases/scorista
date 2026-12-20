# Stage file formats

This file specifies the files that pipeline stages write and read: what a page is, what the layout model, the cell cutter, the symbol reader, the text reader, the assembler and the stitcher produce, and what only the evaluator may see. Its code form is `src/scorista/formats/`: one field table per file kind and the class families (`schema.py`), the shared geometry rules (`geometry.py`) and the reader, writer and validators (`validate.py`). The worked example is `tests/data/fixtures/trio`, built by `tests/formats/build_fixture.py` from `tests/data/fixture_trio.mei`.

The formats follow the owner's decisions of 2026-12-04 in `docs/decisions.md`: inference-visible fields only in the symbols file, beams and stems per stroke, a layout file that maps rows to parts and cells to bars, one end-to-end example, and full provenance per rendered page. Where this file and `PLAN.md` differ, this file holds for the file formats and `docs/decisions.md` holds above both.

Events (section 10) acquired additional fields in milestone M2. Section 11 covers both score versions, including tremolos and fermatas in version 2. Section 12 records the original gaps. Section 19 covers correction history versions.

## 1. Terms

| Term | Meaning |
|---|---|
| Page | One image of sheet music, PNG, and the stage files that describe it. |
| System | All staves that are played together, read left to right. |
| Staff | Five horizontal lines. Staves with another number of lines are not represented in version 1. |
| Staff space | The distance between two neighbouring lines of a staff, in pixels. |
| Part | One instrument of the score. A part keeps one id on every system and every page. |
| Barline | A vertical line that separates bars. In this format a barline is one object per system column, shared by the staves it separates. |
| Cell | One staff in one bar: the stretch of one staff between two neighbouring bar borders. The unit the reader answers for. |
| Mark | One drawn thing a detector can find: one glyph (a notehead, a sharp, a digit of a time signature), one stroke (a stem, one beam line, a ledger line) or one curve. Marks live in symbols.json. |
| Glyph | One character of the music font, identified by its SMuFL code point. |
| Text block | One line of text on the page, with a box and a role. |
| Event | A note, chord or rest with an onset and a duration, as the assembler produces it. |
| Cut | A rectangle of the page, resampled, that a reader model sees as its input. |
| Ground truth | Files written from the score by the generator (or corrected by a person): `kind` is `"ground-truth"`. |
| Prediction | Files written by a model or a rule: `kind` is `"prediction"`. |

## 2. Conventions

Coordinates are pixels of the page image, continuous, origin at the top left corner, x to the right, y downwards. The pixel in column c and row r covers [c, c+1) × [r, r+1). A point is `[x, y]`. A box is `[x0, y0, x1, y1]` with x0 ≤ x1 and y0 ≤ y1. Every length is in pixels; to express it in staff spaces, divide by the `staff_space` of the staff that owns the object (layout.json).

Staff position is an integer: 0 on the middle line, +1 for each step from a line to the next space or from a space to the next line upwards, continuing through ledger lines without a limit. The bottom line is −4, the top line +4, the first ledger line above +6, the first below −6. Ground truth never clamps it. Even values are on a line, odd values in a space.

Every file is UTF-8 JSON with exactly the keys listed for it, in the listed order; a missing, extra or reordered key makes it invalid, and so do duplicate keys, `NaN` and `Infinity`. A file is therefore written in one canonical form: `formats.dumps` of an object whose keys are in the listed order (one-space indent, a final newline), and `dumps(load(file))` gives a valid file back byte for byte. Coordinates, widths, offsets and staff spaces have at most two decimals (writers round to 0.01 px); checks that recompute a derived number allow 0.011 px. The entries of a cut's `to_page` matrix and a render's `zoom` keep full precision.

"Number" is a JSON number, integer or not, never `true` or `false`; "integer" is a JSON integer. "Fraction" is an exact non-negative rational written as a string in lowest terms: `"0"`, `"3"`, `"3/8"`, never `"6/16"` or `"0.375"`. Durations and onsets are fractions of a whole note.

An id is a string of 1 to 64 characters from `A-Z a-z 0-9 _ . -`, starting with a letter or digit. Ids are opaque: a reader must not parse them. Every id is unique within its page folder, across all files of that folder (layout objects, marks, events, notes, cuts). The generator writes prefixed counters for layout objects, events and cuts (`st3`, `b7`, `c12`, `e9`, `n14`, `x2`) and random ids for marks (`m6c9b9048`), so that a mark's id does not even carry its rank in the canonical order. A mark id never equals a score source id.

Every file begins with `format` (its kind, for example `"scorista-symbols"`) and an integer `version`. Page stages, the project index and the original edit log use version 1. The development reader also accepts version 2 for the stitched score (section 11) and correction history (section 19). The writer requests the oldest version that can express the data. A reader refuses an unknown format or unsupported version. These numbers are independent of the app release.

### Who made what

Every stage file except page.json carries this header after `format` and `version`:

| Field | Type | Meaning |
|---|---|---|
| `page` | string | The page's id (page.json `id`). score.json has `score`, the score's id, in this place instead. |
| `kind` | `"ground-truth"` or `"prediction"` | Where the content comes from. truth.json is always ground truth. |
| `producer` | object | Who wrote the file: `kind` (one of `"generator"`, `"model"`, `"rule"`, `"person"`), `name` (for example `"scorista.generator"` or a model's name) and `version` (a version string, a checkpoint name or a git commit). |
| `edited_by` | list of objects | Every agent that changed the file after the producer, in order, each once: `kind` (as above) and `name`. Empty for an untouched file. |

Objects that a model proposes and a person may change carry two more fields: systems, staves, barlines, groups and text blocks in layout.json, marks in symbols.json, and blocks in text.json.

| Field | Type | Meaning |
|---|---|---|
| `by` | `"generator"`, `"model"`, `"rule"` or `"person"` | Who last made or changed this object. |
| `score` | number from 0 to 1, or null | The model's confidence. Required when `by` is `"model"`, null when `by` is `"generator"` or `"person"`, optional for `"rule"`. |

In predictions of the pipeline (`scorista.pipeline`, docs/editor/service.md) `by` is the origin the editor shows: `"model"` for what the models proposed, with the model's score (a staff: its staff box's score; a barline: the best score of the layout boxes that proposed it; a mark: the reader's score), `"rule"` with a null score for objects found on the pixels alone (a system's start line, the system of a staff that lies in no system box), and `"person"` for what the user added or changed in the editor. No other field records the origin.

Rules that tie these together: in a ground-truth file `producer.kind` and every `by` are `"generator"` or `"person"`; a ground-truth cells.json may also be produced by a `"rule"` (a cutter applied to a ground-truth layout). No editor appears twice in `edited_by`. For every kind of agent that last changed an object while not being the producer, `edited_by` names an editor of that kind. A person who corrects a prediction in the app sets `by` to `"person"` and `score` to null on each object they change or add, and appends themselves to `edited_by` once; deleting objects also appends them. So an edited file is always distinguishable from an untouched one, and every object says who last changed it. Version 1 keeps only the latest state: a model's original confidence of a corrected object, and objects a person deleted, survive only if the untouched file is kept next to the edited one.

## 3. Folders

One folder per score, with one subfolder per page:

```
<score>/
  score.json                      score model (section 11)
  pages/
    0001/
      page.png  page.json         the page image and its provenance (section 4)
      layout.json                 systems, staves, barlines, groups, cells, text blocks (section 5)
      cells.json                  cuts for the reader (section 6)
      symbols.json                marks (section 7)
      text.json                   strings of the text blocks (section 8)
      truth.json                  evaluator only (section 9)
      events.json                 events per cell (section 10)
    0002/ ...
```

The file names are fixed. Page folders are named by the page's number in the score, zero-padded to four digits, and that number equals page.json `page_number` when it is set.

Why per score with page subfolders: part ids, the running bar index and the score model belong to the whole score, and a page folder must still be complete on its own, because a cut, a training sample or a viewer bundle takes single pages. The page folder therefore holds everything one page needs, with references that resolve inside it, and the score folder adds only what spans pages. A score folder may hold only some of the score's pages (a bundle); checks across pages apply only to neighbouring pages that are both present.

A page folder must have page.json and page.png; the stage files are present once the stage that writes them has run. A file needs the files it refers to: cells.json, symbols.json, text.json and events.json need layout.json; truth.json needs layout.json, symbols.json and events.json.

Predictions live in a separate run folder with the same structure, one per run, never next to the ground truth. A run's page folder holds a copy (or hard link) of page.png and page.json, the layout it used (ground truth or predicted, as its `kind` says) and its own outputs. It never holds truth.json: a page folder with truth.json and any prediction file is invalid. The evaluator compares a run folder with the ground-truth folder of the same score.

### Which stage may read which file

| Stage | May read |
|---|---|
| layout model | page.png, page.json |
| cell cutter | page.png, page.json, layout.json, symbols.json (training: the labels to cut along) |
| reader | page.png, page.json, layout.json, cells.json, symbols.json (training targets) |
| text reader | page.png, page.json, layout.json |
| assembler | page.json, layout.json, symbols.json |
| stitcher | page.json, layout.json, symbols.json, text.json, events.json |
| checks | page.json, layout.json, symbols.json, text.json, events.json, score.json |
| exporter | score.json, text.json |
| viewer | everything but truth.json; truth.json only in its ground-truth mode (stage `viewer_ground_truth`) |
| evaluator | everything, including truth.json and the source score |

Pipeline stages read only `id`, `width` and `height` of page.json; `source`, `score`, `split` and `render` are for data tools and the evaluator. `formats.load_stage_inputs(folder, stage)` returns exactly the files a stage may read and never opens the others; stages load their inputs through it.

truth.json is evaluator knowledge. Besides the evaluator, two evaluator-side tools read it: the data tools that slice results and steer sampling by cell attributes (`docs/ideas/README.md`), and the viewer when it shows ground truth to the owner. Neither feeds anything back into a pipeline stage's input.

A ground-truth stage file may replace the prediction of the same stage when a later stage is tested on perfect input (the accuracy ladder in `PLAN.md` section 7). A stage never reads the ground truth of its own output, and no pipeline stage reads truth.json. Milestone M2's round trip must give the same result after the mark ids are relabelled and the marks shuffled (`formats.relabel_marks`); `tests/formats/test_reconstruct.py` already holds a reference reconstruction to this standard.

## 4. page.json

| Field | Type | Unit or values | Meaning |
|---|---|---|---|
| `format`, `version` | | `"scorista-page"`, 1 | |
| `id` | string | | Page id, unique in the data set. The generator writes `<score id>/<page number, 4 digits>`, or `<score id>/<variant>/<page number, 4 digits>` when it renders a score more than once (layout samples, clean and damaged copies). |
| `width`, `height` | integer ≥ 1 | px | Size of page.png. |
| `source` | string | `"render"` or `"scan"` | |
| `score` | object or null | | The source score: `id` (the score's id, as in the split file), `file` (its file name) and `sha256` (64 lowercase hex digits of the file's bytes). Required for a render; null for a scan without a score. The score file identified this way is the namespace of every `source` in truth.json. |
| `page_number` | integer ≥ 1 or null | | The page's number in the score as laid out. |
| `split` | string or null | | `"render_train"`, `"render_validation"`, `"real_validation"` or `"real_test_sealed"`, as in `splits/README.md`. Null only for files outside the split, such as test fixtures; a training or evaluation tool refuses a page whose split is null. |
| `render` | object or null | | How the page was made; set exactly when `source` is `"render"`. |

page.png is a complete, decodable, non-interlaced PNG of the given size: 8-bit greyscale for renders (paper 255, ink 0), 8-bit greyscale or RGB for scans.

The `render` object records every setting that produced the page, so that every cell on it can be traced and regenerated (decision 5). A cell's provenance is its page's.

| Field | Type | Meaning |
|---|---|---|
| `generator` | object | `name` and `version` of the generator (the scorista package version). |
| `renderer` | object | `name` and `version` of the engraver, for example `"verovio"`, `"6.4.1-fbe8f46"`. |
| `rasteriser` | object | `name` and `version` of the rasteriser, for example `"resvg_py"`, `"0.5.0"`. |
| `music_font` | string | The music font. |
| `text_font` | string | The font that drew the text. |
| `options` | object | Every option passed to the renderer, with its value, including page width and height, scale, spacing and break settings. |
| `zoom` | number > 0 | Page pixels per renderer unit. |
| `grey_levels` | integer 2 to 256 | Grey levels kept in page.png. |
| `seed` | integer | The random seed of every choice the generator made for this page. |
| `damage` | object or null | The settings of the scan-damage step; null for clean renders. Its fields are defined by the damage task. |

## 5. layout.json

The page's grid: systems top to bottom; in each, its staves, barlines and group marks; the cells derived from them; and the page's text blocks.

| Field | Type | Meaning |
|---|---|---|
| header | | `format` `"scorista-layout"`, `version`, `page`, `kind`, `producer`, `edited_by` |
| `systems` | list of systems | Top to bottom. |
| `cells` | list of cells | All cells of the page, by staff (top to bottom, system by system), then left to right. |
| `text_blocks` | list of text blocks | Sorted by box: top edge, then left edge, then bottom, then right. |
| `flags` | list of strings, at least 1, optional | What the page reader doubts about the page outside any system: staff boxes or five-line stretches it could not read where no system stands, a page too large for its tiles. Absent when nothing is doubtful. The checks raise each as a `layout` flag without a cell. |

"Above" for staves and systems is judged where both have lines: the bottom line of the upper staff lies above the top line of the lower one at the middle of their common x range (at their first samples when they share none).

### System

| Field | Type | Predicted or derived | Meaning |
|---|---|---|---|
| `id` | id | | |
| `staves` | list of staves, at least 1 | predicted | The visible staves, top to bottom. |
| `barlines` | list of barlines | predicted | Left to right on every staff they share. |
| `groups` | list of groups | predicted | Braces and brackets at the system's left edge. |
| `by`, `score` | | | See section 2. |
| `flags` | list of strings, at least 1 | optional | What the page reader doubts about this system: which staves form it, staves found without a staff box or boxes it could not read, barlines seen on some staves only, staves with different numbers of bars, a short stretch before a repeat sign read as a bar. Absent when nothing is doubtful. |
| `left_line` | `{staves, above, below}`, booleans | optional, predicted | The line at the system's left edge, as the page reader found it: `staves` a line joins every pair of neighbouring staves (false for one staff); `above`, `below` a vertical line at the left edge runs on more than a staff space beyond the top or bottom staff (a staff or system there belongs with it). Written by `scorista.pipeline`; absent in ground truth. |

A system that hides resting parts simply lists fewer staves; each staff's `part` says which parts are shown. A system that shows three of four parts has three staves; its barlines cross and ink only those.

What a predicted layout guarantees about its systems (`scorista.pipeline.layout.form_systems`, added with the orchestral check of 2026-12-06, docs/layout/orchestra.md). Every staff the page reader keeps is in exactly one system, also when the layout model's system box misses it. A five-line staff the model gave no staff box is searched from its lines and kept with `by` `"rule"`; it and a staff box in which no five-line staff is found (a one-line percussion staff, which version 1 cannot hold) are named in the `flags` of their system, so that no staff is lost without a word. Two neighbouring staves are in one system when one of the model's system boxes holds both, or when a line at their common left edge (the system's start line, or a bracket beside it) or a bracket or brace box joins them; a box that holds staves which no line joins and whose barlines do not stand at the same x is split. Two staves that no line joins, one of them in no system box, are one system only when their barlines align (at least 60% of them within half a staff space); staves in two different boxes that no line joins are two systems. Inside one box, two staves that no line joins, while the line joins the staff above them to the upper one and the lower one to the staff below (it stops and starts again), are two systems when the slanted divider strokes stand between them, their barlines do not align, or their gap is wider than every gap the line joins on the page; when none of these tells, they stay one system with an `unresolved` flag. A song's voice, which the line may not join to the piano below it, is no such case. The scaled-down whole page and the tiles of a tall page (`scorista.pipeline.read.tiled_boxes`) never lose a staff box between them: the tiles' pieces of one staff are joined, take the whole page's extent, and a whole-page staff box no tile saw is kept. A system is `by` `"model"`, with its box's score, when one system box holds exactly its staves and nothing above contradicts it; otherwise it is `by` `"rule"` with `score` null, and every contradiction or missing box is written into its `flags` (the checks then raise a `layout` flag on the first cell of its top staff, docs/assembly.md). All staves of a system share its barlines: every barline crosses every staff whose lines reach its x, whether or not it is inked through between them (orchestral barlines are often drawn only within each bracketed group), so the cells of one system have the same bar borders on every staff: a staff fitted short of the system's right end is fitted again up to it, and a system whose staves still end with different numbers of cells is flagged. A barline the model boxes and strokes confirm on some staves, but too few for the vote, is named in the flags. Groups (`bracket`, `brace`) are those the model finds, each on the consecutive staves it spans; a brace usually marks the staves of one instrument (a piano's two staves), which the score step maps to one part.

### Staff

| Field | Type | Unit | Predicted or derived | Meaning |
|---|---|---|---|---|
| `id` | id | | | |
| `part` | id or null | | predicted in M4, by the stitcher | The persistent part id, the same on every system and page; it names a part of score.json. Null in a prediction that has not assigned rows to parts. Two staves of one system never share a part. A part on two staves (piano, harp) is two staff parts here; the stitcher joins a braced pair into one score part of two staves (section 11). |
| `lines` | 5 polylines | px | predicted | The centre lines of the five staff lines, top to bottom. Each polyline is a list of at least two points; all five are sampled at the same x positions, strictly increasing; at every sample the y values increase from the first line to the fifth. Between samples a line is straight; beyond the ends it continues along the end segments. Skew and curvature are expressed by the samples. The first and last sample are where the lines start and end. |
| `staff_space` | number > 0 | px | derived | Mean over the samples of (y of line 5 − y of line 1) / 4. |
| `by`, `score` | | | | |

The generator samples at the start of each bar's staff lines and at the end of the last; its lines are straight. The instrument name printed at a staff is the text block with role `instrument_name` whose owner is that staff.

### Barline

One object per column of a system: the border between two bars, shared by every staff it separates.

| Field | Type | Unit | Predicted or derived | Meaning |
|---|---|---|---|---|
| `id` | id | | | |
| `kind` | string | | predicted | `"start"` (the line that joins the staves at the system's left edge), `"single"`, `"double"`, `"final"`, `"repeat_start"`, `"repeat_end"`, `"repeat_both"`, `"dashed"`, `"dotted"`, `"invisible"` (a bar border without ink). |
| `crossings` | list of `{staff, x}`, at least 1 | px | predicted | The staves this barline separates logically, top to bottom, each once, with the x of the border on that staff, measured on its middle line. |
| `ink` | list of `[y0, y1]` | px | predicted | The vertical extents of the barline's printed pieces, top to bottom, disjoint. A dashed or dotted barline counts as one piece per staff. Empty exactly when `kind` is `"invisible"`. |
| `width` | number ≥ 0 | px | predicted | Horizontal extent of the barline's ink, all its lines and dots together; `x` is the centre of that extent. Positive exactly when the barline is printed. |
| `by`, `score` | | | | |

`crossings` and `ink` are separate on purpose. The crossings say which staves the barline divides into bars; the ink says what is printed and therefore which staves it visibly connects. Verovio draws a quartet barline staff by staff: one barline with four crossings and four ink intervals, one per staff. Real editions draw it through the bracket group: the same four crossings and one ink interval from the top line of the first staff to the bottom line of the last. A barline that joins only two of four staves has one interval over the joined pair and one per other staff. Every crossed staff is covered from its top to its bottom line by one ink interval, and every ink interval lies on or between the crossed staves (within one staff space above the first and below the last).

The path of a barline on the page is the polyline through its crossing points (each at its staff's middle line), straight between them and vertical above the first and below the last. Within one staff the border is taken as vertical at the crossing x; on a page skewed by 1°, the true barline departs from that by at most half a staff height × tan 1°, about 0.7 px on the real test pages. A version that needs more adds per-staff top and bottom points.

The bar border is the printed barline. A cell ends at its right barline's x, wherever the renderer extends the staff lines. A courtesy clef, key or time signature printed after the last barline of a system lies in the staff's trailing region (see Cell below).

### Group

| Field | Type | Meaning |
|---|---|---|
| `id` | id | |
| `kind` | string | `"brace"`, `"bracket"`, `"square"` (a square bracket), `"line"`. |
| `staves` | list of staff ids, at least 1 | The staves it spans: consecutive staves of the same system, top to bottom. |
| `box` | box, px | The extent of its ink. |
| `by`, `score` | | |

### Cell

A cell is derived from a staff and the barlines that cross it; its bar reference comes from the score (ground truth) or the stitcher (prediction).

| Field | Type | Meaning |
|---|---|---|
| `id` | id | |
| `staff` | staff id | The staff. |
| `left` | barline id or null | The barline at its left border; null when the border is the start of the staff's lines (a system without a start line). |
| `right` | barline id or null | The barline at its right border; null only for a last cell that ends at the end of the staff's lines without a barline: a bar that continues on the next system, or an unbarred end. |
| `bar` | object | `number`: the bar number as printed or encoded, a string (bar numbers can be irregular), or null when the bar has none; `index`: the bar's running index in the score, counted from 0, or null in a prediction that does not know it; `count`: how many bars the cell stands for, 1 except for a multi-bar rest. |

The cells of a staff tile it, left to right. The first cell's left border is the system's `"start"` barline if it crosses the staff, else null; each cell's left border is the previous cell's right; the right borders are, in order, every other barline that crosses the staff. One exception: a `"repeat_start"` barline printed after a stretch of clef, key or time signature (after a system's start line, or after a barline followed by a key change) opens the next cell; it is that cell's left border and no cell's right, and the stretch before it belongs to no cell, like a leading region. Along a staff, each cell's index is the previous index plus the previous count. A shared border is one musical boundary: cells that end at the same barline end after the same bar (equal index + count), and cells that start at the same barline start with the same bar (equal index). So a staff whose multi-bar rest covers bars 1 and 2 shares its right border with the other staves' bar-2 cells, while the barline between bars 1 and 2 does not cross it. The next system starts with the bar after the last one of the system before (index + count), or with the same bar when the last cell has no right barline; the same holds from the last system of a page to the first of the next.

A cell's x range on its staff runs from its left border (the crossing x of `left`, or the first sample of the staff's lines) to its right border (the crossing x of `right`, or the last sample). Its region on the page reaches from the top line to the bottom line over that range, following the lines' samples. `LayoutIndex.cell_x_range` and `cell_region` compute both.

The stretch of a staff right of its last barline is its trailing region, and the stretch left of its first border (only where a start barline lies right of where the lines begin) its leading region. Neither is a cell. Marks drawn there, such as courtesy clefs, keys and time signatures after the last barline, name the staff and no cell. Why not the cell before with a flag: the cell's border would then contradict the printed barline, which is what a detector finds on the page (all eight false barlines of the geometry prototype in `docs/layout/04-geometry-and-hybrid.md` came from this clash), and a courtesy sign carries nothing that the bar before it plays; the next system states it again. A courtesy strip is told from a bar that continues on the next system by its content: in ground truth every cell holds at least one event, a courtesy strip none.

### Text block

| Field | Type | Meaning |
|---|---|---|
| `id` | id | |
| `box` | box, px | Extent of the ink of one line of text. A title and a composer line are two blocks. |
| `role` | string | `"title"`, `"composer"`, `"tempo"`, `"instrument_name"`, `"dynamic"`, `"direction"` (for example "cresc.", "pizz."), `"lyric"`, `"bar_number"`, `"other"` (rehearsal marks, footers, anything else). |
| `owner` | id or null | What the text belongs to: null for the page, or a system, staff or cell id of this layout. |
| `by`, `score` | | |

Owner by role: title and composer belong to the page (null); an instrument name to its staff; a bar number to its system (the bar it numbers is the column it stands over, and its musical reference is the cells' `bar`); tempo, dynamics, directions and lyrics to the cell whose x range on their staff holds the centre of their box, or to the staff when that centre lies in no cell; `other` to anything. The staff of a tempo, dynamic, direction or lyric is the one the score attaches it to; a model predicts it. The same rules hold for the role text.json gives a block: a text reader that changes a role also changes the layout's owner to fit it.

The strings are in text.json, not here: one transcription per block, so that a correction is made in one place. The layout model detects boxes and roles; the text reader reads strings.

## 6. cells.json: cuts for the reader

The cell cutter writes the inputs of the reader. This file fixes how a cut is described so that any cut can be made and mapped back without guesswork; how large the margins are and at what scale is the cutter's and the M3 comparison's choice.

| Field | Type | Meaning |
|---|---|---|
| header | | `format` `"scorista-cells"`, `version`, `page`, `kind` (that of the layout it was cut from), `producer` (a `"rule"` for a fixed cutter), `edited_by` |
| `cuts` | list of cuts | |

| Cut field | Type | Meaning |
|---|---|---|
| `id` | id | |
| `kind` | string | `"cell"` (one cell; horizontally from its left to its right border), `"cell_margin"` (one cell with context beyond its borders), `"window"` (two neighbouring cells of one staff, from the left border of the first to the right border of the second: the two-bar sliding window), `"strip"` (a whole staff, from the start to the end of its lines). |
| `staff` | staff id | The staff the cut answers for. |
| `cells` | list of cell ids | The cells the cut answers for, left to right, neighbours on `staff`: one for `cell` and `cell_margin`, two for `window`, every cell of the staff for `strip`. |
| `width`, `height` | integer ≥ 1 | Size of the cut image, in cut pixels. |
| `to_page` | 2×3 matrix `[[a, b, c], [d, e, f]]` | The map from cut pixels (u, v), with the same conventions as page pixels, to page pixels: x = a·u + b·v + c, y = d·u + e·v + f. It must be invertible (a·e − b·d ≠ 0); `geometry.invert` gives page to cut. A plain crop with scale s is `[[1/s, 0, x0], [0, 1/s, y0]]`. |
| `image` | string or null | Path of the cut image relative to the page folder (`/`-separated, no `..`), a PNG of `width` × `height`; null when the image is not stored (it can be cut again from page.png with `to_page`). |

Vertically every kind is free: the cutter chooses the margin above and below the staff. Horizontally, the borders of `cell`, `window` and `strip` cuts map to u = 0 and u = `width`, each within one cut pixel; `cell_margin` cuts are wider by the cutter's margin. The whole outline of every cell the cut answers for, following the staff lines, maps inside the cut, allowing half a cut pixel for rounding. A cut is resampled from page.png through `to_page` with bilinear interpolation; parts of the cut outside the page are paper (255).

A prediction made on a cut is mapped back to the page with `to_page` before it is written to symbols.json, so symbols.json is always in page coordinates. Pieces of one printed mark clipped by neighbouring cuts are joined in page coordinates before they are written; `open` in symbols.json never records a crop edge. Marks inside a cut that belong to other cells or staves are known from their `cell` and `staff` fields; the reader treats them as context or ignore regions (`TODO.md`, reader input version 2).

The fixture holds one cut of each kind around the first staff's second cell, at 20 px per staff space with 8 staff spaces above and below the staff, without images. Version 1 maps by an affine matrix only; straightening a curved staff needs a version that adds a warp (section 12).

## 7. symbols.json

Everything a detector can see, and nothing else (decision 1).

| Field | Type | Meaning |
|---|---|---|
| header | | `format` `"scorista-symbols"`, `version`, `page`, `kind`, `producer`, `edited_by` |
| `vocabulary` | string | The name of the class list the `cls` values come from. |
| `marks` | list of marks | In canonical order (below). |

### Mark

| Field | Type | Unit | Predicted or derived | Meaning |
|---|---|---|---|---|
| `id` | id | | | A fresh opaque id that carries no information from the score. |
| `cls` | class name | | predicted | The mark's class (below). |
| `box` | box | px | derived when `geometry` is set, else predicted | For a glyph, the extent of its ink. For a stroke or curve, the box its geometry implies, never the other way round. |
| `geometry` | object or null | px | predicted | The shape of a stroke or curve, as its class family requires; null for glyphs. |
| `open` | list of `"left"`, `"right"` | | predicted | Sides on which the printed mark visibly runs on past the end of its system (or page) and continues on the next: a slur, tie or hairpin cut by a system break. Empty for a whole mark and for every glyph. |
| `staff` | staff id or null | | predicted | The owning staff. |
| `cell` | cell id or null | | derived from `staff`, the anchor and the layout | The owning cell. |
| `position` | integer or null | staff positions | predicted (ground truth: measured) | Staff position on `staff`, for the families that carry one (below); null for all others and whenever `staff` is null. |
| `by`, `score` | | | | See section 2. |

The staff space of a mark is its staff's `staff_space`.

### Classes

A class names one visible shape. The rule: two marks that look different have different classes; two marks that look the same have the same class wherever they occur. A sharp in a key signature and a sharp before a note are both `accidental.sharp`; a filled and a hollow notehead are `notehead.black` and `notehead.half`; a full-size clef and the smaller clef of a change inside a bar are `clef.c` and `clef.c.change`. A glyph's shape is its SMuFL code point, so a glyph class is a function of the code point; for strokes and curves the shape is the family. What a mark means in its context (a key-signature sharp, a tie rather than a slur, an augmentation dot) is the assembler's inference, not the reader's class.

A class name is lowercase, dot-separated: `family.shape[.variant]`, each part `a-z 0-9`, starting with a letter: `notehead.black`, `rest.8th`, `clef.g.8vb`, `flag.16th.up`, `timesig.3`. The family (the part before the first dot) decides the geometry and the position a mark carries; the families are a fixed table in `schema.py`:

| Family | Geometry | Position |
|---|---|---|
| `stem`, `beam`, `ledger` | `segments`, exactly one | null |
| `hairpin` | `segments`, one or two | null |
| `curve` | `curve` | null |
| `notehead` | null | measured at the centre of the box |
| `accidental` | null | the line or space the accidental alters (its glyph's origin); null for an accidental printed over or under an ornament, which names no line or space |
| `clef` | null | the line the clef names (its glyph's origin): G clef on the second line is −2, alto clef 0, tenor clef and F clef on the fourth line +2 |
| every other family | null | null |

`vocabulary` names the class list. The vocabulary task owns the final list; its lists live outside `src/scorista/formats/`, one file per vocabulary, mapping SMuFL code points (or stroke and curve families) to class names. A vocabulary that needs a new family with geometry or a position asks the format owner to add it to the table. The validator checks the name syntax and the family table, not membership in a list.

The fixture uses vocabulary `"glyph-0"`, the code-point table in `tests/formats/build_fixture.py`:

| Family | Classes (SMuFL code points) |
|---|---|
| notehead | `notehead.black` (E0A4), `notehead.half` (E0A3), `notehead.whole` (E0A2), `notehead.doublewhole` (E0A0) |
| rest | `rest.whole` (E4E3), `rest.half` (E4E4), `rest.quarter` (E4E5), `rest.8th` (E4E6), `rest.16th` (E4E7), `rest.32nd` (E4E8), `rest.doublewhole` (E4E2) |
| clef | `clef.g` (E050), `clef.g.8vb` (E052), `clef.g.8va` (E053), `clef.c` (E05C), `clef.f` (E062), and the smaller change clefs `clef.g.change` (E07A), `clef.c.change` (E07B), `clef.f.change` (E07C) |
| accidental | `accidental.sharp` (E262), `accidental.flat` (E260), `accidental.natural` (E261), `accidental.doublesharp` (E263), `accidental.doubleflat` (E264) |
| timesig | one mark per digit, `timesig.0` to `timesig.9` (E080 to E089); `timesig.common` (E08A), `timesig.cut` (E08B) |
| flag | `flag.8th.up` (E240), `flag.8th.down` (E241), `flag.16th.up` (E242), `flag.16th.down` (E243) |
| artic | `artic.staccato` (E4A2, E4A3), `artic.accent` (E4A0, E4A1), `artic.tenuto` (E4A4, E4A5): the above and below glyphs look the same |
| dot | `dot`: an augmentation dot (drawn as a filled circle, larger than a staccato) |
| stem, beam, ledger | `stem`, `beam` (one mark per beam line), `ledger` (one mark per ledger line) |
| curve | `curve`: slurs and ties, drawn alike |
| hairpin | `hairpin.cresc` (opening to the right), `hairpin.dim` (opening to the left) |

A key signature is not a mark: it is the run of accidental marks after a clef, each with its own class and position. Dynamics are text blocks (role `dynamic`), not marks.

### Geometry

Two shapes, each with a `kind`:

`{"kind": "segments", "segments": [[[x, y], [x, y]], ...], "offset": [dx, dy]}`: one or more straight strokes, each from its left end to its right end (top end first when vertical), with one offset vector o for all of them: the vector from a stroke's centre line to one of its edges, half its width. The ink of the stroke p–q is the quadrilateral p + o, q + o, q − o, p − o. A beam has a vertical offset (its ends are vertical cuts, as engraved), a stem a horizontal one, a ledger line and a hairpin a vertical one. An affine map (skew, scan damage) moves the end points and applies its linear part to the offset, so the outline stays exact. The offset is never zero.

`{"kind": "curve", "points": [p0, c1, c2, p3], "width": w}`: a cubic Bézier along the centre of a slur or tie, from its left end p0 to its right end p3, and its thickness w at the middle (t = 0.5): the distance between the lens's outer and inner boundary there, plus the stroke. Engravers draw a slur as a lens that tapers to a thin line at both ends; this model keeps the end points exactly and the thickness where it matters for locating it. The box of a curve is the box of the centre curve grown by w/2 on every side, so it can exceed the ink by up to w/2 near the ends (2 to 3 px in the fixture).

`geometry.derived_box` computes the box of a geometry; a mark's `box` equals it within 0.011 px.

### Ownership

Every mark has exactly one owning staff and at most one owning cell; a mark that belongs to no staff says so with `staff` null (and then `cell` and `position` are null). Version 1 puts barlines, start lines, brackets, braces and text in layout.json, and the reader works on one staff's cut at a time, so every mark the fixture or a reader produces has a staff. Version 1 has no state for "staff not yet assigned"; no stage in M1 to M4 writes such marks.

The owning staff is the staff a mark is drawn on: for a notehead, the staff its position counts from (a cross-staff note names the staff it is drawn on; the staff the score assigns it to is evaluator knowledge, reachable through truth.json); for a curve, hairpin, articulation or other attached mark, the staff the score attaches it to, which a model predicts from what it sees.

The anchor of a mark is the centre of its box for a glyph, else the leftmost end point of its geometry (the topmost of equals): a curve belongs where it starts, a beam where its left end is. The owning cell is the cell of the owning staff whose x range [left border, right border) holds the anchor's x. When no cell does, `cell` is null: the mark lies in the staff's leading or trailing region, or beyond its lines. So ownership is a function of geometry and layout, the same for ground truth and predictions, and the validator recomputes it. Two readings of the same stroke from overlapping cuts (the two-bar window reads every bar twice) give the same anchor, hence the same owner; the reader keeps one of them.

A mark that leaves its owning cell while still drawn (a slur from bar 2 into bar 3 of the same system) is one mark; which cells it crosses follows from its geometry and the layout. A span cut by a system break is one mark per system, the first with `open` `["right"]`, the last with `["left"]`, middle ones with both. Its partner is unresolved by definition: symbols.json never says which fragments belong together, and a fragment whose continuation is on another page, or missing, is valid as it is. truth.json says which fragments belong together, for the evaluator; the stitcher decides it for predictions.

### Canonical order

Marks are sorted by box (x0, then y0, x1, y1), then by class name, then by the mark's remaining fields except its id (as sorted-key JSON), so that two marks with equal boxes and classes never keep a writer's order. The order carries only what the marks themselves show; `formats.sort_marks` restores it. The validator refuses any other order, so a writer cannot leak information through it.

### Ground truth

In ground truth, a notehead's `position` is measured from the drawing at the centre (x, y) of its box: with the five lines' y at x, between two lines it is interpolated between those two lines; above the top line or below the bottom line it is extrapolated with the outermost gap on that side; then rounded half to even (`geometry.measured_position`). It is not clamped. Accidentals and clefs take the position of their glyph's origin, which SMuFL puts on the line or space they refer to. The position computed from pitch and clef is in truth.json; on a correct label the two agree.

## 8. text.json

| Field | Type | Meaning |
|---|---|---|
| header | | `format` `"scorista-text"`, `version`, `page`, `kind`, `producer`, `edited_by` |
| `blocks` | list | One entry per text block read, each block at most once: `block` (a text block id of layout.json), `string` (the text with whitespace normalised: single spaces, no leading or trailing space, no tabs or line breaks), `role` (the text reader may correct the layout model's role; its role is the one later stages use, and the layout's owner must fit it), `by`, `score`. |

In ground truth every text block has an entry and the role equals the layout's. A dynamic is its letters (`"p"`, `"sf"`), even when the engraver draws it with music-font glyphs.

## 9. truth.json (evaluator only)

Everything only the score knows about this page: what each mark is in the score, which fragments are one slur, which events a beam stroke joins, the pitch-derived positions, hidden elements, and one attribute row per cell. No pipeline stage reads it (section 3).

| Field | Type | Meaning |
|---|---|---|
| header | | `format` `"scorista-truth"`, `version`, `page`, `kind` (always `"ground-truth"`), `producer`, `edited_by` |
| `marks` | object: mark id → row | One row for every mark of symbols.json, and no other. |
| `sources` | object: id → string | For every event id and note id of events.json, the `xml:id` of the score element it comes from, in the score file page.json identifies by SHA-256. |
| `hidden` | list | Every element of the score on this page that the score hides: `source` (its id), `element` (its element name, for example `"note"`, `"slur"`), `cell` (the cell it would belong to, or null). |
| `cells` | object: cell id → attribute row | One row for every cell of layout.json, and no other. |

Source ids are the ids of the identified score file, not of a renderer's re-export: the generator gives every element of a score an `xml:id` before rendering (the fixture's score carries them in the file), so that every `source` resolves in that file. Marks the engraver draws without an element of their own in the score (stems, ledger lines, dots, the clefs, key signatures and time signatures it repeats at a system start) have `source` null; they reach the score through `events`.

### Mark row

| Field | Type | Meaning |
|---|---|---|
| `source` | string or null | The score element the mark draws: the note for a notehead, the beam for each of its strokes, the slur or tie for each of its fragments, the rest, the hairpin. Required for those families; null where the score has no element (above). Fragments with the same `source` are the same slur, tie or hairpin, on this page and across pages. |
| `events` | list of ids | The events.json ids the mark belongs to or joins, by family: a notehead links to exactly one note; a stem, flag, rest or articulation to exactly one event (a chord is one event); an accidental to at most one note (none in a key signature); a dot to at most one note or event; a beam stroke to the one or more events it spans, left to right (a hook, a fractional beam, spans one; grace events, which share the onset of the note they precede, are listed in printed order); a curve fragment to at most two notes, its start and end when they are on this page; others to none. The linked notes and events lie in the mark's cell (beams and curves may span cells). |
| `fragment` | integer ≥ 0 or null | Set exactly for curves and hairpins: the index among the fragments of its `source`, in reading order; on one page the indices of a source form one run. |
| `level` | integer ≥ 1 or null | Set exactly for beam strokes: 1 for the primary beam (eighths), 2 for the second (sixteenths), and so on. |
| `position_from_pitch` | integer or null | For a notehead: the staff position computed from written pitch and the clef in force on the staff it is drawn on. Set only on marks with a `position`. |

The events a beam stroke spans, with their durations in events.json, are what sets the rhythm: in the fixture's bar 1, the level-1 stroke spans an eighth and two sixteenths, the level-2 stroke only the two sixteenths.

Voice, onset, duration and pitch of a mark are those of the event or note it links to in events.json (ground truth), so they are not repeated here.

### Cell attribute row

One row per cell for slicing results later (decision 5). The provenance of the cell is its page's `render` object.

| Field | Type | Meaning |
|---|---|---|
| `classes` | object: class → count ≥ 1 | Classes of the marks the cell owns, with counts. |
| `noteheads` | integer ≥ 0 | Number of noteheads. |
| `position_min`, `position_max` | integer or null | Smallest and largest notehead position; null without noteheads. |
| `ledger_lines_max` | integer ≥ 0 | Largest number of ledger lines any notehead needs: max(0, (\|position\| − 4) // 2). Any threshold can be applied to it. |
| `chord` | true or false | An event of the cell has more than one note. |
| `second_voice` | true or false | An event of the cell is in a voice other than 1. |
| `clefs` | list of strings | The clef in force at the cell's start, then every clef change inside it, as sign, line and octave shift: `"G2"`, `"C3"`, `"F4"`, `"G2-8"`. |
| `key` | integer −7 to 7, or null | Key signature at the cell's start, in fifths (sharps positive). |
| `font` | string or null | The music font (page.json `render.music_font`). |

All fields except `clefs` and `key` are recomputed by the validator from symbols.json, events.json and page.json; `clefs` and `key` come from the score. Features that slices will need but the row does not hold yet (tuplets, grace notes, pickups, transposing parts) are listed in section 12.

## 10. events.json (revised in M2)

The assembler's output: per cell, the notes and rests it reads from the cell's marks, the clef, key and time signatures printed in the cell, and the ties and slurs that start in it. Ground truth written by the generator has the same structure; it carries pitches and lacks the fields marked "M2" below, which a version 1 reader treats as optional (they are absent from every ground-truth file rendered before M2, and present in every assembled file). How the assembler fills them is in `docs/assembly.md`.

| Field | Type | Meaning |
|---|---|---|
| header | | `format` `"scorista-events"`, `version`, `page`, `kind`, `producer`, `edited_by` |
| `cells` | list of `{cell, length, events, signs, spans}` | In layout.json's cell order, each cell at most once; in ground truth every cell, each with at least one event. The assembler lists every cell, an empty one with no events. `length`, `signs` and `spans` (M2) are absent from ground truth. |
| `length` (M2) | fraction or null | The length the assembler expects the bar to have, in whole notes: what the other staves of the bar agree on, a shorter length they all share (a pickup or an incomplete bar), the time signature printed on the page, or the page's usual bar length (`docs/assembly.md`); null when the page shows none. Shorter than the time signature in force marks a pickup or an incomplete bar for the score stage. |

| Event field | Type | Meaning |
|---|---|---|
| `id` | id | |
| `kind` | `"note"` or `"rest"` | A note event has one or more notes (more than one is a chord); a rest has none. |
| `onset` | fraction | Onset within the bar, in whole notes, from the bar's start. |
| `duration` | fraction > 0 | Sounding duration in whole notes; a dotted quarter is `"3/8"`, a triplet eighth `"1/12"`. A grace note has its notated value and the onset of the note it precedes. A whole-bar rest lasts the bar. A tied note's duration is that of its own written segment, not of the tied chain. |
| `voice` | integer ≥ 1 | Voice within the staff. Voice numbers are compared up to consistent renaming. |
| `grace` | true or false | |
| `visible` | true or false | False for events the score hides (ground truth only; every predicted event is visible). |
| `notes` | list of notes | Low to high: by octave and step, then by alteration (an enharmonic pair such as E♯ and F lists the lower step first); without a pitch, by staff position. A unison played on two strings lists its pitch twice, one note per notehead. |
| `articulations` | list of strings | MusicXML articulation and technical names: `"staccato"`, `"accent"`, `"tenuto"`, `"strong-accent"`, `"up-bow"`, `"breath-mark"`, ... |
| `type` (M2) | string or null | The notated value: `"breve"`, `"whole"`, `"half"`, `"quarter"`, `"eighth"`, `"16th"`, `"32nd"`, `"64th"`, `"128th"` (MusicXML names); null for a whole-bar rest. |
| `dots` (M2) | integer ≥ 0 | Augmentation dots. |
| `tuplet` (M2) | `{actual, normal}` or null | The tuplet the event belongs to: `actual` notes in the time of `normal` (a triplet is 3 and 2). Where a group starts and stops follows from consecutive events with the same tuplet. |
| `whole_bars` (M2) | integer ≥ 1 or null | Set on a rest that fills whole bars: 1 for a whole-bar rest, n for a multi-bar rest. The assembler gives it the length of the time signature printed on the page, or of the bar as the other staves read it; the score stage replaces that by the length of the time signature in force. |
| `stem` (M2) | `"up"`, `"down"` or null | Stem direction; null without a stem. |
| `beams` (M2) | list of `{level, value}` | Beams at the event's stem, level 1 the outermost (eighths), `value` one of `"begin"`, `"continue"`, `"end"`, `"forward hook"`, `"backward hook"` (MusicXML). |
| `tremolo` (M2) | `{type, strokes}` or null | `type` `"single"` (strokes through one stem) or `"start"` and `"stop"` (the two notes of a fingered tremolo, each lasting half its notated value); `strokes` the number of tremolo strokes. |
| `notations` (M2) | list of strings | Marks on the event that are not articulations, MusicXML names: `"fermata"`, `"trill-mark"`, `"turn"`, `"inverted-turn"`, `"inverted-mordent"`, `"tremblement"`. |
| `marks` (M2) | list of mark ids | Every mark of symbols.json the event was read from: noteheads, stem, beams (a beam stroke is listed by every event it joins), flags, accidentals, dots, articulations, tremolo strokes, tuplet numbers and brackets, grace slashes. The editor selects an event's ink with it; the checks find marks that no event uses. |

| Note field | Type | Meaning |
|---|---|---|
| `id` | id | |
| `step` | `"A"` to `"G"`, or null | Written pitch. Null in the assembler's output: the assembler reads staff positions, and the score stage applies clef, key, octave lines and the bar's accidentals. Step, alter and octave are all set or all null, and set in ground truth. |
| `alter` | integer −3 to 3, or null | Chromatic alteration of the written pitch, key signature and accidentals in the bar applied: F in G major is `"F"` with alter 1; a printed natural holds to the end of the bar. |
| `octave` | integer −1 to 10, or null | Written octave, scientific (C4 is middle C). Under an octave line the written pitch is given. |
| `tie` | true or false | A tie starts at this note. Usually its end is the next note of the same pitch in the same voice, which may be in the next cell, system or page; it may also be in another voice, spelled enharmonically, or missing. The assembler sets it for every span of kind `"tie"` that starts at the note, including one that leaves the system. |
| `position` (M2) | integer or null | The staff position of the notehead (section 2). Required when the pitch is null. |
| `accidental` (M2) | string or null | The accidental printed before this notehead, MusicXML name: `"sharp"`, `"flat"`, `"natural"`, `"double-sharp"`, `"flat-flat"`; null when none is printed. A key signature's accidentals are a sign, never a note's. |
| `head` (M2) | mark id or null | The notehead mark. |

A sign (M2) is a clef, key or time signature printed in the cell, whether it changes the staff's state or repeats it at a system start; the score stage decides which (score.json keeps only changes).

| Sign field | Type | Meaning |
|---|---|---|
| `kind` | `"clef"`, `"key"`, `"time"` | |
| `onset` | fraction | The onset of the first event printed after it in the cell (0 for signs at the cell's start); the end of the bar when nothing follows. |
| `value` | object | As in a score.json change of the same kind: `{sign, line, octave}`, `{fifths}`, `{beats, beat_type}`. A common-time sign is 4/4, a cut-time sign 2/2. A key signature is read from its accidentals alone: n sharps is n, n flats −n, naturals before them are dropped, and naturals alone are 0. |
| `marks` | list of mark ids | The clef, the key signature's accidentals, the time signature's digits. |

A span (M2) is a curve mark that starts in the cell (its owning cell, section 7), read as a tie or a slur.

| Span field | Type | Meaning |
|---|---|---|
| `mark` | mark id | The curve. |
| `kind` | `"tie"` or `"slur"` | A tie joins two noteheads at one staff position and starts at the side of its first head (or after its dots); a slur is any other curve. For a fragment that leaves the system, the kind is read from the end that is on this system. |
| `start`, `end` | note id or null | The notes at its two ends, possibly in another cell of the page. Null where the curve leaves the system (its `open` side) or where no note is near the end; the second is flagged. |
| `open` | list of `"left"`, `"right"` | The mark's `open` sides, copied: where the stitcher must find the continuation on the next or previous system. |

Events in a cell are sorted by onset, then voice, grace notes before the note they precede, then from left to right.

## 11. score.json (first version, revised in M2)

The stitcher writes the score that the exporter reads. The score folder holds the parts, bars and the events and state changes of each part in each bar. The fields added in development are described under [Score version 2](#score-version-2).

| Field | Type | Meaning |
|---|---|---|
| `format`, `version` | | `"scorista-score"`, 1 without the new signs, 2 when any score event contains `tremolo` or `notations`. |
| `score` | string | The score's id (page.json `score.id`). |
| `kind`, `producer`, `edited_by` | | As in section 2. |
| `parts` | list of `{id, name}` | Parts in score order; `name` is the part's name or null. Every staff `part` in the score's layouts names one of these. The stitcher adds `staves` (1 or 2, below). |
| `bars` | list of `{index, number}` | Every bar of the score in order; `index` equals its position in the list; `number` as in a cell's `bar`. |
| `measures` | list | One entry per part and bar, ordered by bar, then part: `part`, `bar` (an index into `bars`), `changes`, `events` (events as in section 10, with ids unique within score.json). In ground truth every part has every bar, also where a system hides it. |

A change is `{onset, kind, value}`, ordered by onset, with `kind` and `value`:

| `kind` | `value` |
|---|---|
| `"clef"` | `{sign: "G" | "F" | "C" | "percussion", line: 1 to 5, octave: −2 to 2}` (octave −1 for a treble clef with an 8 below) |
| `"key"` | `{fifths: −7 to 7}` |
| `"time"` | `{beats, beat_type}` |

In ground truth the first bar of every part states its clef, key and time at onset `"0"`, and every page's events equal the score's events of the same part and bar. A clef, key or time signature repeated at a system start is not a change.

### Fields added in M2

The stitcher (`scorista.stitch.build_score`) writes these fields; the MusicXML writer (`scorista.export.musicxml`) reads them. They are optional keys at the end of their objects, all of an object's or none (`_check.obj(fields, optional=...)`): ground truth written before M2, such as the fixture's score.json and the score.json files of `m1-quartets-v2`, has none of them and stays valid, and the writer then joins ties to the next note of the same pitch in the voice.

| Object | Field | Type | Meaning |
|---|---|---|---|
| score | `spans` | list | Slurs, hairpins and octave lines: `id`, `kind` (`"slur"`, `"cresc"`, `"dim"`, `"8va"`, `"8vb"`), `part`, `start` and `end`, each `{bar, onset, note}`; `end` null when the other end was not found (flagged). A slur starts and ends at notes (`note` is a note id); a hairpin and an octave line at onsets (`note` null). A hairpin's end is the onset its end reaches; an octave line's end is the end of the last note under it, and it acts on the notes whose (bar, onset) lies in [start, end). |
| score | `endings` | list | Volta brackets: `numbers` (the endings it stands for, from 1; empty when the printed text has none), `text` (as printed, such as `"1."`), `first` and `last` bar index. A bracket continued on the next system is one ending. |
| score | `flags` | list | What the stitcher decided without certainty, or could not join: `kind` (`"parts"`, `"curve"`, `"tie"`, `"line"`, `"ending"`, `"direction"`, `"bar numbers"`, `"bar count"`, `"bar across systems"`, `"multi-bar rest"`, `"clef"`, `"time"`, `"barline"`, `"empty cell"`, `"pitch from events"`, `"pitch"` (given pitches that the staff positions contradict), `"note"`, `"layout"`, `"unread mark"` (a clef, key or time signature, octave line or other mark it could not read: left out, the state before holds), `"no symbols"`, `"transposition"` (a part whose name reads as a transposing instrument, or five parts or more without names: exported at written pitch), `"hidden staves"` (a system with fewer staves than the score: the parts it does not show are filled with rests), and `"note"` also for a note drawn on another staff than its own (cross-staff)), `part` and `bar` where it applies (for `"parts"` and `"hidden staves"` the system's first bar), and `detail`. The stitcher raises only for input that breaks the call's contract (pages with and without symbols mixed, ground-truth bar indices with a gap); every local problem is flagged and the rest of the score is still written. The MusicXML writer writes every score; a transposing part is written at written pitch, as printed, without a transposition (docs/stitch-parts.md). |
| bar | `repeat_start` | true or false | A forward repeat sign opens the bar. |
| bar | `break` | `"system"`, `"page"` or null | The bar starts a new system, or a new page, of the document as read (not the first bar). |
| bar | `right` | string or null | The barline that ends the bar: `"single"`, `"double"`, `"final"`, `"repeat_end"`, `"dashed"`, `"dotted"`, `"invisible"`; null when the bar ends without a barline. A `"repeat_both"` barline is `"repeat_end"` on the bar before and `repeat_start` on the bar after. |
| measure | `multirest` | integer ≥ 2 or null | On the first measure of a multi-bar rest, the number of bars it stands for. Each of those bars holds one whole-bar rest. |
| measure | `directions` | list | `{onset, kind, text, placement, block}`: `kind` `"dynamic"`, `"tempo"` or `"words"` (text blocks of role `dynamic`, `tempo`, `direction`), `text` the string of text.json, `placement` `"above"` or `"below"` the staff, `block` the text block's id. Ordered by onset. |
| event | `beams` | list | MusicXML beam values `{level, value}`, value `"begin"`, `"continue"`, `"end"`, `"forward hook"` or `"backward hook"`. |
| note | `tie_to` | note id, `"unresolved"` or null | Where the tie that starts here ends; null exactly when `tie` is false. |
| note | `accidental` | string or null | The printed accidental, by its MusicXML name (`"sharp"`, `"flat"`, `"natural"`, `"double-sharp"`, `"flat-flat"`). |
| time change value | `symbol` | `"common"` or `"cut"` | The time signature is printed as a symbol (4/4 as C, 2/2 as a struck C); absent for digits. |
| part | `staves` | 1 or 2 | The staves the part is printed on: 2 for a pair of staves a brace joins in the score's fullest system (piano, harp), when the layout's staves have no parts. Written by the stitcher on every part. |
| event | `staff` | 1 or 2 | The staff of its part the event is printed on; the stitcher writes it on every event, and like `beams` it may be absent (score.json written before it). The voices of a second staff are numbered after those of the first (from 5). |
| change, direction, span | `staff` | 1 or 2 | The staff a clef, key or time change, a direction, a hairpin or an octave line belongs to, in a part of two staves only; a key or time both staves state has none (it is the part's). |

Written rhythm (notated type, dots, tuplet ratio) is not stored: the writer derives it from each duration, and writes a duration that no single note value writes as tied notes (rests as successive rests), each with its type. Pitches stay written pitches; the writer adds an octave line's shift to the sound it writes.

### Score version 2

After `beams` and `staff`, an event can carry either or both of the following keys, in this order. The page-level event already holds this information in version 1. A score with no such keys still writes as version 1.

| Field | Meaning |
|---|---|
| `tremolo` | `{type, strokes}` with type `single`, `start` or `stop` and 1–8 strokes. Only the edit command uses zero for removal. |
| `notations` | Currently `["fermata"]` on a note, chord or rest. Omit the field for an event without a hold. |

A member of an alternating pair occupies half its written time. The writer derives the printed value from twice the stored duration and applies a 2-to-1 time modification in addition to any tuplet ratio. If the two members no longer fit, the writer keeps elapsed time and reports `tremolo` on that part-bar. It leaves out unpaired strokes. A fermata keeps the same elapsed time. The sound and notation checks are described in the [December review](app/editor-v2/REVIEW-020.md).

### What the stitcher reads

`build_score(pages)` takes the pages of a document in reading order, each as (layout, events, text) or (layout, events, text, symbols); text may be None, and every page comes with its symbols or none does. Section 3 allows the stitcher all four files.

A pitch the events give (`step`, `alter`, `octave` set, as in ground truth) wins over the one the staff position gives under the clef read from the marks; where the two disagree the stitcher flags `"pitch"`. From events.json it reads, besides version 1, the fields the assembly task adds in M2 (section 10 of that task's revision): per note `head` (the notehead mark), `position` and `accidental` (printed, MusicXML name), with `step`, `alter` and `octave` null; per event `marks`, `beams`, `whole_bars`, `tremolo` and the fermata among `notations`; per cell `signs` (clefs, keys, time signatures with their onsets) and `spans` (the curves that start in the cell, as ties or slurs, with their notes and `open` sides). A note without a notehead or position keeps the pitch its event gives (a hidden note), with a flag.

Signs the events give (cell `signs`) win over the marks; with symbols their x comes from their marks. A clef or key printed after a bar's last note (only rests after it) holds from the next bar. Each part keeps its own time signature (a polymetric bar); a bar its system hides follows the others. A note's tie flag counts only where neither symbols nor spans say more. With symbols and without cell signs, the stitcher reads the signs from the marks (with their x, so that a clef change applies to the notes right of it), joins curves to notes by geometry and decides tie or slur itself, and reads what events.json does not carry: hairpins, octave lines, volta brackets, the number over a multi-bar rest, and the positions it places directions by. Without symbols it takes signs, ties and slurs and beams as the events give them, pairs curves across a system break by kind and written step, places directions by their share of the cell's width, and reads no hairpins, octave lines or volta brackets (flag `"no symbols"`).

From layout.json it reads the parts of the staves (or, when they are null, takes the score's parts from its fullest system, joins systems the layout split, and matches the staves of systems with fewer staves to parts by instrument names and clefs: docs/stitch-parts.md), the bar indices of the cells (or counts them, anchored on printed bar numbers), barline kinds and the positions of everything; from text.json the strings and roles of the text blocks.

## 12. Known gaps of the first version of events and score

What the first version could not store, for M2's revision. In score.json, slurs, tie endpoints, directions, hairpins, barlines and repeats, beam grouping, multi-bar rests and octave lines are now stored (section 11, "Fields added in M2"); events.json is revised by its own task. The table keeps every row with its state.

| Gap | What is missing | Fields to add in M2 |
|---|---|---|
| Slurs | events.json has them per cell (`spans`); score.json stores them in `spans` (kind `"slur"`); placement above or below is not stored. | Done. |
| Tie endpoints | events.json `spans` name both ends of a tie or slur within a page and mark the ends that leave a system; score.json stores the resolved target as note `tie_to`. | Done. |
| Directions | Stored in score.json as measure `directions`. | Done in score.json. |
| Hairpins | Stored in score.json `spans` (kinds `"cresc"`, `"dim"`). | Done in score.json. |
| Barlines and repeats | Stored in score.json: bar `repeat_start` and `right`, score `endings`. Whether an ending's bracket is closed or open at its right end is not stored (the writer closes it). | Done in score.json. |
| Written rhythm | In events.json (`type`, `dots`, `tuplet`); in score.json derived from durations by the writer; tuplet brackets and numbers are not stored or written, and an ambiguous ratio (a sextuplet against two triplets) is written as the smallest one. | Per event `tuplet: {actual, normal, start/stop}` in score.json when brackets are needed. |
| Beam grouping | In events.json (`beams`) and score.json (event `beams`). | Done. |
| Multi-bar rest | events.json marks it (`whole_bars`); score.json stores measure `multirest`, bars expanded to whole-bar rests. | Done. |
| Links to marks | In events.json predictions (`marks` per event, `head` per note). | Nothing further. |
| Sound of tied chains | Playback of a tied chain needs the summed duration; only per-segment durations exist. | Derived in export; no stored field. |
| Cross-staff notes, octave lines, transposition, grace slashes, lyrics | Octave lines are stored in score.json `spans` (kinds `"8va"`, `"8vb"`). The others are not representable; a part whose name reads as a transposing instrument is flagged and exported at written pitch, without a transposition. | Per note `drawn_staff`; per part `transpose`; per event `grace_slash`; per note `lyrics`. |
| Cell attribute coverage | Tuplets, grace notes, pickups, transposing parts and multi-bar rests are not slice attributes. | Booleans `tuplet`, `grace`, `pickup`, `transposing`, `multirest` in the attribute row. |

Cases of the layout and symbols formats that version 1 also cannot store, each with the reason it waits:

| Case | Version 1 | Why it waits |
|---|---|---|
| Ossia staff | Its lines can be another staff, but nothing relates it to the main staff or marks it as an alternative passage. | Rare in the quartet target; a relation field when orchestral or piano scores need it. |
| Cross-staff beam (piano) | A stroke can reach the other staff, but one part cannot own two staves. | Piano is after M5; it needs per-part staff numbers. |
| Curved staff normalisation | Cuts are affine. | Needs a warp field in cuts once real scans show curvature that the line fit sees (M4, M5). |
| Original confidence of an edited object | Overwritten by `by: person`, `score: null`. | The untouched model file is kept next to the edited one if needed; no stage needs the history. |
| Mark with a staff not yet assigned | `staff` null means "no staff". | No stage in M1 to M4 writes unassigned marks. |

## 13. Checks

`formats.validate_file(path)` checks one file alone. `formats.validate_page_set(folder)` checks a page folder; `formats.validate_score_set(folder)` a score folder and all its page folders. Each returns a list of problems, empty when valid. A problem names the file, the object (by id or position) and what is wrong. They never raise on bad input.

Checked:

- Every file: it parses (no duplicate keys, no `NaN`), it is an object, its format name and version; exactly the keys listed here, in their order, with their types, ranges and precision; ids unique within the page folder across all files.
- Agents: the rules of section 2 (`by` and `score`, ground-truth producers, editors unique, an editor of every changing kind).
- page.json and page.png: `render` set exactly for renders, with a score; a known split or null; the PNG decodes completely, has the page's size and mode; every stage file's `page` equals the page's id; no truth.json next to a prediction.
- layout.json: five lines per staff, sampled at the same x, strictly increasing in x, ordered top to bottom, inside the page; `staff_space` equal to its lines' mean; staves and systems ordered top to bottom where they overlap; no part twice in a system; every barline crossing names a staff of its own system, once, top to bottom, within a staff space of the staff's lines; ink intervals non-empty, sorted, disjoint, on the page, covering every crossed staff and lying on or between the crossed staves; ink and width present exactly for printed barlines; barlines ordered left to right on every staff they share; at most one `"start"` barline, first; groups span consecutive staves of their system; cells reference a staff and barlines that cross it, have positive width, are in canonical order, tile every staff, count up along a staff, agree on the boundary at a shared border (index + count at a right border, index at a left one) and continue from system to system; a ground-truth layout has a part on every staff and a bar index on every cell; text blocks are on the page, in canonical order, owned as their role allows, and a cell-owned block's centre lies in that cell.
- symbols.json: canonical order; geometry as the family requires (kind, number of segments, left end first, non-zero offset); `box` equal to the geometry's box; `open` only on strokes and curves, each side once; `cell` and `position` only with `staff`; a position exactly on the positioned families (optional on accidentals); every mark on the page; `staff` and `cell` exist, the cell is on the staff, and the cell is the one the anchor rule gives; in ground truth, every notehead's `position` equals the position measured from the staff lines, and the layout is also ground truth.
- text.json: every block exists in the layout, at most once; strings normalised; the block's owner fits the role given here; in ground truth every block has a string and the same role as in the layout.
- cells.json: the kind's number of cells; the cells are neighbours on the cut's staff (all of them for a strip); `to_page` invertible; every cell's outline inside the cut; tight cuts end at their borders; a stored image is a PNG of the cut's size under the page folder; same `kind` as the layout.
- events.json: cells exist, at most once, in layout order (all of them, none empty, in ground truth); rests have no notes and notes have some, low to high (by staff position when they have no pitch); durations above zero; predicted events visible; events sorted; step, alter and octave all set or all null, set in ground truth, and a note without a pitch has a staff position; a span's start and end are notes of the file.
- truth.json: kind is ground truth and symbols.json is ground truth; one row per mark and per cell; every `events` id is an event or note of events.json, of the kind and number the mark's family links to, in the mark's cell; beam events left to right; `level` exactly on beams; `fragment` exactly on curves and hairpins, one run per source; sources required where the family has one; `sources` covers exactly the events and notes; no mark id equals a source id; `position_from_pitch` only where a mark has a position; attribute rows agree with the marks, events and page.
- score.json and the score folder: part ids unique; `bars[i].index` is i; measures ordered by bar then part, each once; changes ordered by onset; events as in events.json; `tie_to` set exactly on notes with `tie` and naming a note of the score or `"unresolved"`; spans naming a part, bars and notes of the score; endings within the bars; in ground truth every part and bar present, the initial clef, key and time stated, and every page's events equal to the score's; page folders named by their page number; every page's score id is the score's; every layout part is a part of the score; every cell's bar index lies within the score's bars and its number equals that bar's number; bar indices continue from page to page; page ids unique.

Not checked, because the files alone cannot show it, and guaranteed by the writer instead: that every drawn mark has a mark and every box sits on its ink; that staff lines lie on the printed lines; that class names belong to their vocabulary and match the glyph; that accidental and clef positions match their glyph's origin; that strings, pitches, durations and voices match the score; that part ids stay the same across pages for the same instrument; that bars add up to their time signature; that `sources` and `hidden` name real elements of the identified score (`tests/formats/test_formats.py` checks this for the fixture against its score file); that `clefs` and `key` in attribute rows are right. The generator's own tests (`tests/generator/`) and the M1 check tasks cover these.

## 14. Code

`src/scorista/formats/` needs nothing outside the standard library. Its schemas are field tables checked by small explicit functions (`_check.py`, `schema.py`), not JSON Schema files and not dataclasses: the checks across fields and files (references, tiling, anchors, derived boxes, class families) have to be code anyway, and keeping the field tables in the same code gives one place for every rule and problem messages that name the object; a JSON Schema would have added a dependency and a second description of the same fields. Writers in other languages (the app) use the fixture and the broken copies in `tests/formats/test_formats.py` as their accepted and rejected examples.

| Name | Purpose |
|---|---|
| `load(path)`, `loads(text)`, `dumps(obj)`, `dump(obj, path)` | Read a file strictly; write it in canonical form. |
| `validate_file`, `validate_page_set`, `validate_score_set` | The checks of section 13. |
| `load_stage_inputs(folder, stage)` | The files a stage may read (section 3), and no others. |
| `sort_marks(symbols)` | Canonical order of marks. |
| `relabel_marks(symbols, truth, seed)` | Fresh random mark ids (truth rows follow), shuffled and re-sorted: the input of M2's relabelling test. |
| `png_info(path)` | Size, depth and colour type of a fully decoded PNG. |
| `LayoutIndex(layout)` | Objects by id, cells per staff, `cell_x_range`, `cell_at(staff, x)`, `cell_region`. |
| `geometry.derived_box`, `stroke_outline`, `anchor`, `line_y`, `staff_space`, `raw_position`, `measured_position`, `apply`, `invert` | The rules of sections 5 to 7. |
| `schema.family`, `STROKE_FAMILIES`, `CURVE_FAMILIES`, `POSITION_FAMILIES` | The class families of section 7. |

## 15. The fixture

`tests/data/fixtures/trio` is one page of a three-part score written for it (`tests/data/fixture_trio.mei`, every element with an `xml:id`): two systems of three bars, violin, viola and violoncello under one bracket, rendered with the generator in Leland at 2480 px width (21.26 px per staff space), with every stage file filled and valid. 178 KB in total, of which the page image is 52 KB.

| What | Count |
|---|---|
| Systems, staves, cells | 2, 6, 18 |
| Barlines | 8: 2 start lines, 5 single, 1 final; each single and final barline drawn staff by staff (3 ink intervals) |
| Groups | 2 brackets |
| Text blocks | 9: title, tempo, 3 instrument names, 3 dynamics, 1 bar number |
| Marks | 136: 32 `notehead.black`, 14 `notehead.half`, 42 stems, 9 ledgers, 3 beam strokes, 7 curves, 1 `hairpin.cresc`, 6 `accidental.sharp` (all in key signatures), 1 `accidental.natural`, 3 `clef.f` (one a courtesy clef in the trailing region), 2 `clef.g`, 2 `clef.c`, 1 `clef.c.change`, 3 `timesig.3` and 3 `timesig.4`, 5 dots, 1 `rest.quarter`, 1 `artic.staccato` |
| Events, notes | 43 (one a rest), 46 |

It contains: a slur and a tie that leave the violin staff together at the system break (competing spans of one part), and a tie in the cello across the break, each as two fragments open on the inner sides; a tie across a barline inside a system; an eighth and two sixteenths under one beam (strokes at levels 1 and 2); a three-note chord and two two-note chords; two voices on the viola staff; a printed natural that carries to the next F of its bar and is cancelled by the barline; a clef change inside a bar (cello, F to tenor clef, drawn with the smaller change glyph) and one at the start of system 2, printed as a courtesy clef after the last barline of system 1; ledger-line notes above (violin, up to C6) and below (cello, E2); two dynamics "p", one "f", a crescendo hairpin, the tempo "Allegro", printed instrument names and a bar number. It hides nothing; tests build copies with a hidden staff, a multi-bar rest, a through-group barline and an unresolved span.

`tests/formats/test_reconstruct.py` rebuilds the fixture's events from layout.json and symbols.json alone, with the raster and truth.json withheld, and compares them with events.json: onset, duration, pitch with key signature and accidentals, chord notes, ties (including across the system break, paired by pitch between the competing spans) and articulations, in every cell but one. It does not attempt cells with two voices on one staff (the viola's bar 2), and it does not handle tuplets, grace notes, whole-bar rests, cross-staff notes or octave lines, none of which occur in the fixture. It gives the same result after the marks are relabelled and shuffled.

Rebuild the fixture with `.venv/bin/python tests/formats/build_fixture.py` (on a compute node); `test_builder_reproduces_fixture` checks that the committed files are what the builder writes, and skips when the machine's text font differs from the one recorded.

## 16. What the generator must still produce

The fixture builder fills these fields from the generator's SVG and the score, for this one score only. The generator has to produce them for every score:

1. Stable `xml:id`s on every element of a score before rendering, so that truth sources resolve in the score file page.json identifies (OpenScore and other inputs lack most ids, and a renderer's re-export assigns its own).
2. page.json: the full `render` record (renderer, rasteriser and generator versions, text font, every renderer option, zoom, grey levels, seed, later the damage settings), the score's id and SHA-256, the page number and the split from `splits/`.
3. Staves as one object per system: the five lines joined across bars as polylines, `staff_space`, and a persistent `part` id taken from the score's parts (the builder uses `P` plus the MEI staff number, which is not persistent when a score reorders or hides staves).
4. Barlines as objects: one per system column, its `crossings` per staff, its printed `ink` intervals, `width` and `kind` from the score (`measure@left`/`@right`); the system's start line as kind `"start"`. Today the generator gives one merged box per barline and no kind. Barlines drawn through a staff group and hidden staves come with the generator gaps listed in `docs/layout/README.md`; the format already holds both.
5. The bar border at the printed barline: today the generator's last bar of a system extends over the courtesy signs after the barline and gives them to that bar. Cells must end at the barline, and those signs must get `cell` null (the trailing region).
6. Cells with `left` and `right` barlines, the bar number, the running bar index, and the bar count of a multi-bar rest.
7. Groups with their kind and the staves they span (today only a box).
8. Text blocks one per line (today the title block merges title and composer), with role, owner (today names and other text have no staff or cell) and the string (today none; dynamics drawn as music-font glyphs need the score's text).
9. Marks, one per glyph, stroke or curve: classes from the glyph's SMuFL code point (today one class per renderer element: `notehead`, `clef`, `timeSig`, `keyAccidental`, `other:artic`, ...); one mark per glyph of multi-glyph elements (each digit of a time signature, each dot); no mark for the key-signature group; positions for noteheads (measured), accidentals and clefs (glyph origin); beams per stroke from the beam polygons; stems, ledger lines and hairpins as segments with offset vectors; slurs and ties as centre curve and width, both class `curve`; `open` sides of fragments at system breaks; the owning staff of curves and hairpins (today null); the owning cell by the anchor rule (today by the score's bar); fresh random ids in canonical order (today the score's ids in drawing order); positions in the middle-line convention (the generator counts from the bottom line).
10. truth.json: source ids, event and note links, fragment indices, beam levels and the events each stroke spans, positions from pitch, hidden elements, and the attribute row of every cell.
11. events.json and score.json from the score: onsets and durations as exact fractions (tuplets included), voices, chords, written pitch with key and accidentals applied, ties, articulations, grace notes, hidden events, clef, key and time changes.

The cuts in cells.json are the cell cutter's task, not the generator's; the fixture's four cuts are examples made by a fixed rule, without images.

## 17. Decisions and why

Decisions taken in this specification, with the reason, after an independent review (2026-12-04):

| Decision | Reason |
|---|---|
| Strings only in text.json | One transcription per block keeps corrections in one place; consumers join on the block id. |
| Owning cell from the anchor | One reproducible owner for a mark that crosses cells, the same for ground truth and every reader cut. |
| Curve as centre Bézier and thickness at t = 0.5 | End points and centre line are what attachment and stitching need; the thickness is defined where it is measured, and an ink-level evaluation would add the boundary curves. |
| Stroke width as an offset vector | Changed after the review: a width whose axis followed the slope switched at 45° and did not survive an affine map; the vector does. |
| Bar numbers owned by the system | The printed number stands over the whole system; its musical reference is the cells' `bar`. |
| Dynamics as text, no key-signature mark | Dynamics need readable strings; a key signature is a run of accidental marks, which the assembler groups, so no parent and child boxes overlap. |
| Cell attributes in truth.json | They hold voice and chord information that no assembler may see; the derivable ones are validated. |
| Canonical mark order enforced, with a full tie-break | Drawing order is a cheap leak; the order now depends on the marks' public fields only. |
| Field tables and explicit checks, not JSON Schema | Ownership, geometry and references need executable checks across files anyway. |
| `split` null for the fixture | The authored example is outside the split; tools that train or evaluate refuse a null split. |
| One class per visible glyph | Added after the review: a reader output that merges a hollow and a filled head loses the duration; the rule makes the class carry what the ink shows, and nothing the ink does not. |
| Slur and tie one class | They are drawn alike; whether a curve is a tie depends on the notes it joins, which the assembler sees. |
| Revision of 2026-12-04, from the first quartet renders | A beam hook links the one event it belongs to and grace events under a beam share their onset in printed order (4,356 hooks and 1,014 grace strokes of 24 scores had no valid form); a repeat start after clef and key opens a cell (15 systems); an accidental over an ornament has no position (19 marks); a unison keeps one note per notehead (11 chords); a tie flag records a start whatever its end (16 ties end in another voice or on an enharmonic note); page ids carry the variant. |

## 18. The editor's project folder: project.json and edits.json

The correcting editor keeps its own history in section 19. The files in this section remain the source reading for page replay. Projects without a correction log open at revision zero.

The service (`scorista.service`, docs/editor/service.md) keeps one document in a project folder: `pages/<4 digits>/` page folders as in section 3 (page.png, page.json, layout.json, symbols.json, and once assembly has run events.json and flags.json; the fake mode also text.json), and next to them `project.json`, `edits.json`, `history/` and, once MusicXML was asked for, `score.json`. The service writes these files; they are not stage files and `scorista.formats` does not validate them (the service checks their format and version when it opens a project). Both are canonical JSON as in section 2.

project.json:

| Field | Type | Meaning |
|---|---|---|
| `format`, `version` | | `"scorista-project"`, 1 |
| `title` | string | The document's name; read pages get the page id `<title>/<page folder>`. |
| `pages` | list | In page order, one entry per page with the fields below. |

| Page field | Type | Meaning |
|---|---|---|
| `id` | string | The folder name, four digits; also the page's name in the service's URLs. |
| `state` | `"read"`, `"edited"`, `"accepted"`, `"no_music"` or `"not_read"` | The last two: a page kept with its image (and an empty layout, or its layout when that alone was valid) but without a reading; it has no symbols, events or flags and is left out of the score. |
| `reason` | string, optional | Why a `not_read` page could not be read. |
| `stale` | list of `"events"`, `"flags"` | Stages out of date because their code was missing when the page last changed. |
| `stale_staves` | list of staff ids | Staves whose geometry the person changed without having them read again. |
| `right` | list of cell ids | Cells the person marked as read right. |
| `person_cells` | list of cell ids | Cells whose events the person edited; re-assembly keeps their events while their marks and borders stay. |
| `suppressed` | list of `{staff, cls, box}` | Model marks the person deleted or moved; a re-read of their staff does not add a mark of the same family on that box again (box overlap at least 0.5) unless the person asks for a full re-read. |

edits.json:

| Field | Type | Meaning |
|---|---|---|
| `format`, `version` | | `"scorista-edits"`, 1 |
| `edits` | list | Every edit in force, oldest first. |
| `undone` | list | The edits undone since the last new edit, the one to redo next last. |

| Edit field | Type | Meaning |
|---|---|---|
| `id` | string | `e` and a number, increasing. |
| `time` | string | ISO 8601, UTC, seconds. |
| `page` | string | The page folder. |
| `call` | string | The service call that made it, for example `"PUT /pages/0001/symbols"`. |
| `files` | list of strings | The page's files the edit changed, including those changed as its consequence (symbols.json after a layout edit, events.json and flags.json after assembly). |
| `state` | `[before, after]` | The page's state before and after. |
| `entry` | `[before, after]` | The page's whole entry in project.json before and after. |
| `changes` | list | Every object with an id in layout.json, symbols.json, events.json or text.json that the edit added, changed or deleted: `file`, `id`, `op` (`"add"`, `"change"`, `"delete"`), `before` and `after` (the object, or null; objects with ids nested in it are given by their id) for the file the person sent in the call (layout.json, symbols.json or events.json); changes that follow from it (marks read again by the model, cells of marks, events from assembly) carry only `file`, `id` and `op`, their old content being in `history/`. |

`history/<edit id>/before/` and `after/` hold the bytes of every file of the page the edit changed, as they were before and after it (a file missing on one side did not exist). Undo writes the `before` files and the page's `entry` before the edit back (other pages, also ones added since, stay as they are) and moves the edit to `undone`; redo writes the `after` side and moves it back. A new edit drops the undone edits and their history. Every edit, undo, redo and the addition of pages also removes `score.json`, which describes the state it was made from. New pages are added after the pages there are; `PUT /order` reorders the list. Deleting a page removes its folder (moved to `.trash/` within the transaction), its entry, and its edits from `edits` and `undone` with their history folders; it is no edit and cannot be undone. A project folder that does not exist yet is made, with both files, by its first change.

Every change of the folder is one transaction: the new bytes of all files it writes, and the page folders it moves in from `.staging/`, are first written to `.journal/` with a manifest, then applied, then the journal is removed. A project opened with a complete journal applies it again before anything else; an incomplete one (no manifest) is discarded, as are `.staging/`, `.trash/`, `.scratch/` (validation copies), `.journal-done/`, temporary files `.<name>.tmp-<random>` and any history folder no edit names. A journal is retired by renaming it to `.journal-done/` in one step before it is deleted, so a journal with a manifest always holds all its files; a move whose folder is on neither side stops the opening with an error. The folder holds `.lock`, the lock of the process that has it open (`flock`); another process does not open it. A project folder with a symbolic link anywhere is not opened. The files therefore never mix two states after a crash.


## 19. The correcting editor's project file

`corrections.json` stores the user's corrections beside the reading. Opening a project for review only reads files. The first editor write creates the log.

| Field | Contents |
|---|---|
| `format`, `version` | `"scorista-corrections"`, `1` for the beta command set or `2` for the extended command set. Section 2 defines the JSON encoding. |
| `revision` | Nonnegative integer. Commands, history steps and settings advance it. The saved cursor keeps the revision. |
| `settings` | `{"instrument_rows":"ask"}` by default. With `"auto"`, stitching ignores stored staff assignments. |
| `transactions`, `undone` | Active transactions in time order and the redo stack. Redo takes the last entry. A new transaction clears the redo stack. |
| `receipts` | The last 200 request ids, each with `request`, a SHA-256 `digest` of the action and body, and its original `result`. |
| `cursor` | Null or `{part_anchor:{page,staff},cell:{page,cell},order,staff?}`. The optional staff number is 1 or 2. The cell anchors that staff in the current score. |

The active history and the redo stack both count. Any `structure.break`, `event.fermata`, `event.tremolo` or `event.duration` with a `partner` field requires version 2. Undo retains these commands on the redo stack. A new edit after undo clears the redo stack and writes version 1 when no command requires version 2. A beta duration edit still changes only its original event. Opening a document alone never converts its history. Use a copy when moving between builds. A version 1 reader cannot open a version 2 history.

A transaction has `id`, `time`, `request`, `label` and `ops`. Its id is `t` followed by the revision that created it. Its time uses UTC and whole seconds. The label appears in the undo and redo controls.

The MusicXML review manifest records the revision that created the last active transaction. Undo and redo advance the HTTP revision. Redo restores the same manifest and MusicXML bytes as the first application.

Each operation uses the wire fields in the [editor contract](app/editor-v2/BUILD.md#operations). A stored `review.set` also has a `digest`. Checking stores the stitched notes digest of the cell after the batch. A tremolo or fermata contributes to the digest when present. Unmarked events keep the beta digest. Unchecking stores null. The last active review decides the cell's state.

The page folder in an anchor has four digits. A note uses its printed head (`h:<mark>`), a rest uses its rest mark (`r:<mark>`), and a user addition uses `u:<id>`. A missing target leaves its correction dormant. Undo can restore the target.

Replay begins with the section 18 page files. It applies barline moves, relinks marks, applies mark edits and assembles the effective marks when needed. It then applies note and event edits in transaction order and computes the resulting flags. Score overrides resolve against the current page order and current note ids at stitch time. A manual system boundary is anchored to the staff below the gap. It applies even with automatic instrument assignments. The latest choice for each boundary wins.

A `cell.restore` releases earlier note and event operations for that cell, including ties. Later operations still apply. Undoing the restore reinstates the earlier operations. An inserted rest with `whole_bar: true` has `whole_bars: 1` in the effective events. Its duration follows the effective time signature, including later meter corrections.

Only stage files that differ from the source reading appear under `pages/<id>/edited/`. Removing the last effective file removes that directory. The log, receipt and every affected file share the project journal described in section 18. Recovery publishes the complete revision.
