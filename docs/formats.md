# Stage file formats, version 1

This file specifies the files that pipeline stages write and read: what a page is, what the layout model, the cell cutter, the symbol reader, the text reader, the assembler and the stitcher produce, and what only the evaluator may see. Its code form is `src/scorista/formats/`: one field table per file kind (`schema.py`), the shared geometry rules (`geometry.py`) and the reader, writer and validators (`validate.py`). The worked example is `tests/data/fixtures/trio`, built by `tests/formats/build_fixture.py` from `tests/data/fixture_trio.mei`.

The formats follow the owner's decisions of 2026-12-04 in `docs/decisions.md`: inference-visible fields only in the symbols file, beams and stems per stroke, a layout file that maps rows to parts and cells to bars, one end-to-end example, and full provenance per rendered page. Where this file and `PLAN.md` differ, this file holds for the file formats and `docs/decisions.md` holds above both.

Events and the score model (sections 10 and 11) are a first version, revised in milestone M2.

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
| Mark | One drawn thing a detector can find: a notehead, a stem, one beam line, a ledger line, a slur fragment, and so on. Marks live in symbols.json. |
| Text block | One line of text on the page, with a box and a role. |
| Event | A note, chord or rest with an onset and a duration, as the assembler produces it. |
| Cut | A rectangle of the page, resampled, that a reader model sees as its input. |
| Ground truth | Files written from the score by the generator (or corrected by a person): `kind` is `"ground-truth"`. |
| Prediction | Files written by a model or a rule: `kind` is `"prediction"`. |

## 2. Conventions

Coordinates are pixels of the page image, continuous, origin at the top left corner, x to the right, y downwards. The pixel in column c and row r covers [c, c+1) × [r, r+1). A point is `[x, y]`. A box is `[x0, y0, x1, y1]` with x0 ≤ x1 and y0 ≤ y1. Every length is in pixels; to express it in staff spaces, divide by the `staff_space` of the staff that owns the object (layout.json).

Staff position is an integer: 0 on the middle line, +1 for each step from a line to the next space or from a space to the next line upwards, continuing through ledger lines without a limit. The bottom line is −4, the top line +4, the first ledger line above +6, the first below −6. Ground truth never clamps it. Even values are on a line, odd values in a space.

Every file is UTF-8 JSON with exactly the keys listed for it; a missing or an extra key makes it invalid. Writers write it as `formats.dumps` does (one-space indent, keys in the order listed here, a final newline), so that `dumps(load(file))` gives the file back byte for byte. Writers round coordinates and widths to 0.01 px; checks that recompute a derived number allow 0.011 px.

"Number" is a JSON number, integer or not, never `true` or `false`; "integer" is a JSON integer. "Fraction" is an exact non-negative rational written as a string in lowest terms: `"0"`, `"3"`, `"3/8"`, never `"6/16"` or `"0.375"`. Durations and onsets are fractions of a whole note.

An id is a string of 1 to 64 characters from `A-Z a-z 0-9 _ . -`, starting with a letter or digit. Ids are opaque: a reader must not parse them. Every id is unique within its page folder, across all files of that folder (layout objects, marks, events, notes, cuts). The generator writes prefixed counters (`st3`, `b7`, `c12`, `m45`, `e9`, `n14`, `x2`); this is a writer's habit, not part of the format.

Every file begins with `format` (its kind, for example `"scorista-symbols"`) and `version` (the integer 1). A reader refuses a format it does not know and a version other than 1. A change that a version 1 reader cannot read raises the version.

### Who made what

Every stage file except page.json carries this header after `format` and `version`:

| Field | Type | Meaning |
|---|---|---|
| `page` | string | The page's id (page.json `id`). Not in score.json, which has `score` instead. |
| `kind` | `"ground-truth"` or `"prediction"` | Where the content comes from. truth.json is always ground truth. |
| `producer` | object | Who wrote the file: `kind` (one of `"generator"`, `"model"`, `"rule"`, `"person"`), `name` (for example `"scorista.generator"` or a model's name) and `version` (a version string, a checkpoint name or a git commit). |
| `edited_by` | list of objects | Every agent that changed the file after the producer, in order, each once: `kind` (as above) and `name`. Empty for an untouched file. |

Objects that a model proposes and a person may change carry two more fields: systems, staves, barlines, groups and text blocks in layout.json, marks in symbols.json, and blocks in text.json.

| Field | Type | Meaning |
|---|---|---|
| `by` | `"generator"`, `"model"`, `"rule"` or `"person"` | Who last made or changed this object. |
| `score` | number from 0 to 1, or null | The model's confidence. Required when `by` is `"model"`, null when `by` is `"generator"` or `"person"`, optional for `"rule"`. |

Rules that tie these together: in a ground-truth file `producer.kind` and every `by` are `"generator"` or `"person"`. When any object's `by` differs from `producer.kind`, `edited_by` is not empty. A person who corrects a prediction in the app sets `by` to `"person"` and `score` to null on each object they change or add, and appends themselves to `edited_by` once; deleting objects also appends them. So an edited file is always distinguishable from an untouched one, and every object says who last changed it.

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

The file names are fixed. Page folders are named by the page's number in the score, zero-padded to four digits.

Why per score with page subfolders: part ids, the running bar index and the score model belong to the whole score, and a page folder must still be complete on its own, because a cut, a training sample or a viewer bundle takes single pages. The page folder therefore holds everything one page needs, with references that resolve inside it, and the score folder adds only what spans pages.

A page folder must have page.json and page.png; the stage files are present once the stage that writes them has run. A file needs the files it refers to: cells.json, symbols.json, text.json and events.json need layout.json; truth.json needs layout.json, symbols.json and events.json.

Predictions live in a separate run folder with the same structure, one per run, never next to the ground truth. A run's page folder holds a copy (or hard link) of page.png and page.json, the layout it used (ground truth or predicted, as its `kind` says) and its own outputs. It never holds truth.json. The evaluator compares a run folder with the ground-truth folder of the same score.

### Which stage may read which file

| File | Written by | May be read by |
|---|---|---|
| page.png | generator, scan import | every stage |
| page.json | generator, scan import | every stage reads `id`, `width`, `height`; only data tools and the evaluator read `source`, `score`, `split` and `render` |
| layout.json | layout model (M4), generator | cutter, reader, text reader, assembler, stitcher, checks, viewer |
| cells.json | cell cutter | reader (training and inference), viewer |
| symbols.json | reader (M3), generator | assembler, stitcher, checks, viewer |
| text.json | text reader, generator | stitcher, exporter, viewer |
| events.json | assembler (M2), generator | stitcher, checks, evaluator, viewer |
| score.json | stitcher (M2), generator | exporter, checks, evaluator |
| truth.json | generator | evaluator, data tools (slicing, sampling), the viewer in ground-truth mode; never a pipeline stage |

A ground-truth stage file may replace the prediction of the same stage when a later stage is tested on perfect input (the accuracy ladder in `PLAN.md` section 7). A stage never reads the ground truth of its own output, and no pipeline stage reads truth.json. Milestone M2's round trip must give the same result after the mark ids are relabelled and the marks shuffled (`formats.relabel_marks`), which shows that it read nothing but what symbols.json promises.

## 4. page.json

| Field | Type | Unit or values | Meaning |
|---|---|---|---|
| `format`, `version` | | `"scorista-page"`, 1 | |
| `id` | string | | Page id, unique in the data set. The generator writes `<score id>/<page number, 4 digits>`. |
| `width`, `height` | integer ≥ 1 | px | Size of page.png. |
| `source` | string | `"render"` or `"scan"` | |
| `score` | object or null | | The source score: `id` (the score's id, as in the split file), `file` (its file name) and `sha256` (64 lowercase hex digits of the file's bytes). Null for a scan without a score. |
| `page_number` | integer ≥ 1 or null | | The page's number in the score as laid out. |
| `split` | string or null | | The part of the data the score belongs to, as in `splits/README.md` (`render_train`, `render_validation`, `real_validation`, `real_test_sealed`). Null for files outside the split, such as test fixtures. |
| `render` | object or null | | How the page was made; set exactly when `source` is `"render"`. |

page.png is a PNG of the given size, 8-bit greyscale for renders (paper 255, ink 0); scans may be RGB.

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
| `systems` | list of systems | Top to bottom (by the top line of their first staff). |
| `cells` | list of cells | All cells of the page, by staff (top to bottom, system by system), then left to right. |
| `text_blocks` | list of text blocks | Sorted by box: top edge, then left edge, then bottom, then right. |

### System

| Field | Type | Predicted or derived | Meaning |
|---|---|---|---|
| `id` | id | | |
| `staves` | list of staves, at least 1 | predicted | The visible staves, top to bottom. |
| `barlines` | list of barlines | predicted | Left to right. |
| `groups` | list of groups | predicted | Braces and brackets at the system's left edge. |
| `by`, `score` | | | See section 2. |

A system that hides resting parts simply lists fewer staves; each staff's `part` says which parts are shown. A system that shows three of four parts has three staves.

### Staff

| Field | Type | Unit | Predicted or derived | Meaning |
|---|---|---|---|---|
| `id` | id | | | |
| `part` | id or null | | predicted in M4, by the stitcher | The persistent part id, the same on every system and page; it names a part of score.json. Null in a prediction that has not assigned rows to parts. Two staves of one system never share a part (a part on two staves, such as a piano, is outside version 1). |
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
| `crossings` | list of `{staff, x}`, at least 1 | px | predicted | The staves this barline separates logically, top to bottom, each once, with the x of the border on that staff (measured on its middle line). For a straight page all x are equal; on a skewed page they differ. |
| `ink` | list of `[y0, y1]` | px | predicted | The vertical intervals where the barline is printed, top to bottom, disjoint. Empty exactly when `kind` is `"invisible"`. |
| `width` | number ≥ 0 | px | predicted | Horizontal extent of the barline's ink, all its lines and dots together. `x` is the centre of that extent. |
| `by`, `score` | | | | |

`crossings` and `ink` are separate on purpose. The crossings say which staves the barline divides into bars; the ink says what is printed and therefore which staves it visibly connects. Verovio draws a quartet barline staff by staff: one barline with four crossings and four ink intervals, one per staff. Real editions draw it through the bracket group: the same four crossings and one ink interval from the top line of the first staff to the bottom line of the last. Orchestral scores broken between instrument families have one interval per family. The fixture has the per-staff case; `tests/formats/test_formats.py::test_through_group_barline` shows the through-group case.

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
| `right` | barline id or null | The barline at its right border; null only for a last cell that ends at the end of the staff's lines without a barline. |
| `bar` | object | `number`: the bar number as printed or encoded, a string (bar numbers can be irregular), or null when the bar has none; `index`: the bar's running index in the score, counted from 0, or null in a prediction that does not know it; `count`: how many bars the cell stands for, 1 except for a multi-bar rest. |

The cells of a staff tile it, left to right. The first cell's left border is the system's `"start"` barline if it crosses the staff, else null; each cell's left border is the previous cell's right; the right borders are, in order, every other barline that crosses the staff. Cells that end at the same barline have the same `bar`. Along a staff, each cell's index is the previous index plus the previous count.

A cell's x range on its staff runs from its left border (the crossing x of `left`, or the first sample of the staff's lines) to its right border (the crossing x of `right`, or the last sample). Its region on the page reaches from the top line to the bottom line over that range. `LayoutIndex.cell_x_range` and `cell_region` compute both.

The stretch of a staff right of its last barline is its trailing region. It is not a cell. Marks drawn there, such as courtesy clefs, keys and time signatures, name the staff and no cell. Why not the cell before it with a flag: the cell's border would then contradict the printed barline, which is what a detector finds on the page (all eight false barlines of the geometry prototype in `docs/layout/04-geometry-and-hybrid.md` came from this clash), and a courtesy sign carries nothing that the bar before it plays; it repeats what the next system states again.

### Text block

| Field | Type | Meaning |
|---|---|---|
| `id` | id | |
| `box` | box, px | Extent of the ink of one line of text. A title and a composer line are two blocks. |
| `role` | string | `"title"`, `"composer"`, `"tempo"`, `"instrument_name"`, `"dynamic"`, `"direction"` (for example "cresc.", "pizz."), `"lyric"`, `"bar_number"`, `"other"` (rehearsal marks, footers, anything else). |
| `owner` | id or null | What the text belongs to: null for the page, or a system, staff or cell id of this layout. |
| `by`, `score` | | |

Owner by role: title and composer belong to the page (null); an instrument name to its staff; a bar number to its system; tempo, dynamics, directions and lyrics to the cell whose x range on their staff holds the centre of their box, or to the staff when that centre lies in no cell; `other` to anything. The staff of a tempo, dynamic, direction or lyric is the one the score attaches it to; a model predicts it.

The strings are in text.json, not here: one place for each fact. The layout model detects boxes and roles; the text reader reads strings.

## 6. cells.json: cuts for the reader

The cell cutter writes the inputs of the reader. This file fixes how a cut is described so that any cut can be made and mapped back without guesswork; which cuts to make and their sizes are the cutter's and the M3 comparison's choice.

| Field | Type | Meaning |
|---|---|---|
| header | | `format` `"scorista-cells"`, `version`, `page`, `kind` (that of the layout it was cut from), `producer`, `edited_by` |
| `cuts` | list of cuts | |

| Cut field | Type | Meaning |
|---|---|---|
| `id` | id | |
| `kind` | string | `"cell"` (one cell, border to border), `"cell_margin"` (one cell with context beyond its borders), `"window"` (two neighbouring cells of one staff, the two-bar sliding window), `"strip"` (a whole staff). |
| `staff` | staff id | The staff the cut answers for. |
| `cells` | list of cell ids | The cells the cut answers for, left to right, neighbours on `staff`: one for `cell` and `cell_margin`, two for `window`, every cell of the staff for `strip`. |
| `width`, `height` | integer ≥ 1 | Size of the cut image, in cut pixels. |
| `to_page` | 2×3 matrix `[[a, b, c], [d, e, f]]` | The map from cut pixels (u, v), with the same conventions as page pixels, to page pixels: x = a·u + b·v + c, y = d·u + e·v + f. It must be invertible; `geometry.invert` gives page to cut. A plain crop with scale s is `[[1/s, 0, x0], [0, 1/s, y0]]`. |
| `image` | string or null | Path of the cut image relative to the page folder, a PNG of `width` × `height`; null when the image is not stored (it can be cut again from page.png with `to_page`). |

Every border corner of the cut's cells lies inside the cut. A prediction made on a cut is mapped back to the page with `to_page` before it is written to symbols.json, so symbols.json is always in page coordinates. Marks inside a cut that belong to other cells or staves are known from their `cell` and `staff` fields; the reader treats them as context or ignore regions (`TODO.md`, reader input version 2).

The fixture holds one cut of each kind around the first staff's second cell, at 20 px per staff space with 8 staff spaces above and below the staff, without images. Version 1 maps by an affine matrix only; straightening a curved staff would need a version that adds a warp.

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
| `cls` | class name | | predicted | The mark's class. |
| `box` | box | px | derived when `geometry` is set, else predicted | For a mark without geometry, the extent of its ink. For a mark with geometry, the box that geometry implies (below), never the other way round. |
| `geometry` | object or null | px | predicted | The shape of a stroke or curve; null for glyph-like marks (noteheads, rests, clefs, accidentals, dots, flags, time signatures, articulations, ...), whose box is their shape. |
| `open` | list of `"left"`, `"right"` | | predicted | Sides on which the drawn mark is cut off and continues elsewhere (a slur or tie fragment at a system break, or a span cut at a crop edge). Empty for a whole mark and for every mark without geometry. |
| `staff` | staff id or null | | predicted | The owning staff. |
| `cell` | cell id or null | | derived from `staff`, the anchor and the layout | The owning cell. |
| `position` | integer or null | staff positions | predicted (ground truth: measured) | Staff position on `staff`, for classes that carry one (noteheads in vocabulary `generator-0`). Null otherwise. |
| `by`, `score` | | | | See section 2. |

The staff space of a mark is its staff's `staff_space`.

### Geometry

Two shapes, each with a `kind`:

`{"kind": "segments", "segments": [[[x, y], [x, y]], ...], "width": w}`: one or more straight strokes of the same width w > 0. A stroke that is at least as wide as it is tall (|dx| ≥ |dy|) has vertical ends and its width measured vertically: its ink is the quadrilateral (x0, y0 ∓ w/2), (x1, y1 ∓ w/2). A steeper stroke has horizontal ends and its width measured horizontally. This is how engravers draw beams (one segment per beam line, along its centre, with its two endpoints), stems (one vertical segment from end to end), ledger lines (one segment per line) and hairpins (two segments that meet at the tip; a hairpin continued over a system break has two segments that do not meet).

`{"kind": "curve", "points": [p0, c1, c2, p3], "width": w}`: a cubic Bézier along the centre of a slur or tie, from its end p0 to its end p3, and its largest thickness w (at the middle). Engravers draw a slur as a lens that tapers to a thin line at both ends; this model keeps the end points exactly and the thickness where it matters. The box of a curve is the box of the centre curve grown by w/2 on every side, so it can exceed the ink by up to w/2 near the ends (2 to 3 px in the fixture).

Within a segment and within a curve, writers put the left end first. `geometry.derived_box` computes the box of a geometry; a mark's `box` equals it within 0.011 px.

### Ownership

Every mark has exactly one owning staff and at most one owning cell; a mark that belongs to no staff says so with `staff` null (and then `cell` is null). Version 1 puts barlines, start lines, brackets, braces and text in layout.json, so in practice almost every mark has a staff.

The owning staff is the staff a mark is drawn on: for a notehead, the staff its position counts from (a cross-staff note names the staff it is drawn on; the staff the score assigns it to is evaluator knowledge, reachable through truth.json); for a slur, tie, hairpin, articulation or other attached mark, the staff the score attaches it to, which a model predicts from what it sees.

The anchor of a mark is the centre of its box when it has no geometry, else the leftmost end point of its geometry (the topmost of equals): a slur belongs where it starts, a beam where its left end is. The owning cell is the cell of the owning staff whose x range [left border, right border) holds the anchor's x. When no cell does, `cell` is null: the mark lies in the staff's trailing region after the last barline. So ownership is a function of geometry and layout, the same for ground truth and predictions, and the validator recomputes it.

A mark that leaves its owning cell while still drawn (a slur from bar 2 into bar 3 of the same system) is one mark; which cells it crosses follows from its geometry and the layout. A span cut at a system break is one mark per system, the first with `open` `["right"]`, the last with `["left"]`, middle ones with both. Its partner is unresolved by definition: symbols.json never says which fragments belong together. truth.json does, for the evaluator; the stitcher decides it for predictions and writes the result into events and the score.

### Classes and vocabularies

A class name is letters, digits and `_`, starting with a letter, optionally followed by `:` and a second such part: `notehead`, `keyAccidental`, `other:artic`. The `other:<name>` form is for marks outside the vocabulary, named after the renderer's element.

`vocabulary` names the list the classes come from. Version 1 does not fix the list; the vocabulary task does. Its lists live outside `src/scorista/formats/`, one file per vocabulary owned by that task, listing the class names and which classes carry a position. The fixture uses `"generator-0"`: the generator's current classes (`scorista.generator.svglabels.LABEL_CLASSES` plus `keySig`, `ledgerLine` and `other:*`). In it a `keySig` mark encloses the `keyAccidental` marks that are also marks of their own, and dynamics are text blocks, not marks. The validator checks the name syntax only.

### Canonical order

Marks are sorted by box (x0, then y0, x1, y1), then by class name. The order therefore carries only geometry, never the score's drawing order; `formats.sort_marks` restores it. The validator refuses any other order, so a writer cannot leak information through it.

### Ground truth

In ground truth, `position` is measured from the drawing: with the box's centre (x, y), the staff's top and bottom line at x, and h = (bottom − top) / 8, position = round((bottom − y) / h) − 4, rounding half to even (`geometry.measured_position`). It is not clamped. The position computed from pitch and clef is in truth.json; on a correct label the two agree.

## 8. text.json

| Field | Type | Meaning |
|---|---|---|
| header | | `format` `"scorista-text"`, `version`, `page`, `kind`, `producer`, `edited_by` |
| `blocks` | list | One entry per text block read, each block at most once: `block` (a text block id of layout.json), `string` (the text, with spaces normalised), `role` (as in layout.json; the text reader may correct the layout model's role, and its role is the one later stages use), `by`, `score`. |

In ground truth every text block has an entry and the role equals the layout's. A dynamic is its letters (`"p"`, `"sf"`), even when the engraver draws it with music-font glyphs.

## 9. truth.json (evaluator only)

Everything only the score knows about this page: what each mark is in the score, which fragments are one slur, which events a beam stroke joins, the pitch-derived positions, hidden elements, and one attribute row per cell. No pipeline stage reads it (section 3).

| Field | Type | Meaning |
|---|---|---|
| header | | `format` `"scorista-truth"`, `version`, `page`, `kind` (always `"ground-truth"`), `producer`, `edited_by` |
| `marks` | object: mark id → row | One row for every mark of symbols.json, and no other. |
| `sources` | object: id → string | For every event id and note id of events.json, the id of the score element it comes from (for MEI, its `xml:id`). |
| `hidden` | list | Every element of the score on this page that the score hides: `source` (its id), `element` (its element name, for example `"note"`, `"slur"`), `cell` (the cell it would belong to, or null). |
| `cells` | object: cell id → attribute row | One row for every cell of layout.json, and no other. |

### Mark row

| Field | Type | Meaning |
|---|---|---|
| `source` | string or null | The id of the score or renderer element the mark draws: the note's id for a notehead, the beam's id for each of its strokes, the slur's or tie's id for each of its fragments. Null for marks drawn without an element of their own (ledger lines). Fragments with the same `source` are the same slur, tie or hairpin, on this page and across pages. |
| `events` | list of ids | The events.json ids the mark belongs to or joins: the note for a notehead, accidental or dot; the event for a stem, flag, rest or articulation (a chord is one event); for a beam stroke, the events it spans, left to right; for a slur or tie fragment, its start and end notes when they are on this page. Empty for marks of no event (clefs, key and time signatures, ledger lines, hairpins). |
| `fragment` | integer ≥ 0 or null | For a mark with geometry that is part of a span: its index among the fragments of its `source`, in reading order. |
| `level` | integer ≥ 1 or null | For a beam stroke: 1 for the primary beam (eighths), 2 for the second (sixteenths), and so on. |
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
| `second_voice` | true or false | The staff has more than one voice in this bar. |
| `clefs` | list of strings | The clef in force at the cell's start, then every clef change inside it, as sign, line and octave shift: `"G2"`, `"C3"`, `"F4"`, `"G2-8"`. |
| `key` | integer −7 to 7, or null | Key signature at the cell's start, in fifths (sharps positive). |
| `font` | string or null | The music font. |

## 10. events.json (first version, revised in M2)

The assembler's output: per cell, the notes and rests it reads.

| Field | Type | Meaning |
|---|---|---|
| header | | `format` `"scorista-events"`, `version`, `page`, `kind`, `producer`, `edited_by` |
| `cells` | list of `{cell, events}` | In layout.json's cell order, each cell at most once; in ground truth every cell. |

| Event field | Type | Meaning |
|---|---|---|
| `id` | id | |
| `kind` | `"note"` or `"rest"` | A note event has one or more notes (more than one is a chord); a rest has none. |
| `onset` | fraction | Onset within the bar, in whole notes, from the bar's start. |
| `duration` | fraction > 0 | Sounding duration in whole notes; a dotted quarter is `"3/8"`, a triplet eighth `"1/12"`. A grace note has its notated value and the onset of the note it precedes. A whole-bar rest lasts the bar. |
| `voice` | integer ≥ 1 | Voice within the staff. Voice numbers are compared up to consistent renaming. |
| `grace` | true or false | |
| `visible` | true or false | False for events the score hides (ground truth only; a prediction's events are visible). |
| `notes` | list of notes | Low to high. |
| `articulations` | list of strings | MusicXML articulation names: `"staccato"`, `"accent"`, `"tenuto"`, `"strong-accent"`, ... |

| Note field | Type | Meaning |
|---|---|---|
| `id` | id | |
| `step` | `"A"` to `"G"` | Written pitch. |
| `alter` | integer −3 to 3 | Chromatic alteration of the written pitch, key signature and accidentals in the bar applied: F in G major is `"F"` with alter 1. |
| `octave` | integer | Written octave, scientific (C4 is middle C). Under an octave line the written pitch is given. |
| `tie` | true or false | Tied to the next note of the same pitch in the same voice, which may be in the next cell or on the next system or page. |

Events in a cell are sorted by onset, then voice, grace notes before the note they precede.

Not yet in version 1, for M2 to add: slurs, dynamics, hairpins, tempo and other directions, tuplet brackets and notated types (needed to print triplets), lyrics, multi-bar rests (one event that lasts several bars), and the staff a cross-staff note is drawn on.

## 11. score.json (first version, revised in M2)

The stitcher's output and the exporter's input: parts, bars, and per part and bar the events and state changes. It lives in the score folder.

| Field | Type | Meaning |
|---|---|---|
| `format`, `version` | | `"scorista-score"`, 1 |
| `kind`, `producer`, `edited_by` | | As in section 2 (no `page`). |
| `score` | string | The score's id (page.json `score.id`). |
| `parts` | list of `{id, name}` | Parts in score order; `name` is the part's name or null. Every staff `part` in the score's layouts names one of these. |
| `bars` | list of `{index, number}` | Every bar of the score in order; `index` equals its position in the list; `number` as in a cell's `bar`. |
| `measures` | list | One entry per part and bar, ordered by bar, then part: `part`, `bar` (an index into `bars`), `changes`, `events` (events as in section 10, with ids unique within score.json). In ground truth every part has every bar, also where a system hides it. |

A change is `{onset, kind, value}`, ordered by onset, with `kind` and `value`:

| `kind` | `value` |
|---|---|
| `"clef"` | `{sign: "G" | "F" | "C" | "percussion", line: 1 to 5, octave: −2 to 2}` (octave −1 for a treble clef with an 8 below) |
| `"key"` | `{fifths: −7 to 7}` |
| `"time"` | `{beats, beat_type}` |

The first bar of every part states its clef, key and time at onset `"0"`. A clef, key or time signature repeated at a system start is not a change.

## 12. Checks

`formats.validate_file(path)` checks one file alone. `formats.validate_page_set(folder)` checks a page folder; `formats.validate_score_set(folder)` a score folder and all its page folders. Each returns a list of problems, empty when valid. A problem names the file, the object (by id or position) and what is wrong. They never raise on bad input.

Checked:

- Every file: format name and version; exactly the keys listed here, with their types and ranges; ids unique within the page folder across all files.
- Agents: the rules of section 2 (`by` and `score`, ground-truth producers, a non-empty `edited_by` after a change).
- page.json and page.png: `render` set exactly for renders; the PNG's size equals `width` × `height`; every stage file's `page` equals the page's id.
- layout.json: five lines per staff, sampled at the same x, strictly increasing in x, ordered top to bottom, inside the page; `staff_space` equal to its lines' mean; staves and systems ordered top to bottom; no part twice in a system; every barline crossing names a staff of its own system, once, top to bottom, within a staff space of the staff's lines; ink intervals non-empty, sorted, disjoint, on the page, empty exactly for `"invisible"`; barlines ordered left to right; at most one `"start"` barline, first; groups span consecutive staves of their system; cells reference a staff and barlines that cross it, have positive width, are in canonical order, tile every staff as stated in section 5, agree on the bar across a column, and count up along a staff; a ground-truth layout has a part on every staff and a bar index on every cell; text blocks are on the page, in canonical order, owned by an existing system, staff or cell as their role allows, and a cell-owned block's centre lies in that cell.
- symbols.json: canonical order; `box` equal to the geometry's box; `open` only on marks with geometry, each side once; `cell` only with `staff`; every mark on the page; `staff` and `cell` exist, the cell is on the staff, and the cell is the one the anchor rule gives; in ground truth, every `position` equals the position measured from the staff lines, and the layout is also ground truth.
- text.json: every block exists in the layout, at most once; in ground truth every block has a string and the same role as in the layout.
- cells.json: the kind's number of cells; the cells are neighbours on the cut's staff (all of them for a strip); `to_page` invertible; every corner of the cells inside the cut; a stored image is a PNG of the cut's size; same `kind` as the layout.
- events.json: cells exist, at most once, in layout order (all of them in ground truth); rests have no notes and notes have some; durations above zero; events sorted.
- truth.json: kind is ground truth and symbols.json is ground truth; one row per mark and per cell; every `events` id is an event or note of events.json; `sources` covers exactly the events and notes; `position_from_pitch` only where a mark has a position; `fragment` only on marks with geometry, unique per source.
- score.json and the score folder: part ids unique; `bars[i].index` is i; measures ordered by bar then part, each once (every part and bar in ground truth); changes ordered by onset; every page's score id is the score's; every layout part is a part of the score; every cell's bar index lies within the score's bars and its number equals that bar's number; page ids unique.

Not checked, because the files alone cannot show it, and guaranteed by the writer instead: that every drawn mark has a mark and every box sits on its ink; that staff lines lie on the printed lines; that class names belong to their vocabulary; that strings, pitches, durations and voices match the score; that part ids stay the same across pages for the same instrument; that bars add up to their time signature; that `sources` and `hidden` name real score elements; that attribute rows are computed correctly. The generator's own tests (`tests/generator/`) and the M1 check tasks cover these.

## 13. Code

`src/scorista/formats/` needs nothing outside the standard library. Its schemas are field tables checked by small explicit functions (`_check.py`, `schema.py`), not JSON Schema files and not dataclasses: the checks across fields and files (references, tiling, anchors, derived boxes) have to be code anyway, and keeping the field tables in the same code gives one place for every rule and problem messages that name the object; a JSON Schema would have added a dependency and a second description of the same fields.

| Name | Purpose |
|---|---|
| `load(path)`, `dumps(obj)`, `dump(obj, path)` | Read a file; write it in canonical form. |
| `validate_file`, `validate_page_set`, `validate_score_set` | The checks of section 12. |
| `sort_marks(symbols)` | Canonical order of marks. |
| `relabel_marks(symbols, truth, seed)` | Fresh random mark ids (truth rows follow), shuffled and re-sorted: the input of M2's relabelling test. |
| `LayoutIndex(layout)` | Objects by id, cells per staff, `cell_x_range`, `cell_at(staff, x)`, `cell_region`. |
| `geometry.derived_box`, `anchor`, `line_y`, `staff_space`, `measured_position`, `apply`, `invert` | The rules of sections 5 to 7. |

## 14. The fixture

`tests/data/fixtures/trio` is one page of a three-part score written for it (`tests/data/fixture_trio.mei`): two systems of three bars, violin, viola and violoncello under one bracket, rendered with the generator in Leland at 2480 px width (21.26 px per staff space), with every stage file filled and valid. 170 KB in total, of which the page image is 50 KB.

| What | Count |
|---|---|
| Systems, staves, cells | 2, 6, 18 |
| Barlines | 8: 2 start lines, 5 single, 1 final; each single and final barline drawn staff by staff (3 ink intervals) |
| Groups | 2 brackets |
| Text blocks | 9: title, tempo, 3 instrument names, 3 dynamics, 1 bar number |
| Marks | 133: 43 noteheads, 41 stems, 9 ledger lines, 8 clefs (one a courtesy clef in the trailing region), 6 key signatures with 6 key accidentals, 6 dots, 3 time signatures, 3 beam strokes, 3 tie fragments, 2 slur fragments, 1 hairpin, 1 rest, 1 staccato |
| Events, notes | 42 (one a rest), 43 |

It contains: a slur (violin) and a tie (cello) that cross the system break, each as two fragments open on the inner sides; a tie across a barline inside a system; an eighth and two sixteenths under one beam (strokes at levels 1 and 2); a three-note chord; two voices on the viola staff; a clef change inside a bar (cello, F to tenor clef) and one at the start of system 2, printed as a courtesy clef after the last barline of system 1; ledger-line notes above (violin, up to C6) and below (cello, E2); two dynamics "p", one "f", a crescendo hairpin, the tempo "Allegro", printed instrument names and a bar number. It hides nothing; `test_system_that_hides_a_staff` builds a copy whose second system shows two of the three parts.

Rebuild it with `.venv/bin/python tests/formats/build_fixture.py` (on a compute node); `test_builder_reproduces_fixture` checks that the committed files are what the builder writes, and skips when the machine's text font differs from the one recorded.

## 15. What the generator must still produce

The fixture builder fills these fields from the generator's SVG and the score, for this one score only. The generator has to produce them for every score:

1. page.json: the full `render` record (renderer, rasteriser and generator versions, text font, every renderer option, zoom, grey levels, seed, later the damage settings), the score's id and SHA-256, the page number and the split from `splits/`.
2. Staves as one object per system: the five lines joined across bars as polylines, `staff_space`, and a persistent `part` id taken from the score's parts (the builder uses `P` plus the MEI staff number, which is not persistent when a score reorders or hides staves).
3. Barlines as objects: one per system column, its `crossings` per staff, its printed `ink` intervals, `width` and `kind` from the score (`measure@left`/`@right`); the system's start line as kind `"start"`. Today the generator gives one merged box per barline and no kind. Barlines drawn through a staff group and hidden staves come with the generator gaps listed in `docs/layout/README.md`; the format already holds both.
4. The bar border at the printed barline: today the generator's last bar of a system extends over the courtesy signs after the barline and gives them to that bar. Cells must end at the barline, and those signs must get `cell` null (the trailing region).
5. Cells with `left` and `right` barlines, the bar number, the running bar index, and the bar count of a multi-bar rest.
6. Groups with their kind and the staves they span (today only a box).
7. Text blocks one per line (today the title block merges title and composer), with role, owner (today names and other text have no staff or cell) and the string (today none; dynamics drawn as music-font glyphs need the score's text).
8. Marks: beams per stroke from the beam polygons (today one box per beam group); stems and ledger lines as segments with endpoints; slurs and ties as centre curve and width; hairpins as segments; `open` sides of fragments at system breaks; the owning staff of slurs, ties and hairpins (today null); the owning cell by the anchor rule (today by the score's bar); fresh opaque ids in canonical order (today the score's ids in drawing order); positions in the middle-line convention (the generator counts from the bottom line).
9. truth.json: source ids, event and note links, fragment indices, beam levels and the events each stroke spans, positions from pitch, hidden elements, and the attribute row of every cell.
10. events.json and score.json from the score: onsets and durations as exact fractions (tuplets included), voices, chords, written pitch with key and accidentals applied, ties, articulations, grace notes, hidden events, clef, key and time changes.

The cuts in cells.json are the cell cutter's task, not the generator's; the fixture's four cuts are examples made by a fixed rule, without images.
